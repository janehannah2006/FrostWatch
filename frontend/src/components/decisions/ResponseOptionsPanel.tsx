import React from 'react';
import {
  AlertCircle,
  Building2,
  CheckCircle2,
  Clock,
  Info,
  Layers,
  Snowflake,
  Truck,
} from 'lucide-react';
import { ResponseOption, ResponseOptionCode } from '../../types/frostwatch';

interface ResponseOptionsPanelProps {
  options: ResponseOption[];
  selectedOption: ResponseOptionCode | null;
  disabled: boolean;
  onSelectOption: (code: ResponseOptionCode) => void;
}

interface OptionVisualTheme {
  icon: React.ReactNode;
  idleCard: string;
  selectedCard: string;
  badge: string;
  iconBox: string;
}

function getOptionTheme(code: ResponseOptionCode): OptionVisualTheme {
  switch (code) {
    case 'WAIT_FOR_VAN':
      return {
        icon: <Truck className="h-5 w-5 text-[#3B64A6]" />,
        idleCard: 'border-[#C5DAFA] bg-[#EAF2FF]/55 hover:border-[#7CA6E8] hover:bg-[#EAF2FF]',
        selectedCard: 'border-[#5D8FE0] bg-[#EAF2FF] ring-2 ring-[#7CA6E8]',
        badge: 'bg-white border-[#B9D1F5] text-[#26364A]',
        iconBox: 'bg-white border-[#B9D1F5]',
      };
    case 'DIVERT_TO_ALTERNATIVE_CLINIC':
      return {
        icon: <Building2 className="h-5 w-5 text-[#1F6A5E]" />,
        idleCard: 'border-[#B4E3DA] bg-[#E6F6F3]/60 hover:border-[#83CFC1] hover:bg-[#E6F6F3]',
        selectedCard: 'border-[#4EA999] bg-[#E6F6F3] ring-2 ring-[#83CFC1]',
        badge: 'bg-white border-[#83CFC1] text-[#1D544B]',
        iconBox: 'bg-white border-[#83CFC1]',
      };
    case 'SEND_BACKUP_EQUIPMENT':
    default:
      return {
        icon: <Snowflake className="h-5 w-5 text-[#8C5A08]" />,
        idleCard: 'border-[#EED29A] bg-[#FFF1D6]/55 hover:border-[#DFAD52] hover:bg-[#FFF1D6]/85',
        selectedCard: 'border-[#D69628] bg-[#FFF1D6] ring-2 ring-[#E8B85F]',
        badge: 'bg-white border-[#EBC87B] text-[#6A450A]',
        iconBox: 'bg-white border-[#EBC87B]',
      };
  }
}

export const ResponseOptionsPanel: React.FC<ResponseOptionsPanelProps> = ({
  options,
  selectedOption,
  disabled,
  onSelectOption,
}) => {
  return (
    <section
      aria-labelledby="response-options-heading"
      className="overflow-hidden rounded-2xl border border-[#DCE6F5] bg-white shadow-sm"
    >
      <div className="border-b border-[#DCE6F5] bg-[#EAF2FF]/55 px-6 py-4">
        <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-[#3B64A6]">
          <Layers className="h-4 w-4" />
          Operational Response Options
        </div>
        <h3
          id="response-options-heading"
          className="mt-1 text-lg font-bold text-[#26364A]"
        >
          Select an Action for Health-Worker Review
        </h3>
        <p className="mt-1 text-sm text-[#68788C]">
          Operational response estimates below are illustrative defaults only. Confirm real
          clinic readiness, road conditions, and conditioned carrier availability before dispatch.
        </p>
      </div>

      <div className="p-6">
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
          {(Array.isArray(options) ? options : []).map((option) => {
            const isSelected = selectedOption === option.option_code;
            const theme = getOptionTheme(option.option_code);

            return (
              <button
                key={option.option_code}
                type="button"
                disabled={disabled}
                onClick={() => onSelectOption(option.option_code)}
                aria-pressed={isSelected}
                className={`flex h-full flex-col justify-between rounded-2xl border p-5 text-left transition focus:outline-none focus:ring-2 focus:ring-[#7CA6E8] ${
                  isSelected ? theme.selectedCard : theme.idleCard
                } ${disabled ? 'cursor-not-allowed opacity-70' : 'cursor-pointer'}`}
              >
                <div>
                  <div className="flex items-start justify-between gap-3">
                    <div className="flex items-start gap-3">
                      <div
                        className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border ${theme.iconBox}`}
                      >
                        {theme.icon}
                      </div>
                      <div>
                        <span className="block text-sm font-bold leading-snug text-[#26364A]">
                          {option.title}
                        </span>
                        {isSelected && (
                          <span className="mt-1 inline-flex items-center gap-1 rounded-full bg-[#26364A] px-2 py-0.5 text-[11px] font-semibold text-white">
                            <CheckCircle2 className="h-3 w-3" />
                            Selected
                          </span>
                        )}
                      </div>
                    </div>
                  </div>

                  <div
                    className={`mt-3 inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-xs font-semibold ${theme.badge}`}
                  >
                    <Clock className="h-3.5 w-3.5 shrink-0" />
                    <span>{option.estimated_response_time}</span>
                  </div>

                  <p className="mt-3 text-xs leading-relaxed text-[#26364A]/90">
                    {option.explanation}
                  </p>

                  <div className="mt-4 space-y-3 border-t border-[#26364A]/10 pt-3 text-xs">
                    <div className="rounded-lg bg-white/80 p-3">
                      <div className="font-bold text-[#26364A]">Required Resources</div>
                      <ul className="mt-1.5 space-y-1 text-[#26364A]/85">
                        {(Array.isArray(option.required_resources) ? option.required_resources : []).map((res, idx) => (
                          <li key={idx}>• {res}</li>
                        ))}
                      </ul>
                    </div>

                    <div className="rounded-lg bg-white/80 p-3">
                      <div className="font-bold text-[#26364A]">
                        Operational Assumptions
                      </div>
                      <ul className="mt-1.5 space-y-1 text-[#68788C]">
                        {(Array.isArray(option.operational_assumptions) ? option.operational_assumptions : []).map((assump, idx) => (
                          <li key={idx}>• {assump}</li>
                        ))}
                      </ul>
                    </div>

                    <div className="rounded-lg border border-[#EBA8A8]/70 bg-[#FCE6E6]/70 p-3">
                      <div className="flex items-center gap-1.5 font-bold text-[#7F2424]">
                        <AlertCircle className="h-3.5 w-3.5 text-[#D14B4B]" />
                        Potential Risks
                      </div>
                      <ul className="mt-1.5 space-y-1 text-[#26364A]/90">
                        {(Array.isArray(option.potential_risks) ? option.potential_risks : []).map((risk, idx) => (
                          <li key={idx}>• {risk}</li>
                        ))}
                      </ul>
                    </div>
                  </div>
                </div>

                {option.is_illustrative_estimate && (
                  <div className="mt-4 flex items-start gap-1.5 rounded-lg border border-[#26364A]/10 bg-white/85 px-3 py-2 text-[11px] text-[#68788C]">
                    <Info className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#3B64A6]" />
                    <span>
                      <strong className="text-[#26364A]">Illustrative Estimate:</strong>{' '}
                      {option.estimate_disclaimer}
                    </span>
                  </div>
                )}
              </button>
            );
          })}
        </div>
      </div>
    </section>
  );
};
