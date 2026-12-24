<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '../stores/auth'
import {
  getNotifications,
  markAllNotificationsRead,
  markNotificationRead,
  runSLAMonitor,
  type NotificationRead,
} from '../api/notifications'

const router = useRouter()
const authStore = useAuthStore()

const items = ref<NotificationRead[]>([])
const loading = ref(false)
const errorMessage = ref('')
const page = ref(1)
const pageSize = 20
const total = ref(0)
const totalPages = ref(0)
const unreadCount = ref(0)
const actionLoading = ref(false)
const scanMessage = ref('')

const isAdmin = computed(() => authStore.user?.role_code === 'ADMIN')

function formatDate(value: string) {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return date.toLocaleString('zh-CN', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  })
}

function notificationTone(item: NotificationRead) {
  if (item.notification_type.endsWith('BREACHED')) return 'danger'
  if (item.notification_type === 'TICKET_URGED' || item.notification_type.endsWith('WARNING')) return 'warning'
  return 'info'
}

async function loadNotifications() {
  loading.value = true
  errorMessage.value = ''
  try {
    const response = await getNotifications(page.value, pageSize)
    items.value = response.data.items
    total.value = response.data.total
    totalPages.value = response.data.total_pages
    unreadCount.value = response.data.unread_count
  } catch (error) {
    errorMessage.value = error instanceof Error
      ? error.message
      : '通知加载失败，请重试'
  } finally {
    loading.value = false
  }
}

async function openNotification(item: NotificationRead) {
  if (!item.is_read) {
    try {
      await markNotificationRead(item.id)
      item.is_read = true
      item.read_at = new Date().toISOString()
      unreadCount.value = Math.max(0, unreadCount.value - 1)
      window.dispatchEvent(new Event('flowdesk-notifications-updated'))
    } catch (error) {
      errorMessage.value = error instanceof Error
        ? error.message
        : '标记已读失败'
      return
    }
  }

  if (item.link_url) {
    await router.push(item.link_url)
  }
}

async function markAllRead() {
  if (unreadCount.value === 0 || actionLoading.value) return
  actionLoading.value = true
  errorMessage.value = ''
  try {
    await markAllNotificationsRead()
    await loadNotifications()
    window.dispatchEvent(new Event('flowdesk-notifications-updated'))
  } catch (error) {
    errorMessage.value = error instanceof Error
      ? error.message
      : '批量标记已读失败'
  } finally {
    actionLoading.value = false
  }
}

async function scanSLA() {
  if (actionLoading.value) return
  actionLoading.value = true
  scanMessage.value = ''
  errorMessage.value = ''
  try {
    const response = await runSLAMonitor()
    const result = response.data
    scanMessage.value = `扫描完成：检查 ${result.evaluated_tickets} 张工单，发现 ${result.candidate_events} 个预警事件，新增 ${result.created_notifications} 条站内通知，邮件队列新增 ${result.emails_queued} 条。`
    page.value = 1
    await loadNotifications()
    window.dispatchEvent(new Event('flowdesk-notifications-updated'))
  } catch (error) {
    errorMessage.value = error instanceof Error
      ? error.message
      : 'SLA 扫描失败，请检查后端日志'
  } finally {
    actionLoading.value = false
  }
}

async function changePage(nextPage: number) {
  if (nextPage < 1 || nextPage > totalPages.value) return
  page.value = nextPage
  await loadNotifications()
}

onMounted(loadNotifications)
</script>

<template>
  <section class="notifications-page">
    <header class="page-heading">
      <div>
        <p class="eyebrow">FLOWDESK WORKSPACE</p>
        <h1>消息通知</h1>
        <p class="subtitle">查看 SLA 预警和工单相关通知。</p>
      </div>
      <div class="heading-actions">
        <span class="unread-pill">{{ unreadCount }} 条未读</span>
        <button
          v-if="isAdmin"
          class="secondary-button"
          type="button"
          :disabled="actionLoading"
          @click="scanSLA"
        >
          {{ actionLoading ? '处理中…' : '立即扫描 SLA' }}
        </button>
        <button
          class="primary-button"
          type="button"
          :disabled="unreadCount === 0 || actionLoading"
          @click="markAllRead"
        >
          全部标记已读
        </button>
      </div>
    </header>

    <p v-if="scanMessage" class="success-message">{{ scanMessage }}</p>
    <p v-if="errorMessage" class="error-message">{{ errorMessage }}</p>

    <div class="notification-card">
      <div class="card-heading">
        <div>
          <h2>全部通知</h2>
          <p>共 {{ total }} 条，最新通知显示在前面。</p>
        </div>
        <button class="text-button" type="button" :disabled="loading" @click="loadNotifications">
          重新加载
        </button>
      </div>

      <div v-if="loading" class="empty-state">正在加载通知…</div>
      <div v-else-if="items.length === 0" class="empty-state">
        <span class="empty-icon">♧</span>
        <strong>暂时没有通知</strong>
        <span>启用 SLA 策略并运行扫描后，相关预警会显示在这里。</span>
      </div>

      <div v-else class="notification-list">
        <article
          v-for="item in items"
          :key="item.id"
          class="notification-item"
          :class="[{ unread: !item.is_read }, `tone-${notificationTone(item)}`]"
        >
          <span class="status-dot" :class="`dot-${notificationTone(item)}`"></span>
          <div class="notification-content">
            <div class="notification-title-row">
              <h3>{{ item.title }}</h3>
              <span v-if="!item.is_read" class="new-label">未读</span>
            </div>
            <p>{{ item.message }}</p>
            <time>{{ formatDate(item.created_at) }}</time>
          </div>
          <button
            v-if="item.link_url"
            class="open-button"
            type="button"
            @click="openNotification(item)"
          >
            查看工单
          </button>
          <button
            v-else-if="!item.is_read"
            class="text-button"
            type="button"
            @click="openNotification(item)"
          >
            标记已读
          </button>
        </article>
      </div>

      <footer v-if="totalPages > 1" class="pagination">
        <span>第 {{ page }} / {{ totalPages }} 页</span>
        <div>
          <button type="button" :disabled="page <= 1 || loading" @click="changePage(page - 1)">上一页</button>
          <button type="button" :disabled="page >= totalPages || loading" @click="changePage(page + 1)">下一页</button>
        </div>
      </footer>
    </div>
  </section>
