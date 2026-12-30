import { useCallback, useEffect, useState } from 'react';
import {
  AlertOctagon,
  AlertTriangle,
  CheckCircle2,
  ClipboardList,
  DollarSign,
  FileWarning,
  Filter,
  GitCompare,
  MailCheck,
  Receipt,
  RefreshCw,
  RotateCcw,
  Search,
  Truck,
  X,
  Zap,
} from 'lucide-react';
import { api, EXC_TYPE_META, WORKFLOW_META, fmtUsd } from './api';
import type {
  AuditEntry,
  BatchRecord,
  DiagnosisDoc,
  ExceptionDetailResponse,
  ExceptionItem,
  QuarantineItem,
  SummaryResponse,
} from './types';
import { OverviewCharts } from './components/OverviewCharts';
import { ExceptionDrawer } from './components/ExceptionDrawer';
import { QuarantineTab } from './components/QuarantineTab';
import { DiagnosticsTab } from './components/DiagnosticsTab';
import { AuditLogTab } from './components/AuditLogTab';

type TabKey = 'exceptions' | 'quarantine' | 'diagnostics' | 'audit';

interface ToastState {
  tone: 'success' | 'info' | 'error';
  title: string;
  body: string;
  drift?: Record<string, string>;
}

export default function App() {
  const [tab, setTab] = useState<TabKey>('exceptions');
  const [summary, setSummary] = useState<SummaryResponse | null>(null);
  const [exceptions, setExceptions] = useState<ExceptionItem[]>([]);
  const [filteredTotal, setFilteredTotal] = useState(0);
  const [quarantineItems, setQuarantineItems] = useState<QuarantineItem[]>([]);
  const [rootCauses, setRootCauses] = useState<DiagnosisDoc[]>([]);
  const [emails, setEmails] = useState<DiagnosisDoc[]>([]);
  const [allVerified, setAllVerified] = useState(false);
  const [llmConfigured, setLlmConfigured] = useState(false);
  const [auditItems, setAuditItems] = useState<AuditEntry[]>([]);
  const [batches, setBatches] = useState<BatchRecord[]>([]);

  // Filters
  const [carrier, setCarrier] = useState('ALL');
  const [tier, setTier] = useState('ALL');
  const [excType, setExcType] = useState('ALL');
  const [wfStatus, setWfStatus] = useState('ALL');
  const [search, setSearch] = useState('');

  // Drawer state
  const [selectedExcId, setSelectedExcId] = useState<string | null>(null);
  const [detail, setDetail] = useState<ExceptionDetailResponse | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);

  // Action states
  const [loading, setLoading] = useState(true);
  const [busyFeed, setBusyFeed] = useState(false);
  const [busyReset, setBusyReset] = useState(false);
  const [toast, setToast] = useState<ToastState | null>(null);

  const loadExceptions = useCallback(async () => {
    const res = await api.getExceptions({
      carrier,
      tier,
      exception_type: excType,
      status: wfStatus,
      search,
    });
    setExceptions(res.items);
    setFilteredTotal(res.filtered_total_usd);
  }, [carrier, tier, excType, wfStatus, search]);

  const loadAll = useCallback(async () => {
    const [sum, quar, diag, audit, b] = await Promise.all([
      api.getSummary(),
      api.getQuarantine(),
      api.getDiagnoses(),
      api.getAuditLog(),
      api.getBatches(),
    ]);
    setSummary(sum);
    setQuarantineItems(quar.items);
    setRootCauses(diag.root_causes);
    setEmails(diag.emails);
    setAllVerified(diag.all_verified);
    setLlmConfigured(diag.llm_configured);
    setAuditItems(audit.items);
    setBatches(b.items);
    await loadExceptions();
    setLoading(false);
  }, [loadExceptions]);

  useEffect(() => {
    loadAll();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (!loading) {
      loadExceptions();
    }
  }, [carrier, tier, excType, wfStatus, search, loading, loadExceptions]);

  const openException = async (excId: string) => {
    setSelectedExcId(excId);
    setDetailLoading(true);
    try {
      const res = await api.getExceptionDetail(excId);
      setDetail(res);
    } finally {
      setDetailLoading(false);
    }
  };

  const handleAction = async (action: string, note: string) => {
    if (!selectedExcId) return;
    await api.applyAction(selectedExcId, {
      action,
      actor: 'VP Operations',
      note,
    });
    await Promise.all([loadAll(), openException(selectedExcId)]);
    setToast({
      tone: 'success',
      title: `Saved ${action.replace(/_/g, ' ')}`,
      body: `Recorded to audit log for ${selectedExcId}.`,
    });
  };

  const handleSimulateDirtyFeed = async () => {
    setBusyFeed(true);
    try {
      const res = await api.simulateDirtyFeed();
      await loadAll();
      setToast({
        tone: 'info',
        title: 'Live Dirty Feed Ingested Safely',
        body: `Inserted ${res.ingest.totals.inserted}, deduplicated ${res.ingest.totals.deduplicated}, quarantined ${res.ingest.totals.quarantined}. Renamed ERP columns auto-mapped:`,
        drift: res.ingest.schema_drift_detected,
      });
    } catch (e) {
      setToast({
        tone: 'error',
        title: 'Dirty feed push failed',
        body: e instanceof Error ? e.message : 'Unknown error',
      });
    } finally {
      setBusyFeed(false);
    }
  };

  const handleResetDemo = async () => {
    setBusyReset(true);
    try {
      await api.resetDemo();
      setSelectedExcId(null);
      setDetail(null);
      setCarrier('ALL');
      setTier('ALL');
      setExcType('ALL');
      setWfStatus('ALL');
      setSearch('');
      await loadAll();
      setToast({
        tone: 'success',
        title: 'Demo Reset Complete',
        body: 'Restored clean December 2026 baseline seed dataset.',
      });
    } finally {
      setBusyReset(false);
    }
  };

  const handleReplayQuarantine = async (
    quarantineId: number,
    payload: Record<string, unknown>
  ) => {
    const res = await api.replayQuarantine(quarantineId, payload, 'Ops Analyst');
    if (res.ok) {
      await loadAll();
      setToast({
        tone: 'success',
        title: `Replayed Q-${quarantineId} into pipeline`,
        body: `Record ${res.replayed_ref} validated, ingested, and reconciled live.`,
      });
    }
    return res;
  };

  const handleRegenerateDiagnoses = async (useLlm: boolean) => {
    const diag = await api.regenerateDiagnoses(useLlm);
    setRootCauses(diag.root_causes);
    setEmails(diag.emails);
    setAllVerified(diag.all_verified);
    setToast({
      tone: 'success',
      title: 'Diagnoses & Emails Regenerated',
      body: diag.all_verified
        ? 'All documents passed deterministic grounding check against SQLite.'
        : 'Completed — review grounding status badges.',
    });
  };

  const hasActiveFilters =
    carrier !== 'ALL' || tier !== 'ALL' || excType !== 'ALL' || wfStatus !== 'ALL' || search.trim() !== '';

  const clearFilters = () => {
    setCarrier('ALL');
    setTier('ALL');
    setExcType('ALL');
    setWfStatus('ALL');
    setSearch('');
  };

  if (loading || !summary) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#F7F8FA]">
        <div className="flex items-center gap-3 rounded-xl border border-slate-200 bg-white px-5 py-4 shadow-sm">
          <RefreshCw className="h-5 w-5 animate-spin text-blue-600" />
          <span className="text-sm font-medium text-slate-700">
            Reconciling ERP, tracking webhooks & billing ledger...
          </span>
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-[#F7F8FA] pb-12">
      {/* Top Navbar */}
      <header className="sticky top-0 z-30 border-b border-slate-200 bg-white/95 backdrop-blur-sm">
        <div className="mx-auto flex max-w-[1440px] flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-6">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-slate-900 text-white shadow-xs">
              <Truck className="h-5 w-5" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h1 className="text-base font-bold tracking-tight text-slate-900">
                  SwiftShip Logistics
                </h1>
                <span className="hidden rounded-full bg-blue-50 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-blue-700 ring-1 ring-blue-200 sm:inline">
                  Revenue Recovery
                </span>
              </div>
              <p className="text-[11px] text-slate-500 tabular-nums">
                Dec 2026 Close · {summary.counts.erp_orders} ERP orders ·{' '}
                {summary.counts.tracking_events} webhooks · {summary.counts.invoices} invoices ·{' '}
                {summary.counts.deduplicated_rows} dupes caught
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              onClick={handleSimulateDirtyFeed}
              disabled={busyFeed}
              className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-3.5 py-2 text-xs font-semibold text-white shadow-xs transition hover:bg-blue-600 disabled:opacity-50"
            >
              {busyFeed ? (
                <RefreshCw className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Zap className="h-3.5 w-3.5 text-amber-400" />
              )}
              Simulate Dirty Feed
            </button>
            <button
              onClick={handleResetDemo}
              disabled={busyReset}
              title="Reset database back to clean December 2026 seed dataset"
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-slate-700 shadow-xs transition hover:bg-slate-50 disabled:opacity-50"
            >
              <RotateCcw className="h-3.5 w-3.5" />
              Reset
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-[1440px] space-y-5 px-4 pt-5 sm:px-6">
        {/* Live Toast / Schema Drift Banner */}
        {toast && (
          <div
            className={`rounded-xl border px-4 py-3 text-xs shadow-xs ${
              toast.tone === 'error'
                ? 'border-rose-200 bg-rose-50 text-rose-900'
                : toast.tone === 'info'
                ? 'border-indigo-200 bg-indigo-50 text-indigo-950'
                : 'border-emerald-200 bg-emerald-50 text-emerald-950'
            }`}
          >
            <div className="flex items-start justify-between gap-3">
              <div>
                <p className="font-bold">{toast.title}</p>
                <p className="mt-0.5 opacity-90">{toast.body}</p>
                {toast.drift && Object.keys(toast.drift).length > 0 && (
                  <div className="mt-2 flex flex-wrap gap-1.5">
                    {Object.entries(toast.drift).map(([from, to]) => (
                      <span
                        key={from}
                        className="inline-flex items-center gap-1 rounded bg-white px-2 py-0.5 font-mono text-[10px] font-semibold text-indigo-700 ring-1 ring-indigo-200"
                      >
                        <GitCompare className="h-3 w-3" />
                        {from} → {to}
                      </span>
                    ))}
                  </div>
                )}
              </div>
              <button
                onClick={() => setToast(null)}
                className="rounded p-1 opacity-60 hover:bg-black/5 hover:opacity-100"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
          </div>
        )}

        {/* KPI Strip */}
        <section className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
          <KpiCard
            label="Total $ at Risk"
            value={fmtUsd(summary.kpis.total_at_risk_usd)}
            sub={`${summary.counts.exceptions} exceptions · ${
              summary.kpis.resolved_usd > 0
                ? `${fmtUsd(summary.kpis.resolved_usd)} resolved`
                : 'Direct Dec 2026 exposure'
            }`}
            icon={<DollarSign className="h-4 w-4 text-rose-600" />}
            accent="bg-rose-50 ring-rose-100"
            onClick={() => {
              clearFilters();
              setTab('exceptions');
            }}
          />
          <KpiCard
            label="SLA Breach Rate"
            value={`${summary.kpis.sla_breach_rate_pct.toFixed(1)}%`}
            sub={`${summary.kpis.sla_enterprise_count} Enterprise · ${summary.kpis.sla_standard_count} Standard (${summary.kpis.sla_breach_count}/${summary.counts.active_orders} active)`}
            icon={<AlertTriangle className="h-4 w-4 text-orange-600" />}
            accent="bg-orange-50 ring-orange-100"
            onClick={() => {
              setExcType('SLA_BREACH');
              setTab('exceptions');
            }}
          />
          <KpiCard
            label="Overcharges Found"
            value={fmtUsd(summary.kpis.overcharges_usd)}
            sub={`${summary.kpis.overcharges_count} invoices above contract, duplicate, or cancelled`}
            icon={<Receipt className="h-4 w-4 text-amber-600" />}
            accent="bg-amber-50 ring-amber-100"
            onClick={() => {
              setExcType('BILLING_OVERCHARGE');
              setTab('exceptions');
            }}
          />
          <KpiCard
            label="Quarantined Records"
            value={String(summary.kpis.quarantined_open)}
            sub={
              summary.counts.quarantine_replayed > 0
                ? `Open · ${summary.counts.quarantine_replayed} edited & replayed`
                : 'Isolated safely — click to fix & replay'
            }
            icon={<AlertOctagon className="h-4 w-4 text-violet-600" />}
            accent="bg-violet-50 ring-violet-100"
            onClick={() => setTab('quarantine')}
          />
        </section>

        {/* Overview Charts + Top 3 Fixes */}
        <OverviewCharts
          summary={summary}
          onSelectExceptionType={(t) => {
            setExcType((prev) => (prev === t ? 'ALL' : t));
            setTab('exceptions');
          }}
          onSelectCarrier={(c) => {
            setCarrier((prev) => (prev === c ? 'ALL' : c));
            setTab('exceptions');
          }}
        />

        {/* Main Workspace Tabs */}
        <section className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 pb-0">
            <nav className="-mb-px flex flex-wrap gap-1">
              <TabButton
                active={tab === 'exceptions'}
                onClick={() => setTab('exceptions')}
                icon={<FileWarning className="h-4 w-4" />}
                label="Exceptions"
                badge={String(summary.counts.exceptions)}
              />
              <TabButton
                active={tab === 'quarantine'}
                onClick={() => setTab('quarantine')}
                icon={<AlertOctagon className="h-4 w-4" />}
                label="Quarantine"
                badge={String(summary.kpis.quarantined_open)}
                badgeTone={summary.kpis.quarantined_open > 0 ? 'rose' : 'emerald'}
              />
              <TabButton
                active={tab === 'diagnostics'}
                onClick={() => setTab('diagnostics')}
                icon={<MailCheck className="h-4 w-4" />}
                label="Diagnoses & Emails"
                badge={allVerified ? 'Verified' : 'Check'}
                badgeTone="emerald"
              />
              <TabButton
                active={tab === 'audit'}
                onClick={() => setTab('audit')}
                icon={<ClipboardList className="h-4 w-4" />}
                label="Audit Log & Batches"
                badge={String(auditItems.length)}
              />
            </nav>

            {tab === 'exceptions' && (
              <div className="pb-2 text-xs text-slate-500 tabular-nums">
                Showing <strong className="text-slate-800">{exceptions.length}</strong> exceptions ·{' '}
                <strong className="text-rose-700">{fmtUsd(filteredTotal)}</strong> filtered exposure
              </div>
            )}
          </div>

          {/* TAB 1: Exceptions Table */}
          {tab === 'exceptions' && (
            <div className="space-y-3">
              {/* Filter Bar */}
              <div className="flex flex-wrap items-center gap-2.5 rounded-xl border border-slate-200 bg-white p-3 shadow-xs">
                <div className="flex items-center gap-1.5 text-xs font-semibold text-slate-500">
                  <Filter className="h-3.5 w-3.5" />
                  Filters
                </div>

                <div className="relative flex-1 min-w-[200px]">
                  <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
                  <input
                    type="text"
                    value={search}
                    onChange={(e) => setSearch(e.target.value)}
                    placeholder="Search order ID, customer, invoice..."
                    className="w-full rounded-lg border border-slate-200 bg-slate-50 py-1.5 pl-8 pr-3 text-xs text-slate-900 placeholder:text-slate-400 focus:border-blue-500 focus:bg-white focus:outline-none focus:ring-2 focus:ring-blue-500/20"
                  />
                </div>

                <select
                  value={carrier}
                  onChange={(e) => setCarrier(e.target.value)}
                  className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 focus:border-blue-500 focus:outline-none"
                >
                  <option value="ALL">All Carriers</option>
                  {Object.entries(summary.carriers).map(([code, meta]) => (
                    <option key={code} value={code}>
                      {code} — {meta.name}
                    </option>
                  ))}
                </select>

                <select
                  value={tier}
                  onChange={(e) => setTier(e.target.value)}
                  className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 focus:border-blue-500 focus:outline-none"
                >
                  <option value="ALL">All Tiers</option>
                  <option value="Enterprise">Enterprise</option>
                  <option value="Standard">Standard</option>
                  <option value="Unknown">Unknown (Orphan)</option>
                </select>

                <select
                  value={excType}
                  onChange={(e) => setExcType(e.target.value)}
                  className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 focus:border-blue-500 focus:outline-none"
                >
                  <option value="ALL">All Exception Types</option>
                  <option value="SLA_BREACH">SLA Breach</option>
                  <option value="BILLING_OVERCHARGE">Billing Overcharge</option>
                  <option value="STALLED_SHIPMENT">Stalled Shipment</option>
                  <option value="ORPHAN_OR_CONFLICT">Orphan / Conflict</option>
                </select>

                <select
                  value={wfStatus}
                  onChange={(e) => setWfStatus(e.target.value)}
                  className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 focus:border-blue-500 focus:outline-none"
                >
                  <option value="ALL">All Statuses</option>
                  <option value="OPEN">Open</option>
                  <option value="DISPUTE_APPROVED">Dispute Approved</option>
                  <option value="ESCALATED">Escalated</option>
                  <option value="RESOLVED">Resolved</option>
                </select>

                {hasActiveFilters && (
                  <button
                    onClick={clearFilters}
                    className="inline-flex items-center gap-1 rounded-lg bg-slate-100 px-2.5 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-200"
                  >
                    <X className="h-3 w-3" />
                    Clear
                  </button>
                )}
              </div>

              {/* Exceptions Table */}
              <div className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-xs">
                <div className="overflow-x-auto">
                  <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
                    <thead className="bg-slate-50 text-[11px] font-semibold uppercase tracking-wide text-slate-500">
                      <tr>
                        <th className="px-4 py-3">Order / Ref</th>
                        <th className="px-4 py-3">Exception Type</th>
                        <th className="px-4 py-3">Customer / Tier</th>
                        <th className="px-4 py-3">Carrier</th>
                        <th className="px-4 py-3">Diagnosis Summary</th>
                        <th className="px-4 py-3">Status</th>
                        <th className="px-4 py-3 text-right">$ Impact</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {exceptions.length === 0 ? (
                        <tr>
                          <td colSpan={7} className="px-4 py-10 text-center text-slate-500">
                            <CheckCircle2 className="mx-auto mb-2 h-6 w-6 text-emerald-500" />
                            No exceptions match your current filters.
                          </td>
                        </tr>
                      ) : (
                        exceptions.map((e) => {
                          const meta = EXC_TYPE_META[e.exception_type];
                          const wf = WORKFLOW_META[e.workflow_status];
                          return (
                            <tr
                              key={e.exception_id}
                              onClick={() => openException(e.exception_id)}
                              className="cursor-pointer transition hover:bg-blue-50/50"
                            >
                              <td className="whitespace-nowrap px-4 py-3">
                                <div className="font-mono font-semibold text-slate-900">
                                  {e.order_id}
                                </div>
                                <div className="font-mono text-[10px] text-slate-400">
                                  {e.exception_id}
                                </div>
                              </td>
                              <td className="whitespace-nowrap px-4 py-3">
                                <span
                                  className={`inline-flex items-center rounded-md px-2 py-0.5 text-[11px] font-semibold ring-1 ring-inset ${meta.bg} ${meta.color} ${meta.ring}`}
                                >
                                  {meta.label}
                                </span>
                                <div className="mt-0.5 text-[10px] text-slate-400">
                                  {e.subtype.replace(/_/g, ' ')}
                                </div>
                              </td>
                              <td className="whitespace-nowrap px-4 py-3">
                                <div className="font-medium text-slate-800">{e.customer_name}</div>
                                <span
                                  className={`inline-block rounded px-1.5 py-0.5 text-[10px] font-semibold ${
                                    e.customer_tier === 'Enterprise'
                                      ? 'bg-indigo-50 text-indigo-700'
                                      : e.customer_tier === 'Standard'
                                      ? 'bg-slate-100 text-slate-600'
                                      : 'bg-violet-50 text-violet-700'
                                  }`}
                                >
                                  {e.customer_tier}
                                </span>
                              </td>
                              <td className="whitespace-nowrap px-4 py-3">
                                <span className="font-mono font-semibold text-slate-900">
                                  {e.carrier_code}
                                </span>
                                <div className="text-[10px] text-slate-400">{e.carrier_name}</div>
                              </td>
                              <td className="max-w-md px-4 py-3 text-slate-600">
                                <span className="line-clamp-2">{e.summary}</span>
                              </td>
                              <td className="whitespace-nowrap px-4 py-3">
                                <span
                                  className={`inline-flex items-center rounded-full px-2 py-0.5 text-[10px] font-semibold ring-1 ring-inset ${wf.cls}`}
                                >
                                  {wf.label}
                                </span>
                              </td>
                              <td className="whitespace-nowrap px-4 py-3 text-right">
                                <div className="font-mono text-sm font-bold text-slate-900 tabular-nums">
                                  {fmtUsd(e.dollar_impact_usd)}
                                </div>
                                <div className="text-[10px] font-semibold text-blue-600">
                                  Inspect →
                                </div>
                              </td>
                            </tr>
                          );
                        })
                      )}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          )}

          {/* TAB 2: Quarantine */}
          {tab === 'quarantine' && (
            <QuarantineTab items={quarantineItems} onReplay={handleReplayQuarantine} />
          )}

          {/* TAB 3: Diagnoses & Emails */}
          {tab === 'diagnostics' && (
            <DiagnosticsTab
              rootCauses={rootCauses}
              emails={emails}
              allVerified={allVerified}
              llmConfigured={llmConfigured}
              onRegenerate={handleRegenerateDiagnoses}
              onOpenException={(excId) => openException(excId)}
            />
          )}

          {/* TAB 4: Audit Log & Batches */}
          {tab === 'audit' && <AuditLogTab auditItems={auditItems} batches={batches} />}
        </section>
      </main>

      {/* Side-by-side 3-system reconciliation drawer */}
      <ExceptionDrawer
        detail={detail}
        loading={detailLoading}
        onClose={() => {
          setSelectedExcId(null);
          setDetail(null);
        }}
        onAction={handleAction}
        onOpenRelated={(excId) => openException(excId)}
      />
    </div>
  );
}

