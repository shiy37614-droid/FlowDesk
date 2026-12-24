import api from './http'
import type { TicketPriority, TicketStatus, TicketRead } from './ticket'

export type AIAssistantEngine = 'LOCAL_RULES' | 'REMOTE_AI' | 'LOCAL_FALLBACK'

export interface TicketAssistRequest {
  title: string
  description: string
  current_category_id?: number
}

export interface KnowledgeRecommendation {
  id: number
  title: string
  summary: string
  category_name: string
}

export interface TicketAssistResponse {
  usage_receipt?: { record_id: number | null; total_tokens: number | null } | null
  engine: AIAssistantEngine
  engine_message: string
  recommended_category_id: number | null
  recommended_category_name: string | null
  category_confidence: number
  recommended_priority: TicketPriority
  priority_reason: string
  summary: string
  keywords: string[]
  suggested_steps: string[]
  knowledge_articles: KnowledgeRecommendation[]
}

export function assistTicket(data: TicketAssistRequest) {
  return api.post<TicketAssistResponse>('/ai/assist/ticket', data, { timeout: 105_000 })
}

export interface GuidanceProposal {
  category_id: number | null
  priority: TicketPriority | null
  signature: string
  expires: number
}

export interface TicketGuidance extends TicketAssistResponse {
  ticket_id: number
  current_priority: TicketPriority
  current_category_id: number
  current_category: string
  status: TicketStatus
  solution: string
  model_solution: boolean
  reply_draft: string
  model_draft: boolean
  proposal: GuidanceProposal | null
  cases: Array<{
    id: number
    number: string
    status: 'RESOLVED' | 'CLOSED'
    title: string
    reason: string
    excerpt: string | null
  }>
}

export const getGuidance = (id: number, remote: boolean) =>
  api.post<TicketGuidance>('/ai/assist/tickets/' + id, { remote }, { timeout: 105_000 })

export const adoptGuidance = (id: number, proposal: GuidanceProposal) =>
  api.post<TicketRead>('/ai/assist/tickets/' + id + '/adopt', { ...proposal, confirmed: true })
