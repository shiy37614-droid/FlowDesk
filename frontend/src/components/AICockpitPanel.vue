<script setup lang="ts">
import { nextTick, onBeforeUnmount, ref, watch } from 'vue'
import {
  exportAICockpit,
  getAICockpit,
  getAIRoutingDetails,
  type AICockpitReport,
  type AIUsagePeriod,
  type AIRoutingOutcome,
  type AIRoutingDetailList,
} from '../api/aiManagement'
import {
  getAIGuidanceDetails,
  type AIGuidanceDetailList,
  type AIGuidanceOutcome,
  type AIGuidancePriority,
} from '../api/aiGuidanceDetails'
const period = ref<AIUsagePeriod>('week')
const report = ref<AICockpitReport | null>(null)
const error = ref('')
const exportError = ref('')
const exporting = ref(false)

// 工单建议明细弹窗
const guidanceOpen = ref(false)
const guidanceLoading = ref(false)
const guidanceError = ref('')
const guidanceData = ref<AIGuidanceDetailList | null>(null)
const guidanceOutcome = ref<AIGuidanceOutcome | ''>('')
const guidancePage = ref(1)
const guidancePageSize = 10
const guidanceBackdrop = ref<HTMLDivElement | null>(null)
let guidanceSequence = 0
let guidanceTrigger: HTMLElement | null = null

const priorityLabels: Record<AIGuidancePriority, string> = {
  LOW: '低',
  NORMAL: '普通',
  HIGH: '高',
}

function priorityText(value?: AIGuidancePriority) {
  return value ? priorityLabels[value] : '—'
}

function categoryText(name: string | null, id?: number) {
  return name || (id != null ? `分类 #${id}` : '—')
}

function personText(name: string | null, id: number | null, fallback = '—') {
  return name || (id != null ? `用户 #${id}` : fallback)
}
// 智能分流明细弹窗
const routingOpen = ref(false)
const routingLoading = ref(false)
const routingError = ref('')
const routingData = ref<AIRoutingDetailList | null>(null)

const routingOutcome = ref<AIRoutingOutcome | ''>('')
const routingPage = ref(1)
const routingPageSize = 10

let routingSequence = 0

const routingOutcomeLabels: Record<AIRoutingOutcome, string> = {
  assigned: '自动分派',
  classified: '自动分类',
  risk_review: '高风险转人工',
  manual: '建议或其他人工处理',
}

const routingStrategyLabels: Record<string, string> = {
  AUTO: '自动分类并分派',
  CLASSIFY: '自动分类',
  SUGGEST: '仅建议',
}
let sequence = 0
let mounted = true

const number = new Intl.NumberFormat('zh-CN')
const amount = new Intl.NumberFormat('zh-CN', { minimumFractionDigits: 4, maximumFractionDigits: 8 })
const rate = (value: number | null) => value === null ? '—' : `${value.toFixed(1)}%`
const utc = (value: string) => value.slice(0, 19).replace('T', ' ')

async function load() {
  if (routingOpen.value) closeRoutingDetails()
  if (guidanceOpen.value) closeGuidanceDetails()
  const request = ++sequence
  report.value = null
  error.value = ''
  exportError.value = ''
  try {
    const { data } = await getAICockpit(period.value)
    if (request === sequence) report.value = data
  } catch (err) {
    if (request === sequence) error.value = err instanceof Error ? err.message : '驾驶舱读取失败'
  }
}


async function loadGuidanceDetails() {
  const snapshot = report.value
  if (!snapshot || !guidanceOpen.value) return

  const request = ++guidanceSequence
  guidanceLoading.value = true
  guidanceError.value = ''
  guidanceData.value = null

  try {
    const { data } = await getAIGuidanceDetails({
      period: snapshot.period,
      start_at: snapshot.start_at,
      end_at: snapshot.end_at,
      outcome: guidanceOutcome.value || undefined,
      page: guidancePage.value,
      page_size: guidancePageSize,
    })

    if (request === guidanceSequence && guidanceOpen.value) {
      guidanceData.value = data
    }
  } catch (err) {
    if (request === guidanceSequence && guidanceOpen.value) {
      guidanceError.value = err instanceof Error ? err.message : '工单建议明细读取失败'
    }
  } finally {
    if (request === guidanceSequence) {
      guidanceLoading.value = false
    }
  }
}

