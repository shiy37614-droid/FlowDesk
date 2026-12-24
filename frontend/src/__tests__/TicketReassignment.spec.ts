import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import TicketDetailView from '../views/TicketDetailView.vue'
import type { TicketRead, TicketStatus } from '../api/ticket'

const { get, patch, auth } = vi.hoisted(() => ({
  get: vi.fn(), patch: vi.fn(), auth: { user: { id: 1, role_code: 'ADMIN' } },
}))
vi.mock('../api/http', () => ({ default: { get, patch } }))
vi.mock('../stores/auth', () => ({ useAuthStore: () => auth }))
vi.mock('vue-router', () => ({
  useRoute: () => ({ params: { ticketId: '7' } }),
  useRouter: () => ({ push: vi.fn() }),
}))
enableAutoUnmount(afterEach)

const url = '/tickets/7'
const time = '2026-01-02T00:00:00Z'
const original: TicketRead = {
  id: 7, ticket_no: 'FD-7', title: '网络中断', description: '测试',
  creator_id: 3, assignee_id: 2, category_id: 1, status: 'IN_PROGRESS',
  priority: 'NORMAL', created_at: time, updated_at: time, deleted_at: null, workflow_revision: '100',
}
let current: TicketRead
const agents = [
  { id: 2, username: 'li', display_name: '小李' },
  { id: 4, username: 'wang', display_name: '小王' },
]
beforeEach(() => {
  vi.resetAllMocks()
  auth.user = { role_code: 'ADMIN', id: 1 }
  current = { ...original }
  get.mockImplementation(async (path) => {
    if (path === url) return { data: current }
    if (path === '/users/agents') return { data: agents }
    return { data: { items: [], page: 1, total: 0, total_pages: 0 } }
  })
})

async function view() {
  const wrapper = mount(TicketDetailView, {
    global: { stubs: {
      RouterLink: true, TicketGuidancePanel: true, TicketKnowledgeCapture: true,
      CustomerSatisfactionPanel: true,
    } },
  })
  await flushPromises()
  return wrapper
}

async function review() {
  const w = await view()
  await w.get('.open-transfer').trigger('click')
  await w.get('#transfer-agent').setValue('4')
  await w.get('#transfer-reason').setValue('  转网络组  ')
  await w.get('.transfer .primary').trigger('click')
  return w
}

it.each<[string, number, TicketStatus]>([
  ['AGENT', 2, 'IN_PROGRESS'], ['USER', 3, 'ASSIGNED'],
  ['ADMIN', 1, 'RESOLVED'], ['ADMIN', 1, 'CLOSED'], ['ADMIN', 1, 'OPEN'],
])('%s 用户 %i 在 %s 状态无转派入口', async (role, id, status) => {
  auth.user = { id, role_code: role }
  current = { ...original, status, assignee_id: status === 'OPEN' ? null : 2 }
  const w = await view()
  expect(w.find('.open-transfer').exists()).toBe(false)
  expect(w.find('#assignee-select').exists()).toBe(status === 'OPEN')
})

it('排除原负责人，拒绝空白原因，取消后清空内容', async () => {
  const w = await view()
  await w.get('.open-transfer').trigger('click')
  expect(w.find('#transfer-agent option[value="2"]').exists()).toBe(false)
  await w.get('#transfer-agent').setValue('4')
  await w.get('#transfer-reason').setValue('   ')
  expect(w.get('.transfer .primary').attributes('disabled')).toBeDefined()
  await w.get('.transfer .controls button:last-child').trigger('click')
  await w.get('.open-transfer').trigger('click')
  expect(w.get<HTMLTextAreaElement>('#transfer-reason').element.value).toBe('')
  expect(patch).not.toHaveBeenCalled()
})

it.each(['ASSIGNED', 'IN_PROGRESS'] as const)('在 %s 核对后只转派一次，保留状态和刷新历史', async status => {
  current = { ...original, status }
  const w = await review()
  expect(w.get('.review').text()).toContain('小王')
  expect(w.get('.review').text()).toContain('小李')
  expect(patch).not.toHaveBeenCalled()
  patch.mockResolvedValue({ data: { ...current, assignee_id: 4 } })
  const button = w.get('.confirm-transfer')
  await Promise.all([button.trigger('click'), button.trigger('click')])
  await flushPromises()
  expect(patch).toHaveBeenCalledTimes(1)
  expect(patch).toHaveBeenCalledWith(url + '/reassign', {
    expected_assignee_id: 2, expected_status: status, expected_workflow_revision: '100', assignee_id: 4, reason: '转网络组',
  })
  expect(w.get('.assignment-current').text()).toContain('小王')
  expect(w.get('.status-badge').text()).toBe(status === 'ASSIGNED' ? '已分配' : '处理中')
  expect(get.mock.calls.filter(([path]) => path === url + '/histories')).toHaveLength(2)
  expect(w.find('.review').exists()).toBe(false)
})

it('操作冲突时只刷新，保留评论且不重放转派', async () => {
  const w = await review()
  await w.get('.comment-section textarea').setValue('草稿')
  current = { ...original, assignee_id: 4 }
  patch.mockRejectedValue({ response: { status: 409 } })
  await w.get('.confirm-transfer').trigger('click')
  await flushPromises()
  expect(w.get('.assignment-current').text()).toContain('小王')
  expect(w.get('.assignment-error').text()).toContain('已刷新')
  expect(w.find('.review').exists()).toBe(false)
  expect(w.get<HTMLTextAreaElement>('.comment-section textarea').element.value).toBe('草稿')
  expect(patch).toHaveBeenCalledTimes(1)
})

it('写入失败后不显示成功，不修改负责人', async () => {
  const w = await review()
  patch.mockRejectedValue({ response: { status: 503 } })
  await w.get('.confirm-transfer').trigger('click')
  await flushPromises()
  expect(w.get('.assignment-current').text()).toContain('小李')
  expect(w.get('.assignment-error').text()).toContain('核对')
  expect(w.find('.assignment-success').exists()).toBe(false)
})
