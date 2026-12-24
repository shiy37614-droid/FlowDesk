import api from './http'

// ==================================
// 1. 工单优先级
// ==================================

export type TicketPriority =
  | 'LOW'
  | 'NORMAL'
  | 'HIGH'

// ==================================
// 2. 工单状态
// ==================================

export type TicketStatus =
  | 'OPEN'
  | 'ASSIGNED'
  | 'IN_PROGRESS'
  | 'RESOLVED'
  | 'CLOSED'


// ==================================
// 3. 工单响应类型
// ==================================

export interface TicketRead {
  // 详情、列表和催办接口返回。其他写入接口只返回工单基础字段。
  urge_count?: number
  urge_retry_after?: number
  workflow_revision?: string | null
  id: number
  ticket_no: string

  title: string
  description: string

  priority: TicketPriority
  status: TicketStatus

  creator_id: number
  assignee_id: number | null
  category_id: number

  deleted_at: string | null

  created_at: string
  updated_at: string
}


// ==================================
// 工单创建请求类型
// ==================================

export interface TicketCreate {
  title: string
  description: string
  priority?: TicketPriority
  category_id: number
}



// ==================================
// 工单状态修改请求
// ==================================

export interface TicketStatusUpdate {
  status: TicketStatus
  expected_status: TicketStatus
  expected_assignee_id: number | null
  expected_workflow_revision?: string
}

// ==================================
// 工单负责人分配请求
// ==================================

export interface TicketAssign {
  assignee_id: number
}


// ==================================
// 4. 工单分页响应类型
// ==================================

export interface TicketListResponse {
  items: TicketRead[]
  total: number
  page: number
  page_size: number
  total_pages: number
}


// ==================================
// 5. 工单列表查询参数
// ==================================

export interface TicketListParams {
  page?: number
  page_size?: number
  status?: TicketStatus
  priority?: TicketPriority
  category_id?: number

  created_from?: string
  created_before?: string
  urged?: boolean
  assignee_id?: number
  unassigned?: boolean
  sort?: 'newest' | 'oldest' | 'priority'
  archived?: boolean

  // 工单编号或标题
  keyword?: string
}





// ==================================
// 6. 查询工单列表
// ==================================

export function getTickets(
  params: TicketListParams = {}
) {
  return api.get<TicketListResponse>(
    '/tickets',
    {
      params
    }
  )
}


 // ==================================
 // 7. 创建工单
 // ==================================

export function createTicket(
  ticketData: TicketCreate
) {
  return api.post<TicketRead>(
    '/tickets',
    ticketData
  )
}


// ==================================
// 7. 催办与查询工单详情
// ==================================

export function urgeTicket(ticketId: number, reason: string) {
  return api.post<TicketRead>(`/tickets/${ticketId}/urge`, { reason })
}

export function getTicket(ticketId: number, archived = false) {
  const url = `/tickets/${ticketId}`
  return archived
    ? api.get<TicketRead>(url, { params: { archived: true } })
    : api.get<TicketRead>(url)
}

export function deleteTicket(ticketId: number) {
  return api.delete<void>(`/tickets/${ticketId}`)
}

export type TicketEditFields = Partial<Pick<TicketRead, 'title' | 'description' | 'category_id' | 'priority'>>
export type TicketEditRequest = TicketEditFields & { expected?: TicketEditFields }

export function updateTicket(ticketId: number, data: TicketEditRequest) {
  return api.patch<TicketRead>(`/tickets/${ticketId}`, data)
}



/* ==================================
   工单负责人分配
================================== */



// 分配工单负责人
export function assignTicket(
  ticketId: number,
  data: TicketAssign
) {
  return api.patch<TicketRead>(
    `/tickets/${ticketId}/assign`,
    data
  )
}


/* =====================================
   修改工单状态
===================================== */

export function updateTicketStatus(
  ticketId: number,
  data: TicketStatusUpdate
) {
  return api.patch<TicketRead>(
    `/tickets/${ticketId}/status`,
    data
  )
}





/* =====================================
   Ticket Comment Types
===================================== */

export interface TicketCommentCreate {
  content: string
}

export interface TicketCommentRead {
  id: number
  ticket_id: number
  user_id: number

  user_display_name: string
  username: string

  content: string
  created_at: string
}

export interface TicketCommentListResponse {
  items: TicketCommentRead[]
  total: number
  page: number
  page_size: number
  total_pages: number
}


/* =====================================
   Ticket History Types
===================================== */

export interface TicketHistoryRead {
  id: number
  ticket_id: number
  operator_id: number

  // 操作人信息
  operator_display_name: string
  operator_username: string

  action_type: string
  field_name: string
  old_value: unknown | null
  new_value: unknown | null
  created_at: string
}

