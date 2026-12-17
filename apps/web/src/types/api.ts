export type CaseStatus =
  | "new"
  | "context_gathering"
  | "investigating"
  | "waiting_for_warehouse"
  | "evidence_received"
  | "resolution_proposed"
  | "awaiting_approval"
  | "executing_resolution"
  | "verified_closed"
  | "unable_to_resolve"
  | "cancelled"
  | "duplicate"
  | "reopened";

export type Priority = "low" | "medium" | "high" | "urgent";

export type ResolutionType =
  | "no_action_required"
  | "replacement_recommended"
  | "refund_recommended"
  | "warehouse_investigation"
  | "escalation";

export interface OrderItem {
  id: string;
  sku: string;
  product_name: string;
  ordered_quantity: number;
  fulfilled_quantity: number;
}

export interface Fulfillment {
  id: string;
  external_id: string;
  warehouse_id: string;
  tracking_number: string | null;
  carrier: string | null;
  shipped_at: string | null;
  status: string;
}

export interface Order {
  id: string;
  external_id: string;
  order_number: string;
  customer_email: string;
  customer_name: string;
  currency: string;
  order_total: string;
  ordered_at: string;
  source: string;
  items: OrderItem[];
  fulfillments: Fulfillment[];
}

export interface Evidence {
  id: string;
  case_id: string;
  evidence_type: string;
  provenance?: string;
  description: string;
  source: string;
  source_reference: string | null;
  file_reference: string | null;
  observed_at: string;
  created_at: string;
}

export interface Investigation {
  id: string;
  case_id: string;
  summary: string;
  findings: string;
  missing_information: string | null;
  created_at: string;
  updated_at: string;
}

export interface WarehouseFollowUp {
  id: string;
  case_id: string;
  warehouse_id: string;
  recipient: string | null;
  message: string;
  status: string;
  due_at: string | null;
  sent_at: string | null;
  responded_at: string | null;
  response: string | null;
  external_reference: string | null;
  error_message: string | null;
  created_at: string;
  updated_at: string;
}

export interface Resolution {
  id: string;
  case_id: string;
  resolution_type: ResolutionType;
  recommendation: string;
  customer_message_draft: string | null;
  approval_status: string;
  approved_by: string | null;
  approved_at: string | null;
  execution_status: string;
  executed_at: string | null;
  verification_notes: string | null;
  verified_by: string | null;
  verified_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface Activity {
  id: string;
  case_id: string;
  actor: string;
  action_type: string;
  description: string;
  metadata_json: Record<string, unknown>;
  created_at: string;
}

export interface CaseSummary {
  id: string;
  case_number: string;
  order_id: string | null;
  order_number: string | null;
  customer_email: string | null;
  customer_name: string | null;
  exception_type: string;
  status: CaseStatus;
  priority: Priority;
  assigned_to: string | null;
  summary: string;
  due_at: string | null;
  is_overdue: boolean;
  created_at: string;
  updated_at: string;
  closed_at: string | null;
  version: number;
}

export interface CaseDetail extends CaseSummary {
  order: Order | null;
  evidence_items: Evidence[];
  investigations: Investigation[];
  follow_ups: WarehouseFollowUp[];
  resolutions: Resolution[];
  activities: Activity[];
}

export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

export interface StatusCount {
  status: string;
  count: number;
}

export interface DashboardData {
  total_open_cases: number;
  new_cases: number;
  waiting_for_warehouse: number;
  overdue_cases: number;
  resolved_this_month: number;
  median_resolution_hours: number | null;
  status_breakdown: StatusCount[];
  attention_cases: CaseSummary[];
  recent_activity: Activity[];
}

export interface ImportJob {
  id: string;
  source: string;
  status: string;
  total_rows: number;
  successful_rows: number;
  failed_rows: number;
  error_summary: Array<{ row_number: number; identifier?: string; error: string }>;
  created_at: string;
  completed_at: string | null;
}

export interface AdapterStatus {
  name: string;
  base_url: string;
  healthy: boolean;
  last_successful_request: string | null;
  last_error: string | null;
  endpoints: string[];
}

export interface AIInvestigationResult {
  facts_established: string[];
  discrepancies: string[];
  missing_evidence: string[];
  unverified_assumptions: string[];
  suggested_next_step: string;
  evidence_references: string[];
  ai_assisted: boolean;
  provider_used: string;
}

export interface AIFollowUpDraftResult {
  subject: string;
  draft_message: string;
  requested_evidence: string[];
  ai_assisted: boolean;
  provider_used: string;
}

export interface AIResolutionRecommendationResult {
  suggested_resolution: ResolutionType;
  reason: string;
  supporting_evidence_references: string[];
  confidence: number;
  remaining_uncertainty: string;
  human_approval_required: boolean;
  ai_assisted: boolean;
  provider_used: string;
}

export interface AgentStep {
  id: string;
  step_number: number;
  decision_category: string;
  tool_name: string | null;
  result_summary: string | null;
  duration_ms: number;
  outcome: string;
  error_category: string | null;
}

export interface AgentRun {
  id: string;
  case_id: string;
  goal: string;
  status: string;
  result_json: Record<string, unknown> | null;
  iteration_count: number;
  tool_call_count: number;
  model_provider: string | null;
  model_name: string | null;
  execution_mode?: string;
  created_at: string;
  steps: AgentStep[];
}

export interface ActionApproval {
  id: string;
  case_id: string;
  run_id: string | null;
  action_type: string;
  payload_hash: string;
  payload_json: Record<string, unknown>;
  status: string;
  approved_by: string | null;
  approved_at: string | null;
  expires_at: string;
  created_at: string;
}
