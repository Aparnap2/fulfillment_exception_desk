import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Activity, Database, FileSearch, GitBranch, ShieldCheck } from "lucide-react";
import { getJson } from "../../lib/apiClient";
import { formatDateTime } from "../../lib/statusUtils";
import type { AgentEvent, InvestigationExplorerData } from "../../types/api";

type ExplorerTab = "timeline" | "flow" | "retrieval" | "citations" | "traces";

export function InvestigationExplorerTabs({
  caseId,
  liveEvents,
}: {
  caseId: string;
  liveEvents: AgentEvent[];
}) {
  const [tab, setTab] = useState<ExplorerTab>("timeline");
  const [expandedStepId, setExpandedStepId] = useState<string | null>(null);

  const { data } = useQuery({
    queryKey: ["agent-explorer", caseId],
    queryFn: () => getJson<InvestigationExplorerData>(`/api/v1/cases/${caseId}/agent/explorer`),
    enabled: Boolean(caseId),
  });

  const latestRun = data?.runs[0];
  const events = liveEvents.length > 0 ? liveEvents : (data?.events ?? []);

  const tabs: Array<{ id: ExplorerTab; label: string; icon: typeof Activity }> = [
    { id: "timeline", label: "Live Timeline", icon: Activity },
    { id: "flow", label: "Agent Flow", icon: GitBranch },
    { id: "retrieval", label: "Retrieval", icon: FileSearch },
    { id: "citations", label: "Citations", icon: ShieldCheck },
    { id: "traces", label: "Traces & Txns", icon: Database },
  ];

  return (
    <section className="bg-white rounded-lg border border-slate-200 p-4 shadow-xs space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 pb-2">
        <h2 className="text-sm font-semibold text-slate-900">Agent Investigation Explorer</h2>
        <div className="flex flex-wrap gap-1">
          {tabs.map((t) => {
            const Icon = t.icon;
            return (
              <button
                key={t.id}
                type="button"
                onClick={() => setTab(t.id)}
                className={`inline-flex items-center gap-1 px-2.5 py-1 rounded text-xs font-medium transition-colors ${
                  tab === t.id
                    ? "bg-indigo-600 text-white"
                    : "bg-slate-100 text-slate-700 hover:bg-slate-200"
                }`}
              >
                <Icon className="w-3 h-3" />
                {t.label}
              </button>
            );
          })}
        </div>
      </div>

      {tab === "timeline" && (
        <div className="space-y-2 text-xs">
          {events.length === 0 ? (
            <p className="text-slate-500">No persisted agent events yet.</p>
          ) : (
            <div className="space-y-1.5 max-h-72 overflow-y-auto pr-1">
              {events.map((ev) => (
                <div key={ev.id} className="rounded border border-slate-200 bg-slate-50 p-2">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono font-semibold text-indigo-700">
                      #{ev.sequence_number} {ev.event_type}
                    </span>
                    <span className="text-[10px] text-slate-500">{formatDateTime(ev.occurred_at)}</span>
                  </div>
                  {Object.keys(ev.payload_json).length > 0 && (
                    <div className="mt-1 text-[11px] text-slate-600 font-mono break-all">
                      {JSON.stringify(ev.payload_json)}
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
          {latestRun && latestRun.steps.length > 0 && (
            <div className="pt-2 border-t border-slate-100 space-y-1">
              <div className="font-semibold text-slate-800">Expandable Tool Executions</div>
              {latestRun.steps.map((s) => {
                const isOpen = expandedStepId === s.id;
                return (
                  <div key={s.id} className="border border-slate-200 rounded p-2">
                    <button
                      type="button"
                      onClick={() => setExpandedStepId(isOpen ? null : s.id)}
                      className="w-full flex items-center justify-between text-left"
                    >
                      <span className="font-mono font-medium text-slate-900">
                        #{s.step_number} {s.tool_name || s.decision_category}
                      </span>
                      <span className="text-[11px] text-slate-500">
                        {s.outcome} &middot; {s.duration_ms}ms
                      </span>
                    </button>
                    {isOpen && s.result_summary && (
                      <pre className="mt-2 p-2 rounded bg-slate-900 text-slate-100 text-[10px] overflow-x-auto">
                        {s.result_summary}
                      </pre>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}

      {tab === "flow" && (
        <div className="space-y-3 text-xs">
          {!latestRun ? (
            <p className="text-slate-500">No agent run flow recorded yet.</p>
          ) : (
            <>
              <div className="grid grid-cols-2 gap-2 bg-slate-50 p-2.5 rounded border border-slate-200">
                <div>
                  <span className="text-slate-500">Mode:</span>{" "}
                  <span className="font-mono font-semibold">{latestRun.execution_mode}</span>
                </div>
                <div>
                  <span className="text-slate-500">Model:</span>{" "}
                  <span className="font-mono">{latestRun.model_name || "rule_planner"}</span>
                </div>
                <div>
                  <span className="text-slate-500">Prompt:</span> {latestRun.prompt_version || "v1.5"}
                </div>
                <div>
                  <span className="text-slate-500">Checkpoint:</span> v{latestRun.checkpoint_version ?? 1}
                </div>
              </div>
              {latestRun.current_hypothesis && (
                <div className="p-2.5 rounded bg-indigo-50 border border-indigo-100 text-indigo-950">
                  <span className="font-semibold">Hypothesis:</span> {latestRun.current_hypothesis}
                </div>
              )}
              {latestRun.current_plan_json && latestRun.current_plan_json.length > 0 && (
                <div>
                  <div className="font-semibold text-slate-800 mb-1">Active Plan</div>
                  <ol className="list-decimal list-inside space-y-1 text-slate-700">
                    {latestRun.current_plan_json.map((step, i) => (
                      <li key={i}>{step}</li>
                    ))}
                  </ol>
                </div>
              )}
              {latestRun.stopping_reason && (
                <div className="text-slate-600">
                  <span className="font-semibold">Stopping Reason:</span> {latestRun.stopping_reason}
                </div>
              )}
            </>
          )}
        </div>
      )}

      {tab === "retrieval" && (
        <div className="space-y-3 text-xs">
          {!data || data.retrieval_runs.length === 0 ? (
            <p className="text-slate-500">
              No hybrid retrieval runs executed yet (invoked when the agent calls search_evidence).
            </p>
          ) : (
            data.retrieval_runs.map((rr) => (
              <div key={rr.id} className="border border-slate-200 rounded p-2.5 space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-semibold text-slate-900">Query: &ldquo;{rr.query}&rdquo;</span>
                  <span className="text-[11px] font-mono text-slate-600">
                    {rr.lexical_retriever} + {rr.embedding_model} ({rr.latency_ms}ms)
                  </span>
                </div>
                <table className="w-full text-[11px]">
                  <thead className="bg-slate-50 text-slate-500">
                    <tr>
                      <th className="text-left p-1.5">Candidate</th>
                      <th className="text-right p-1.5">FTS Rank</th>
                      <th className="text-right p-1.5">Vector Rank</th>
                      <th className="text-right p-1.5">RRF Score</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {rr.candidates.map((cand) => (
                      <tr key={cand.id}>
                        <td className="p-1.5 font-mono">{cand.title}</td>
                        <td className="p-1.5 text-right">{cand.lexical_rank ?? "—"}</td>
                        <td className="p-1.5 text-right">{cand.vector_rank ?? "—"}</td>
                        <td className="p-1.5 text-right font-semibold">{cand.rrf_score.toFixed(4)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ))
          )}
        </div>
      )}

      {tab === "citations" && (
        <div className="space-y-3 text-xs">
          {!data || data.findings.length === 0 ? (
            <p className="text-slate-500">No structured findings &amp; citations persisted yet.</p>
          ) : (
            data.findings.map((f) => (
              <div key={f.id} className="border border-slate-200 rounded p-2.5 space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-semibold text-slate-900">{f.statement}</span>
                  <span className="px-1.5 py-0.5 rounded bg-slate-100 font-mono text-[10px]">
                    {f.provenance} &middot; {f.verification_status}
                  </span>
                </div>
                {f.citations.length > 0 && (
                  <div className="pl-2 border-l-2 border-indigo-200 space-y-1">
                    {f.citations.map((cit) => (
                      <div key={cit.id} className="text-[11px] text-slate-600">
                        <span className="font-mono text-indigo-700">
                          {cit.source_type} ({cit.source_id})
                        </span>{" "}
                        [{cit.provenance} / {cit.verification_status}]: &ldquo;{cit.value_snapshot}&rdquo;
                      </div>
                    ))}
                  </div>
                )}
              </div>
            ))
          )}
        </div>
      )}

      {tab === "traces" && (
        <div className="space-y-3 text-xs">
          <div>
            <div className="font-semibold text-slate-800 mb-1">
              OpenTelemetry Trace Waterfall ({data?.trace_spans.length ?? 0} spans)
            </div>
            {!data || data.trace_spans.length === 0 ? (
              <p className="text-slate-500">No OpenTelemetry spans persisted yet.</p>
            ) : (
              <div className="space-y-1 max-h-48 overflow-y-auto">
                {data.trace_spans.map((sp) => (
                  <div
                    key={sp.id}
                    className="flex items-center justify-between gap-2 bg-slate-50 rounded px-2 py-1"
                  >
                    <div>
                      <span className="font-mono font-semibold text-slate-800">
                        {sp.operation_name}
                      </span>{" "}
                      <span className="text-[10px] font-mono text-slate-400">
                        trace:{sp.trace_id.slice(0, 8)} span:{sp.span_id.slice(0, 8)}
                      </span>
                    </div>
                    <span className="font-mono text-[11px] text-slate-700">
                      {sp.duration_ms}ms ({sp.status})
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>
          <div>
            <div className="font-semibold text-slate-800 mb-1">
              Business Transactions ({data?.business_transactions.length ?? 0})
            </div>
            {!data || data.business_transactions.length === 0 ? (
              <p className="text-slate-500">No domain transactions recorded yet.</p>
            ) : (
              <div className="space-y-1">
                {data.business_transactions.map((tx) => (
                  <div
                    key={tx.id}
                    className="flex items-center justify-between bg-slate-50 rounded px-2 py-1 font-mono text-[11px]"
                  >
                    <span>
                      {tx.operation} ({tx.actor_type})
                    </span>
                    <span className="text-slate-600">{tx.status}</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}
    </section>
  );
}
