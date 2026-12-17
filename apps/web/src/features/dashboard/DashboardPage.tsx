import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { getJson } from "../../lib/apiClient";
import { formatDateTime, STATUS_LABELS } from "../../lib/statusUtils";
import type { CaseStatus, DashboardData } from "../../types/api";
import { PriorityBadge, StatusBadge } from "../../components/StatusBadge";

export function DashboardPage() {
  const { data, isLoading, isError, error } = useQuery({
    queryKey: ["dashboard"],
    queryFn: () => getJson<DashboardData>("/api/v1/dashboard"),
  });

  if (isLoading) {
    return (
      <div className="space-y-4">
        <h1 className="text-2xl font-semibold text-slate-900">Operations Dashboard</h1>
        <div className="grid grid-cols-2 lg:grid-cols-6 gap-4">
          {Array.from({ length: 6 }).map((_, idx) => (
            <div key={idx} className="h-24 bg-white rounded-lg border border-slate-200 animate-pulse" />
          ))}
        </div>
      </div>
    );
  }

  if (isError || !data) {
    return (
      <div className="rounded-lg border border-rose-200 bg-rose-50 p-4 text-rose-800">
        <h2 className="font-semibold">Failed to load dashboard</h2>
        <p className="text-sm mt-1">{error instanceof Error ? error.message : "Unknown error"}</p>
      </div>
    );
  }

  const kpis = [
    { label: "Open Cases", value: data.total_open_cases },
    { label: "New", value: data.new_cases },
    { label: "Waiting for Warehouse", value: data.waiting_for_warehouse },
    { label: "Overdue", value: data.overdue_cases, highlight: data.overdue_cases > 0 },
    { label: "Resolved This Month", value: data.resolved_this_month },
    {
      label: "Median Resolution",
      value: data.median_resolution_hours !== null ? `${data.median_resolution_hours}h` : "—",
    },
  ];

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-semibold text-slate-900">Operations Dashboard</h1>
          <p className="text-sm text-slate-500 mt-0.5">
            Missing-item and short-shipment exception queue
          </p>
        </div>
        <Link
          to="/cases"
          className="px-3.5 py-2 rounded-md bg-slate-900 text-white text-sm font-medium hover:bg-slate-800"
        >
          View All Exceptions
        </Link>
      </div>

      <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-4">
        {kpis.map((kpi) => (
          <div
            key={kpi.label}
            className="bg-white rounded-lg border border-slate-200 p-4 shadow-xs"
          >
            <div className="text-xs font-medium text-slate-500">{kpi.label}</div>
            <div
              className={`text-2xl font-semibold mt-1 ${
                kpi.highlight ? "text-rose-600" : "text-slate-900"
              }`}
            >
              {kpi.value}
            </div>
          </div>
        ))}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="lg:col-span-2 bg-white rounded-lg border border-slate-200 shadow-xs">
          <div className="px-5 py-4 border-b border-slate-200 flex items-center justify-between">
            <h2 className="text-sm font-semibold text-slate-900">Cases Requiring Attention</h2>
            <Link to="/cases" className="text-xs font-medium text-slate-600 hover:text-slate-900">
              All cases &rarr;
            </Link>
          </div>
          {data.attention_cases.length === 0 ? (
            <div className="p-6 text-sm text-slate-500">No open cases requiring attention.</div>
          ) : (
            <div className="divide-y divide-slate-100">
              {data.attention_cases.map((c) => (
                <Link
                  key={c.id}
                  to={`/cases/${c.id}`}
                  className="flex items-center justify-between px-5 py-3.5 hover:bg-slate-50 transition-colors"
                >
                  <div className="min-w-0 pr-4">
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-xs font-semibold text-slate-900">
                        {c.case_number}
                      </span>
                      {c.order_number && (
                        <span className="text-xs text-slate-500">{c.order_number}</span>
                      )}
                      {c.is_overdue && (
                        <span className="text-xs font-medium text-rose-600 bg-rose-50 px-1.5 py-0.5 rounded">
                          Overdue
                        </span>
                      )}
                    </div>
                    <p className="text-sm text-slate-700 truncate mt-0.5">{c.summary}</p>
                  </div>
                  <div className="flex items-center gap-2 shrink-0">
                    <PriorityBadge priority={c.priority} />
                    <StatusBadge status={c.status} />
                  </div>
                </Link>
              ))}
            </div>
          )}
        </div>

        <div className="space-y-6">
          <div className="bg-white rounded-lg border border-slate-200 shadow-xs p-5">
            <h2 className="text-sm font-semibold text-slate-900 mb-3">Cases by Status</h2>
            <div className="space-y-2">
              {data.status_breakdown.map((item) => (
                <div key={item.status} className="flex items-center justify-between text-sm">
                  <span className="text-slate-600">
                    {STATUS_LABELS[item.status as CaseStatus] || item.status}
                  </span>
                  <span className="font-semibold text-slate-900">{item.count}</span>
                </div>
              ))}
            </div>
          </div>

          <div className="bg-white rounded-lg border border-slate-200 shadow-xs p-5">
            <h2 className="text-sm font-semibold text-slate-900 mb-3">Recent Activity</h2>
            <div className="space-y-3">
              {data.recent_activity.slice(0, 6).map((act) => (
                <div key={act.id} className="text-xs border-l-2 border-slate-200 pl-3">
                  <div className="text-slate-800 font-medium">{act.description}</div>
                  <div className="text-slate-400 mt-0.5">
                    {act.actor} &middot; {formatDateTime(act.created_at)}
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
