import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { CasesListPage } from "./CasesListPage";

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

describe("CasesListPage", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders case rows and validates new case form", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(
        JSON.stringify({
          items: [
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
              summary: "Missing shirt",
              due_at: null,
              is_overdue: false,
              created_at: "2026-12-16T10:00:00Z",
              updated_at: "2026-12-16T12:00:00Z",
              closed_at: null,
              version: 1,
            },
          ],
          total: 1,
          page: 1,
          page_size: 20,
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      )
    );

    renderWithProviders(<CasesListPage />);

    await waitFor(() => {
      expect(screen.getByText("FED-1001")).toBeInTheDocument();
      expect(screen.getByText("Maya Lin")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /new case/i }));
    fireEvent.click(screen.getByRole("button", { name: /create case/i }));

    await waitFor(() => {
      expect(screen.getByText("Summary must be at least 5 characters")).toBeInTheDocument();
    });
  });
});