function openGuidanceDetails(outcome?: AIGuidanceOutcome) {
  if (!report.value) return
  if (routingOpen.value) closeRoutingDetails()

  guidanceTrigger = document.activeElement instanceof HTMLElement ? document.activeElement : null
  guidanceOutcome.value = outcome ?? ''
  guidancePage.value = 1
  guidanceOpen.value = true

  void nextTick(() => {
    if (guidanceOpen.value) {
      guidanceBackdrop.value?.querySelector<HTMLButtonElement>('.dialog-close')?.focus()
    }
  })
  void loadGuidanceDetails()
}

function closeGuidanceDetails() {
  guidanceOpen.value = false
  ++guidanceSequence
  guidanceLoading.value = false
  const trigger = guidanceTrigger
  guidanceTrigger = null
  void nextTick(() => {
    if (!guidanceOpen.value && trigger?.isConnected) trigger.focus()
  })
}

function trapGuidanceFocus(event: KeyboardEvent) {
  const focusable = Array.from(guidanceBackdrop.value?.querySelectorAll<HTMLElement>(
    'button:not(:disabled), select:not(:disabled), a[href]',
  ) ?? [])
  const first = focusable[0]
  const last = focusable[focusable.length - 1]
  if (!first || !last) return

  const active = document.activeElement
  if (event.shiftKey && (active === first || active === guidanceBackdrop.value)) {
    event.preventDefault()
    last.focus()
  } else if (!event.shiftKey && active === last) {
    event.preventDefault()
    first.focus()
  }
}

function applyGuidanceFilter() {
  guidancePage.value = 1
  void loadGuidanceDetails()
}

function changeGuidancePage(offset: number) {
  if (guidanceLoading.value) return
  const nextPage = guidancePage.value + offset
  if (nextPage < 1 || nextPage > (guidanceData.value?.total_pages ?? 0)) return
  guidancePage.value = nextPage
  void loadGuidanceDetails()
}

async function loadRoutingDetails() {
  const snapshot = report.value
  if (!snapshot) return

  const request = ++routingSequence

  routingLoading.value = true
  routingError.value = ''

  try {
    const { data } = await getAIRoutingDetails({
      period: snapshot.period,
      start_at: snapshot.start_at,
      end_at: snapshot.end_at,
      outcome: routingOutcome.value || undefined,
      page: routingPage.value,
      page_size: routingPageSize,
    })

    if (request === routingSequence && routingOpen.value) {
      routingData.value = data
    }
  } catch (err) {
    if (request === routingSequence) {
      routingError.value =
        err instanceof Error ? err.message : '智能分流明细读取失败'
    }
  } finally {
    if (request === routingSequence) {
      routingLoading.value = false
    }
  }
}

function openRoutingDetails(outcome?: AIRoutingOutcome) {
  if (guidanceOpen.value) closeGuidanceDetails()
  routingOutcome.value = outcome ?? ''
  routingPage.value = 1
  routingData.value = null
  routingOpen.value = true

  void loadRoutingDetails()
}

function closeRoutingDetails() {
  routingOpen.value = false
  routingSequence++
  routingLoading.value = false
}

function applyRoutingFilter() {
  routingPage.value = 1
  void loadRoutingDetails()
}

function changeRoutingPage(offset: number) {
  const totalPages = routingData.value?.total_pages ?? 0
  const nextPage = routingPage.value + offset

  if (nextPage < 1 || nextPage > totalPages) return

  routingPage.value = nextPage
  void loadRoutingDetails()
}


async function download() {
  if (!report.value || exporting.value) return
  const selected = report.value.period
  exporting.value = true
  exportError.value = ''
  try {
    const { data, headers } = await exportAICockpit(selected)
    if (!mounted) return
    const filename = String(headers['content-disposition'] || '').match(/filename="(flowdesk-ai-report-[a-z]+-\d{8}\.csv)"/)?.[1]
    const objectUrls = URL
    const url = objectUrls.createObjectURL(data)
    const link = document.createElement('a')
    link.href = url
    link.download = filename ?? `flowdesk-ai-report-${selected}.csv`
    document.body.append(link)
    try { link.click() } finally {
      link.remove()
      window.setTimeout(() => objectUrls.revokeObjectURL(url), 1000)
    }
  } catch (err) {
    exportError.value = err instanceof Error ? err.message : '报告导出失败'
  } finally {
    exporting.value = false
  }
}

