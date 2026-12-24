<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useAuthStore } from '../stores/auth'
import { updateMyEmail } from '../api/user'
import {
  getEmailStatus,
  retryFailedEmails,
  sendTestEmail,
  type EmailStatusResponse,
} from '../api/notifications'

const authStore = useAuthStore()
const email = ref(authStore.user?.email ?? '')
const testRecipient = ref(authStore.user?.email ?? '')
const status = ref<EmailStatusResponse | null>(null)
const loading = ref(false)
const saving = ref(false)
const testing = ref(false)
const retrying = ref(false)
const errorMessage = ref('')
const successMessage = ref('')
const isAdmin = computed(() => authStore.user?.role_code === 'ADMIN')

async function loadStatus() {
  if (!isAdmin.value) return
  loading.value = true
  try {
    const response = await getEmailStatus()
    status.value = response.data
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '邮件状态加载失败，请重试。'
  } finally {
    loading.value = false
  }
}

async function saveEmail() {
  saving.value = true
  errorMessage.value = ''
  successMessage.value = ''
  try {
    await updateMyEmail({ email: email.value.trim() || null })
    await authStore.fetchCurrentUser()
    email.value = authStore.user?.email ?? ''
    if (!testRecipient.value.trim()) testRecipient.value = email.value
    successMessage.value = email.value
      ? '通知邮箱已保存。之后新产生的 SLA 通知会进入邮件队列。'
      : '通知邮箱已清除。该账号将不再接收新的邮件通知。'
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '邮箱保存失败'
  } finally {
    saving.value = false
  }
}

async function testEmail() {
  const recipient = testRecipient.value.trim()
  if (!recipient) {
    errorMessage.value = '请填写测试收件邮箱'
    return
  }
  testing.value = true
  errorMessage.value = ''
  successMessage.value = ''
  try {
    await sendTestEmail(recipient)
    successMessage.value = `测试邮件已提交，收件地址：${recipient}`
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '测试邮件发送失败'
  } finally {
    testing.value = false
  }
}

async function retryEmails() {
  retrying.value = true
  errorMessage.value = ''
  successMessage.value = ''
  try {
    const response = await retryFailedEmails()
    successMessage.value = `已重新提交 ${response.data.requeued_count} 封失败邮件。`
    await loadStatus()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '重新排队失败'
  } finally {
    retrying.value = false
  }
}

onMounted(() => {
  void loadStatus()
})
</script>

<template>
  <section class="email-settings-page">
    <header class="page-heading">
      <div>
        <p class="eyebrow">FLOWDESK WORKSPACE</p>
        <h1>邮件通知设置</h1>
        <p class="subtitle">管理通知邮箱与邮件投递状态。</p>
      </div>
      <button v-if="isAdmin" class="secondary-button" type="button" :disabled="loading" @click="loadStatus">
        重新加载
      </button>
    </header>

    <p v-if="errorMessage" class="message error">{{ errorMessage }}</p>
    <p v-if="successMessage" class="message success">{{ successMessage }}</p>

    <section class="settings-card">
      <div class="card-heading">
        <h2>通知邮箱</h2>
      </div>
      <form class="email-form" @submit.prevent="saveEmail">
        <label for="account-email">邮箱地址</label>
        <input
          id="account-email"
          v-model="email"
          type="email"
          maxlength="254"
          placeholder="name@example.com"
        />
        <div class="form-actions">
          <button class="primary-button" type="submit" :disabled="saving">
            {{ saving ? '保存中…' : '保存邮箱' }}
          </button>
        </div>
      </form>
    </section>

    <section v-if="isAdmin" class="settings-card">
      <div class="card-heading">
        <div>
          <h2>邮件服务状态</h2>
        </div>
        <span class="state-pill" :class="status?.configured ? 'state-ok' : 'state-off'">
          {{ status?.configured ? '已配置' : '未配置' }}
        </span>
      </div>

      <div v-if="loading" class="muted">正在读取邮件状态…</div>
      <template v-else-if="status">
        <div class="status-grid">
          <div><span>服务状态</span><strong>{{ status.enabled ? '已启用' : '已关闭' }}</strong></div>
          <div><span>发件地址</span><strong>{{ status.sender || '未设置' }}</strong></div>
          <div><span>待发送</span><strong>{{ status.pending_count }}</strong></div>
          <div><span>已发送</span><strong>{{ status.sent_count }}</strong></div>
          <div><span>发送失败</span><strong>{{ status.failed_count }}</strong></div>
        </div>

        <div class="test-form">
          <label for="test-recipient">测试收件邮箱</label>
          <div class="test-row">
            <input id="test-recipient" v-model="testRecipient" type="email" maxlength="254" placeholder="admin@example.com" />
            <button class="primary-button" type="button" :disabled="testing || !status.configured" @click="testEmail">
              {{ testing ? '发送中…' : '发送测试邮件' }}
            </button>
          </div>
        </div>

        <div v-if="status.failed_count > 0" class="form-actions">
          <button class="secondary-button" type="button" :disabled="retrying" @click="retryEmails">
            {{ retrying ? '处理中…' : `重试失败邮件（${status.failed_count}）` }}
          </button>
        </div>
      </template>
    </section>

  </section>
