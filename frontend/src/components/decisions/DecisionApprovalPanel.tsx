import React, { useEffect, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  ClipboardCheck,
  Lock,
  UserCheck,
} from 'lucide-react';
import {
  Decision,
  ResponseOption,
  ResponseOptionCode,
  RiskAssessment,
  Shipment,
} from '../../types/frostwatch';
import { formatISTDateTime, formatOptionLabel } from '../../utils/formatters';

interface DecisionApprovalPanelProps {
  shipment: Shipment;
  riskAssessment: RiskAssessment | null;
  selectedOption: ResponseOptionCode | null;
  options: ResponseOption[];
  latestSavedDecision: Decision | null;
  submitting: boolean;
  approvalError: string | null;
  onSubmitApproval: (approvedBy: string, notes?: string) => Promise<unknown>;
}

export const DecisionApprovalPanel: React.FC<DecisionApprovalPanelProps> = ({
  shipment,
  riskAssessment,
  selectedOption,
  options,
  latestSavedDecision,
  submitting,
  approvalError,
  onSubmitApproval,
}) => {
  const [approverName, setApproverName] = useState<string>('');
  const [notes, setNotes] = useState<string>('');
  const [confirmed, setConfirmed] = useState<boolean>(false);
  const [touchedApprover, setTouchedApprover] = useState<boolean>(false);

  useEffect(() => {
    setConfirmed(false);
    setNotes('');
  }, [shipment.active_replay_id]);

  const selectedDetail: ResponseOption | undefined = options.find(
    (o) => o.option_code === selectedOption
  );

  const trimmedApprover = approverName.trim();
  const isApproverValid = trimmedApprover.length >= 2;
  const isAlreadyApprovedForReplay = latestSavedDecision !== null;
  const canSubmit =
    !isAlreadyApprovedForReplay &&
    !submitting &&
    selectedOption !== null &&
    isApproverValid &&
    confirmed;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setTouchedApprover(true);
    if (!canSubmit) return;
    await onSubmitApproval(trimmedApprover, notes.trim() || undefined);
  };

  return (
    <section
      aria-labelledby="decision-approval-heading"
      className="overflow-hidden rounded-2xl border border-[#DCE6F5] bg-white shadow-sm"
    >
      <div className="border-b border-[#DCE6F5] bg-[#EAF2FF]/55 px-6 py-4">
        <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-[#3B64A6]">
          <ClipboardCheck className="h-4 w-4" />
          Human Decision Approval
        </div>
        <h3
          id="decision-approval-heading"
          className="mt-1 text-lg font-bold text-[#26364A]"
        >
          Review, Confirm &amp; Persist Operational Decision
        </h3>
        <p className="mt-1 text-sm text-[#68788C]">
          Frostwatch supports human judgment and never independently declares vaccines safe
          for administration. Approvals are persisted with a server-side UTC timestamp.
        </p>
      </div>

      <div className="p-6">
        {isAlreadyApprovedForReplay && latestSavedDecision ? (
          <div className="rounded-2xl border border-[#A7DCBC] bg-[#E4F4EA] p-5">
            <div className="flex items-start gap-3">
              <CheckCircle2 className="mt-0.5 h-6 w-6 shrink-0 text-[#1E4F34]" />
              <div className="flex-1">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h4 className="text-base font-bold text-[#1E4F34]">
                    Decision Approved and Persisted
                  </h4>
                  <span className="inline-flex items-center gap-1.5 rounded-full border border-[#8BCBA3] bg-white px-3 py-0.5 text-xs font-bold text-[#1E4F34]">
                    <Lock className="h-3.5 w-3.5" />
                    {latestSavedDecision.decision_status}
                  </span>
                </div>
                <dl className="mt-4 grid grid-cols-1 gap-3 rounded-xl border border-[#BFE3CC] bg-white/85 p-4 text-xs sm:grid-cols-2 lg:grid-cols-4">
                  <div>
                    <dt className="font-medium text-[#68788C]">Selected Action</dt>
                    <dd className="mt-0.5 font-bold text-[#26364A]">
                      {formatOptionLabel(latestSavedDecision.selected_option)}
                    </dd>
                  </div>
                  <div>
                    <dt className="font-medium text-[#68788C]">Health Worker</dt>
                    <dd className="mt-0.5 font-bold text-[#26364A]">
                      {latestSavedDecision.approved_by}
                    </dd>
                  </div>
                  <div>
                    <dt className="font-medium text-[#68788C]">Server Timestamp (IST)</dt>
                    <dd className="mt-0.5 font-bold text-[#26364A]">
                      {formatISTDateTime(latestSavedDecision.approved_at)}
                    </dd>
                  </div>
                  <div>
                    <dt className="font-medium text-[#68788C]">Decision ID</dt>
                    <dd className="mt-0.5 font-mono font-bold text-[#26364A]">
                      {latestSavedDecision.decision_id}
                    </dd>
                  </div>
                </dl>
                {latestSavedDecision.notes && (
                  <p className="mt-3 rounded-lg border border-[#BFE3CC] bg-white/75 px-3 py-2 text-xs text-[#26364A]">
                    <span className="font-bold">Operational Notes:</span>{' '}
                    {latestSavedDecision.notes}
                  </p>
                )}
                <p className="mt-3 text-xs font-medium text-[#1E4F34]">
                  Duplicate approvals for active replay{' '}
                  <span className="font-mono">{latestSavedDecision.replay_id}</span> are
                  automatically prevented. Click &ldquo;Replay Fog Scenario&rdquo; in the
                  header to run a fresh replay cycle.
                </p>
              </div>
            </div>
          </div>
        ) : (
          <form onSubmit={handleSubmit} className="grid grid-cols-1 gap-6 lg:grid-cols-12">
            <div className="rounded-xl border border-[#C5DAFA] bg-[#EAF2FF] p-5 lg:col-span-5">
              <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wide text-[#3B64A6]">
                <UserCheck className="h-4 w-4" />
                Approval Review Summary
              </div>

              {selectedDetail ? (
                <div className="mt-3 space-y-3">
                  <div className="rounded-lg border border-[#B9D1F5] bg-white p-3.5">
                    <div className="text-[11px] font-semibold uppercase text-[#68788C]">
                      Selected Action
                    </div>
                    <div className="mt-1 text-sm font-bold text-[#26364A]">
                      {selectedDetail.title}
                    </div>
                    <p className="mt-1 text-xs leading-relaxed text-[#68788C]">
                      {selectedDetail.explanation}
                    </p>
                  </div>

                  <dl className="grid grid-cols-1 gap-2 text-xs">
                    <div className="flex items-center justify-between rounded-lg bg-white/75 px-3 py-2">
                      <dt className="text-[#68788C]">Shipment</dt>
                      <dd className="font-bold text-[#26364A]">{shipment.shipment_id}</dd>
                    </div>
                    <div className="flex items-center justify-between rounded-lg bg-white/75 px-3 py-2">
                      <dt className="text-[#68788C]">Active Replay</dt>
                      <dd className="font-mono font-semibold text-[#26364A]">
                        {shipment.active_replay_id}
                      </dd>
                    </div>
                    <div className="flex items-center justify-between rounded-lg bg-white/75 px-3 py-2">
                      <dt className="text-[#68788C]">Current Risk State</dt>
                      <dd className="font-bold text-[#26364A]">
                        {riskAssessment?.risk_state ?? 'Pending'}
                      </dd>
                    </div>
                  </dl>
                </div>
              ) : (
                <div className="mt-3 rounded-lg border border-dashed border-[#A9C6F2] bg-white/70 p-4 text-xs leading-relaxed text-[#68788C]">
                  Select one of the three operational response options above to inspect its
                  review summary before confirming approval.
                </div>
              )}
            </div>

            <div className="space-y-4 lg:col-span-7">
              <div>
                <label
                  htmlFor="approver-input"
                  className="block text-xs font-bold text-[#26364A]"
                >
                  Approving Health Worker Name / ID{' '}
                  <span className="text-[#B43C3C]">* (Required)</span>
                </label>
                <input
                  id="approver-input"
                  type="text"
                  required
                  minLength={2}
                  maxLength={120}
                  value={approverName}
                  onChange={(e) => setApproverName(e.target.value)}
                  onBlur={() => setTouchedApprover(true)}
                  placeholder="e.g., ANM Priya Sharma (PHC Rampur)"
                  className={`mt-1.5 w-full rounded-xl border bg-white px-3.5 py-2.5 text-sm text-[#26364A] placeholder:text-[#68788C]/70 focus:outline-none focus:ring-2 ${
                    touchedApprover && !isApproverValid
                      ? 'border-[#D14B4B] focus:ring-[#FCE6E6]'
                      : 'border-[#C5DAFA] focus:border-[#7CA6E8] focus:ring-[#EAF2FF]'
                  }`}
                />
                {touchedApprover && !isApproverValid && (
                  <p className="mt-1 text-xs font-medium text-[#9B2929]">
                    Enter at least 2 characters for the approving health worker name or ID.
                  </p>
                )}
              </div>

              <div>
                <label
                  htmlFor="notes-input"
                  className="block text-xs font-bold text-[#26364A]"
                >
                  Operational Notes <span className="font-normal text-[#68788C]">(Optional)</span>
                </label>
                <textarea
                  id="notes-input"
                  rows={2}
                  maxLength={500}
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                  placeholder="e.g., Confirmed conditioned cold box and standby courier at PHC Rampur"
                  className="mt-1.5 w-full rounded-xl border border-[#C5DAFA] bg-white px-3.5 py-2 text-sm text-[#26364A] placeholder:text-[#68788C]/70 focus:border-[#7CA6E8] focus:outline-none focus:ring-2 focus:ring-[#EAF2FF]"
                />
              </div>

              <label className="flex cursor-pointer items-start gap-3 rounded-xl border border-[#EBC87B] bg-[#FFF1D6]/60 p-3.5 text-xs leading-relaxed text-[#26364A]">
                <input
                  type="checkbox"
                  checked={confirmed}
                  onChange={(e) => setConfirmed(e.target.checked)}
                  className="mt-0.5 h-4 w-4 rounded border-[#D68B1B] text-[#3B64A6] focus:ring-[#7CA6E8]"
                />
                <span>
                  <strong className="font-bold">Confirmation Required:</strong> I have
                  reviewed the deterministic risk evaluation and authorize recording this
                  operational response decision for shipment{' '}
                  <strong>{shipment.shipment_id}</strong>.
                </span>
              </label>

              {approvalError && (
                <div
                  role="alert"
                  className="flex items-start gap-2 rounded-xl border border-[#EBA8A8] bg-[#FCE6E6] px-4 py-3 text-xs font-semibold text-[#7F2424]"
                >
                  <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-[#D14B4B]" />
                  <span>{approvalError}</span>
                </div>
              )}

              <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
                <span className="text-xs text-[#68788C]">
                  {selectedOption === null
                    ? 'Step 1: Select an option above'
                    : !isApproverValid
                      ? 'Step 2: Enter health worker name/ID'
                      : !confirmed
                        ? 'Step 3: Check confirmation box'
                        : 'Ready to record decision'}
                </span>

                <button
                  type="submit"
                  disabled={!canSubmit}
                  className="inline-flex items-center gap-2 rounded-xl border border-[#56B4A3] bg-[#83CFC1] px-5 py-2.5 text-sm font-bold text-[#173B35] shadow-sm transition hover:bg-[#6EC3B3] focus:outline-none focus:ring-2 focus:ring-[#83CFC1] focus:ring-offset-2 disabled:cursor-not-allowed disabled:border-[#DCE6F5] disabled:bg-[#E8EEF7] disabled:text-[#68788C]"
                >
                  <ClipboardCheck className="h-4 w-4" />
                  {submitting ? 'Saving Decision...' : 'Confirm & Save Decision'}
                </button>
              </div>
            </div>
          </form>
        )}
      </div>
    </section>
  );
};
