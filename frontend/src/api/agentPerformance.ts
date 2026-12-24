import api from './http'

export type AgentPerformancePeriod = 'today' | 'week' | 'month'
export type AgentPerformanceScoreGrade = 'A' | 'B' | 'C' | 'D'
export type AgentPerformanceScoreStatus = 'NO_DATA' | 'PROVISIONAL' | 'READY'

export interface AgentPerformanceMetrics {
  assigned_tickets: number
  active_tickets: number
  first_response_tickets: number
  average_first_response_minutes: number | null
  first_resolved_tickets: number
  average_first_resolution_hours: number | null
  response_sla_evaluated_tickets: number
  response_sla_met_tickets: number
  response_sla_rate_percent: number | null
  resolution_sla_evaluated_tickets: number
  resolution_sla_met_tickets: number
  resolution_sla_rate_percent: number | null
}

export interface AgentPerformanceScoreComponent {
  key: string
  label: string
  weight_percent: number
  score_percent: number | null
  contribution_points: number | null
  sample_count: number
}

export interface AgentPerformanceScore {
  total_score: number | null
  grade: AgentPerformanceScoreGrade | null
  status: AgentPerformanceScoreStatus
  sample_count: number
  components: AgentPerformanceScoreComponent[]
}

export interface AgentPerformanceItem {
  agent_id: number
  display_name: string
  metrics: AgentPerformanceMetrics
  score: AgentPerformanceScore
}

export interface AgentPerformanceSummary extends AgentPerformanceMetrics {
  agent_count: number
}

export interface AgentPerformanceScoreSummary {
  average_score: number | null
  top_score: number | null
  top_agent_id: number | null
  top_agent_name: string | null
  scored_agent_count: number
}

export interface AgentPerformanceOverview {
  period: AgentPerformancePeriod
  timezone: string
  start_at: string
  end_at: string
  summary: AgentPerformanceSummary
  score_summary: AgentPerformanceScoreSummary
  agents: AgentPerformanceItem[]
}

export interface MyAgentPerformance {
  period: AgentPerformancePeriod
  timezone: string
  start_at: string
  end_at: string
  agent: AgentPerformanceItem
}

export function getAgentPerformanceOverview(period: AgentPerformancePeriod) {
  return api.get<AgentPerformanceOverview>('/agent-performance/overview', {
    params: { period }
  })
}

export function getMyAgentPerformance(period: AgentPerformancePeriod) {
  return api.get<MyAgentPerformance>('/agent-performance/me', {
    params: { period }
  })
}
