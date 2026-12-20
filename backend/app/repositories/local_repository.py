"""SQLite-backed local repository implementation for Phase 1 development."""

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
from typing import Iterator, List, Sequence
from uuid import uuid4

from app.agent.interface import AgentAnalysisResult
from app.models.decision import Decision
from app.models.option import ResponseOptionCode
from app.models.reading import Reading
from app.models.shipment import Shipment
from app.repositories.interfaces import (
    AnalysisRepository,
    DecisionRepository,
    DuplicateDecisionError,
    DuplicateReadingError,
    ReadingRepository,
    ShipmentRepository,
)


def _to_iso_utc(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        dt = dt.astimezone(timezone.utc)
    return dt.isoformat(timespec="microseconds")


def _from_iso_utc(value: str) -> datetime:
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class SQLiteDatabase:
    """Manages SQLite connection lifecycle and schema initialization."""

    def __init__(self, db_path: str) -> None:
        self.db_path = db_path
        if db_path != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path, timeout=10.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self.connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS shipments (
                    shipment_id TEXT PRIMARY KEY,
                    vaccine_type TEXT NOT NULL,
                    min_temp REAL NOT NULL,
                    max_temp REAL NOT NULL,
                    status TEXT NOT NULL,
                    eta TEXT NOT NULL,
                    destination TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    active_replay_id TEXT,
                    delay_minutes INTEGER NOT NULL DEFAULT 0,
                    is_simulated INTEGER NOT NULL DEFAULT 1,
                    storage_range_note TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS readings (
                    reading_id TEXT PRIMARY KEY,
                    shipment_id TEXT NOT NULL,
                    replay_id TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    elapsed_minutes INTEGER NOT NULL,
                    temp_c REAL NOT NULL,
                    ambient_c REAL NOT NULL,
                    reading_source TEXT NOT NULL,
                    sensor_id TEXT,
                    UNIQUE(shipment_id, replay_id, elapsed_minutes),
                    FOREIGN KEY(shipment_id) REFERENCES shipments(shipment_id)
                );

                CREATE INDEX IF NOT EXISTS idx_readings_shipment_replay_ts
                ON readings(shipment_id, replay_id, timestamp);

                CREATE TABLE IF NOT EXISTS decisions (
                    decision_id TEXT PRIMARY KEY,
                    shipment_id TEXT NOT NULL,
                    replay_id TEXT NOT NULL,
                    selected_option TEXT NOT NULL,
                    approved_by TEXT NOT NULL,
                    approved_at TEXT NOT NULL,
                    decision_status TEXT NOT NULL,
                    risk_snapshot_json TEXT NOT NULL,
                    notes TEXT,
                    UNIQUE(shipment_id, replay_id),
                    FOREIGN KEY(shipment_id) REFERENCES shipments(shipment_id)
                );

                CREATE INDEX IF NOT EXISTS idx_decisions_shipment_approved
                ON decisions(shipment_id, approved_at DESC);

                CREATE TABLE IF NOT EXISTS analyses (
                    analysis_id TEXT PRIMARY KEY,
                    shipment_id TEXT NOT NULL,
                    replay_id TEXT,
                    analysis_status TEXT NOT NULL,
                    model_id TEXT,
                    created_at TEXT NOT NULL,
                    analysis_json TEXT NOT NULL,
                    FOREIGN KEY(shipment_id) REFERENCES shipments(shipment_id)
                );

                CREATE INDEX IF NOT EXISTS idx_analyses_shipment_created
                ON analyses(shipment_id, created_at DESC);
                """
            )
            cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(readings);").fetchall()
            }
            if "sensor_id" not in cols:
                conn.execute("ALTER TABLE readings ADD COLUMN sensor_id TEXT;")


class SQLiteShipmentRepository(ShipmentRepository):
    """SQLite implementation of ShipmentRepository."""

    def __init__(self, db: SQLiteDatabase) -> None:
        self.db = db

    def upsert_shipment(self, shipment: Shipment) -> Shipment:
        with self.db.connect() as conn:
            conn.execute(
                """
                INSERT INTO shipments (
                    shipment_id, vaccine_type, min_temp, max_temp, status, eta,
                    destination, created_at, active_replay_id, delay_minutes,
                    is_simulated, storage_range_note
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(shipment_id) DO UPDATE SET
                    vaccine_type = excluded.vaccine_type,
                    min_temp = excluded.min_temp,
                    max_temp = excluded.max_temp,
                    status = excluded.status,
                    eta = excluded.eta,
                    destination = excluded.destination,
                    active_replay_id = excluded.active_replay_id,
                    delay_minutes = excluded.delay_minutes,
                    is_simulated = excluded.is_simulated,
                    storage_range_note = excluded.storage_range_note
                """,
                (
                    shipment.shipment_id,
                    shipment.vaccine_type,
                    shipment.min_temp,
                    shipment.max_temp,
                    shipment.status,
                    _to_iso_utc(shipment.eta),
                    shipment.destination,
                    _to_iso_utc(shipment.created_at),
                    shipment.active_replay_id,
                    shipment.delay_minutes,
                    1 if shipment.is_simulated else 0,
                    shipment.storage_range_note,
                ),
            )
        return self.get_shipment(shipment.shipment_id) or shipment

    def get_shipment(self, shipment_id: str) -> Shipment | None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM shipments WHERE shipment_id = ?",
                (shipment_id,),
            ).fetchone()
        if row is None:
            return None
        return Shipment(
            shipment_id=row["shipment_id"],
            vaccine_type=row["vaccine_type"],
            min_temp=row["min_temp"],
            max_temp=row["max_temp"],
            status=row["status"],
            eta=_from_iso_utc(row["eta"]),
            destination=row["destination"],
            created_at=_from_iso_utc(row["created_at"]),
            active_replay_id=row["active_replay_id"],
            delay_minutes=row["delay_minutes"],
            is_simulated=bool(row["is_simulated"]),
            storage_range_note=row["storage_range_note"],
        )


class SQLiteReadingRepository(ReadingRepository):
    """SQLite implementation of ReadingRepository."""

    def __init__(self, db: SQLiteDatabase) -> None:
        self.db = db

    def save_readings(self, readings: Sequence[Reading]) -> int:
        if not readings:
            return 0
        try:
            with self.db.connect() as conn:
                conn.executemany(
                    """
                    INSERT INTO readings (
                        reading_id, shipment_id, replay_id, timestamp,
                        elapsed_minutes, temp_c, ambient_c, reading_source, sensor_id
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    [
                        (
                            r.reading_id,
                            r.shipment_id,
                            r.replay_id,
                            _to_iso_utc(r.timestamp),
                            r.elapsed_minutes,
                            r.temp_c,
                            r.ambient_c,
                            r.reading_source,
                            r.sensor_id,
                        )
                        for r in readings
                    ],
                )
        except sqlite3.IntegrityError as exc:
            raise DuplicateReadingError(
                f"Duplicate or conflicting reading detected: {exc}"
            ) from exc
        return len(readings)

    def get_readings(
        self,
        shipment_id: str,
        replay_id: str | None = None,
        ascending: bool = True,
    ) -> List[Reading]:
        direction = "ASC" if ascending else "DESC"
        with self.db.connect() as conn:
            if replay_id is not None:
                rows = conn.execute(
                    f"""
                    SELECT * FROM readings
                    WHERE shipment_id = ? AND replay_id = ?
                    ORDER BY timestamp {direction}, elapsed_minutes {direction}
                    """,
                    (shipment_id, replay_id),
                ).fetchall()
            else:
                rows = conn.execute(
                    f"""
                    SELECT * FROM readings
                    WHERE shipment_id = ?
                    ORDER BY timestamp {direction}, elapsed_minutes {direction}
                    """,
                    (shipment_id,),
                ).fetchall()
        return [self._row_to_reading(row) for row in rows]

    def get_latest_reading(
        self,
        shipment_id: str,
        replay_id: str | None = None,
    ) -> Reading | None:
        readings = self.get_readings(shipment_id, replay_id=replay_id, ascending=False)
        return readings[0] if readings else None

    def get_latest_hardware_reading(
        self,
        shipment_id: str,
    ) -> Reading | None:
        with self.db.connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM readings
                WHERE shipment_id = ? AND reading_source = 'HARDWARE'
                ORDER BY timestamp DESC
                LIMIT 1
                """,
                (shipment_id,),
            ).fetchone()
        return self._row_to_reading(row) if row is not None else None

    def get_readings_by_source(
        self,
        shipment_id: str,
        source_mode: str,
        replay_id: str | None = None,
        ascending: bool = True,
    ) -> List[Reading]:
        direction = "ASC" if ascending else "DESC"
        normalized = source_mode.upper()
        with self.db.connect() as conn:
            if normalized == "HARDWARE":
                rows = conn.execute(
                    f"""
                    SELECT * FROM readings
                    WHERE shipment_id = ? AND reading_source = 'HARDWARE'
                    ORDER BY timestamp {direction}
                    """,
                    (shipment_id,),
                ).fetchall()
            elif replay_id is not None:
                rows = conn.execute(
                    f"""
                    SELECT * FROM readings
                    WHERE shipment_id = ? AND replay_id = ? AND reading_source != 'HARDWARE'
                    ORDER BY timestamp {direction}, elapsed_minutes {direction}
                    """,
                    (shipment_id, replay_id),
                ).fetchall()
            else:
                rows = conn.execute(
                    f"""
                    SELECT * FROM readings
                    WHERE shipment_id = ? AND reading_source != 'HARDWARE'
                    ORDER BY timestamp {direction}, elapsed_minutes {direction}
                    """,
                    (shipment_id,),
                ).fetchall()
        return [self._row_to_reading(row) for row in rows]

    def get_next_elapsed_minutes(
        self,
        shipment_id: str,
        replay_id: str,
        step_minutes: int = 5,
    ) -> int:
        with self.db.connect() as conn:
            row = conn.execute(
                """
                SELECT MAX(elapsed_minutes) AS max_elapsed
                FROM readings
                WHERE shipment_id = ? AND replay_id = ?
                """,
                (shipment_id, replay_id),
            ).fetchone()
        max_val = row["max_elapsed"] if row is not None else None
        return 0 if max_val is None else int(max_val) + step_minutes

    def shift_simulated_reading_timestamps(
        self,
        shipment_id: str,
        replay_id: str,
        shift_seconds: float,
    ) -> int:
        if shift_seconds <= 0:
            return 0
        delta = timedelta(seconds=shift_seconds)
        with self.db.connect() as conn:
            rows = conn.execute(
                """
                SELECT reading_id, timestamp
                FROM readings
                WHERE shipment_id = ? AND replay_id = ? AND reading_source != 'HARDWARE'
                """,
                (shipment_id, replay_id),
            ).fetchall()
            if not rows:
                return 0
            conn.executemany(
                """
                UPDATE readings
                SET timestamp = ?
                WHERE reading_id = ?
                """,
                [
                    (_to_iso_utc(_from_iso_utc(row["timestamp"]) - delta), row["reading_id"])
                    for row in rows
                ],
            )
            return len(rows)

    @staticmethod
    def _row_to_reading(row: sqlite3.Row) -> Reading:
        return Reading(
            reading_id=row["reading_id"],
            shipment_id=row["shipment_id"],
            replay_id=row["replay_id"],
            timestamp=_from_iso_utc(row["timestamp"]),
            elapsed_minutes=row["elapsed_minutes"],
            temp_c=row["temp_c"],
            ambient_c=row["ambient_c"],
            reading_source=row["reading_source"],
            sensor_id=row["sensor_id"],
        )


class SQLiteDecisionRepository(DecisionRepository):
    """SQLite implementation of DecisionRepository."""

    def __init__(self, db: SQLiteDatabase) -> None:
        self.db = db

    def create_decision(self, decision: Decision) -> Decision:
        try:
            with self.db.connect() as conn:
                conn.execute(
                    """
                    INSERT INTO decisions (
                        decision_id, shipment_id, replay_id, selected_option,
                        approved_by, approved_at, decision_status,
                        risk_snapshot_json, notes
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        decision.decision_id,
                        decision.shipment_id,
                        decision.replay_id,
                        decision.selected_option.value,
                        decision.approved_by,
                        _to_iso_utc(decision.approved_at),
                        decision.decision_status,
                        json.dumps(decision.risk_snapshot),
                        decision.notes,
                    ),
                )
        except sqlite3.IntegrityError as exc:
            raise DuplicateDecisionError(
                f"A decision has already been recorded for shipment '{decision.shipment_id}' "
                f"and replay '{decision.replay_id}'."
            ) from exc
        return decision

    def get_decision_for_replay(self, shipment_id: str, replay_id: str) -> Decision | None:
        with self.db.connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM decisions
                WHERE shipment_id = ? AND replay_id = ?
                """,
                (shipment_id, replay_id),
            ).fetchone()
        return self._row_to_decision(row) if row is not None else None

    def list_decisions(self, shipment_id: str) -> List[Decision]:
        with self.db.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM decisions
                WHERE shipment_id = ?
                ORDER BY approved_at DESC
                """,
                (shipment_id,),
            ).fetchall()
        return [self._row_to_decision(row) for row in rows]

    @staticmethod
    def _row_to_decision(row: sqlite3.Row) -> Decision:
        return Decision(
            decision_id=row["decision_id"],
            shipment_id=row["shipment_id"],
            replay_id=row["replay_id"],
            selected_option=ResponseOptionCode(row["selected_option"]),
            approved_by=row["approved_by"],
            approved_at=_from_iso_utc(row["approved_at"]),
            decision_status=row["decision_status"],
            risk_snapshot=json.loads(row["risk_snapshot_json"]),
            notes=row["notes"],
        )


class SQLiteAnalysisRepository(AnalysisRepository):
    """SQLite implementation of AnalysisRepository."""

    def __init__(self, db: SQLiteDatabase) -> None:
        self.db = db

    def save_analysis(self, analysis: AgentAnalysisResult) -> AgentAnalysisResult:
        analysis_id = f"anl-{uuid4().hex[:12]}"
        with self.db.connect() as conn:
            conn.execute(
                """
                INSERT INTO analyses (
                    analysis_id, shipment_id, replay_id, analysis_status,
                    model_id, created_at, analysis_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    analysis_id,
                    analysis.shipment_id,
                    analysis.replay_id,
                    analysis.analysis_status,
                    analysis.model_id,
                    _to_iso_utc(analysis.created_at),
                    analysis.model_dump_json(),
                ),
            )
        return analysis

    def list_analyses(self, shipment_id: str) -> List[AgentAnalysisResult]:
        with self.db.connect() as conn:
            rows = conn.execute(
                """
                SELECT analysis_json FROM analyses
                WHERE shipment_id = ?
                ORDER BY created_at DESC
                """,
                (shipment_id,),
            ).fetchall()
        return [
            AgentAnalysisResult.model_validate_json(row["analysis_json"])
            for row in rows
        ]
