<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import {
  exportAuditLogs,
  getAuditLogs,
  type AuditLog,
  type AuditLogFilters
} from '../api/auditLogs'

const rows = ref<AuditLog[]>([])
const loading = ref(false)
const exporting = ref(false)
const errorMessage = ref('')
const page = ref(1)
const pageSize = 20
const total = ref(0)
const totalPages = computed(() => Math.max(1, Math.ceil(total.value / pageSize)))

const keyword = ref('')
const action = ref('')
const resourceType = ref('')
const actorUserId = ref('')
const startDate = ref('')
const endDate = ref('')

const actionOptions = [
  { value: "automation.routed", label: "智能分流" },
  { value: 'knowledge.generated', label: '生成知识预览' },
  { value: 'knowledge.submitted', label: '提交工单知识草稿' },
  { value: 'knowledge.reviewed', label: '审核工单知识文章' },
  { value: 'knowledge.created', label: '创建知识库文章' },
  { value: 'knowledge.updated', label: '更新知识库文章' },
  { value: 'auth.login_succeeded', label: '登录成功' },
  { value: 'auth.login_failed', label: '登录失败' },
  { value: 'user.registered', label: '用户注册' },
  { value: 'user.admin_created', label: '管理员创建用户' },
  { value: 'user.admin_updated', label: '管理员修改用户' },
  { value: 'user.account_enabled', label: '启用账号' },
  { value: 'user.account_disabled', label: '禁用账号' },
  { value: 'user.password_reset', label: '重置密码' },
  { value: 'user.notification_email_updated', label: '修改通知邮箱' },
  { value: 'agent.assigned', label: 'AI 助手分配工单' },
  { value: 'agent.status_changed', label: 'AI 助手变更状态' },
  { value: 'agent.triaged', label: '采纳 AI 工单建议' },
  { value: 'ticket.exported', label: '导出筛选工单' },
  { value: 'ticket.created', label: '创建工单' },
  { value: 'ticket.updated', label: '修改工单' },
  { value: 'ticket.priority_changed', label: '调整工单优先级' },
  { value: 'ticket.staff_note', label: '新增内部备注' },
  { value: 'ticket.urged', label: '催办工单' },
  { value: 'ticket.reassigned', label: '转派工单' },
  { value: 'ticket.deleted', label: '逻辑删除工单' },
  { value: 'ticket.assigned', label: '分配工单' },
  { value: 'ticket.status_changed', label: '工单状态变化' },
  { value: 'ticket.comment_added', label: '新增工单评论' },
  { value: 'attachment.uploaded', label: '上传附件' },
  { value: 'attachment.deleted', label: '删除附件' },
  { value: 'sla.policy_updated', label: '修改 SLA 策略' },
  { value: 'sla.scan_triggered', label: '手动 SLA 扫描' },
  { value: 'email.test_sent', label: '发送测试邮件' },
  { value: 'email.test_failed', label: '测试邮件发送失败' },
  { value: 'email.failed_requeued', label: '邮件失败任务重新排队' }
]

const resourceOptions = [
  { value: 'knowledge_article', label: '知识库文章' },
  { value: 'auth', label: '身份认证' },
  { value: 'user', label: '用户' },
  { value: 'ticket', label: '工单' },
  { value: 'attachment', label: '附件' },
  { value: 'sla_policy', label: 'SLA 策略' },
  { value: 'sla_monitor', label: 'SLA 监控' },
  { value: 'email', label: '邮件' },
  { value: 'email_outbox', label: '邮件队列' }
]

const roleLabel = (role: string | null) => {
  if (role === 'ADMIN') return '管理员'
  if (role === 'AGENT') return 'Agent'
  if (role === 'USER') return '普通用户'
  return '未知'
}

const actionLabel = (value: string) =>
  actionOptions.find(item => item.value === value)?.label ?? value

const resourceLabel = (value: string) =>
  resourceOptions.find(item => item.value === value)?.label ?? value

