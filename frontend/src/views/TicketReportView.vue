<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { getTicketReport, type TicketReport } from '../api/dashboard'
import { priorities, statuses } from '../components/ticketListUtils'
import { useAuthStore } from '../stores/auth'

const auth = useAuthStore()
const scope = computed(() =>
  auth.user?.role_code === 'ADMIN'
    ? '全部有效工单'
    : auth.user?.role_code === 'AGENT'
      ? '当前分配给我的工单'
      : '我提交的工单',
)
const today = new Date()
const beginning = new Date(today)
beginning.setUTCDate(beginning.getUTCDate() - 6)
const start = ref(beginning.toISOString().slice(0, 10))
const end = ref(today.toISOString().slice(0, 10))
const data = ref<TicketReport | null>(null)
const loading = ref(false)
const error = ref('')
const invalid = computed(
  () =>
    !start.value ||
    !end.value ||
    start.value > end.value ||
    !Number.isFinite(Date.parse(start.value)) ||
    !Number.isFinite(Date.parse(end.value)) ||
    (Date.parse(end.value) - Date.parse(start.value)) / 86400000 >= 366,
)
const pending = computed(
  () => !!data.value && (start.value !== data.value.start || end.value !== data.value.end),
)
const max = computed(() =>
  Math.max(1, ...(data.value?.points.flatMap((p) => [p.created, p.first_resolved]) || [])),
)
async function load() {
  if (loading.value || invalid.value) return
  loading.value = true
  data.value = null
  error.value = ''
  try {
    data.value = (await getTicketReport(start.value, end.value)).data
  } catch {
    error.value = '报表加载失败，请稍后重试。'
  } finally {
    loading.value = false
  }
}
onMounted(load)
</script>

<template>
  <section class="report">
    <header>
      <h2>工单数据报表</h2>
      <p>{{ scope }} · 按 UTC 日期统计（含首日与末日）</p>
    </header>
    <form class="filters panel" @submit.prevent="load">
      <label
        >开始日期
        <input v-model="start" aria-label="报表开始日期" type="date" required :disabled="loading"
      /></label>
      <label
        >结束日期
        <input v-model="end" aria-label="报表结束日期" type="date" required :disabled="loading"
      /></label>
      <button :disabled="loading || invalid">{{ loading ? '查询中…' : '查询报表' }}</button>
      <p v-if="invalid" role="alert">请填写有效区间（最多连续 366 天）。</p>
    </form>
    <p v-if="loading" role="status" class="panel">正在计算报表…</p>
    <p v-else-if="error" role="alert" class="panel">{{ error }}</p>
    <p v-else-if="pending" role="status" class="panel">日期尚未应用，请点击「查询报表」。</p>
    <template v-else-if="data && !invalid">
      <div class="metrics">
        <div class="panel metric">
          <span>区间内新建</span><strong>{{ data.total_created }}</strong
          ><small>按创建时间</small>
        </div>
        <div class="panel metric">
          <span>新建工单当前已完成</span><strong>{{ data.completed_now }}</strong
          ><small>当前为已解决或已关闭</small>
        </div>
        <div class="panel metric">
          <span>新建工单当前完成率</span
          ><strong>{{
            data.completion_rate_percent === null ? '—' : data.completion_rate_percent + '%'
          }}</strong
          ><small>已完成 / 区间内新建</small>
        </div>
        <div class="panel metric">
          <span>区间内首次解决</span><strong>{{ data.first_resolved }}</strong
          ><small>含区间前创建的工单</small>
        </div>
        <div class="panel metric">
          <span>平均首次解决耗时</span
          ><strong>{{
            data.average_first_resolution_hours === null
              ? '—'
              : data.average_first_resolution_hours + ' 小时'
          }}</strong
          ><small>从创建到首次解决</small>
        </div>
      </div>
      <div class="distribution">
        <div class="panel">
          <h3>新建工单 · 当前状态分布</h3>
          <div v-for="(label, key) in statuses" :key="key" class="distribution-row">
            <span>{{ label }}</span>
            <div class="track">
              <div
                :style="{
                  width:
                    ((data.status_counts[key] || 0) / Math.max(1, data.total_created)) * 100 + '%',
                }"
              ></div>
            </div>
            <strong>{{ data.status_counts[key] }}</strong>
          </div>
        </div>
        <div class="panel">
          <h3>新建工单 · 当前优先级分布</h3>
          <div v-for="(label, key) in priorities" :key="key" class="distribution-row">
            <span>{{ label }}</span>
            <div class="track">
              <div
                :style="{
                  width:
                    ((data.priority_counts[key] || 0) / Math.max(1, data.total_created)) * 100 +
                    '%',
                }"
              ></div>
            </div>
            <strong>{{ data.priority_counts[key] }}</strong>
          </div>
        </div>
      </div>
      <div class="panel">
        <h3>每日创建与首次解决趋势</h3>
        <p>首次解决按历史中首次进入已解决状态的日期计算；重新打开后再次解决不重复计数。</p>
        <div class="trend-wrap">
          <table>
            <thead>
              <tr>
                <th>UTC 日期</th>
                <th>新建</th>
                <th>首次解决</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="p in data.points" :key="p.day">
                <td>{{ p.day }}</td>
                <td>
                  <div class="trend-value">
                    <div class="track">
                      <div :style="{ width: (p.created / max) * 100 + '%' }"></div>
                    </div>
                    <strong>{{ p.created }}</strong>
                  </div>
                </td>
                <td>
                  <div class="trend-value">
                    <div class="track green">
                      <div :style="{ width: (p.first_resolved / max) * 100 + '%' }"></div>
                    </div>
                    <strong>{{ p.first_resolved }}</strong>
                  </div>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </template>
  </section>
