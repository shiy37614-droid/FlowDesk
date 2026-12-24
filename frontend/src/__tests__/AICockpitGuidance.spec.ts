import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, expect, it, vi } from 'vitest'
import AICockpitPanel from '../components/AICockpitPanel.vue'
import { getAICockpit, type AICockpitReport } from '../api/aiManagement'
import {
  getAIGuidanceDetails,
  type AIGuidanceDetail,
  type AIGuidanceDetailFilters,
  type AIGuidanceDetailList,
} from '../api/aiGuidanceDetails'

vi.mock('../api/aiManagement', () => ({
  getAICockpit: vi.fn(),
  getAIRoutingDetails: vi.fn(),
  exportAICockpit: vi.fn(),
}))

vi.mock('../api/aiGuidanceDetails', () => ({
  getAIGuidanceDetails: vi.fn(),
}))

const snapshot: AICockpitReport = {
  period: 'week',
  start_at: '2026-12-14T00:00:00',
  end_at: '2026-12-19T11:50:46',
  timezone: 'UTC',
  guidance: { proposed: 12, adopted: 2, adoption: 16.7 },
  knowledge: { generated: 0, submitted: 0, pending: 0, published: 0, adoption: null },
  routing: { matched: 0, classified: 0, assigned: 0, risk_review: 0, manual: 0 },
  usage: {
    total_calls: 0, success_calls: 0, failed_calls: 0,
    fallback_calls: 0, total_tokens: 0, usage_available_calls: 0,
  },
  costs: [],
}

const adopted: AIGuidanceDetail = {
  ticket_id: 26,
  ticket_no: 'FD-20261219-00004',
  ticket_title: '网络连接故障',
  generated_by_id: 8,
  generated_by_name: '测试管理员',
  previous_values: { category_id: 11, priority: 'NORMAL' },
  suggested_changes: { category_id: 7 },
  previous_category_name: '其他问题',
  suggested_category_name: '网络问题',
  created_at: '2026-12-19T10:17:24',
  expires_at: '2026-12-19T10:22:24',
  adopted_at: '2026-12-19T10:19:38',
  adopted_by_id: 8,
  adopted_by_name: '测试管理员',
  outcome: 'adopted',
  expired: false,
  legacy: false,
}

const legacy: AIGuidanceDetail = {
  ticket_id: null, ticket_no: null, ticket_title: null,
  generated_by_id: null, generated_by_name: null,
  previous_values: null, suggested_changes: null,
  previous_category_name: null, suggested_category_name: null,
  created_at: '2026-12-18T09:44:59',
  expires_at: null, adopted_at: null, adopted_by_id: null, adopted_by_name: null,
  outcome: 'unadopted', expired: null, legacy: true,
}

const records: AIGuidanceDetail[] = [
  adopted,
  { ...legacy, outcome: 'adopted', adopted_at: '2026-12-18T10:36:13', expired: false },
  { ...adopted, outcome: 'unadopted', expired: true, adopted_at: null, adopted_by_id: null, adopted_by_name: null },
  ...Array.from({ length: 9 }, () => ({ ...legacy })),
]

function responseFor(filters: AIGuidanceDetailFilters) {
  const filtered = filters.outcome
    ? records.filter(item => item.outcome === filters.outcome)
    : records
  const data: AIGuidanceDetailList = {
    items: filtered.slice((filters.page - 1) * filters.page_size, filters.page * filters.page_size),
    total: filtered.length,
    page: filters.page,
    page_size: filters.page_size,
    total_pages: Math.ceil(filtered.length / filters.page_size),
    start_at: filters.start_at,
    end_at: filters.end_at,
  }
  return { data } as never
}

const allButton = '[aria-label="查看全部工单建议明细"]'
const filter = '[aria-label="按采纳状态筛选"]'
const dialog = '.guidance-dialog'
const closeButton = '[aria-label="关闭工单建议明细"]'

