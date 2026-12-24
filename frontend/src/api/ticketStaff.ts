import api from './http'
import type { TicketPriority, TicketRead, TicketStatus } from './ticket'

export interface StaffNote {
  id: number
  author_id: number
  author: string
  content: string
  old_priority: TicketPriority | null
  new_priority: TicketPriority | null
  created_at: string
}
interface Context {
  expected_status: TicketStatus
  expected_assignee_id: number | null
}
export function staffNotes(id: number, before: number | null) {
  return api.get<{ items: StaffNote[]; next_before: number | null }>(
    `/tickets/${id}/staff-notes`, { params: before ? { before } : {} },
  )
}
export function addStaffNote(id: number, data: Context & { content: string }) {
  return api.post<TicketRead>(`/tickets/${id}/staff-notes`, data)
}
export function changePriority(id: number, data: Context & {
  priority: TicketPriority; expected_priority: TicketPriority; reason: string
}) {
  return api.patch<TicketRead>(`/tickets/${id}/priority`, data)
}
