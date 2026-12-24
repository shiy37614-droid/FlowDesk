<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { RouterLink } from 'vue-router'

import {
  getDashboardAnalytics,
  getDashboardSummary,
  getDashboardTrends,
  type DashboardAnalytics,
  type DashboardPeriod,
  type DashboardSummary,
  type DashboardTrendResponse
} from '../api/dashboard'
import { getTickets, type TicketRead, type TicketStatus, type TicketPriority } from '../api/ticket'
import { getSLAOverview, type SLAOverview, type SLAStatus } from '../api/sla'
import { useAuthStore } from '../stores/auth'

const authStore = useAuthStore()

const summary = ref<DashboardSummary | null>(null)
const recentTickets = ref<TicketRead[]>([])
const analytics = ref<DashboardAnalytics | null>(null)
const analyticsLoading = ref(true)
const analyticsError = ref('')

const slaOverview = ref<SLAOverview | null>(null)
const slaLoading = ref(true)
const slaError = ref('')

// 工单趋势筛选及数据
const selectedPeriod = ref<DashboardPeriod>('week')
const trends = ref<DashboardTrendResponse | null>(null)
const trendLoading = ref(true)
const trendError = ref('')
let trendRequestId = 0

const summaryLoading = ref(true)
const recentLoading = ref(true)
const summaryError = ref('')
const recentError = ref('')

// Dashboard 自动刷新：每 60 秒检查一次
const AUTO_REFRESH_INTERVAL_MS = 60_000
const isRefreshing = ref(false)
const lastUpdatedAt = ref<Date | null>(null)

let refreshTimer: ReturnType<typeof window.setInterval> | undefined
let dashboardRequestPending = false
let hasLoadedDashboard = false

const roleLabel = computed(() => {
  const role = authStore.user?.role_code

  if (role === 'ADMIN') return '管理员视图'
  if (role === 'AGENT') return '处理人员视图'
  if (role === 'USER') return '个人工单视图'

  return '工作台'
})

const ticketListPath = computed(() => {
  return authStore.user?.role_code === 'USER' ? '/my-tickets' : '/tickets'
})

const openCount = computed(() => summary.value?.status_counts.open ?? 0)
const assignedCount = computed(() => summary.value?.status_counts.assigned ?? 0)
const inProgressCount = computed(() => summary.value?.status_counts.in_progress ?? 0)
const resolvedCount = computed(() => summary.value?.status_counts.resolved ?? 0)
const closedCount = computed(() => summary.value?.status_counts.closed ?? 0)
const completedCount = computed(() => resolvedCount.value + closedCount.value)

const statCards = computed(() => [
  {
    label: '工单总数',
    value: summary.value?.total_tickets ?? 0,
    description: '当前范围内的有效工单',
    icon: '▦',
    tone: 'blue'
  },
  {
    label: '待处理',
    value: openCount.value + assignedCount.value,
    description: `待受理 ${openCount.value} · 已分配 ${assignedCount.value}`,
    icon: '◷',
    tone: 'amber'
  },
  {
    label: '处理中',
    value: inProgressCount.value,
    description: '正在跟进的工单',
    icon: '↻',
    tone: 'violet'
  },
  {
    label: '已完成',
    value: completedCount.value,
    description: `已解决 ${resolvedCount.value} · 已关闭 ${closedCount.value}`,
    icon: '✓',
    tone: 'green'
  }
])

const statusItems = computed(() => {
  const counts = summary.value?.status_counts
  const total = summary.value?.total_tickets ?? 0

  const rows: { key: TicketStatus; label: string; count: number; color: string }[] = [
    { key: 'OPEN', label: '待处理', count: counts?.open ?? 0, color: 'status-open' },
    { key: 'ASSIGNED', label: '已分配', count: counts?.assigned ?? 0, color: 'status-assigned' },
    { key: 'IN_PROGRESS', label: '处理中', count: counts?.in_progress ?? 0, color: 'status-progress' },
    { key: 'RESOLVED', label: '已解决', count: counts?.resolved ?? 0, color: 'status-resolved' },
    { key: 'CLOSED', label: '已关闭', count: counts?.closed ?? 0, color: 'status-closed' }
  ]

  return rows.map(row => ({
    ...row,
    percentage: total > 0 ? Math.round((row.count / total) * 100) : 0
  }))
})

const trendMax = computed(() => {
  const values = trends.value?.points.flatMap(point => [
    point.created_count,
    point.resolved_count
  ]) ?? []

  return Math.max(1, ...values)
})

function trendBarHeight(value: number) {
  if (value <= 0) return '0%'
  return `${Math.max(4, (value / trendMax.value) * 100)}%`
}

const priorityItems = computed(() => {
  const counts = summary.value?.priority_counts
  const total = summary.value?.total_tickets ?? 0

  const rows: { key: TicketPriority; label: string; count: number; color: string }[] = [
    { key: 'HIGH', label: '高优先级', count: counts?.high ?? 0, color: 'priority-high' },
    { key: 'NORMAL', label: '普通优先级', count: counts?.normal ?? 0, color: 'priority-normal' },
    { key: 'LOW', label: '低优先级', count: counts?.low ?? 0, color: 'priority-low' }
  ]

  return rows.map(row => ({
    ...row,
    percentage: total > 0 ? Math.round((row.count / total) * 100) : 0
  }))
})

