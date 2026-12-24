import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import TicketListView from '../views/TicketListView.vue'
import MyTicketListView from '../views/MyTicketListView.vue'

const { get, patch, post, auth } = vi.hoisted(() => ({
  get: vi.fn(),
  patch: vi.fn(),
  post: vi.fn(),
  auth: { user: { role_code: 'ADMIN' } },
}))
vi.mock('../api/http', () => ({ default: { get, patch, post } }))
vi.mock('../stores/auth', () => ({ useAuthStore: () => auth }))
enableAutoUnmount(afterEach)

const open = {
  id: 1,
  status: 'OPEN',
  assignee_id: null,
  priority: 'NORMAL',
  ticket_no: 'FD-1',
  title: '网络故障',
  category_id: 1,
  updated_at: '2026-01-01T00:00:00',
  created_at: '2026-01-01T00:00:00',
  deleted_at: null as string | null,
}
const assigned = {
  ...open,
  id: 2,
  ticket_no: 'FD-2',
  status: 'ASSIGNED',
  assignee_id: 2,
  priority: 'LOW',
}
const closed = { ...open, id: 3, ticket_no: 'FD-3', status: 'CLOSED' }
const page = (items = [open, assigned, closed], total_pages = 2) => ({
  data: { items, total_pages, total: 11 },
})
const lists = vi.fn()
beforeEach(() => {
  vi.resetAllMocks()
  lists.mockResolvedValue(page())
  get.mockImplementation(async (url, config) => {
    if (url === '/tickets') return lists(config.params)
    if (url === '/users/agents')
      return { data: [{ id: 2, display_name: '小张', username: 'zhang' }] }
    if (url === '/categories') return { data: [{ id: 1, name: '网络' }] }
    throw Error(url)
  })
  patch.mockResolvedValue({ data: { count: 1, batch_id: 'batch' } })
})
async function view(role = 'ADMIN') {
  auth.user.role_code = role
  const w = mount(role === 'USER' ? MyTicketListView : TicketListView, {
    global: { stubs: { RouterLink: true } },
  })
  await flushPromises()
  return w
}
const check = '[aria-label="选择 FD-1"]'
const all = 'thead input'
const next = 'footer button:last-child'

it.each(['USER', 'AGENT'])('%s can filter without requesting admin data', async (role) => {
  const w = await view(role)
  expect(get.mock.calls.some(([url]) => url === '/users/agents')).toBe(false)
  expect(w.find(all).exists()).toBe(false)
  expect(w.find('[aria-label="负责人"]').exists()).toBe(false)
  await w.get(next).trigger('click')
  await flushPromises()
  expect(lists.mock.lastCall?.[0].page).toBe(2)
  await w.get('[aria-label="优先级"]').setValue('HIGH')
  await w.get('[aria-label="催办情况"]').setValue('no')
  await w.get('[aria-label="分类"]').setValue('1')
  await w.get('[aria-label="工单状态"]').setValue('OPEN')
  await w.get('[aria-label="排序方式"]').setValue('priority')
  await w.get('input[type=search]').setValue(' FD-1 ')
  await w.get('form').trigger('submit')
  expect(lists).toHaveBeenLastCalledWith({
    page: 1,
    page_size: 10,
    priority: 'HIGH',
    urged: false,
    status: 'OPEN',
    sort: 'priority',
    category_id: 1,
    keyword: 'FD-1',
  })
})

it('includes the entire local end date, blocks reversed dates, and resets', async () => {
  const w = await view()
  await w.get('[aria-label="负责人"]').setValue('none')
  await w.get('[aria-label="开始日期"]').setValue('2026-03-08')
  await w.get('[aria-label="结束日期"]').setValue('2026-03-08')
  expect(lists).toHaveBeenLastCalledWith(
    expect.objectContaining({
      unassigned: true,
      created_from: new Date(2026, 2, 8).toISOString(),
      created_before: new Date(2026, 2, 9).toISOString(),
    }),
  )
  const calls = lists.mock.calls.length
  await w.get('[aria-label="结束日期"]').setValue('2026-03-07')
  expect(w.get('[role=alert]').text()).toContain('开始日期')
  expect(lists).toHaveBeenCalledTimes(calls)
  await w.get('fieldset button[type=button]').trigger('click')
  expect(lists).toHaveBeenLastCalledWith({ page: 1, page_size: 10, sort: 'newest' })
})

