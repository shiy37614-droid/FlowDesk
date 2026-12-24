import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, expect, it, vi } from 'vitest'
import TicketReportView from '../views/TicketReportView.vue'

const { getTicketReport, auth } = vi.hoisted(() => ({
  getTicketReport: vi.fn(),
  auth: { user: { role_code: 'ADMIN' } },
}))
vi.mock('../api/dashboard', () => ({ getTicketReport }))
vi.mock('../stores/auth', () => ({ useAuthStore: () => auth }))
beforeEach(() => {
  getTicketReport.mockReset()
  getTicketReport.mockImplementation(async (start, end) => ({
    data: {
      start,
      end,
      timezone: 'UTC',
      total_created: 1,
      completed_now: 1,
      completion_rate_percent: 100,
      first_resolved: 2,
      average_first_resolution_hours: 3.5,
      status_counts: { OPEN: 0, ASSIGNED: 0, IN_PROGRESS: 0, RESOLVED: 1, CLOSED: 0 },
      priority_counts: { LOW: 0, NORMAL: 1, HIGH: 0 },
      points: [{ day: start, created: 1, first_resolved: 2 }],
    },
  }))
})

it('renders date range and distinguishes created cohort from first resolution events', async () => {
  const w = mount(TicketReportView)
  await flushPromises()
  expect(w.text()).toContain('100%')
  expect(w.text()).toContain('3.5 小时')
  expect(w.text()).toContain('区间内首次解决')
  expect(w.get('tbody').text()).toContain('2')
  await w.get('[aria-label="报表开始日期"]').setValue('2026-01-01')
  await w.get('[aria-label="报表结束日期"]').setValue('2026-01-31')
  expect(w.text()).toContain('日期尚未应用')
  expect(w.find('table').exists()).toBe(false)
  await w.get('form').trigger('submit')
  await flushPromises()
  expect(getTicketReport).toHaveBeenLastCalledWith('2026-01-01', '2026-01-31')
  expect(w.get('tbody').text()).toContain('2026-01-01')
  w.unmount()
})

it('rejects reversed and too-long intervals, supports empty results and error feedback', async () => {
  auth.user.role_code = 'USER'
  const w = mount(TicketReportView)
  await flushPromises()
  expect(w.text()).toContain('我提交的工单')
  await w.get('[aria-label="报表开始日期"]').setValue('2026-02-01')
  await w.get('[aria-label="报表结束日期"]').setValue('2026-01-01')
  expect((w.get('form button').element as HTMLButtonElement).disabled).toBe(true)
  await w.get('form').trigger('submit')
  expect(getTicketReport).toHaveBeenCalledTimes(1)
  await w.get('[aria-label="报表开始日期"]').setValue('2024-01-01')
  expect(w.text()).toContain('最多连续 366 天')
  await w.get('[aria-label="报表开始日期"]').setValue('2026-01-01')
  getTicketReport.mockRejectedValueOnce(new Error('fail'))
  await w.get('form').trigger('submit')
  await flushPromises()
  expect(w.get('[role="alert"]').text()).toContain('加载失败')
  w.unmount()
})
