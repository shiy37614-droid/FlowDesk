
<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { getHealth, type HealthResponse } from '../api/health'

// 保存后端返回的数据
const health = ref<HealthResponse | null>(null)

// 请求状态
const loading = ref(false)

// 错误信息
const errorMessage = ref('')

// 检查后端连接
async function checkHealth() {
  loading.value = true
  errorMessage.value = ''
  health.value = null

  try {
    const response = await getHealth()

    // 获取后端返回的数据
    health.value = response.data

    console.log('后端响应：', response.data)

  } catch (error) {
    errorMessage.value =
      error instanceof Error ? error.message : '请求失败'

    console.error('请求失败：', error)

  } finally {
    loading.value = false
  }
}

// 组件挂载后自动执行健康检查
onMounted(checkHealth)
</script>

<template>
  <section>
    <h2>后端连接状态</h2>

    <button
      @click="checkHealth"
      :disabled="loading"
    >
      {{ loading ? '检查中...' : '重新检查' }}
    </button>

    <p v-if="loading">
      正在连接后端...
    </p>

    <pre v-else-if="health">{{ health }}</pre>

    <p v-else-if="errorMessage">
      连接失败：{{ errorMessage }}
    </p>
  </section>
</template>