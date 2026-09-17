/**
 * API Response Types
 * 
 * Type definitions for API responses
 */

export interface HealthResponse {
  status: string
  environment: string
  version: string
  timestamp: string
  allow_approval_retest: boolean
}

export interface ReadinessResponse {
  status: string
  database: boolean
  cache: boolean
  timestamp: string
}

export interface ApiError {
  detail: string
  status_code?: number
}

export interface PaginatedResponse<T> {
  total: number
  skip: number
  limit: number
  items: T[]
}

export interface PaginationParams {
  skip?: number
  limit?: number
}

// AWS account types
export interface AWSAccountConnect {
  role_arn: string;
  region?: string;
}

export interface AWSAccountConnectResponse {
  account_id: string;
  alias?: string;
  region: string;
  status: string;
  message?: string;
}

export interface AWSAccountResponse {
  id: number;
  aws_account_id: string;
  account_name?: string;
  role_arn: string;
  default_region: string;
  is_active: boolean;
}

export interface AWSAccountListResponse {
  accounts: AWSAccountResponse[];
  total: number;
}

export interface ConnectedAccount {
  id: number
  aws_account_id: string
  account_name?: string
  default_region: string
  is_active: boolean
}

export interface SpendDataPoint {
  date: string
  amount: number
  currency: string
}

export interface MonthlySpendPoint {
  year: number
  month: number
  amount: number
  currency: string
}

export interface RankedEntry {
  name: string
  amount: number
  currency: string
  percentage: number
}

export interface TrendDataPoint {
  date: string
  amount: number
  currency: string
  rolling_avg_7d?: number
}

export interface MonthOverMonth {
  current_month_label: string
  previous_month_label: string
  current_amount: number
  previous_amount: number
  change_amount: number
  change_pct?: number
  currency: string
}

export interface DashboardResponse {
  generated_at: string
  window_start: string
  window_end: string
  currency: string
  connected_accounts: ConnectedAccount[]
  account_count: number
  total_spend: number
  monthly_spend: MonthlySpendPoint[]
  daily_spend: SpendDataPoint[]
  top_services: RankedEntry[]
  top_regions: RankedEntry[]
  spend_trend: TrendDataPoint[]
  month_over_month?: MonthOverMonth
}

export interface ServiceSummary {
  resource_type: string
  count: number
}

export interface InventorySyncResponse {
  aws_account_id: string
  region: string
  regions_scanned: number
  regions: string[]
  synced_at: string
  total_resources: number
  created: number
  updated: number
  deleted: number
  by_service: ServiceSummary[]
  errors: string[]
}

export interface CostSyncResponse {
  aws_account_id: string
  synced_at: string
  granularity: string
  metric: string
  imported: number
  updated: number
  skipped: number
  total_fetched: number
  errors: string[]
}

export interface CloudResourceRead {
  id: number
  aws_account_id: string
  resource_id: string
  resource_type: string
  service: string
  region: string
  name: string | null
  status: string | null
  arn: string | null
  tags: Record<string, any>
  metadata: Record<string, any>
  discovered_at: string
  updated_at: string
}

export interface ServiceGroup {
  resource_type: string
  count: number
  resources: CloudResourceRead[]
}

export interface GroupedInventoryResponse {
  total: number
  services: ServiceGroup[]
  hidden_default_count?: number
}


export interface CostSummaryResponse {
  aws_account_id: string
  start_date: string
  end_date: string
  currency: string
  total_spend: number
  daily_spend: SpendDataPoint[]
  monthly_spend: MonthlySpendPoint[]
}

export interface CostServicesResponse {
  aws_account_id: string
  start_date: string
  end_date: string
  currency: string
  total_spend: number
  top_services: RankedEntry[]
}

export interface CostRegionsResponse {
  aws_account_id: string
  start_date: string
  end_date: string
  currency: string
  total_spend: number
  top_regions: RankedEntry[]
}

