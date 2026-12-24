import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import TicketDetailView from '../views/TicketDetailView.vue'
import type { TicketRead, TicketStatus } from '../api/ticket'

const { get, patch, remove, push, route, auth } = vi.hoisted(() => ({
  get: vi.fn(), patch: vi.fn(), remove: vi.fn(), push: vi.fn(),
  route: { params: { ticketId: '7' }, query: {} as { archived?: string } },
  auth: { user: { id: 3, role_code: 'USER' } },
}))
vi.mock('../api/http', () => ({ default: { get, patch, delete: remove } }))
vi.mock('../stores/auth', () => ({ useAuthStore: () => auth }))
vi.mock('vue-router', () => ({
  useRoute: () => route,
  useRouter: () => ({ push }),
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
    workflow_revision: '9007199254740993',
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
  route.query = {}
  history.mockResolvedValue(records(0))
  get.mockImplementation(async (path, config) => {
    if (path === url) return { data: current }
    if (path === historyUrl) return history(config.params.page)
    if (path === '/users/agents') return { data: [{ id: 2, display_name: '小林', username: 'lin' }] }
    return records(0)
  })
})

async function view(status: TicketStatus, role = 'USER', id = 3, archived = false) {
  current = ticket(status)
  if (archived) { current.deleted_at = time; route.query.archived = 'true' }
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

it.each<[TicketStatus, string, number, string[]]>([
  ['ASSIGNED', 'AGENT', 2, ['开始处理']],
  ['IN_PROGRESS', 'AGENT', 2, ['标记为已解决']],
  ['ASSIGNED', 'AGENT', 5, []],
  ['RESOLVED', 'AGENT', 2, []],
  ['RESOLVED', 'USER', 3, ['确认关闭', '重新打开工单']],
  ['RESOLVED', 'USER', 4, []],
  ['RESOLVED', 'ADMIN', 1, ['确认关闭', '重新打开工单']],
  ['CLOSED', 'ADMIN', 1, []],
  ['CLOSED', 'USER', 3, []],
])('%s / %s / 用户 %i 的操作按钮', async (status, role, id, labels) => {
  const w = await view(status, role, id)
  expect(w.findAll('.status-action-button').map(b => b.text())).toEqual(labels)
})

it('管理员首次分派只提交一次，并显示开始处理', async () => {
  const w = await view('OPEN', 'ADMIN', 1)
  expect(w.get('.assign-button').attributes('disabled')).toBeDefined()
  await w.get('#assignee-select').setValue('2')
  patch.mockResolvedValue({ data: ticket('ASSIGNED') })
  const button = w.get('.assign-button')
  await Promise.all([button.trigger('click'), button.trigger('click')])
  await flushPromises()
  expect(patch).toHaveBeenCalledTimes(1)
  expect(patch).toHaveBeenCalledWith(url + '/assign', { assignee_id: 2 })
  expect(w.get('.status-action-button').text()).toBe('开始处理')
  expect(w.find('#assignee-select').exists()).toBe(false)
})

it('取消重新打开不会发送请求', async () => {
  const w = await view('RESOLVED')
  await w.get('.status-action-reopen').trigger('click')
  expect(w.get('.status-confirmation').text()).toContain('处理中')
  await w.get('.status-cancel-button').trigger('click')
  expect(w.find('.status-confirmation').exists()).toBe(false)
  expect(patch).not.toHaveBeenCalled()
})

it('确认重新打开只提交一次，旧历史请求迟到也不会覆盖新记录', async () => {
  let finish!: (value: ReturnType<typeof records>) => void
  history.mockReturnValueOnce(new Promise(resolve => { finish = resolve }))
  history.mockResolvedValue(records(6))
  const w = await view('RESOLVED')
  patch.mockResolvedValue({ data: ticket('IN_PROGRESS') })
  await w.get('.status-action-reopen').trigger('click')
  const button = w.get('.status-confirm-button')
  await Promise.all([button.trigger('click'), button.trigger('click')])
  await flushPromises()
  finish(records(0))
  await flushPromises()
  expect(patch).toHaveBeenCalledTimes(1)
  expect(patch).toHaveBeenCalledWith(url + '/status', { status: 'IN_PROGRESS', expected_status: 'RESOLVED', expected_assignee_id: 2, expected_workflow_revision: '9007199254740993' })
  expect(w.get('.status-transition-success').text()).toContain('处理中')
  expect(w.find('.status-action-reopen').exists()).toBe(false)
  expect(w.get('.history-item .old-value').text()).toBe('已解决')
  expect(w.get('.history-item .new-value').text()).toBe('处理中')
  expect(w.get('.history-item').text()).toContain('操作员6')
})

it('按最新优先请求，展开后才加载更早的记录，翻页不重复', async () => {
  history.mockImplementation(page => records(21, page))
  const w = await view('RESOLVED')
  expect(get).toHaveBeenCalledWith(historyUrl, {
    params: { page: 1, page_size: 20, newest_first: true },
  })
  expect(w.findAll('.history-item')).toHaveLength(5)
  expect(w.findAll('.history-section button')).toHaveLength(1)
  await w.get('.history-toggle-button').trigger('click')
  expect(w.findAll('.history-item')).toHaveLength(20)
  await w.get('.history-section > button').trigger('click')
  await flushPromises()
  expect(w.findAll('.history-item')).toHaveLength(21)
  expect(w.findAll('.history-item')[20]?.text()).toMatch(/操作员1\s*（/)
  await w.get('.history-toggle-button').trigger('click')
  expect(w.findAll('.history-item')).toHaveLength(5)
})

it('状态冲突时退出确认，刷新工单与历史并保留未发送的评论', async () => {
  vi.spyOn(console, 'error').mockImplementation(() => {})
  const w = await view('RESOLVED')
  await w.get('textarea').setValue('本地草稿')
  await w.get('.status-action-reopen').trigger('click')
  current = ticket('CLOSED')
  patch.mockRejectedValue({ response: { status: 409 } })
  await w.get('.status-confirm-button').trigger('click')
  await flushPromises()
  expect(w.find('.status-confirmation').exists()).toBe(false)
  expect(w.get('.status-badge').text()).toBe('已关闭')
  expect(w.find('.status-action-button').exists()).toBe(false)
  expect(w.get('.status-transition-error').text()).toContain('已刷新')
  expect(w.get('textarea').element.value).toBe('本地草稿')
  expect(history).toHaveBeenCalledTimes(2)
  expect(patch).toHaveBeenCalledTimes(1)
})

it('临时失败时不显示成功，用户可重新确认', async () => {
  vi.spyOn(console, 'error').mockImplementation(() => {})
  const w = await view('RESOLVED')
  await w.get('.status-action-close').trigger('click')
  patch.mockRejectedValueOnce({ response: { status: 503 } })
  await w.get('.status-confirm-button').trigger('click')
  await flushPromises()
  expect(w.get('.status-transition-error').text()).toContain('失败')
  expect(w.find('.status-transition-success').exists()).toBe(false)
  patch.mockResolvedValueOnce({ data: ticket('CLOSED') })
  await w.get('.status-confirm-button').trigger('click')
  await flushPromises()
  expect(w.get('.status-badge').text()).toBe('已关闭')
  expect(w.find('.status-transition-error').exists()).toBe(false)
})

it('冲突后网络中断，只能重试读取，不会再次提交旧操作', async () => {
  vi.spyOn(console, 'error').mockImplementation(() => {})
  const w = await view('RESOLVED')
  await w.get('.status-action-close').trigger('click')
  patch.mockRejectedValueOnce({ response: { status: 409 } })
  get.mockRejectedValueOnce(new Error('断网'))
  await w.get('.status-confirm-button').trigger('click')
  await flushPromises()
  expect(w.find('.status-action-button').exists()).toBe(false)
  expect(w.get('.status-transition-error').text()).toContain('无法确认')
  current = ticket('IN_PROGRESS')
  await w.get('.status-transition-error button').trigger('click')
  await flushPromises()
  expect(w.get('.status-badge').text()).toBe('处理中')
  expect(patch).toHaveBeenCalledTimes(1)
})

it('翻页期间其他人增加记录，页面不重复显示上一页的末条', async () => {
  history.mockResolvedValueOnce(records(21)).mockResolvedValueOnce(records(22, 2))
  const w = await view('RESOLVED')
  await w.get('.history-toggle-button').trigger('click')
  await w.get('.history-section > button').trigger('click')
  await flushPromises()
  expect(w.findAll('.history-item')).toHaveLength(21)
  expect(w.findAll('.history-item')[20]?.text()).toMatch(/操作员1\s*（/)
})


it('archive detail is read-only, reads explicit archive comments and history, and never loads attachments', async () => {
  const w = await view('RESOLVED', 'ADMIN', 1, true)
  expect(get).toHaveBeenCalledWith(url, { params: { archived: true } })
  expect(get).toHaveBeenCalledWith(url + '/comments', { params: { page: 1, page_size: 20, archived: true } })
  expect(get).toHaveBeenCalledWith(historyUrl, { params: { page: 1, page_size: 20, newest_first: true, archived: true } })
  expect(get.mock.calls.some(([path]) => path === url + '/attachments')).toBe(false)
  expect(w.text()).toContain('已删除工单 · 只读')
  expect(w.find('.status-action-button').exists()).toBe(false)
  expect(w.find('textarea').exists()).toBe(false)
  expect(w.find('.archive-delete-button').exists()).toBe(false)
  expect(w.find('ticket-guidance-panel-stub').exists()).toBe(false)
  expect(w.find('ticket-knowledge-capture-stub').exists()).toBe(false)
  await w.get('.back-button').trigger('click')
  expect(push).toHaveBeenCalledWith({ name: 'tickets', query: { archived: 'true' } })
})

it('requires explicit confirmation, prevents double submission, and navigates to archive', async () => {
  const w = await view('IN_PROGRESS', 'ADMIN', 1)
  await w.get('.archive-delete-button').trigger('click')
  expect(remove).not.toHaveBeenCalled()
  await w.get('.status-cancel-button').trigger('click')
  expect(remove).not.toHaveBeenCalled()
  await w.get('.archive-delete-button').trigger('click')
  remove.mockResolvedValue({ status: 204 })
  const button = w.findAll('.archive-delete-button')[1]!
  await Promise.all([button.trigger('click'), button.trigger('click')])
  await flushPromises()
  expect(remove).toHaveBeenCalledExactlyOnceWith(url)
  expect(push).toHaveBeenCalledWith({ name: 'ticket-detail', params: { ticketId: '7' }, query: { archived: 'true' } })
})

it.each(['USER', 'AGENT'])('%s cannot see delete action', async (role) => {
  const w = await view('IN_PROGRESS', role, role === 'USER' ? 3 : 2)
  expect(w.find('.archive-delete-button').exists()).toBe(false)
})


it('failed deletion stays on active detail, reports uncertainty, and permits a retry', async () => {
  const w = await view('IN_PROGRESS', 'ADMIN', 1)
  await w.get('.archive-delete-button').trigger('click')
  remove.mockRejectedValueOnce(Error('temporary failure'))
  await w.findAll('.archive-delete-button')[1]!.trigger('click')
  await flushPromises()
  expect(w.text()).toContain('无法确认删除结果')
  expect(push).not.toHaveBeenCalled()
  remove.mockResolvedValueOnce({ status: 204 })
  await w.findAll('.archive-delete-button')[1]!.trigger('click')
  await flushPromises()
  expect(remove).toHaveBeenCalledTimes(2)
  expect(w.text()).toContain('已删除工单 · 只读')
  expect(w.find('.status-action-button').exists()).toBe(false)
})

it.each<[TicketStatus, string, number, boolean, boolean]>([
  ['OPEN', 'USER', 3, false, true],
  ['OPEN', 'USER', 4, false, false],
  ['ASSIGNED', 'USER', 3, false, false],
  ['IN_PROGRESS', 'AGENT', 2, false, false],
  ['IN_PROGRESS', 'ADMIN', 1, false, true],
  ['RESOLVED', 'ADMIN', 1, false, true],
  ['CLOSED', 'ADMIN', 1, false, false],
  ['OPEN', 'ADMIN', 1, true, false],
])('edit visibility %s %s %i archive=%s', async (status, role, id, archived, visible) => {
  const w = await view(status, role, id, archived)
  expect(w.find('.edit-button').exists()).toBe(visible)
})

it('subsequent status operation uses the new server workflow revision without rounding', async () => {
  const w = await view('ASSIGNED', 'ADMIN', 1)
  patch.mockResolvedValueOnce({ data: { ...ticket('IN_PROGRESS'), workflow_revision: '9007199254740994' } })
  await w.get('.status-action-button').trigger('click')
  await w.get('.status-confirm-button').trigger('click')
  await flushPromises()
  patch.mockResolvedValueOnce({ data: { ...ticket('RESOLVED'), workflow_revision: '9007199254740995' } })
  await w.get('.status-action-button').trigger('click')
  await w.get('.status-confirm-button').trigger('click')
  await flushPromises()
  expect(patch.mock.calls[1]).toEqual([url + '/status', {
    status: 'RESOLVED', expected_status: 'IN_PROGRESS', expected_assignee_id: 2,
    expected_workflow_revision: '9007199254740994',
  }])
})

it('first assignment conflict refreshes actual assignee and does not resend old assignment', async () => {
  vi.spyOn(console, 'error').mockImplementation(() => {})
  const w = await view('OPEN', 'ADMIN', 1)
  await w.get('#assignee-select').setValue('2')
  current = { ...ticket('ASSIGNED'), assignee_id: 5 }
  patch.mockRejectedValueOnce({ response: { status: 409 } })
  await w.get('.assign-button').trigger('click')
  await flushPromises()
  expect(w.find('.assign-button').exists()).toBe(false)
  expect(w.text()).toContain('用户 #5')
  expect(patch).toHaveBeenCalledTimes(1)
})

it('unavailable candidate clears selection, reloads list, and explains why', async () => {
  vi.spyOn(console, 'error').mockImplementation(() => {})
  const w = await view('OPEN', 'ADMIN', 1)
  await w.get('#assignee-select').setValue('2')
  patch.mockRejectedValueOnce({ response: { status: 422 } })
  get.mockResolvedValueOnce({ data: [] })
  await w.get('.assign-button').trigger('click')
  await flushPromises()
  expect(w.text()).toContain('已停用或不具备处理权限')
  expect(w.get('.assign-button').attributes('disabled')).toBeDefined()
  expect(w.findAll('#assignee-select option')).toHaveLength(1)
})

it('reopening an unavailable assignee shows the actionable reason and refreshes', async () => {
  vi.spyOn(console, 'error').mockImplementation(() => {})
  const w = await view('RESOLVED')
  await w.get('.status-action-reopen').trigger('click')
  patch.mockRejectedValueOnce({ response: { status: 409, data: { detail: '原负责人已停用或不再是处理人员，请联系管理员恢复账号后再操作。' } } })
  await w.get('.status-confirm-button').trigger('click')
  await flushPromises()
  expect(w.get('.status-transition-error').text()).toContain('请联系管理员恢复账号')
  expect(w.find('.status-confirmation').exists()).toBe(false)
})
