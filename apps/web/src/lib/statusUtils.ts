import type { CaseStatus, Priority } from "../types/api";

export const STATUS_LABELS: Record<CaseStatus, string> = {
  new: "New",
  context_gathering: "Context gathering",
  investigating: "Investigating",
  waiting_for_warehouse: "Waiting for warehouse",
  evidence_received: "Evidence received",
  resolution_proposed: "Resolution proposed",
  awaiting_approval: "Awaiting approval",
  executing_resolution: "Executing resolution",
  verified_closed: "Verified closed",
  unable_to_resolve: "Unable to resolve",
  cancelled: "Cancelled",
  duplicate: "Duplicate",
  reopened: "Reopened",
};

export const ALLOWED_TRANSITIONS: Record<CaseStatus, CaseStatus[]> = {
  new: ["context_gathering", "investigating", "duplicate", "cancelled"],
  context_gathering: ["investigating", "waiting_for_warehouse", "duplicate", "cancelled"],
  investigating: [
    "waiting_for_warehouse",
    "evidence_received",
    "resolution_proposed",
    "unable_to_resolve",
    "duplicate",
    "cancelled",
  ],
  waiting_for_warehouse: [
    "evidence_received",
    "investigating",
    "resolution_proposed",
    "unable_to_resolve",
    "cancelled",
  ],
  evidence_received: [
    "investigating",
    "waiting_for_warehouse",
    "resolution_proposed",
    "unable_to_resolve",
  ],
  resolution_proposed: [
    "awaiting_approval",
    "executing_resolution",
    "investigating",
    "verified_closed",
  ],
  awaiting_approval: ["executing_resolution", "investigating", "resolution_proposed", "cancelled"],
  executing_resolution: ["verified_closed", "investigating", "unable_to_resolve"],
  verified_closed: ["reopened"],
  unable_to_resolve: ["reopened"],
  cancelled: ["reopened"],
  duplicate: ["reopened"],
  reopened: [
    "context_gathering",
    "investigating",
    "waiting_for_warehouse",
    "resolution_proposed",
    "cancelled",
  ],
};

export const STATUS_STYLES: Record<CaseStatus, string> = {
  new: "bg-sky-50 text-sky-700 border-sky-200",
  context_gathering: "bg-indigo-50 text-indigo-700 border-indigo-200",
  investigating: "bg-amber-50 text-amber-800 border-amber-200",
  waiting_for_warehouse: "bg-orange-50 text-orange-800 border-orange-200",
  evidence_received: "bg-teal-50 text-teal-800 border-teal-200",
  resolution_proposed: "bg-violet-50 text-violet-800 border-violet-200",
  awaiting_approval: "bg-fuchsia-50 text-fuchsia-800 border-fuchsia-200",
  executing_resolution: "bg-blue-50 text-blue-800 border-blue-200",
  verified_closed: "bg-emerald-50 text-emerald-800 border-emerald-200",
  unable_to_resolve: "bg-rose-50 text-rose-800 border-rose-200",
  cancelled: "bg-slate-100 text-slate-600 border-slate-200",
  duplicate: "bg-slate-100 text-slate-600 border-slate-200",
  reopened: "bg-yellow-50 text-yellow-800 border-yellow-200",
};

export const PRIORITY_STYLES: Record<Priority, string> = {
  low: "bg-slate-100 text-slate-700",
  medium: "bg-blue-50 text-blue-700",
  high: "bg-amber-100 text-amber-800",
  urgent: "bg-rose-100 text-rose-800",
};

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  return new Date(iso).toLocaleString("en-US", {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}
