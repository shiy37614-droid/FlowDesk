import { mount, flushPromises } from '@vue/test-utils'
import { beforeEach, expect, it, vi } from 'vitest'
import AIManagementView from '../views/AIManagementView.vue'
import { getAIOverview, getAIUsageRecords, getAIBalance, getAICockpit, exportAICockpit } from '../api/aiManagement'

vi.mock('../api/aiManagement', () => ({
  getAIOverview: vi.fn(), getAIUsageRecords: vi.fn(), getAIBalance: vi.fn(), getAICockpit: vi.fn(), exportAICockpit: vi.fn()
}))

function page() {
  return mount(AIManagementView, { global: { stubs: { RouterLink: true } } })
}

const snapshot = {
  start_at: '2026-12-14T00:00:00', end_at: '2026-12-18T04:10:00',
  provider: { configured: true, enabled: true, currency: 'CNY', name: 'DeepSeek', model: 'demo' },
  summary: { total_calls: 0, success_rate_percent: 0 }, daily_trend: [], model_breakdown: []
}

beforeEach(() => {
  vi.resetAllMocks()
  vi.mocked(getAIOverview).mockResolvedValue({ data: snapshot } as never)
  vi.mocked(getAIBalance).mockResolvedValue({ data: {
    configured: true, balance_infos: [{ currency: 'CNY', total_balance: '1.23' }]
  } } as never)
  vi.mocked(getAIUsageRecords).mockResolvedValue({ data: { items: [], total: 0, total_pages: 1 } } as never)
})

it('separates empty usage from balance and does not report a zero success rate', async () => {
  const view = page()
  await flushPromises()
  expect(view.text()).toContain('1.23')
  expect(view.text()).toContain('本周尚无远程调用')
  expect(view.text()).not.toContain('0.0%')
  expect(getAIUsageRecords).toHaveBeenCalledWith(expect.objectContaining({
    start_at: snapshot.start_at, end_at: snapshot.end_at, page: 1
  }))
  await view.get('[aria-label="按调用状态筛选"]').setValue('FAILED')
  await flushPromises()
  expect(view.text()).toContain('本周没有失败的调用')
  expect(getAIBalance).toHaveBeenCalledTimes(1)
})

it('uses the latest time window even when an earlier request finishes late', async () => {
  let release = () => {}
  vi.mocked(getAIOverview).mockReturnValueOnce(new Promise(resolve => {
    release = () => resolve({ data: snapshot } as never)
  }))
  const view = page()
  vi.mocked(getAIOverview).mockResolvedValueOnce({ data: { ...snapshot, start_at: '2026-12-01T00:00:00' } } as never)
  await view.get('[aria-label="选择统计范围"]').setValue('month')
  await flushPromises()
  release()
  await flushPromises()
  expect(getAIUsageRecords).toHaveBeenCalledTimes(1)
  expect(getAIUsageRecords).toHaveBeenCalledWith(expect.objectContaining({ start_at: '2026-12-01T00:00:00' }))
})

it('distinguishes a read failure from an empty database', async () => {
  vi.mocked(getAIOverview).mockRejectedValueOnce(new Error('offline'))
  const view = page()
  await flushPromises()
  expect(view.get('[role="alert"]').text()).toContain('用量统计读取失败')
  expect(view.find('.stats-grid').exists()).toBe(false)
  expect(view.text()).toContain('1.23')
})

it('shows a record id, provider failure and fallback details', async () => {
  vi.mocked(getAIOverview).mockResolvedValueOnce({ data: {
    ...snapshot, summary: { total_calls: 1, success_rate_percent: 0, failed_calls: 1, fallback_calls: 1 }
  } } as never)
  vi.mocked(getAIUsageRecords).mockResolvedValueOnce({ data: {
    items: [{ id: 42, status: 'FAILED', fallback_used: true, error_code: 'HTTP_429', usage_available: false }],
    total_pages: 1, total: 1
  } } as never)
  const view = page()
  await flushPromises()
  const row = view.get('tbody').text()
  expect(row).toContain('#42')
  expect(row).toContain('HTTP_429')
  expect(row).toContain('已降级')
  expect(row).toContain('用量未返回')
})

it('keeps historical records available without changing the overview period', async () => {
  const view = page()
  await flushPromises()
  await view.get('.history-filter input').setValue(true)
  await flushPromises()
  expect(getAIUsageRecords).toHaveBeenLastCalledWith(expect.objectContaining({
    page: 1, start_at: undefined, end_at: snapshot.end_at
  }))
  expect(getAIOverview).toHaveBeenCalledTimes(1)
})

it('opens the cockpit, displays adoption, and exports the selected window', async () => {
  vi.mocked(getAICockpit).mockResolvedValue({ data: {
    ...snapshot, period: 'month',
    guidance: { proposed: 2, adopted: 1, adoption: 50 },
    knowledge: { generated: 0, submitted: 0, published: 0, pending: 0, adoption: null },
    routing: { matched: 0, classified: 0, assigned: 0, risk_review: 0, manual: 0 },
    usage: { total_calls: 0, success_calls: 0, failed_calls: 0, fallback_calls: 0, total_tokens: 0 },
    costs: []
  } } as never)
  vi.mocked(exportAICockpit).mockResolvedValue({
    data: new Blob(['模块,指标,数值']), headers: { 'content-disposition': 'attachment; filename="flowdesk-ai-report-month-20261218.csv"' }
  } as never)
  const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
  vi.stubGlobal('URL', { createObjectURL: vi.fn(() => 'blob:report'), revokeObjectURL: vi.fn() })
  const view = page()
  try {
    await flushPromises()
    await view.get('.ai-nav button').trigger('click')
    await flushPromises()
    await view.get('[aria-label="驾驶舱统计范围"]').setValue('month')
    await flushPromises()
    expect(getAICockpit).toHaveBeenLastCalledWith('month')
    expect(view.get('.cockpit').text()).toContain('50.0%')
    await view.get('.cockpit .download').trigger('click')
    await flushPromises()
    expect(exportAICockpit).toHaveBeenCalledWith('month')
    expect(click).toHaveBeenCalledTimes(1)
  } finally {
    view.unmount()
    click.mockRestore()
    vi.unstubAllGlobals()
  }
})
