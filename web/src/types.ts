export type ExceptionType =
  | 'SLA_BREACH'
  | 'BILLING_OVERCHARGE'
  | 'STALLED_SHIPMENT'
  | 'ORPHAN_OR_CONFLICT';

export type WorkflowStatus =
  | 'OPEN'
  | 'DISPUTE_APPROVED'
  | 'ESCALATED'
  | 'RESOLVED';

export interface SummaryResponse {
  as_of: string;
  counts: {
    erp_orders: number;
    active_orders: number;
    tracking_events: number;
    invoices: number;
    exceptions: number;
    quarantine_open: number;
    quarantine_replayed: number;
    deduplicated_rows: number;
  };
  kpis: {
    total_at_risk_usd: number;
    open_at_risk_usd: number;
    resolved_usd: number;
    sla_breach_rate_pct: number;
    sla_breach_count: number;
    sla_enterprise_count: number;
    sla_standard_count: number;
    overcharges_usd: number;
    overcharges_count: number;
    quarantined_open: number;
    stalled_count: number;
    orphan_conflict_count: number;
  };
  by_exception_type: Array<{
    type: ExceptionType;
    count: number;
    dollar_impact_usd: number;
  }>;
  by_carrier: Array<{
    carrier_code: string;
    carrier_name: string;
    count: number;
    dollar_impact_usd: number;
    sla_breaches: number;
    overcharges_usd: number;
  }>;
  by_tier: Array<{
    tier: string;
    count: number;
    dollar_impact_usd: number;
  }>;
  top_3_fixes: Array<{
    rank: number;
    key: string;
    title: string;
    category: string;
    monthly_impact_usd: number;
    affected_count: number;
    target_recovery_pct: number;
    estimated_monthly_savings_usd: number;
    action: string;
    evidence: string;
  }>;
  carriers: Record<string, { name: string; billing_email: string; ops_email: string }>;
  fx_rates: Record<string, number>;
  llm_configured: boolean;
}

export interface ExceptionItem {
  exception_id: string;
  order_id: string;
  exception_type: ExceptionType;
  subtype: string;
  severity: 'CRITICAL' | 'HIGH' | 'MEDIUM' | 'LOW';
  carrier_code: string;
  carrier_name: string;
  customer_tier: string;
  customer_name: string;
  dollar_impact_usd: number;
  summary: string;
  details: Record<string, unknown>;
  workflow_status: WorkflowStatus;
  detected_at: string;
  updated_at: string;
}

export interface ErpOrder {
  order_id: string;
  customer_name: string;
  customer_email: string;
  customer_tier: string;
  carrier_code: string;
  service_level: string;
  origin_hub: string;
  dest_hub: string;
  order_date_iso: string;
  promised_date_iso: string;
  order_value_orig: number;
  order_currency: string;
  order_value_usd: number;
  contracted_rate_usd: number;
  weight_kg: number;
  erp_status: string;
  raw_payload: Record<string, unknown>;
  batch_id: string;
}

export interface TrackingEvent {
  event_id: string;
  order_id: string;
  carrier_code: string;
  status: string;
  event_timestamp_iso: string;
  received_at_iso: string;
  location: string;
  notes: string;
  receipt_lag_hours: number;
  arrived_out_of_order: boolean;
  chronological_seq: number;
}

export interface InvoiceRecord {
  invoice_id: string;
  order_id: string;
  carrier_code: string;
  invoice_date_iso: string;
  amount_orig: number;
  currency: string;
  amount_usd: number;
  fx_rate_used: number;
  charge_type: string;
  notes: string;
}

export interface AuditEntry {
  audit_id: number;
  timestamp: string;
  actor: string;
  action: string;
  entity_type: string;
  entity_id: string;
  previous_state: string | null;
  new_state: string | null;
  note: string;
}

export interface ExceptionDetailResponse {
  exception: ExceptionItem;
  erp_order: ErpOrder | null;
  tracking_events: TrackingEvent[];
  invoices: InvoiceRecord[];
  related_exceptions: Array<{
    exception_id: string;
    exception_type: ExceptionType;
    subtype: string;
    dollar_impact_usd: number;
    workflow_status: WorkflowStatus;
  }>;
  audit_history: AuditEntry[];
}

export interface QuarantineItem {
  quarantine_id: number;
  source_system: 'ERP' | 'TRACKING' | 'BILLING';
  batch_id: string;
  record_ref: string;
  reason: string;
  error_field: string;
  raw_payload: string;
  raw_payload_obj: Record<string, unknown>;
  edited_payload_obj: Record<string, unknown> | null;
  status: 'OPEN' | 'REPLAYED';
  replayed_at: string | null;
  created_at: string;
}

export interface GroundingReport {
  verified: boolean;
  checked_order_ids: number;
  checked_invoice_ids: number;
  checked_event_ids: number;
  checked_dollar_figures: number;
  verified_dollar_figures: number;
  unknown_order_ids: string[];
  unknown_invoice_ids: string[];
  unknown_event_ids: string[];
  unmatched_dollars: string[];
}

export interface DiagnosisDoc {
  doc_key: string;
  doc_type: string;
  title: string;
  exception_id: string | null;
  recipient: string | null;
  subject: string | null;
  body: string;
  generation_mode: string;
  grounding_verified: boolean;
  grounding_report: GroundingReport;
  updated_at: string;
}

export interface BatchRecord {
  batch_id: string;
  source_system: string;
  filename: string;
  content_hash: string;
  total_rows: number;
  inserted_rows: number;
  deduplicated_rows: number;
  quarantined_rows: number;
  replay_count: number;
  schema_mappings: Record<string, string>;
  ingested_at: string;
}
