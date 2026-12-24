import api from './http'
import type { AIUsagePeriod } from './aiManagement'

export type AIGuidanceOutcome = 'adopted' | 'unadopted'
export type AIGuidancePriority = 'LOW' | 'NORMAL' | 'HIGH'

export interface AIGuidanceValues {
  category_id?: number
  priority?: AIGuidancePriority
}

export interface AIGuidanceDetail {
  ticket_id: number | null
  ticket_no: string | null
  ticket_title: string | null
  generated_by_id: number | null
  generated_by_name: string | null
  previous_values: AIGuidanceValues | null
  suggested_changes: AIGuidanceValues | null
  previous_category_name: string | null
  suggested_category_name: string | null
  created_at: string
  expires_at: string | null
  adopted_at: string | null
  adopted_by_id: number | null
  adopted_by_name: string | null
  outcome: AIGuidanceOutcome
  expired: boolean | null
  legacy: boolean
}

export interface AIGuidanceDetailList {
  items: AIGuidanceDetail[]
  total: number
  page: number
  page_size: number
  total_pages: number
  start_at: string
  end_at: string
}

export interface AIGuidanceDetailFilters {
  period: AIUsagePeriod
  start_at: string
  end_at: string
  outcome?: AIGuidanceOutcome
  page: number
  page_size: number
}

export const getAIGuidanceDetails = (filters: AIGuidanceDetailFilters) =>
  api.get<AIGuidanceDetailList>('/ai/admin/cockpit/guidance/details', { params: filters })