function formatDate(value: string) {
  const date = new Date(value.endsWith('Z') ? value : `${value}Z`)
  if (Number.isNaN(date.getTime())) return value
  return date.toLocaleString('zh-CN', {
    year: 'numeric', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit', second: '2-digit',
    hour12: false, timeZone: 'UTC'
  })
}

function buildFilters(includePagination = true): AuditLogFilters {
  const filters: AuditLogFilters = {}
  if (includePagination) {
    filters.page = page.value
    filters.page_size = pageSize
  }
  if (keyword.value.trim()) filters.keyword = keyword.value.trim()
  if (action.value) filters.action = action.value
  if (resourceType.value) filters.resource_type = resourceType.value
  if (actorUserId.value.trim()) filters.actor_user_id = Number(actorUserId.value)
  if (startDate.value) filters.start_at = `${startDate.value}T00:00:00`
  if (endDate.value) filters.end_at = `${endDate.value}T23:59:59`
  return filters
}

async function loadLogs(resetPage = false) {
  if (resetPage) page.value = 1
  loading.value = true
  errorMessage.value = ''
  try {
    const response = await getAuditLogs(buildFilters())
    rows.value = response.data.items
    total.value = response.data.total
  } catch (error) {
    console.error('加载审计日志失败：', error)
    errorMessage.value = '审计记录加载失败，请重试。'
  } finally {
    loading.value = false
  }
}

async function downloadCsv() {
  exporting.value = true
  errorMessage.value = ''
  try {
    const response = await exportAuditLogs(buildFilters(false))
    const url = URL.createObjectURL(response.data)
    const anchor = document.createElement('a')
    anchor.href = url
    anchor.download = 'flowdesk_audit_logs.csv'
    document.body.appendChild(anchor)
    anchor.click()
    anchor.remove()
    URL.revokeObjectURL(url)
  } catch (error) {
    console.error('导出审计日志失败：', error)
    errorMessage.value = '导出失败，请稍后重试。'
  } finally {
    exporting.value = false
  }
}

function clearFilters() {
  keyword.value = ''
  action.value = ''
  resourceType.value = ''
  actorUserId.value = ''
  startDate.value = ''
  endDate.value = ''
  void loadLogs(true)
}

function changePage(nextPage: number) {
  if (nextPage < 1 || nextPage > totalPages.value || nextPage === page.value) return
  page.value = nextPage
  void loadLogs()
}

function detailsText(item: AuditLog) {
  return item.details ? JSON.stringify(item.details, null, 2) : '无额外详情'
}

onMounted(() => void loadLogs())
</script>

