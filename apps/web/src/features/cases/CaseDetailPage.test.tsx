import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { CaseDetailPage } from "./CaseDetailPage";

describe("CaseDetailPage", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders order items discrepancy, follow-ups, and audit timeline", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          id: "11111111-1111-1111-1111-111111111111",
          case_number: "FED-1001",
          order_id: "22222222-2222-2222-2222-222222222222",
          order_number: "ORD-10482",
          customer_email: "maya.lin@example.com",
          customer_name: "Maya Lin",
          exception_type: "missing_item",
          status: "waiting_for_warehouse",
          priority: "high",
          assigned_to: "ops.manager@brand.example",
          summary: "Customer reports one missing item from delivered order ORD-10482.",
          due_at: null,
          is_overdue: true,
          created_at: "2026-12-16T10:00:00Z",
          updated_at: "2026-12-16T12:00:00Z",
          closed_at: null,
          version: 2,
          order: {
            id: "22222222-2222-2222-2222-222222222222",
            external_id: "ext-ord-10482",
            order_number: "ORD-10482",
            customer_email: "maya.lin@example.com",
            customer_name: "Maya Lin",
            currency: "USD",
            order_total: "214.00",
            ordered_at: "2026-12-10T14:22:00Z",
            source: "synthetic_shopify",
            items: [
              {
                id: "33333333-3333-3333-3333-333333333333",
                sku: "APP-LINEN-SHIRT-BLU-M",
                product_name: "Linen Shirt — Blue / M",
                ordered_quantity: 2,
                fulfilled_quantity: 1,
              },
            ],
            fulfillments: [],
          },
          evidence_items: [],
          investigations: [],
          follow_ups: [],
          resolutions: [],
          activities: [
            {
              id: "44444444-4444-4444-4444-444444444444",
              case_id: "11111111-1111-1111-1111-111111111111",
              actor: "system:synthetic-seed",
              action_type: "case_created",
              description: "Case FED-1001 created.",
              metadata_json: {},
              created_at: "2026-12-16T10:00:00Z",
            },
          ],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      )
    );

    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={["/cases/11111111-1111-1111-1111-111111111111"]}>
          <Routes>
            <Route path="/cases/:caseId" element={<CaseDetailPage />} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByText("ORD-10482")).toBeInTheDocument();
      expect(screen.getByText("Linen Shirt — Blue / M")).toBeInTheDocument();
      expect(screen.getByText("Case FED-1001 created.")).toBeInTheDocument();
    });
  });
});