const statusLabels: Record<TicketStatus, string> = {
  OPEN: '待处理',
  ASSIGNED: '已分配',
  IN_PROGRESS: '处理中',
  RESOLVED: '已解决',
  CLOSED: '已关闭'
}

const priorityLabels: Record<TicketPriority, string> = {
  LOW: '低',
  NORMAL: '普通',
  HIGH: '高'
}

function formatDate(value: string) {
  const date = new Date(value)

  if (Number.isNaN(date.getTime())) return value

  return date.toLocaleString('zh-CN', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit'
  })
}

const slaTicketRows = computed(() => slaOverview.value?.tickets.slice(0, 10) ?? [])

const slaStatusLabels: Record<SLAStatus, string> = {
  PENDING: '进行中',
  MET: '已达标',
  BREACHED: '已超时'
}

function slaStatusLabel(status: SLAStatus) {
  return slaStatusLabels[status]
}

function formatSlaDate(value: string) {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value

  return `${date.toLocaleString('zh-CN', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
    timeZone: 'UTC'
  })} UTC`
}

function slaStatusTime(status: SLAStatus, eventAt: string | null, deadlineAt: string) {
  if (status === 'MET' && eventAt) return `完成于 ${formatSlaDate(eventAt)}`
  return `截止 ${formatSlaDate(deadlineAt)}`
}

function formatDuration(hours: number | null | undefined) {
  if (hours === null || hours === undefined) return '暂无数据'
  if (hours < 1) return `${Math.round(hours * 60)} 分钟`
  if (hours < 24) return `${hours.toFixed(1)} 小时`
  return `${(hours / 24).toFixed(1)} 天`
}

const backlogItems = computed(() => {
  const backlog = analytics.value?.backlog
  const total = backlog?.total_backlog ?? 0
  const items = [
    { key: 'under_24_hours', label: '24 小时以内', count: backlog?.under_24_hours ?? 0, tone: 'fresh' },
    { key: 'from_24_to_72_hours', label: '24–72 小时', count: backlog?.from_24_to_72_hours ?? 0, tone: 'warning' },
    { key: 'over_72_hours', label: '超过 72 小时', count: backlog?.over_72_hours ?? 0, tone: 'critical' }
  ]

  return items.map(item => ({
    ...item,
    percentage: total > 0 ? Math.round((item.count / total) * 100) : 0
  }))
})

function formatTime(value: Date) {
  return value.toLocaleTimeString('zh-CN', {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit'
  })
}

async function loadTrends(options: { silent?: boolean } = {}) {
  const requestId = ++trendRequestId
  const requestedPeriod = selectedPeriod.value

  if (!options.silent) {
    trendLoading.value = true
  }

  trendError.value = ''

  try {
    const result = await getDashboardTrends(requestedPeriod)

    // 只应用最新一次筛选请求，避免较慢的旧请求覆盖新数据。
    if (requestId !== trendRequestId) return

    trends.value = result.data
  } catch (error) {
    if (requestId !== trendRequestId) return

    console.error('加载工单趋势失败：', error)
    trendError.value = '趋势数据加载失败，请重试。'
  } finally {
    if (requestId === trendRequestId) {
      trendLoading.value = false
    }
  }
}

watch(selectedPeriod, () => {
  void loadTrends()
})

async function loadDashboard(options: { silent?: boolean } = {}) {
  // 防止定时刷新与手动刷新同时发起重复请求
  if (dashboardRequestPending) return

  dashboardRequestPending = true
  isRefreshing.value = true

  // 自动刷新不清空页面，避免统计卡片闪烁
  const silent = options.silent === true && hasLoadedDashboard

  // 统计卡片和最近工单刷新时，同步刷新趋势图。
  void loadTrends({ silent })

  if (!silent) {
    summaryLoading.value = true
    recentLoading.value = true
    analyticsLoading.value = true
    slaLoading.value = true
  }

  summaryError.value = ''
  recentError.value = ''
  analyticsError.value = ''
  slaError.value = ''

  try {
    const [summaryResult, ticketsResult, analyticsResult, slaResult] = await Promise.allSettled([
      getDashboardSummary(),
      getTickets({ page: 1, page_size: 5 }),
      getDashboardAnalytics(),
      getSLAOverview()
    ])

    if (summaryResult.status === 'fulfilled') {
      summary.value = summaryResult.value.data
    } else {
      console.error('加载 Dashboard 统计失败：', summaryResult.reason)
      summaryError.value = '统计数据加载失败，请重试。'
    }

    if (ticketsResult.status === 'fulfilled') {
      recentTickets.value = ticketsResult.value.data.items
    } else {
      console.error('加载最近工单失败：', ticketsResult.reason)
      recentError.value = '最近工单加载失败，请重试。'
    }

    if (analyticsResult.status === 'fulfilled') {
      analytics.value = analyticsResult.value.data
    } else {
      console.error('加载 Dashboard 运营分析失败：', analyticsResult.reason)
      analyticsError.value = '运营分析加载失败，请重试。'
    }

    if (slaResult.status === 'fulfilled') {
      slaOverview.value = slaResult.value.data
    } else {
      console.error('加载 SLA 预警失败：', slaResult.reason)
      slaError.value = 'SLA 预警加载失败，请确认 SLA 数据库初始化已完成。'
    }

    if (
      summaryResult.status === 'fulfilled' &&
      ticketsResult.status === 'fulfilled'
    ) {
      lastUpdatedAt.value = new Date()
    }

    hasLoadedDashboard = true
  } finally {
    summaryLoading.value = false
    recentLoading.value = false
    analyticsLoading.value = false
    slaLoading.value = false
    isRefreshing.value = false
    dashboardRequestPending = false
  }
}

