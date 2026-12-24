<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import AICockpitPanel from '../components/AICockpitPanel.vue'
import {
  getAIBalance,
  getAIOverview,
  getAIUsageRecords,
  type AIBalance,
  type AIOverview,
  type AIUsagePeriod,
  type AIUsageRecord,
  type AIUsageStatus
} from '../api/aiManagement'

const tab = ref<'usage' | 'cockpit'>('usage')
const period = ref<AIUsagePeriod>('week')
const allDates = ref(false)
const statusFilter = ref<'' | AIUsageStatus>('')
const overview = ref<AIOverview | null>(null)
const records = ref<AIUsageRecord[]>([])
const balance = ref<AIBalance | null>(null)
const totalRecords = ref(0)
const totalPages = ref(1)
const page = ref(1)
const pageSize = 12
const loading = ref(false)
const recordsLoading = ref(false)
const balanceLoading = ref(false)
const errorMessage = ref('')
const balanceError = ref('')
const recordsError = ref('')
const rangeLabel = computed(() => ({ today: '今天', week: '本周', month: '本月' })[period.value])
let overviewRequest = 0
let recordsRequest = 0

const summary = computed(() => overview.value?.summary)
const currency = computed(() => overview.value?.provider.currency || 'CNY')
const maxDailyCalls = computed(() => Math.max(1, ...((overview.value?.daily_trend ?? []).map(item => item.calls))))
const chartPoints = computed(() => overview.value?.daily_trend ?? [])

function formatNumber(value: number | null | undefined) {
  return Number(value ?? 0).toLocaleString('zh-CN')
}

function formatCost(value: number | string | null | undefined, code = currency.value) {
  const amount = Number(value ?? 0)
  return new Intl.NumberFormat('zh-CN', {
    style: 'currency',
    currency: code,
    minimumFractionDigits: 4,
    maximumFractionDigits: 8
  }).format(Number.isFinite(amount) ? amount : 0)
}

function formatDate(value: string | null | undefined) {
  if (!value) return '—'
  const normalized = /(Z|[+-]\d{2}:\d{2})$/.test(value) ? value : `${value}Z`
  const date = new Date(normalized)
  if (Number.isNaN(date.getTime())) return value
  return date.toLocaleString('zh-CN', {
    timeZone: 'UTC',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false
  })
}

function shortDate(value: string) {
  const date = new Date(`${value}T00:00:00Z`)
  return Number.isNaN(date.getTime())
    ? value
    : date.toLocaleDateString('zh-CN', { month: '2-digit', day: '2-digit', timeZone: 'UTC' })
}

function barHeight(calls: number) {
  return `${Math.max(calls > 0 ? 10 : 3, Math.round(calls / maxDailyCalls.value * 100))}%`
}

function requestLabel(type: string) {
  return ({
    AGENT_CHAT: '多轮问答',
    AGENT_SEARCH: 'AI 助手检索',
    KNOWLEDGE_DRAFT: '知识草稿生成'
  } as Record<string, string>)[type] ?? '工单分析'
}

function roleLabel(role: string | null) {
  if (role === 'ADMIN') return '管理员'
  if (role === 'AGENT') return 'Agent'
  if (role === 'USER') return '普通用户'
  return '系统任务'
}

async function loadRecords() {
  const snapshot = overview.value
  if (!snapshot) return
  const request = ++recordsRequest
  recordsLoading.value = true
  recordsError.value = ''
  try {
    const { data } = await getAIUsageRecords({
      page: page.value,
      page_size: pageSize,
      status: statusFilter.value || undefined,
      start_at: allDates.value ? undefined : snapshot.start_at,
      end_at: snapshot.end_at
    })
    if (request !== recordsRequest) return
    records.value = data.items
    totalRecords.value = data.total
    totalPages.value = Math.max(1, data.total_pages)
  } catch {
    if (request !== recordsRequest) return
    recordsError.value = '调用记录加载失败，请重新加载。'
    records.value = []
    totalRecords.value = 0
  } finally {
    if (request === recordsRequest) recordsLoading.value = false
  }
}

