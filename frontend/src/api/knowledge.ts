import api from './http'

export type ArticleStatus = 'DRAFT' | 'PUBLISHED' | 'ARCHIVED'

export interface ArticleSummary {
  id: number
  category_id: number
  category_name: string
  title: string
  summary: string
  status: ArticleStatus
  created_at: string
  updated_at: string
}

export interface ArticleRead extends ArticleSummary {
  content: string
  source?: CaptureSource
}

export interface ArticleWrite {
  category_id: number
  title: string
  summary: string
  content: string
  status: ArticleStatus
}

export interface ArticleFilters {
  keyword?: string
  category_id?: number
  status?: ArticleStatus
  page?: number
  from_tickets?: boolean
  page_size?: number
}

export interface ArticleList {
  items: ArticleSummary[]
  total: number
  page: number
  page_size: number
  total_pages: number
}

export const getArticles = (params: ArticleFilters) =>
  api.get<ArticleList>('/knowledge', { params })
export const getArticle = (id: number) =>
  api.get<ArticleRead>(`/knowledge/${id}`)
export const createArticle = (data: ArticleWrite) =>
  api.post<ArticleRead>('/knowledge', data)
export const updateArticle = (id: number, data: ArticleWrite & { revision?: number; reviewed?: boolean }) =>
  api.put<ArticleRead>(`/knowledge/${id}`, data)

type CaptureEngine = 'LOCAL_RULES' | 'REMOTE_AI' | 'LOCAL_FALLBACK'

export interface CaptureSource {
  ticket_id: number
  article_id: number
  revision: number
  engine: CaptureEngine
}

export interface CaptureStamp {
  engine: CaptureEngine
  expires: number
  signature: string
}

export interface CaptureDraft {
  article: ArticleWrite
  stamp: CaptureStamp
  source: { title: string; description: string; notes: string[] }
  matches: Pick<ArticleSummary, 'id' | 'title' | 'status'>[]
}

export type CapturePreview = CaptureDraft | { existing: CaptureSource }

export const previewCapture = (id: number, stamp?: CaptureStamp) =>
  api.post<CapturePreview>(`/knowledge/tickets/${id}/preview`, stamp ? { remote: true, stamp } : {},
    stamp ? { timeout: 100_000 } : undefined)
export const submitCapture = (id: number, data: { stamp: CaptureStamp; article: ArticleWrite; checked: boolean }) =>
  api.post<CaptureSource>(`/knowledge/tickets/${id}/submit`, data)
