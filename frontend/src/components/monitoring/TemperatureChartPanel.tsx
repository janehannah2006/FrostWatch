import React, { useMemo, useState } from 'react';
import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceArea,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { Activity, Radio } from 'lucide-react';
import { Reading } from '../../types/frostwatch';
import { formatISTDateTime, formatISTTime } from '../../utils/formatters';

interface TemperatureChartPanelProps {
  readings: Reading[];
  minTemp: number;
  maxTemp: number;
  warningMarginC?: number;
}

type PointClassification = 'normal' | 'warning' | 'at_boundary' | 'excursion';

interface ChartPoint {
  timeLabel: string;
  fullTimestampIst: string;
  elapsedMinutes: number;
  temp_c: number;
  ambient_c: number;
  reading_source: string;
  pointState: PointClassification;
}

function classifyPoint(
  temp: number,
  minTemp: number,
  maxTemp: number,
  margin: number
): PointClassification {
  const eps = 1e-9;
  if (temp < minTemp - eps || temp > maxTemp + eps) return 'excursion';
  if (Math.abs(temp - minTemp) <= eps || Math.abs(temp - maxTemp) <= eps) {
    return 'at_boundary';
  }
  if (
    (margin > 0 && temp - minTemp <= margin + eps) ||
    (margin > 0 && maxTemp - temp <= margin + eps)
  ) {
    return 'warning';
  }
  return 'normal';
}

const STATE_COLORS: Record<PointClassification, string> = {
  normal: '#3D9E8E',
  warning: '#D68B1B',
  at_boundary: '#B95E0E',
  excursion: '#D14B4B',
};

interface CustomDotProps {
  cx?: number;
  cy?: number;
  payload?: ChartPoint;
}

const CustomTemperatureDot: React.FC<CustomDotProps> = ({ cx, cy, payload }) => {
  if (cx === undefined || cy === undefined || !payload) return null;
  const fill = STATE_COLORS[payload.pointState];
  const isHighlighted =
    payload.pointState === 'at_boundary' || payload.pointState === 'excursion';

  return (
    <g>
      {isHighlighted && (
        <circle
          cx={cx}
          cy={cy}
          r={8}
          fill={fill}
          fillOpacity={0.22}
        />
      )}
      <circle
        cx={cx}
        cy={cy}
        r={isHighlighted ? 5.5 : 4.5}
        fill={fill}
        stroke="#FFFFFF"
        strokeWidth={2}
      />
    </g>
  );
};

interface CustomTooltipProps {
  active?: boolean;
  payload?: Array<{ payload: ChartPoint }>;
}

const CustomChartTooltip: React.FC<CustomTooltipProps> = ({ active, payload }) => {
  if (!active || !payload || payload.length === 0) return null;
  const point = payload[0].payload;

  const stateBadge =
    point.pointState === 'excursion'
      ? { label: 'Boundary Excursion', cls: 'bg-[#FCE6E6] text-[#7F2424]' }
      : point.pointState === 'at_boundary'
        ? { label: 'At Configured Boundary', cls: 'bg-[#FFF1D6] text-[#6A450A]' }
        : point.pointState === 'warning'
          ? { label: 'Approaching Boundary', cls: 'bg-[#FFF1D6] text-[#6A450A]' }
          : { label: 'Within Configured Range', cls: 'bg-[#E4F4EA] text-[#1E4F34]' };

  return (
    <div className="rounded-xl border border-[#DCE6F5] bg-white p-3.5 text-xs shadow-lg">
      <p className="font-bold text-[#26364A]">{point.fullTimestampIst}</p>
      <p className="text-[#68788C]">Elapsed: +{point.elapsedMinutes} min</p>
      <div className="mt-2.5 space-y-1.5 border-t border-[#EDF2FA] pt-2">
        <p className="font-bold text-[#2E5FA8]">
          Payload: {point.temp_c.toFixed(1)}°C
        </p>
        <p className="font-medium text-[#68788C]">
          Ambient: {point.ambient_c.toFixed(1)}°C
        </p>
        <span
          className={`inline-block rounded-md px-2 py-0.5 font-semibold ${stateBadge.cls}`}
        >
          {stateBadge.label}
        </span>
        <p className="text-[11px] text-[#68788C]">Source: {point.reading_source}</p>
      </div>
    </div>
  );
};

