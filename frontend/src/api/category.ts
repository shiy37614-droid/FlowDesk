
import api from './http'

// ==================================
// 1. 工单分类响应类型
// ==================================

export interface CategoryRead {
  id: number
  name: string
  description: string | null
  created_at: string
}

// ==================================
// 2. 查询工单分类
// ==================================

export function getCategories() {
  return api.get<CategoryRead[]>('/categories')
}