function handleVisibilityChange() {
  // 用户切回工作台时立即同步一次最新数据
  if (document.visibilityState === 'visible') {
    void loadDashboard({ silent: true })
  }
}

onMounted(() => {
  void loadDashboard()

  refreshTimer = window.setInterval(() => {
    if (document.visibilityState === 'visible') {
      void loadDashboard({ silent: true })
    }
  }, AUTO_REFRESH_INTERVAL_MS)

  document.addEventListener('visibilitychange', handleVisibilityChange)
})

onUnmounted(() => {
  // 使尚未返回的趋势请求失效。
  trendRequestId += 1

  if (refreshTimer !== undefined) {
    window.clearInterval(refreshTimer)
  }

  document.removeEventListener('visibilitychange', handleVisibilityChange)
})
</script>

<template>
  <section class="dashboard-page">
    <div class="welcome-row">
      <div>
        <p class="eyebrow">FLOWDESK OVERVIEW</p>
        <h2>欢迎回来，{{ authStore.user?.display_name || '用户' }}</h2>
        <p class="welcome-description">这里是你的工单概览，快速掌握当前处理情况。</p>
      </div>

      <div class="welcome-actions">
        <span class="role-chip">{{ roleLabel }}</span>
        <span v-if="lastUpdatedAt" class="last-updated">
          最近更新 {{ formatTime(lastUpdatedAt) }}
        </span>
        <button
          class="refresh-button"
          type="button"
          :disabled="isRefreshing || summaryLoading || recentLoading"
          :aria-busy="isRefreshing"
          @click="loadDashboard()"
        >
          <span aria-hidden="true">↻</span>
          {{ isRefreshing ? '更新中…' : '刷新数据' }}
        </button>
      </div>
    </div>

    <div v-if="summaryError" class="error-banner" role="alert">
      <span>{{ summaryError }}</span>
      <button type="button" @click="loadDashboard()">重新加载</button>
    </div>

    <div class="stats-grid">
      <article v-for="card in statCards" :key="card.label" class="stat-card">
        <div class="stat-card-top">
          <span class="stat-label">{{ card.label }}</span>
          <span class="stat-icon" :class="`tone-${card.tone}`">{{ card.icon }}</span>
        </div>
        <strong class="stat-value">{{ summaryLoading ? '—' : card.value }}</strong>
        <span class="stat-description">{{ card.description }}</span>
      </article>
    </div>

    <div class="analytics-grid">
      <article class="panel">
        <div class="panel-heading">
          <div>
            <h3>工单状态分布</h3>
            <p>按当前可见工单统计</p>
          </div>
          <span class="panel-total">{{ summary?.total_tickets ?? 0 }} 条</span>
        </div>

        <div v-if="summaryLoading" class="panel-placeholder">正在加载统计数据…</div>
        <div v-else-if="summaryError" class="panel-placeholder">暂时无法显示状态分布</div>
        <div v-else class="bar-list">
          <div v-for="item in statusItems" :key="item.key" class="bar-item">
            <div class="bar-meta">
              <span>{{ item.label }}</span>
              <strong>{{ item.count }} <small>{{ item.percentage }}%</small></strong>
            </div>
            <div class="bar-track">
              <div class="bar-fill" :class="item.color" :style="{ width: `${item.percentage}%` }"></div>
            </div>
          </div>
        </div>
      </article>

      <article class="panel">
        <div class="panel-heading">
          <div>
            <h3>优先级分布</h3>
            <p>识别需要优先关注的工单</p>
          </div>
        </div>

        <div v-if="summaryLoading" class="panel-placeholder">正在加载统计数据…</div>
        <div v-else-if="summaryError" class="panel-placeholder">暂时无法显示优先级分布</div>
        <div v-else class="priority-content">
          <div class="priority-donut" :style="{
            background: `conic-gradient(#ef4444 0 ${priorityItems[0]?.percentage ?? 0}%, #3b82f6 ${priorityItems[0]?.percentage ?? 0}% ${(priorityItems[0]?.percentage ?? 0) + (priorityItems[1]?.percentage ?? 0)}%, #94a3b8 ${(priorityItems[0]?.percentage ?? 0) + (priorityItems[1]?.percentage ?? 0)}% 100%)`
          }">
            <div class="donut-center">
              <strong>{{ summary?.total_tickets ?? 0 }}</strong>
              <span>全部工单</span>
            </div>
          </div>

          <div class="priority-legend">
            <div v-for="item in priorityItems" :key="item.key" class="legend-item">
              <span class="legend-dot" :class="item.color"></span>
              <span class="legend-label">{{ item.label }}</span>
              <strong>{{ item.count }}</strong>
              <small>{{ item.percentage }}%</small>
            </div>
          </div>
        </div>
      </article>
    </div>


    <article class="panel trend-panel">
      <div class="panel-heading trend-heading">
        <div>
          <h3>工单趋势</h3>
          <p>新增工单与已解决工单的每日变化</p>
        </div>

        <label class="period-control">
          <span>统计范围</span>
          <select v-model="selectedPeriod" aria-label="选择工单趋势统计范围">
            <option value="today">今天</option>
            <option value="week">本周</option>
            <option value="month">本月</option>
          </select>
        </label>
      </div>

      <div class="trend-legend">
        <div class="trend-legend-item">
          <span class="trend-legend-dot created-dot"></span>
          <span>新增工单</span>
          <strong>{{ trends?.total_created ?? 0 }}</strong>
        </div>
        <div class="trend-legend-item">
          <span class="trend-legend-dot resolved-dot"></span>
          <span>解决操作</span>
          <strong>{{ trends?.total_resolved ?? 0 }}</strong>
        </div>
      </div>

      <div v-if="trendLoading" class="panel-placeholder">正在加载趋势数据…</div>
      <div v-else-if="trendError" class="trend-error" role="alert">
        <span>{{ trendError }}</span>
        <button type="button" @click="loadTrends()">重试</button>
      </div>
      <div v-else-if="trends && trends.points.length > 0" class="trend-chart">
        <div
          v-for="(point, index) in trends.points"
          :key="point.bucket_start"
          class="trend-column"
          :title="`${point.label} · 新增 ${point.created_count} · 解决 ${point.resolved_count}`"
        >
          <div class="trend-bars">
            <span
              class="trend-bar created-bar"
              :style="{ height: trendBarHeight(point.created_count) }"
            ></span>
            <span
              class="trend-bar resolved-bar"
              :style="{ height: trendBarHeight(point.resolved_count) }"
            ></span>
          </div>
          <span
            v-if="selectedPeriod === 'week' || (selectedPeriod === 'today' && index % 4 === 0) || (selectedPeriod === 'month' && (index % 5 === 0 || index === trends.points.length - 1))"
            class="trend-label"
          >{{ point.label }}</span>
          <span v-else class="trend-label trend-label-empty">&nbsp;</span>
        </div>
      </div>
      <div v-else class="panel-placeholder">当前时间范围内暂无趋势数据</div>
    </article>

    <div class="advanced-grid">
      <article class="panel">
        <div class="panel-heading">
          <div>
            <h3>解决效率</h3>
            <p>按当前可见的有效工单统计</p>
          </div>
        </div>

        <div v-if="analyticsLoading" class="panel-placeholder">正在加载运营分析…</div>
        <div v-else-if="analyticsError" class="panel-placeholder error-text">{{ analyticsError }}</div>
        <div v-else-if="analytics" class="efficiency-grid">
          <div class="efficiency-item efficiency-primary">
            <span>当前解决率</span>
            <strong>{{ analytics.efficiency.resolution_rate_percent.toFixed(1) }}%</strong>
            <small>{{ analytics.efficiency.completed_tickets }} / {{ analytics.efficiency.total_tickets }} 已解决或已关闭</small>
          </div>
          <div class="efficiency-item">
            <span>平均首次解决耗时</span>
            <strong>{{ formatDuration(analytics.efficiency.average_first_resolution_hours) }}</strong>
            <small>基于 {{ analytics.efficiency.first_resolved_tickets }} 张有解决历史的工单</small>
          </div>
        </div>
        <p class="metric-footnote">首次解决耗时 = 工单创建时间至首次进入“已解决”的时间；重新打开后的再次解决不重复计入。解决率按当前状态为“已解决”或“已关闭”计算。</p>
      </article>

      <article class="panel">
        <div class="panel-heading">
          <div>
            <h3>待处理积压</h3>
            <p>仅统计待处理、已分配和处理中工单</p>
          </div>
          <span class="panel-total">{{ analytics?.backlog.total_backlog ?? 0 }} 张</span>
        </div>

        <div v-if="analyticsLoading" class="panel-placeholder">正在加载积压数据…</div>
        <div v-else-if="analyticsError" class="panel-placeholder error-text">{{ analyticsError }}</div>
        <div v-else-if="analytics" class="backlog-content">
          <div v-for="item in backlogItems" :key="item.key" class="backlog-item">
            <div class="backlog-meta">
              <span>{{ item.label }}</span>
              <strong>{{ item.count }} <small>{{ item.percentage }}%</small></strong>
            </div>
            <div class="bar-track">
              <div class="bar-fill" :class="`backlog-${item.tone}`" :style="{ width: `${item.percentage}%` }"></div>
            </div>
          </div>
          <div class="oldest-ticket">
            <span>最早积压工单已创建</span>
            <strong>{{ formatDuration(analytics.backlog.oldest_ticket_hours) }}</strong>
          </div>
        </div>
        <p class="metric-footnote">积压时长按工单创建时间计算，不代表 SLA 违约时长。</p>
      </article>
    </div>

    <article class="panel sla-panel">
      <div class="panel-heading">
        <div>
          <h3>SLA 预警</h3>
          <p>跟踪待处理工单的响应与解决时限</p>
        </div>
        <RouterLink
          v-if="authStore.user?.role_code === 'ADMIN'"
          class="view-all-link"
          to="/settings/sla"
        >管理策略</RouterLink>
      </div>

      <div v-if="slaLoading" class="panel-placeholder">正在加载 SLA 预警…</div>
      <div v-else-if="slaError" class="panel-placeholder error-text" role="alert">{{ slaError }}</div>
      <div v-else-if="!slaOverview || slaOverview.enabled_policy_count === 0" class="sla-empty-state">
        <strong>尚未启用 SLA 策略</strong>
        <span>管理员可以为高、普通、低优先级工单设置首次响应和首次解决时限。</span>
        <RouterLink v-if="authStore.user?.role_code === 'ADMIN'" class="view-all-link" to="/settings/sla">前往配置 SLA 策略 →</RouterLink>
      </div>
      <div v-else>
        <div class="sla-summary-grid">
          <div class="sla-summary-item sla-summary-critical">
            <span>超时工单</span>
            <strong>{{ slaOverview.overdue_ticket_count }}</strong>
          </div>
          <div class="sla-summary-item">
            <span>首次响应超时</span>
            <strong>{{ slaOverview.response_breached_count }}</strong>
          </div>
          <div class="sla-summary-item">
            <span>首次解决超时</span>
            <strong>{{ slaOverview.resolution_breached_count }}</strong>
          </div>
          <div class="sla-summary-item">
            <span>正在监控</span>
            <strong>{{ slaOverview.monitored_ticket_count }}</strong>
          </div>
        </div>

        <div v-if="slaTicketRows.length" class="recent-table-wrap sla-table-wrap">
          <table class="recent-table sla-table">
            <thead>
              <tr>
                <th>工单</th>
                <th>负责人</th>
                <th>首次响应</th>
                <th>首次解决</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="ticket in slaTicketRows" :key="ticket.ticket_id">
                <td>
                  <div class="ticket-cell">
                    <RouterLink class="detail-link" :to="{ name: 'ticket-detail', params: { ticketId: ticket.ticket_id } }">{{ ticket.ticket_no }}</RouterLink>
                    <span>{{ ticket.title }}</span>
                  </div>
                </td>
                <td>{{ ticket.assignee_name || '未分配' }}</td>
                <td>
                  <span class="sla-status-tag" :class="`sla-${ticket.response_status.toLowerCase()}`">{{ slaStatusLabel(ticket.response_status) }}</span>
                  <small class="sla-deadline">{{ slaStatusTime(ticket.response_status, ticket.first_response_at, ticket.response_deadline_at) }}</small>
                </td>
                <td>
                  <span class="sla-status-tag" :class="`sla-${ticket.resolution_status.toLowerCase()}`">{{ slaStatusLabel(ticket.resolution_status) }}</span>
                  <small class="sla-deadline">{{ slaStatusTime(ticket.resolution_status, ticket.first_resolved_at, ticket.resolution_deadline_at) }}</small>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <div v-else class="panel-placeholder">目前没有正在 SLA 监控中的待处理工单。</div>
        <p class="metric-footnote">仅显示当前待处理、已分配和处理中工单，最多展示 10 条；“已超时”也包含已发生的迟到响应或迟到首次解决记录。</p>
      </div>
    </article>

    <article v-if="authStore.user?.role_code !== 'USER'" class="panel agent-panel">
      <div class="panel-heading">
        <div>
          <h3>Agent 工作量</h3>
          <p>{{ authStore.user?.role_code === 'ADMIN' ? '按已解决工单数及当前工作量排序' : '当前账号负责的工单' }}</p>
        </div>
      </div>

      <div v-if="analyticsLoading" class="panel-placeholder">正在加载 Agent 工作量…</div>
      <div v-else-if="analyticsError" class="panel-placeholder error-text">{{ analyticsError }}</div>
      <div v-else-if="!analytics?.agent_workload.length" class="panel-placeholder">暂无 Agent 工作量数据</div>
      <div v-else class="recent-table-wrap">
        <table class="recent-table agent-table">
          <thead>
            <tr>
              <th>Agent</th>
              <th>当前负责工单</th>
              <th>处理中</th>
              <th>当前已完成</th>
              <th>曾解决工单</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="agent in analytics.agent_workload" :key="agent.agent_id">
              <td><strong class="agent-name">{{ agent.display_name }}</strong></td>
              <td>{{ agent.assigned_tickets }}</td>
              <td>{{ agent.active_tickets }}</td>
              <td>{{ agent.completed_tickets }}</td>
              <td><strong>{{ agent.resolved_tickets }}</strong></td>
            </tr>
          </tbody>
        </table>
      </div>
      <p class="metric-footnote">“曾解决工单”按 Agent 执行过的状态变更记录去重统计；同一工单重新打开后再次解决不会重复计数。</p>
    </article>

    <article class="panel recent-panel">
      <div class="panel-heading recent-heading">
        <div>
          <h3>最近工单</h3>
          <p>最近创建的工单</p>
        </div>
        <RouterLink class="view-all-link" :to="ticketListPath">查看全部 <span aria-hidden="true">→</span></RouterLink>
      </div>

      <div v-if="recentLoading" class="panel-placeholder">正在加载最近工单…</div>
      <div v-else-if="recentError" class="panel-placeholder error-text">{{ recentError }}</div>
      <div v-else-if="recentTickets.length === 0" class="panel-placeholder">目前还没有工单</div>
      <div v-else class="recent-table-wrap">
        <table class="recent-table">
          <thead>
            <tr>
              <th>工单</th>
              <th>状态</th>
              <th>优先级</th>
              <th>创建时间</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="ticket in recentTickets" :key="ticket.id">
              <td>
                <div class="ticket-cell">
                  <strong>{{ ticket.ticket_no }}</strong>
                  <span>{{ ticket.title }}</span>
                </div>
              </td>
              <td><span class="status-tag" :class="`tag-${ticket.status.toLowerCase()}`">{{ statusLabels[ticket.status] }}</span></td>
              <td><span class="priority-text" :class="`text-${ticket.priority.toLowerCase()}`">{{ priorityLabels[ticket.priority] }}</span></td>
              <td class="date-cell">{{ formatDate(ticket.created_at) }}</td>
              <td><RouterLink class="detail-link" :to="{ name: 'ticket-detail', params: { ticketId: ticket.id } }">详情</RouterLink></td>
            </tr>
          </tbody>
        </table>
      </div>
    </article>
  </section>