async function loadAll() {
  const request = ++overviewRequest
  ++recordsRequest
  loading.value = true
  recordsLoading.value = false
  errorMessage.value = ''
  recordsError.value = ''
  page.value = 1
  totalRecords.value = 0
  records.value = []
  overview.value = null
  try {
    const { data } = await getAIOverview(period.value)
    if (request !== overviewRequest) return
    overview.value = data
    await loadRecords()
  } catch {
    if (request === overviewRequest) errorMessage.value = '用量统计读取失败，请检查后端服务和 ai_usage_records 表。'
  } finally {
    if (request === overviewRequest) loading.value = false
  }
}

async function refreshBalance() {
  balanceLoading.value = true
  balanceError.value = ''
  try {
    const response = await getAIBalance()
    balance.value = response.data
    if (!response.data.configured) balanceError.value = response.data.message
  } catch (error) {
    balance.value = null
    balanceError.value = error instanceof Error ? error.message : '余额查询失败，请稍后重试。'
  } finally {
    balanceLoading.value = false
  }
}

function changePage(nextPage: number) {
  if (nextPage < 1 || nextPage > totalPages.value || nextPage === page.value) return
  page.value = nextPage
  void loadRecords()
}

watch(period, () => {
  void loadAll()
})

watch([statusFilter, allDates], () => {
  page.value = 1
  void loadRecords()
})

onMounted(() => {
  void loadAll()
  void refreshBalance()
})
</script>

