<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import {
  getAgentPerformanceOverview,
  getMyAgentPerformance,
  type AgentPerformanceMetrics,
  type AgentPerformanceOverview,
  type AgentPerformancePeriod,
  type AgentPerformanceScore,
  type MyAgentPerformance
} from '../api/agentPerformance'
import { useAuthStore } from '../stores/auth'

const authStore = useAuthStore()
const isAdmin = computed(() => authStore.user?.role_code === 'ADMIN')
const selectedPeriod = ref<AgentPerformancePeriod>('week')
const overview = ref<AgentPerformanceOverview | null>(null)
const personal = ref<MyAgentPerformance | null>(null)
const loading = ref(true)
const refreshing = ref(false)
const errorMessage = ref('')
const lastUpdatedAt = ref<Date | null>(null)
let requestId = 0

const periodLabel = computed(() => {
  if (selectedPeriod.value === 'today') return '今天'
  if (selectedPeriod.value === 'month') return '本月'
  return '本周'
})

const metrics = computed<AgentPerformanceMetrics | null>(() => {
  if (isAdmin.value) return overview.value?.summary ?? null
  return personal.value?.agent.metrics ?? null
})

const agentRows = computed(() => overview.value?.agents ?? [])
const personalAgent = computed(() => personal.value?.agent ?? null)
const personalScore = computed<AgentPerformanceScore | null>(() => personalAgent.value?.score ?? null)
const teamScoreSummary = computed(() => overview.value?.score_summary ?? null)

const statCards = computed(() => {
  const value = metrics.value
  return [
    {
      label: '期间分配工单',
      value: value?.assigned_tickets ?? 0,
      description: `${periodLabel.value}内分配给 Agent 的工单数`,
      icon: '▤',
      tone: 'blue'
    },
    {
      label: '首次响应工单',
      value: value?.first_response_tickets ?? 0,
      description: '首次 Agent 回复发生在统计期间',
      icon: '↗',
      tone: 'violet'
    },
    {
      label: '首次解决工单',
      value: value?.first_resolved_tickets ?? 0,
      description: '首次进入已解决状态的工单',
      icon: '✓',
      tone: 'green'
    },
    {
      label: '当前处理中',
      value: value?.active_tickets ?? 0,
      description: '当前分配且尚未解决的工单',
      icon: '◷',
      tone: 'amber'
    }
  ]
})

function formatScore(value: number | null) {
  return value === null ? '暂无评分' : value.toFixed(1)
}

function gradeLabel(value: string | null) {
  if (value === 'A') return '优秀'
  if (value === 'B') return '良好'
  if (value === 'C') return '合格'
  if (value === 'D') return '待改进'
  return '未评级'
}

function scoreStatusLabel(value: string) {
  if (value === 'READY') return '样本充足'
  if (value === 'PROVISIONAL') return '暂定评分'
  return '暂无评分数据'
}

function scoreStatusDescription(score: AgentPerformanceScore | null) {
  if (!score || score.status === 'NO_DATA') {
    return '当前没有可评估的 SLA 事件。请启用 SLA 策略，并在统计周期内产生首次响应或首次解决记录。'
  }
  if (score.status === 'PROVISIONAL') {
    return `当前纳入评分的 SLA 事件为 ${score.sample_count} 个，样本较少，评分仅供参考。`
  }
  return `当前纳入评分的 SLA 事件为 ${score.sample_count} 个，达到本系统的基础样本门槛。`
}

function scoreTone(value: number | null) {
  if (value === null) return 'unknown'
  if (value >= 90) return 'good'
  if (value >= 80) return 'positive'
  if (value >= 70) return 'warning'
  return 'critical'
}

function scoreBarWidth(value: number | null) {
  return value === null ? '0%' : `${Math.max(0, Math.min(100, value))}%`
}

