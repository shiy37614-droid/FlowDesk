import api from './http'

export type NotificationType =
  | 'SLA_FIRST_RESPONSE_WARNING'
  | 'SLA_FIRST_RESPONSE_BREACHED'
  | 'SLA_RESOLUTION_WARNING'
  | 'SLA_RESOLUTION_BREACHED'

export interface NotificationRead {
  id: number
  ticket_id: number | null
  notification_type: NotificationType | string
  title: string
  message: string
  link_url: string | null
  is_read: boolean
  created_at: string
  read_at: string | null
}

export interface NotificationListResponse {
  items: NotificationRead[]
  total: number
  page: number
  page_size: number
  total_pages: number
  unread_count: number
}

export interface UnreadNotificationCountResponse {
  unread_count: number
}

export interface MarkAllNotificationsReadResponse {
  updated_count: number
}

export interface SLAMonitorRunResponse {
  evaluated_tickets: number
  candidate_events: number
  created_notifications: number
  emails_queued: number
}

export function getNotifications(page = 1, pageSize = 20) {
  return api.get<NotificationListResponse>('/notifications', {
    params: { page, page_size: pageSize }
  })
}

export function getUnreadNotificationCount() {
  return api.get<UnreadNotificationCountResponse>('/notifications/unread-count')
}

export function markNotificationRead(notificationId: number) {
  return api.patch<NotificationRead>(`/notifications/${notificationId}/read`)
}

export function markAllNotificationsRead() {
  return api.post<MarkAllNotificationsReadResponse>('/notifications/read-all')
}

export function runSLAMonitor() {
  return api.post<SLAMonitorRunResponse>('/notifications/sla/scan')
}


export interface EmailStatusResponse {
  enabled: boolean
  configured: boolean
  sender: string | null
  pending_count: number
  sent_count: number
  failed_count: number
}

export function getEmailStatus() {
  return api.get<EmailStatusResponse>('/notifications/email/status')
}

export function sendTestEmail(recipient: string) {
  return api.post('/notifications/email/test', { recipient })
}

export function retryFailedEmails() {
  return api.post<{ requeued_count: number }>('/notifications/email/retry-failed')
}
