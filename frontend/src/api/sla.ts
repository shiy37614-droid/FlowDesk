import api from './http'

export type SLAPriority = 'LOW' | 'NORMAL' | 'HIGH'
export type SLAStatus = 'PENDING' | 'MET' | 'BREACHED'

export interface SLAPolicy {
  id: number
  priority: SLAPriority
  first_response_hours: number | null
  resolution_hours: number | null
  enabled: boolean
  updated_at: string
}

export interface SLAPolicyUpdate {
  first_response_hours: number | null
  resolution_hours: number | null
  enabled: boolean
}

export interface SLATicketItem {
  ticket_id: number
  ticket_no: string
  title: string
  priority: SLAPriority
  status: 'OPEN' | 'ASSIGNED' | 'IN_PROGRESS'
  assignee_name: string | null
  created_at: string
  first_response_at: string | null
  first_resolved_at: string | null
  response_deadline_at: string
  resolution_deadline_at: string
  response_status: SLAStatus
  resolution_status: SLAStatus
}

export interface SLAOverview {
  timezone: string
  enabled_policy_count: number
  monitored_ticket_count: number
  response_breached_count: number
  resolution_breached_count: number
  overdue_ticket_count: number
  tickets: SLATicketItem[]
}

export function getSLAOverview() {
  return api.get<SLAOverview>('/sla/overview')
}

export function getSLAPolicies() {
  return api.get<SLAPolicy[]>('/sla/policies')
}

export function updateSLAPolicy(priority: SLAPriority, payload: SLAPolicyUpdate) {
  return api.put<SLAPolicy>(`/sla/policies/${priority}`, payload)
}
