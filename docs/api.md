# API Reference — Fulfillment Exception Desk V1

Base URL: `http://localhost:8000` (versioned endpoints under `/api/v1`). Interactive OpenAPI docs are available at `/docs`.

## Error Convention

All domain and application errors return a consistent JSON structure:

```json
{
  "code": "invalid_transition",
  "message": "Transition from 'new' to 'verified_closed' is not allowed.",
  "details": {
    "current_status": "new",
    "target_status": "verified_closed"
  }
}
```

## Endpoints

### Health & Dashboard
- `GET /health` — Liveness probe.
- `GET /ready` — Readiness probe (executes `SELECT 1` on PostgreSQL).
- `GET /api/v1/dashboard` — Persisted KPIs, status breakdown, attention queue, recent activity.

### Cases
- `GET /api/v1/cases` — Paginated list with `status`, `exception_type`, `priority`, `assigned_to`, `search`, `date_from`, `date_to`, `page`, `page_size`.
- `POST /api/v1/cases` — Create a case (checks for duplicate open cases on the same order + exception type).
- `GET /api/v1/cases/{case_id}` — Full case detail including order, items, fulfillments, evidence, investigations, follow-ups, resolutions, and activity timeline.
- `PATCH /api/v1/cases/{case_id}` — Update `priority`, `summary`, or `due_at` (requires `version`). Status cannot be changed here.
- `POST /api/v1/cases/{case_id}/transition` — Centralized state transition (`target_status`, `version`, optional `reason`).
- `POST /api/v1/cases/{case_id}/assign` — Assign operator (`assigned_to`, `version`).
- `POST /api/v1/cases/{case_id}/notes` — Append an internal note to the audit timeline.
- `GET /api/v1/cases/{case_id}/activity` — List chronological audit entries.
- `POST /api/v1/cases/{case_id}/evidence` — Attach an immutable evidence record.
- `POST /api/v1/cases/{case_id}/investigations` — Generate/record deterministic investigation assessment.
- `POST /api/v1/cases/{case_id}/follow-ups` — Create and optionally dispatch a warehouse follow-up via `WarehouseCommunicationProvider`.
- `POST /api/v1/cases/{case_id}/follow-ups/{follow_up_id}/response` — Record warehouse response and optional evidence.
- `POST /api/v1/cases/{case_id}/resolutions` — Propose a resolution (`no_action_required`, `replacement_recommended`, `refund_recommended`, `warehouse_investigation`, `escalation`).
- `POST /api/v1/cases/{case_id}/resolutions/{resolution_id}/approve` — Explicitly approve or reject a proposed resolution.
- `POST /api/v1/cases/{case_id}/resolutions/{resolution_id}/verify` — Verify execution and close the case (requires `approval_status == "approved"`).

### Imports & Integrations
- `GET /api/v1/imports` — List recent CSV import jobs.
- `POST /api/v1/imports/orders` — Multipart CSV upload (`file`) for orders + items + short-shipment detection.
- `POST /api/v1/imports/fulfillments` — Multipart CSV upload (`file`) for fulfillments.
- `GET /api/v1/imports/{job_id}` — Retrieve import job status and row-level errors.
- `GET /api/v1/integrations/status` — Probe Mockoon adapter health and endpoints.
