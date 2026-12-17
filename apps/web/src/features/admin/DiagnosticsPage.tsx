import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Play, Server, Wrench } from "lucide-react";
import { useNavigate } from "react-router-dom";
import { getJson, postJson } from "../../lib/apiClient";
import type { AdapterStatus, CaseSummary, PaginatedResponse } from "../../types/api";

export function DiagnosticsPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const { data: adapters } = useQuery({
    queryKey: ["integrations-status"],
    queryFn: () => getJson<AdapterStatus[]>("/api/v1/integrations/status"),
  });

  const { data: ready } = useQuery({
    queryKey: ["system-ready"],
    queryFn: () => getJson<{ status: string; checks: Record<string, string> }>("/ready"),
  });

  const scenarioMut = useMutation({
    mutationFn: async () => {
      await postJson("/api/v1/events/ingest", {
        event_id: crypto.randomUUID(),
        event_type: "complaint.received",
        schema_version: 1,
        tenant_id: "00000000-0000-0000-0000-000000000001",
        source: "gorgias_simulator",
        external_event_id: `diag-${Date.now()}`,
        occurred_at: new Date().toISOString(),
        correlation_id: crypto.randomUUID(),
        payload: {
          order_number: "ORD-10482",
          customer_claim: "Customer reports 1 Linen Shirt missing from delivered ORD-10482.",
        },
      });
      const cases = await getJson<PaginatedResponse<CaseSummary>>("/api/v1/cases?search=ORD-10482");
      return cases.items[0]?.id;
    },
    onSuccess: (caseId) => {
      void queryClient.invalidateQueries({ queryKey: ["agent-command-center"] });
      void queryClient.invalidateQueries({ queryKey: ["dashboard"] });
      if (caseId) navigate(`/cases/${caseId}`);
    },
  });

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2">
            <Wrench className="w-6 h-6 text-slate-700" />
            <h1 className="text-2xl font-semibold text-slate-900">Environment &amp; Diagnostics</h1>
          </div>
          <p className="text-sm text-slate-500 mt-0.5">
            Admin-only adapter configuration, Mockoon simulator endpoints, and synthetic event triggers
          </p>
        </div>
        <button
          type="button"
          disabled={scenarioMut.isPending}
          onClick={() => scenarioMut.mutate()}
          className="inline-flex items-center gap-1.5 rounded-md bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
        >
          <Play className="w-4 h-4" />
          {scenarioMut.isPending ? "Dispatching Event..." : "Trigger Synthetic Complaint (ORD-10482)"}
        </button>
      </div>

      <div className="bg-white rounded-lg border border-slate-200 p-4 space-y-2">
        <div className="flex items-center gap-2 text-sm font-semibold text-slate-900">
          <Server className="w-4 h-4 text-indigo-600" />
          Infrastructure Readiness
        </div>
        <pre className="rounded bg-slate-50 border border-slate-200 p-3 text-xs font-mono text-slate-700 overflow-x-auto">
          {JSON.stringify(ready ?? { status: "checking" }, null, 2)}
        </pre>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {(adapters ?? []).map((a) => (
          <div key={a.name} className="bg-white rounded-lg border border-slate-200 p-4 space-y-2 text-xs">
            <div className="flex items-center justify-between">
              <span className="font-mono font-semibold text-slate-900">{a.name}</span>
              <span
                className={`px-2 py-0.5 rounded-full font-medium ${
                  a.healthy ? "bg-emerald-100 text-emerald-800" : "bg-rose-100 text-rose-800"
                }`}
              >
                {a.healthy ? "Simulator available" : "Simulator unreachable"}
              </span>
            </div>
            <div className="text-slate-600">
              Mode: <span className="font-medium">Mockoon Simulation</span> &middot; Base URL:{" "}
              <span className="font-mono">{a.base_url}</span>
            </div>
            <div className="bg-slate-50 rounded p-2 font-mono text-[11px] text-slate-700 space-y-0.5">
              {a.endpoints.map((ep) => (
                <div key={ep}>{ep}</div>
              ))}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
