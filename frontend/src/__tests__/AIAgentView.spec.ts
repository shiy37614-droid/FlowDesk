import { beforeEach, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { readConversations, memoryKey } from '../stores/agentMemory'
import { setAccessToken } from '../api/http'
import AIAgentView from '../views/AIAgentView.vue'
import { confirmChange, getCandidates, previewChange, searchAgent } from '../api/aiAgent'

vi.mock('../stores/auth', () => ({ useAuthStore: () => ({ user: { id: 1 } }) }))
vi.mock('vue-router', () => ({ useRoute: () => ({ query: {} }), useRouter: () => ({ replace: vi.fn() }) }))
vi.mock('../api/aiAgent', () => ({
  searchAgent: vi.fn(), getCandidates: vi.fn(), previewChange: vi.fn(), confirmChange: vi.fn()
}))

const item = { id: 10, number: 'FD-20261218-00010', status: 'OPEN', title: '登录失败',
  category: '账号', priority: 'HIGH', owner: null, next_statuses: [] }
const answer = { engine: '本地解析', criteria: '待分配', scope: 'tickets', total: 1, tickets: [item], articles: [] }

async function render() {
  const wrapper = mount(AIAgentView, { global: { stubs: { RouterLink: true } } })
  await flushPromises()
  return wrapper
}

beforeEach(() => {
  vi.resetAllMocks()
  sessionStorage.clear()
  vi.mocked(searchAgent).mockResolvedValue({ data: answer } as never)
  vi.mocked(getCandidates).mockResolvedValue({ data: [
    { id: 5, name: '小陈', username: 'chen', active: 1, similar: 3 },
    { id: 6, name: '小林', username: 'lin', active: 2, similar: 1 }
  ] } as never)
  vi.mocked(previewChange).mockResolvedValue({ data: {
    change: { ticket_id: 10, assignee_id: 5 }, number: item.number, label: '分配给小陈', signature: 'demo'
  } } as never)
})

it('queries locally and permits cancellation without side effects', async () => {
  const w = await render()
  expect(searchAgent).toHaveBeenCalledWith('待分配工单', false)
  expect(w.text()).toContain('小陈')
  await w.get('.wide').trigger('click')
  await flushPromises()
  expect(previewChange).toHaveBeenCalledWith({ ticket_id: 10, assignee_id: 5 })
  expect(w.text()).toContain('确认执行')
  await w.get('.detail .plain').trigger('click')
  expect(w.text()).not.toContain('确认执行')
  expect(confirmChange).not.toHaveBeenCalled()
})

it('requires explicit confirmation then refreshes the ticket without a model call', async () => {
  const w = await render()
  await w.get('.wide').trigger('click')
  await flushPromises()
  vi.mocked(confirmChange).mockResolvedValue({ data: { id: 10, number: item.number, label: '分配给小陈' } } as never)
  vi.mocked(searchAgent).mockResolvedValueOnce({ data: { ...answer,
    tickets: [{ ...item, status: 'ASSIGNED', owner: '小陈', next_statuses: ['IN_PROGRESS'] }] } } as never)
  const button = w.get('.detail button.primary')
  await Promise.all([button.trigger('click'), button.trigger('click')])
  await flushPromises()
  expect(confirmChange).toHaveBeenCalledTimes(1)
  expect(searchAgent).toHaveBeenLastCalledWith('#10', false)
  expect(w.text()).toContain('预览开始处理')
  expect(w.text()).toContain('已更新')
})

it('discards stale previews on conflict', async () => {
  const w = await render()
  await w.get('.wide').trigger('click')
  await flushPromises()
  vi.mocked(confirmChange).mockRejectedValue(new Error('工单已更新'))
  await w.get('.detail button.primary').trigger('click')
  await flushPromises()
  expect(w.get('[role=alert]').text()).toContain('工单已更新')
  expect(w.text()).not.toContain('确认执行')
})

it('sends only an explicitly selected question to the model and renders articles as text', async () => {
  const w = await render()
  vi.mocked(searchAgent).mockResolvedValueOnce({ data: { ...answer, scope: 'knowledge', tickets: [],
    articles: [{ id: 1, title: 'VPN 帮助', content: '<img src=x>', category: '网络', summary: '步骤' }] } } as never)
  await w.get('input[type=checkbox]').setValue(true)
  await w.get('.ask input').setValue('知识库 VPN')
  await w.get('form').trigger('submit')
  await flushPromises()
  expect(searchAgent).toHaveBeenLastCalledWith('知识库 VPN', true)
  expect(w.get('details').text()).toContain('VPN 帮助')
  expect(w.find('img').exists()).toBe(false)
  expect((w.get('input[type=checkbox]').element as HTMLInputElement).checked).toBe(false)
})

const context = {
  filters: { scope: 'tickets', status: 'OPEN', keyword: '', priority: null, period: null },
  ids: [10], focus: 10, single: false, target_ids: [], target_numbers: [], category_id: null
}
const local = { ...answer, answer: '本地查询结果', context }
async function ask(w: Awaited<ReturnType<typeof render>>, question: string, model = false) {
  if (model) await w.get('input[type=checkbox]').setValue(true)
  await w.get('.ask input').setValue(question)
  await w.get('form').trigger('submit')
  await flushPromises()
}

it('restores filters locally after a reload without persisting a preview or a full ticket', async () => {
  vi.mocked(searchAgent).mockResolvedValue({ data: local } as never)
  const w = await render()
  await ask(w, '只看高优先级的')
  expect(searchAgent).toHaveBeenLastCalledWith('只看高优先级的', false, { context, history: [], resume: false })
  await w.get('.wide').trigger('click')
  await flushPromises()
  expect(w.text()).toContain('确认执行')
  expect(sessionStorage.getItem(memoryKey)).not.toMatch(/demo|登录失败/)
  w.unmount()
  const restored = await render()
  expect(searchAgent).toHaveBeenLastCalledWith('恢复会话', false, { context, history: [], resume: true })
  expect(restored.findAll('.turn')).toHaveLength(2)
  expect(restored.text()).not.toContain('确认执行')
  expect(readConversations(2)).toEqual([])
  setAccessToken(null)
  expect(sessionStorage.getItem(memoryKey)).toBeNull()
})

it('limits model history to the last three shared questions and model answers', async () => {
  vi.mocked(searchAgent).mockResolvedValue({ data: local } as never)
  const w = await render()
  for (const i of [1, 2, 3, 4]) {
    vi.mocked(searchAgent).mockResolvedValueOnce({ data: {
      ...local, scope: 'advice', tickets: [], receipt: { record_id: i, total_tokens: 32 }, answer: '建议' + i
    } } as never)
    await ask(w, '排障问题' + i, true)
  }
  await ask(w, '内部工单问题')
  expect(searchAgent).toHaveBeenLastCalledWith('内部工单问题', false, { context, history: [], resume: false })
  await ask(w, '下一步呢', true)
  expect(searchAgent).toHaveBeenLastCalledWith('下一步呢', true, { context, resume: false,
    history: [2, 3, 4].map(i => ({ question: '排障问题' + i, advice: '建议' + i })) })
  await w.get('.conversation-tools .plain').trigger('click')
  await ask(w, '新话题', true)
  expect(searchAgent).toHaveBeenLastCalledWith('新话题', true)
  expect(w.get('.transcript').text()).not.toContain('内部工单问题')
  await w.get('.conversation-tools select').setValue('1')
  await flushPromises()
  expect(w.get('.transcript').text()).toContain('内部工单问题')
})

it('keeps only twenty turns per chat and clears a deleted chat', async () => {
  vi.mocked(searchAgent).mockResolvedValue({ data: local } as never)
  const w = await render()
  for (let i = 1; i <= 21; i++) await ask(w, '查询' + i)
  expect(readConversations(1)[0]?.turns).toHaveLength(20)
  expect(w.get('.question').text()).toBe('查询2')
  await w.get('.conversation-tools .remove').trigger('click')
  await w.get('.warn .remove').trigger('click')
  expect(readConversations(1)).toEqual([])
  expect(w.find('.transcript').exists()).toBe(false)
})