function KpiCard({
  label,
  value,
  sub,
  icon,
  accent,
  onClick,
}: {
  label: string;
  value: string;
  sub: string;
  icon: React.ReactNode;
  accent: string;
  onClick: () => void;
}) {
  return (
    <button
      onClick={onClick}
      className="group flex flex-col rounded-xl border border-slate-200 bg-white p-4 text-left shadow-xs transition hover:border-blue-300 hover:shadow-sm"
    >
      <div className="flex w-full items-center justify-between">
        <span className="text-xs font-semibold uppercase tracking-wide text-slate-500">
          {label}
        </span>
        <span className={`rounded-lg p-2 ring-1 ${accent}`}>{icon}</span>
      </div>
      <div className="mt-2 text-2xl font-bold tracking-tight text-slate-900 tabular-nums">
        {value}
      </div>
      <p className="mt-1 text-xs text-slate-500">{sub}</p>
    </button>
  );
}

function TabButton({
  active,
  onClick,
  icon,
  label,
  badge,
  badgeTone = 'slate',
}: {
  active: boolean;
  onClick: () => void;
  icon: React.ReactNode;
  label: string;
  badge: string;
  badgeTone?: 'slate' | 'rose' | 'emerald';
}) {
  const badgeCls =
    badgeTone === 'rose'
      ? 'bg-rose-100 text-rose-700'
      : badgeTone === 'emerald'
      ? 'bg-emerald-100 text-emerald-700'
      : 'bg-slate-100 text-slate-600';
  return (
    <button
      onClick={onClick}
      className={`inline-flex items-center gap-1.5 border-b-2 px-3 py-2.5 text-xs font-semibold transition ${
        active
          ? 'border-blue-600 text-blue-700'
          : 'border-transparent text-slate-500 hover:border-slate-300 hover:text-slate-800'
      }`}
    >
      {icon}
      {label}
      <span className={`rounded-full px-1.5 py-0.5 text-[10px] font-bold tabular-nums ${badgeCls}`}>
        {badge}
      </span>
    </button>
  );
}
