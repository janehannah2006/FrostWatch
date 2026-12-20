import { ResponseOptionCode, RiskState } from '../types/frostwatch';

const IST_TIMEZONE = 'Asia/Kolkata';

export function formatISTDateTime(isoUtc: string | null | undefined): string {
  if (!isoUtc) return '—';
  const date = new Date(isoUtc);
  if (Number.isNaN(date.getTime())) return 'Invalid timestamp';
  return (
    new Intl.DateTimeFormat('en-IN', {
      timeZone: IST_TIMEZONE,
      day: '2-digit',
      month: 'short',
      year: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
      hour12: true,
    }).format(date) + ' IST'
  );
}

export function formatISTTime(isoUtc: string | null | undefined): string {
  if (!isoUtc) return '—';
  const date = new Date(isoUtc);
  if (Number.isNaN(date.getTime())) return '—';
  return new Intl.DateTimeFormat('en-IN', {
    timeZone: IST_TIMEZONE,
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  }).format(date);
}

export function formatTemp(temp: number | null | undefined): string {
  if (temp === null || temp === undefined || Number.isNaN(temp)) return '—';
  return `${temp.toFixed(1)}°C`;
}

export function formatOptionLabel(code: ResponseOptionCode): string {
  switch (code) {
    case 'WAIT_FOR_VAN':
      return 'WAIT FOR THE DELIVERY VAN';
    case 'DIVERT_TO_ALTERNATIVE_CLINIC':
      return 'DIVERT TO AN ALTERNATIVE CLINIC';
    case 'SEND_BACKUP_EQUIPMENT':
      return 'SEND BACKUP COLD-CHAIN EQUIPMENT';
    default:
      return code;
  }
}

export interface RiskBadgeTheme {
  bg: string;
  border: string;
  text: string;
  dot: string;
  accentText: string;
}

export function getRiskBadgeTheme(state: RiskState | undefined): RiskBadgeTheme {
  switch (state) {
    case 'Within configured range':
      return {
        bg: 'bg-[#E4F4EA]',
        border: 'border-[#A7DCBC]',
        text: 'text-[#1E4F34]',
        dot: 'bg-[#359460]',
        accentText: 'text-[#1E4F34]',
      };
    case 'Approaching lower boundary':
    case 'Approaching upper boundary':
    case 'At lower boundary':
    case 'At upper boundary':
      return {
        bg: 'bg-[#FFF1D6]',
        border: 'border-[#EBC87B]',
        text: 'text-[#6A450A]',
        dot: 'bg-[#D68B1B]',
        accentText: 'text-[#8C5A08]',
      };
    case 'Lower boundary excursion':
    case 'Upper boundary excursion':
      return {
        bg: 'bg-[#FCE6E6]',
        border: 'border-[#EBA8A8]',
        text: 'text-[#7F2424]',
        dot: 'bg-[#D14B4B]',
        accentText: 'text-[#9B2929]',
      };
    case 'Insufficient monitoring data':
    default:
      return {
        bg: 'bg-[#EAF2FF]',
        border: 'border-[#BFD4F7]',
        text: 'text-[#26364A]',
        dot: 'bg-[#7CA6E8]',
        accentText: 'text-[#42669E]',
      };
  }
}