<template>
  <section class="ai-admin-page">
    <header class="page-heading">
      <div>
        <p class="eyebrow">FLOWDESK · AI OPERATIONS</p>
        <h1>AI 智能管理中心</h1>
        <p v-if="tab === 'usage'" class="subtitle">仅统计 FlowDesk 发起的远程模型请求。余额查询和本地规则分析不计入调用次数。</p>
      </div>
      <div v-if="tab === 'usage'" class="heading-actions">
        <label class="period-control">
          <span>统计范围</span>
          <select v-model="period" aria-label="选择统计范围">
            <option value="today">今天</option>
            <option value="week">本周</option>
            <option value="month">本月</option>
          </select>
        </label>
        <button class="primary-button" type="button" :disabled="loading" @click="loadAll">
          {{ loading ? '更新中…' : '↻ 刷新数据' }}
        </button>
      </div>
    </header>

    <nav class="ai-nav" aria-label="AI 管理中心视图">
      <button type="button" :aria-pressed="tab === 'cockpit'" @click="tab = 'cockpit'">驾驶舱</button>
      <button type="button" :aria-pressed="tab === 'usage'" @click="tab = 'usage'">用量与费用</button>
    </nav>
    <AICockpitPanel v-if="tab === 'cockpit'" />
    <template v-else>

    <div v-if="errorMessage" class="error-banner" role="alert">
      <span>{{ errorMessage }}</span>
      <button type="button" @click="loadAll">重新加载</button>
    </div>

    <p v-if="!overview && loading" role="status">正在读取用量统计…</p>
    <template v-if="overview">
      <section class="provider-panel panel">
        <div class="provider-main">
          <div class="provider-mark">✦</div>
          <div class="provider-copy">
            <div class="provider-title-line">
              <h2>{{ overview?.provider.name ?? 'AI 模型服务' }}</h2>
              <span class="status-pill" :class="overview?.provider.configured ? 'status-on' : 'status-off'">
                {{ overview?.provider.configured ? '已配置' : '未配置' }}
              </span>
            </div>
            <p>当前模型：<strong>{{ overview?.provider.model ?? '—' }}</strong></p>
            <p class="provider-url">{{ overview?.provider.base_url || '等待加载模型服务地址' }}</p>
          </div>
        </div>
        <div class="provider-side">
          <span class="provider-label">远程 AI 服务</span>
          <strong :class="overview?.provider.enabled && overview?.provider.configured ? 'text-success' : 'text-muted'">
            {{ overview?.provider.enabled && overview?.provider.configured ? '配置已就绪' : '未启用或未配置' }}
          </strong>
          <small>统计截至 {{ formatDate(overview.end_at) }} UTC</small>
        </div>
      </section>

      <div class="stats-grid">
        <article class="stat-card">
          <div class="stat-card-top"><span class="stat-label">API 调用次数</span><span class="stat-icon blue">↗</span></div>
          <strong class="stat-value">{{ loading ? '—' : formatNumber(summary?.total_calls) }}</strong>
          <span class="stat-description">成功 {{ formatNumber(summary?.success_calls) }} 次 · 失败 {{ formatNumber(summary?.failed_calls) }} 次</span>
        </article>
        <article class="stat-card">
          <div class="stat-card-top"><span class="stat-label">统计期 Token</span><span class="stat-icon violet">⌘</span></div>
          <strong class="stat-value">{{ loading ? '—' : formatNumber(summary?.total_tokens) }}</strong>
          <span class="stat-description">输入 {{ formatNumber(summary?.input_tokens) }} · 输出 {{ formatNumber(summary?.output_tokens) }}</span>
        </article>
        <article class="stat-card">
          <div class="stat-card-top"><span class="stat-label">预估 API 费用</span><span class="stat-icon amber">￥</span></div>
          <strong class="stat-value">{{ summary?.usage_available_calls ? formatCost(summary.estimated_cost) : '—' }}</strong>
          <span class="stat-description">{{ summary?.usage_available_calls || 0 }} / {{ summary?.total_calls || 0 }} 次返回用量</span>
        </article>
        <article class="stat-card">
          <div class="stat-card-top"><span class="stat-label">API 成功率</span><span class="stat-icon green">✓</span></div>
          <strong class="stat-value">{{ !summary?.total_calls ? '—' : `${summary.success_rate_percent.toFixed(1)}%` }}</strong>
          <span class="stat-description">本地降级 {{ formatNumber(summary?.fallback_calls) }} 次</span>
        </article>
      </div>

      <div class="content-grid">
        <section class="panel usage-panel">
          <div class="panel-heading">
            <div>
              <h2>AI 使用趋势</h2>
              <p>按 UTC 日期统计远程模型调用次数。</p>
            </div>
            <span class="range-label">{{ rangeLabel }}</span>
          </div>
          <div v-if="loading" class="empty-state compact">正在加载趋势数据…</div>
          <div v-else-if="!chartPoints.length" class="empty-state compact">
            <strong>{{ rangeLabel }}尚无远程调用</strong>
            <template v-if="overview.provider.configured">
              <p>在工单详情中点击「开始分析」，再回来刷新。远程分析可能产生费用。</p>
              <RouterLink class="ticket-link" to="/tickets">查看工单</RouterLink>
            </template>
            <p v-else>启用远程 AI 并配置密钥后，新的远程请求将显示在这里。</p>
          </div>
          <div v-else class="usage-chart">
            <div v-for="point in chartPoints" :key="point.date" class="chart-column">
              <strong>{{ point.calls }}</strong>
              <div class="bar-area"><span class="bar" :style="{ height: barHeight(point.calls) }"></span></div>
              <small>{{ shortDate(point.date) }}</small>
              <span class="chart-tooltip">{{ formatNumber(point.total_tokens) }} Token</span>
            </div>
          </div>
          <div v-if="chartPoints.length" class="chart-legend"><span></span> API 调用次数 <small>悬停柱形可查看 Token</small></div>
        </section>

        <section class="panel breakdown-panel">
          <div class="panel-heading">
            <div>
              <h2>Token 消耗构成</h2>
              <p>统计范围内的输入、缓存命中与输出用量。</p>
            </div>
          </div>
          <div class="token-total">{{ formatNumber(summary?.total_tokens) }} <small>Tokens</small></div>
          <div class="token-row">
            <div class="token-label"><span>输入 Token</span><strong>{{ formatNumber(summary?.input_tokens) }}</strong></div>
            <div class="token-track"><span class="input-fill" :style="{ width: `${summary?.total_tokens ? (summary.input_tokens / summary.total_tokens * 100) : 0}%` }"></span></div>
          </div>
          <div class="token-row">
            <div class="token-label"><span>缓存命中</span><strong>{{ formatNumber(summary?.cached_input_tokens) }}</strong></div>
            <div class="token-track"><span class="cache-fill" :style="{ width: `${summary?.total_tokens ? (summary.cached_input_tokens / summary.total_tokens * 100) : 0}%` }"></span></div>
          </div>
          <div class="token-row">
            <div class="token-label"><span>输出 Token</span><strong>{{ formatNumber(summary?.output_tokens) }}</strong></div>
            <div class="token-track"><span class="output-fill" :style="{ width: `${summary?.total_tokens ? (summary.output_tokens / summary.total_tokens * 100) : 0}%` }"></span></div>
          </div>
          <p class="breakdown-note">缓存命中 Token 已包含在输入 Token 中，不会重复计入总量。</p>
        </section>
      </div>

    </template>

    <div class="content-grid lower-grid">
      <section class="panel balance-panel">
        <div class="panel-heading">
          <div>
            <h2>DeepSeek 账户余额</h2>
            <p>直接向 DeepSeek 官方余额接口查询，不产生模型 Token 用量。</p>
          </div>
          <button class="secondary-button" type="button" :disabled="balanceLoading" @click="refreshBalance">
            {{ balanceLoading ? '查询中…' : '查询余额' }}
          </button>
        </div>
        <div v-if="balanceError" class="inline-error">{{ balanceError }}</div>
        <div v-else-if="balance?.balance_infos.length" class="balance-grid">
          <article v-for="item in balance.balance_infos" :key="item.currency" class="balance-card">
            <span>{{ item.currency }} 可用余额</span>
            <strong>{{ Number(item.total_balance).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) }}</strong>
            <div><span>充值余额</span><b>{{ item.topped_up_balance }}</b></div>
            <div><span>赠送余额</span><b>{{ item.granted_balance }}</b></div>
          </article>
        </div>
        <div v-else class="balance-empty">
          <strong>{{ balance?.configured ? '暂未返回余额信息' : '等待查询账户余额' }}</strong>
          <p>{{ balance?.message ?? '点击右上角查询余额，查看 DeepSeek 账户剩余额度。' }}</p>
        </div>
        <small v-if="balance?.checked_at" class="checked-at">最近查询：{{ formatDate(balance.checked_at) }} UTC</small>
      </section>

      <section class="panel model-panel">
        <div class="panel-heading">
          <div>
            <h2>模型使用情况</h2>
            <p>按模型汇总调用量和预估费用。</p>
          </div>
        </div>
        <p v-if="!overview" class="balance-empty">{{ loading ? '正在读取模型用量…' : '模型用量暂不可用' }}</p>
        <div v-else-if="overview.model_breakdown.length" class="model-list">
          <div v-for="item in overview.model_breakdown" :key="item.model" class="model-row">
            <div class="model-name"><strong>{{ item.model }}</strong><span>{{ formatNumber(item.calls) }} 次调用</span></div>
            <div class="model-values"><span>{{ formatNumber(item.total_tokens) }} Tokens</span><strong>{{ formatCost(item.estimated_cost) }}</strong></div>
          </div>
        </div>
        <div v-else class="balance-empty">
          <strong>暂无模型用量</strong>
          <p>{{ rangeLabel }}没有远程请求。</p>
        </div>
      </section>
    </div>

    <section v-if="overview" class="panel records-panel">
      <div class="panel-heading records-heading">
        <div>
          <h2>{{ allDates ? '历史' : rangeLabel }} API 调用记录</h2>
          <p>仅保存调用元数据和 Token 用量，不保存工单内容、提示词或 API Key。</p>
        </div>
        <div class="record-controls">
          <label class="history-filter"><input v-model="allDates" type="checkbox">全部日期</label>
          <select v-model="statusFilter" aria-label="按调用状态筛选">
            <option value="">全部状态</option>
            <option value="SUCCESS">调用成功</option>
            <option value="FAILED">调用失败</option>
          </select>
          <span v-if="!recordsError && !recordsLoading" class="record-count">共 {{ formatNumber(totalRecords) }} 条</span>
        </div>
      </div>

      <div v-if="recordsLoading" class="empty-state">正在加载调用记录…</div>
      <div v-else-if="recordsError" class="empty-state" role="alert">
        <strong>{{ recordsError }}</strong>
        <button class="secondary-button" type="button" @click="loadRecords">重新加载</button>
      </div>
      <div v-else-if="statusFilter && !records.length" class="empty-state">
        <strong>{{ allDates ? '历史记录中' : rangeLabel }}没有{{ statusFilter === 'FAILED' ? '失败' : '成功' }}的调用</strong>
        <button class="secondary-button" type="button" @click="statusFilter = ''">查看全部状态</button>
      </div>
      <div v-else-if="!records.length" class="empty-state">
        <span class="empty-symbol">✦</span>
        <strong>{{ allDates ? '暂无历史调用记录' : rangeLabel + '暂无调用记录' }}</strong>
        <p>{{ allDates ? '升级前未保存的调用无法补录。' : '勾选「全部日期」可查找更早的调用。' }}</p>
      </div>
      <div v-else class="table-scroll">
        <table class="records-table">
          <thead>
            <tr>
              <th>调用时间（UTC）</th>
              <th>操作人</th>
              <th>模型</th>
              <th>状态</th>
              <th>输入 / 输出 Token</th>
              <th>总 Token</th>
              <th>预估费用</th>
              <th>耗时</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="item in records" :key="item.id">
              <td>{{ formatDate(item.created_at) }}<small>#{{ item.id }}</small></td>
              <td><strong>{{ item.actor_username || '未知用户' }}</strong><small>{{ roleLabel(item.actor_role) }}</small></td>
              <td>{{ item.model }}<small>{{ requestLabel(item.request_type) }}</small></td>
              <td>
                <span class="status-pill" :class="item.status === 'SUCCESS' ? 'status-on' : 'status-off'">
                  {{ item.status === 'SUCCESS' ? '成功' : '失败' }}
                </span>
                <small v-if="item.fallback_used" class="fallback-label">已降级</small>
                <small v-if="item.error_code">{{ item.error_code }}</small>
              </td>
              <td>{{ formatNumber(item.input_tokens) }} / {{ formatNumber(item.output_tokens) }}</td>
              <td>{{ formatNumber(item.total_tokens) }}<small v-if="!item.usage_available">用量未返回</small></td>
              <td>{{ item.usage_available ? formatCost(item.estimated_cost, item.currency) : '—' }}</td>
              <td>{{ item.duration_ms == null ? '—' : `${item.duration_ms} ms` }}</td>
            </tr>
          </tbody>
        </table>
      </div>

      <div v-if="totalRecords > pageSize" class="pagination">
        <span>第 {{ page }} / {{ totalPages }} 页</span>
        <div>
          <button type="button" :disabled="page <= 1 || recordsLoading" @click="changePage(page - 1)">上一页</button>
          <button type="button" :disabled="page >= totalPages || recordsLoading" @click="changePage(page + 1)">下一页</button>
        </div>
      </div>
    </section>

    <p class="disclaimer">
      费用按每次调用时配置的单价估算，未返回用量的请求不计入估算。实际扣费以服务商账单为准。
      统计数据从启用本版本并执行数据库迁移后开始累计，无法补算历史调用。
    </p>
    </template>
  </section>
