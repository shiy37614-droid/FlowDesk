import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import TicketDetailView from '../views/TicketDetailView.vue'
import type { TicketRead, TicketStatus } from '../api/ticket'

const { get, patch, post, auth } = vi.hoisted(() => ({
  get: vi.fn(), patch: vi.fn(), post: vi.fn(), auth: { user: { id: 1, role_code: 'ADMIN' } },
}))
vi.mock('../api/http', () => ({ default: { get, patch, post } }))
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
  priority: 'NORMAL', created_at: time, updated_at: time, deleted_at: null,
}
const note = {
  id: 30, author_id: 2, author: '小李', content: '<b>待排查</b>',
  old_priority: null, new_priority: null, created_at: time,
}
let current: TicketRead
const agents = [
  { id: 2, username: 'li', display_name: '小李' },
  { id: 4, username: 'wang', display_name: '小王' },
]
beforeEach(() => {
  vi.resetAllMocks()
  auth.user = { role_code: 'ADMIN', id: 1 }
  current = { ...original, urge_count: 1 }
  get.mockImplementation(async (path) => {
    if (path === url + '/staff-notes') return { data: { items: [note], next_before: null } }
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

it.each([['USER', 3], ['AGENT', 4]] as const)('hides the panel from %s %i', async (role, id) => {
  auth.user = { id, role_code: role }
  const w = await view()
  expect(w.find('.staff-panel').exists()).toBe(false)
  expect(get.mock.calls.some(([path]) => path.endsWith('/staff-notes'))).toBe(false)
})

it.each<TicketStatus>(['RESOLVED', 'CLOSED'])('keeps %s records read-only', async status => {
  current.status = status
  const w = await view()
  expect(w.get('.staff-record').text()).toContain('<b>待排查</b>')
  expect(w.find('.staff-record b').exists()).toBe(false)
  expect(w.find('.edit-priority').exists()).toBe(false)
  expect(w.find('.new-note').exists()).toBe(false)
})

it('only offers notes to the assigned agent and rejects blank text', async () => {
  auth.user = { id: 2, role_code: 'AGENT' }
  const w = await view()
  expect(w.find('.edit-priority').exists()).toBe(false)
  await w.get('.new-note').trigger('click')
  await w.get('#staff-text').setValue('  ')
  expect(w.get('.staff-submit').attributes('disabled')).toBeDefined()
  await w.get('.staff-panel form').trigger('submit')
  expect(post).not.toHaveBeenCalled()
  await w.get('#staff-text').setValue(' 请协助 ')
  post.mockResolvedValue({ data: current })
  await w.get('.staff-panel form').trigger('submit')
  await flushPromises()
  expect(post).toHaveBeenCalledWith(url + '/staff-notes', {
    expected_status: 'IN_PROGRESS', expected_assignee_id: 2, content: '请协助',
  })
  expect(w.find('#staff-text').exists()).toBe(false)
})

it('updates priority and preserves the urge count', async () => {
  const w = await view()
  await w.get('.edit-priority').trigger('click')
  await w.get('#staff-level').setValue('HIGH')
  expect(w.get('.staff-submit').attributes('disabled')).toBeDefined()
  await w.get('#staff-reason').setValue('  影响业务  ')
  patch.mockResolvedValue({ data: { ...original, priority: 'HIGH' } })
  await w.get('.staff-panel form').trigger('submit')
  await flushPromises()
  expect(patch).toHaveBeenCalledWith(url + '/priority', {
    expected_status: 'IN_PROGRESS', expected_assignee_id: 2, expected_priority: 'NORMAL',
    priority: 'HIGH', reason: '影响业务',
  })
  expect(w.get('.priority-badge').text()).toBe('高')
  expect(w.get('.urge-badge').text()).toContain('1 次')
})

it('preserves drafts and blocks replay on stale priority', async () => {
  const w = await view()
  await w.get('.new-note').trigger('click')
  await w.get('#staff-text').setValue('交接事项')
  await w.get('.edit-priority').trigger('click')
  await w.get('#staff-level').setValue('LOW')
  await w.get('#staff-reason').setValue('影响范围缩小')
  await w.get('.new-note').trigger('click')
  expect(w.get<HTMLTextAreaElement>('#staff-text').element.value).toBe('交接事项')
  await w.get('.edit-priority').trigger('click')
  patch.mockRejectedValue({ response: { status: 409 } })
  await w.get('.staff-panel form').trigger('submit')
  await flushPromises()
  expect(w.get('.staff-panel [role=alert]').text()).toContain('工单已变化')
  expect(w.get<HTMLTextAreaElement>('#staff-reason').element.value).toBe('影响范围缩小')
  await w.get('.staff-panel form').trigger('submit')
  expect(patch).toHaveBeenCalledOnce()
  expect(w.get('.priority-badge').text()).toBe('普通')
})

it('removes records and editor if access changed', async () => {
  const w = await view()
  await w.get('.new-note').trigger('click')
  get.mockRejectedValueOnce({ response: { status: 404 } })
  await w.get('.refresh-notes').trigger('click')
  await flushPromises()
  expect(w.find('.staff-record').exists()).toBe(false)
  expect(w.find('#staff-text').exists()).toBe(false)
  expect(w.get('.staff-panel').text()).toContain('已无权')
})

it('prevents a duplicate send and keeps the draft on write failure', async () => {
  const w = await view()
  await w.get('.new-note').trigger('click')
  await w.get('#staff-text').setValue('协作记录')
  let fail!: (reason: unknown) => void
  post.mockReturnValue(new Promise((_, reject) => { fail = reject }))
  await w.get('.staff-panel form').trigger('submit')
  await w.get('.staff-panel form').trigger('submit')
  expect(post).toHaveBeenCalledOnce()
  fail({ response: { status: 503 } })
  await flushPromises()
  expect(w.get('.staff-panel [role=alert]').text()).toContain('核对')
  expect(w.get<HTMLTextAreaElement>('#staff-text').element.value).toBe('协作记录')
})
