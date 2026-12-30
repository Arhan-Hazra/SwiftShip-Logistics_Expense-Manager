import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { ArrowUpRight, TrendingDown } from 'lucide-react';
import type { SummaryResponse } from '../types';
import { EXC_TYPE_META, fmtUsd } from '../api';

interface Props {
  summary: SummaryResponse;
  onSelectExceptionType: (t: string) => void;
  onSelectCarrier: (c: string) => void;
}

export function OverviewCharts({
  summary,
  onSelectExceptionType,
  onSelectCarrier,
}: Props) {
  const typeData = summary.by_exception_type.map((x) => ({
    key: x.type,
    name: EXC_TYPE_META[x.type]?.short ?? x.type,
    value: x.dollar_impact_usd,
    count: x.count,
    color: EXC_TYPE_META[x.type]?.bar ?? '#3B82F6',
  }));

  const carrierData = summary.by_carrier.map((c) => ({
    key: c.carrier_code,
    name: c.carrier_code,
    fullName: c.carrier_name,
    value: c.dollar_impact_usd,
    sla: c.sla_breaches,
    overcharges: c.overcharges_usd,
  }));

  const carrierColors: Record<string, string> = {
    RGL: '#E11D48',
    FDX: '#2563EB',
    UPS: '#0F172A',
    DHL: '#D97706',
  };

  return (
    <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
      {/* Chart 1: By Exception Type */}
      <div className="lg:col-span-4 rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
        <div className="mb-3 flex items-center justify-between">
          <div>
            <h3 className="text-sm font-semibold text-slate-900">
              $ at Risk by Exception Type
            </h3>
            <p className="text-xs text-slate-500">Click a bar to filter table</p>
          </div>
          <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-600 tabular-nums">
            {summary.counts.exceptions} total
          </span>
        </div>
        <div className="h-[195px] w-full">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={typeData} margin={{ top: 6, right: 8, left: -12, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#F1F5F9" vertical={false} />
              <XAxis
                dataKey="name"
                tick={{ fontSize: 11, fill: '#475569' }}
                axisLine={false}
                tickLine={false}
              />
              <YAxis
                tick={{ fontSize: 11, fill: '#64748B' }}
                axisLine={false}
                tickLine={false}
                tickFormatter={(v) => `$${Math.round(v / 1000)}k`}
              />
              <Tooltip
                cursor={{ fill: '#F8FAFC' }}
                contentStyle={{
                  borderRadius: '10px',
                  border: '1px solid #E2E8F0',
                  fontSize: '12px',
                  boxShadow: '0 4px 12px rgba(15,23,42,0.08)',
                }}
                formatter={(val: unknown, _name, item) => [
                  `${fmtUsd(Number(val))} (${item.payload.count} items)`,
                  'Exposure',
                ]}
              />
              <Bar
                dataKey="value"
                radius={[6, 6, 0, 0]}
                className="cursor-pointer"
                onClick={(d) => {
                  if (d?.key) onSelectExceptionType(String(d.key));
                }}
              >
                {typeData.map((entry) => (
                  <Cell key={entry.key} fill={entry.color} />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>

      {/* Chart 2: By Carrier */}
      <div className="lg:col-span-4 rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
        <div className="mb-3 flex items-center justify-between">
          <div>
            <h3 className="text-sm font-semibold text-slate-900">
              $ at Risk by Carrier
            </h3>
            <p className="text-xs text-slate-500">SLA breaches + overcharges + conflicts</p>
          </div>
          <span className="rounded-full bg-rose-50 px-2 py-0.5 text-[11px] font-medium text-rose-700">
            Top: {carrierData[0]?.name ?? '—'}
          </span>
        </div>
        <div className="h-[195px] w-full">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={carrierData} margin={{ top: 6, right: 8, left: -12, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#F1F5F9" vertical={false} />
              <XAxis
                dataKey="name"
                tick={{ fontSize: 11, fill: '#475569', fontWeight: 500 }}
                axisLine={false}
                tickLine={false}
              />
              <YAxis
                tick={{ fontSize: 11, fill: '#64748B' }}
                axisLine={false}
                tickLine={false}
                tickFormatter={(v) => `$${Math.round(v / 1000)}k`}
              />
              <Tooltip
                cursor={{ fill: '#F8FAFC' }}
                contentStyle={{
                  borderRadius: '10px',
                  border: '1px solid #E2E8F0',
                  fontSize: '12px',
                  boxShadow: '0 4px 12px rgba(15,23,42,0.08)',
                }}
                labelFormatter={(_label, payload) =>
                  payload?.[0]?.payload?.fullName ?? _label
                }
                formatter={(val: unknown, _name, item) => [
                  `${fmtUsd(Number(val))} (${item.payload.sla} SLA, ${fmtUsd(item.payload.overcharges)} billed over)`,
                  'Exposure',
                ]}
              />
              <Bar
                dataKey="value"
                radius={[6, 6, 0, 0]}
                className="cursor-pointer"
                onClick={(d) => {
                  if (d?.key) onSelectCarrier(String(d.key));
                }}
              >
                {carrierData.map((entry) => (
                  <Cell key={entry.key} fill={carrierColors[entry.key] ?? '#475569'} />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>

      {/* Top 3 Fixes Ranked */}
      <div className="lg:col-span-4 rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
        <div className="mb-3 flex items-center justify-between">
          <div>
            <h3 className="text-sm font-semibold text-slate-900">
              Top 3 Fixes Worth the Most Money
            </h3>
            <p className="text-xs text-slate-500">Ranked directly from database</p>
          </div>
          <TrendingDown className="h-4 w-4 text-emerald-600" />
        </div>
        <div className="space-y-2">
          {summary.top_3_fixes.map((fix) => (
            <div
              key={fix.key}
              className="group rounded-lg border border-slate-150 bg-slate-50/70 px-3 py-2 transition hover:border-blue-200 hover:bg-blue-50/40"
            >
              <div className="flex items-start justify-between gap-2">
                <div className="flex min-w-0 items-center gap-2">
                  <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-md bg-slate-900 text-[11px] font-bold text-white">
                    {fix.rank}
                  </span>
                  <p className="text-xs font-semibold leading-snug text-slate-900">
                    {fix.title}
                  </p>
                </div>
                <span className="shrink-0 text-xs font-bold text-emerald-700 tabular-nums">
                  {fmtUsd(fix.estimated_monthly_savings_usd)}/mo
                </span>
              </div>
              <div className="mt-1 flex items-center justify-between pl-7 text-[11px] text-slate-500">
                <span>
                  {fix.affected_count} issues · {fmtUsd(fix.monthly_impact_usd)} exposure
                </span>
                <span className="inline-flex shrink-0 items-center gap-0.5 font-medium text-blue-600">
                  {fix.target_recovery_pct}% recoverable
                  <ArrowUpRight className="h-3 w-3" />
                </span>
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
