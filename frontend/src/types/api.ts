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
  tags: Record<string, string>
  metadata: Record<string, unknown>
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
  remediation_supported: boolean
  remediation_action: string | null
  required_permissions: string[]
}

export interface OptimizationRuleCapability {
  rule_id: string
  service: string
  display_name: string
  description: string
  remediation_supported: boolean
  remediation_action: string | null
  required_read_permissions: string[]
  required_mutation_permissions: string[]
}

export interface OptimizationCapabilitiesResponse {
  total_rules: number
  services: string[]
  rules: OptimizationRuleCapability[]
  services_detail: Record<string, OptimizationRuleCapability[]>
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
  evidence: Record<string, unknown>
  status: ApprovalStatus
  rejection_reason: string | null
  execution_result: Record<string, unknown> | null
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
  details: Record<string, unknown>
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