watch(period, load, { immediate: true })
onBeforeUnmount(() => {
  mounted = false
  ++sequence
  ++routingSequence
  ++guidanceSequence
})
</script>

<template>
  <section class="cockpit" aria-label="AI 驾驶舱">
    <header>
      <div>
        <h2>AI 驾驶舱</h2>
        <p v-if="report" class="window">{{ utc(report.start_at) }} 至 {{ utc(report.end_at) }} UTC</p>
      </div>
      <div class="controls">
        <label>统计范围
          <select v-model="period" aria-label="驾驶舱统计范围" :disabled="exporting">
            <option value="today">今天</option>
            <option value="week">本周</option>
            <option value="month">本月</option>
          </select>
        </label>
        <button type="button" :disabled="!report && !error" @click="load">刷新</button>
        <button type="button" class="download" :disabled="!report || exporting" @click="download">
          {{ exporting ? '导出中…' : '导出 CSV 报告' }}
        </button>
      </div>
    </header>
    <p v-if="error" class="feedback error" role="alert">{{ error }}</p>
    <p v-else-if="!report" class="feedback" role="status">正在读取驾驶舱统计…</p>
    <p v-if="exportError" class="feedback error" role="alert">{{ exportError }}</p>
    <div v-if="report" class="cockpit-grid">
      <article>
        <h3>工单建议</h3>
        <button
          type="button"
          class="metric metric-button"
          aria-label="查看全部工单建议明细"
          @click="openGuidanceDetails()"
        >
          <strong>{{ rate(report.guidance.adoption) }}</strong>
          <span class="metric-caption">采纳率</span>
          <span class="metric-hint">点击查看明细</span>
        </button>
        <div class="routing-detail-list guidance-detail-list" aria-label="按采纳状态查看明细">
          <button type="button" class="routing-detail-row" @click="openGuidanceDetails()">
            <span class="routing-detail-label">可采纳建议</span>
            <span class="routing-detail-value">
              {{ number.format(report.guidance.proposed) }}
              <span class="routing-detail-arrow" aria-hidden="true">→</span>
            </span>
          </button>
          <button type="button" class="routing-detail-row" @click="openGuidanceDetails('adopted')">
            <span class="routing-detail-label">已采纳</span>
            <span class="routing-detail-value">
              {{ number.format(report.guidance.adopted) }}
              <span class="routing-detail-arrow" aria-hidden="true">→</span>
            </span>
          </button>
          <button type="button" class="routing-detail-row" @click="openGuidanceDetails('unadopted')">
            <span class="routing-detail-label">未采纳</span>
            <span class="routing-detail-value">
              {{ number.format(report.guidance.proposed - report.guidance.adopted) }}
              <span class="routing-detail-arrow" aria-hidden="true">→</span>
            </span>
          </button>
        </div>
        <RouterLink to="/tickets">查看工单</RouterLink>
      </article>
      <article>
        <h3>知识沉淀</h3>
        <p class="metric">{{ rate(report.knowledge.adoption) }} <span>发布采纳率</span></p>
        <dl>
          <div><dt>生成过草稿的工单</dt><dd>{{ number.format(report.knowledge.generated) }}</dd></div>
          <div><dt>已提交审核</dt><dd>{{ number.format(report.knowledge.submitted) }}</dd></div>
          <div><dt>待审核</dt><dd>{{ number.format(report.knowledge.pending) }}</dd></div>
          <div><dt>曾发布</dt><dd>{{ number.format(report.knowledge.published) }}</dd></div>
        </dl>
        <RouterLink :to="{ name: 'knowledge', query: { from: 'tickets' } }">查看工单来源文章</RouterLink>
      </article>
      <article>
        <h3>智能分流</h3>

        <button
          type="button"
          class="metric metric-button"
          aria-label="查看全部智能分流明细"
          @click="openRoutingDetails()"
        >
          <strong>{{ number.format(report.routing.matched) }}</strong>
          <span class="metric-caption">命中策略</span>
          <span class="metric-hint">点击查看明细</span>
        </button>
        <div class="routing-detail-list" aria-label="按分流结果查看明细">
          <button
            type="button"
            class="routing-detail-row"
            @click="openRoutingDetails('classified')"
          >
            <span class="routing-detail-label">自动分类</span>
            <span class="routing-detail-value">
              {{ number.format(report.routing.classified) }}
              <span class="routing-detail-arrow" aria-hidden="true">→</span>
            </span>
          </button>
          <button
            type="button"
            class="routing-detail-row"
            @click="openRoutingDetails('assigned')"
          >
            <span class="routing-detail-label">自动分派</span>
            <span class="routing-detail-value">
              {{ number.format(report.routing.assigned) }}
              <span class="routing-detail-arrow" aria-hidden="true">→</span>
            </span>
          </button>
          <button
            type="button"
            class="routing-detail-row routing-detail-row--risk"
            @click="openRoutingDetails('risk_review')"
          >
            <span class="routing-detail-label">高风险转人工</span>
            <span class="routing-detail-value">
              {{ number.format(report.routing.risk_review) }}
              <span class="routing-detail-arrow" aria-hidden="true">→</span>
            </span>
          </button>
          <button
            type="button"
            class="routing-detail-row"
            @click="openRoutingDetails('manual')"
          >
            <span class="routing-detail-label">建议或其他人工处理</span>
            <span class="routing-detail-value">
              {{ number.format(report.routing.manual) }}
              <span class="routing-detail-arrow" aria-hidden="true">→</span>
            </span>
          </button>
        </div>
        <RouterLink to="/settings/automation">查看自动化规则</RouterLink>
      </article>
      <article>
        <h3>远程模型</h3>
        <p class="metric">{{ number.format(report.usage.total_calls) }} <span>API 调用</span></p>
        <dl>
          <div><dt>调用成功 / 失败</dt><dd>{{ number.format(report.usage.success_calls) }} / {{ number.format(report.usage.failed_calls) }}</dd></div>
          <div><dt>本地降级</dt><dd>{{ number.format(report.usage.fallback_calls) }}</dd></div>
          <div><dt>Token</dt><dd>{{ number.format(report.usage.total_tokens) }}</dd></div>
          <div v-if="!report.costs.length"><dt>预估费用</dt><dd>—</dd></div>
          <div v-for="item in report.costs" :key="item.currency">
            <dt>预估费用（{{ item.currency }}）</dt><dd>{{ amount.format(item.estimated_cost) }}</dd>
          </div>
        </dl>
      </article>
    </div>
    
    <div
      v-if="guidanceOpen"
      ref="guidanceBackdrop"
      class="modal-backdrop"
      tabindex="-1"
      @click.self="closeGuidanceDetails"
      @keydown.esc.stop="closeGuidanceDetails"
      @keydown.tab="trapGuidanceFocus"
    >
      <section
        class="routing-dialog guidance-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="guidance-dialog-title"
      >
        <header class="routing-dialog-header">
          <div>
            <h3 id="guidance-dialog-title">工单建议明细</h3>
            <p v-if="report">{{ utc(report.start_at) }} 至 {{ utc(report.end_at) }} UTC</p>
          </div>
          <button
            type="button"
            class="dialog-close"
            aria-label="关闭工单建议明细"
            @click="closeGuidanceDetails"
          >×</button>
        </header>

        <div class="routing-toolbar">
          <label>
            采纳状态
            <select v-model="guidanceOutcome" aria-label="按采纳状态筛选" @change="applyGuidanceFilter">
              <option value="">全部</option>
              <option value="adopted">已采纳</option>
              <option value="unadopted">未采纳</option>
            </select>
          </label>
          <span v-if="guidanceData">共 {{ number.format(guidanceData.total) }} 条记录</span>
          <span v-else-if="guidanceLoading">正在加载…</span>
        </div>

        <p v-if="guidanceLoading" class="feedback" role="status">正在加载工单建议明细…</p>
        <div v-else-if="guidanceError" class="feedback error guidance-error" role="alert">
          <span>{{ guidanceError }}</span>
          <button type="button" @click="loadGuidanceDetails">重试</button>
        </div>
        <div v-else-if="guidanceData && guidanceData.items.length" class="routing-table-wrap">
          <table class="routing-table guidance-table">
            <thead>
              <tr>
                <th>工单信息</th>
                <th>分类建议</th>
                <th>优先级建议</th>
                <th>建议生成者</th>
                <th>采纳状态</th>
                <th>生成时间</th>
                <th>采纳信息</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="(item, index) in guidanceData.items"
                :key="`${guidanceData.page}-${index}`"
              >
                <td>
                  <strong v-if="item.legacy" class="guidance-legacy">历史建议</strong>
                  <RouterLink
                    v-else-if="item.ticket_id !== null && item.ticket_no"
                    :to="{ name: 'ticket-detail', params: { ticketId: item.ticket_id } }"
                    class="guidance-ticket-link"
                  >{{ item.ticket_title || item.ticket_no }}</RouterLink>
                  <strong v-else>工单记录不可用</strong>
                  <small v-if="item.legacy">历史信息未记录</small>
                  <small v-else>{{ item.ticket_no || `工单 #${item.ticket_id}` }}</small>
                </td>
                <td>
                  {{ categoryText(item.previous_category_name, item.previous_values?.category_id) }}
                  <span
                    v-if="item.suggested_changes?.category_id != null"
                    class="guidance-change"
                  >→ {{ categoryText(item.suggested_category_name, item.suggested_changes.category_id) }}</span>
                  <small v-else-if="item.previous_values?.category_id != null && item.suggested_changes">未变更</small>
                </td>
                <td>
                  {{ priorityText(item.previous_values?.priority) }}
                  <span
                    v-if="item.suggested_changes?.priority"
                    class="guidance-change"
                  >→ {{ priorityText(item.suggested_changes.priority) }}</span>
                  <small v-else-if="item.previous_values?.priority && item.suggested_changes">未变更</small>
                </td>
                <td class="guidance-person">
                  {{ personText(item.generated_by_name, item.generated_by_id, item.legacy ? '未记录' : '—') }}
                </td>
                <td>
                  <span
                    class="guidance-status"
                    :class="item.outcome === 'adopted' ? 'guidance-status--adopted' : item.expired ? 'guidance-status--expired' : 'guidance-status--unadopted'"
                  >{{ item.outcome === 'adopted' ? '已采纳' : '未采纳' }}</span>
                  <small v-if="item.outcome === 'unadopted'">
                    {{ item.expired === true ? '已过期' : item.expired === false ? '未过期' : '有效期未记录' }}
                  </small>
                </td>
                <td class="guidance-time">
                  {{ utc(item.created_at) }}
                  <small v-if="item.expires_at">有效至 {{ utc(item.expires_at) }}</small>
                </td>
                <td v-if="item.outcome === 'adopted'" class="guidance-person">
                  {{ personText(item.adopted_by_name, item.adopted_by_id, '未记录') }}
                  <small v-if="item.adopted_at">{{ utc(item.adopted_at) }}</small>
                </td>
                <td v-else>—</td>
              </tr>
            </tbody>
          </table>
        </div>
        <p v-else-if="guidanceData" class="feedback" role="status">当前筛选条件下没有工单建议记录。</p>

        <footer v-if="guidanceData" class="routing-pagination">
          <span v-if="guidanceData.total_pages">
            第 {{ guidanceData.page }} 页，共 {{ guidanceData.total_pages }} 页
          </span>
          <span v-else>共 0 页</span>
          <div>
            <button
              type="button"
              :disabled="guidanceLoading || guidancePage <= 1"
              @click="changeGuidancePage(-1)"
            >上一页</button>
            <button
              type="button"
              :disabled="guidanceLoading || guidancePage >= guidanceData.total_pages"
              @click="changeGuidancePage(1)"
            >下一页</button>
          </div>
        </footer>
      </section>
    </div>

