import { mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import TicketAIAssistant from '../components/TicketAIAssistant.vue'
import { assistTicket, type TicketAssistResponse } from '../api/aiAssistant'

vi.mock('../api/aiAssistant', () => ({
  assistTicket: vi.fn()
}))

const sample: TicketAssistResponse = {
  engine: 'LOCAL_RULES',
  engine_message: '当前使用本地规则分析。',
  recommended_category_id: 1,
  recommended_category_name: '网络问题',
  category_confidence: 82,
  recommended_priority: 'HIGH',
  priority_reason: '识别到业务中断关键词。',
  summary: '办公网络中断',
  keywords: ['网络', 'VPN'],
  suggested_steps: ['检查网络连接', '收集错误日志'],
  knowledge_articles: [{
    id: 7,
    title: 'VPN 排查指南',
    summary: 'VPN 无法连接时的检查方法',
    category_name: '网络问题'
  }]
}

describe('TicketAIAssistant', () => {
  beforeEach(() => vi.clearAllMocks())

  it('requires a title and description before analysis', () => {
    const wrapper = mount(TicketAIAssistant, { props: { title: '网络问题', description: '' } })
    expect(wrapper.get('.ai-run-button').attributes('disabled')).toBeDefined()
  })

  it('shows recommendations and emits them only after user confirmation', async () => {
    vi.mocked(assistTicket).mockResolvedValue({ data: sample } as never)
    const wrapper = mount(TicketAIAssistant, {
      props: { title: 'VPN 网络连接中断', description: '办公网络业务中断' }
    })

    await wrapper.get('.ai-run-button').trigger('click')
    await vi.waitFor(() => expect(wrapper.text()).toContain('网络问题'))
    expect(assistTicket).toHaveBeenCalledWith({
      title: 'VPN 网络连接中断', description: '办公网络业务中断', current_category_id: undefined
    })
    expect(wrapper.text()).toContain('VPN 排查指南')
    expect(wrapper.emitted('apply')).toBeUndefined()

    await wrapper.get('.apply-button').trigger('click')
    expect(wrapper.emitted('apply')?.[0]).toEqual([{ categoryId: 1, priority: 'HIGH' }])
  })

  it('clears old analysis when the ticket text changes', async () => {
    vi.mocked(assistTicket).mockResolvedValue({ data: sample } as never)
    const wrapper = mount(TicketAIAssistant, {
      props: { title: 'VPN 网络连接中断', description: '办公网络业务中断' }
    })
    await wrapper.get('.ai-run-button').trigger('click')
    await vi.waitFor(() => expect(wrapper.text()).toContain('网络问题'))
    await wrapper.setProps({ title: '账号问题', description: '无法登录系统' })
    expect(wrapper.text()).not.toContain('网络问题')
  })
})

it('displays a receipt after a committed remote analysis', async () => {
  vi.mocked(assistTicket).mockResolvedValue({ data: {
    ...sample, engine: 'REMOTE_AI', usage_receipt: { record_id: 42, total_tokens: 150 }
  } } as never)
  const wrapper = mount(TicketAIAssistant, { props: { title: '网络问题', description: 'VPN 中断' } })
  await wrapper.get('.ai-run-button').trigger('click')
  await vi.waitFor(() => expect(wrapper.get('.usage-receipt').text()).toContain('#42'))
  expect(wrapper.text()).toContain('150 Token')
})
