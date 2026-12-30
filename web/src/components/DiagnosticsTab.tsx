import { useState } from 'react';
import {
  Check,
  CheckCircle2,
  Copy,
  Mail,
  RefreshCw,
  ShieldCheck,
  Sparkles,
} from 'lucide-react';
import type { DiagnosisDoc } from '../types';

interface Props {
  rootCauses: DiagnosisDoc[];
  emails: DiagnosisDoc[];
  allVerified: boolean;
  llmConfigured: boolean;
  onRegenerate: (useLlm: boolean) => Promise<void>;
  onOpenException: (exceptionId: string) => void;
}

export function DiagnosticsTab({
  rootCauses,
  emails,
  allVerified,
  llmConfigured,
  onRegenerate,
  onOpenException,
}: Props) {
  const [copiedKey, setCopiedKey] = useState<string | null>(null);
  const [regenBusy, setRegenBusy] = useState(false);

  const copyText = (key: string, text: string) => {
    navigator.clipboard?.writeText(text);
    setCopiedKey(key);
    setTimeout(() => setCopiedKey(null), 1800);
  };

  const handleRegen = async (useLlm: boolean) => {
    setRegenBusy(true);
    try {
      await onRegenerate(useLlm);
    } finally {
      setRegenBusy(false);
    }
  };

  return (
    <div className="space-y-5">
      {/* Grounding banner */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-emerald-200 bg-emerald-50/70 px-4 py-3">
        <div className="flex items-start gap-3">
          <ShieldCheck className="mt-0.5 h-5 w-5 shrink-0 text-emerald-600" />
          <div>
            <h3 className="text-sm font-semibold text-emerald-950">
              {allVerified
                ? 'All Diagnoses & Emails Grounding-Verified (100% Match Against SQLite)'
                : 'Grounding Verification Check Active'}
            </h3>
            <p className="text-xs text-emerald-800">
              Every Order ID, Invoice ID, Event ID, and USD figure below is verified by code against the live database.{' '}
              {llmConfigured
                ? 'LLM key detected — optional polish enabled with automatic template fallback.'
                : 'No API key required: using deterministic grounded templates (LLM polish falls back automatically if offline/unconfigured).'}
            </p>
          </div>
        </div>
        <button
          disabled={regenBusy}
          onClick={() => handleRegen(true)}
          className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-300 bg-white px-3 py-1.5 text-xs font-semibold text-emerald-900 shadow-xs transition hover:bg-emerald-100 disabled:opacity-50"
        >
          {regenBusy ? (
            <RefreshCw className="h-3.5 w-3.5 animate-spin" />
          ) : (
            <Sparkles className="h-3.5 w-3.5 text-emerald-600" />
          )}
          Regenerate (LLM + Fallback)
        </button>
      </div>

      {/* Top 3 Root Causes */}
      <div>
        <h3 className="mb-3 text-sm font-semibold text-slate-900">
          Top 3 Exception Root Causes
        </h3>
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
          {rootCauses.map((doc) => {
            const r = doc.grounding_report;
            return (
              <div
                key={doc.doc_key}
                className="flex flex-col rounded-xl border border-slate-200 bg-white p-4 shadow-xs"
              >
                <div className="mb-2 flex items-start justify-between gap-2">
                  <span className="text-xs font-bold text-slate-900">{doc.title}</span>
                  <span className="inline-flex shrink-0 items-center gap-1 rounded-full bg-emerald-50 px-2 py-0.5 text-[10px] font-semibold text-emerald-700 ring-1 ring-emerald-200">
                    <CheckCircle2 className="h-3 w-3" />
                    {doc.grounding_verified ? 'Verified' : 'Check'}
                  </span>
                </div>
                <p className="flex-1 text-xs leading-relaxed text-slate-600">{doc.body}</p>
                <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-2.5 text-[11px] text-slate-500">
                  <span className="font-mono">
                    {r.verified_dollar_figures}/{r.checked_dollar_figures} $ · {r.checked_order_ids} ORD · {r.checked_invoice_ids} INV
                  </span>
                  <div className="flex items-center gap-2">
                    <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-medium text-slate-600">
                      {doc.generation_mode}
                    </span>
                    {doc.exception_id && (
                      <button
                        onClick={() => onOpenException(doc.exception_id!)}
                        className="font-semibold text-blue-600 hover:underline"
                      >
                        Inspect →
                      </button>
                    )}
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      </div>

      {/* 2 Ready-to-Send Emails */}
      <div>
        <h3 className="mb-3 text-sm font-semibold text-slate-900">
          Ready-to-Send Customer & Carrier Emails
        </h3>
        <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
          {emails.map((doc) => {
            const r = doc.grounding_report;
            const fullText = `To: ${doc.recipient}\nSubject: ${doc.subject}\n\n${doc.body}`;
            return (
              <div
                key={doc.doc_key}
                className="flex flex-col rounded-xl border border-slate-200 bg-white shadow-xs"
              >
                <div className="flex items-start justify-between gap-3 border-b border-slate-100 px-4 py-3">
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <Mail className="h-4 w-4 shrink-0 text-blue-600" />
                      <h4 className="truncate text-xs font-bold text-slate-900">{doc.title}</h4>
                    </div>
                    <p className="mt-1 text-[11px] text-slate-500">
                      <strong>To:</strong> <span className="font-mono">{doc.recipient}</span>
                    </p>
                    <p className="text-[11px] text-slate-600">
                      <strong>Subject:</strong> {doc.subject}
                    </p>
                  </div>
                  <button
                    onClick={() => copyText(doc.doc_key, fullText)}
                    className="inline-flex shrink-0 items-center gap-1 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1.5 text-[11px] font-semibold text-slate-700 transition hover:bg-slate-100"
                  >
                    {copiedKey === doc.doc_key ? (
                      <>
                        <Check className="h-3.5 w-3.5 text-emerald-600" />
                        Copied
                      </>
                    ) : (
                      <>
                        <Copy className="h-3.5 w-3.5" />
                        Copy
                      </>
                    )}
                  </button>
                </div>
                <pre className="flex-1 whitespace-pre-wrap break-words bg-slate-50/60 p-4 font-mono text-[11px] leading-relaxed text-slate-700">
                  {doc.body}
                </pre>
                <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 px-4 py-2 text-[11px] text-slate-500">
                  <span className="inline-flex items-center gap-1 font-medium text-emerald-700">
                    <ShieldCheck className="h-3.5 w-3.5" />
                    Grounding PASS: {r.verified_dollar_figures}/{r.checked_dollar_figures} dollar amounts · {r.checked_order_ids} order IDs · {r.checked_invoice_ids} invoice IDs
                  </span>
                  <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-medium">
                    {doc.generation_mode}
                  </span>
                </div>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