</template>

<style scoped>
.email-settings-page { display: flex; flex-direction: column; gap: 20px; color: #172033; }
.page-heading { display: flex; align-items: flex-end; justify-content: space-between; gap: 18px; }
.eyebrow { margin: 0 0 8px; color: #64748b; font-size: 11px; font-weight: 700; letter-spacing: .12em; }
h1 { margin: 0; font-size: 28px; }
.subtitle, .help-text, .muted { color: #7890b5; font-size: 13px; }
.subtitle { margin: 7px 0 0; }
.settings-card { padding: 22px; border: 1px solid #dce5f1; border-radius: 14px; background: white; }
.card-heading { display: flex; align-items: center; justify-content: space-between; gap: 16px; margin-bottom: 18px; }
h2 { margin: 0; font-size: 17px; }
.email-form, .test-form { display: flex; flex-direction: column; gap: 9px; }
label { color: #334155; font-size: 13px; font-weight: 600; }
input { width: 100%; box-sizing: border-box; padding: 11px 12px; border: 1px solid #d5dfec; border-radius: 8px; color: #172033; font: inherit; }
input:focus { outline: none; border-color: #2563eb; }
.help-text { margin: 0; line-height: 1.6; }
.form-actions { display: flex; justify-content: flex-end; margin-top: 10px; }
.primary-button, .secondary-button { border-radius: 8px; padding: 10px 15px; cursor: pointer; font-size: 13px; }
.primary-button { border: 1px solid #2563eb; background: #2563eb; color: white; }
.secondary-button { border: 1px solid #dbe4f0; background: white; color: #1d4ed8; }
button:disabled { opacity: .5; cursor: not-allowed; }
.state-pill { padding: 6px 10px; border-radius: 999px; font-size: 12px; }
.state-ok { background: #ecfdf5; color: #047857; }
.state-off { background: #fff7ed; color: #c2410c; }
.status-grid { display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 10px; margin-bottom: 22px; }
.status-grid > div { display: flex; flex-direction: column; gap: 7px; padding: 13px; border-radius: 9px; background: #f8fafc; }
.status-grid span { color: #7890b5; font-size: 12px; }
.status-grid strong { color: #172033; font-size: 17px; overflow-wrap: anywhere; }
.test-form { border-top: 1px solid #edf1f7; padding-top: 18px; }
.test-row { display: flex; gap: 10px; }
.test-row input { flex: 1; min-width: 0; }
.note-card ul { margin: 14px 0 0; padding-left: 20px; color: #526987; font-size: 13px; line-height: 1.9; }
.message { margin: 0; border-radius: 8px; padding: 11px 14px; font-size: 13px; }
.error { border: 1px solid #fecaca; background: #fff7f7; color: #dc2626; }
.success { border: 1px solid #bbf7d0; background: #f0fdf4; color: #15803d; }
@media (max-width: 760px) { .page-heading { align-items: flex-start; flex-direction: column; } .status-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); } .test-row { flex-direction: column; } }
</style>