export interface CostTrendResponse {
  aws_account_id: string
  start_date: string
  end_date: string
  currency: string
  spend_trend: TrendDataPoint[]
  month_over_month?: MonthOverMonth
}

// Live Cost Explorer analysis (GET /cost/analysis/*)
export interface DailyServiceCostRecord {
  date: string
  service: string
  amount: number | string
  currency: string
  estimated?: boolean
}

export interface DailyCostAnalysisResponse {
  aws_account_id: string
  start_date: string
  end_date: string
  currency: string
  total_cost: number | string
  records: DailyServiceCostRecord[]
}

export interface ServiceCostAnalysisResponse {
  aws_account_id: string
  start_date: string
  end_date: string
  currency: string
  total_cost: number | string
  services: RankedEntry[]
}

// ---------------------------------------------------------------------------
// Resource Intelligence  (GET /api/v1/intelligence/resources)
// ---------------------------------------------------------------------------

export type DataSourceStatus = 'available' | 'unavailable' | 'unsupported'
export type CostAttributionLevel = 'service_region_allocated' | 'none'

export interface IntelligenceMetricPoint {
  metric_name: string
  timestamp: string
  value: number | null
  unit: string
  statistic: string
}

export interface ResourceMetricsIntelligence {
  status: DataSourceStatus
  records: IntelligenceMetricPoint[]
  metrics_with_data: string[]
  metrics_without_data: string[]
  error: string | null
}

export interface ResourceCostIntelligence {
  status: DataSourceStatus
  cost: number | null
  currency: string | null
  attribution: CostAttributionLevel
  pool_service: string | null
  pool_region: string | null
  pool_total: number | null
  resources_in_pool: number | null
  error: string | null
}

export interface ResourceIntelligenceRecord {
  account_id: number
  aws_account_id: string
  resource_id: string
  resource_type: string
  service: string
  region: string
  status: string | null
  metadata: Record<string, unknown>
  cost: number | null
  currency: string | null
  cost_attribution: CostAttributionLevel
  cost_detail: ResourceCostIntelligence
  metrics: ResourceMetricsIntelligence
}

export interface ResourceIntelligenceResponse {
  account_id: number
  aws_account_id: string
  cost_start_date: string
  cost_end_date: string
  metrics_start_time: string
  metrics_end_time: string
  resources: ResourceIntelligenceRecord[]
  total: number
}

// ---------------------------------------------------------------------------
// Optimization Findings  (GET /api/v1/optimization/findings)
// ---------------------------------------------------------------------------

export type FindingSeverity = 'critical' | 'high' | 'medium' | 'low' | 'info'
export type FindingConfidence = 'high' | 'medium' | 'low' | 'insufficient_data'

export interface OptimizationFinding {
  account_id: number
  aws_account_id: string
  resource_id: string
  resource_type: string
  service: string
  region: string
  rule_id: string
  title: string
  severity: FindingSeverity
  reason: string
  evidence: Record<string, unknown>
  estimated_monthly_savings: number | null
  currency: string | null
  confidence: FindingConfidence
  recommended_action: string
}

export interface OptimizationFindingsResponse {
  account_id: number
  aws_account_id: string
  cost_start_date: string
  cost_end_date: string
  metrics_start_time: string
  metrics_end_time: string
  findings: OptimizationFinding[]
  total: number
}


// ---------------------------------------------------------------------------
// Human Approvals & Audit Logs
// ---------------------------------------------------------------------------

export type ApprovalStatus = 'pending' | 'approved' | 'rejected' | 'executing' | 'executed' | 'failed'

export type ApprovalExecutionMode = 'direct_aws' | 'terraform_iac'

export type IacRemediationRunStatus =
  | 'generating'
  | 'pr_created'
  | 'plan_running'
  | 'plan_passed'
  | 'plan_failed'
  | 'awaiting_merge'
  | 'applying'
  | 'applied'
  | 'failed'