function formatMinutes(value: number | null) {
  if (value === null) return '暂无数据'
  if (value < 60) return `${value.toFixed(1)} 分钟`
  const hours = Math.floor(value / 60)
  const minutes = Math.round(value % 60)
  return minutes ? `${hours} 小时 ${minutes} 分钟` : `${hours} 小时`
}

function formatHours(value: number | null) {
  if (value === null) return '暂无数据'
  if (value < 1) return `${Math.round(value * 60)} 分钟`
  if (value < 24) return `${value.toFixed(1)} 小时`
  return `${(value / 24).toFixed(1)} 天`
}

function formatPercent(value: number | null) {
  return value === null ? '暂无数据' : `${value.toFixed(1)}%`
}

function formatWindow(value: string) {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return date.toLocaleString('zh-CN', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    timeZone: 'UTC'
  })
}

function slaWidth(value: number | null) {
  return value === null ? '0%' : `${Math.max(0, Math.min(100, value))}%`
}

function slaTone(value: number | null) {
  if (value === null) return 'unknown'
  if (value >= 90) return 'good'
  if (value >= 75) return 'warning'
  return 'critical'
}

async function loadPerformance(silent = false) {
  const currentRequestId = ++requestId
  if (silent) refreshing.value = true
  else loading.value = true
  errorMessage.value = ''

  try {
    if (isAdmin.value) {
      const response = await getAgentPerformanceOverview(selectedPeriod.value)
      if (currentRequestId !== requestId) return
      overview.value = response.data
      personal.value = null
    } else {
      const response = await getMyAgentPerformance(selectedPeriod.value)
      if (currentRequestId !== requestId) return
      personal.value = response.data
      overview.value = null
    }
    lastUpdatedAt.value = new Date()
  } catch (error) {
    if (currentRequestId !== requestId) return
    console.error('加载 Agent 绩效失败：', error)
    errorMessage.value = '绩效数据加载失败，请检查后端服务后重试。'
  } finally {
    if (currentRequestId === requestId) {
      loading.value = false
      refreshing.value = false
    }
  }
}

watch(selectedPeriod, () => {
  void loadPerformance()
})

onMounted(() => {
  void loadPerformance()
})
</script>