<div
  v-if="routingOpen"
  class="modal-backdrop"
  @click.self="closeRoutingDetails"
  @keydown.esc="closeRoutingDetails"
  tabindex="-1"
>
  <section
    class="routing-dialog"
    role="dialog"
    aria-modal="true"
    aria-labelledby="routing-dialog-title"
  >
    <header class="routing-dialog-header">
      <div>
        <h3 id="routing-dialog-title">智能分流明细</h3>
        <p v-if="routingData">
          {{ utc(routingData.start_at) }} 至
          {{ utc(routingData.end_at) }} UTC
        </p>
      </div>

      <button
        type="button"
        class="dialog-close"
        aria-label="关闭"
        @click="closeRoutingDetails"
      >
        ×
      </button>
    </header>

    <div class="routing-toolbar">
      <label>
        分流结果
        <select v-model="routingOutcome" @change="applyRoutingFilter">
          <option value="">全部</option>
          <option value="assigned">自动分派</option>
          <option value="classified">自动分类</option>
          <option value="risk_review">高风险转人工</option>
          <option value="manual">建议或其他人工处理</option>
        </select>
      </label>

      <span>共 {{ routingData?.total ?? 0 }} 条记录</span>
    </div>

    <p v-if="routingLoading" class="feedback" role="status">
      正在加载分流明细…
    </p>

    <p v-else-if="routingError" class="feedback error" role="alert">
      {{ routingError }}
    </p>

    <div
      v-else-if="routingData && routingData.items.length"
      class="routing-table-wrap"
    >
      <table class="routing-table">
        <thead>
          <tr>
            <th>工单信息</th>
            <th>分流策略</th>
            <th>执行结果</th>
            <th>风险</th>
            <th>推荐分类</th>
            <th>实际负责人</th>
            <th>规则 ID</th>
            <th>执行时间</th>
          </tr>
        </thead>

        <tbody>
          <tr v-for="item in routingData.items" :key="item.audit_id">
            <td>
              <strong>{{ item.ticket_title || '—' }}</strong>
              <small>{{ item.ticket_no || '工单记录不可用' }}</small>
            </td>

            <td>
              {{ item.strategy
                ? routingStrategyLabels[item.strategy] || item.strategy
                : '—' }}
            </td>

            <td>{{ routingOutcomeLabels[item.outcome] }}</td>

            <td>
              <span :class="item.risk ? 'risk-tag' : 'normal-tag'">
                {{ item.risk ? '高风险' : '正常' }}
              </span>
            </td>

            <td>{{ item.recommended_category_name || '—' }}</td>
            <td>{{ item.assignee_name || '未分派' }}</td>
            <td>{{ item.rule_id ?? '—' }}</td>
            <td>{{ utc(item.created_at) }}</td>
          </tr>
        </tbody>
      </table>
    </div>

    <p
      v-else-if="routingData"
      class="feedback"
      role="status"
    >
      当前筛选条件下没有分流记录。
    </p>

    <footer class="routing-pagination">
      <span>
        第 {{ routingData?.page ?? routingPage }} 页，
        共 {{ routingData?.total_pages ?? 0 }} 页
      </span>

      <div>
        <button
          type="button"
          :disabled="routingLoading || routingPage <= 1"
          @click="changeRoutingPage(-1)"
        >
          上一页
        </button>

        <button
          type="button"
          :disabled="
            routingLoading ||
            routingPage >= (routingData?.total_pages ?? 0)
          "
          @click="changeRoutingPage(1)"
        >
          下一页
        </button>
      </div>
    </footer>
  </section>