</template>

<style scoped>
.report {
  color: #334155;
  font-size: 14px;
  display: grid;
  gap: 16px;
  min-width: 0;
}
h2,
h3,
p {
  margin: 0;
}
h2 {
  font-size: 24px;
  color: #17253f;
}
h3 {
  font-size: 16px;
  color: #17253f;
  margin-bottom: 14px;
}
header p,
.panel p {
  color: #64748b;
  margin-top: 6px;
  font-size: 13px;
}
.panel {
  background: #fff;
  border: 1px solid #dfe6ef;
  border-radius: 12px;
  padding: 18px;
  min-width: 0;
}
.filters {
  display: flex;
  flex-wrap: wrap;
  align-items: end;
  gap: 12px;
}
.filters label {
  display: grid;
  gap: 6px;
}
input,
button {
  background: white;
  border: 1px solid #cbd5e1;
  border-radius: 7px;
  padding: 8px 12px;
  font: inherit;
  color: inherit;
}
button {
  background: #1d4ed8;
  color: #fff;
  border-color: #1d4ed8;
  cursor: pointer;
}
button:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
.filters p[role='alert'] {
  color: #b42318;
}
.metrics {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
  gap: 12px;
}
.metric {
  display: grid;
  gap: 10px;
}
.metric strong {
  font-size: 26px;
  color: #17253f;
  overflow-wrap: anywhere;
}
.metric small {
  color: #64748b;
}
.distribution {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 280px), 1fr));
  gap: 16px;
}
.distribution-row {
  display: grid;
  grid-template-columns: 64px 1fr 40px;
  gap: 10px;
  align-items: center;
  margin: 14px 0;
}
.track {
  height: 9px;
  min-width: 0;
  background: #edf2f7;
  border-radius: 8px;
  overflow: hidden;
}
.track div {
  height: 100%;
  background: #3974e5;
  border-radius: 8px;
}
.green div {
  background: #079669;
}
.trend-wrap {
  overflow: auto;
  max-height: 540px;
  margin-top: 12px;
}
table {
  width: 100%;
  border-collapse: collapse;
  min-width: 350px;
}
th,
td {
  text-align: left;
  padding: 11px 10px;
  border-bottom: 1px solid #e2e8f0;
}
th {
  position: sticky;
  top: 0;
  background: #f8fafc;
}
.trend-value {
  display: grid;
  grid-template-columns: 1fr 40px;
  align-items: center;
  gap: 8px;
}
</style>