export interface ApprovalRemediationRunSummary {
  id: number
  status: IacRemediationRunStatus
}

/** Rules that support Terraform + GitHub PR execution at approval time. */
export const TERRAFORM_IAC_APPROVAL_RULES = new Set(['ebs_gp2_to_gp3'])
export type AuditAction = 'request_approval' | 'approve' | 'reject' | 'execute_start' | 'execute_success' | 'execute_failure'

export interface UserMinResponse {
  id: number
  username: string
  email: string
}

export interface ApprovalRequestResponse {
  id: number
  created_at: string
  updated_at: string
  aws_account_id: number
  requester_id: number | null
  approver_id: number | null
  rule_id: string
  resource_id: string
  resource_type: string
  region: string
  estimated_savings: number | null
  currency: string
  evidence: Record<string, any>
  status: ApprovalStatus
  execution_mode: ApprovalExecutionMode
  iac_remediation_run?: ApprovalRemediationRunSummary | null
  rejection_reason: string | null
  execution_result: Record<string, any> | null
  approved_at: string | null
  rejected_at: string | null
  requester?: UserMinResponse
  approver?: UserMinResponse
}

export interface ApprovalRequestListResponse {
  requests: ApprovalRequestResponse[]
  total: number
}

export interface AuditLogResponse {
  id: number
  created_at: string
  updated_at: string
  user_id: number | null
  action: AuditAction
  target_type: string
  target_id: number | null
  details: Record<string, any>
  user?: UserMinResponse
}

export interface AuditLogListResponse {
  logs: AuditLogResponse[]
  total: number
}

export type SavingsMeasurementStatus =
  | 'awaiting_data'
  | 'measuring'
  | 'measured'
  | 'insufficient_data'
  | 'failed'
  | 'not_applicable'

export type SavingsMeasurementBasis =
  | 'service_region_allocated'
  | 'service_region_level'
  | 'insufficient_data'
  | 'not_applicable'

export interface SavingsMeasurementResponse {
  id: number
  created_at: string
  updated_at: string
  approval_request_id: number
  aws_account_id: number
  rule_id: string
  resource_id: string
  resource_type: string
  service: string
  region: string
  execution_at: string | null
  estimated_savings: number | null
  currency: string
  baseline_start_date: string | null
  baseline_end_date: string | null
  observation_start_date: string | null
  observation_end_date: string | null
  baseline_cost: number | null
  observation_cost: number | null
  realized_savings: number | null
  realized_savings_monthly: number | null
  measurement_basis: SavingsMeasurementBasis
  measurement_status: SavingsMeasurementStatus
  details: Record<string, unknown>
  measured_at: string | null
}

export interface SavingsMeasurementListResponse {
  measurements: SavingsMeasurementResponse[]
  total: number
}

export type TerraformStateBackendType = 's3'
export type TerraformManagementStatus =
  | 'terraform_managed'
  | 'terraform_unmanaged'
  | 'unknown'
export type TerraformIndexStatus = 'idle' | 'refreshing' | 'succeeded' | 'failed'

export interface TerraformBindingCreate {
  aws_account_id: number
  name: string
  repository_identifier?: string | null
  github_installation_id?: number | null
  default_branch?: string
  terraform_root_path?: string
  state_backend_type?: TerraformStateBackendType
  state_s3_bucket?: string | null
  state_s3_key?: string | null
  state_s3_region?: string | null
  state_role_arn?: string | null
  workspace_name?: string | null
  is_enabled?: boolean
}

export interface TerraformBindingResponse {
  id: number
  created_at: string
  updated_at: string
  aws_account_id: number
  name: string
  is_enabled: boolean
  repository_identifier: string | null
  github_installation_id: number | null
  default_branch: string
  terraform_root_path: string
  state_backend_type: TerraformStateBackendType
  state_s3_bucket: string | null
  state_s3_key: string | null
  state_s3_region: string | null
  state_role_arn: string | null
  workspace_name: string | null
  index_status: TerraformIndexStatus
  last_indexed_at: string | null
  index_error: string | null
  indexed_resource_count: number
  github_connected: boolean
}