<template>
  <section class="audit-page">
    <header class="page-heading">
      <div>
        <p class="eyebrow">FLOWDESK · SECURITY & COMPLIANCE</p>
        <h1>系统操作审计</h1>
        <p class="subtitle">查看账号、工单与系统配置的关键操作记录。</p>
      </div>
      <div class="heading-actions">
        <button class="secondary-button" type="button" :disabled="loading" @click="loadLogs()">↻ 刷新</button>
        <button class="primary-button" type="button" :disabled="exporting" @click="downloadCsv()">
          {{ exporting ? '导出中…' : '↓ 导出 CSV' }}
        </button>
      </div>
    </header>

    <div class="summary-row">
      <article class="summary-card">
        <span>符合条件的记录</span>
        <strong>{{ total.toLocaleString('zh-CN') }}</strong>
      </article>
      <article class="summary-card">
        <span>当前页记录</span>
        <strong>{{ rows.length }}</strong>
      </article>
      <article class="summary-card">
        <span>数据排序</span>
        <strong>最新优先</strong>
      </article>
    </div>

    <section class="panel filter-panel">
      <div class="panel-heading">
        <div>
          <h2>筛选审计记录</h2>
          <p>可以按操作人、事件类型、对象、关键词和日期范围查找。</p>
        </div>
      </div>
      <form class="filter-grid" @submit.prevent="loadLogs(true)">
        <label class="keyword-field">
          关键词
          <input v-model="keyword" maxlength="100" placeholder="用户名、操作描述、对象 ID">
        </label>
        <label>
          操作类型
          <select v-model="action">
            <option value="">全部操作</option>
            <option v-for="item in actionOptions" :key="item.value" :value="item.value">{{ item.label }}</option>
          </select>
        </label>
        <label>
          对象类型
          <select v-model="resourceType">
            <option value="">全部对象</option>
            <option v-for="item in resourceOptions" :key="item.value" :value="item.value">{{ item.label }}</option>
          </select>
        </label>
        <label>
          操作人 ID
          <input v-model="actorUserId" type="number" min="1" placeholder="例如 9">
        </label>
        <label>
          开始日期（UTC）
          <input v-model="startDate" type="date">
        </label>
        <label>
          结束日期（UTC）
          <input v-model="endDate" type="date">
        </label>
        <div class="filter-actions">
          <button class="primary-button" type="submit" :disabled="loading">查询</button>
          <button class="secondary-button" type="button" @click="clearFilters">清空筛选</button>
        </div>
      </form>
    </section>

    <div v-if="errorMessage" class="error-banner" role="alert">
      {{ errorMessage }}
      <button type="button" @click="loadLogs()">重试</button>
    </div>

    <section class="panel table-panel">
      <div class="panel-heading table-heading">
        <div>
          <h2>审计记录</h2>
          <p>仅管理员可以访问。应用不提供修改或删除历史记录的接口。</p>
        </div>
        <span class="result-count">共 {{ total }} 条</span>
      </div>

      <div v-if="loading" class="empty-state">正在加载审计记录…</div>
      <div v-else-if="rows.length === 0" class="empty-state">
        <span class="empty-icon">⌕</span>
        <strong>没有找到审计记录</strong>
        <p>新的登录和业务操作发生后，会自动记录在这里。</p>
      </div>
      <div v-else class="table-scroll">
        <table>
          <thead>
            <tr>
              <th>时间（UTC）</th>
              <th>操作人</th>
              <th>操作</th>
              <th>对象</th>
              <th>说明</th>
              <th>来源 IP</th>
              <th>详情</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="item in rows" :key="item.id">
              <td class="time-cell">{{ formatDate(item.created_at) }}</td>
              <td>
                <strong>{{ item.actor_username || '未知用户' }}</strong>
                <small>{{ roleLabel(item.actor_role) }}<template v-if="item.actor_user_id"> · #{{ item.actor_user_id }}</template></small>
              </td>
              <td><span class="action-pill">{{ actionLabel(item.action) }}</span></td>
              <td>{{ resourceLabel(item.resource_type) }}<small v-if="item.resource_id">ID: {{ item.resource_id }}</small></td>
              <td class="description-cell">
                {{ item.description }}
                <small v-if="item.action === 'ticket.reassigned' && item.details?.reason" class="audit-reason">
                  原因：{{ item.details.reason }}
                </small>
              </td>
              <td>{{ item.ip_address || '—' }}</td>
              <td>
                <details class="details-popover">
                  <summary>查看</summary>
                  <pre>{{ detailsText(item) }}</pre>
                  <small v-if="item.user_agent">{{ item.user_agent }}</small>
                </details>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <footer v-if="totalPages > 1" class="pagination">
        <button type="button" class="secondary-button" :disabled="page <= 1 || loading" @click="changePage(page - 1)">上一页</button>
        <span>第 {{ page }} / {{ totalPages }} 页</span>
        <button type="button" class="secondary-button" :disabled="page >= totalPages || loading" @click="changePage(page + 1)">下一页</button>
      </footer>
    </section>
  </section>
</template>

