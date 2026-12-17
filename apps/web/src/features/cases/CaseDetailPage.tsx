import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";
import { ArrowLeft, CheckCircle2, AlertTriangle, Send, ShieldCheck, Sparkles } from "lucide-react";
import { getJson, postJson } from "../../lib/apiClient";
import {
  ALLOWED_TRANSITIONS,
  formatDateTime,
  STATUS_LABELS,
} from "../../lib/statusUtils";
import type {
  ActionApproval,
  AgentRun,
  AIFollowUpDraftResult,
  AIInvestigationResult,
  AIResolutionRecommendationResult,
  CaseDetail,
  CaseStatus,
  ResolutionType,
} from "../../types/api";
import { PriorityBadge, StatusBadge } from "../../components/StatusBadge";

export function CaseDetailPage() {
  const { caseId } = useParams<{ caseId: string }>();
  const queryClient = useQueryClient();

  const [actionError, setActionError] = useState<string | null>(null);
  const [assigneeInput, setAssigneeInput] = useState("");
  const [noteInput, setNoteInput] = useState("");

  // Evidence form state
  const [evType, setEvType] = useState("warehouse_photo");
  const [evSource, setEvSource] = useState("warehouse");
  const [evRef, setEvRef] = useState("");
  const [evDesc, setEvDesc] = useState("");

  // Follow-up form state
  const [fuWarehouse, setFuWarehouse] = useState("3PL-NJ-EAST");
  const [fuRecipient, setFuRecipient] = useState("3pl-ops@warehouse.example");
  const [fuMessage, setFuMessage] = useState("");
  const [fuReplyMap, setFuReplyMap] = useState<Record<string, string>>({});

  // Resolution form state
  const [resType, setResType] = useState<ResolutionType>("replacement_recommended");
  const [resRecommendation, setResRecommendation] = useState("");
  const [resCustomerMsg, setResCustomerMsg] = useState("");
  const [verifyNotesMap, setVerifyNotesMap] = useState<Record<string, string>>({});
  const [aiInvestigation, setAiInvestigation] = useState<AIInvestigationResult | null>(null);
  const [aiResRec, setAiResRec] = useState<AIResolutionRecommendationResult | null>(null);

  const { data: c, isLoading, isError, error } = useQuery({
    queryKey: ["case", caseId],
    queryFn: () => getJson<CaseDetail>(`/api/v1/cases/${caseId}`),
    enabled: Boolean(caseId),
  });

  const { data: agentRuns } = useQuery({
    queryKey: ["agent-runs", caseId],
    queryFn: () => getJson<AgentRun[]>(`/api/v1/cases/${caseId}/agent/runs`),
    enabled: Boolean(caseId),
  });

  const { data: approvals } = useQuery({
    queryKey: ["approvals", caseId],
    queryFn: () => getJson<ActionApproval[]>(`/api/v1/cases/${caseId}/approvals`),
    enabled: Boolean(caseId),
  });

  const invalidate = () => {
    setActionError(null);
    void queryClient.invalidateQueries({ queryKey: ["case", caseId] });
    void queryClient.invalidateQueries({ queryKey: ["agent-runs", caseId] });
    void queryClient.invalidateQueries({ queryKey: ["approvals", caseId] });
    void queryClient.invalidateQueries({ queryKey: ["cases"] });
    void queryClient.invalidateQueries({ queryKey: ["dashboard"] });
  };

  const decideApprovalMut = useMutation({
    mutationFn: ({ approvalId, approved }: { approvalId: string; approved: boolean }) =>
      postJson<ActionApproval>(`/api/v1/cases/${caseId}/approvals/${approvalId}/decide`, {
        approved,
      }),
    onSuccess: invalidate,
    onError: (err) => setActionError(err instanceof Error ? err.message : "Approval failed"),
  });

  const startAgentMut = useMutation({
    mutationFn: () => postJson<AgentRun>(`/api/v1/cases/${caseId}/agent/run`, {}),
    onSuccess: invalidate,
    onError: (err) => setActionError(err instanceof Error ? err.message : "Agent run failed"),
  });

  const resumeAgentMut = useMutation({
    mutationFn: (runId: string) =>
      postJson<AgentRun>(`/api/v1/cases/${caseId}/agent/runs/${runId}/resume`, {
        event_note: "Operator approved continuation.",
      }),
    onSuccess: invalidate,
    onError: (err) => setActionError(err instanceof Error ? err.message : "Agent resume failed"),
  });

  const transitionMut = useMutation({
    mutationFn: (target_status: CaseStatus) =>
      postJson<CaseDetail>(`/api/v1/cases/${caseId}/transition`, {
        target_status,
        version: c?.version ?? 1,
      }),
    onSuccess: invalidate,
    onError: (err) => setActionError(err instanceof Error ? err.message : "Transition failed"),
  });

  const assignMut = useMutation({
    mutationFn: (assigned_to: string | null) =>
      postJson<CaseDetail>(`/api/v1/cases/${caseId}/assign`, {
        assigned_to,
        version: c?.version ?? 1,
      }),
    onSuccess: () => {
      setAssigneeInput("");
      invalidate();
    },
    onError: (err) => setActionError(err instanceof Error ? err.message : "Assignment failed"),
  });

  const noteMut = useMutation({
    mutationFn: (note: string) => postJson(`/api/v1/cases/${caseId}/notes`, { note }),
    onSuccess: () => {
      setNoteInput("");
      invalidate();
    },
    onError: (err) => setActionError(err instanceof Error ? err.message : "Failed to add note"),
  });

  const evidenceMut = useMutation({
    mutationFn: () =>
      postJson(`/api/v1/cases/${caseId}/evidence`, {
        evidence_type: evType,
        source: evSource,
        source_reference: evRef || undefined,
        description: evDesc,
      }),
    onSuccess: () => {
      setEvDesc("");
      setEvRef("");
      invalidate();
    },
    onError: (err) => setActionError(err instanceof Error ? err.message : "Failed to add evidence"),
  });

  const investigationMut = useMutation({
    mutationFn: () => postJson(`/api/v1/cases/${caseId}/investigations`, {}),
    onSuccess: invalidate,
    onError: (err) =>
      setActionError(err instanceof Error ? err.message : "Failed to run investigation"),
  });

  const aiInvestigationMut = useMutation({
    mutationFn: () =>
      postJson<AIInvestigationResult>(`/api/v1/cases/${caseId}/ai/investigation`, {}),
    onSuccess: (res) => {
      setActionError(null);
      setAiInvestigation(res);
    },
    onError: (err) => setActionError(err instanceof Error ? err.message : "AI assessment failed"),
  });

  const aiDraftFollowUpMut = useMutation({
    mutationFn: () =>
      postJson<AIFollowUpDraftResult>(`/api/v1/cases/${caseId}/ai/follow-up-draft`, {}),
    onSuccess: (res) => {
      setActionError(null);
      setFuMessage(res.draft_message);
    },
    onError: (err) => setActionError(err instanceof Error ? err.message : "AI draft failed"),
  });

  const aiResRecMut = useMutation({
    mutationFn: () =>
      postJson<AIResolutionRecommendationResult>(
        `/api/v1/cases/${caseId}/ai/resolution-recommendation`,
        {}
      ),
    onSuccess: (res) => {
      setActionError(null);
      setAiResRec(res);
      setResType(res.suggested_resolution);
      setResRecommendation(res.reason);
    },
    onError: (err) => setActionError(err instanceof Error ? err.message : "AI recommendation failed"),
  });

  const followUpMut = useMutation({
    mutationFn: () =>
      postJson(`/api/v1/cases/${caseId}/follow-ups`, {
        warehouse_id: fuWarehouse,
        recipient: fuRecipient || undefined,
        message: fuMessage,
        send_immediately: true,
      }),
    onSuccess: () => {
      setFuMessage("");
      invalidate();
    },
    onError: (err) => setActionError(err instanceof Error ? err.message : "Follow-up failed"),
  });

  const followUpReplyMut = useMutation({
    mutationFn: ({ followUpId, response }: { followUpId: string; response: string }) =>
      postJson(`/api/v1/cases/${caseId}/follow-ups/${followUpId}/response`, {
        response,
        mark_resolved: true,
        evidence_description: response,
      }),
    onSuccess: invalidate,
    onError: (err) =>
      setActionError(err instanceof Error ? err.message : "Failed to record response"),
  });

  const resolutionMut = useMutation({
    mutationFn: () =>
      postJson(`/api/v1/cases/${caseId}/resolutions`, {
        resolution_type: resType,
        recommendation: resRecommendation,
        customer_message_draft: resCustomerMsg || undefined,
      }),
    onSuccess: () => {
      setResRecommendation("");
      setResCustomerMsg("");
      invalidate();
    },
    onError: (err) =>
      setActionError(err instanceof Error ? err.message : "Failed to propose resolution"),
  });

  const approveMut = useMutation({
    mutationFn: ({ resolutionId, approved }: { resolutionId: string; approved: boolean }) =>
      postJson(`/api/v1/cases/${caseId}/resolutions/${resolutionId}/approve`, {
        approved,
      }),
    onSuccess: invalidate,
    onError: (err) => setActionError(err instanceof Error ? err.message : "Approval failed"),
  });

  const verifyMut = useMutation({
    mutationFn: ({ resolutionId, notes }: { resolutionId: string; notes: string }) =>
      postJson(`/api/v1/cases/${caseId}/resolutions/${resolutionId}/verify`, {
        verification_notes: notes,
        close_case: true,
      }),
    onSuccess: invalidate,
    onError: (err) => setActionError(err instanceof Error ? err.message : "Verification failed"),
  });

  if (isLoading) {
    return <div className="p-8 text-sm text-slate-500">Loading case workspace...</div>;
  }

  if (isError || !c) {
    return (
      <div className="rounded-lg border border-rose-200 bg-rose-50 p-4 text-rose-800">
        {error instanceof Error ? error.message : "Case not found"}
      </div>
    );
  }

  const nextStatuses = ALLOWED_TRANSITIONS[c.status] || [];

  return (
    <div className="space-y-6">
      <div>
        <Link
          to="/cases"
          className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-600 hover:text-slate-900"
        >
          <ArrowLeft className="w-3.5 h-3.5" /> Back to Exceptions
        </Link>

        <div className="mt-2 bg-white rounded-lg border border-slate-200 p-5 shadow-xs flex flex-wrap items-start justify-between gap-4">
          <div>
            <div className="flex flex-wrap items-center gap-2.5">
              <span className="font-mono text-xs font-semibold px-2 py-0.5 rounded bg-slate-100 text-slate-700">
                {c.case_number}
              </span>
              <h1 className="text-xl font-semibold text-slate-900">
                {c.order?.order_number || "Unlinked Order"}
              </h1>
              <StatusBadge status={c.status} />
              <PriorityBadge priority={c.priority} />
              {c.is_overdue && (
                <span className="inline-flex items-center gap-1 text-xs font-medium text-rose-700 bg-rose-50 px-2 py-0.5 rounded">
                  <AlertTriangle className="w-3.5 h-3.5" /> Overdue
                </span>
              )}
            </div>
            <p className="text-sm text-slate-700 mt-2">{c.summary}</p>
            <div className="text-xs text-slate-500 mt-2">
              Assignee: <span className="font-medium text-slate-800">{c.assigned_to || "Unassigned"}</span>
              {" · "}Created {formatDateTime(c.created_at)}
              {" · "}Version {c.version}
            </div>
          </div>

          <div className="flex flex-col items-end gap-2">
            <div className="flex flex-wrap gap-1.5">
              {nextStatuses.map((target) => (
                <button
                  key={target}
                  type="button"
                  disabled={transitionMut.isPending}
                  onClick={() => transitionMut.mutate(target)}
                  className="px-2.5 py-1.5 rounded-md border border-slate-300 bg-white text-xs font-medium text-slate-800 hover:bg-slate-50 disabled:opacity-50"
                >
                  &rarr; {STATUS_LABELS[target]}
                </button>
              ))}
            </div>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                assignMut.mutate(assigneeInput.trim() || null);
              }}
              className="flex items-center gap-1.5"
            >
              <input
                value={assigneeInput}
                onChange={(e) => setAssigneeInput(e.target.value)}
                placeholder="Assign operator email..."
                className="rounded-md border border-slate-300 px-2.5 py-1 text-xs w-48"
              />
              <button
                type="submit"
                disabled={assignMut.isPending}
                className="px-2.5 py-1 rounded-md bg-slate-800 text-white text-xs font-medium hover:bg-slate-700"
              >
                Assign
              </button>
            </form>
          </div>
        </div>
      </div>

      {actionError && (
        <div
          role="alert"
          className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800"
        >
          {actionError}
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        {/* Left column: Customer, Order items, Fulfillments */}
        <div className="lg:col-span-4 space-y-5">
          <section className="bg-white rounded-lg border border-slate-200 p-4 shadow-xs space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold text-slate-900">
                Investigation Agent (LangGraph)
              </h2>
              <button
                type="button"
                disabled={startAgentMut.isPending}
                onClick={() => startAgentMut.mutate()}
                className="inline-flex items-center gap-1 text-xs px-2.5 py-1 rounded bg-slate-900 text-white hover:bg-slate-800 disabled:opacity-50"
              >
                <Sparkles className="w-3 h-3" />
                {startAgentMut.isPending ? "Investigating..." : "Run Agent"}
              </button>
            </div>
            {agentRuns && agentRuns.length > 0 ? (
              <div className="space-y-2 text-xs">
                {agentRuns.slice(0, 2).map((run) => (
                  <div key={run.id} className="border border-slate-200 rounded p-2.5 space-y-1.5">
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-slate-900">
                        Status: <span className="font-mono">{run.status}</span>
                      </span>
                      <span className="text-slate-500">
                        {run.tool_call_count} tools · {run.iteration_count} steps
                      </span>
                    </div>
                    <div className="space-y-1 pl-2 border-l-2 border-slate-200">
                      {run.steps.map((s) => (
                        <div key={s.id} className="text-[11px] text-slate-700">
                          #{s.step_number} <span className="font-mono">{s.tool_name}</span> (
                          {s.outcome}, {s.duration_ms}ms)
                        </div>
                      ))}
                    </div>
                    {(run.status === "waiting_for_approval" ||
                      run.status === "waiting_for_external_evidence") && (
                      <button
                        type="button"
                        disabled={resumeAgentMut.isPending}
                        onClick={() => resumeAgentMut.mutate(run.id)}
                        className="mt-1 px-2.5 py-1 rounded bg-indigo-600 text-white text-xs font-medium hover:bg-indigo-700"
                      >
                        Resume Investigation
                      </button>
                    )}
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-xs text-slate-500">
                No agent runs yet. Click Run Agent to iteratively gather evidence and draft next steps.
              </p>
            )}
            {approvals && approvals.length > 0 && (
              <div className="pt-2 border-t border-slate-100 space-y-2">
                <div className="text-xs font-semibold text-slate-800">
                  Bound Action Approvals ({approvals.length})
                </div>
                {approvals.map((ap) => (
                  <div
                    key={ap.id}
                    className="flex items-center justify-between text-xs border border-slate-200 rounded p-2"
                  >
                    <div>
                      <span className="font-mono font-medium">{ap.action_type}</span> ·{" "}
                      <span className="capitalize">{ap.status}</span>
                    </div>
                    {ap.status === "pending" && (
                      <div className="flex gap-1.5">
                        <button
                          type="button"
                          onClick={() => decideApprovalMut.mutate({ approvalId: ap.id, approved: true })}
                          className="px-2 py-0.5 rounded bg-emerald-700 text-white font-medium"
                        >
                          Approve
                        </button>
                        <button
                          type="button"
                          onClick={() => decideApprovalMut.mutate({ approvalId: ap.id, approved: false })}
                          className="px-2 py-0.5 rounded border border-rose-300 text-rose-700 font-medium"
                        >
                          Reject
                        </button>
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </section>

          <section className="bg-white rounded-lg border border-slate-200 p-4 shadow-xs">
            <h2 className="text-sm font-semibold text-slate-900 mb-2">Customer</h2>
            <div className="text-sm text-slate-800 font-medium">
              {c.order?.customer_name || c.customer_name || "—"}
            </div>
            <div className="text-xs text-slate-500">
              {c.order?.customer_email || c.customer_email || "—"}
            </div>
            {c.order && (
              <div className="text-xs text-slate-600 mt-2">
                Order Total: <span className="font-medium">{c.order.currency} {c.order.order_total}</span>
                <br />
                Ordered: {formatDateTime(c.order.ordered_at)}
              </div>
            )}
          </section>

          <section className="bg-white rounded-lg border border-slate-200 p-4 shadow-xs space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold text-slate-900">
                Investigation Agent (LangGraph)
              </h2>
              <button
                type="button"
                disabled={startAgentMut.isPending}
                onClick={() => startAgentMut.mutate()}
                className="inline-flex items-center gap-1 text-xs px-2.5 py-1 rounded bg-slate-900 text-white hover:bg-slate-800 disabled:opacity-50"
              >
                <Sparkles className="w-3 h-3" />
                {startAgentMut.isPending ? "Investigating..." : "Run Agent"}
              </button>
            </div>
            {agentRuns && agentRuns.length > 0 ? (
              <div className="space-y-2 text-xs">
                {agentRuns.slice(0, 2).map((run) => (
                  <div key={run.id} className="border border-slate-200 rounded p-2.5 space-y-1.5">
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-slate-900">
                        Status: <span className="font-mono">{run.status}</span>
                      </span>
                      <span className="text-slate-500">
                        {run.tool_call_count} tools · {run.iteration_count} steps
                      </span>
                    </div>
                    <div className="space-y-1 pl-2 border-l-2 border-slate-200">
                      {run.steps.map((s) => (
                        <div key={s.id} className="text-[11px] text-slate-700">
                          #{s.step_number} <span className="font-mono">{s.tool_name}</span> (
                          {s.outcome}, {s.duration_ms}ms)
                        </div>
                      ))}
                    </div>
                    {(run.status === "waiting_for_approval" ||
                      run.status === "waiting_for_external_evidence") && (
                      <button
                        type="button"
                        disabled={resumeAgentMut.isPending}
                        onClick={() => resumeAgentMut.mutate(run.id)}
                        className="mt-1 px-2.5 py-1 rounded bg-indigo-600 text-white text-xs font-medium hover:bg-indigo-700"
                      >
                        Resume Investigation
                      </button>
                    )}
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-xs text-slate-500">
                No agent runs yet. Click Run Agent to iteratively gather evidence and draft next steps.
              </p>
            )}
            {approvals && approvals.length > 0 && (
              <div className="pt-2 border-t border-slate-100 space-y-2">
                <div className="text-xs font-semibold text-slate-800">
                  Bound Action Approvals ({approvals.length})
                </div>
                {approvals.map((ap) => (
                  <div
                    key={ap.id}
                    className="flex items-center justify-between text-xs border border-slate-200 rounded p-2"
                  >
                    <div>
                      <span className="font-mono font-medium">{ap.action_type}</span> ·{" "}
                      <span className="capitalize">{ap.status}</span>
                    </div>
                    {ap.status === "pending" && (
                      <div className="flex gap-1.5">
                        <button
                          type="button"
                          onClick={() => decideApprovalMut.mutate({ approvalId: ap.id, approved: true })}
                          className="px-2 py-0.5 rounded bg-emerald-700 text-white font-medium"
                        >
                          Approve
                        </button>
                        <button
                          type="button"
                          onClick={() => decideApprovalMut.mutate({ approvalId: ap.id, approved: false })}
                          className="px-2 py-0.5 rounded border border-rose-300 text-rose-700 font-medium"
                        >
                          Reject
                        </button>
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </section>

          <section className="bg-white rounded-lg border border-slate-200 p-4 shadow-xs">
            <h2 className="text-sm font-semibold text-slate-900 mb-3">Order Items</h2>
            {!c.order || c.order.items.length === 0 ? (
              <p className="text-xs text-slate-500">No order items linked.</p>
            ) : (
              <table className="w-full text-xs">
                <thead className="text-slate-500 border-b border-slate-200">
                  <tr>
                    <th className="text-left pb-2">Item</th>
                    <th className="text-right pb-2">Ord</th>
                    <th className="text-right pb-2">Ful</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {c.order.items.map((item) => {
                    const isShort = item.fulfilled_quantity < item.ordered_quantity;
                    return (
                      <tr key={item.id} className={isShort ? "bg-amber-50/70" : ""}>
                        <td className="py-2 pr-2">
                          <div className="font-medium text-slate-900">{item.product_name}</div>
                          <div className="text-slate-500 font-mono">{item.sku}</div>
                        </td>
                        <td className="py-2 text-right font-medium">{item.ordered_quantity}</td>
                        <td
                          className={`py-2 text-right font-semibold ${
                            isShort ? "text-amber-700" : "text-slate-900"
                          }`}
                        >
                          {item.fulfilled_quantity}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            )}
          </section>

          <section className="bg-white rounded-lg border border-slate-200 p-4 shadow-xs space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold text-slate-900">
                Investigation Agent (LangGraph)
              </h2>
              <button
                type="button"
                disabled={startAgentMut.isPending}
                onClick={() => startAgentMut.mutate()}
                className="inline-flex items-center gap-1 text-xs px-2.5 py-1 rounded bg-slate-900 text-white hover:bg-slate-800 disabled:opacity-50"
              >
                <Sparkles className="w-3 h-3" />
                {startAgentMut.isPending ? "Investigating..." : "Run Agent"}
              </button>
            </div>
            {agentRuns && agentRuns.length > 0 ? (
              <div className="space-y-2 text-xs">
                {agentRuns.slice(0, 2).map((run) => (
                  <div key={run.id} className="border border-slate-200 rounded p-2.5 space-y-1.5">
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-slate-900">
                        Status: <span className="font-mono">{run.status}</span>
                      </span>
                      <span className="text-slate-500">
                        {run.tool_call_count} tools · {run.iteration_count} steps
                      </span>
                    </div>
                    <div className="space-y-1 pl-2 border-l-2 border-slate-200">
                      {run.steps.map((s) => (
                        <div key={s.id} className="text-[11px] text-slate-700">
                          #{s.step_number} <span className="font-mono">{s.tool_name}</span> (
                          {s.outcome}, {s.duration_ms}ms)
                        </div>
                      ))}
                    </div>
                    {(run.status === "waiting_for_approval" ||
                      run.status === "waiting_for_external_evidence") && (
                      <button
                        type="button"
                        disabled={resumeAgentMut.isPending}
                        onClick={() => resumeAgentMut.mutate(run.id)}
                        className="mt-1 px-2.5 py-1 rounded bg-indigo-600 text-white text-xs font-medium hover:bg-indigo-700"
                      >
                        Resume Investigation
                      </button>
                    )}
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-xs text-slate-500">
                No agent runs yet. Click Run Agent to iteratively gather evidence and draft next steps.
              </p>
            )}
            {approvals && approvals.length > 0 && (
              <div className="pt-2 border-t border-slate-100 space-y-2">
                <div className="text-xs font-semibold text-slate-800">
                  Bound Action Approvals ({approvals.length})
                </div>
                {approvals.map((ap) => (
                  <div
                    key={ap.id}
                    className="flex items-center justify-between text-xs border border-slate-200 rounded p-2"
                  >
                    <div>
                      <span className="font-mono font-medium">{ap.action_type}</span> ·{" "}
                      <span className="capitalize">{ap.status}</span>
                    </div>
                    {ap.status === "pending" && (
                      <div className="flex gap-1.5">
                        <button
                          type="button"
                          onClick={() => decideApprovalMut.mutate({ approvalId: ap.id, approved: true })}
                          className="px-2 py-0.5 rounded bg-emerald-700 text-white font-medium"
                        >
                          Approve
                        </button>
                        <button
                          type="button"
                          onClick={() => decideApprovalMut.mutate({ approvalId: ap.id, approved: false })}
                          className="px-2 py-0.5 rounded border border-rose-300 text-rose-700 font-medium"
                        >
                          Reject
                        </button>
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </section>

          <section className="bg-white rounded-lg border border-slate-200 p-4 shadow-xs">
            <h2 className="text-sm font-semibold text-slate-900 mb-3">Fulfillment & Tracking</h2>
            {!c.order || c.order.fulfillments.length === 0 ? (
              <p className="text-xs text-slate-500">No fulfillment records linked.</p>
            ) : (
              <div className="space-y-3">
                {c.order.fulfillments.map((f) => (
                  <div key={f.id} className="text-xs border border-slate-100 rounded p-2.5 bg-slate-50">
                    <div className="flex justify-between font-medium text-slate-900">
                      <span>{f.warehouse_id}</span>
                      <span className="capitalize">{f.status}</span>
                    </div>
                    <div className="text-slate-600 mt-1">
                      {f.carrier || "Carrier"}: {f.tracking_number || "No tracking"}
                    </div>
                    <div className="text-slate-400 mt-0.5">Shipped: {formatDateTime(f.shipped_at)}</div>
                  </div>
                ))}
              </div>
            )}
          </section>
        </div>

        {/* Main column: Investigation, Evidence, Warehouse Follow-ups, Resolution */}
        <div className="lg:col-span-5 space-y-5">
          <section className="bg-white rounded-lg border border-slate-200 p-4 shadow-xs space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold text-slate-900">
                Investigation Agent (LangGraph)
              </h2>
              <button
                type="button"
                disabled={startAgentMut.isPending}
                onClick={() => startAgentMut.mutate()}
                className="inline-flex items-center gap-1 text-xs px-2.5 py-1 rounded bg-slate-900 text-white hover:bg-slate-800 disabled:opacity-50"
              >
                <Sparkles className="w-3 h-3" />
                {startAgentMut.isPending ? "Investigating..." : "Run Agent"}
              </button>
            </div>
            {agentRuns && agentRuns.length > 0 ? (
              <div className="space-y-2 text-xs">
                {agentRuns.slice(0, 2).map((run) => (
                  <div key={run.id} className="border border-slate-200 rounded p-2.5 space-y-1.5">
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-slate-900">
                        Status: <span className="font-mono">{run.status}</span>
                      </span>
                      <span className="text-slate-500">
                        {run.tool_call_count} tools · {run.iteration_count} steps
                      </span>
                    </div>
                    <div className="space-y-1 pl-2 border-l-2 border-slate-200">
                      {run.steps.map((s) => (
                        <div key={s.id} className="text-[11px] text-slate-700">
                          #{s.step_number} <span className="font-mono">{s.tool_name}</span> (
                          {s.outcome}, {s.duration_ms}ms)
                        </div>
                      ))}
                    </div>
                    {(run.status === "waiting_for_approval" ||
                      run.status === "waiting_for_external_evidence") && (
                      <button
                        type="button"
                        disabled={resumeAgentMut.isPending}
                        onClick={() => resumeAgentMut.mutate(run.id)}
                        className="mt-1 px-2.5 py-1 rounded bg-indigo-600 text-white text-xs font-medium hover:bg-indigo-700"
                      >
                        Resume Investigation
                      </button>
                    )}
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-xs text-slate-500">
                No agent runs yet. Click Run Agent to iteratively gather evidence and draft next steps.
              </p>
            )}
            {approvals && approvals.length > 0 && (
              <div className="pt-2 border-t border-slate-100 space-y-2">
                <div className="text-xs font-semibold text-slate-800">
                  Bound Action Approvals ({approvals.length})
                </div>
                {approvals.map((ap) => (
                  <div
                    key={ap.id}
                    className="flex items-center justify-between text-xs border border-slate-200 rounded p-2"
                  >
                    <div>
                      <span className="font-mono font-medium">{ap.action_type}</span> ·{" "}
                      <span className="capitalize">{ap.status}</span>
                    </div>
                    {ap.status === "pending" && (
                      <div className="flex gap-1.5">
                        <button
                          type="button"
                          onClick={() => decideApprovalMut.mutate({ approvalId: ap.id, approved: true })}
                          className="px-2 py-0.5 rounded bg-emerald-700 text-white font-medium"
                        >
                          Approve
                        </button>
                        <button
                          type="button"
                          onClick={() => decideApprovalMut.mutate({ approvalId: ap.id, approved: false })}
                          className="px-2 py-0.5 rounded border border-rose-300 text-rose-700 font-medium"
                        >
                          Reject
                        </button>
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </section>

          <section className="bg-white rounded-lg border border-slate-200 p-4 shadow-xs">
            <div className="flex items-center justify-between mb-3">
              <h2 className="text-sm font-semibold text-slate-900">Investigation</h2>
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  disabled={aiInvestigationMut.isPending}
                  onClick={() => aiInvestigationMut.mutate()}
                  className="inline-flex items-center gap-1 text-xs px-2.5 py-1 rounded border border-indigo-200 bg-indigo-50 text-indigo-800 hover:bg-indigo-100"
                >
                  <Sparkles className="w-3 h-3" />
                  {aiInvestigationMut.isPending ? "Analyzing..." : "AI Summary"}
                </button>
                <button
                  type="button"
                  disabled={investigationMut.isPending}
                  onClick={() => investigationMut.mutate()}
                  className="text-xs px-2.5 py-1 rounded border border-slate-300 hover:bg-slate-50"
                >
                  {investigationMut.isPending ? "Assessing..." : "Run Assessment"}
                </button>
              </div>
            </div>
            {aiInvestigation && (
              <div className="mb-3 rounded border border-indigo-200 bg-indigo-50/60 p-3 text-xs space-y-1.5">
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-indigo-900">
                    {aiInvestigation.ai_assisted ? "AI-Assisted Summary" : "Deterministic Fallback"}
                  </span>
                  <span className="font-mono text-[11px] text-indigo-700">
                    {aiInvestigation.provider_used}
                  </span>
                </div>
                <p className="text-slate-800">
                  <strong>Next step:</strong> {aiInvestigation.suggested_next_step}
                </p>
                {aiInvestigation.missing_evidence.length > 0 && (
                  <p className="text-amber-900">
                    <strong>Missing:</strong> {aiInvestigation.missing_evidence.join("; ")}
                  </p>
                )}
              </div>
            )}
            {c.investigations.length === 0 ? (
              <p className="text-xs text-slate-500">
                No investigation summary yet. Click Run Assessment to assemble order & fulfillment signals.
              </p>
            ) : (
              <div className="space-y-2 text-xs">
                <p className="text-slate-800 font-medium">{c.investigations[0]?.summary}</p>
                <p className="text-slate-700 whitespace-pre-line">{c.investigations[0]?.findings}</p>
                {c.investigations[0]?.missing_information && (
                  <div className="rounded bg-amber-50 border border-amber-200 p-2 text-amber-900">
                    <strong>Missing info:</strong> {c.investigations[0].missing_information}
                  </div>
                )}
              </div>
            )}
          </section>

          <section className="bg-white rounded-lg border border-slate-200 p-4 shadow-xs space-y-3">
            <h2 className="text-sm font-semibold text-slate-900">Evidence ({c.evidence_items.length})</h2>
            {c.evidence_items.map((ev) => (
              <div key={ev.id} className="text-xs border border-slate-100 rounded p-2.5 bg-slate-50">
                <div className="flex justify-between font-medium text-slate-800">
                  <span>{ev.evidence_type}</span>
                  <span className="text-slate-500">
                    {ev.provenance ? `${ev.provenance} · ` : ""}
                    {ev.source}
                  </span>
                </div>
                <p className="text-slate-700 mt-1">{ev.description}</p>
                {ev.source_reference && (
                  <div className="text-slate-400 mt-1">Ref: {ev.source_reference}</div>
                )}
              </div>
            ))}
            <form
              onSubmit={(e) => {
                e.preventDefault();
                if (evDesc.trim().length >= 3) evidenceMut.mutate();
              }}
              className="pt-2 border-t border-slate-100 space-y-2"
            >
              <div className="grid grid-cols-2 gap-2">
                <input
                  value={evType}
                  onChange={(e) => setEvType(e.target.value)}
                  placeholder="Type (e.g. pack_weight)"
                  className="rounded border border-slate-300 px-2 py-1 text-xs"
                />
                <input
                  value={evSource}
                  onChange={(e) => setEvSource(e.target.value)}
                  placeholder="Source (warehouse/support)"
                  className="rounded border border-slate-300 px-2 py-1 text-xs"
                />
              </div>
              <input
                value={evRef}
                onChange={(e) => setEvRef(e.target.value)}
                placeholder="Reference ID (optional)"
                className="w-full rounded border border-slate-300 px-2 py-1 text-xs"
              />
              <textarea
                value={evDesc}
                onChange={(e) => setEvDesc(e.target.value)}
                placeholder="Describe observed evidence..."
                rows={2}
                className="w-full rounded border border-slate-300 px-2 py-1 text-xs"
              />
              <button
                type="submit"
                disabled={evidenceMut.isPending || evDesc.trim().length < 3}
                className="px-3 py-1.5 rounded bg-slate-900 text-white text-xs font-medium disabled:opacity-40"
              >
                Add Evidence
              </button>
            </form>
          </section>

          <section className="bg-white rounded-lg border border-slate-200 p-4 shadow-xs space-y-3">
            <h2 className="text-sm font-semibold text-slate-900">
              Warehouse Follow-ups ({c.follow_ups.length})
            </h2>
            {c.follow_ups.map((fu) => (
              <div key={fu.id} className="text-xs border border-slate-200 rounded p-3 space-y-2">
                <div className="flex justify-between items-center">
                  <span className="font-semibold text-slate-900">{fu.warehouse_id}</span>
                  <span
                    className={`px-2 py-0.5 rounded font-medium ${
                      fu.status === "failed"
                        ? "bg-rose-100 text-rose-800"
                        : fu.status === "resolved"
                        ? "bg-emerald-100 text-emerald-800"
                        : "bg-orange-100 text-orange-800"
                    }`}
                  >
                    {fu.status}
                  </span>
                </div>
                <p className="text-slate-700">{fu.message}</p>
                {fu.error_message && (
                  <div className="text-rose-700 bg-rose-50 p-2 rounded">
                    Dispatch failed: {fu.error_message}
                  </div>
                )}
                {fu.response ? (
                  <div className="bg-emerald-50 border border-emerald-200 rounded p-2 text-emerald-900">
                    <strong>Warehouse response:</strong> {fu.response}
                  </div>
                ) : (
                  <div className="flex gap-1.5 pt-1">
                    <input
                      value={fuReplyMap[fu.id] || ""}
                      onChange={(e) =>
                        setFuReplyMap((prev) => ({ ...prev, [fu.id]: e.target.value }))
                      }
                      placeholder="Record warehouse response..."
                      className="flex-1 rounded border border-slate-300 px-2 py-1 text-xs"
                    />
                    <button
                      type="button"
                      disabled={(fuReplyMap[fu.id] || "").trim().length < 2}
                      onClick={() =>
                        followUpReplyMut.mutate({
                          followUpId: fu.id,
                          response: fuReplyMap[fu.id] || "",
                        })
                      }
                      className="px-2.5 py-1 rounded bg-slate-800 text-white text-xs font-medium disabled:opacity-40"
                    >
                      Save Reply
                    </button>
                  </div>
                )}
              </div>
            ))}

            <form
              onSubmit={(e) => {
                e.preventDefault();
                if (fuMessage.trim().length >= 5) followUpMut.mutate();
              }}
              className="pt-2 border-t border-slate-100 space-y-2"
            >
              <div className="grid grid-cols-2 gap-2">
                <input
                  value={fuWarehouse}
                  onChange={(e) => setFuWarehouse(e.target.value)}
                  placeholder="Warehouse ID"
                  className="rounded border border-slate-300 px-2 py-1 text-xs"
                />
                <input
                  value={fuRecipient}
                  onChange={(e) => setFuRecipient(e.target.value)}
                  placeholder="Recipient contact"
                  className="rounded border border-slate-300 px-2 py-1 text-xs"
                />
              </div>
              <textarea
                value={fuMessage}
                onChange={(e) => setFuMessage(e.target.value)}
                placeholder="Ask 3PL for pack-station scan, scale weight, or bin count..."
                rows={2}
                className="w-full rounded border border-slate-300 px-2 py-1 text-xs"
              />
              <div className="flex items-center gap-2">
                <button
                  type="submit"
                  disabled={followUpMut.isPending || fuMessage.trim().length < 5}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded bg-slate-900 text-white text-xs font-medium disabled:opacity-40"
                >
                  <Send className="w-3.5 h-3.5" />
                  Send via Mockoon Adapter
                </button>
                <button
                  type="button"
                  disabled={aiDraftFollowUpMut.isPending}
                  onClick={() => aiDraftFollowUpMut.mutate()}
                  className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded border border-indigo-200 bg-indigo-50 text-indigo-800 text-xs font-medium"
                >
                  <Sparkles className="w-3 h-3" />
                  {aiDraftFollowUpMut.isPending ? "Drafting..." : "AI Draft"}
                </button>
              </div>
            </form>
          </section>

          <section className="bg-white rounded-lg border border-slate-200 p-4 shadow-xs space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold text-slate-900">Resolution & Verification</h2>
              <button
                type="button"
                disabled={aiResRecMut.isPending}
                onClick={() => aiResRecMut.mutate()}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded border border-indigo-200 bg-indigo-50 text-indigo-800 text-xs font-medium"
              >
                <Sparkles className="w-3 h-3" />
                {aiResRecMut.isPending ? "Recommending..." : "AI Recommend"}
              </button>
            </div>
            {aiResRec && (
              <div className="rounded border border-indigo-200 bg-indigo-50/60 p-2.5 text-xs text-indigo-900">
                <strong>{aiResRec.ai_assisted ? "AI-Assisted" : "Deterministic Fallback"}:</strong>{" "}
                {aiResRec.suggested_resolution} (confidence {Math.round(aiResRec.confidence * 100)}%) —{" "}
                {aiResRec.remaining_uncertainty}
              </div>
            )}
            <p className="text-xs text-slate-500">
              Customer-impacting resolutions require explicit human approval before verification.
            </p>
            {c.resolutions.map((res) => (
              <div key={res.id} className="text-xs border border-slate-200 rounded p-3 space-y-2">
                <div className="flex justify-between items-center">
                  <span className="font-semibold text-slate-900">{res.resolution_type}</span>
                  <span className="px-2 py-0.5 rounded bg-slate-100 text-slate-800 font-medium">
                    Approval: {res.approval_status} · Exec: {res.execution_status}
                  </span>
                </div>
                <p className="text-slate-700">{res.recommendation}</p>
                {res.customer_message_draft && (
                  <div className="bg-slate-50 border border-slate-200 rounded p-2 text-slate-600">
                    <strong>Customer draft:</strong> {res.customer_message_draft}
                  </div>
                )}
                {res.approval_status === "pending" && (
                  <div className="flex gap-2">
                    <button
                      type="button"
                      onClick={() => approveMut.mutate({ resolutionId: res.id, approved: true })}
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-emerald-700 text-white font-medium"
                    >
                      <CheckCircle2 className="w-3.5 h-3.5" /> Approve
                    </button>
                    <button
                      type="button"
                      onClick={() => approveMut.mutate({ resolutionId: res.id, approved: false })}
                      className="px-2.5 py-1 rounded border border-rose-300 text-rose-700 font-medium"
                    >
                      Reject
                    </button>
                  </div>
                )}
                {res.approval_status === "approved" && res.execution_status !== "executed" && (
                  <div className="flex gap-1.5">
                    <input
                      value={verifyNotesMap[res.id] || ""}
                      onChange={(e) =>
                        setVerifyNotesMap((prev) => ({ ...prev, [res.id]: e.target.value }))
                      }
                      placeholder="Verification confirmation (e.g. replacement tracking)..."
                      className="flex-1 rounded border border-slate-300 px-2 py-1 text-xs"
                    />
                    <button
                      type="button"
                      disabled={(verifyNotesMap[res.id] || "").trim().length < 3}
                      onClick={() =>
                        verifyMut.mutate({
                          resolutionId: res.id,
                          notes: verifyNotesMap[res.id] || "",
                        })
                      }
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-slate-900 text-white font-medium disabled:opacity-40"
                    >
                      <ShieldCheck className="w-3.5 h-3.5" /> Verify & Close
                    </button>
                  </div>
                )}
                {res.verification_notes && (
                  <div className="text-emerald-800 bg-emerald-50 p-2 rounded">
                    <strong>Verified:</strong> {res.verification_notes}
                  </div>
                )}
              </div>
            ))}

            <form
              onSubmit={(e) => {
                e.preventDefault();
                if (resRecommendation.trim().length >= 5) resolutionMut.mutate();
              }}
              className="pt-2 border-t border-slate-100 space-y-2"
            >
              <select
                value={resType}
                onChange={(e) => setResType(e.target.value as ResolutionType)}
                className="w-full rounded border border-slate-300 px-2 py-1 text-xs bg-white"
              >
                <option value="replacement_recommended">Replacement Recommended</option>
                <option value="refund_recommended">Refund Recommended</option>
                <option value="no_action_required">No Action Required</option>
                <option value="warehouse_investigation">Warehouse Investigation</option>
                <option value="escalation">Escalation</option>
              </select>
              <textarea
                value={resRecommendation}
                onChange={(e) => setResRecommendation(e.target.value)}
                placeholder="Resolution recommendation..."
                rows={2}
                className="w-full rounded border border-slate-300 px-2 py-1 text-xs"
              />
              <textarea
                value={resCustomerMsg}
                onChange={(e) => setResCustomerMsg(e.target.value)}
                placeholder="Customer message draft (optional)..."
                rows={2}
                className="w-full rounded border border-slate-300 px-2 py-1 text-xs"
              />
              <button
                type="submit"
                disabled={resolutionMut.isPending || resRecommendation.trim().length < 5}
                className="px-3 py-1.5 rounded bg-slate-900 text-white text-xs font-medium disabled:opacity-40"
              >
                Propose Resolution
              </button>
            </form>
          </section>
        </div>

        {/* Right column: Audit Timeline */}
        <div className="lg:col-span-3">
          <section className="bg-white rounded-lg border border-slate-200 p-4 shadow-xs space-y-4">
            <h2 className="text-sm font-semibold text-slate-900">Audit Timeline</h2>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                if (noteInput.trim().length >= 2) noteMut.mutate(noteInput.trim());
              }}
              className="space-y-2"
            >
              <textarea
                value={noteInput}
                onChange={(e) => setNoteInput(e.target.value)}
                placeholder="Add internal note..."
                rows={2}
                className="w-full rounded border border-slate-300 px-2 py-1.5 text-xs"
              />
              <button
                type="submit"
                disabled={noteMut.isPending || noteInput.trim().length < 2}
                className="w-full px-3 py-1.5 rounded bg-slate-800 text-white text-xs font-medium disabled:opacity-40"
              >
                Add Note
              </button>
            </form>
            <div className="space-y-3 max-h-[600px] overflow-y-auto pr-1">
              {c.activities.map((act) => (
                <div key={act.id} className="text-xs border-l-2 border-slate-200 pl-3 py-0.5">
                  <div className="font-mono text-[11px] text-slate-500">{act.action_type}</div>
                  <div className="text-slate-800 mt-0.5">{act.description}</div>
                  <div className="text-slate-400 mt-0.5">
                    {act.actor} · {formatDateTime(act.created_at)}
                  </div>
                </div>
              ))}
            </div>
          </section>
        </div>
      </div>
    </div>
  );
}
