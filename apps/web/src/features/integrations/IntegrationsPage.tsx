import { useQuery } from "@tanstack/react-query";
import { RefreshCw } from "lucide-react";
import { getJson } from "../../lib/apiClient";
import { formatDateTime } from "../../lib/statusUtils";
import type { AdapterStatus } from "../../types/api";

const ADAPTER_SIM_LABELS: Record<string, string> = {
  ecommerce_provider: "Shopify adapter simulation",
  fulfillment_provider: "3PL adapter simulation",
  support_provider: "Support adapter simulation",
  warehouse_comms_provider: "Warehouse comms simulation",
};

export function IntegrationsPage() {
  const { data, isLoading, isError, error, refetch, isFetching } = useQuery({
    queryKey: ["integrations-status"],
    queryFn: () => getJson<AdapterStatus[]>("/api/v1/integrations/status"),
  });

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-semibold text-slate-900">Integrations</h1>
          <p className="text-sm text-slate-500 mt-0.5">
            Mockoon external adapter status and configured provider endpoints
          </p>
        </div>
        <button
          type="button"
          onClick={() => void refetch()}
          disabled={isFetching}
          className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-md border border-slate-300 bg-white text-sm font-medium text-slate-800 hover:bg-slate-50"
        >
          <RefreshCw className={`w-4 h-4 ${isFetching ? "animate-spin" : ""}`} />
          Refresh Status
        </button>
      </div>

      {isLoading && (
        <div className="bg-white rounded-lg border border-slate-200 p-6 text-sm text-slate-500">
          Checking adapter health...
        </div>
      )}

      {isError && (
        <div className="bg-rose-50 rounded-lg border border-rose-200 p-4 text-sm text-rose-800">
          {error instanceof Error ? error.message : "Failed to check integrations"}
        </div>
      )}

      {data && (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {data.map((adapter) => (
            <div
              key={adapter.name}
              className="bg-white rounded-lg border border-slate-200 p-5 space-y-3 shadow-xs"
            >
              <div className="flex items-center justify-between">
                <div>
                  <h2 className="font-mono text-sm font-semibold text-slate-900">{adapter.name}</h2>
                  <div className="text-xs text-slate-500">
                    {ADAPTER_SIM_LABELS[adapter.name] || "Simulated adapter"} (Mockoon)
                  </div>
                </div>
                <span
                  className={`px-2 py-0.5 rounded-full text-xs font-medium ${
                    adapter.healthy
                      ? "bg-emerald-50 text-emerald-800 border border-emerald-200"
                      : "bg-rose-50 text-rose-800 border border-rose-200"
                  }`}
                >
                  {adapter.healthy ? "Simulator available" : "Simulator unreachable"}
                </span>
              </div>
              <div className="text-xs text-slate-600">
                Base URL: <span className="font-mono">{adapter.base_url}</span>
              </div>
              <div className="text-xs text-slate-600">
                Last Success: {formatDateTime(adapter.last_successful_request)}
              </div>
              {adapter.last_error && (
                <div className="text-xs text-rose-700 bg-rose-50 p-2 rounded">
                  Last Error: {adapter.last_error}
                </div>
              )}
              <div className="pt-2 border-t border-slate-100">
                <div className="text-xs font-medium text-slate-500 mb-1">Endpoints</div>
                <ul className="space-y-1">
                  {adapter.endpoints.map((ep) => (
                    <li key={ep} className="font-mono text-xs text-slate-700">
                      {ep}
                    </li>
                  ))}
                </ul>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
