import { describe, expect, it, vi } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import KnowledgeLookup from '../components/KnowledgeLookup.vue'
import { getArticle, getArticles } from '../api/knowledge'
import { AxiosHeaders, type AxiosResponse } from 'axios'

const response = <T>(data: T): AxiosResponse<T> => ({
  data, status: 200, statusText: 'OK', headers: {}, config: { headers: new AxiosHeaders() }
})

vi.mock('../api/knowledge', () => ({ getArticle: vi.fn(), getArticles: vi.fn() }))

describe('KnowledgeLookup', () => {
  it('searches published articles and reads content without form submission', async () => {
    const row = {
      id: 1, category_id: 2, category_name: '网络问题', title: 'WiFi 连接',
      summary: '排查网络', status: 'PUBLISHED' as const, created_at: '', updated_at: ''
    }
    vi.mocked(getArticles).mockResolvedValue(response({ items: [row], total: 1, page: 1, page_size: 5, total_pages: 1 }))
    vi.mocked(getArticle).mockResolvedValue(response({ ...row, content: '<script>示例</script>\n重启设备' }))
    const wrapper = mount(KnowledgeLookup, { props: { title: ' WiFi ', categoryId: 2 } })
    expect(wrapper.find('button').attributes('type')).toBe('button')
    await wrapper.find('button').trigger('click')
    await flushPromises()
    expect(getArticles).toHaveBeenCalledWith({ keyword: 'WiFi', category_id: 2, status: 'PUBLISHED', page_size: 5 })
    await wrapper.find('.lookup-result').trigger('click')
    await flushPromises()
    expect(wrapper.find('.lookup-body').text()).toContain('<script>示例</script>')
    expect(wrapper.find('script').exists()).toBe(false)
    await wrapper.setProps({ title: 'Other issue' })
    expect(wrapper.find('.lookup-result').exists()).toBe(false)
  })

  it('shows an empty state and allows category-only search', async () => {
    vi.mocked(getArticles).mockResolvedValue(response({ items: [], total: 0, page: 1, page_size: 5, total_pages: 0 }))
    const wrapper = mount(KnowledgeLookup, { props: { title: 'unmatched', categoryId: 1 } })
    await wrapper.find('button').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('暂无匹配文章')
    await wrapper.find('.lookup-link').trigger('click')
    await flushPromises()
    expect(getArticles).toHaveBeenLastCalledWith({ keyword: undefined, category_id: 1, status: 'PUBLISHED', page_size: 5 })
  })
})
