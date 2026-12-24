import axios from 'axios'

// 健康检查接口返回的数据类型
export interface HealthResponse {
  status: string
  service: string
  version: string
}

// 创建一个请求根路径接口的 Axios 实例
const healthApi = axios.create({
  baseURL: '/',
  timeout: 10000,
})

// 请求后端健康检查接口
export function getHealth() {
  return healthApi.get<HealthResponse>('/health')
}