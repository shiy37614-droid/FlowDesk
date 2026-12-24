
import { clearConversations } from '../stores/agentMemory'
import axios, { type AxiosError } from 'axios'

// 暂时在内存中保存当前 Token
const TOKEN_KEY = 'flowdesk_access_token'

// 初始化时，从 sessionStorage 读取 Token
let accessToken: string | null =
  typeof window !== 'undefined'
    ? window.sessionStorage.getItem(TOKEN_KEY)
    : null

// 获取 Token
export function getAccessToken() {
  return accessToken
}

// 设置 Token
export function setAccessToken(token: string | null) {
  if (!token || token !== accessToken) clearConversations()
  accessToken = token

  if (typeof window === 'undefined') return

  if (token) {
    window.sessionStorage.setItem(TOKEN_KEY, token)
  } else {
    window.sessionStorage.removeItem(TOKEN_KEY)
  }
}
// 创建 Axios 实例
const api = axios.create({
  // Production assets always use the same origin, never an injected development URL.
  baseURL: import.meta.env.PROD ? '/api/v1' : (import.meta.env.VITE_API_BASE_URL ?? '/api/v1'),
  timeout: 10000,
  headers: {
    Accept: 'application/json'
  }
})

// ==================================
// 1. 请求拦截器
// ==================================

api.interceptors.request.use((config) => {

  // 如果存在 Token，就自动添加请求头
  if (accessToken) {
    config.headers.Authorization = `Bearer ${accessToken}`
  }

  return config
})

// ==================================
// 2. 响应拦截器
// ==================================

api.interceptors.response.use(

  // 请求成功
  (response) => {
    return response
  },

  // 请求失败
  (error: AxiosError) => {

    const status = error.response?.status

    const data = error.response?.data as
      { detail?: unknown } | undefined

    // 优先显示后端返回的错误信息
    if (
      typeof data?.detail === 'string' &&
      data.detail.trim()
    ) {
      error.message = data.detail
    } else if (!error.response) {

      error.message = '无法连接服务器，请检查网络或后端服务'

    } else {

      // 根据 HTTP 状态码统一处理
      switch (status) {

        case 401:
          error.message = '登录状态无效或已过期，请重新登录'
          break

        case 403:
          error.message = '没有权限执行此操作'
          break

        case 404:
          error.message = '请求的资源不存在'
          break

        case 409:
          error.message = '数据冲突，请检查是否重复提交'
          break

        case 422:
          error.message = '提交的数据格式不正确'
          break

        case 500:
          error.message = '服务器内部错误'
          break

        case 503:
          error.message = '服务暂时不可用'
          break

        default:
          error.message = `请求失败，HTTP 状态码：${status}`
      }
    }

    return Promise.reject(error)
  }
)

export default api
