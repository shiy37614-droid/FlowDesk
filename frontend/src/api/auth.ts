import api from './http'

// 用户角色
export type UserRole = 'ADMIN' | 'AGENT' | 'USER'

// 登录请求参数
export interface LoginRequest {
  username: string
  password: string
}

// 注册请求参数
export interface RegisterRequest {
  username: string
  password: string
  display_name: string
  email?: string | null
}

// JWT 响应
export interface TokenResponse {
  access_token: string
  token_type: 'bearer'
}

// 当前用户信息
export interface UserResponse {
  id: number
  username: string
  display_name: string
  email: string | null
  role_id: number
  role_code: UserRole
  is_active: boolean
  created_at: string
  updated_at: string
}

// 用户注册
export function register(data: RegisterRequest) {
  return api.post<UserResponse>('/auth/register', data)
}

// 用户登录
export function login(data: LoginRequest) {
  return api.post<TokenResponse>('/auth/login', data)
}

// 获取当前用户
export function getCurrentUser() {
  return api.get<UserResponse>('/auth/me')
}
