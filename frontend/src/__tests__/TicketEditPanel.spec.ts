import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import TicketEditPanel from '../components/TicketEditPanel.vue'
import type { TicketRead } from '../api/ticket'

const { get, patch } = vi.hoisted(() => ({ get: vi.fn(), patch: vi.fn() }))
vi.mock('../api/http', () => ({ default: { get, patch } }))
enableAutoUnmount(afterEach)
const time = '2026-12-21T00:00:00Z'
const ticket: TicketRead = {
  id: 7, ticket_no: 'FD-7', title: '原标题', description: '原描述', category_id: 1,
  priority: 'NORMAL', status: 'OPEN', creator_id: 3, assignee_id: null,
  deleted_at: null, created_at: time, updated_at: time,
}
beforeEach(() => {
  vi.resetAllMocks()
  get.mockImplementation(async path => path === '/categories'
    ? { data: [{ id: 1, name: '网络问题' }, { id: 2, name: '账号问题' }] }
    : { data: { ...ticket, title: '最新标题' } })
})
async function open(allowPriority = true) {
  const w = mount(TicketEditPanel, { props: { ticket, allowPriority, locked: false } })
  await w.get('.edit-button').trigger('click')
  await flushPromises()
  return w
}

it('prefills current fields, validates blank input, and cancels without writing', async () => {
  const w = await open()
  expect((w.get('input').element as HTMLInputElement).value).toBe('原标题')
  expect((w.get('textarea').element as HTMLTextAreaElement).value).toBe('原描述')
  expect(w.get('button[type=submit]').attributes('disabled')).toBeDefined()
  await w.get('input').setValue('  ')
  await w.get('form').trigger('submit')
  expect(patch).not.toHaveBeenCalled()
  const cancel = w.findAll('button').find(b => b.text() === '取消编辑')!
  await cancel.trigger('click')
  expect(w.find('form').exists()).toBe(false)
  expect(w.emitted('editingChange')).toEqual([[true], [false]])
})

it('submits only changed fields with original values and prevents double save', async () => {
  const w = await open()
  await w.get('input').setValue('  新标题  ')
  await w.get('select').setValue('2')
  const updated = { ...ticket, title: '新标题', category_id: 2 }
  let finish!: (value: { data: TicketRead }) => void
  patch.mockReturnValue(new Promise(resolve => { finish = resolve }))
  await w.get('form').trigger('submit')
  expect(w.get('button[type=submit]').attributes('disabled')).toBeDefined()
  await w.get('form').trigger('submit')
  finish({ data: updated })
  await flushPromises()
  expect(patch).toHaveBeenCalledExactlyOnceWith('/tickets/7', {
    title: '新标题', category_id: 2, expected: { title: '原标题', category_id: 1 },
  })
  expect(w.emitted('updated')).toEqual([[updated]])
  expect(w.text()).toContain('已保存')
  expect(w.find('form').exists()).toBe(false)
})

it('admin has no manual priority input but user can edit priority', async () => {
  const admin = await open(false)
  expect(admin.findAll('select')).toHaveLength(1)
  expect(admin.text()).toContain('专用调级操作')
  const user = await open()
  expect(user.findAll('select')).toHaveLength(2)
  await user.findAll('select')[1]!.setValue('HIGH')
  patch.mockResolvedValue({ data: { ...ticket, priority: 'HIGH' } })
  await user.get('form').trigger('submit')
  await flushPromises()
  expect(patch).toHaveBeenCalledWith('/tickets/7', { priority: 'HIGH', expected: { priority: 'NORMAL' } })
})

it('conflict preserves draft and only explicit refresh discards it', async () => {
  const w = await open()
  await w.get('input').setValue('本地草稿')
  patch.mockRejectedValueOnce({ response: { status: 409 } })
  await w.get('form').trigger('submit')
  await flushPromises()
  expect((w.get('input').element as HTMLInputElement).value).toBe('本地草稿')
  expect(w.text()).toContain('草稿尚未保存')
  expect(w.get('button[type=submit]').attributes('disabled')).toBeDefined()
  await w.findAll('button').find(b => b.text() === '放弃草稿并刷新')!.trigger('click')
  await flushPromises()
  expect((w.get('input').element as HTMLInputElement).value).toBe('最新标题')
  expect(w.get('button[type=submit]').attributes('disabled')).toBeDefined()
})

it('network failure keeps the snapshot for idempotent retry', async () => {
  const w = await open()
  await w.get('textarea').setValue('修改后描述')
  patch.mockRejectedValueOnce(Error('temporary'))
  await w.get('form').trigger('submit')
  await flushPromises()
  expect((w.get('textarea').element as HTMLTextAreaElement).value).toBe('修改后描述')
  expect(w.get('button[type=submit]').attributes('disabled')).toBeUndefined()
  patch.mockResolvedValueOnce({ data: { ...ticket, description: '修改后描述' } })
  await w.get('form').trigger('submit')
  await flushPromises()
  expect(patch.mock.calls[1]).toEqual(patch.mock.calls[0])
})

it('category failure still permits editing text without changing category', async () => {
  get.mockRejectedValueOnce(Error('category unavailable'))
  const w = await open()
  expect(w.get('select').attributes('disabled')).toBeDefined()
  await w.get('input').setValue('改标题')
  patch.mockResolvedValueOnce({ data: { ...ticket, title: '改标题' } })
  await w.get('form').trigger('submit')
  await flushPromises()
  expect(patch).toHaveBeenCalledWith('/tickets/7', { title: '改标题', expected: { title: '原标题' } })
})
