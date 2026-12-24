import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, expect, it, vi } from 'vitest'
import TicketGuidancePanel from '../components/TicketGuidancePanel.vue'
import { adoptGuidance, getGuidance } from '../api/aiAssistant'
import type { TicketRead } from '../api/ticket'

vi.mock('../api/aiAssistant', () => ({ getGuidance: vi.fn(), adoptGuidance: vi.fn() }))

const ticket: TicketRead = { id: 8, ticket_no: 'FD-8', title: '网络', description: '紧急',
  priority: 'NORMAL', category_id: 1, status: 'OPEN', creator_id: 2, assignee_id: null,
  created_at: '', updated_at: '', deleted_at: null }
const proposal = { priority: 'HIGH', category_id: null, expires: 100, signature: 'demo' }
const result = {
  ticket_id: 8, current_priority: 'NORMAL', current_category_id: 1, status: 'OPEN',
  recommended_priority: 'HIGH', recommended_category_id: 1, proposal,
  current_category: '网络', engine: 'LOCAL_RULES', summary: '请核实', reply_draft: '请提供报错代码',
  suggested_steps: ['核对配置'], knowledge_articles: [], solution: '复测连接',
  cases: [{ id: 3, number: 'FD-3', title: '相似案例', excerpt: '<img src=x>', status: 'CLOSED' }]
}
function panel() {
  return mount(TicketGuidancePanel, { props: { ticket, comment: '', locked: false },
    global: { stubs: { RouterLink: true } } })
}
beforeEach(() => {
  vi.resetAllMocks()
  vi.mocked(getGuidance).mockResolvedValue({ data: result } as never)
})

it('analyses locally on mount and asks for consent before a single remote call', async () => {
  const w = panel()
  await flushPromises()
  expect(getGuidance).toHaveBeenCalledWith(8, false)
  expect(w.get('.excerpt').text()).toContain('<img src=x>')
  expect(w.find('img').exists()).toBe(false)
  await w.get('.model').trigger('click')
  expect(getGuidance).toHaveBeenCalledTimes(1)
  await w.get('.remote').trigger('click')
  await flushPromises()
  expect(getGuidance).toHaveBeenLastCalledWith(8, true)
  expect(w.find('.remote').exists()).toBe(false)
})

it('preserves edits on reanalysis, appends on request and guards the comment limit', async () => {
  const w = panel()
  await flushPromises()
  await w.get('textarea').setValue('手工修订')
  await w.get('header button').trigger('click')
  await flushPromises()
  expect((w.get('textarea').element as HTMLTextAreaElement).value).toBe('手工修订')
  await w.setProps({ comment: '原来的文字' })
  expect(w.get('.insert').text()).toContain('追加')
  await w.get('.insert').trigger('click')
  expect(w.emitted('insert')).toEqual([[8, '手工修订']])
  await w.setProps({ comment: 'a'.repeat(4999) })
  expect(w.get('.insert').attributes('disabled')).toBeDefined()
  expect(adoptGuidance).not.toHaveBeenCalled()
})

it('allows cancellation and ignores duplicate confirmations', async () => {
  const w = panel()
  await flushPromises()
  await w.get('.adopt').trigger('click')
  await w.get('.approval button').trigger('click')
  expect(adoptGuidance).not.toHaveBeenCalled()
  await w.get('.adopt').trigger('click')
  const updated = { ...ticket, priority: 'HIGH' }
  vi.mocked(adoptGuidance).mockResolvedValue({ data: updated } as never)
  const confirm = w.get('.confirm')
  await Promise.all([confirm.trigger('click'), confirm.trigger('click')])
  await flushPromises()
  expect(adoptGuidance).toHaveBeenCalledTimes(1)
  expect(adoptGuidance).toHaveBeenCalledWith(8, proposal)
  expect(w.emitted('updated')).toEqual([[updated]])
  expect(w.emitted('insert')).toBeUndefined()
})

it('discards a conflicting proposal and never emits a successful change', async () => {
  vi.mocked(getGuidance).mockResolvedValueOnce({ data: { ...result } } as never)
  const w = panel()
  await flushPromises()
  vi.mocked(adoptGuidance).mockRejectedValue(new Error('建议已失效'))
  await w.get('.adopt').trigger('click')
  await w.get('.confirm').trigger('click')
  await flushPromises()
  expect(w.get('[role=alert]').text()).toContain('失效')
  expect(w.find('.adopt').exists()).toBe(false)
  expect(w.emitted('updated')).toBeUndefined()
})

it('ignores delayed responses after navigation to a closed ticket', async () => {
  let resolve!: (r: never) => void
  vi.mocked(getGuidance).mockImplementationOnce(() => new Promise(r => { resolve = r }))
  const w = panel()
  vi.mocked(getGuidance).mockResolvedValueOnce({ data: { ...result, ticket_id: 9,
    summary: '已关闭工单', status: 'CLOSED', proposal: null, reply_draft: '' } } as never)
  await w.setProps({ ticket: { ...ticket, id: 9, status: 'CLOSED' } })
  await flushPromises()
  resolve({ data: result } as never)
  await flushPromises()
  expect(w.text()).toContain('已关闭工单')
  expect(w.find('textarea').exists()).toBe(false)
  expect(w.find('.adopt').exists()).toBe(false)
})