</template>

<style scoped>
.notifications-page { display: flex; flex-direction: column; gap: 22px; color: #172033; }
.page-heading { display: flex; justify-content: space-between; align-items: flex-end; gap: 20px; }
.eyebrow { margin: 0 0 8px; color: #64748b; font-size: 11px; letter-spacing: .12em; font-weight: 700; }
h1 { margin: 0; font-size: 28px; }
.subtitle, .card-heading p { margin: 7px 0 0; color: #7890b5; font-size: 13px; }
.heading-actions { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.unread-pill { border-radius: 999px; background: #eff6ff; color: #1d4ed8; padding: 8px 12px; font-size: 12px; }
.primary-button, .secondary-button, .open-button { border-radius: 8px; padding: 10px 14px; font-size: 13px; cursor: pointer; }
.primary-button { border: 1px solid #2563eb; color: white; background: #2563eb; }
.secondary-button, .open-button { border: 1px solid #dbe4f0; color: #1d4ed8; background: white; }
button:disabled { opacity: .5; cursor: not-allowed; }
.notification-card { border: 1px solid #dce5f1; border-radius: 14px; background: white; overflow: hidden; }
.card-heading { display: flex; align-items: center; justify-content: space-between; padding: 20px 22px; border-bottom: 1px solid #edf1f7; }
.card-heading h2 { margin: 0; font-size: 16px; }
.text-button { border: 0; background: transparent; color: #2563eb; cursor: pointer; font-size: 13px; }
.notification-list { display: flex; flex-direction: column; }
.notification-item { display: flex; align-items: flex-start; gap: 14px; padding: 19px 22px; border-bottom: 1px solid #edf1f7; }
.notification-item:last-child { border-bottom: 0; }
.notification-item.unread { background: #f8fbff; }
.status-dot { flex: 0 0 9px; width: 9px; height: 9px; margin-top: 6px; border-radius: 50%; }
.dot-danger { background: #ef4444; }
.dot-warning { background: #f59e0b; }
.dot-info { background: #3b82f6; }
.notification-content { flex: 1; min-width: 0; }
.notification-title-row { display: flex; align-items: center; gap: 9px; }
.notification-title-row h3 { margin: 0; font-size: 14px; }
.notification-content p { margin: 7px 0; color: #526987; font-size: 13px; line-height: 1.6; }
.notification-content time { color: #94a3b8; font-size: 11px; }
.new-label { border-radius: 4px; background: #dbeafe; color: #1d4ed8; padding: 2px 6px; font-size: 10px; }
.open-button { white-space: nowrap; }
.empty-state { min-height: 220px; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 9px; color: #8aa0bd; font-size: 13px; }
.empty-icon { font-size: 30px; color: #94a3b8; }
.pagination { display: flex; align-items: center; justify-content: space-between; padding: 16px 22px; border-top: 1px solid #edf1f7; color: #64748b; font-size: 12px; }
.pagination div { display: flex; gap: 8px; }
.pagination button { border: 1px solid #dbe4f0; border-radius: 6px; padding: 7px 11px; background: white; color: #334155; cursor: pointer; }
.error-message, .success-message { margin: 0; border-radius: 8px; padding: 11px 14px; font-size: 13px; }
.error-message { border: 1px solid #fecaca; background: #fff7f7; color: #dc2626; }
.success-message { border: 1px solid #bbf7d0; background: #f0fdf4; color: #15803d; }
@media (max-width: 760px) { .page-heading { align-items: flex-start; flex-direction: column; } .notification-item { padding: 16px; flex-wrap: wrap; } .open-button { margin-left: 23px; } }
</style>
