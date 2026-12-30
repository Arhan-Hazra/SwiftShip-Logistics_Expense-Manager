import { useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  FileSpreadsheet,
  History,
  Package,
  Receipt,
  ShieldAlert,
  Truck,
  X,
} from 'lucide-react';
import type { ExceptionDetailResponse } from '../types';
import { EXC_TYPE_META, WORKFLOW_META, fmtTs, fmtUsd } from '../api';

interface Props {
  detail: ExceptionDetailResponse | null;
  loading: boolean;
  onClose: () => void;
  onAction: (action: string, note: string) => Promise<void>;
  onOpenRelated: (exceptionId: string) => void;
}

export function ExceptionDrawer({
  detail,
  loading,
  onClose,
  onAction,
  onOpenRelated,
}: Props) {
  const [note, setNote] = useState('');
  const [busyAction, setBusyAction] = useState<string | null>(null);

  if (!detail && !loading) return null;

  const exc = detail?.exception;
  const erp = detail?.erp_order;
  const events = detail?.tracking_events ?? [];
  const invoices = detail?.invoices ?? [];
  const meta = exc ? EXC_TYPE_META[exc.exception_type] : null;
  const wf = exc ? WORKFLOW_META[exc.workflow_status] : null;

  const trigger = async (action: string) => {
    setBusyAction(action);
    try {
      await onAction(action, note);
      setNote('');
    } finally {
      setBusyAction(null);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex justify-end">
      <div
        className="absolute inset-0 bg-slate-900/35 backdrop-blur-[1px] transition-opacity"
        onClick={onClose}
      />
      <aside className="relative z-10 flex h-full w-full max-w-6xl flex-col bg-white shadow-2xl">
        {/* Header */}
        <div className="flex items-start justify-between border-b border-slate-200 px-6 py-4">
          <div className="min-w-0">
            {loading || !exc ? (
              <div className="h-6 w-64 animate-pulse rounded bg-slate-100" />
            ) : (
              <>
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-mono text-xs font-semibold text-slate-500">
                    {exc.exception_id}
                  </span>
                  {meta && (
                    <span
                      className={`inline-flex items-center rounded-md px-2 py-0.5 text-[11px] font-semibold ring-1 ring-inset ${meta.bg} ${meta.color} ${meta.ring}`}
                    >
                      {meta.label}
                    </span>
                  )}
                  <span className="rounded-md bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-700">
                    {exc.subtype.replace(/_/g, ' ')}
                  </span>
                  {wf && (
                    <span
                      className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-[11px] font-semibold ring-1 ring-inset ${wf.cls}`}
                    >
                      {wf.label}
                    </span>
                  )}
                </div>
                <div className="mt-1.5 flex flex-wrap items-baseline gap-3">
                  <h2 className="text-lg font-bold text-slate-900 tabular-nums">
                    {exc.order_id}
                  </h2>
                  <span className="text-sm text-slate-600">
                    {exc.customer_name} · {exc.customer_tier} · {exc.carrier_name} ({exc.carrier_code})
                  </span>
                  <span className="text-lg font-bold text-rose-700 tabular-nums">
                    {fmtUsd(exc.dollar_impact_usd)} at risk
                  </span>
                </div>
                <p className="mt-1 text-sm text-slate-600">{exc.summary}</p>
              </>
            )}
          </div>
          <button
            onClick={onClose}
            className="rounded-lg p-1.5 text-slate-400 transition hover:bg-slate-100 hover:text-slate-700"
            aria-label="Close drawer"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {/* Body */}
        <div className="flex-1 overflow-y-auto bg-[#F8FAFC] px-6 py-5">
          {loading || !detail || !exc ? (
            <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
              {[0, 1, 2].map((k) => (
                <div key={k} className="h-72 animate-pulse rounded-xl bg-white p-4 shadow-xs" />
              ))}
            </div>
          ) : (
            <div className="space-y-5">
              {/* Related exceptions on same order */}
              {detail.related_exceptions.length > 1 && (
                <div className="flex flex-wrap items-center gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3.5 py-2 text-xs text-amber-900">
                  <AlertTriangle className="h-4 w-4 shrink-0 text-amber-600" />
                  <span className="font-semibold">Multiple exceptions on {exc.order_id}:</span>
                  {detail.related_exceptions.map((rel) => (
                    <button
                      key={rel.exception_id}
                      onClick={() => onOpenRelated(rel.exception_id)}
                      className={`rounded-md px-2 py-0.5 font-medium transition ${
                        rel.exception_id === exc.exception_id
                          ? 'bg-amber-200 text-amber-950'
                          : 'bg-white text-amber-800 ring-1 ring-amber-300 hover:bg-amber-100'
                      }`}
                    >
                      {rel.exception_type.replace(/_/g, ' ')} ({fmtUsd(rel.dollar_impact_usd)})
                    </button>
                  ))}
                </div>
              )}

              {/* Side-by-side 3 systems */}
              <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
                {/* Column 1: ERP Order */}
                <section className="flex flex-col rounded-xl border border-slate-200 bg-white shadow-xs">
                  <div className="flex items-center justify-between border-b border-slate-100 px-4 py-3">
                    <div className="flex items-center gap-2">
                      <FileSpreadsheet className="h-4 w-4 text-blue-600" />
                      <h3 className="text-xs font-bold uppercase tracking-wide text-slate-800">
                        1. ERP Order Export
                      </h3>
                    </div>
                    <span className="rounded bg-blue-50 px-1.5 py-0.5 text-[10px] font-semibold text-blue-700">
                      {erp ? erp.erp_status : 'MISSING'}
                    </span>
                  </div>
                  <div className="flex-1 p-4">
                    {!erp ? (
                      <div className="rounded-lg border border-dashed border-violet-300 bg-violet-50 p-4 text-center">
                        <Package className="mx-auto mb-2 h-6 w-6 text-violet-500" />
                        <p className="text-xs font-semibold text-violet-900">
                          No matching ERP order found
                        </p>
                        <p className="mt-1 text-[11px] text-violet-700">
                          Orphan record referencing unknown order ID{' '}
                          <span className="font-mono font-semibold">{exc.order_id}</span>.
                        </p>
                      </div>
                    ) : (
                      <dl className="space-y-2.5 text-xs">
                        <Row label="Order ID" value={erp.order_id} mono />
                        <Row label="Customer" value={erp.customer_name} />
                        <Row
                          label="SLA Tier"
                          value={
                            <span
                              className={`rounded px-1.5 py-0.5 font-semibold ${
                                erp.customer_tier === 'Enterprise'
                                  ? 'bg-indigo-50 text-indigo-700'
                                  : 'bg-slate-100 text-slate-700'
                              }`}
                            >
                              {erp.customer_tier}
                            </span>
                          }
                        />
                        <Row label="Carrier / Service" value={`${erp.carrier_code} · ${erp.service_level}`} />
                        <Row label="Lane" value={`${erp.origin_hub} → ${erp.dest_hub}`} />
                        <Row label="Order Date" value={fmtTs(erp.order_date_iso)} />
                        <Row
                          label="Promised Window"
                          value={<span className="font-semibold text-slate-900">{fmtTs(erp.promised_date_iso)}</span>}
                        />
                        <Row label="Order Value" value={fmtUsd(erp.order_value_usd)} mono />
                        <Row
                          label="Contracted Freight"
                          value={<span className="font-bold text-blue-700">{fmtUsd(erp.contracted_rate_usd)}</span>}
                          mono
                        />
                        <Row label="Weight" value={`${erp.weight_kg} kg`} />
                        <Row label="Batch" value={erp.batch_id} mono />
                      </dl>
                    )}
                  </div>
                </section>

                {/* Column 2: Carrier Tracking Webhooks */}
                <section className="flex flex-col rounded-xl border border-slate-200 bg-white shadow-xs">
                  <div className="flex items-center justify-between border-b border-slate-100 px-4 py-3">
                    <div className="flex items-center gap-2">
                      <Truck className="h-4 w-4 text-emerald-600" />
                      <h3 className="text-xs font-bold uppercase tracking-wide text-slate-800">
                        2. Tracking Webhooks
                      </h3>
                    </div>
                    <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-semibold text-slate-700 tabular-nums">
                      {events.length} events
                    </span>
                  </div>
                  <div className="flex-1 p-4">
                    {events.length === 0 ? (
                      <div className="rounded-lg border border-dashed border-slate-300 bg-slate-50 p-4 text-center">
                        <Clock className="mx-auto mb-2 h-6 w-6 text-slate-400" />
                        <p className="text-xs font-semibold text-slate-700">
                          No tracking events received
                        </p>
                        <p className="mt-1 text-[11px] text-slate-500">
                          Expected for un-dispatched or cancelled shipments.
                        </p>
                      </div>
                    ) : (
                      <ol className="relative ml-2 space-y-3 border-l border-slate-200 pl-4">
                        {events.map((ev) => {
                          const dotColor =
                            ev.status === 'Delivered'
                              ? 'bg-emerald-500'
                              : ev.status === 'Delayed'
                              ? 'bg-rose-500'
                              : 'bg-blue-500';
                          return (
                            <li key={ev.event_id} className="relative text-xs">
                              <span
                                className={`absolute -left-[21px] top-1 h-2.5 w-2.5 rounded-full ring-4 ring-white ${dotColor}`}
                              />
                              <div className="flex flex-wrap items-center justify-between gap-1">
                                <span className="font-semibold text-slate-900">
                                  #{ev.chronological_seq} {ev.status}
                                </span>
                                <span className="font-mono text-[10px] text-slate-400">
                                  {ev.event_id}
                                </span>
                              </div>
                              <p className="text-[11px] text-slate-600">{ev.location}</p>
                              <p className="font-mono text-[10px] text-slate-500">
                                Event: {fmtTs(ev.event_timestamp_iso)}
                              </p>
                              {ev.arrived_out_of_order && (
                                <span className="mt-1 inline-flex items-center gap-1 rounded bg-orange-50 px-1.5 py-0.5 text-[10px] font-semibold text-orange-700 ring-1 ring-orange-200">
                                  Out-of-order arrival (+{ev.receipt_lag_hours}h lag)
                                </span>
                              )}
                              {ev.notes && (
                                <p className="mt-0.5 text-[11px] text-slate-400">{ev.notes}</p>
                              )}
                            </li>
                          );
                        })}
                      </ol>
                    )}
                  </div>
                </section>

                {/* Column 3: Billing / Invoice Ledger */}
                <section className="flex flex-col rounded-xl border border-slate-200 bg-white shadow-xs">
                  <div className="flex items-center justify-between border-b border-slate-100 px-4 py-3">
                    <div className="flex items-center gap-2">
                      <Receipt className="h-4 w-4 text-amber-600" />
                      <h3 className="text-xs font-bold uppercase tracking-wide text-slate-800">
                        3. Billing & Invoices
                      </h3>
                    </div>
                    <span className="rounded bg-amber-50 px-1.5 py-0.5 text-[10px] font-semibold text-amber-800 tabular-nums">
                      {invoices.length} invoice{invoices.length === 1 ? '' : 's'}
                    </span>
                  </div>
                  <div className="flex-1 space-y-3 p-4">
                    {invoices.length === 0 ? (
                      <div className="rounded-lg border border-dashed border-slate-300 bg-slate-50 p-4 text-center">
                        <Receipt className="mx-auto mb-2 h-6 w-6 text-slate-400" />
                        <p className="text-xs font-semibold text-slate-700">No invoice posted yet</p>
                      </div>
                    ) : (
                      invoices.map((inv, idx) => {
                        const variance = erp
                          ? Number((inv.amount_usd - (idx === 0 ? erp.contracted_rate_usd : 0)).toFixed(2))
                          : inv.amount_usd;
                        const over = erp && (erp.erp_status === 'Cancelled' || idx > 0 || variance > Math.max(5, erp.contracted_rate_usd * 0.02));
                        return (
                          <div
                            key={inv.invoice_id}
                            className={`rounded-lg border p-3 text-xs ${
                              over ? 'border-amber-200 bg-amber-50/50' : 'border-slate-200 bg-slate-50/40'
                            }`}
                          >
                            <div className="flex items-center justify-between">
                              <span className="font-mono font-semibold text-slate-900">
                                {inv.invoice_id}
                              </span>
                              <span className="rounded bg-white px-1.5 py-0.5 text-[10px] font-semibold text-slate-600 ring-1 ring-slate-200">
                                {inv.charge_type}
                              </span>
                            </div>
                            <div className="mt-2 space-y-1">
                              <Row label="Billed Carrier" value={inv.carrier_code} />
                              <Row label="Invoice Date" value={inv.invoice_date_iso.slice(0, 10)} />
                              <Row
                                label="Original Charge"
                                value={`${inv.amount_orig.toLocaleString()} ${inv.currency}`}
                                mono
                              />
                              {inv.currency !== 'USD' && (
                                <Row
                                  label="Locked FX Rate"
                                  value={`1 ${inv.currency} = ${inv.fx_rate_used} USD`}
                                  mono
                                />
                              )}
                              <Row
                                label="Normalized USD"
                                value={<span className="font-bold text-slate-900">{fmtUsd(inv.amount_usd)}</span>}
                                mono
                              />
                              {erp && (
                                <Row
                                  label={idx > 0 ? 'Duplicate Variance' : 'vs Contracted'}
                                  value={
                                    <span
                                      className={`font-bold ${
                                        over ? 'text-rose-700' : 'text-emerald-700'
                                      }`}
                                    >
                                      {variance >= 0 ? '+' : ''}
                                      {fmtUsd(variance)}
                                    </span>
                                  }
                                  mono
                                />
                              )}
                            </div>
                            {inv.notes && (
                              <p className="mt-2 border-t border-slate-200/70 pt-1.5 text-[11px] text-slate-600">
                                {inv.notes}
                              </p>
                            )}
                          </div>
                        );
                      })
                    )}
                  </div>
                </section>
              </div>

              {/* Workflow Actions Panel (Saved to Audit Log) */}
              <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
                <div className="mb-3 flex items-center justify-between">
                  <div>
                    <h3 className="text-sm font-semibold text-slate-900">
                      Resolution Actions (Saved to Audit Log)
                    </h3>
                    <p className="text-xs text-slate-500">
                      Decisions persist in SQLite across re-reconciliations.
                    </p>
                  </div>
                </div>
                <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
                  <input
                    type="text"
                    value={note}
                    onChange={(e) => setNote(e.target.value)}
                    placeholder="Optional ops note (e.g., Dispute email sent to carrier AR, credit #4412)..."
                    className="flex-1 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs text-slate-900 placeholder:text-slate-400 focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-500/20"
                  />
                  <div className="flex flex-wrap gap-2">
                    <button
                      disabled={busyAction !== null}
                      onClick={() => trigger('APPROVE_DISPUTE')}
                      className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 px-3 py-2 text-xs font-semibold text-white shadow-xs transition hover:bg-blue-700 disabled:opacity-50"
                    >
                      <Receipt className="h-3.5 w-3.5" />
                      {busyAction === 'APPROVE_DISPUTE' ? 'Saving...' : 'Approve Dispute'}
                    </button>
                    <button
                      disabled={busyAction !== null}
                      onClick={() => trigger('ESCALATE')}
                      className="inline-flex items-center gap-1.5 rounded-lg bg-rose-600 px-3 py-2 text-xs font-semibold text-white shadow-xs transition hover:bg-rose-700 disabled:opacity-50"
                    >
                      <ShieldAlert className="h-3.5 w-3.5" />
                      {busyAction === 'ESCALATE' ? 'Saving...' : 'Escalate'}
                    </button>
                    <button
                      disabled={busyAction !== null}
                      onClick={() => trigger('MARK_RESOLVED')}
                      className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-2 text-xs font-semibold text-white shadow-xs transition hover:bg-emerald-700 disabled:opacity-50"
                    >
                      <CheckCircle2 className="h-3.5 w-3.5" />
                      {busyAction === 'MARK_RESOLVED' ? 'Saving...' : 'Mark Resolved'}
                    </button>
                  </div>
                </div>

                {/* Per-exception audit trail */}
                {detail.audit_history.length > 0 && (
                  <div className="mt-4 border-t border-slate-100 pt-3">
                    <div className="mb-2 flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wide text-slate-500">
                      <History className="h-3.5 w-3.5" />
                      Action History
                    </div>
                    <div className="space-y-1.5">
                      {detail.audit_history.map((a) => (
                        <div
                          key={a.audit_id}
                          className="flex flex-wrap items-center justify-between gap-2 rounded-md bg-slate-50 px-2.5 py-1.5 text-[11px]"
                        >
                          <div>
                            <span className="font-semibold text-slate-800">{a.action}</span>
                            <span className="mx-1.5 text-slate-400">·</span>
                            <span className="text-slate-600">
                              {a.previous_state} → <strong>{a.new_state}</strong>
                            </span>
                            <span className="mx-1.5 text-slate-400">·</span>
                            <span className="text-slate-500">{a.note}</span>
                          </div>
                          <span className="font-mono text-[10px] text-slate-400">
                            {a.actor} · {fmtTs(a.timestamp)}
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </section>
            </div>
          )}
        </div>
      </aside>
    </div>
  );
}

function Row({
  label,
  value,
  mono,
}: {
  label: string;
  value: React.ReactNode;
  mono?: boolean;
}) {
  return (
    <div className="flex items-start justify-between gap-2">
      <dt className="shrink-0 text-slate-500">{label}</dt>
      <dd className={`text-right text-slate-800 ${mono ? 'font-mono tabular-nums' : ''}`}>
        {value}
      </dd>
    </div>
  );
}
