import api from './http'

export interface AuditLog {
  id: number
  actor_user_id: number | null
  actor_username: string | null
  actor_role: string | null
  action: string
  resource_type: string
  resource_id: string | null
  description: string
  details: Record<string, unknown> | null
  ip_address: string | null
  user_agent: string | null
  created_at: string
}

export interface AuditLogListResponse {
  items: AuditLog[]
  total: number
  page: number
  page_size: number
  total_pages: number
}

export interface AuditLogFilters {
  page?: number
  page_size?: number
  actor_user_id?: number
  action?: string
  resource_type?: string
  start_at?: string
  end_at?: string
  keyword?: string
}

export function getAuditLogs(filters: AuditLogFilters) {
  return api.get<AuditLogListResponse>('/audit-logs', { params: filters })
}

export function exportAuditLogs(filters: Omit<AuditLogFilters, 'page' | 'page_size'>) {
  return api.get<Blob>('/audit-logs/export', {
    params: filters,
    responseType: 'blob'
  })
}
