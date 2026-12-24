<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import {
  exportSatisfaction,
  getMySatisfaction,
  getSatisfactionOverview,
  getSatisfactionRecords,
  type SatisfactionFilters,
  type SatisfactionOverview,
  type SatisfactionRecord
} from '../api/satisfaction'
import { useAuthStore } from '../stores/auth'

const route = useRoute()
const authStore = useAuthStore()
const isAgentView = computed(() => route.name === 'my-satisfaction')
const title = computed(() => isAgentView.value ? '我的客户满意度' : '客户满意度分析')
const subtitle = computed(() => isAgentView.value
  ? '查看客户对你所处理工单的评分和服务反馈。'
  : '分析客户评价、团队满意度和 Agent 服务质量。')

const summary = ref<SatisfactionOverview | null>(null)
const records = ref<SatisfactionRecord[]>([])
const totalRecords = ref(0)
const loading = ref(false)
const exporting = ref(false)
const errorMessage = ref('')
const startDate = ref('')
const endDate = ref('')
const ratingFilter = ref('')
const keyword = ref('')

function buildDateFilters(): Pick<SatisfactionFilters, 'start_at' | 'end_at'> {
  const filters: Pick<SatisfactionFilters, 'start_at' | 'end_at'> = {}
  if (startDate.value) filters.start_at = `${startDate.value}T00:00:00`
  if (endDate.value) filters.end_at = `${endDate.value}T23:59:59`
  return filters
}

function buildRecordFilters(): SatisfactionFilters {
  const filters: SatisfactionFilters = {
    ...buildDateFilters(),
    page: 1,
    page_size: 20
  }
  if (ratingFilter.value) filters.rating = Number(ratingFilter.value)
  if (keyword.value.trim()) filters.keyword = keyword.value.trim()
  return filters
}

async function loadData() {
  if (startDate.value && endDate.value && startDate.value > endDate.value) {
    errorMessage.value = '开始日期不能晚于结束日期。'
    return
  }
  loading.value = true
  errorMessage.value = ''
  try {
    if (isAgentView.value) {
      const response = await getMySatisfaction(buildDateFilters())
      summary.value = response.data
      records.value = []
      totalRecords.value = response.data.total_ratings
    } else {
      const [summaryResponse, recordsResponse] = await Promise.all([
        getSatisfactionOverview(buildDateFilters()),
        getSatisfactionRecords(buildRecordFilters())
      ])
      summary.value = summaryResponse.data
      records.value = recordsResponse.data.items
      totalRecords.value = recordsResponse.data.total
    }
  } catch (error) {
    console.error('加载客户满意度失败：', error)
    errorMessage.value = '满意度数据加载失败，请重试。'
  } finally {
    loading.value = false
  }
}

async function downloadCsv() {
  exporting.value = true
  errorMessage.value = ''
  try {
    const response = await exportSatisfaction({
      ...buildDateFilters(),
      ...(ratingFilter.value ? { rating: Number(ratingFilter.value) } : {}),
      ...(keyword.value.trim() ? { keyword: keyword.value.trim() } : {})
    })
    const url = URL.createObjectURL(response.data)
    const anchor = document.createElement('a')
    anchor.href = url
    anchor.download = 'flowdesk_customer_satisfaction.csv'
    document.body.appendChild(anchor)
    anchor.click()
    anchor.remove()
    URL.revokeObjectURL(url)
  } catch (error) {
    console.error('导出客户满意度失败：', error)
    errorMessage.value = '导出失败，请稍后重试。'
  } finally {
    exporting.value = false
  }
}

function clearFilters() {
  startDate.value = ''
  endDate.value = ''
  ratingFilter.value = ''
  keyword.value = ''
  void loadData()
}

function formatDate(value: string) {
  const date = new Date(value.endsWith('Z') ? value : `${value}Z`)
  if (Number.isNaN(date.getTime())) return value
  return date.toLocaleString('zh-CN', {
    year: 'numeric', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit', hour12: false, timeZone: 'UTC'
  }) + ' UTC'
}

function distributionWidth(count: number) {
  const total = summary.value?.total_ratings ?? 0
  return total ? `${Math.round(count * 100 / total)}%` : '0%'
}

function stars(value: number) {
  return '★'.repeat(Math.max(0, Math.min(5, Math.round(value)))) + '☆'.repeat(5 - Math.max(0, Math.min(5, Math.round(value))))
}

onMounted(() => void loadData())
</script>

