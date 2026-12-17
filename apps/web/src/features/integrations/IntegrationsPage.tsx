import { useQuery } from "@tanstack/react-query";
import { RefreshCw, CheckCircle2, XCircle } from "lucide-react";
import { getJson } from "../../lib/apiClient";
import { formatDateTime } from "../../lib/statusUtils";
import type { AdapterStatus } from "../../types/api";

const CUSTOMER_INTEGRATION_LABELS: Record<string, { title: string; subtitle: string }> = {
  ecommerce_provider: {
    title: "Ecommerce Integration",
    subtitle: "Orders, line items, and fulfillment requests",
  },
  fulfillment_provider: {
    title: "Fulfillment Integration",
    subtitle: "3PL warehouse allocations, packages, and tracking",
  },
  support_provider: {
    title: "Support Integration",
    subtitle: "Customer complaints and support ticket context",
  },
  warehouse_comms_provider: {
    title: "Warehouse Integration",
    subtitle: "3PL investigation requests and packing evidence",
  },
};

export function IntegrationsPage() {
  const { data, isLoading, isError, error, refetch, isFetching } = useQuery({
    queryKey: ["integrations-status"],
    queryFn: () => getJson<AdapterStatus[]>("/api/v1/integrations/status"),
    refetchInterval: 30_000,
  });

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-semibold text-slate-900">Integrations</h1>
          <p className="text-sm text-slate-500 mt-0.5">
            Connected ecommerce, 3PL fulfillment, support, and warehouse channels
          </p>
        </div>
        <button
          type="button"
          onClick={() => void refetch()}
          disabled={isFetching}
          className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${isFetching ? "animate-spin" : ""}`} />
          Verify Connections
        </button>
      </div>

      {isLoading ? (
        <div className="p-8 text-sm text-slate-500">Verifying integration endpoints...</div>
      ) : isError || !data ? (
        <div className="rounded-lg border border-rose-200 bg-rose-50 p-4 text-sm text-rose-800">
          {error instanceof Error ? error.message : "Failed to load integration status"}
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {data.map((adapter) => {
            const meta = CUSTOMER_INTEGRATION_LABELS[adapter.name] ?? {
              title: adapter.name,
              subtitle: "External provider integration",
            };
            return (
              <div key={adapter.name} className="bg-white rounded-lg border border-slate-200 p-5 shadow-xs space-y-3">
                <div className="flex items-start justify-between">
                  <div>
                    <h2 className="text-sm font-semibold text-slate-900">{meta.title}</h2>
                    <div className="text-xs text-slate-500 mt-0.5">{meta.subtitle}</div>
                  </div>
                  {adapter.healthy ? (
                    <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-800 text-xs font-medium">
                      <CheckCircle2 className="w-3.5 h-3.5" /> Endpoint verified
                    </span>
                  ) : (
                    <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-rose-100 text-rose-800 text-xs font-medium">
                      <XCircle className="w-3.5 h-3.5" /> Attention needed
                    </span>
                  )}
                </div>

                <div className="text-xs text-slate-600 space-y-1">
                  <div>
                    Last successful sync:{" "}
                    <span className="font-medium text-slate-800">
                      {adapter.last_successful_request ? formatDateTime(adapter.last_successful_request) : "Never"}
                    </span>
                  </div>
                  {adapter.last_error && (
                    <div className="text-rose-700 font-medium">Sync error: {adapter.last_error}</div>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
