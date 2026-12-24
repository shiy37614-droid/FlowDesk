import api from './http'

// ==================================
// Dashboard 统计响应类型
// ==================================

export interface DashboardStatusCounts {
  open: number
  assigned: number
  in_progress: number
  resolved: number
  closed: number
}

export interface DashboardPriorityCounts {
  low: number
  normal: number
  high: number
}

export interface DashboardSummary {
  total_tickets: number
  status_counts: DashboardStatusCounts
  priority_counts: DashboardPriorityCounts
}

// ==================================
// Dashboard 趋势响应类型
// ==================================

export type DashboardPeriod = 'today' | 'week' | 'month'

export interface DashboardTrendPoint {
  bucket_start: string
  label: string
  created_count: number
  resolved_count: number
}

export interface DashboardTrendResponse {
  period: DashboardPeriod
  timezone: string
  start_at: string
  end_at: string
  total_created: number
  total_resolved: number
  points: DashboardTrendPoint[]
}

// ==================================
// 获取当前用户可见范围内的仪表盘统计
// ==================================

export function getDashboardSummary() {
  return api.get<DashboardSummary>('/dashboard/summary')
}

// ==================================
// 获取工单创建与解决趋势
// ==================================

export function getDashboardTrends(period: DashboardPeriod) {
  return api.get<DashboardTrendResponse>('/dashboard/trends', {
    params: { period }
  })
}


// ==================================
// Dashboard 运营分析类型
// ==================================

export interface DashboardEfficiencyMetrics {
  total_tickets: number
  completed_tickets: number
  resolution_rate_percent: number
  first_resolved_tickets: number
  average_first_resolution_hours: number | null
}

export interface DashboardBacklogMetrics {
  total_backlog: number
  open_count: number
  assigned_count: number
  in_progress_count: number
  under_24_hours: number
  from_24_to_72_hours: number
  over_72_hours: number
  oldest_ticket_hours: number | null
}

export interface DashboardAgentWorkload {
  agent_id: number
  display_name: string
  assigned_tickets: number
  active_tickets: number
  completed_tickets: number
  resolved_tickets: number
}

export interface DashboardAnalytics {
  efficiency: DashboardEfficiencyMetrics
  backlog: DashboardBacklogMetrics
  agent_workload: DashboardAgentWorkload[]
}

// ==================================
// 获取运营分析数据
// ==================================

export function getDashboardAnalytics() {
  return api.get<DashboardAnalytics>('/dashboard/analytics')
}

export interface TicketReport {
  start: string
  end: string
  timezone: 'UTC'
  total_created: number
  completed_now: number
  completion_rate_percent: number | null
  first_resolved: number
  average_first_resolution_hours: number | null
  status_counts: Record<'OPEN' | 'ASSIGNED' | 'IN_PROGRESS' | 'RESOLVED' | 'CLOSED', number>
  priority_counts: Record<'LOW' | 'NORMAL' | 'HIGH', number>
  points: { day: string; created: number; first_resolved: number }[]
}

export function getTicketReport(start: string, end: string) {
  return api.get<TicketReport>('/dashboard/report', { params: { start, end } })
}
