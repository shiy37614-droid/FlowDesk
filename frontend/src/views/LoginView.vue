
<script setup lang="ts">
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '../stores/auth'

// 获取路由实例
const router = useRouter()

// 获取 Pinia 认证 Store
const authStore = useAuthStore()

// 用户名
const username = ref('')

// 密码
const password = ref('')

// 登录状态
const loading = ref(false)

// 错误信息
const errorMessage = ref('')

// 登录方法
async function handleLogin() {

  // 清空之前的错误信息
  errorMessage.value = ''

  // 简单验证
  const normalizedUsername = username.value.trim().toLowerCase()

  if (!normalizedUsername || !password.value) {
    errorMessage.value = '请输入用户名和密码'
    return
  }

  loading.value = true

  try {

    // 调用 Pinia 的登录方法
    await authStore.login({
      username: normalizedUsername,
      password: password.value
    })

    // 登录成功，跳转首页
    await router.push('/')

  } catch (error) {

    errorMessage.value =
      error instanceof Error
        ? error.message
        : '登录失败，请稍后重试'

  } finally {

    loading.value = false

  }
}
</script>


<template>
  <main class="login-page">

    <div class="login-card">

      <h1>FlowDesk</h1>

      <p class="subtitle">
        工单管理系统
      </p>

      <h2>欢迎回来</h2>

      <p class="description">
        请登录你的账号以继续使用
      </p>

      <form @submit.prevent="handleLogin">

        <!-- 用户名 -->
        <div class="form-group">
          <label for="username">用户名</label>

          <input
            id="username"
            v-model="username"
            type="text"
            placeholder="请输入用户名"
            autocomplete="username"
            minlength="3"
            maxlength="50"
            required
          />
        </div>

        <!-- 密码 -->
        <div class="form-group">
          <label for="password">密码</label>

          <input
            id="password"
            v-model="password"
            type="password"
            placeholder="请输入密码"
            autocomplete="current-password"
            required
          />
        </div>

        <!-- 错误提示 -->
        <p v-if="errorMessage" class="error-message" role="alert">
          {{ errorMessage }}
        </p>

        <!-- 登录按钮 -->
        <button
          type="submit"
          :disabled="loading"
        >
          {{ loading ? '登录中...' : '登录' }}
        </button>

      </form>
      
        <p class="register-link">
            还没有账号？
            <RouterLink to="/register">立即注册</RouterLink>
        </p>

        <p class="footer-text">
            FlowDesk · 让工单管理更加简单
        </p>

    </div>

  </main>
</template>


<style scoped>
.login-page {
  min-height: 100vh;
  display: flex;
  justify-content: center;
  align-items: center;
  background: #f3f6fb;
  padding: 24px;
}

.login-card {
  width: 100%;
  max-width: 420px;
  padding: 40px;
  background: white;
  border-radius: 14px;
  box-shadow: 0 8px 30px rgba(0, 0, 0, 0.06);
}

h1 {
  color: #2563eb;
  font-size: 30px;
  margin-bottom: 6px;
}

.subtitle {
  color: #64748b;
  margin-bottom: 32px;
}

h2 {
  font-size: 23px;
  margin-bottom: 8px;
}

.description {
  color: #64748b;
  font-size: 14px;
  margin-bottom: 28px;
}

.form-group {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-bottom: 20px;
}

label {
  font-size: 14px;
  font-weight: 600;
  color: #334155;
}

input {
  padding: 12px;
  border: 1px solid #cbd5e1;
  border-radius: 7px;
  font-size: 14px;
  outline: none;
}

input:focus {
  border-color: #2563eb;
}

button {
  width: 100%;
  padding: 13px;
  background: #2563eb;
  color: white;
  border: none;
  border-radius: 7px;
  cursor: pointer;
  font-size: 15px;
  font-weight: 600;
}

button:hover:not(:disabled) {
  background: #1d4ed8;
}

button:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.error-message {
  color: #dc2626;
  background: #fef2f2;
  padding: 10px;
  border-radius: 6px;
  font-size: 13px;
  margin-bottom: 16px;
}

.footer-text {
  color: #94a3b8;
  font-size: 12px;
  text-align: center;
  margin-top: 28px;
}

.register-link {
  text-align: center;
  margin-top: 22px;
  font-size: 14px;
  color: #64748b;
}

.register-link a {
  color: #2563eb;
  text-decoration: none;
}

.register-link a:hover {
  text-decoration: underline;
}
</style>