</template>

<style scoped>
.dashboard-page,
.dashboard-page * {
  box-sizing: border-box;
}

.dashboard-page {
  display: flex;
  flex-direction: column;
  gap: 24px;
  color: #172033;
}

.welcome-row,
.welcome-actions,
.panel-heading,
.stat-card-top,
.bar-meta,
.legend-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.welcome-row {
  gap: 20px;
}

.eyebrow {
  margin: 0 0 8px;
  color: #64748b;
  font-size: 10px;
  font-weight: 700;
  letter-spacing: 1.6px;
}

.welcome-row h2 {
  margin: 0;
  font-size: 25px;
  font-weight: 750;
  letter-spacing: -0.5px;
}

.welcome-description {
  margin: 8px 0 0;
  color: #64748b;
  font-size: 13px;
}

.welcome-actions {
  gap: 12px;
}

.last-updated {
  color: #94a3b8;
  font-size: 11px;
  white-space: nowrap;
}

.role-chip {
  padding: 7px 11px;
  border: 1px solid #dbeafe;
  border-radius: 999px;
  background: #eff6ff;
  color: #1d4ed8;
  font-size: 11px;
  font-weight: 650;
  white-space: nowrap;
}

.refresh-button {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  min-height: 36px;
  padding: 0 12px;
  border: 1px solid #dbe2ea;
  border-radius: 8px;
  background: white;
  color: #334155;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
}

