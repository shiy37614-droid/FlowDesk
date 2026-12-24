import { describe, it, expect } from 'vitest'
import { mount } from '@vue/test-utils'
import { createMemoryHistory, createRouter } from 'vue-router'
import App from '../App.vue'

describe('App', () => {
  it('wraps protected routes in the workspace only after leaving the guest page', async () => {
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: '/login', component: { template: '<p>登录</p>' } },
        { path: '/ai-management', component: { template: '<p>AI 管理</p>' }, meta: { requiresAuth: true } }
      ]
    })
    await router.push('/login')
    const wrapper = mount(App, { global: {
      plugins: [router], stubs: { AppLayout: { template: '<main><slot /></main>' } }
    } })
    expect(wrapper.text()).toContain('登录')
    expect(wrapper.find('main').exists()).toBe(false)
    await router.push('/ai-management')
    expect(wrapper.get('main').text()).toContain('AI 管理')
    wrapper.unmount()
  })
})