</div>

  </section>
</template>

<style scoped>
.cockpit{display:grid;gap:16px}
.cockpit header,.controls,.controls label{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.cockpit header{justify-content:space-between}
.cockpit h2,.cockpit h3,.window,.metric,.feedback{margin:0}
.cockpit h2{font-size:21px}.cockpit h3{font-size:15px}
.window{margin-top:5px;color:#526681;font-size:12px}
.controls label{color:#526681;font-size:13px}
.controls :is(select,button){border:1px solid #d7e2f1;border-radius:9px;background:#fff;color:#234a8d;min-height:40px;padding:0 12px;font:inherit}
.controls button{cursor:pointer;font-size:13px;font-weight:650}
.controls .download{background:#2864ed;border-color:#2864ed;color:#fff}
.controls button:disabled{opacity:.55;cursor:default}
.cockpit-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%, 245px), 1fr));gap:14px}
.cockpit-grid article,.feedback{padding:18px;border:1px solid #e1e9f3;border-radius:15px;background:white}
.cockpit-grid article{display:flex;flex-direction:column;gap:14px;min-width:0}
.metric{font-size:28px;font-weight:750;line-height:1.2;color:#17365d;overflow-wrap:anywhere}
.metric span{font-size:12px;font-weight:500;color:#526681}
.cockpit dl{margin:0;flex:1}
.cockpit dl div{display:flex;justify-content:space-between;gap:10px;padding:8px 0;border-top:1px solid #eef2f7;font-size:13px}
.cockpit dt{color:#526681}.cockpit dd{margin:0;font-weight:650;text-align:right;overflow-wrap:anywhere}
.cockpit a{align-self:flex-start;font-size:13px;color:#245fc1}
.feedback.error{color:#9f3030;background:#fff5f4}


/* 智能分流总数：用浅蓝色卡片明确提示可点击 */
.metric-button {
  position: relative;
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 4px;
  width: 100%;
  min-height: 92px;
  padding: 12px 48px 12px 14px;
  border: 1px solid #cfe0ff;
  border-radius: 12px;
  background: linear-gradient(135deg, #f5f8ff 0%, #edf4ff 100%);
  color: #17365d;
  text-align: left;
  cursor: pointer;
  font-family: inherit;
  transition: border-color .18s ease, background .18s ease, box-shadow .18s ease, transform .18s ease;
}

.metric-button > strong {
  color: #245fc1;
  font-size: 28px;
  font-weight: 800;
  line-height: 1.1;
}

.metric-button .metric-caption {
  color: #526681;
  font-size: 12px;
  font-weight: 600;
}

.metric-button .metric-hint {
  color: #3975d7;
  font-size: 11px;
}

.metric-button::after {
  content: '→';
  position: absolute;
  top: 50%;
  right: 16px;
  color: #3975d7;
  font-size: 20px;
  transform: translateY(-50%);
  transition: transform .18s ease;
}

.metric-button:hover {
  border-color: #8fb5ff;
  background: #eaf2ff;
  box-shadow: 0 5px 14px rgb(40 100 237 / 10%);
  transform: translateY(-1px);
}

.metric-button:hover::after {
  transform: translate(3px, -50%);
}

.metric-button:focus-visible,
.routing-detail-row:focus-visible {
  outline: 3px solid rgb(40 100 237 / 35%);
  outline-offset: 3px;
}

/* 四种分流结果整行均可点击，数字以徽标形式呈现 */
.routing-detail-list {
  display: grid;
  gap: 4px;
  flex: 1;
  margin: 0;
}

.routing-detail-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  width: 100%;
  min-height: 42px;
  padding: 7px 9px;
  border: 1px solid transparent;
  border-bottom-color: #edf1f7;
  border-radius: 9px;
  background: transparent;
  color: #526681;
  text-align: left;
  font: inherit;
  cursor: pointer;
  transition: background .16s ease, border-color .16s ease, transform .16s ease;
}

.routing-detail-row:hover {
  border-color: #dce8ff;
  background: #f2f6ff;
  transform: translateX(2px);
}

.routing-detail-label {
  font-size: 13px;
  font-weight: 550;
}

.routing-detail-value {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 7px;
  min-width: 42px;
  padding: 4px 9px;
  border-radius: 8px;
  background: #edf4ff;
  color: #2864ed;
  font-size: 13px;
  font-weight: 800;
  font-variant-numeric: tabular-nums;
}

.routing-detail-arrow {
  color: #7da2ed;
  font-size: 13px;
  font-weight: 500;
  transition: transform .16s ease;
}

.routing-detail-row:hover .routing-detail-arrow {
  transform: translateX(2px);
}

.routing-detail-row--risk:hover {
  border-color: #f5dfc2;
  background: #fff9f1;
}

.routing-detail-row--risk .routing-detail-label {
  color: #a95b0d;
  font-weight: 650;
}

.routing-detail-row--risk .routing-detail-value {
  background: #fff3e4;
  color: #b96a12;
}

.routing-detail-row--risk .routing-detail-arrow {
  color: #d69a50;
}

.modal-backdrop {
  position: fixed;
  inset: 0;
  z-index: 1000;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 20px;
  background: rgb(15 30 50 / 45%);
}

.routing-dialog {
  width: min(1200px, 100%);
  max-height: 85vh;
  overflow: auto;
  padding: 22px;
  border-radius: 16px;
  background: white;
  box-shadow: 0 20px 60px rgb(0 0 0 / 20%);
}

.routing-dialog-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
}

.routing-dialog-header h3 {
  margin: 0;
  font-size: 19px;
}

.routing-dialog-header p {
  margin: 7px 0 0;
  color: #64748b;
  font-size: 12px;
}

.dialog-close {
  border: 0;
  background: transparent;
  color: #64748b;
  font-size: 28px;
  cursor: pointer;
}

.routing-toolbar,
.routing-pagination {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  flex-wrap: wrap;
  margin: 20px 0;
  font-size: 13px;
  color: #526681;
}

.routing-toolbar label {
  display: flex;
  align-items: center;
  gap: 10px;
}

.routing-toolbar select,
.routing-pagination button {
  min-height: 36px;
  padding: 0 12px;
  border: 1px solid #d7e2f1;
  border-radius: 8px;
  background: white;
  color: #234a8d;
}

.routing-table-wrap {
  overflow-x: auto;
}

.routing-table {
  width: 100%;
  min-width: 850px;
  border-collapse: collapse;
  font-size: 13px;
  text-align: left;
}

.routing-table th,
.routing-table td {
  padding: 12px 10px;
  border-bottom: 1px solid #e8edf4;
  white-space: nowrap;
}

.routing-table th {
  color: #526681;
  background: #f7f9fc;
}

.routing-table td:first-child {
  white-space: normal;
  min-width: 180px;
}

.routing-table small {
  display: block;
  margin-top: 5px;
  color: #64748b;
}

.risk-tag {
  color: #b42318;
  font-weight: 700;
}

.normal-tag {
  color: #16834a;
}

.routing-pagination {
  margin-bottom: 0;
}

.routing-pagination div {
  display: flex;
  gap: 8px;
}

.routing-pagination button {
  cursor: pointer;
}

.routing-pagination button:disabled {
  opacity: 0.45;
  cursor: default;
}

@media (max-width: 640px) {
  .modal-backdrop {
    padding: 8px;
  }

  .routing-dialog {
    padding: 14px;
    max-height: 92vh;
  }
}


/* 工单建议明细沿用分流的可点击卡片与弹窗样式。 */
.guidance-detail-list {
  align-content: start;
}

.guidance-table {
  min-width: 1000px;
}

.guidance-table td:first-child {
  min-width: 190px;
  overflow-wrap: anywhere;
}

.guidance-table td:nth-child(2),
.guidance-table td:nth-child(3) {
  white-space: normal;
  min-width: 100px;
  overflow-wrap: anywhere;
}

.guidance-ticket-link {
  font-weight: 650;
  text-decoration: none;
}

.guidance-ticket-link:hover {
  text-decoration: underline;
}

.guidance-legacy {
  color: #64748b;
}

.guidance-change {
  display: block;
  margin-top: 5px;
  color: #245fc1;
  font-weight: 650;
}

.guidance-table .guidance-person {
  white-space: normal;
  overflow-wrap: anywhere;
}

.guidance-time {
  font-variant-numeric: tabular-nums;
}

.guidance-status {
  display: inline-flex;
  align-items: center;
  padding: 4px 8px;
  border-radius: 7px;
  font-weight: 650;
  font-size: 12px;
}

.guidance-status--adopted {
  background: #e9f7ef;
  color: #167643;
}

.guidance-status--unadopted {
  background: #eef2f7;
  color: #526681;
}

.guidance-status--expired {
  background: #fff3e4;
  color: #a95b0d;
}

.guidance-error {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.guidance-error button {
  border: 1px solid #d7e2f1;
  border-radius: 8px;
  padding: 7px 12px;
  background: white;
  color: #234a8d;
  cursor: pointer;
}

</style>
