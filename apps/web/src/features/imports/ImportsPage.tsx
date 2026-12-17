import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Upload } from "lucide-react";
import { getJson, postFormData } from "../../lib/apiClient";
import { formatDateTime } from "../../lib/statusUtils";
import type { ImportJob } from "../../types/api";

export function ImportsPage() {
  const queryClient = useQueryClient();
  const [orderFile, setOrderFile] = useState<File | null>(null);
  const [fulfillmentFile, setFulfillmentFile] = useState<File | null>(null);
  const [lastResult, setLastResult] = useState<ImportJob | null>(null);

  const { data: history, isLoading } = useQuery({
    queryKey: ["imports"],
    queryFn: () => getJson<ImportJob[]>("/api/v1/imports"),
  });

  const ordersMut = useMutation({
    mutationFn: (file: File) => {
      const fd = new FormData();
      fd.append("file", file);
      return postFormData<ImportJob>("/api/v1/imports/orders", fd);
    },
    onSuccess: (job) => {
      setLastResult(job);
      setOrderFile(null);
      void queryClient.invalidateQueries({ queryKey: ["imports"] });
      void queryClient.invalidateQueries({ queryKey: ["cases"] });
      void queryClient.invalidateQueries({ queryKey: ["dashboard"] });
    },
  });

  const fulfillmentsMut = useMutation({
    mutationFn: (file: File) => {
      const fd = new FormData();
      fd.append("file", file);
      return postFormData<ImportJob>("/api/v1/imports/fulfillments", fd);
    },
    onSuccess: (job) => {
      setLastResult(job);
      setFulfillmentFile(null);
      void queryClient.invalidateQueries({ queryKey: ["imports"] });
    },
  });

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold text-slate-900">CSV Imports</h1>
        <p className="text-sm text-slate-500 mt-0.5">
          Idempotent ingestion of orders and fulfillment records with short-shipment detection
        </p>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        <div className="bg-white rounded-lg border border-slate-200 p-5 space-y-3 shadow-xs">
          <h2 className="text-base font-semibold text-slate-900">Import Orders CSV</h2>
          <p className="text-xs text-slate-500">
            Required headers: external_id, order_number, customer_email, customer_name, currency,
            order_total, ordered_at, source, sku, product_name, ordered_quantity, fulfilled_quantity
          </p>
          <input
            type="file"
            accept=".csv"
            aria-label="Orders CSV file"
            onChange={(e) => setOrderFile(e.target.files?.[0] || null)}
            className="block w-full text-xs text-slate-600 file:mr-3 file:py-1.5 file:px-3 file:rounded file:border-0 file:bg-slate-100 file:text-slate-800"
          />
          {ordersMut.isError && (
            <div className="text-xs text-rose-700 bg-rose-50 p-2 rounded">
              {ordersMut.error instanceof Error ? ordersMut.error.message : "Upload failed"}
            </div>
          )}
          <button
            type="button"
            disabled={!orderFile || ordersMut.isPending}
            onClick={() => orderFile && ordersMut.mutate(orderFile)}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-md bg-slate-900 text-white text-xs font-medium disabled:opacity-40"
          >
            <Upload className="w-3.5 h-3.5" />
            {ordersMut.isPending ? "Importing..." : "Upload Orders CSV"}
          </button>
        </div>

        <div className="bg-white rounded-lg border border-slate-200 p-5 space-y-3 shadow-xs">
          <h2 className="text-base font-semibold text-slate-900">Import Fulfillments CSV</h2>
          <p className="text-xs text-slate-500">
            Required headers: order_number, external_id, warehouse_id, tracking_number, carrier,
            shipped_at, status
          </p>
          <input
            type="file"
            accept=".csv"
            aria-label="Fulfillments CSV file"
            onChange={(e) => setFulfillmentFile(e.target.files?.[0] || null)}
            className="block w-full text-xs text-slate-600 file:mr-3 file:py-1.5 file:px-3 file:rounded file:border-0 file:bg-slate-100 file:text-slate-800"
          />
          {fulfillmentsMut.isError && (
            <div className="text-xs text-rose-700 bg-rose-50 p-2 rounded">
              {fulfillmentsMut.error instanceof Error ? fulfillmentsMut.error.message : "Upload failed"}
            </div>
          )}
          <button
            type="button"
            disabled={!fulfillmentFile || fulfillmentsMut.isPending}
            onClick={() => fulfillmentFile && fulfillmentsMut.mutate(fulfillmentFile)}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-md bg-slate-900 text-white text-xs font-medium disabled:opacity-40"
          >
            <Upload className="w-3.5 h-3.5" />
            {fulfillmentsMut.isPending ? "Importing..." : "Upload Fulfillments CSV"}
          </button>
        </div>
      </div>

      {lastResult && (
        <div className="bg-white rounded-lg border border-slate-200 p-5 space-y-3 shadow-xs">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-slate-900">
              Latest Import Result ({lastResult.source})
            </h3>
            <span className="text-xs font-medium px-2 py-0.5 rounded bg-slate-100">
              {lastResult.status}
            </span>
          </div>
          <div className="text-xs text-slate-700">
            Total: {lastResult.total_rows} · Succeeded: {lastResult.successful_rows} · Failed:{" "}
            {lastResult.failed_rows}
          </div>
          {lastResult.error_summary.length > 0 && (
            <div className="border border-rose-200 rounded bg-rose-50 p-3 text-xs text-rose-900 space-y-1">
              <div className="font-semibold">Row Validation Errors:</div>
              {lastResult.error_summary.map((err, i) => (
                <div key={i}>
                  Row {err.row_number} ({err.identifier || "—"}): {err.error}
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      <div className="bg-white rounded-lg border border-slate-200 overflow-hidden shadow-xs">
        <div className="px-5 py-4 border-b border-slate-200">
          <h2 className="text-sm font-semibold text-slate-900">Import History</h2>
        </div>
        {isLoading ? (
          <div className="p-6 text-sm text-slate-500">Loading import history...</div>
        ) : !history || history.length === 0 ? (
          <div className="p-6 text-sm text-slate-500">No CSV imports recorded yet.</div>
        ) : (
          <table className="w-full text-left text-sm">
            <thead className="bg-slate-50 border-b border-slate-200 text-xs uppercase text-slate-500">
              <tr>
                <th className="px-4 py-3 font-medium">Source</th>
                <th className="px-4 py-3 font-medium">Status</th>
                <th className="px-4 py-3 font-medium">Total</th>
                <th className="px-4 py-3 font-medium">Success</th>
                <th className="px-4 py-3 font-medium">Failed</th>
                <th className="px-4 py-3 font-medium">Created</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {history.map((job) => (
                <tr key={job.id}>
                  <td className="px-4 py-3 font-mono text-xs">{job.source}</td>
                  <td className="px-4 py-3 text-xs">{job.status}</td>
                  <td className="px-4 py-3 text-xs">{job.total_rows}</td>
                  <td className="px-4 py-3 text-xs text-emerald-700 font-medium">
                    {job.successful_rows}
                  </td>
                  <td className="px-4 py-3 text-xs text-rose-700 font-medium">
                    {job.failed_rows}
                  </td>
                  <td className="px-4 py-3 text-xs text-slate-500">
                    {formatDateTime(job.created_at)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}
