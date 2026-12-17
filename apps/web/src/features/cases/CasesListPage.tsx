import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router-dom";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Plus, Search } from "lucide-react";
import { getJson, postJson } from "../../lib/apiClient";
import { formatDateTime, STATUS_LABELS } from "../../lib/statusUtils";
import type { CaseDetail, CaseSummary, PaginatedResponse } from "../../types/api";
import { PriorityBadge, StatusBadge } from "../../components/StatusBadge";

const createCaseSchema = z.object({
  order_number: z.string().optional(),
  customer_name: z.string().optional(),
  customer_email: z.string().email("Invalid email").or(z.literal("")).optional(),
  exception_type: z.string().min(2),
  priority: z.enum(["low", "medium", "high", "urgent"]),
  summary: z.string().min(5, "Summary must be at least 5 characters"),
});

type CreateCaseForm = z.infer<typeof createCaseSchema>;

export function CasesListPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [priorityFilter, setPriorityFilter] = useState("");
  const [page, setPage] = useState(1);
  const [showCreate, setShowCreate] = useState(false);

  const queryParams = new URLSearchParams();
  queryParams.set("page", String(page));
  queryParams.set("page_size", "20");
  if (search.trim()) queryParams.set("search", search.trim());
  if (statusFilter) queryParams.set("status", statusFilter);
  if (priorityFilter) queryParams.set("priority", priorityFilter);

  const { data, isLoading, isError, error } = useQuery({
    queryKey: ["cases", search, statusFilter, priorityFilter, page],
    queryFn: () => getJson<PaginatedResponse<CaseSummary>>(`/api/v1/cases?${queryParams.toString()}`),
  });

  const {
    register,
    handleSubmit,
    reset,
    formState: { errors },
  } = useForm<CreateCaseForm>({
    resolver: zodResolver(createCaseSchema),
    defaultValues: {
      exception_type: "missing_item",
      priority: "high",
      summary: "",
    },
  });

  const createMutation = useMutation({
    mutationFn: (values: CreateCaseForm) =>
      postJson<CaseDetail>("/api/v1/cases", {
        ...values,
        order_number: values.order_number || undefined,
        customer_name: values.customer_name || undefined,
        customer_email: values.customer_email || undefined,
      }),
    onSuccess: (created) => {
      void queryClient.invalidateQueries({ queryKey: ["cases"] });
      void queryClient.invalidateQueries({ queryKey: ["dashboard"] });
      reset();
      setShowCreate(false);
      navigate(`/cases/${created.id}`);
    },
  });

  const totalPages = data ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold text-slate-900">Exceptions</h1>
          <p className="text-sm text-slate-500 mt-0.5">
            Track missing-item and short-shipment investigations
          </p>
        </div>
        <button
          type="button"
          onClick={() => setShowCreate((v) => !v)}
          className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-md bg-slate-900 text-white text-sm font-medium hover:bg-slate-800"
        >
          <Plus className="w-4 h-4" />
          New Case
        </button>
      </div>

      {showCreate && (
        <form
          onSubmit={handleSubmit((vals) => createMutation.mutate(vals))}
          className="bg-white rounded-lg border border-slate-200 p-5 space-y-4 shadow-xs"
        >
          <h2 className="text-base font-semibold text-slate-900">Create Exception Case</h2>
          {createMutation.isError && (
            <div className="p-3 rounded bg-rose-50 border border-rose-200 text-sm text-rose-800">
              {createMutation.error instanceof Error
                ? createMutation.error.message
                : "Failed to create case"}
            </div>
          )}
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">
                Order Number (optional)
              </label>
              <input
                {...register("order_number")}
                placeholder="ORD-10482"
                className="w-full rounded-md border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">
                Customer Name
              </label>
              <input
                {...register("customer_name")}
                placeholder="Maya Lin"
                className="w-full rounded-md border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">
                Customer Email
              </label>
              <input
                {...register("customer_email")}
                placeholder="maya.lin@example.com"
                className="w-full rounded-md border border-slate-300 px-3 py-1.5 text-sm"
              />
              {errors.customer_email && (
                <p className="text-xs text-rose-600 mt-1">{errors.customer_email.message}</p>
              )}
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Priority</label>
              <select
                {...register("priority")}
                className="w-full rounded-md border border-slate-300 px-3 py-1.5 text-sm bg-white"
              >
                <option value="low">Low</option>
                <option value="medium">Medium</option>
                <option value="high">High</option>
                <option value="urgent">Urgent</option>
              </select>
            </div>
            <div className="md:col-span-2">
              <label className="block text-xs font-medium text-slate-700 mb-1">Summary</label>
              <input
                {...register("summary")}
                placeholder="Customer reports 1 missing Linen Shirt from delivered parcel."
                className="w-full rounded-md border border-slate-300 px-3 py-1.5 text-sm"
              />
              {errors.summary && (
                <p className="text-xs text-rose-600 mt-1">{errors.summary.message}</p>
              )}
            </div>
          </div>
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setShowCreate(false)}
              className="px-3 py-1.5 rounded-md border border-slate-300 text-sm text-slate-700 hover:bg-slate-50"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={createMutation.isPending}
              className="px-4 py-1.5 rounded-md bg-slate-900 text-white text-sm font-medium hover:bg-slate-800 disabled:opacity-50"
            >
              {createMutation.isPending ? "Creating..." : "Create Case"}
            </button>
          </div>
        </form>
      )}

      <div className="bg-white rounded-lg border border-slate-200 p-4 flex flex-wrap gap-3 items-center">
        <div className="relative flex-1 min-w-56">
          <Search className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
          <input
            type="search"
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
            placeholder="Search case #, order #, or customer..."
            aria-label="Search cases"
            className="w-full pl-9 pr-3 py-1.5 rounded-md border border-slate-300 text-sm"
          />
        </div>
        <select
          value={statusFilter}
          onChange={(e) => {
            setStatusFilter(e.target.value);
            setPage(1);
          }}
          aria-label="Filter by status"
          className="rounded-md border border-slate-300 px-3 py-1.5 text-sm bg-white"
        >
          <option value="">All Statuses</option>
          {Object.entries(STATUS_LABELS).map(([key, label]) => (
            <option key={key} value={key}>
              {label}
            </option>
          ))}
        </select>
        <select
          value={priorityFilter}
          onChange={(e) => {
            setPriorityFilter(e.target.value);
            setPage(1);
          }}
          aria-label="Filter by priority"
          className="rounded-md border border-slate-300 px-3 py-1.5 text-sm bg-white"
        >
          <option value="">All Priorities</option>
          <option value="urgent">Urgent</option>
          <option value="high">High</option>
          <option value="medium">Medium</option>
          <option value="low">Low</option>
        </select>
      </div>

      {isLoading && (
        <div className="bg-white rounded-lg border border-slate-200 p-8 text-center text-sm text-slate-500">
          Loading cases...
        </div>
      )}

      {isError && (
        <div className="bg-rose-50 rounded-lg border border-rose-200 p-4 text-sm text-rose-800">
          {error instanceof Error ? error.message : "Failed to load cases"}
        </div>
      )}

      {data && data.items.length === 0 && (
        <div className="bg-white rounded-lg border border-slate-200 p-8 text-center text-sm text-slate-500">
          No exception cases match your current filters.
        </div>
      )}

      {data && data.items.length > 0 && (
        <div className="bg-white rounded-lg border border-slate-200 overflow-hidden shadow-xs">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="bg-slate-50 border-b border-slate-200 text-xs uppercase text-slate-500">
                <tr>
                  <th className="px-4 py-3 font-medium">Case</th>
                  <th className="px-4 py-3 font-medium">Order</th>
                  <th className="px-4 py-3 font-medium">Customer</th>
                  <th className="px-4 py-3 font-medium">Status</th>
                  <th className="px-4 py-3 font-medium">Priority</th>
                  <th className="px-4 py-3 font-medium">Assignee</th>
                  <th className="px-4 py-3 font-medium">Updated</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {data.items.map((c) => (
                  <tr key={c.id} className="hover:bg-slate-50">
                    <td className="px-4 py-3 font-mono text-xs font-semibold">
                      <Link to={`/cases/${c.id}`} className="text-slate-900 hover:underline">
                        {c.case_number}
                      </Link>
                      {c.is_overdue && (
                        <span className="ml-2 text-rose-600 font-sans font-medium">Overdue</span>
                      )}
                    </td>
                    <td className="px-4 py-3 text-slate-700">{c.order_number || "—"}</td>
                    <td className="px-4 py-3">
                      <div className="text-slate-900">{c.customer_name || "—"}</div>
                      <div className="text-xs text-slate-500">{c.customer_email || ""}</div>
                    </td>
                    <td className="px-4 py-3">
                      <StatusBadge status={c.status} />
                    </td>
                    <td className="px-4 py-3">
                      <PriorityBadge priority={c.priority} />
                    </td>
                    <td className="px-4 py-3 text-xs text-slate-600">
                      {c.assigned_to || "Unassigned"}
                    </td>
                    <td className="px-4 py-3 text-xs text-slate-500">
                      {formatDateTime(c.updated_at)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="px-4 py-3 border-t border-slate-200 flex items-center justify-between text-xs text-slate-600">
            <span>
              Showing {data.items.length} of {data.total} cases
            </span>
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={page <= 1}
                onClick={() => setPage((p) => p - 1)}
                className="px-2.5 py-1 rounded border border-slate-300 disabled:opacity-40"
              >
                Previous
              </button>
              <span>
                Page {page} of {totalPages}
              </span>
              <button
                type="button"
                disabled={page >= totalPages}
                onClick={() => setPage((p) => p + 1)}
                className="px-2.5 py-1 rounded border border-slate-300 disabled:opacity-40"
              >
                Next
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
