import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { DashboardPage } from "./DashboardPage";

function renderWithProviders(ui: React.ReactElement) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>{ui}</MemoryRouter>
    </QueryClientProvider>
  );
}

describe("DashboardPage", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders persisted dashboard KPIs and attention cases", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          total_open_cases: 12,
          new_cases: 2,
          waiting_for_warehouse: 5,
          overdue_cases: 2,
          resolved_this_month: 3,
          median_resolution_hours: 14.5,
          status_breakdown: [{ status: "waiting_for_warehouse", count: 5 }],
          attention_cases: [
            {
              id: "11111111-1111-1111-1111-111111111111",
              case_number: "FED-1001",
              order_id: null,
              order_number: "ORD-10482",
              customer_email: "maya.lin@example.com",
              customer_name: "Maya Lin",
              exception_type: "missing_item",
              status: "waiting_for_warehouse",
              priority: "high",
              assigned_to: "ops.manager@brand.example",
              summary: "Missing Linen Shirt in ORD-10482",
              due_at: null,
              is_overdue: true,
              created_at: "2026-12-16T10:00:00Z",
              updated_at: "2026-12-16T12:00:00Z",
              closed_at: null,
              version: 1,
            },
          ],
          recent_activity: [],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      )
    );

    renderWithProviders(<DashboardPage />);

    await waitFor(() => {
      expect(screen.getByText("Operations Dashboard")).toBeInTheDocument();
      expect(screen.getByText("12")).toBeInTheDocument();
      expect(screen.getByText("FED-1001")).toBeInTheDocument();
      expect(screen.getByText("ORD-10482")).toBeInTheDocument();
    });
  });

  it("renders error state when API fails", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify({ message: "Database unreachable" }), { status: 503 })
    );

    renderWithProviders(<DashboardPage />);

    await waitFor(() => {
      expect(screen.getByText("Failed to load dashboard")).toBeInTheDocument();
      expect(screen.getByText("Database unreachable")).toBeInTheDocument();
    });
  });
});
