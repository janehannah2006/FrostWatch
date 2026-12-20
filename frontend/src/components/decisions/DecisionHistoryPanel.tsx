import React from 'react';
import { FileText, History } from 'lucide-react';
import { Decision } from '../../types/frostwatch';
import { formatISTDateTime, formatOptionLabel } from '../../utils/formatters';

interface DecisionHistoryPanelProps {
  decisions: Decision[];
}

export const DecisionHistoryPanel: React.FC<DecisionHistoryPanelProps> = ({
  decisions,
}) => {
  const safeDecisions = Array.isArray(decisions) ? decisions : [];
  return (
    <section
      aria-labelledby="decision-history-heading"
      className="overflow-hidden rounded-2xl border border-[#DCE6F5] bg-white shadow-sm"
    >
      <div className="flex items-center justify-between border-b border-[#DCE6F5] bg-[#EAF2FF]/55 px-6 py-4">
        <div>
          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-[#3B64A6]">
            <History className="h-4 w-4" />
            Audit Trail
          </div>
          <h3
            id="decision-history-heading"
            className="mt-1 text-lg font-bold text-[#26364A]"
          >
            Persisted Decision History
          </h3>
        </div>
        <span className="rounded-full border border-[#B9D1F5] bg-white px-3 py-1 text-xs font-bold text-[#26364A]">
          {safeDecisions.length} record(s)
        </span>
      </div>

      <div className="p-6">
        {safeDecisions.length === 0 ? (
          <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-[#C5DAFA] bg-[#EAF2FF]/45 px-6 py-10 text-center">
            <FileText className="h-8 w-8 text-[#7CA6E8]" />
            <p className="mt-2 text-sm font-semibold text-[#26364A]">
              No approved decisions recorded yet
            </p>
            <p className="mt-1 max-w-md text-xs text-[#68788C]">
              Once a health worker selects a response option and confirms approval above,
              the audit record will appear here and persist across page refreshes.
            </p>
          </div>
        ) : (
          <>
            {/* Desktop / tablet table */}
            <div className="hidden overflow-x-auto rounded-xl border border-[#DCE6F5] md:block">
              <table className="min-w-full divide-y divide-[#DCE6F5] text-left text-sm">
                <thead>
                  <tr className="bg-[#EAF2FF] text-xs font-bold uppercase tracking-wide text-[#26364A]">
                    <th className="px-4 py-3">Selected Action</th>
                    <th className="px-4 py-3">Health Worker</th>
                    <th className="px-4 py-3">Timestamp (IST)</th>
                    <th className="px-4 py-3">Status &amp; Risk</th>
                    <th className="px-4 py-3">Operational Notes</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#EDF2FA] bg-white text-xs">
                  {safeDecisions.map((decision) => {
                    const riskState =
                      typeof decision.risk_snapshot?.risk_state === 'string'
                        ? decision.risk_snapshot.risk_state
                        : 'Recorded';
                    return (
                      <tr
                        key={decision.decision_id}
                        className="transition hover:bg-[#F4F7FB]"
                      >
                        <td className="px-4 py-3.5 align-top font-bold text-[#26364A]">
                          <div>{formatOptionLabel(decision.selected_option)}</div>
                          <div className="mt-0.5 font-mono text-[11px] font-normal text-[#68788C]">
                            {decision.shipment_id} · {decision.decision_id} ·{' '}
                            {decision.replay_id}
                          </div>
                        </td>
                        <td className="px-4 py-3.5 align-top font-medium text-[#26364A]">
                          {decision.approved_by}
                        </td>
                        <td className="px-4 py-3.5 align-top text-[#26364A]">
                          {formatISTDateTime(decision.approved_at)}
                        </td>
                        <td className="px-4 py-3.5 align-top">
                          <span className="inline-flex rounded-full border border-[#A7DCBC] bg-[#E4F4EA] px-2.5 py-0.5 font-bold text-[#1E4F34]">
                            {decision.decision_status}
                          </span>
                          <div className="mt-1 text-[11px] text-[#68788C]">
                            {riskState}
                          </div>
                        </td>
                        <td className="max-w-xs px-4 py-3.5 align-top text-[#68788C]">
                          {decision.notes ? (
                            <span className="text-[#26364A]">{decision.notes}</span>
                          ) : (
                            <span>—</span>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>

            {/* Mobile stacked cards */}
            <div className="space-y-3 md:hidden">
              {safeDecisions.map((decision) => {
                const riskState =
                  typeof decision.risk_snapshot?.risk_state === 'string'
                    ? decision.risk_snapshot.risk_state
                    : 'Recorded';
                return (
                  <div
                    key={decision.decision_id}
                    className="rounded-xl border border-[#DCE6F5] bg-[#F4F7FB] p-4 text-xs"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <span className="font-bold text-[#26364A]">
                        {formatOptionLabel(decision.selected_option)}
                      </span>
                      <span className="inline-flex shrink-0 rounded-full border border-[#A7DCBC] bg-[#E4F4EA] px-2.5 py-0.5 font-bold text-[#1E4F34]">
                        {decision.decision_status}
                      </span>
                    </div>
                    <div className="mt-1 font-mono text-[11px] text-[#68788C]">
                      {decision.shipment_id} · {decision.replay_id}
                    </div>
                    <div className="mt-2.5 space-y-1 text-[#26364A]">
                      <div>
                        <span className="text-[#68788C]">Health Worker:</span>{' '}
                        <strong>{decision.approved_by}</strong>
                      </div>
                      <div>
                        <span className="text-[#68788C]">Timestamp:</span>{' '}
                        {formatISTDateTime(decision.approved_at)}
                      </div>
                      <div>
                        <span className="text-[#68788C]">Risk Snapshot:</span> {riskState}
                      </div>
                      {decision.notes && (
                        <div>
                          <span className="text-[#68788C]">Notes:</span> {decision.notes}
                        </div>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          </>
        )}
      </div>
    </section>
  );
};