export interface TerraformBindingListResponse {
  bindings: TerraformBindingResponse[]
  total: number
}

export interface IacRemediationRunCreateRequest {
  approval_request_id: number
}

export interface IacRemediationRunResponse {
  id: number
  created_at: string
  updated_at: string
  approval_request_id: number
  aws_account_id: number
  terraform_binding_id: number
  initiated_by_user_id?: number | null
  status: IacRemediationRunStatus
  rule_id: string
  resource_id: string
  resource_type: string
  terraform_address?: string | null
  terraform_resource_type?: string | null
  repository_identifier?: string | null
  default_branch: string
  remediation_branch?: string | null
  pull_request_number?: number | null
  pull_request_url?: string | null
  commit_sha?: string | null
  planned_commit_sha?: string | null
  plan_summary?: string | null
  plan_started_at?: string | null
  plan_completed_at?: string | null
  awaiting_merge_at?: string | null
  merged_commit_sha?: string | null
  applying_at?: string | null
  apply_workflow_dispatched_at?: string | null
  apply_started_at?: string | null
  apply_completed_at?: string | null
  applied_commit_sha?: string | null
  apply_summary?: string | null
  error_code?: string | null
  error_message?: string | null
}

export interface ApplyResultPayload {
  success: boolean
  summary?: string | null
  applied_commit_sha?: string | null
  error_code?: string | null
  error_message?: string | null
}

export interface IacRemediationRunListResponse {
  runs: IacRemediationRunResponse[]
  total: number
}

export interface GitHubConnectionTestResponse {
  accessible: boolean
  repository_identifier?: string | null
  default_branch: string
  terraform_root_path: string
  installation_id?: number | null
  file_count: number
  reason_code?: string | null
  message?: string | null
}

export interface TerraformIndexRefreshResponse {
  binding_id: number
  index_status: TerraformIndexStatus
  indexed_resource_count: number
  last_indexed_at: string | null
  index_error: string | null
}

export interface TerraformChangeGenerationRequest {
  aws_account_id: number
  resource_id: string
  resource_type: string
  rule_id?: string
}

export interface TerraformChangeResult {
  success: boolean
  rule_id: string
  aws_resource_id: string
  resource_type: string
  change_type?: string | null
  changed_attributes: string[]
  original_value?: string | null
  proposed_value?: string | null
  unified_diff?: string | null
  reason?: string | null
  terraform_address?: string | null
  terraform_resource_type?: string | null
  binding_id?: number | null
  repository_identifier?: string | null
  source_file_path?: string | null
  generated_at: string
}

export interface TerraformPlanValidationRequest {
  aws_account_id: number
  resource_id: string
  resource_type: string
  rule_id?: string
}

export interface TerraformPlanValidationResult {
  success: boolean
  safe: boolean
  status: string
  rule_id: string
  aws_resource_id: string
  resource_type: string
  reason_code?: string | null
  message?: string | null
  terraform_address?: string | null
  terraform_resource_type?: string | null
  binding_id?: number | null
  source_file_path?: string | null
  expected_change?: Record<string, string> | null
  observed_action?: string[] | null
  changed_attributes: string[]
  rejected_changes: string[]
  terraform_version?: string | null
  init_succeeded: boolean
  plan_succeeded: boolean
  validation_succeeded: boolean
  generated_at: string
  duration_ms?: number | null
}

export interface TerraformManagementStatusResponse {
  aws_account_id: number
  resource_id: string
  resource_type: string
  management_status: TerraformManagementStatus
  reason?: string | null
  terraform_binding_id?: number | null
  terraform_address?: string | null
  terraform_resource_type?: string | null
  repository_identifier?: string | null
  workspace_name?: string | null
  matches: Record<string, unknown>[]
  details: Record<string, unknown>
}