it('drops stale pages and selections when refreshing, paging or filtering', async () => {
  const w = await view()
  await w.get(check).setValue(true)
  await w.get(next).trigger('click')
  await flushPromises()
  expect(w.find('.batch').exists()).toBe(false)
  await w.get(check).setValue(true)
  let resolve!: (data: ReturnType<typeof page>) => void
  lists
    .mockReturnValueOnce(
      new Promise((done) => {
        resolve = done
      }),
    )
    .mockResolvedValueOnce(page([assigned]))
  await w.get('[aria-label="负责人"]').setValue('2')
  await w.get('[aria-label="催办情况"]').setValue('yes')
  resolve(page([open]))
  await flushPromises()
  expect(lists).toHaveBeenLastCalledWith(
    expect.objectContaining({ page: 1, assignee_id: 2, urged: true }),
  )
  expect(w.find(check).exists()).toBe(false)
  expect(w.find('.batch').exists()).toBe(false)
  expect(w.find('[aria-label="选择 FD-2"]').exists()).toBe(true)
})

it('only selects active rows, blocks mixed assignments and discards draft when selection changes', async () => {
  const w = await view()
  expect(w.get('[aria-label="选择 FD-3"]').attributes('disabled')).toBeDefined()
  await w.get(all).setValue(true)
  expect(w.text()).toContain('已选 2 张')
  expect(w.get('.batch button').attributes('disabled')).toBeDefined()
  await w.get('.batch button:nth-of-type(2)').trigger('click')
  expect(w.findAll('.batch option').map((o) => o.text())).toEqual(['请选择不同的优先级', '高'])
  await w.get('.batch select').setValue('HIGH')
  await w.get('textarea').setValue('   ')
  expect(w.get('.batch button[type=submit]').attributes('disabled')).toBeDefined()
  await w.get('textarea').setValue('内部草稿')
  await w.get(check).setValue(false)
  expect(w.find('textarea').exists()).toBe(false)
  expect(patch).not.toHaveBeenCalled()
})

it('sends only snapshots and trimmed internal reason, reloads after a conflict', async () => {
  const w = await view()
  await w.get(all).setValue(true)
  await w.get('.batch button:nth-of-type(2)').trigger('click')
  await w.get('.batch select').setValue('HIGH')
  await w.get('textarea').setValue('  二线协助  ')
  patch.mockRejectedValueOnce(
    Object.assign(Error('已变化，本批未修改。'), { response: { status: 409 } }),
  )
  await w.get('.batch form').trigger('submit')
  await flushPromises()
  expect(patch).toHaveBeenCalledWith('/tickets/batch/priority', {
    items: [
      {
        ticket_id: 1,
        expected_assignee_id: null,
        expected_status: 'OPEN',
        expected_priority: 'NORMAL',
      },
      {
        ticket_id: 2,
        expected_assignee_id: 2,
        expected_status: 'ASSIGNED',
        expected_priority: 'LOW',
      },
    ],
    priority: 'HIGH',
    reason: '二线协助',
  })
  expect(w.get('[role=alert]').text()).toContain('本批未修改')
  expect(w.find('.batch').exists()).toBe(false)
  expect(lists).toHaveBeenCalledTimes(2)
})

it('assigns once and falls back from a now empty last page', async () => {
  const w = await view()
  await w.get(next).trigger('click')
  await flushPromises()
  await w.get(check).setValue(true)
  await w.get('.batch button').trigger('click')
  await w.get('.batch select').setValue('2')
  lists.mockResolvedValueOnce(page([], 1)).mockResolvedValueOnce(page([assigned], 1))
  const form = w.get('.batch form')
  await Promise.all([form.trigger('submit'), form.trigger('submit')])
  await flushPromises()
  expect(patch).toHaveBeenCalledTimes(1)
  expect(patch).toHaveBeenCalledWith(
    '/tickets/batch/assign',
    expect.objectContaining({ assignee_id: 2 }),
  )
  expect(lists.mock.lastCall?.[0].page).toBe(1)
  expect(w.text()).toContain('已成功分配 1 张')
})

it('preserves the success receipt if reloading fails', async () => {
  const w = await view()
  await w.get(check).setValue(true)
  await w.get('.batch button').trigger('click')
  await w.get('.batch select').setValue('2')
  lists.mockRejectedValueOnce(Error('offline'))
  await w.get('.batch form').trigger('submit')
  await flushPromises()
  expect(w.text()).toContain('已成功分配')
  expect(w.text()).toContain('重新加载')
  expect(w.find(check).exists()).toBe(false)
})

it('blocks acting on an unapplied search and clears the old selection', async () => {
  const w = await view()
  await w.get(check).setValue(true)
  await w.get('input[type=search]').setValue('新关键词')
  expect(w.find('.batch').exists()).toBe(false)
  expect(w.get(check).attributes('disabled')).toBeDefined()
  await w.get('form').trigger('submit')
  await flushPromises()
  expect(w.get(check).attributes('disabled')).toBeUndefined()
  expect(lists.mock.lastCall?.[0].keyword).toBe('新关键词')
})

it('avoids retrying when the write result is unknown', async () => {
  const w = await view()
  await w.get(check).setValue(true)
  await w.get('.batch button').trigger('click')
  await w.get('.batch select').setValue('2')
  patch.mockRejectedValueOnce(Error('timeout'))
  await w.get('.batch form').trigger('submit')
  await flushPromises()
  expect(w.get('[role=alert]').text()).toContain('无法确认')
  expect(patch).toHaveBeenCalledTimes(1)
  expect(w.find('.batch').exists()).toBe(false)
})

