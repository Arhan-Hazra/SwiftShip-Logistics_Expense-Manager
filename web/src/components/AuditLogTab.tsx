import { Database, GitCompare, History } from 'lucide-react';
import type { AuditEntry, BatchRecord } from '../types';
import { fmtTs } from '../api';

interface Props {
  auditItems: AuditEntry[];
  batches: BatchRecord[];
}

export function AuditLogTab({ auditItems, batches }: Props) {
  return (
    <div className="grid grid-cols-1 gap-5 xl:grid-cols-12">
      {/* Ingestion Batches & Schema Drift Log */}
      <div className="xl:col-span-6 overflow-hidden rounded-xl border border-slate-200 bg-white shadow-xs">
        <div className="flex items-center gap-2 border-b border-slate-100 px-4 py-3">
          <Database className="h-4 w-4 text-blue-600" />
          <div>
            <h3 className="text-sm font-semibold text-slate-900">
              Ingestion Batches & Idempotency Log
            </h3>
            <p className="text-xs text-slate-500">
              Safe to re-run: duplicate rows are ignored and schema drift columns auto-mapped.
            </p>
          </div>
        </div>
        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-slate-100 text-left text-xs">
            <thead className="bg-slate-50 text-[11px] font-semibold uppercase tracking-wide text-slate-500">
              <tr>
                <th className="px-4 py-2.5">Batch</th>
                <th className="px-4 py-2.5">Source</th>
                <th className="px-4 py-2.5 text-right">Ins</th>
                <th className="px-4 py-2.5 text-right">Dedup</th>
                <th className="px-4 py-2.5 text-right">Quar</th>
                <th className="px-4 py-2.5">Schema Drift</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {batches.map((b) => {
                const maps = Object.entries(b.schema_mappings || {});
                return (
                  <tr key={b.batch_id} className="hover:bg-slate-50/70">
                    <td className="px-4 py-2.5">
                      <div className="font-mono font-semibold text-slate-900">{b.batch_id}</div>
                      <div className="text-[10px] text-slate-400">{b.filename}</div>
                    </td>
                    <td className="px-4 py-2.5">
                      <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-semibold text-slate-700">
                        {b.source_system}
                      </span>
                    </td>
                    <td className="px-4 py-2.5 text-right font-mono text-emerald-700 tabular-nums">
                      {b.inserted_rows}
                    </td>
                    <td className="px-4 py-2.5 text-right font-mono text-slate-600 tabular-nums">
                      {b.deduplicated_rows}
                      {b.replay_count > 0 && (
                        <div className="text-[10px] text-blue-600">+{b.replay_count}x rerun</div>
                      )}
                    </td>
                    <td className="px-4 py-2.5 text-right font-mono text-rose-700 tabular-nums">
                      {b.quarantined_rows}
                    </td>
                    <td className="px-4 py-2.5">
                      {maps.length === 0 ? (
                        <span className="text-[11px] text-slate-400">Canonical</span>
                      ) : (
                        <div className="flex flex-wrap gap-1">
                          {maps.slice(0, 4).map(([orig, canon]) => (
                            <span
                              key={orig}
                              className="inline-flex items-center gap-0.5 rounded bg-indigo-50 px-1.5 py-0.5 font-mono text-[10px] text-indigo-700 ring-1 ring-indigo-200"
                            >
                              <GitCompare className="h-2.5 w-2.5" />
                              {orig}→{canon}
                            </span>
                          ))}
                          {maps.length > 4 && (
                            <span className="rounded bg-indigo-50 px-1.5 py-0.5 text-[10px] font-semibold text-indigo-700">
                              +{maps.length - 4} more
                            </span>
                          )}
                        </div>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>

      {/* Audit Log */}
      <div className="xl:col-span-6 overflow-hidden rounded-xl border border-slate-200 bg-white shadow-xs">
        <div className="flex items-center gap-2 border-b border-slate-100 px-4 py-3">
          <History className="h-4 w-4 text-slate-700" />
          <div>
            <h3 className="text-sm font-semibold text-slate-900">
              Workflow Audit Log
            </h3>
            <p className="text-xs text-slate-500">
              Every dispute approval, escalation, resolution, replay, and dirty feed push.
            </p>
          </div>
        </div>
        {auditItems.length === 0 ? (
          <div className="p-8 text-center text-xs text-slate-500">
            No workflow actions recorded yet. Open any exception to click <strong>Approve Dispute</strong>, <strong>Escalate</strong>, or <strong>Mark Resolved</strong> — or click <strong>Simulate Dirty Feed</strong> above.
          </div>
        ) : (
          <div className="max-h-[420px] divide-y divide-slate-100 overflow-y-auto">
            {auditItems.map((a) => (
              <div key={a.audit_id} className="px-4 py-3 text-xs hover:bg-slate-50/70">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span className="rounded bg-slate-900 px-1.5 py-0.5 text-[10px] font-semibold text-white">
                      {a.action}
                    </span>
                    <span className="font-mono font-medium text-slate-800">{a.entity_id}</span>
                    {a.new_state && (
                      <span className="text-[11px] text-slate-500">
                        {a.previous_state ? `${a.previous_state} → ` : ''}
                        <strong className="text-slate-700">{a.new_state}</strong>
                      </span>
                    )}
                  </div>
                  <span className="font-mono text-[10px] text-slate-400">
                    {a.actor} · {fmtTs(a.timestamp)}
                  </span>
                </div>
                <p className="mt-1 text-[11px] text-slate-600">{a.note}</p>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