</template>

<style scoped>
.ai-nav{display:flex;flex-wrap:wrap;gap:8px}
.ai-nav button{padding:8px 14px;min-height:38px;border:1px solid #dae4f3;border-radius:9px;background:#fff;color:#41618e;font:inherit;font-size:13px;cursor:pointer}
.ai-nav button[aria-pressed=true]{background:#e9f1ff;border-color:#a7c3ff;color:#245fc1;font-weight:700}
.history-filter{display:flex;align-items:center;gap:5px;font-size:12px;color:#42597a;white-space:nowrap;cursor:pointer}
.history-filter input{accent-color:#2864ed;margin:0}
.record-controls{flex-wrap:wrap}
.ticket-link{margin-top:12px;padding:7px 15px;background:#edf4ff;color:#2359c7;border-radius:8px;text-decoration:none;font-size:12px;font-weight:600}
.ticket-link:hover{background:#dbe9ff}
.records-panel .empty-state button{margin-top:10px}

.ai-admin-page{display:flex;flex-direction:column;gap:20px;color:#17243b}.page-heading{display:flex;justify-content:space-between;align-items:flex-end;gap:22px;margin-bottom:2px}.eyebrow{margin:0 0 8px;color:#3975f2;font-size:10px;font-weight:800;letter-spacing:.14em}.page-heading h1{margin:0;color:#17243b;font-size:27px;letter-spacing:-.04em}.subtitle{margin:8px 0 0;color:#8292aa;font-size:13px}.heading-actions{display:flex;align-items:center;gap:12px}.period-control{display:flex;align-items:center;gap:9px;color:#8292aa;font-size:12px}.period-control select,.record-controls select{min-height:39px;padding:0 12px;border:1px solid #dce5f1;border-radius:10px;background:#fff;color:#263954;font:inherit}.primary-button,.secondary-button{min-height:39px;padding:0 15px;border-radius:10px;font:inherit;font-size:12px;font-weight:700;cursor:pointer}.primary-button{border:1px solid #2864ed;background:#2864ed;color:#fff}.secondary-button{border:1px solid #dce5f1;background:#fff;color:#2864ed}.primary-button:disabled,.secondary-button:disabled{opacity:.55;cursor:wait}.panel,.stat-card{border:1px solid #e1e9f3;border-radius:17px;background:#fff;box-shadow:0 7px 24px rgba(27,51,88,.035)}.provider-panel{display:flex;justify-content:space-between;align-items:center;gap:22px;padding:20px 22px}.provider-main{display:flex;align-items:center;gap:14px;min-width:0}.provider-mark{width:45px;height:45px;display:grid;place-items:center;flex:0 0 45px;border-radius:14px;background:#edf3ff;color:#326ef0;font-size:24px}.provider-copy{min-width:0}.provider-title-line{display:flex;align-items:center;gap:12px}.provider-title-line h2{margin:0;font-size:16px}.provider-copy p{margin:6px 0 0;color:#71839d;font-size:12px}.provider-copy p strong{color:#263954}.provider-url{font-size:11px!important}.provider-side{display:flex;flex-direction:column;align-items:flex-end;gap:5px;text-align:right}.provider-label{color:#92a1b6;font-size:11px}.provider-side strong{font-size:13px}.provider-side small{color:#98a6b9;font-size:10px}.text-success{color:#0b9b6b}.text-muted{color:#8997aa}.status-pill{display:inline-flex;align-items:center;padding:5px 9px;border-radius:999px;font-size:10px;font-weight:750;white-space:nowrap}.status-on{background:#eafaf3;color:#0b9868}.status-off{background:#fff0ef;color:#dc4b4b}.stats-grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:14px}.stat-card{padding:17px 18px;display:flex;flex-direction:column;gap:9px;min-width:0}.stat-card-top{display:flex;align-items:center;justify-content:space-between}.stat-label{color:#7d8da5;font-size:12px;font-weight:650}.stat-icon{width:31px;height:31px;display:grid;place-items:center;border-radius:10px;font-size:15px;font-weight:800}.stat-icon.blue{background:#edf4ff;color:#3477f6}.stat-icon.violet{background:#f2efff;color:#8458ed}.stat-icon.amber{background:#fff7e7;color:#d58b17}.stat-icon.green{background:#eafaf3;color:#0b9b6b}.stat-value{color:#182b49;font-size:26px;line-height:1.1;font-weight:800;letter-spacing:-.04em;overflow-wrap:anywhere}.stat-description{color:#92a0b3;font-size:10px}.content-grid{display:grid;grid-template-columns:minmax(0,1.35fr) minmax(320px,1fr);gap:16px}.lower-grid{grid-template-columns:minmax(0,1fr) minmax(0,1fr)}.usage-panel,.breakdown-panel,.balance-panel,.model-panel,.records-panel{padding:20px}.panel-heading{display:flex;align-items:center;justify-content:space-between;gap:15px;margin-bottom:18px}.panel-heading h2{margin:0;color:#1d304d;font-size:15px}.panel-heading p{margin:6px 0 0;color:#92a0b3;font-size:11px}.range-label,.record-count{padding:6px 9px;border-radius:8px;background:#f2f5fa;color:#6d7f99;font-size:10px;white-space:nowrap}.usage-chart{height:185px;display:flex;align-items:flex-end;gap:12px;padding:6px 2px 0;overflow-x:auto}.chart-column{position:relative;flex:1;min-width:30px;height:100%;display:flex;flex-direction:column;align-items:center;justify-content:flex-end;gap:6px}.chart-column>strong{color:#526781;font-size:10px}.bar-area{width:100%;height:125px;display:flex;align-items:flex-end;justify-content:center;border-bottom:1px solid #e9eef5}.bar{width:min(28px,70%);min-height:3px;border-radius:6px 6px 2px 2px;background:linear-gradient(180deg,#5b91ff,#3472ed);transition:height .2s}.chart-column small{color:#9aa8ba;font-size:9px}.chart-tooltip{position:absolute;top:0;display:none;padding:5px 7px;border-radius:6px;background:#17243b;color:#fff;font-size:9px;white-space:nowrap}.chart-column:hover .chart-tooltip{display:block}.chart-legend{display:flex;align-items:center;gap:7px;margin-top:15px;color:#72849d;font-size:10px}.chart-legend>span{width:8px;height:8px;border-radius:3px;background:#4380f5}.chart-legend small{margin-left:auto;color:#a0adbd}.token-total{margin:2px 0 22px;color:#1b304f;font-size:27px;font-weight:800;letter-spacing:-.04em}.token-total small{color:#95a2b4;font-size:11px;font-weight:500;letter-spacing:0}.token-row{margin:14px 0}.token-label{display:flex;justify-content:space-between;margin-bottom:7px;color:#75869f;font-size:11px}.token-label strong{color:#243955}.token-track{height:8px;overflow:hidden;border-radius:99px;background:#f0f3f8}.token-track span{display:block;height:100%;border-radius:99px}.input-fill{background:#3978f4}.cache-fill{background:#11b981}.output-fill{background:#8b65ef}.breakdown-note{margin:18px 0 0;color:#9aa8ba;font-size:10px;line-height:1.7}.balance-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:12px}.balance-card{padding:15px;border:1px solid #e8eef6;border-radius:12px;background:#fafbfd}.balance-card>span{color:#8797ad;font-size:11px}.balance-card>strong{display:block;margin:7px 0 14px;color:#142c4c;font-size:25px}.balance-card div{display:flex;justify-content:space-between;margin-top:7px;color:#8a9ab0;font-size:10px}.balance-card b{color:#50637e;font-weight:650}.balance-empty,.empty-state{min-height:110px;display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center;color:#8a9ab0}.balance-empty strong,.empty-state strong{color:#657994;font-size:12px}.balance-empty p,.empty-state p{max-width:460px;margin:7px 0 0;font-size:10px;line-height:1.7}.empty-state.compact{min-height:145px}.inline-error{padding:11px 12px;border-radius:9px;background:#fff2f1;color:#d34b4b;font-size:11px}.checked-at{display:block;margin-top:12px;color:#9aa8ba;font-size:10px}.model-list{display:flex;flex-direction:column;gap:0}.model-row{display:flex;justify-content:space-between;gap:12px;padding:13px 0;border-bottom:1px solid #edf1f6}.model-row:first-child{padding-top:0}.model-row:last-child{border-bottom:0}.model-name,.model-values{display:flex;flex-direction:column;gap:5px}.model-name strong{color:#2c405d;font-size:12px}.model-name span,.model-values span{color:#93a1b4;font-size:10px}.model-values{text-align:right}.model-values strong{color:#1d3455;font-size:12px}.records-panel{padding:0;overflow:hidden}.records-heading{padding:20px 20px 0}.record-controls{display:flex;align-items:center;gap:9px}.record-controls select{min-height:33px;font-size:11px}.table-scroll{width:100%;overflow-x:auto}.records-table{width:100%;border-collapse:collapse;white-space:nowrap}.records-table th{padding:12px 15px;background:#f6f8fc;color:#7c8da5;text-align:left;font-size:10px;font-weight:750}.records-table td{padding:13px 15px;border-top:1px solid #edf1f6;color:#536782;font-size:10px}.records-table td strong{display:block;color:#314661;font-size:11px}.records-table td small{display:block;margin-top:4px;color:#98a6b8;font-size:9px}.fallback-label{color:#d58b17!important}.records-panel>.empty-state{padding:28px 20px}.empty-symbol{margin-bottom:9px;color:#7196e8;font-size:25px}.pagination{display:flex;justify-content:space-between;align-items:center;padding:13px 20px;border-top:1px solid #edf1f6;color:#8b9bb0;font-size:10px}.pagination div{display:flex;gap:7px}.pagination button{padding:7px 11px;border:1px solid #dce5f1;border-radius:8px;background:#fff;color:#41618e;font-size:10px;cursor:pointer}.pagination button:disabled{opacity:.45;cursor:not-allowed}.disclaimer{margin:0;color:#9aa8ba;font-size:10px;line-height:1.7}.error-banner{display:flex;justify-content:space-between;align-items:center;gap:12px;padding:12px 15px;border:1px solid #ffd5d2;border-radius:10px;background:#fff5f4;color:#d44c4c;font-size:12px}.error-banner button{border:0;background:transparent;color:#c53f3f;font:inherit;font-weight:700;cursor:pointer}
@media(max-width:1120px){.stats-grid{grid-template-columns:repeat(2,minmax(0,1fr))}.content-grid{grid-template-columns:1fr}.lower-grid{grid-template-columns:1fr}}
@media(max-width:720px){.page-heading{align-items:flex-start;flex-direction:column}.page-heading h1{font-size:23px}.heading-actions{width:100%;justify-content:space-between}.provider-panel{align-items:flex-start;flex-direction:column}.provider-side{align-items:flex-start;text-align:left}.stats-grid{grid-template-columns:1fr 1fr;gap:9px}.stat-card{padding:14px}.stat-value{font-size:21px}.usage-panel,.breakdown-panel,.balance-panel,.model-panel{padding:16px}.records-heading{align-items:flex-start;flex-direction:column;padding:16px 16px 0}.record-controls{width:100%;justify-content:space-between}.chart-legend small{display:none}}
@media(max-width:430px){.stats-grid{grid-template-columns:1fr}.heading-actions{align-items:flex-start;flex-direction:column}.period-control{width:100%;justify-content:space-between}.period-control select{flex:1}}
</style>