it('exports the applied filters instead of the current page, with selected fields', async () => {
  const w = await view()
  await w.get('[aria-label="优先级"]').setValue('HIGH')
  await flushPromises()
  await w.get(next).trigger('click')
  await flushPromises()
  const button = w.findAll('header button').find((b) => b.text().includes('导出筛选结果'))!
  await button.trigger('click')
  const options = w.get('[aria-label="导出设置"]')
  expect(options.text()).toContain('全部匹配记录')
  expect((options.get('input[value="description"]').element as HTMLInputElement).checked).toBe(
    false,
  )
  await options
    .findAll('button')
    .find((b) => b.text() === '清空字段')!
    .trigger('click')
  const confirm = options.findAll('button').find((b) => b.text() === '确认导出')!
  expect((confirm.element as HTMLButtonElement).disabled).toBe(true)
  await options.get('input[value="ticket_no"]').setValue(true)
  await w.get('input[type=search]').setValue('新关键词')
  expect(w.find('[aria-label="导出设置"]').exists()).toBe(false)
  expect((button.element as HTMLButtonElement).disabled).toBe(true)
})

it('sends only chosen fields and filter conditions to the server', async () => {
  const w = await view('AGENT')
  await w.get('[aria-label="工单状态"]').setValue('ASSIGNED')
  await w.get('[aria-label="排序方式"]').setValue('priority')
  await flushPromises()
  await w.get(next).trigger('click')
  await flushPromises()
  await w.get('header button').trigger('click')
  const options = w.get('[aria-label="导出设置"]')
  await options
    .findAll('button')
    .find((b) => b.text() === '清空字段')!
    .trigger('click')
  await options.get('input[value="ticket_no"]').setValue(true)
  post.mockRejectedValueOnce({ response: { status: 403 } })
  await options
    .findAll('button')
    .find((b) => b.text() === '确认导出')!
    .trigger('click')
  await flushPromises()
  expect(post).toHaveBeenCalledWith(
    '/tickets/export',
    { fields: ['ticket_no'], status: 'ASSIGNED', sort: 'priority' },
    { responseType: 'blob', timeout: 60000 },
  )
  expect(w.text()).toContain('没有导出权限')
})

it('does not show export for a regular user', async () => {
  const w = await view('USER')
  expect(w.find('header button').exists()).toBe(false)
})

it('downloads a server CSV after confirmation', async () => {
  const w = await view()
  const blob = new Blob(['工单编号\nFD-1'], { type: 'text/csv' })
  post.mockResolvedValueOnce({ data: blob })
  const create = vi.fn().mockReturnValue('blob:test')
  const revoke = vi.fn()
  const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
  const originalURL = URL
  vi.stubGlobal(
    'URL',
    class extends originalURL {
      static createObjectURL = create
      static revokeObjectURL = revoke
    },
  )
  try {
    await w.get('header button').trigger('click')
    await w
      .get('[aria-label="导出设置"]')
      .findAll('button')
      .find((b) => b.text() === '确认导出')!
      .trigger('click')
    await flushPromises()
    expect(create).toHaveBeenCalledWith(blob)
    expect(click).toHaveBeenCalledOnce()
    expect(w.find('[aria-label="导出设置"]').exists()).toBe(false)
    expect(w.text()).toContain('已生成 CSV')
  } finally {
    click.mockRestore()
    vi.unstubAllGlobals()
  }
})


it('administrator archive filter excludes batch, export, and links to read-only details', async () => {
  const w = await view()
  await w.get(check).setValue(true)
  lists.mockResolvedValueOnce(page([{ ...open, deleted_at: '2026-01-03T00:00:00Z' }]))
  await w.get('[aria-label="工单范围"]').setValue('true')
  await flushPromises()
  expect(lists).toHaveBeenLastCalledWith(expect.objectContaining({ archived: true, page: 1 }))
  expect(w.find(all).exists()).toBe(false)
  expect(w.find('.batch').exists()).toBe(false)
  expect(w.text()).not.toContain('导出筛选结果 CSV')
  expect(w.text()).toContain('删除时间')
  expect(w.findAll('router-link-stub').some(link => link.attributes('to') === '/tickets/1?archived=true')).toBe(true)
  await w.get('[aria-label="工单范围"]').setValue('false')
  await flushPromises()
  expect(lists.mock.lastCall?.[0].archived).toBeUndefined()
})

it.each(['AGENT', 'USER'])('%s never sees the archive filter', async (role) => {
  const w = await view(role)
  expect(w.find('[aria-label="工单范围"]').exists()).toBe(false)
  expect(lists.mock.lastCall?.[0].archived).toBeUndefined()
})