beforeEach(() => {
  vi.resetAllMocks()
  vi.mocked(getAICockpit).mockResolvedValue({ data: snapshot } as never)
  vi.mocked(getAIGuidanceDetails).mockImplementation(async filters => responseFor(filters))
})

function panel() {
  return mount(AICockpitPanel, { global: { stubs: { RouterLink: true } } })
}

it('opens guidance details, filters and paginates using the same reporting window', async () => {
  const view = panel()
  try {
    await flushPromises()
    await view.get(allButton).trigger('click')
    await flushPromises()

    expect(view.get(dialog).text()).toContain('共 12 条记录')
    expect(view.get(dialog).text()).toContain('历史信息未记录')
    expect(view.get(dialog).text()).toContain('已过期')
    expect(view.get(dialog).text()).toContain('网络问题')
    expect(getAIGuidanceDetails).toHaveBeenLastCalledWith({
      period: snapshot.period, start_at: snapshot.start_at, end_at: snapshot.end_at,
      outcome: undefined, page: 1, page_size: 10,
    })

    await view.get(dialog + ' .routing-pagination button:last-child').trigger('click')
    await flushPromises()
    expect(view.get(dialog + ' tbody').findAll('tr')).toHaveLength(2)
    expect(getAIGuidanceDetails).toHaveBeenLastCalledWith({
      period: snapshot.period, start_at: snapshot.start_at, end_at: snapshot.end_at,
      outcome: undefined, page: 2, page_size: 10,
    })

    await view.get(filter).setValue('adopted')
    await flushPromises()
    expect(view.get(dialog).text()).toContain('共 2 条记录')
    expect(getAIGuidanceDetails).toHaveBeenLastCalledWith({
      period: snapshot.period, start_at: snapshot.start_at, end_at: snapshot.end_at,
      outcome: 'adopted', page: 1, page_size: 10,
    })

    await view.get(closeButton).trigger('click')
    await view.get('.guidance-detail-list button:last-child').trigger('click')
    await flushPromises()
    expect(view.get(dialog).text()).toContain('共 10 条记录')
    expect(getAIGuidanceDetails).toHaveBeenLastCalledWith(expect.objectContaining({
      outcome: 'unadopted', page: 1,
    }))
  } finally {
    view.unmount()
  }
})

it('ignores an older detail response after the filter changes', async () => {
  let release = () => {}
  vi.mocked(getAIGuidanceDetails).mockImplementationOnce(filters =>
    new Promise(resolve => {
      release = () => resolve(responseFor(filters))
    }),
  )

  const view = panel()
  try {
    await flushPromises()
    await view.get(allButton).trigger('click')
    await view.get(filter).setValue('adopted')
    await flushPromises()
    expect(view.get(dialog).text()).toContain('共 2 条记录')

    release()
    await flushPromises()
    expect(view.get(dialog).text()).toContain('共 2 条记录')
    expect(view.get(dialog).text()).not.toContain('共 12 条记录')
  } finally {
    view.unmount()
  }
})

it('closes the old detail dialog and uses a refreshed snapshot when the period changes', async () => {
  const view = panel()
  try {
    await flushPromises()
    await view.get(allButton).trigger('click')
    await flushPromises()

    const nextSnapshot: AICockpitReport = {
      ...snapshot,
      period: 'month',
      start_at: '2026-12-01T00:00:00',
      end_at: '2026-12-19T12:00:00',
    }
    vi.mocked(getAICockpit).mockResolvedValueOnce({ data: nextSnapshot } as never)
    await view.get('[aria-label="驾驶舱统计范围"]').setValue('month')
    await flushPromises()
    expect(view.find(dialog).exists()).toBe(false)

    await view.get(allButton).trigger('click')
    await flushPromises()
    expect(getAIGuidanceDetails).toHaveBeenLastCalledWith({
      period: nextSnapshot.period, start_at: nextSnapshot.start_at, end_at: nextSnapshot.end_at,
      outcome: undefined, page: 1, page_size: 10,
    })
  } finally {
    view.unmount()
  }
})
