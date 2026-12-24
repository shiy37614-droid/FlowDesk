import api from './http'

// ==================================
// 1. 工单处理人员类型
// ==================================

export interface AgentRead {
  id: number
  username: string
  display_name: string
  email: string | null
  role_id: number
  role_code: 'AGENT'
  created_at: string
  updated_at: string
}


// ==================================
// 2. 查询工单处理人员
// ==================================

export function getAgents() {
  return api.get<AgentRead[]>(
    '/users/agents'
  )
}


export interface UserEmailUpdate {
  email: string | null
}

export function updateMyEmail(data: UserEmailUpdate) {
  return api.patch('/users/me/email', data)
}


// ==================================
// 管理员用户管理
// ==================================

export type ManagedRoleCode = 'AGENT' | 'USER'

export interface ManagedUser {
  id: number
  username: string
  display_name: string
  email: string | null
  role_id: number
  role_code: 'ADMIN' | 'AGENT' | 'USER'
  is_active: boolean
  created_at: string
  updated_at: string
}

export interface ManagedUserListResponse {
  items: ManagedUser[]
  total: number
  page: number
  page_size: number
}

export interface ManagedUserQuery {
  q?: string
  role_code?: 'ADMIN' | ManagedRoleCode
  is_active?: boolean
  page?: number
  page_size?: number
}

export interface ManagedUserCreate {
  username: string
  password: string
  display_name: string
  email?: string | null
  role_code: ManagedRoleCode
}

export interface ManagedUserUpdate {
  display_name?: string
  email?: string | null
  role_code?: ManagedRoleCode
}

export function getManagedUsers(params: ManagedUserQuery) {
  return api.get<ManagedUserListResponse>('/users/admin', { params })
}

export function createManagedUser(data: ManagedUserCreate) {
  return api.post<ManagedUser>('/users/admin', data)
}

export function updateManagedUser(userId: number, data: ManagedUserUpdate) {
  return api.patch<ManagedUser>(`/users/admin/${userId}`, data)
}

export function updateManagedUserStatus(userId: number, isActive: boolean) {
  return api.patch<ManagedUser>(`/users/admin/${userId}/status`, {
    is_active: isActive
  })
}

export function resetManagedUserPassword(userId: number, password: string) {
  return api.post<void>(`/users/admin/${userId}/reset-password`, { password })
}
