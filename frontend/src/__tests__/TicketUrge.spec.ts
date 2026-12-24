import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import TicketDetailView from '../views/TicketDetailView.vue'
import type { TicketRead, TicketStatus } from '../api/ticket'

const { get, post, auth } = vi.hoisted(() => ({
  get: vi.fn(), post: vi.fn(), auth: { user: { id: 3, role_code: 'USER' } },
}))
vi.mock('../api/http', () => ({ default: { get, post } }))
vi.mock('../stores/auth', () => ({ useAuthStore: () => auth }))
vi.mock('vue-router', () => ({
  useRoute: () => ({ params: { ticketId: '7' } }),
  useRouter: () => ({ push: vi.fn() }),
}))
enableAutoUnmount(afterEach)

const url = '/tickets/7'
const historyUrl = url + '/histories'
const time = '2026-01-02T00:00:00Z'
function ticket(status: TicketStatus): TicketRead {
  return {
    id: 7, ticket_no: 'FD-7', title: '网络中断', description: '测试',
    creator_id: 3, assignee_id: status === 'OPEN' ? null : 2, category_id: 1,
    priority: 'NORMAL', status, created_at: time, updated_at: time, deleted_at: null,
  }
}
function records(count: number, page = 1) {
  const items = Array.from({ length: count }, (_, i) => ({
    id: count - i, operator_display_name: '操作员' + (count - i), operator_username: 'user',
    action_type: 'STATUS_CHANGE', field_name: 'status', old_value: 'RESOLVED',
    new_value: 'IN_PROGRESS', created_at: time,
  })).slice((page - 1) * 20, page * 20)
  return { data: { items, total: count, total_pages: Math.ceil(count / 20), page, page_size: 20 } }
}
let current: TicketRead
const history = vi.fn()
beforeEach(() => {
  vi.resetAllMocks()
  history.mockResolvedValue(records(0))
  get.mockImplementation(async (path, config) => {
    if (path === url) return { data: current }
    if (path === historyUrl) return history(config.params.page)
    if (path === '/users/agents') return { data: [{ id: 2, display_name: '小林', username: 'lin' }] }
    return records(0)
  })
})

async function view(status: TicketStatus, role = 'USER', id = 3) {
  current = ticket(status)
  auth.user = { role_code: role, id }
  const wrapper = mount(TicketDetailView, {
    global: { stubs: {
      RouterLink: true, TicketGuidancePanel: true, TicketKnowledgeCapture: true,
      CustomerSatisfactionPanel: true,
    } },
  })
  await flushPromises()
  return wrapper
}

it.each<[TicketStatus, string, number]>([
  ['CLOSED', 'USER', 3], ['RESOLVED', 'USER', 3], ['OPEN', 'USER', 4],
  ['OPEN', 'ADMIN', 1], ['ASSIGNED', 'AGENT', 2],
])('does not offer urge for %s / %s / %i', async (state, role, id) => {
  const w = await view(state, role, id)
  expect(w.find('.urge-open').exists()).toBe(false)
})

it('rejects blank reasons and clears a cancelled draft', async () => {
  const w = await view('OPEN')
  await w.get('.urge-open').trigger('click')
  await w.get('#urge-reason').setValue('   ')
  expect(w.get('.urge-submit').attributes('disabled')).toBeDefined()
  await w.get('.urge-panel form').trigger('submit')
  await w.get('.urge-actions button').trigger('click')
  await w.get('.urge-open').trigger('click')
  expect(w.get<HTMLTextAreaElement>('#urge-reason').element.value).toBe('')
  expect(post).not.toHaveBeenCalled()
})

it('sends once, updates the counter, renders plain text history and respects cooldown', async () => {
  const w = await view('ASSIGNED')
  const latest = records(1)
  Object.assign(latest.data.items[0]!, {
    action_type: 'URGE', field_name: 'urge_reason', old_value: null, new_value: '<b>会议</b>',
  })
  history.mockResolvedValue(latest)
  let done!: (v: unknown) => void
  post.mockReturnValue(new Promise(resolve => { done = resolve }))
  await w.get('.urge-open').trigger('click')
  await w.get('#urge-reason').setValue('  <b>会议</b>  ')
  const form = w.get('.urge-panel form')
  await form.trigger('submit')
  await form.trigger('submit')
  expect(post).toHaveBeenCalledOnce()
  expect(post).toHaveBeenCalledWith(url + '/urge', { reason: '<b>会议</b>' })
  done({ data: { ...current, urge_count: 1, urge_retry_after: 1800 } })
  await flushPromises()
  expect(w.get('.urge-open').attributes('disabled')).toBeDefined()
  expect(w.get('.urge-badge').text()).toBe('已催办 1 次')
  expect(w.get('.urge-reason').text()).toBe('<b>会议</b>')
  expect(w.find('.urge-reason b').exists()).toBe(false)
})

it('refreshes after a conflict and hides the action for a resolved ticket', async () => {
  const w = await view('IN_PROGRESS')
  current = ticket('RESOLVED')
  post.mockRejectedValue({ response: { status: 409 } })
  await w.get('.urge-open').trigger('click')
  await w.get('#urge-reason').setValue('急需处理')
  await w.get('.urge-panel form').trigger('submit')
  await flushPromises()
  expect(w.find('.urge-open').exists()).toBe(false)
  expect(w.get('.urge-panel [role=alert]').text()).toContain('状态已变化')
})

it('reconciles a second tab’s request and re-enables after the server interval', async () => {
  const w = await view('OPEN')
  vi.useFakeTimers({ toFake: ['Date', 'setInterval', 'clearInterval'] })
  try {
    current = { ...current, urge_count: 2, urge_retry_after: 2 }
    post.mockRejectedValue({ response: { status: 429, headers: { 'retry-after': '2' } } })
    await w.get('.urge-open').trigger('click')
    await w.get('#urge-reason').setValue('请跟进')
    await w.get('.urge-panel form').trigger('submit')
    await flushPromises()
    expect(w.get('.urge-badge').text()).toBe('已催办 2 次')
    expect(w.get('.urge-submit').attributes('disabled')).toBeDefined()
    await vi.advanceTimersByTimeAsync(2000)
    expect(w.get('.urge-submit').attributes('disabled')).toBeUndefined()
    expect(post).toHaveBeenCalledOnce()
  } finally {
    vi.useRealTimers()
  }
})

it('retains a draft if no recipient is available', async () => {
  const w = await view('OPEN')
  post.mockRejectedValue({ response: { status: 503, data: { detail: '没有接收人' } } })
  await w.get('.urge-open').trigger('click')
  await w.get('#urge-reason').setValue('请跟进')
  await w.get('.urge-panel form').trigger('submit')
  await flushPromises()
  expect(w.get('.urge-panel [role=alert]').text()).toContain('没有接收人')
  expect(w.get<HTMLTextAreaElement>('#urge-reason').element.value).toBe('请跟进')
  expect(w.find('.urge-badge').exists()).toBe(false)
})
