
import { defineConfig, mergeConfig } from 'vitest/config'
import viteConfig from './vite.config.ts'

export default mergeConfig(
  viteConfig,
  defineConfig({
    test: {
      // 使用浏览器模拟环境，适合 Vue 组件测试
      environment: 'jsdom',

      // 每个测试前清理 Mock 调用记录
      clearMocks: true,

      // 每个测试后恢复 Spy
      restoreMocks: true,
    },
  }),
)
