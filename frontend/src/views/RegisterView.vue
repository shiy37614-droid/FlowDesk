<script setup lang="ts">
import { reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '../stores/auth'

const router = useRouter()
const authStore = useAuthStore()

// 注册表单
const form = reactive({
  username: '',
  display_name: '',
  email: '',
  password: '',
  confirmPassword: ''
})

// 页面状态
const loading = ref(false)
const errorMessage = ref('')
const registered = ref(false)

// 提交注册
async function handleRegister() {
  errorMessage.value = ''

  // 规范化用户名和昵称
  const username = form.username.trim().toLowerCase()
  const displayName = form.display_name.trim()

  // 前端基础校验
  if (!/^[a-z0-9_]{3,50}$/.test(username)) {
    errorMessage.value = '用户名必须为3～50位小写字母、数字或下划线'
    return
  }

  if (!displayName || displayName.length > 100) {
    errorMessage.value = '昵称不能为空，且不能超过100个字符'
    return
  }

  if (!form.password) {
    errorMessage.value = '请输入密码'
    return
  }

  if (form.password !== form.confirmPassword) {
    errorMessage.value = '两次输入的密码不一致'
    return
  }

  loading.value = true

  try {
    // 调用 Pinia 注册 Action
    await authStore.register({
      username,
      display_name: displayName,
      email: form.email.trim() || undefined,
      password: form.password
    })

    // 注册成功
    registered.value = true

  } catch (error) {
    errorMessage.value =
      error instanceof Error
        ? error.message
        : '注册失败，请稍后重试'

  } finally {
    loading.value = false
  }
}

// 前往登录页面
function goToLogin() {
  router.push('/login')
}
</script>

<template>
  <main class="register-page">
    <div class="register-card">

      <h1>FlowDesk</h1>

      <p class="subtitle">工单管理系统</p>

      <h2>创建账号</h2>

      <p class="description">
        注册账号，开始使用 FlowDesk
      </p>

      <!-- 注册成功 -->
      <div v-if="registered" class="success-box">
        <h3>注册成功！</h3>

        <p>你的账号已经创建完成。</p>

        <button @click="goToLogin">
          前往登录
        </button>
      </div>

      <!-- 注册表单 -->
      <form v-else @submit.prevent="handleRegister">

        <div class="form-group">
          <label for="username">用户名</label>

          <input
            id="username"
            v-model="form.username"
            type="text"
            placeholder="请输入用户名"
            autocomplete="username"
            minlength="3"
            maxlength="50"
            required
          />
        </div>

        <div class="form-group">
          <label for="display_name">昵称</label>

          <input
            id="display_name"
            v-model="form.display_name"
            type="text"
            placeholder="请输入昵称"
            maxlength="100"
            required
          />
        </div>

        <div class="form-group">
          <label for="email">邮箱（可选）</label>
          <input
            id="email"
            v-model="form.email"
            type="email"
            placeholder="用于接收工单和 SLA 邮件通知"
            autocomplete="email"
            maxlength="254"
          />
        </div>

        <div class="form-group">
          <label for="password">密码</label>

          <input
            id="password"
            v-model="form.password"
            type="password"
            placeholder="请输入密码"
            autocomplete="new-password"
            required
          />
        </div>

        <div class="form-group">
          <label for="confirmPassword">确认密码</label>

          <input
            id="confirmPassword"
            v-model="form.confirmPassword"
            type="password"
            placeholder="请再次输入密码"
            autocomplete="new-password"
            required
          />
        </div>

        <p v-if="errorMessage" class="error-message" role="alert">
          {{ errorMessage }}
        </p>

        <button type="submit" :disabled="loading">
          {{ loading ? '注册中...' : '注册' }}
        </button>

      </form>

      <p v-if="!registered" class="footer-text">
        已有账号？
        <RouterLink to="/login">立即登录</RouterLink>
      </p>

    </div>
  </main>
</template>

<style scoped>
.register-page {
  min-height: 100vh;
  display: flex;
  justify-content: center;
  align-items: center;
  background: #f3f6fb;
  padding: 24px;
}

.register-card {
  width: 100%;
  max-width: 420px;
  padding: 36px;
  background: white;
  border-radius: 14px;
  box-shadow: 0 8px 30px rgba(0, 0, 0, 0.06);
}

h1 {
  color: #2563eb;
  font-size: 30px;
  margin-bottom: 6px;
}

.subtitle,
.description {
  color: #64748b;
}

.subtitle {
  margin-bottom: 28px;
}

h2 {
  margin-bottom: 8px;
}

.description {
  font-size: 14px;
  margin-bottom: 24px;
}

.form-group {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-bottom: 18px;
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
}

input:focus {
  outline: none;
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

.success-box {
  padding: 18px;
  background: #f0fdf4;
  border-radius: 8px;
  color: #166534;
}

.success-box button {
  margin-top: 18px;
}

.footer-text {
  margin-top: 24px;
  text-align: center;
  font-size: 13px;
  color: #64748b;
}

.footer-text a {
  color: #2563eb;
  text-decoration: none;
}
</style>
