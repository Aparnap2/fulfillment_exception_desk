import { useQuery } from "@tanstack/react-query";
import { Activity, Bot, CheckCircle2, ShieldCheck, Sparkles } from "lucide-react";
import { Link } from "react-router-dom";
import { StatusBadge } from "../../components/StatusBadge";
import { getJson } from "../../lib/apiClient";
import type { AdapterStatus, CommandCenterData, DashboardData } from "../../types/api";

export function AgentCommandCenterPage() {
  const { data: cc, isLoading, isError, error } = useQuery({
    queryKey: ["agent-command-center"],
    queryFn: () => getJson<CommandCenterData>("/api/v1/agent/command-center"),
    refetchInterval: 5000,
  });

  const { data: dashboard } = useQuery({
    queryKey: ["dashboard"],
    queryFn: () => getJson<DashboardData>("/api/v1/dashboard"),
  });

  const { data: ready } = useQuery({
    queryKey: ["system-ready"],
    queryFn: () => getJson<{ status: string; checks: Record<string, string> }>("/ready"),
  });

  const { data: integrations } = useQuery({
    queryKey: ["integrations-status"],
    queryFn: () => getJson<AdapterStatus[]>("/api/v1/integrations/status"),
  });

  if (isLoading) {
    return (
      <div className="space-y-4">
        <h1 className="text-2xl font-semibold text-slate-900">Operations Command Center</h1>
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
          {Array.from({ length: 8 }).map((_, idx) => (
            <div key={idx} className="h-24 bg-white rounded-lg border border-slate-200 animate-pulse" />
          ))}
        </div>
      </div>
    );
  }

  if (isError || !cc) {
    return (
      <div className="rounded-lg border border-rose-200 bg-rose-50 p-4 text-rose-800">
        <h2 className="font-semibold">Failed to load Operations Command Center</h2>
        <p className="text-sm mt-1">{error instanceof Error ? error.message : "Unknown error"}</p>
      </div>
    );
  }

  const m = cc.metrics;
  const kpis = [
    { label: "Active Investigations", value: m.active_investigations },
    { label: "Agents Working", value: m.running_agents, accent: m.running_agents > 0 },
    { label: "Awaiting Evidence", value: m.waiting_for_external_evidence },
    { label: "Approvals Required", value: m.pending_human_approvals, accent: m.pending_human_approvals > 0 },
    { label: "Completed Runs", value: m.completed_investigations },
    { label: "Failed / Timed Out", value: m.failed_investigations, danger: m.failed_investigations > 0 },
    { label: "Measured LLM Cost", value: `$${m.total_cost_usd}` },
    { label: "Avg Investigation", value: `${m.avg_duration_seconds}s` },
  ];

  const allProvidersHealthy = integrations ? integrations.every((i) => i.healthy) : false;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2">
            <Bot className="w-6 h-6 text-indigo-600" />
            <h1 className="text-2xl font-semibold text-slate-900">Operations Command Center</h1>
          </div>
          <p className="text-sm text-slate-500 mt-0.5">
            Fulfillment intelligence &middot; Autonomous investigation workload &amp; human supervision
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Link
            to="/approvals"
            className="inline-flex items-center gap-1.5 rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800"
          >
            <ShieldCheck className="w-4 h-4 text-amber-400" />
            Approval Center ({m.pending_human_approvals})
          </Link>
        </div>
      </div>

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        {kpis.map((kpi) => (
          <div key={kpi.label} className="bg-white rounded-lg border border-slate-200 p-4">
            <div className="text-xs font-medium text-slate-500 uppercase tracking-wide">{kpi.label}</div>
            <div
              className={`mt-2 text-2xl font-semibold ${
                kpi.danger
                  ? "text-rose-600"
                  : kpi.accent
                    ? "text-indigo-600"
                    : "text-slate-900"
              }`}
            >
              {kpi.value}
            </div>
          </div>
        ))}
      </div>

      <div className="bg-white rounded-lg border border-slate-200 p-4">
        <div className="flex flex-wrap items-center justify-between gap-4 text-xs">
          <div className="flex items-center gap-2 font-semibold text-slate-800">
            <Activity className="w-4 h-4 text-indigo-600" />
            Agent Runtime &amp; Platform Health
          </div>
          <div className="flex flex-wrap items-center gap-4">
            <span>
              Model availability:{" "}
              <span className="font-semibold text-emerald-700">
                {ready?.checks?.llm_circuit_breaker === "closed" ? "Healthy" : ready?.checks?.llm_circuit_breaker || "Checking"}
              </span>
            </span>
            <span>
              Event processing:{" "}
              <span className="font-semibold text-emerald-700">
                {ready?.checks?.postgres === "ok" ? "Healthy" : "Degraded"}
              </span>
            </span>
            <span>
              Provider integrations:{" "}
              <span className={`font-semibold ${allProvidersHealthy ? "text-emerald-700" : "text-amber-700"}`}>
                {integrations ? (allProvidersHealthy ? "Healthy" : "Attention Needed") : "Checking"}
              </span>
            </span>
          </div>
        </div>
      </div>

      <div className="bg-white rounded-lg border border-slate-200 overflow-hidden">
        <div className="px-4 py-3 border-b border-slate-200 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Sparkles className="w-4 h-4 text-indigo-600" />
            <h2 className="text-sm font-semibold text-slate-900">Live Investigation Activity</h2>
          </div>
          <Link to="/cases" className="text-xs font-medium text-indigo-600 hover:underline">
            View all exceptions &rarr;
          </Link>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="bg-slate-50 text-xs uppercase text-slate-500">
              <tr>
                <th className="px-4 py-2.5">Case</th>
                <th className="px-4 py-2.5">Status</th>
                <th className="px-4 py-2.5">Execution Mode</th>
                <th className="px-4 py-2.5">Model</th>
                <th className="px-4 py-2.5">Tools / Iters</th>
                <th className="px-4 py-2.5">Hypothesis / Next Action</th>
                <th className="px-4 py-2.5 text-right">Explorer</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {cc.recent_runs.map((r) => (
                <tr key={r.id} className="hover:bg-slate-50">
                  <td className="px-4 py-3 font-medium text-slate-900">
                    <div>{r.case_number}</div>
                    <div className="text-xs text-slate-500">{r.order_number}</div>
                  </td>
                  <td className="px-4 py-3">
                    <span className="inline-flex items-center rounded px-2 py-0.5 text-xs font-mono bg-slate-100 text-slate-800">
                      {r.status}
                    </span>
                  </td>
                  <td className="px-4 py-3">
                    <span
                      className={`inline-flex items-center rounded px-2 py-0.5 text-xs font-medium ${
                        r.execution_mode === "llm_agent"
                          ? "bg-indigo-100 text-indigo-800"
                          : r.execution_mode === "human_assisted"
                            ? "bg-amber-100 text-amber-800"
                            : "bg-slate-100 text-slate-700"
                      }`}
                    >
                      {r.execution_mode}
                    </span>
                  </td>
                  <td className="px-4 py-3 text-xs font-mono text-slate-700">
                    {r.model_name || "—"}
                  </td>
                  <td className="px-4 py-3 text-xs text-slate-600">
                    {r.tool_call_count} tools &middot; {r.iteration_count} iters
                  </td>
                  <td className="px-4 py-3 text-xs text-slate-700 max-w-xs truncate">
                    {r.current_hypothesis || r.next_intended_action || r.stopping_reason || "—"}
                  </td>
                  <td className="px-4 py-3 text-right">
                    <Link
                      to={`/cases/${r.case_id}`}
                      className="text-xs font-medium text-indigo-600 hover:underline"
                    >
                      Inspect &rarr;
                    </Link>
                  </td>
                </tr>
              ))}
              {cc.recent_runs.length === 0 && (
                <tr>
                  <td colSpan={7} className="px-4 py-6 text-center text-sm text-slate-500">
                    No autonomous investigations recorded yet.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      {dashboard && dashboard.attention_cases.length > 0 && (
        <div className="bg-white rounded-lg border border-slate-200">
          <div className="px-4 py-3 border-b border-slate-200 flex items-center gap-2">
            <CheckCircle2 className="w-4 h-4 text-slate-500" />
            <h2 className="text-sm font-semibold text-slate-900">Exceptions Requiring Operator Attention</h2>
          </div>
          <div className="divide-y divide-slate-100">
            {dashboard.attention_cases.slice(0, 5).map((c) => (
              <Link
                key={c.id}
                to={`/cases/${c.id}`}
                className="flex items-center justify-between px-4 py-3 hover:bg-slate-50"
              >
                <div>
                  <div className="text-sm font-medium text-slate-900">
                    {c.case_number} &middot; {c.order_number || "No order"}
                  </div>
                  <div className="text-xs text-slate-500">{c.summary}</div>
                </div>
                <StatusBadge status={c.status} />
              </Link>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