export interface TicketHistoryListResponse {
  items: TicketHistoryRead[]
  total: number
  page: number
  page_size: number
  total_pages: number
}


/* =====================================
   8. 查询工单评论
===================================== */

export function getTicketComments(
  ticketId: number,
  page = 1,
  pageSize = 20,
  archived = false
) {
  return api.get<TicketCommentListResponse>(
    `/tickets/${ticketId}/comments`,
    {
      params: {
        page,
        page_size: pageSize,
        ...(archived ? { archived: true } : {})
      }
    }
  )
}


/* =====================================
   9. 创建工单评论
===================================== */

export function createTicketComment(
  ticketId: number,
  data: TicketCommentCreate
) {
  return api.post<TicketCommentRead>(
    `/tickets/${ticketId}/comments`,
    data
  )
}


/* =====================================
   10. 查询工单操作历史
===================================== */

export function getTicketHistories(
  ticketId: number,
  page = 1,
  pageSize = 20,
  newestFirst = false,
  archived = false
) {
  return api.get<TicketHistoryListResponse>(
    `/tickets/${ticketId}/histories`,
    {
      params: {
        page,
        page_size: pageSize,
        newest_first: newestFirst,
        ...(archived ? { archived: true } : {})
      }
    }
  )
}



/* =====================================
   11. Ticket Attachment Types
===================================== */

export interface TicketAttachmentRead {
  id: number
  ticket_id: number
  uploader_id: number
  original_filename: string
  content_type: string
  file_size: number
  created_at: string
}

export interface TicketAttachmentListResponse {
  items: TicketAttachmentRead[]
  total: number
  page: number
  page_size: number
  total_pages: number
}


/* =====================================
   12. 查询工单附件
===================================== */

export function getTicketAttachments(
  ticketId: number,
  page = 1,
  pageSize = 20
) {
  return api.get<TicketAttachmentListResponse>(
    `/tickets/${ticketId}/attachments`,
    {
      params: {
        page,
        page_size: pageSize
      }
    }
  )
}


/* =====================================
   13. 上传工单附件
===================================== */

export function uploadTicketAttachment(
  ticketId: number,
  file: File
) {
  const formData = new FormData()

  formData.append('upload_file', file)

  return api.post<TicketAttachmentRead>(
    `/tickets/${ticketId}/attachments`,
    formData,
    {
      timeout: 60_000
    }
  )
}


/* =====================================
   14. 下载工单附件
===================================== */

export function downloadTicketAttachment(
  attachmentId: number
) {
  return api.get<Blob>(
    `/attachments/${attachmentId}/download`,
    {
      responseType: 'blob',
      timeout: 60_000
    }
  )
}


/* =====================================
   15. 删除工单附件
===================================== */

export function deleteTicketAttachment(
  attachmentId: number
) {
  return api.delete<void>(
    `/attachments/${attachmentId}`
  )
}


export interface TicketReassignment {
  assignee_id: number
  expected_assignee_id: number
  expected_status: 'ASSIGNED' | 'IN_PROGRESS'
  expected_workflow_revision?: string
  reason: string
}

export function reassignTicket(ticketId: number, data: TicketReassignment) {
  return api.patch<TicketRead>(`/tickets/${ticketId}/reassign`, data)
}

export type BatchAction =
  | { kind: 'assign'; assignee_id: number }
  | { kind: 'priority'; priority: TicketPriority; reason: string }

export function submitTicketBatch(tickets: TicketRead[], action: BatchAction) {
  const { kind, ...target } = action
  const items = tickets.map(t => ({
    ticket_id: t.id,
    expected_status: t.status,
    expected_assignee_id: t.assignee_id,
    expected_priority: t.priority,
  }))
  return api.patch<{ count: number; batch_id: string }>(`/tickets/batch/${kind}`, { items, ...target })
}

export const ticketExportFields = [
  { key: 'ticket_no', label: '工单编号' },
  { key: 'title', label: '工单标题' },
  { key: 'description', label: '问题描述' },
  { key: 'status', label: '工单状态' },
  { key: 'priority', label: '优先级' },
  { key: 'category', label: '分类名称' },
  { key: 'creator', label: '创建人' },
  { key: 'assignee', label: '负责人' },
  { key: 'created_at', label: '创建时间 (UTC)' },
  { key: 'updated_at', label: '更新时间 (UTC)' },
] as const
export type TicketExportField = typeof ticketExportFields[number]['key']

export function exportTickets(filters: Omit<TicketListParams, 'page' | 'page_size'>, fields: TicketExportField[]) {
  return api.post<Blob>('/tickets/export', { ...filters, fields }, {
    responseType: 'blob', timeout: 60_000,
  })
}
