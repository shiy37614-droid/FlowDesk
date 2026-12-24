import api from './http'
import type { TicketPriority, TicketStatus } from './ticket'

export type Target = 'IN_PROGRESS' | 'RESOLVED' | 'CLOSED'

export interface AgentTicket {
  id: number
  number: string
  title: string
  category: string
  owner: string | null
  priority: TicketPriority
  status: TicketStatus
  next_statuses: Target[]
}

export interface AgentArticle {
  id: number
  title: string
  category: string
  summary: string
  content: string
}

export interface ConversationContext {
  filters: {
    scope: 'tickets' | 'knowledge'
    keyword: string
    status: TicketStatus | 'ACTIVE' | null
    priority: TicketPriority | null
    period: 'today' | 'week' | null
  }
  ids: number[]
  focus: number | null
  single: boolean
  target_ids: number[]
  target_numbers: string[]
  category_id: number | null
}

interface ChatOptions {
  context?: ConversationContext | null
  history?: { question: string; advice: string }[]
  resume?: boolean
}

export interface SearchResult {
  answer: string
  context: ConversationContext | null
  scope: 'tickets' | 'knowledge' | 'advice'
  criteria: string
  engine: string
  total: number
  tickets: AgentTicket[]
  articles: AgentArticle[]
  receipt: { record_id: number; total_tokens: number | null } | null
}

export interface Candidate {
  id: number
  name: string
  username: string
  active: number
  similar: number
}

export interface Change {
  ticket_id: number
  assignee_id?: number | null
  status?: Target | null
}

export interface Preview {
  change: Change
  signature: string
  expires: number
  number: string
  title: string
  label: string
  previous: TicketStatus
}

const base = '/ai/agent'
export const searchAgent = (text: string, remote: boolean, options: ChatOptions = {}) =>
  api.post<SearchResult>(base + '/chat', { text, remote, ...options }, { timeout: 105_000 })
export const getCandidates = (id: number) =>
  api.get<Candidate[]>(base + '/candidates/' + id)
export const previewChange = (change: Change) =>
  api.post<Preview>(base + '/preview', change)
export const confirmChange = ({ change, expires, signature }: Preview) =>
  api.post<{ id: number; number: string; status: TicketStatus; label: string }>(
    base + '/confirm', { change, expires, signature, confirmed: true })
