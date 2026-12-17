import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Clock, ShieldCheck, XCircle } from "lucide-react";
import { Link } from "react-router-dom";
import { getJson, postJson } from "../../lib/apiClient";
import { formatDateTime } from "../../lib/statusUtils";
import type { ActionApproval, GlobalApproval } from "../../types/api";

export function ApprovalCenterPage() {
  const queryClient = useQueryClient();
  const [statusFilter, setStatusFilter] = useState<string>("pending");
  const [actionError, setActionError] = useState<string | null>(null);

  const { data: approvals, isLoading, isError, error } = useQuery({
    queryKey: ["global-approvals", statusFilter],
    queryFn: () =>
      getJson<GlobalApproval[]>(
        statusFilter ? `/api/v1/approvals?status_filter=${statusFilter}` : "/api/v1/approvals"
      ),
  });

  const decideMut = useMutation({
    mutationFn: ({
      caseId,
      approvalId,
      approved,
    }: {
      caseId: string;
      approvalId: string;
      approved: boolean;
    }) =>
      postJson<ActionApproval>(`/api/v1/cases/${caseId}/approvals/${approvalId}/decide`, {
        approved,
      }),
    onSuccess: () => {
      setActionError(null);
      void queryClient.invalidateQueries({ queryKey: ["global-approvals"] });
      void queryClient.invalidateQueries({ queryKey: ["agent-command-center"] });
    },
    onError: (err) => setActionError(err instanceof Error ? err.message : "Approval failed"),
  });

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2">
            <ShieldCheck className="w-6 h-6 text-amber-600" />
            <h1 className="text-2xl font-semibold text-slate-900">Human Approval Center</h1>
          </div>
          <p className="text-sm text-slate-500 mt-0.5">
            Payload-bound human authorization gate for consequential agent recommendations
          </p>
        </div>
        <div className="flex items-center gap-1.5">
          {["pending", "approved", "rejected", ""].map((st) => (
            <button
              key={st || "all"}
              type="button"
              onClick={() => setStatusFilter(st)}
              className={`px-3 py-1.5 rounded-md text-xs font-medium border ${
                statusFilter === st
                  ? "bg-slate-900 text-white border-slate-900"
                  : "bg-white text-slate-700 border-slate-300 hover:bg-slate-50"
              }`}
            >
              {st ? st.charAt(0).toUpperCase() + st.slice(1) : "All"}
            </button>
          ))}
        </div>
      </div>

      {actionError && (
        <div className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">
          {actionError}
        </div>
      )}

      {isLoading ? (
        <div className="p-8 text-sm text-slate-500">Loading approval inbox...</div>
      ) : isError || !approvals ? (
        <div className="rounded-lg border border-rose-200 bg-rose-50 p-4 text-rose-800">
          {error instanceof Error ? error.message : "Failed to load approvals"}
        </div>
      ) : approvals.length === 0 ? (
        <div className="bg-white rounded-lg border border-slate-200 p-8 text-center text-sm text-slate-500">
          No {statusFilter || ""} approval requests in queue.
        </div>
      ) : (
        <div className="space-y-4">
          {approvals.map((ap) => (
            <div
              key={ap.id}
              className="bg-white rounded-lg border border-slate-200 p-5 shadow-xs space-y-3"
            >
              <div className="flex flex-wrap items-start justify-between gap-4">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono text-xs font-semibold px-2 py-0.5 rounded bg-slate-100 text-slate-800">
                      {ap.case_number}
                    </span>
                    <span className="text-sm font-semibold text-slate-900">
                      {ap.order_number || "No Order"}
                    </span>
                    <span className="inline-flex items-center rounded px-2 py-0.5 text-xs font-medium capitalize bg-slate-100 text-slate-800">
                      {ap.status}
                    </span>
                    <span className="font-mono text-xs text-indigo-700 bg-indigo-50 px-2 py-0.5 rounded">
                      {ap.action_type}
                    </span>
                  </div>
                  <div className="text-xs text-slate-500 mt-1 flex items-center gap-3">
                    <span className="inline-flex items-center gap-1">
                      <Clock className="w-3 h-3" /> Expires: {formatDateTime(ap.expires_at)}
                    </span>
                    <span>Hash: {ap.payload_hash.slice(0, 12)}...</span>
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <Link
                    to={`/cases/${ap.case_id}`}
                    className="px-3 py-1.5 rounded-md border border-slate-300 text-xs font-medium text-slate-700 hover:bg-slate-50"
                  >
                    Inspect Workspace
                  </Link>
                  {ap.status === "pending" && (
                    <>
                      <button
                        type="button"
                        disabled={decideMut.isPending}
                        onClick={() =>
                          decideMut.mutate({ caseId: ap.case_id, approvalId: ap.id, approved: true })
                        }
                        className="inline-flex items-center gap-1 px-3 py-1.5 rounded-md bg-emerald-700 text-white text-xs font-medium hover:bg-emerald-800 disabled:opacity-50"
                      >
                        <CheckCircle2 className="w-3.5 h-3.5" /> Approve
                      </button>
                      <button
                        type="button"
                        disabled={decideMut.isPending}
                        onClick={() =>
                          decideMut.mutate({ caseId: ap.case_id, approvalId: ap.id, approved: false })
                        }
                        className="inline-flex items-center gap-1 px-3 py-1.5 rounded-md border border-rose-300 text-rose-700 text-xs font-medium hover:bg-rose-50 disabled:opacity-50"
                      >
                        <XCircle className="w-3.5 h-3.5" /> Reject
                      </button>
                    </>
                  )}
                </div>
              </div>
              <pre className="rounded bg-slate-50 border border-slate-200 p-3 text-xs font-mono text-slate-700 overflow-x-auto">
                {JSON.stringify(ap.payload_json, null, 2)}
              </pre>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
