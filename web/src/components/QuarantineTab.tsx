import { useState } from 'react';
import { AlertOctagon, CheckCircle2, Edit3, Play, X } from 'lucide-react';
import type { QuarantineItem } from '../types';
import { fmtTs } from '../api';

interface Props {
  items: QuarantineItem[];
  onReplay: (
    quarantineId: number,
    payload: Record<string, unknown>
  ) => Promise<{ ok: boolean; error?: string; replayed_ref?: string }>;
}

export function QuarantineTab({ items, onReplay }: Props) {
  const [editing, setEditing] = useState<QuarantineItem | null>(null);
  const [jsonText, setJsonText] = useState('');
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const openEditor = (item: QuarantineItem) => {
    setEditing(item);
    setJsonText(JSON.stringify(item.raw_payload_obj, null, 2));
    setErrorMsg(null);
  };

  const handleSubmit = async () => {
    if (!editing) return;
    setErrorMsg(null);
    let parsed: Record<string, unknown>;
    try {
      parsed = JSON.parse(jsonText);
    } catch {
      setErrorMsg('Invalid JSON syntax. Please check quotes, commas, and braces.');
      return;
    }

    setSubmitting(true);
    try {
      const res = await onReplay(editing.quarantine_id, parsed);
      if (!res.ok) {
        setErrorMsg(res.error || 'Validation failed. Please fix the highlighted field.');
      } else {
        setEditing(null);
      }
    } catch (e) {
      setErrorMsg(e instanceof Error ? e.message : 'Replay failed');
    } finally {
      setSubmitting(false);
    }
  };

  const openCount = items.filter((i) => i.status === 'OPEN').length;
  const replayedCount = items.filter((i) => i.status === 'REPLAYED').length;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white px-4 py-3 shadow-xs">
        <div>
          <h3 className="text-sm font-semibold text-slate-900">
            Quarantine Queue — Nothing Is Ever Dropped
          </h3>
          <p className="text-xs text-slate-500">
            Malformed ERP, webhook, and invoice records are isolated with the exact error reason. Fix any field and replay straight into the live pipeline.
          </p>
        </div>
        <div className="flex items-center gap-2 text-xs font-semibold">
          <span className="rounded-full bg-rose-50 px-2.5 py-1 text-rose-700 ring-1 ring-rose-200 tabular-nums">
            {openCount} Open
          </span>
          <span className="rounded-full bg-emerald-50 px-2.5 py-1 text-emerald-700 ring-1 ring-emerald-200 tabular-nums">
            {replayedCount} Replayed
          </span>
        </div>
      </div>

      <div className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-xs">
        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
            <thead className="bg-slate-50 text-[11px] font-semibold uppercase tracking-wide text-slate-500">
              <tr>
                <th className="px-4 py-3">ID</th>
                <th className="px-4 py-3">Source</th>
                <th className="px-4 py-3">Record Ref</th>
                <th className="px-4 py-3">Bad Field</th>
                <th className="px-4 py-3">Exact Quarantine Reason</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {items.map((item) => (
                <tr key={item.quarantine_id} className="hover:bg-slate-50/70">
                  <td className="whitespace-nowrap px-4 py-3 font-mono text-slate-500">Q-{item.quarantine_id}</td>
                  <td className="whitespace-nowrap px-4 py-3">
                    <span className="rounded bg-slate-100 px-2 py-0.5 text-[11px] font-semibold text-slate-700">
                      {item.source_system}
                    </span>
                  </td>
                  <td className="whitespace-nowrap px-4 py-3 font-mono font-medium text-slate-900">
                    {item.record_ref}
                  </td>
                  <td className="whitespace-nowrap px-4 py-3 font-mono text-rose-700">{item.error_field || '—'}</td>
                  <td className="max-w-sm px-4 py-3 text-slate-700">{item.reason}</td>
                  <td className="px-4 py-3">
                    {item.status === 'OPEN' ? (
                      <span className="inline-flex items-center gap-1 rounded-full bg-rose-50 px-2 py-0.5 text-[11px] font-semibold text-rose-700 ring-1 ring-rose-200">
                        <AlertOctagon className="h-3 w-3" />
                        Open
                      </span>
                    ) : (
                      <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2 py-0.5 text-[11px] font-semibold text-emerald-700 ring-1 ring-emerald-200">
                        <CheckCircle2 className="h-3 w-3" />
                        Replayed
                      </span>
                    )}
                  </td>
                  <td className="px-4 py-3 text-right">
                    {item.status === 'OPEN' ? (
                      <button
                        onClick={() => openEditor(item)}
                        className="inline-flex items-center gap-1 rounded-lg bg-slate-900 px-2.5 py-1.5 text-[11px] font-semibold text-white transition hover:bg-blue-600"
                      >
                        <Edit3 className="h-3 w-3" />
                        Edit & Replay
                      </button>
                    ) : (
                      <span className="text-[11px] text-slate-400">
                        {fmtTs(item.replayed_at)}
                      </span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Inline Edit & Replay Modal */}
      {editing && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
          <div
            className="absolute inset-0 bg-slate-900/40 backdrop-blur-[1px]"
            onClick={() => setEditing(null)}
          />
          <div className="relative z-10 w-full max-w-2xl rounded-2xl bg-white shadow-2xl">
            <div className="flex items-start justify-between border-b border-slate-200 px-5 py-4">
              <div>
                <h4 className="text-sm font-bold text-slate-900">
                  Edit & Replay Quarantined Record (Q-{editing.quarantine_id})
                </h4>
                <p className="mt-0.5 text-xs text-rose-700">
                  <strong>Reason:</strong> {editing.reason}
                </p>
              </div>
              <button
                onClick={() => setEditing(null)}
                className="rounded-lg p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="space-y-3 p-5">
              <div className="rounded-lg bg-blue-50 px-3 py-2 text-xs text-blue-800">
                Fix <code className="font-mono font-semibold">{editing.error_field}</code> below (e.g., valid carrier <code>FDX</code>/<code>UPS</code>/<code>DHL</code>/<code>RGL</code>, ISO date <code>2026-12-22</code>, valid status <code>InTransit</code>, or positive amount) and click <strong>Validate & Replay</strong>.
              </div>
              <textarea
                value={jsonText}
                onChange={(e) => setJsonText(e.target.value)}
                rows={14}
                spellCheck={false}
                className="w-full rounded-xl border border-slate-300 bg-slate-950 p-3.5 font-mono text-xs leading-relaxed text-emerald-300 focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-500/30"
              />
              {errorMsg && (
                <div className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs font-medium text-rose-700">
                  {errorMsg}
                </div>
              )}
            </div>
            <div className="flex items-center justify-end gap-2 border-t border-slate-200 px-5 py-3.5">
              <button
                onClick={() => setEditing(null)}
                className="rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
              >
                Cancel
              </button>
              <button
                disabled={submitting}
                onClick={handleSubmit}
                className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 px-4 py-2 text-xs font-semibold text-white shadow-xs hover:bg-blue-700 disabled:opacity-50"
              >
                <Play className="h-3.5 w-3.5" />
                {submitting ? 'Replaying & Reconciling...' : 'Validate & Replay'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
