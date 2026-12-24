import api from './http'

export interface SatisfactionRead {
  id: number
  ticket_id: number
  customer_id: number
  agent_id: number | null
  rating: number
  feedback: string | null
  created_at: string
}

export interface RatingDistributionItem {
  rating: number
  count: number
}

export interface AgentSatisfactionRanking {
  agent_id: number
  display_name: string
  total_ratings: number
  average_rating: number
  positive_rate_percent: number
}

export interface SatisfactionOverview {
  total_ratings: number
  average_rating: number | null
  positive_rate_percent: number
  rating_distribution: RatingDistributionItem[]
  agent_rankings: AgentSatisfactionRanking[]
}

export interface SatisfactionRecord {
  id: number
  ticket_id: number
  ticket_no: string
  customer_id: number
  customer_display_name: string
  agent_id: number | null
  agent_display_name: string | null
  rating: number
  feedback: string | null
  created_at: string
}

export interface SatisfactionListResponse {
  items: SatisfactionRecord[]
  total: number
  page: number
  page_size: number
  total_pages: number
}

export interface SatisfactionFilters {
  page?: number
  page_size?: number
  rating?: number
  agent_id?: number
  keyword?: string
  start_at?: string
  end_at?: string
}

export function getTicketSatisfaction(ticketId: number) {
  return api.get<SatisfactionRead | null>(`/satisfaction/tickets/${ticketId}`)
}

export function submitTicketSatisfaction(
  ticketId: number,
  data: { rating: number; feedback?: string | null }
) {
  return api.post<SatisfactionRead>(`/satisfaction/tickets/${ticketId}`, data)
}

export function getSatisfactionOverview(params: Pick<SatisfactionFilters, 'start_at' | 'end_at'> = {}) {
  return api.get<SatisfactionOverview>('/satisfaction/overview', { params })
}

export function getMySatisfaction(params: Pick<SatisfactionFilters, 'start_at' | 'end_at'> = {}) {
  return api.get<SatisfactionOverview>('/satisfaction/me', { params })
}

export function getSatisfactionRecords(params: SatisfactionFilters = {}) {
  return api.get<SatisfactionListResponse>('/satisfaction', { params })
}

export function exportSatisfaction(params: Omit<SatisfactionFilters, 'page' | 'page_size'> = {}) {
  return api.get<Blob>('/satisfaction/export', {
    params,
    responseType: 'blob'
  })
}