<style scoped>
.audit-page { display: flex; flex-direction: column; gap: 22px; color: #172033; }
.page-heading { display: flex; justify-content: space-between; align-items: flex-end; gap: 18px; }
.eyebrow { margin: 0 0 8px; color: #64748b; font-size: 11px; font-weight: 700; letter-spacing: .12em; }
h1 { margin: 0; font-size: 28px; }
.subtitle, .panel-heading p { margin: 7px 0 0; color: #7184a5; font-size: 13px; }
.heading-actions { display: flex; gap: 10px; }
.primary-button, .secondary-button { min-height: 40px; border: 0; border-radius: 8px; padding: 0 15px; cursor: pointer; font-weight: 700; }
.primary-button { background: #2563eb; color: #fff; }
.secondary-button { background: #fff; color: #1e40af; border: 1px solid #d8e1f0; }
button:disabled { opacity: .55; cursor: not-allowed; }
.summary-row { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 14px; }
.summary-card, .panel { background: #fff; border: 1px solid #dce5f2; border-radius: 14px; }
.summary-card { padding: 17px 20px; display: flex; flex-direction: column; gap: 9px; }
.summary-card span { color: #7184a5; font-size: 12px; }
.summary-card strong { font-size: 24px; }
.panel { padding: 22px; }
.panel-heading { display: flex; justify-content: space-between; align-items: center; gap: 12px; margin-bottom: 18px; }
.panel-heading h2 { margin: 0; font-size: 17px; }
.filter-grid { display: grid; grid-template-columns: 2fr 1.3fr 1.2fr 1fr 1fr 1fr auto; gap: 12px; align-items: end; }
label { display: flex; flex-direction: column; gap: 7px; color: #536987; font-size: 12px; font-weight: 600; }
input, select { width: 100%; min-width: 0; height: 39px; border: 1px solid #d4deed; border-radius: 7px; padding: 0 10px; color: #172033; background: #fff; font: inherit; font-size: 13px; }
.filter-actions { display: flex; gap: 8px; }
.error-banner { display: flex; justify-content: space-between; align-items: center; gap: 12px; padding: 13px 16px; border: 1px solid #fecaca; border-radius: 9px; background: #fff1f2; color: #b91c1c; font-size: 13px; }
.error-banner button { border: 0; background: transparent; color: #991b1b; font-weight: 700; cursor: pointer; }
.result-count { color: #7184a5; font-size: 12px; }
.empty-state { min-height: 220px; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 9px; color: #7b8eac; font-size: 13px; }
.empty-state p { margin: 0; }
.empty-icon { font-size: 30px; }
.table-scroll { overflow-x: auto; }
table { width: 100%; border-collapse: collapse; min-width: 1050px; text-align: left; }
th { padding: 12px 10px; background: #f7f9fc; color: #64748b; font-size: 11px; white-space: nowrap; }
td { padding: 13px 10px; border-bottom: 1px solid #edf1f7; color: #334155; font-size: 12px; vertical-align: middle; }
td strong, td small { display: block; }
td small { margin-top: 4px; color: #8293ad; font-size: 10px; }
.time-cell { white-space: nowrap; }
.audit-reason { white-space: pre-wrap; overflow-wrap: anywhere; max-width: 320px; }
.description-cell { min-width: 150px; }
.action-pill { display: inline-block; padding: 5px 8px; border-radius: 999px; background: #eff6ff; color: #1d4ed8; white-space: nowrap; }
.details-popover { position: relative; min-width: 54px; }
.details-popover summary { color: #2563eb; cursor: pointer; }
.details-popover pre { position: absolute; z-index: 5; right: 0; top: 22px; width: min(420px, 75vw); max-height: 240px; overflow: auto; padding: 12px; border: 1px solid #dbe4f0; border-radius: 8px; background: #fff; box-shadow: 0 8px 24px #0f172a1a; white-space: pre-wrap; font-size: 11px; }
.pagination { display: flex; align-items: center; justify-content: center; gap: 16px; padding-top: 18px; color: #64748b; font-size: 12px; }
@media (max-width: 1100px) { .filter-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); } }
@media (max-width: 700px) { .page-heading { align-items: flex-start; flex-direction: column; } .summary-row { grid-template-columns: 1fr; } .filter-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); } .keyword-field { grid-column: 1 / -1; } .filter-actions { grid-column: 1 / -1; } }
</style>