.refresh-button:hover:not(:disabled) {
  border-color: #93c5fd;
  background: #f8fbff;
}

.refresh-button:disabled {
  opacity: 0.6;
  cursor: wait;
}

.stats-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 16px;
}

.stat-card,
.panel {
  border: 1px solid #e5eaf1;
  border-radius: 13px;
  background: #fff;
  box-shadow: 0 3px 12px rgb(15 23 42 / 3%);
}

.stat-card {
  min-height: 142px;
  padding: 19px 20px;
}

.stat-card-top {
  gap: 10px;
}

.stat-label {
  color: #64748b;
  font-size: 12px;
  font-weight: 600;
}

.stat-icon {
  display: grid;
  width: 34px;
  height: 34px;
  place-items: center;
  border-radius: 10px;
  font-size: 17px;
  font-weight: 700;
}

.tone-blue { background: #eff6ff; color: #2563eb; }
.tone-amber { background: #fffbeb; color: #d97706; }
.tone-violet { background: #f5f3ff; color: #7c3aed; }
.tone-green { background: #ecfdf5; color: #059669; }

.stat-value {
  display: block;
  margin-top: 10px;
  color: #172033;
  font-size: 29px;
  line-height: 1.1;
  font-weight: 750;
  font-variant-numeric: tabular-nums;
}

.stat-description {
  display: block;
  margin-top: 8px;
  color: #94a3b8;
  font-size: 11px;
}

.analytics-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.15fr) minmax(0, 0.85fr);
  gap: 16px;
}

.panel {
  min-width: 0;
  padding: 21px 22px;
}

.panel-heading {
  gap: 14px;
  margin-bottom: 22px;
}

.panel-heading h3 {
  margin: 0;
  color: #1e293b;
  font-size: 15px;
  font-weight: 700;
}

.panel-heading p {
  margin: 5px 0 0;
  color: #94a3b8;
  font-size: 11px;
}

.panel-total {
  padding: 5px 9px;
  border-radius: 6px;
  background: #f1f5f9;
  color: #64748b;
  font-size: 11px;
  white-space: nowrap;
}

.bar-list {
  display: flex;
  flex-direction: column;
  gap: 17px;
}

.bar-item {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.bar-meta {
  color: #475569;
  font-size: 12px;
}

.bar-meta strong {
  color: #1e293b;
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}

.bar-meta small {
  margin-left: 5px;
  color: #94a3b8;
  font-size: 10px;
  font-weight: 500;
}

.bar-track {
  height: 8px;
  overflow: hidden;
  border-radius: 999px;
  background: #f1f5f9;
}

.bar-fill {
  height: 100%;
  min-width: 0;
  border-radius: inherit;
  transition: width 0.35s ease;
}

.status-open { background: #f59e0b; }
.status-assigned { background: #3b82f6; }
.status-progress { background: #8b5cf6; }
.status-resolved { background: #10b981; }
.status-closed { background: #94a3b8; }

.priority-content {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 30px;
  min-height: 190px;
}

.priority-donut {
  display: grid;
  flex: 0 0 154px;
  width: 154px;
  height: 154px;
  place-items: center;
  border-radius: 50%;
  position: relative;
}

.priority-donut::before {
  position: absolute;
  width: 108px;
  height: 108px;
  border-radius: 50%;
  background: white;
  content: '';
}

.donut-center {
  z-index: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 4px;
}

.donut-center strong {
  color: #172033;
  font-size: 25px;
  font-variant-numeric: tabular-nums;
}

.donut-center span {
  color: #94a3b8;
  font-size: 10px;
}

.priority-legend {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 17px;
  min-width: 0;
}

.legend-item {
  justify-content: flex-start;
  gap: 8px;
  color: #64748b;
  font-size: 11px;
}

.legend-dot {
  width: 8px;
  height: 8px;
  flex: 0 0 8px;
  border-radius: 50%;
}

.priority-high { background: #ef4444; }
.priority-normal { background: #3b82f6; }
.priority-low { background: #94a3b8; }

.legend-label {
  flex: 1;
  white-space: nowrap;
}

.legend-item strong {
  color: #1e293b;
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}

.legend-item small {
  width: 30px;
  color: #94a3b8;
  text-align: right;
}

.recent-panel {
  padding-bottom: 8px;
}

.recent-heading {
  margin-bottom: 13px;
}

.view-all-link,
.detail-link {
  color: #2563eb;
  font-size: 11px;
  font-weight: 650;
  text-decoration: none;
  white-space: nowrap;
}

.view-all-link:hover,
.detail-link:hover {
  color: #1d4ed8;
  text-decoration: underline;
}

.recent-table-wrap {
  width: 100%;
  overflow-x: auto;
}

.recent-table {
  width: 100%;
  border-collapse: collapse;
  text-align: left;
}

.recent-table th {
  padding: 11px 10px;
  border-bottom: 1px solid #edf0f4;
  color: #94a3b8;
  font-size: 10px;
  font-weight: 600;
  white-space: nowrap;
}

.recent-table td {
  padding: 13px 10px;
  border-bottom: 1px solid #f1f4f8;
  color: #64748b;
  font-size: 11px;
  white-space: nowrap;
}

.recent-table tbody tr:last-child td {
  border-bottom: 0;
}

.ticket-cell {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 180px;
  max-width: 340px;
}

.ticket-cell strong {
  color: #2563eb;
  font-size: 10px;
  font-weight: 700;
}

.ticket-cell span {
  overflow: hidden;
  color: #334155;
  text-overflow: ellipsis;
}

.status-tag {
  display: inline-flex;
  padding: 4px 7px;
  border-radius: 5px;
  font-size: 10px;
  font-weight: 600;
}

.tag-open { background: #fffbeb; color: #b45309; }
.tag-assigned { background: #eff6ff; color: #1d4ed8; }
.tag-in_progress { background: #f5f3ff; color: #6d28d9; }
.tag-resolved { background: #ecfdf5; color: #047857; }
.tag-closed { background: #f1f5f9; color: #475569; }

.priority-text { font-size: 11px; font-weight: 650; }
.text-high { color: #dc2626; }
.text-normal { color: #2563eb; }
.text-low { color: #64748b; }

.date-cell {
  color: #94a3b8 !important;
  font-variant-numeric: tabular-nums;
}

.panel-placeholder {
  display: grid;
  min-height: 150px;
  place-items: center;
  color: #94a3b8;
  font-size: 12px;
}

.error-banner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 11px 14px;
  border: 1px solid #fecaca;
  border-radius: 8px;
  background: #fef2f2;
  color: #b91c1c;
  font-size: 12px;
}

.error-banner button {
  border: 0;
  background: transparent;
  color: inherit;
  font-size: inherit;
  font-weight: 700;
  cursor: pointer;
}

.error-text { color: #b91c1c; }


/* 工单趋势图 */
.trend-heading {
  align-items: flex-start;
}

.period-control {
  display: flex;
  align-items: center;
  gap: 8px;
  color: #94a3b8;
  font-size: 11px;
  white-space: nowrap;
}

.period-control select {
  min-height: 34px;
  padding: 0 10px;
  border: 1px solid #dbe2ea;
  border-radius: 7px;
  background: #fff;
  color: #334155;
  font: inherit;
  cursor: pointer;
}

.trend-legend {
  display: flex;
  flex-wrap: wrap;
  gap: 18px;
  margin: 0 0 16px;
}

.trend-legend-item {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  color: #64748b;
  font-size: 11px;
}

.trend-legend-item strong {
  margin-left: 2px;
  color: #1e293b;
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}

.trend-legend-dot {
  width: 8px;
  height: 8px;
  border-radius: 3px;
}

.created-dot,
.created-bar { background: #3b82f6; }
.resolved-dot,
.resolved-bar { background: #10b981; }

.trend-chart {
  display: flex;
  align-items: stretch;
  gap: 6px;
  min-height: 190px;
  padding: 10px 2px 0;
  overflow-x: auto;
  border-bottom: 1px solid #e9eef5;
}

.trend-column {
  display: flex;
  flex: 1 0 16px;
  flex-direction: column;
  align-items: center;
  justify-content: flex-end;
  min-width: 0;
}

.trend-bars {
  display: flex;
  align-items: flex-end;
  justify-content: center;
  gap: 3px;
  width: 100%;
  height: 150px;
}

.trend-bar {
  display: block;
  width: min(12px, 42%);
  min-height: 0;
  border-radius: 4px 4px 0 0;
  transition: height 0.25s ease;
}

.trend-label {
  display: block;
  min-height: 22px;
  padding-top: 7px;
  color: #94a3b8;
  font-size: 9px;
  white-space: nowrap;
}

.trend-label-empty {
  visibility: hidden;
}

.trend-error {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 12px;
  min-height: 150px;
  color: #b91c1c;
  font-size: 12px;
}

.trend-error button {
  border: 0;
  background: transparent;
  color: #2563eb;
  font: inherit;
  font-weight: 700;
  cursor: pointer;
}

.advanced-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px;
}

.efficiency-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}

.efficiency-item {
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 8px;
  padding: 15px;
  border: 1px solid #edf0f4;
  border-radius: 10px;
  background: #fbfcfe;
}

.efficiency-item span,
.backlog-meta {
  color: #64748b;
  font-size: 11px;
}

.efficiency-item strong {
  color: #172033;
  font-size: 25px;
  font-weight: 750;
  font-variant-numeric: tabular-nums;
}

.efficiency-primary strong { color: #059669; }

.efficiency-item small {
  color: #94a3b8;
  font-size: 10px;
  line-height: 1.5;
}

.metric-footnote {
  margin: 14px 0 0;
  color: #94a3b8;
  font-size: 10px;
  line-height: 1.6;
}

.backlog-content {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.backlog-item {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.backlog-meta {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.backlog-meta strong {
  color: #1e293b;
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}

.backlog-meta small {
  margin-left: 5px;
  color: #94a3b8;
  font-size: 10px;
  font-weight: 500;
}

.backlog-fresh { background: #10b981; }
.backlog-warning { background: #f59e0b; }
.backlog-critical { background: #ef4444; }

.oldest-ticket {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding-top: 12px;
  border-top: 1px solid #edf0f4;
  color: #64748b;
  font-size: 11px;
}

.oldest-ticket strong {
  color: #1e293b;
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}

.sla-panel { padding-bottom: 16px; }
.sla-summary-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 10px; margin: 4px 0 18px; }
.sla-summary-item { display: flex; flex-direction: column; gap: 7px; padding: 13px 14px; border: 1px solid #edf0f4; border-radius: 9px; background: #fbfcfe; }
.sla-summary-item span { color: #64748b; font-size: 11px; }
.sla-summary-item strong { color: #172033; font-size: 23px; font-variant-numeric: tabular-nums; }
.sla-summary-critical strong { color: #dc2626; }
.sla-status-tag { display: inline-flex; padding: 4px 7px; border-radius: 5px; font-size: 10px; font-weight: 700; white-space: nowrap; }
.sla-pending { background: #eff6ff; color: #1d4ed8; }
.sla-met { background: #ecfdf5; color: #047857; }
.sla-breached { background: #fef2f2; color: #b91c1c; }
.sla-deadline { display: block; margin-top: 5px; color: #94a3b8; font-size: 9px; white-space: nowrap; }
.sla-empty-state { display: flex; flex-direction: column; align-items: flex-start; gap: 8px; padding: 18px 4px; color: #64748b; font-size: 11px; }
.sla-empty-state strong { color: #334155; font-size: 13px; }
.sla-table td { vertical-align: middle; }
.sla-table-wrap { overflow-x: auto; }

.agent-panel {
  padding-bottom: 8px;
}

.agent-table td { text-align: left; }
.agent-name { color: #1e293b; }

@media (max-width: 1100px) {
  .stats-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .analytics-grid { grid-template-columns: 1fr; }
  .advanced-grid { grid-template-columns: 1fr; }
}

@media (max-width: 680px) {
  .welcome-row { align-items: flex-start; flex-direction: column; }
  .welcome-actions { width: 100%; justify-content: space-between; flex-wrap: wrap; }
  .trend-heading { flex-direction: column; align-items: stretch; }
  .efficiency-grid { grid-template-columns: 1fr; }
  .sla-summary-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .period-control { justify-content: flex-end; }
  .welcome-row h2 { font-size: 21px; }
  .stats-grid { gap: 10px; }
  .stat-card { min-height: 128px; padding: 15px; }
  .stat-value { font-size: 25px; }
  .panel { padding: 17px 15px; }
  .priority-content { gap: 18px; }
  .priority-donut { flex-basis: 125px; width: 125px; height: 125px; }
  .priority-donut::before { width: 88px; height: 88px; }
  .priority-legend { gap: 13px; }
}

@media (max-width: 390px) {
  .stats-grid { grid-template-columns: 1fr 1fr; }
  .priority-content { align-items: flex-start; flex-direction: column; }
  .priority-legend { width: 100%; }
}
</style>
