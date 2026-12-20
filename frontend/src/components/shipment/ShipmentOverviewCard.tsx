import React from 'react';
import {
  Clock,
  Info,
  MapPin,
  Package,
  Thermometer,
  ThermometerSnowflake,
  Truck,
} from 'lucide-react';
import { Reading, RiskAssessment, Shipment } from '../../types/frostwatch';
import {
  formatISTDateTime,
  formatTemp,
  getRiskBadgeTheme,
} from '../../utils/formatters';

interface ShipmentOverviewCardProps {
  shipment: Shipment;
  latestReading: Reading | null;
  riskAssessment: RiskAssessment | null;
}

export const ShipmentOverviewCard: React.FC<ShipmentOverviewCardProps> = ({
  shipment,
  latestReading,
  riskAssessment,
}) => {
  const currentTemp = latestReading?.temp_c ?? riskAssessment?.current_temp_c ?? null;
  const ambientTemp = latestReading?.ambient_c ?? null;
  const payloadTheme = getRiskBadgeTheme(riskAssessment?.risk_state);

  const delayCardTheme =
    shipment.delay_minutes > 0
      ? 'border-[#EBC87B] bg-[#FFF1D6]'
      : 'border-[#A7DCBC] bg-[#E4F4EA]';

  return (
    <section
      aria-labelledby="shipment-overview-heading"
      className="overflow-hidden rounded-2xl border border-[#DCE6F5] bg-white shadow-sm"
    >
      <div className="flex flex-col gap-3 border-b border-[#DCE6F5] bg-[#EAF2FF]/65 px-6 py-4 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-[#3B64A6]">
            <Package className="h-4 w-4" />
            Shipment Overview
          </div>
          <h2
            id="shipment-overview-heading"
            className="mt-1 text-xl font-bold text-[#26364A]"
          >
            {shipment.shipment_id} — {shipment.vaccine_type}
          </h2>
          <p className="mt-1 flex items-center gap-1.5 text-sm text-[#68788C]">
            <MapPin className="h-4 w-4 shrink-0 text-[#2E8273]" />
            Destination:{' '}
            <span className="font-medium text-[#26364A]">{shipment.destination}</span>
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs">
          <span className="rounded-lg border border-[#B9D1F5] bg-white px-3 py-1.5 font-mono font-medium text-[#26364A]">
            Replay ID: {shipment.active_replay_id ?? 'None'}
          </span>
        </div>
      </div>

      <div className="p-6">
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <div
            className={`rounded-xl border p-4 transition ${payloadTheme.bg} ${payloadTheme.border}`}
          >
            <div className="flex items-center justify-between text-xs font-semibold uppercase tracking-wide text-[#68788C]">
              <span>Payload Temperature</span>
              <Thermometer className={`h-4 w-4 ${payloadTheme.accentText}`} />
            </div>
            <div
              className={`mt-2 text-3xl font-bold tracking-tight ${payloadTheme.text}`}
            >
              {formatTemp(currentTemp)}
            </div>
            <div className="mt-1.5 text-xs font-medium text-[#26364A]/80">
              Configured range: {shipment.min_temp.toFixed(1)}°C to{' '}
              {shipment.max_temp.toFixed(1)}°C
            </div>
          </div>

          <div className="rounded-xl border border-[#C5DAFA] bg-[#EAF2FF] p-4">
            <div className="flex items-center justify-between text-xs font-semibold uppercase tracking-wide text-[#68788C]">
              <span>Ambient Temperature</span>
              <ThermometerSnowflake className="h-4 w-4 text-[#3B64A6]" />
            </div>
            <div className="mt-2 text-3xl font-bold tracking-tight text-[#26364A]">
              {formatTemp(ambientTemp)}
            </div>
            <div className="mt-1.5 text-xs font-medium text-[#68788C]">
              External winter fog conditions
            </div>
          </div>

          <div className={`rounded-xl border p-4 ${delayCardTheme}`}>
            <div className="flex items-center justify-between text-xs font-semibold uppercase tracking-wide text-[#68788C]">
              <span>Delivery &amp; Delay</span>
              <Truck className="h-4 w-4 text-[#8C5A08]" />
            </div>
            <div className="mt-2 text-lg font-bold text-[#26364A]">
              {shipment.status.replace(/_/g, ' ')}
            </div>
            <div className="mt-1.5 text-sm font-semibold text-[#6A450A]">
              Delay reported: {shipment.delay_minutes} minutes
            </div>
          </div>

          <div className="rounded-xl border border-[#DCE6F5] bg-[#F4F7FB] p-4">
            <div className="flex items-center justify-between text-xs font-semibold uppercase tracking-wide text-[#68788C]">
              <span>Updated ETA (IST)</span>
              <Clock className="h-4 w-4 text-[#3B64A6]" />
            </div>
            <div className="mt-2 text-base font-bold text-[#26364A]">
              {formatISTDateTime(shipment.eta)}
            </div>
            <div className="mt-1.5 text-xs text-[#68788C]">
              Last reading: {formatISTDateTime(latestReading?.timestamp)}
            </div>
          </div>
        </div>

        <div className="mt-4 flex items-start gap-2.5 rounded-xl border border-[#BFD4F7] border-l-4 border-l-[#7CA6E8] bg-[#EAF2FF] px-4 py-3 text-xs leading-relaxed text-[#26364A]">
          <Info className="mt-0.5 h-4 w-4 shrink-0 text-[#3B64A6]" />
          <p>{shipment.storage_range_note}</p>
        </div>
      </div>
    </section>
  );
};
