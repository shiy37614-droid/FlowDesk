import api from './http'

export type AIUsageStatus = 'SUCCESS' | 'FAILED'
export type AIUsagePeriod = 'today' | 'week' | 'month'

export interface AIProviderInfo {
  name: string
  enabled: boolean
  configured: boolean
  model: string
  base_url: string
  currency: string
  pricing: {
    input_price_per_million: number
    cached_input_price_per_million: number
    output_price_per_million: number
    basis: string
  }
}

export interface AIUsageSummary {
  total_calls: number
  success_calls: number
  failed_calls: number
  fallback_calls: number
  success_rate_percent: number
  input_tokens: number
  cached_input_tokens: number
  output_tokens: number
  total_tokens: number
  estimated_cost: number
  usage_available_calls: number
}

export interface AIDailyPoint {
  date: string
  calls: number
  total_tokens: number
  estimated_cost: number
}

export interface AIModelBreakdown {
  model: string
  calls: number
  total_tokens: number
  estimated_cost: number
}

export interface AIOverview {
  period: AIUsagePeriod
  timezone: string
  start_at: string
  end_at: string
  provider: AIProviderInfo
  summary: AIUsageSummary
  today: AIUsageSummary
  daily_trend: AIDailyPoint[]
  model_breakdown: AIModelBreakdown[]
}

export interface AIUsageRecord {
  id: number
  actor_user_id: number | null
  actor_username: string | null
  actor_role: string | null
  provider: string
  model: string
  request_type: string
  status: AIUsageStatus
  fallback_used: boolean
  usage_available: boolean
  input_tokens: number
  cached_input_tokens: number
  output_tokens: number
  total_tokens: number
  duration_ms: number | null
  error_code: string | null
  currency: string
  estimated_cost: number
  created_at: string
}

export interface AIUsageRecordList {
  items: AIUsageRecord[]
  total: number
  page: number
  page_size: number
  total_pages: number
}

export interface AIBalanceInfo {
  currency: 'CNY' | 'USD'
  total_balance: string
  granted_balance: string
  topped_up_balance: string
}

export interface AIBalance {
  configured: boolean
  is_available: boolean | null
  balance_infos: AIBalanceInfo[]
  checked_at: string | null
  message: string
}

export interface AIUsageFilters {
  page?: number
  page_size?: number
  status?: AIUsageStatus
  start_at?: string
  end_at?: string
}

export function getAIOverview(period: AIUsagePeriod) {
  return api.get<AIOverview>('/ai/admin/overview', { params: { period } })
}

export function getAIUsageRecords(filters: AIUsageFilters = {}) {
  return api.get<AIUsageRecordList>('/ai/admin/records', { params: filters })
}

export function getAIBalance() {
  return api.get<AIBalance>('/ai/admin/balance', { timeout: 105_000 })
}

export interface AICockpitReport {
  period: AIUsagePeriod
  start_at: string
  end_at: string
  timezone: 'UTC'
  guidance: { proposed: number; adopted: number; adoption: number | null }
  knowledge: { generated: number; submitted: number; published: number; pending: number; adoption: number | null }
  routing: { matched: number; classified: number; assigned: number; risk_review: number; manual: number }
  usage: {
    total_calls: number; success_calls: number; failed_calls: number
    fallback_calls: number; total_tokens: number; usage_available_calls: number
  }
  costs: { currency: string; estimated_cost: number }[]
}

// 智能分流结果类型
export type AIRoutingOutcome =
  | 'assigned'
  | 'classified'
  | 'risk_review'
  | 'manual'

// 单条智能分流明细
export interface AIRoutingDetail {
  audit_id: number
  ticket_id: number | null
  ticket_no: string | null
  ticket_title: string | null

  strategy: string | null
  risk: boolean
  outcome: AIRoutingOutcome

  rule_id: number | null

  recommended_category_id: number | null
  recommended_category_name: string | null

  assignee_id: number | null
  assignee_name: string | null

  changes: Record<string, unknown>
  reason: string
  created_at: string
}

// 智能分流明细列表
export interface AIRoutingDetailList {
  items: AIRoutingDetail[]
  total: number
  page: number
  page_size: number
  total_pages: number
  start_at: string
  end_at: string
}

// 明细查询参数
export interface AIRoutingDetailFilters {
  period?: AIUsagePeriod
  outcome?: AIRoutingOutcome
  page?: number
  page_size?: number
  start_at?: string
  end_at?: string
}

export const getAICockpit = (period: AIUsagePeriod) =>
  api.get<AICockpitReport>('/ai/admin/cockpit', { params: { period } })



// 查询智能分流明细
export function getAIRoutingDetails(
  filters: AIRoutingDetailFilters = {},
) {
  return api.get<AIRoutingDetailList>(
    '/ai/admin/cockpit/routing/details',
    { params: filters },
  )
}

export const exportAICockpit = (period: AIUsagePeriod) =>
  api.get<Blob>('/ai/admin/cockpit/export', { params: { period }, responseType: 'blob' })