<template>
  <section class="performance-page">
    <header class="page-heading">
      <div>
        <p class="eyebrow">FLOWDESK · SERVICE PERFORMANCE</p>
        <h2>{{ isAdmin ? 'Agent 绩效总览' : '我的绩效' }}</h2>
        <p class="page-description">
          {{ isAdmin ? '比较团队工作量、响应效率与 SLA 达标情况。' : '查看你的工单处理量、响应速度、解决效率和 SLA 表现。' }}
        </p>
      </div>
      <div class="heading-actions">
        <label class="period-control">
          <span>统计范围</span>
          <select v-model="selectedPeriod" aria-label="选择绩效统计范围">
            <option value="today">今天</option>
            <option value="week">本周</option>
            <option value="month">本月</option>
          </select>
        </label>
        <button class="refresh-button" type="button" :disabled="loading || refreshing" @click="loadPerformance(true)">
          <span aria-hidden="true">↻</span>
          {{ refreshing ? '更新中…' : '刷新数据' }}
        </button>
      </div>
    </header>

    <div v-if="lastUpdatedAt && !loading" class="update-meta">
      数据时间范围：UTC {{ formatWindow(overview?.start_at ?? personal?.start_at ?? '') }} –
      {{ formatWindow(overview?.end_at ?? personal?.end_at ?? '') }}
      <span>最近更新 {{ lastUpdatedAt.toLocaleTimeString('zh-CN') }}</span>
    </div>

    <div v-if="errorMessage" class="error-banner" role="alert">
      <span>{{ errorMessage }}</span>
      <button type="button" @click="loadPerformance()">重新加载</button>
    </div>

    <div class="stats-grid">
      <article v-for="card in statCards" :key="card.label" class="stat-card">
        <div class="stat-card-top">
          <span class="stat-label">{{ card.label }}</span>
          <span class="stat-icon" :class="`tone-${card.tone}`">{{ card.icon }}</span>
        </div>
        <strong class="stat-value">{{ loading || (!metrics && errorMessage) ? '—' : card.value }}</strong>
        <span class="stat-description">{{ card.description }}</span>
      </article>
    </div>

    <article class="panel score-panel">
      <div class="score-overview">
        <div class="score-primary">
          <p class="score-caption">{{ isAdmin ? '团队综合绩效均分' : '我的综合绩效评分' }}</p>
          <div class="score-primary-line">
            <strong>{{ formatScore(isAdmin ? (teamScoreSummary?.average_score ?? null) : (personalScore?.total_score ?? null)) }}</strong>
            <span>/ 100</span>
            <span
              v-if="!isAdmin && personalScore?.grade"
              class="grade-pill"
              :class="`score-${scoreTone(personalScore.total_score)}`"
            >{{ personalScore.grade }} · {{ gradeLabel(personalScore.grade) }}</span>
          </div>
          <p class="score-status-text">
            <template v-if="isAdmin">
              当前有 {{ teamScoreSummary?.scored_agent_count ?? 0 }} 位 Agent 获得评分（含暂定样本）。
            </template>
            <template v-else>
              {{ scoreStatusDescription(personalScore) }}
            </template>
          </p>
        </div>
        <div v-if="isAdmin" class="score-team-meta">
          <div>
            <span>本期最高分</span>
            <strong>{{ formatScore(teamScoreSummary?.top_score ?? null) }}</strong>
          </div>
          <div>
            <span>领先 Agent</span>
            <strong>{{ teamScoreSummary?.top_agent_name ?? '暂无' }}</strong>
          </div>
          <div>
            <span>参与评分</span>
            <strong>{{ teamScoreSummary?.scored_agent_count ?? 0 }} / {{ overview?.summary.agent_count ?? 0 }}</strong>
          </div>
        </div>
      </div>

      <div v-if="!isAdmin && personalScore" class="score-components">
        <div v-for="component in personalScore.components" :key="component.key" class="score-component">
          <div class="score-component-heading">
            <span>{{ component.label }} <small>权重 {{ component.weight_percent }}%</small></span>
            <strong>{{ formatPercent(component.score_percent) }}</strong>
          </div>
          <div class="score-track">
            <div class="score-track-fill" :class="`score-${scoreTone(component.score_percent)}`" :style="{ width: scoreBarWidth(component.score_percent) }"></div>
          </div>
        </div>
      </div>
    </article>

    <div class="detail-grid">
      <article class="panel detail-card">
        <div class="panel-heading">
          <div>
            <h3>首次响应效率</h3>
            <p>从工单创建到第一条 Agent 评论</p>
          </div>
          <span class="detail-icon violet">↗</span>
        </div>
        <strong class="detail-value">{{ loading ? '—' : formatMinutes(metrics?.average_first_response_minutes ?? null) }}</strong>
        <div class="detail-foot">
          <span>首次响应 SLA 达标率</span>
          <strong :class="`rate-${slaTone(metrics?.response_sla_rate_percent ?? null)}`">
            {{ loading ? '—' : formatPercent(metrics?.response_sla_rate_percent ?? null) }}
          </strong>
        </div>
        <div class="rate-track">
          <div class="rate-fill" :class="slaTone(metrics?.response_sla_rate_percent ?? null)" :style="{ width: slaWidth(metrics?.response_sla_rate_percent ?? null) }"></div>
        </div>
        <p class="detail-note">
          SLA 已评估 {{ metrics?.response_sla_evaluated_tickets ?? 0 }} 张，达标 {{ metrics?.response_sla_met_tickets ?? 0 }} 张。
        </p>
      </article>

      <article class="panel detail-card">
        <div class="panel-heading">
          <div>
            <h3>首次解决效率</h3>
            <p>从工单创建到第一次进入已解决状态</p>
          </div>
          <span class="detail-icon green">✓</span>
        </div>
        <strong class="detail-value">{{ loading ? '—' : formatHours(metrics?.average_first_resolution_hours ?? null) }}</strong>
        <div class="detail-foot">
          <span>首次解决 SLA 达标率</span>
          <strong :class="`rate-${slaTone(metrics?.resolution_sla_rate_percent ?? null)}`">
            {{ loading ? '—' : formatPercent(metrics?.resolution_sla_rate_percent ?? null) }}
          </strong>
        </div>
        <div class="rate-track">
          <div class="rate-fill" :class="slaTone(metrics?.resolution_sla_rate_percent ?? null)" :style="{ width: slaWidth(metrics?.resolution_sla_rate_percent ?? null) }"></div>
        </div>
        <p class="detail-note">
          SLA 已评估 {{ metrics?.resolution_sla_evaluated_tickets ?? 0 }} 张，达标 {{ metrics?.resolution_sla_met_tickets ?? 0 }} 张。
        </p>
      </article>
    </div>

    <article v-if="isAdmin" class="panel leaderboard-panel">
      <div class="panel-heading">
        <div>
          <h3>Agent 绩效排名</h3>
          <p>按综合绩效评分排序；样本不足的评分会标记为暂定。</p>
        </div>
        <span class="panel-total">{{ overview?.summary.agent_count ?? 0 }} 位 Agent</span>
      </div>

      <div v-if="loading" class="panel-placeholder">正在加载 Agent 绩效…</div>
      <div v-else-if="!agentRows.length" class="panel-placeholder">目前没有 Agent 数据</div>
      <div v-else class="table-wrap">
        <table class="performance-table">
          <thead>
            <tr>
              <th>排名 / Agent</th>
              <th>综合评分</th>
              <th>分配工单</th>
              <th>首次响应</th>
              <th>平均响应</th>
              <th>首次解决</th>
              <th>平均解决</th>
              <th>响应 SLA</th>
              <th>解决 SLA</th>
              <th>当前处理中</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(agent, index) in agentRows" :key="agent.agent_id">
              <td>
                <div class="agent-cell">
                  <span class="rank-number" :class="{ top: index < 3 }">{{ index + 1 }}</span>
                  <strong>{{ agent.display_name }}</strong>
                </div>
              </td>
              <td>
                <div class="score-table-cell">
                  <strong>{{ formatScore(agent.score.total_score) }}</strong>
                  <span>{{ agent.score.grade ? `${agent.score.grade} · ${gradeLabel(agent.score.grade)}` : scoreStatusLabel(agent.score.status) }}</span>
                  <small v-if="agent.score.status === 'PROVISIONAL'">样本 {{ agent.score.sample_count }}</small>
                  <details class="score-breakdown">
                    <summary>评分构成</summary>
                    <div v-for="component in agent.score.components" :key="component.key">
                      <span>{{ component.label }}（{{ component.weight_percent }}%）</span>
                      <strong>{{ formatPercent(component.score_percent) }}</strong>
                    </div>
                  </details>
                </div>
              </td>
              <td>{{ agent.metrics.assigned_tickets }}</td>
              <td>{{ agent.metrics.first_response_tickets }}</td>
              <td>{{ formatMinutes(agent.metrics.average_first_response_minutes) }}</td>
              <td><strong>{{ agent.metrics.first_resolved_tickets }}</strong></td>
              <td>{{ formatHours(agent.metrics.average_first_resolution_hours) }}</td>
              <td><span class="rate-pill" :class="`rate-${slaTone(agent.metrics.response_sla_rate_percent)}`">{{ formatPercent(agent.metrics.response_sla_rate_percent) }}</span></td>
              <td><span class="rate-pill" :class="`rate-${slaTone(agent.metrics.resolution_sla_rate_percent)}`">{{ formatPercent(agent.metrics.resolution_sla_rate_percent) }}</span></td>
              <td>{{ agent.metrics.active_tickets }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </article>

    <article v-else-if="personalAgent" class="panel personal-summary">
      <div class="panel-heading">
        <div>
          <h3>个人绩效摘要</h3>
          <p>{{ personalAgent.display_name }} · {{ periodLabel }}</p>
        </div>
      </div>
      <div class="personal-metrics">
        <div><span>分配工单</span><strong>{{ personalAgent.metrics.assigned_tickets }}</strong></div>
        <div><span>首次响应工单</span><strong>{{ personalAgent.metrics.first_response_tickets }}</strong></div>
        <div><span>首次解决工单</span><strong>{{ personalAgent.metrics.first_resolved_tickets }}</strong></div>
        <div><span>当前处理中</span><strong>{{ personalAgent.metrics.active_tickets }}</strong></div>
      </div>
    </article>

    <details class="method-note">
      <summary>查看评分规则与统计口径</summary>
      <ul>
        <li>分配工单按统计期间内的负责人分配历史去重计算；当前处理中是实时快照。</li>
        <li>首次响应按该工单第一条 Agent 评论计算；首次解决按第一次进入 RESOLVED 的历史记录计算，重新打开后再次解决不重复计入。</li>
        <li>SLA 达标率只计算已发生且有启用 SLA 策略的首次响应或首次解决事件；没有可评估事件时显示“暂无数据”。</li>
        <li>综合评分权重：首次响应 SLA 25%、首次解决 SLA 25%、响应速度 15%、解决速度 15%、团队相对工作量 20%。</li>
        <li>速度得分按“该工单 SLA 目标时长 ÷ 实际耗时 × 100”计算，最高 100 分；工作量得分按首次解决数量相对团队最高值计算。</li>
        <li>缺少数据的评分项不计入分母并按可用权重重新归一；没有可评估 SLA 事件时不生成综合分。少于 5 个 SLA 事件标记为暂定评分。</li>
        <li>统计时间统一使用 UTC，与现有 FlowDesk SLA 统计口径一致。当前没有用户满意度评价数据，因此暂不虚构服务质量分。</li>
      </ul>
    </details>
  </section>
</template>

<style scoped>
.performance-page, .performance-page * { box-sizing: border-box; }
.performance-page { display: flex; flex-direction: column; gap: 20px; color: #172033; }
.page-heading, .heading-actions, .panel-heading, .stat-card-top, .detail-foot { display: flex; align-items: center; justify-content: space-between; }
.page-heading { gap: 20px; }
.eyebrow { margin: 0 0 8px; color: #64748b; font-size: 10px; font-weight: 700; letter-spacing: 1.5px; }
.page-heading h2 { margin: 0; font-size: 25px; font-weight: 750; letter-spacing: -.5px; }
.page-description { margin: 8px 0 0; color: #64748b; font-size: 13px; }
.heading-actions { gap: 10px; }
.period-control { display: flex; align-items: center; gap: 8px; color: #64748b; font-size: 12px; }
.period-control select { min-height: 36px; padding: 0 30px 0 10px; border: 1px solid #dbe2ea; border-radius: 8px; background: white; color: #334155; font: inherit; }
.refresh-button { min-height: 36px; padding: 0 12px; border: 1px solid #dbe2ea; border-radius: 8px; background: white; color: #334155; font-size: 12px; font-weight: 600; cursor: pointer; }
.refresh-button:disabled { opacity: .6; cursor: wait; }
.update-meta { display: flex; justify-content: space-between; gap: 12px; color: #94a3b8; font-size: 11px; }
.error-banner { display: flex; justify-content: space-between; align-items: center; gap: 12px; padding: 12px 14px; border: 1px solid #fecaca; border-radius: 9px; background: #fff7f7; color: #b91c1c; font-size: 12px; }
.error-banner button { border: 0; background: transparent; color: #b91c1c; font-weight: 700; cursor: pointer; }
.stats-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 14px; }
.stat-card, .panel { min-width: 0; border: 1px solid #e5eaf1; border-radius: 13px; background: #fff; box-shadow: 0 3px 12px rgb(15 23 42 / 3%); }
.stat-card { min-height: 135px; padding: 18px 19px; }
.stat-card-top { gap: 10px; }
.stat-label { color: #64748b; font-size: 12px; font-weight: 600; }
.stat-icon, .detail-icon { display: grid; width: 34px; height: 34px; place-items: center; border-radius: 10px; font-size: 17px; font-weight: 700; }
.tone-blue { background: #eff6ff; color: #2563eb; }
.tone-violet { background: #f5f3ff; color: #7c3aed; }
.tone-green { background: #ecfdf5; color: #059669; }
.tone-amber { background: #fffbeb; color: #d97706; }
.stat-value { display: block; margin-top: 10px; color: #172033; font-size: 29px; line-height: 1.1; font-weight: 750; font-variant-numeric: tabular-nums; }
.stat-description { display: block; margin-top: 8px; color: #94a3b8; font-size: 11px; }
.detail-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; }
.panel { padding: 20px 21px; }
.panel-heading { gap: 14px; margin-bottom: 20px; }
.panel-heading h3 { margin: 0; color: #1e293b; font-size: 15px; font-weight: 700; }
.panel-heading p { margin: 5px 0 0; color: #94a3b8; font-size: 11px; }
.detail-icon.violet { background: #f5f3ff; color: #7c3aed; }
.detail-icon.green { background: #ecfdf5; color: #059669; }
.detail-value { display: block; margin: 0 0 20px; color: #172033; font-size: 27px; font-weight: 750; }
.detail-foot { gap: 12px; color: #64748b; font-size: 12px; }
.detail-foot strong { font-size: 14px; }
.rate-good { color: #059669; }
.rate-warning { color: #d97706; }
.rate-critical { color: #dc2626; }
.rate-unknown { color: #94a3b8; }
.rate-track { height: 8px; margin-top: 9px; overflow: hidden; border-radius: 999px; background: #f1f5f9; }
.rate-fill { height: 100%; border-radius: inherit; transition: width .3s ease; }
.rate-fill.good { background: #10b981; }
.rate-fill.warning { background: #f59e0b; }
.rate-fill.critical { background: #ef4444; }
.rate-fill.unknown { background: #cbd5e1; }
.detail-note { margin: 10px 0 0; color: #94a3b8; font-size: 10px; }
.panel-total { padding: 5px 9px; border-radius: 6px; background: #f1f5f9; color: #64748b; font-size: 11px; white-space: nowrap; }
.table-wrap { width: 100%; overflow-x: auto; }
.performance-table { width: 100%; border-collapse: collapse; white-space: nowrap; font-size: 12px; }
.performance-table th { padding: 11px 12px; background: #f8fafc; color: #64748b; text-align: left; font-size: 10px; font-weight: 700; }
.performance-table td { padding: 13px 12px; border-bottom: 1px solid #edf1f5; color: #475569; }
.performance-table tbody tr:last-child td { border-bottom: 0; }
.agent-cell { display: flex; align-items: center; gap: 9px; color: #1e293b; }
.rank-number { display: grid; width: 23px; height: 23px; place-items: center; border-radius: 7px; background: #f1f5f9; color: #64748b; font-size: 10px; font-weight: 700; }
.rank-number.top { background: #eff6ff; color: #2563eb; }
.rate-pill { display: inline-block; padding: 4px 7px; border-radius: 6px; background: #f8fafc; font-size: 10px; font-weight: 700; }
.panel-placeholder { padding: 30px 12px; color: #94a3b8; text-align: center; font-size: 12px; }
.personal-metrics { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; }
.personal-metrics div { display: flex; flex-direction: column; gap: 8px; padding: 15px; border-radius: 9px; background: #f8fafc; }
.personal-metrics span { color: #64748b; font-size: 11px; }
.personal-metrics strong { color: #172033; font-size: 22px; }
.method-note { padding: 16px 18px; border: 1px solid #e5eaf1; border-radius: 11px; background: #f8fafc; color: #64748b; font-size: 11px; line-height: 1.7; }
.method-note strong { color: #334155; font-size: 12px; }
.method-note ul { display: grid; gap: 4px; margin: 8px 0 0; padding-left: 18px; }
.score-panel { display: flex; flex-direction: column; gap: 18px; }
.score-overview { display: flex; align-items: center; justify-content: space-between; gap: 24px; }
.score-caption { margin: 0 0 8px; color: #64748b; font-size: 12px; font-weight: 650; }
.score-primary-line { display: flex; align-items: baseline; gap: 8px; }
.score-primary-line > strong { color: #172033; font-size: 38px; line-height: 1; font-weight: 800; font-variant-numeric: tabular-nums; }
.score-primary-line > span:nth-child(2) { color: #94a3b8; font-size: 13px; }
.grade-pill { display: inline-flex; align-items: center; padding: 5px 9px; border-radius: 999px; background: #f1f5f9; color: #475569; font-size: 11px; font-weight: 700; }
.score-status-text { max-width: 620px; margin: 9px 0 0; color: #94a3b8; font-size: 11px; line-height: 1.6; }
.score-team-meta { display: grid; grid-template-columns: repeat(3, minmax(110px, 1fr)); gap: 10px; min-width: min(58%, 500px); }
.score-team-meta div { display: flex; flex-direction: column; gap: 7px; padding: 12px 14px; border-radius: 9px; background: #f8fafc; }
.score-team-meta span { color: #94a3b8; font-size: 10px; }
.score-team-meta strong { color: #1e293b; font-size: 16px; }
.score-components { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px 22px; padding-top: 15px; border-top: 1px solid #edf1f5; }
.score-component { min-width: 0; }
.score-component-heading { display: flex; align-items: center; justify-content: space-between; gap: 10px; margin-bottom: 7px; color: #475569; font-size: 11px; }
.score-component-heading small { margin-left: 5px; color: #94a3b8; font-size: 10px; }
.score-component-heading strong { color: #172033; font-size: 11px; }
.score-track { height: 7px; overflow: hidden; border-radius: 999px; background: #eef2f7; }
.score-track-fill { height: 100%; border-radius: inherit; background: #94a3b8; }
.score-good { background: #10b981; color: #047857; }
.score-positive { background: #3b82f6; color: #1d4ed8; }
.score-warning { background: #f59e0b; color: #b45309; }
.score-critical { background: #ef4444; color: #b91c1c; }
.score-unknown { background: #cbd5e1; color: #64748b; }
.score-table-cell { display: flex; flex-direction: column; align-items: flex-start; gap: 3px; }
.score-table-cell > strong { color: #172033; font-size: 14px; }
.score-table-cell > span, .score-table-cell > small { color: #94a3b8; font-size: 10px; }
.score-breakdown { margin-top: 3px; color: #64748b; font-size: 10px; }
.score-breakdown summary { cursor: pointer; color: #2563eb; }
.score-breakdown div { display: flex; justify-content: space-between; gap: 12px; min-width: 210px; padding: 4px 0; }
.score-breakdown strong { color: #334155; }
@media (max-width: 1050px) { .stats-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
@media (max-width: 760px) { .page-heading { align-items: flex-start; flex-direction: column; } .heading-actions { width: 100%; justify-content: space-between; } .detail-grid { grid-template-columns: 1fr; } .personal-metrics { grid-template-columns: repeat(2, minmax(0, 1fr)); } .update-meta { flex-direction: column; } .score-overview { align-items: flex-start; flex-direction: column; } .score-team-meta { width: 100%; min-width: 0; } .score-components { grid-template-columns: 1fr; } }
@media (max-width: 440px) { .stats-grid { grid-template-columns: 1fr; } .heading-actions { align-items: flex-start; flex-direction: column; } }
</style>