<template>
  <section class="satisfaction-page">
    <header class="page-heading">
      <div>
        <p class="eyebrow">FLOWDESK · CUSTOMER EXPERIENCE</p>
        <h1>{{ title }}</h1>
        <p class="subtitle">{{ subtitle }}</p>
      </div>
      <div class="heading-actions">
        <button class="secondary-button" type="button" :disabled="loading" @click="loadData">↻ 刷新数据</button>
        <button v-if="!isAgentView" class="primary-button" type="button" :disabled="exporting" @click="downloadCsv">
          {{ exporting ? '导出中……' : '↓ 导出 CSV' }}
        </button>
      </div>
    </header>

    <section class="filter-panel">
      <form class="filter-grid" @submit.prevent="loadData">
        <label>开始日期<input v-model="startDate" type="date"></label>
        <label>结束日期<input v-model="endDate" type="date"></label>
        <template v-if="!isAgentView">
          <label>评分筛选
            <select v-model="ratingFilter">
              <option value="">全部评分</option>
              <option value="5">5 星</option><option value="4">4 星</option>
              <option value="3">3 星</option><option value="2">2 星</option><option value="1">1 星</option>
            </select>
          </label>
          <label class="keyword-field">关键词<input v-model="keyword" maxlength="100" placeholder="工单编号、客户或反馈内容"></label>
        </template>
        <div class="filter-actions">
          <button class="primary-button" type="submit" :disabled="loading">查询</button>
          <button class="secondary-button" type="button" @click="clearFilters">清空</button>
        </div>
      </form>
    </section>

    <div v-if="errorMessage" class="error-banner" role="alert">{{ errorMessage }}</div>
    <div v-if="loading && !summary" class="state-panel">正在加载满意度数据……</div>

    <template v-if="summary">
      <div class="metric-grid">
        <article class="metric-card"><span>评价总数</span><strong>{{ summary.total_ratings.toLocaleString('zh-CN') }}</strong><small>已提交的有效评价</small></article>
        <article class="metric-card"><span>平均满意度</span><strong>{{ summary.average_rating === null ? '—' : `${summary.average_rating.toFixed(2)} / 5` }}</strong><small>基于全部评价计算</small></article>
        <article class="metric-card"><span>好评率</span><strong>{{ summary.positive_rate_percent.toFixed(1) }}%</strong><small>4 星及 5 星评价占比</small></article>
        <article class="metric-card"><span>{{ isAgentView ? '个人评价数量' : '参与评价客户' }}</span><strong>{{ summary.total_ratings.toLocaleString('zh-CN') }}</strong><small>{{ isAgentView ? '归属于当前 Agent 的评价' : '每张工单最多评价一次' }}</small></article>
      </div>

      <section class="content-grid">
        <article class="panel distribution-panel">
          <div class="panel-heading"><div><h2>评分分布</h2><p>各星级评价数量</p></div></div>
          <div v-for="item in summary.rating_distribution" :key="item.rating" class="distribution-row">
            <span class="distribution-label">{{ item.rating }} 星</span>
            <div class="distribution-track"><div class="distribution-fill" :style="{ width: distributionWidth(item.count) }"></div></div>
            <strong>{{ item.count }}</strong>
          </div>
        </article>

        <article v-if="!isAgentView" class="panel ranking-panel">
          <div class="panel-heading"><div><h2>Agent 满意度排名</h2><p>按平均评分排序；同时显示评价样本数</p></div></div>
          <div v-if="summary.agent_rankings.length" class="table-wrap">
            <table>
              <thead><tr><th>排名</th><th>Agent</th><th>平均评分</th><th>好评率</th><th>评价数</th></tr></thead>
              <tbody>
                <tr v-for="(agent, index) in summary.agent_rankings" :key="agent.agent_id">
                  <td>{{ index + 1 }}</td><td>{{ agent.display_name }}</td>
                  <td><span class="stars-text">{{ stars(agent.average_rating) }}</span> {{ agent.average_rating.toFixed(2) }}</td>
                  <td>{{ agent.positive_rate_percent.toFixed(1) }}%</td><td>{{ agent.total_ratings }}</td>
                </tr>
              </tbody>
            </table>
          </div>
          <div v-else class="empty-state">暂时没有关联到 Agent 的评价记录。</div>
        </article>
      </section>

      <section v-if="!isAgentView" class="panel records-panel">
        <div class="panel-heading"><div><h2>客户评价记录</h2><p>当前筛选条件下共 {{ totalRecords }} 条记录，最新评价优先。</p></div></div>
        <div v-if="records.length" class="table-wrap">
          <table>
            <thead><tr><th>提交时间（UTC）</th><th>工单</th><th>客户</th><th>Agent</th><th>评分</th><th>反馈</th></tr></thead>
            <tbody>
              <tr v-for="record in records" :key="record.id">
                <td>{{ formatDate(record.created_at) }}</td><td>{{ record.ticket_no }}</td>
                <td>{{ record.customer_display_name }}</td><td>{{ record.agent_display_name || '未分配' }}</td>
                <td><span class="stars-text">{{ stars(record.rating) }}</span> {{ record.rating }}/5</td>
                <td class="feedback-cell">{{ record.feedback || '—' }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <div v-else class="empty-state">当前筛选条件下暂无评价。</div>
      </section>
    </template>
  </section>
</template>

<style scoped>
.satisfaction-page { display: flex; flex-direction: column; gap: 22px; color: #172033; }
.page-heading { display: flex; justify-content: space-between; align-items: center; gap: 20px; }
.eyebrow { margin: 0 0 7px; color: #64748b; font-size: 11px; letter-spacing: .12em; }
h1 { margin: 0; font-size: 28px; }
.subtitle { margin: 8px 0 0; color: #7183a0; font-size: 13px; }
.heading-actions, .filter-actions { display: flex; gap: 10px; align-items: center; }
.primary-button, .secondary-button { border-radius: 8px; padding: 10px 15px; cursor: pointer; font-weight: 700; }
.primary-button { border: 1px solid #2563eb; background: #2563eb; color: #fff; }
.secondary-button { border: 1px solid #d6dfec; background: #fff; color: #24416b; }
button:disabled { opacity: .55; cursor: not-allowed; }
.filter-panel, .panel { border: 1px solid #dce5f0; border-radius: 13px; background: #fff; padding: 20px; }
.filter-grid { display: grid; grid-template-columns: repeat(4, minmax(130px, 1fr)) auto; align-items: end; gap: 14px; }
.filter-grid label { display: grid; gap: 7px; color: #475569; font-size: 12px; }
.filter-grid input, .filter-grid select { width: 100%; min-height: 39px; box-sizing: border-box; border: 1px solid #d6dfec; border-radius: 7px; padding: 8px 10px; color: #172033; background: #fff; }
.metric-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 14px; }
.metric-card { display: flex; flex-direction: column; gap: 8px; border: 1px solid #e1e8f2; border-radius: 12px; padding: 18px; background: #fff; }
.metric-card span { color: #7183a0; font-size: 12px; }
.metric-card strong { color: #14213a; font-size: 27px; }
.metric-card small { color: #94a3b8; font-size: 11px; }
.content-grid { display: grid; grid-template-columns: minmax(280px, .8fr) minmax(0, 1.2fr); gap: 16px; }
.panel-heading { display: flex; justify-content: space-between; align-items: center; margin-bottom: 16px; }
.panel-heading h2 { margin: 0; font-size: 17px; }
.panel-heading p { margin: 6px 0 0; color: #8492a8; font-size: 12px; }
.distribution-row { display: grid; grid-template-columns: 44px minmax(70px, 1fr) 30px; align-items: center; gap: 12px; margin: 16px 0; }
.distribution-label { color: #64748b; font-size: 13px; }
.distribution-track { height: 9px; overflow: hidden; border-radius: 20px; background: #edf2f8; }
.distribution-fill { height: 100%; border-radius: inherit; background: #2563eb; }
.distribution-row strong { text-align: right; font-size: 13px; }
.table-wrap { overflow-x: auto; }
table { width: 100%; border-collapse: collapse; font-size: 13px; }
th, td { padding: 12px 10px; border-bottom: 1px solid #edf1f6; text-align: left; vertical-align: top; }
th { color: #7183a0; font-weight: 600; white-space: nowrap; }
td { color: #334155; }
.stars-text { color: #f59e0b; letter-spacing: 1px; white-space: nowrap; }
.feedback-cell { min-width: 180px; max-width: 360px; white-space: pre-wrap; overflow-wrap: anywhere; }
.empty-state, .state-panel { padding: 34px 16px; text-align: center; color: #8492a8; font-size: 13px; }
.error-banner { padding: 12px 15px; border: 1px solid #fecaca; border-radius: 8px; background: #fef2f2; color: #b91c1c; font-size: 13px; }
@media (max-width: 1000px) { .filter-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); } .metric-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); } .content-grid { grid-template-columns: 1fr; } }
@media (max-width: 650px) { .page-heading { align-items: flex-start; flex-direction: column; } .heading-actions { width: 100%; } .filter-grid, .metric-grid { grid-template-columns: 1fr; } .filter-actions { grid-column: 1; } }
</style>