export const TemperatureChartPanel: React.FC<TemperatureChartPanelProps> = ({
  readings,
  minTemp,
  maxTemp,
  warningMarginC = 1.0,
}) => {
  const [showAmbient, setShowAmbient] = useState<boolean>(true);

  const chartData = useMemo<ChartPoint[]>(
    () =>
      readings.map((r) => ({
        timeLabel: formatISTTime(r.timestamp),
        fullTimestampIst: formatISTDateTime(r.timestamp),
        elapsedMinutes: r.elapsed_minutes,
        temp_c: r.temp_c,
        ambient_c: r.ambient_c,
        reading_source: r.reading_source,
        pointState: classifyPoint(r.temp_c, minTemp, maxTemp, warningMarginC),
      })),
    [readings, minTemp, maxTemp, warningMarginC]
  );

  const yDomain = useMemo<[number, number]>(() => {
    if (chartData.length === 0) return [-5, 10];
    const temps = chartData.flatMap((d) =>
      showAmbient ? [d.temp_c, d.ambient_c] : [d.temp_c]
    );
    const minVal = Math.min(...temps, minTemp);
    const maxVal = Math.max(...temps, maxTemp);
    return [Math.floor(minVal - 2), Math.ceil(maxVal + 2)];
  }, [chartData, showAmbient, minTemp, maxTemp]);

  const readingSource = readings[0]?.reading_source ?? 'UNAVAILABLE';

  return (
    <section
      aria-labelledby="temperature-monitoring-heading"
      className="flex h-full flex-col overflow-hidden rounded-2xl border border-[#DCE6F5] bg-white shadow-sm"
    >
      <div className="flex flex-col gap-3 border-b border-[#DCE6F5] bg-[#EAF2FF]/55 px-6 py-4 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-[#3B64A6]">
            <Activity className="h-4 w-4" />
            Temperature Monitoring
          </div>
          <h3
            id="temperature-monitoring-heading"
            className="mt-1 text-lg font-bold text-[#26364A]"
          >
            Payload &amp; Ambient History (IST)
          </h3>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <span className="inline-flex items-center gap-1.5 rounded-lg border border-[#83CFC1] bg-[#E3F5F2] px-2.5 py-1 text-xs font-semibold text-[#1D544B]">
            <Radio className="h-3.5 w-3.5" />
            Source: {readingSource}
          </span>
          <label className="inline-flex cursor-pointer items-center gap-2 rounded-lg border border-[#DCE6F5] bg-white px-2.5 py-1 text-xs font-medium text-[#26364A]">
            <input
              type="checkbox"
              checked={showAmbient}
              onChange={(e) => setShowAmbient(e.target.checked)}
              className="h-3.5 w-3.5 rounded border-[#B9D1F5] text-[#5B8EE0] focus:ring-[#7CA6E8]"
            />
            Show Ambient (°C)
          </label>
        </div>
      </div>

      <div className="flex flex-1 flex-col justify-between p-6">
        {chartData.length === 0 ? (
          <div className="flex h-72 items-center justify-center rounded-xl border border-dashed border-[#C5DAFA] bg-[#EAF2FF]/45 text-sm text-[#68788C]">
            No temperature readings recorded for this shipment.
          </div>
        ) : (
          <>
            <div className="h-80 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart
                  data={chartData}
                  margin={{ top: 18, right: 24, left: 4, bottom: 8 }}
                >
                  <CartesianGrid strokeDasharray="3 3" stroke="#E4ECF7" />
                  <XAxis
                    dataKey="timeLabel"
                    tick={{ fill: '#68788C', fontSize: 12 }}
                    axisLine={{ stroke: '#CBD9EE' }}
                    tickLine={{ stroke: '#CBD9EE' }}
                  />
                  <YAxis
                    domain={yDomain}
                    tick={{ fill: '#68788C', fontSize: 12 }}
                    axisLine={{ stroke: '#CBD9EE' }}
                    tickLine={{ stroke: '#CBD9EE' }}
                    unit="°C"
                  />
                  <Tooltip content={<CustomChartTooltip />} />

                  <ReferenceArea
                    y1={minTemp}
                    y2={maxTemp}
                    fill="#E4F4EA"
                    fillOpacity={0.75}
                  />
                  <ReferenceLine
                    y={maxTemp}
                    stroke="#D14B4B"
                    strokeDasharray="6 4"
                    strokeWidth={1.5}
                    label={{
                      value: `Max ${maxTemp.toFixed(1)}°C`,
                      position: 'insideTopRight',
                      fill: '#9B2929',
                      fontSize: 11,
                      fontWeight: 600,
                    }}
                  />
                  <ReferenceLine
                    y={minTemp}
                    stroke="#D68B1B"
                    strokeDasharray="6 4"
                    strokeWidth={1.5}
                    label={{
                      value: `Min ${minTemp.toFixed(1)}°C`,
                      position: 'insideBottomRight',
                      fill: '#8C5A08',
                      fontSize: 11,
                      fontWeight: 600,
                    }}
                  />

                  <Line
                    type="monotone"
                    dataKey="temp_c"
                    name="Payload Temperature"
                    stroke="#5B8EE0"
                    strokeWidth={3}
                    dot={<CustomTemperatureDot />}
                    activeDot={{ r: 7, fill: '#5B8EE0', stroke: '#FFFFFF', strokeWidth: 2 }}
                  />

                  {showAmbient && (
                    <Line
                      type="monotone"
                      dataKey="ambient_c"
                      name="Ambient Temperature"
                      stroke="#68788C"
                      strokeWidth={2}
                      strokeDasharray="5 4"
                      dot={{ r: 2.5, fill: '#68788C' }}
                    />
                  )}
                </LineChart>
              </ResponsiveContainer>
            </div>

            <div className="mt-4 flex flex-wrap items-center gap-x-5 gap-y-2 rounded-xl border border-[#E4ECF7] bg-[#F4F7FB] px-4 py-3 text-xs text-[#26364A]">
              <span className="inline-flex items-center gap-1.5">
                <span className="h-2.5 w-2.5 rounded-full bg-[#3D9E8E]" />
                Within range
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span className="h-2.5 w-2.5 rounded-full bg-[#D68B1B]" />
                Approaching ({warningMarginC.toFixed(1)}°C margin)
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span className="h-2.5 w-2.5 rounded-full bg-[#B95E0E] ring-2 ring-[#B95E0E]/25" />
                At boundary
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span className="h-2.5 w-2.5 rounded-full bg-[#D14B4B]" />
                Excursion
              </span>
              <span className="inline-flex items-center gap-1.5 text-[#68788C]">
                <span className="inline-block h-0.5 w-4 border-t-2 border-dashed border-[#68788C]" />
                Ambient
              </span>
            </div>
          </>
        )}
      </div>
    </section>
  );
};
