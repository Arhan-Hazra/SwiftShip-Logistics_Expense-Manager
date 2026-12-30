import type {
  AuditEntry,
  BatchRecord,
  DiagnosisDoc,
  ExceptionDetailResponse,
  ExceptionItem,
  QuarantineItem,
  SummaryResponse,
} from './types';

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    headers: { 'Content-Type': 'application/json', ...(init?.headers || {}) },
    ...init,
  });
  if (!res.ok) {
    const errText = await res.text();
    throw new Error(errText || `HTTP ${res.status}`);
  }
  return res.json() as Promise<T>;
}

export const api = {
  getSummary: () => request<SummaryResponse>('/api/summary'),

  getExceptions: (params: {
    carrier?: string;
    tier?: string;
    exception_type?: string;
    status?: string;
    search?: string;
  }) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v && v !== 'ALL') qs.set(k, v);
    });
    const suffix = qs.toString() ? `?${qs.toString()}` : '';
    return request<{ items: ExceptionItem[]; count: number; filtered_total_usd: number }>(
      `/api/exceptions${suffix}`
    );
  },

  getExceptionDetail: (exceptionId: string) =>
    request<ExceptionDetailResponse>(`/api/exceptions/${encodeURIComponent(exceptionId)}`),

  applyAction: (
    exceptionId: string,
    payload: { action: string; actor: string; note: string }
  ) =>
    request<{ ok: boolean; new_state: string; summary: SummaryResponse }>(
      `/api/exceptions/${encodeURIComponent(exceptionId)}/action`,
      { method: 'POST', body: JSON.stringify(payload) }
    ),

  getQuarantine: () =>
    request<{ items: QuarantineItem[]; open_count: number; replayed_count: number }>(
      '/api/quarantine'
    ),

  replayQuarantine: (
    quarantineId: number,
    editedPayload: Record<string, unknown>,
    actor = 'Ops Analyst'
  ) =>
    request<{
      ok: boolean;
      error?: string;
      error_field?: string;
      replayed_ref?: string;
      summary?: SummaryResponse;
    }>(`/api/quarantine/${quarantineId}/replay`, {
      method: 'POST',
      body: JSON.stringify({ edited_payload: editedPayload, actor }),
    }),

  getDiagnoses: () =>
    request<{
      root_causes: DiagnosisDoc[];
      emails: DiagnosisDoc[];
      all_verified: boolean;
      llm_configured: boolean;
    }>('/api/diagnoses'),

  regenerateDiagnoses: (useLlm: boolean) =>
    request<{
      root_causes: DiagnosisDoc[];
      emails: DiagnosisDoc[];
      all_verified: boolean;
      llm_configured: boolean;
    }>('/api/diagnoses/regenerate', {
      method: 'POST',
      body: JSON.stringify({ use_llm: useLlm }),
    }),

  getAuditLog: () => request<{ items: AuditEntry[] }>('/api/audit-log'),

  getBatches: () => request<{ items: BatchRecord[] }>('/api/batches'),

  simulateDirtyFeed: () =>
    request<{
      ingest: {
        schema_drift_detected: Record<string, string>;
        totals: { inserted: number; deduplicated: number; quarantined: number };
      };
      summary: SummaryResponse;
    }>('/api/simulate-dirty-feed', { method: 'POST' }),

  reconcile: () => request<{ summary: SummaryResponse }>('/api/reconcile', { method: 'POST' }),

  resetDemo: () => request<{ ok: boolean; summary: SummaryResponse }>('/api/reset-demo', { method: 'POST' }),
};

export function fmtUsd(n: number | undefined | null): string {
  const val = Number(n ?? 0);
  return new Intl.NumberFormat('en-US', {
    style: 'currency',
    currency: 'USD',
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(val);
}

export function fmtTs(iso: string | null | undefined): string {
  if (!iso) return '—';
  return iso.replace('T', ' ').replace(':00Z', ' UTC').replace('Z', ' UTC');
}

export const EXC_TYPE_META: Record<
  string,
  { label: string; short: string; color: string; bg: string; ring: string; bar: string }
> = {
  SLA_BREACH: {
    label: 'SLA Breach',
    short: 'SLA Breach',
    color: 'text-rose-700',
    bg: 'bg-rose-50',
    ring: 'ring-rose-200',
    bar: '#E11D48',
  },
  BILLING_OVERCHARGE: {
    label: 'Billing Overcharge',
    short: 'Overcharge',
    color: 'text-amber-800',
    bg: 'bg-amber-50',
    ring: 'ring-amber-200',
    bar: '#D97706',
  },
  STALLED_SHIPMENT: {
    label: 'Stalled Shipment',
    short: 'Stalled',
    color: 'text-orange-700',
    bg: 'bg-orange-50',
    ring: 'ring-orange-200',
    bar: '#EA580C',
  },
  ORPHAN_OR_CONFLICT: {
    label: 'Orphan / Conflict',
    short: 'Orphan/Conflict',
    color: 'text-violet-700',
    bg: 'bg-violet-50',
    ring: 'ring-violet-200',
    bar: '#7C3AED',
  },
};

export const WORKFLOW_META: Record<
  string,
  { label: string; cls: string }
> = {
  OPEN: { label: 'Open', cls: 'bg-slate-100 text-slate-700 ring-slate-200' },
  DISPUTE_APPROVED: { label: 'Dispute Approved', cls: 'bg-blue-50 text-blue-700 ring-blue-200' },
  ESCALATED: { label: 'Escalated', cls: 'bg-rose-50 text-rose-700 ring-rose-200' },
  RESOLVED: { label: 'Resolved', cls: 'bg-emerald-50 text-emerald-700 ring-emerald-200' },
};
