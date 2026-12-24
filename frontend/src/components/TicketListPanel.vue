<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useAuthStore } from '../stores/auth'
import { getAgents, type AgentRead } from '../api/user'
import { getCategories, type CategoryRead } from '../api/category'
import {
  getTickets,
  exportTickets,
  ticketExportFields,
  type TicketExportField,
  submitTicketBatch,
  type TicketRead,
  type TicketListParams,
  type BatchAction,
  type TicketPriority,
  type TicketStatus,
} from '../api/ticket'
import { localTime, midnight, priorities, statuses } from './ticketListUtils'
import TicketBatchBar from './TicketBatchBar.vue'
import TicketUrgeBadge from './TicketUrgeBadge.vue'

const props = defineProps<{ personal?: boolean; initialArchived?: boolean }>()
const auth = useAuthStore()
const admin = computed(() => !props.personal && auth.user?.role_code === 'ADMIN')
const agents = ref<AgentRead[]>([])
const categories = ref<CategoryRead[]>([])
const optionsError = ref('')
async function options() {
  optionsError.value = ''
  const requests = [
    getCategories().then((r) => {
      categories.value = r.data
    }),
  ]
  if (admin.value)
    requests.push(
      getAgents().then((r) => {
        agents.value = r.data
      }),
    )
  const responses = await Promise.allSettled(requests)
  if (responses.some((r) => r.status === 'rejected')) optionsError.value = '部分筛选选项加载失败。'
}

function defaults(archived = false) {
  return {
    archived,
    status: '' as TicketStatus | '',
    priority: '' as TicketPriority | '',
    category: '' as number | '',
    owner: '' as number | '' | 'none',
    urge: '',
    start: '',
    end: '',
    sort: 'newest' as NonNullable<TicketListParams['sort']>,
    keyword: '',
  }
}
const filters = ref(defaults(admin.value && !!props.initialArchived))
const archived = computed(() => admin.value && filters.value.archived)
const search = ref('')
const pendingSearch = computed(() => search.value.trim() !== filters.value.keyword)
const page = ref(1)
const size = ref(10)
const pages = ref(0)
const total = ref(0)
const rows = ref<TicketRead[]>([])
const loading = ref(false)
const error = ref('')
const busy = ref(false)
const notice = ref('')
const failed = ref(false)
const checked = ref<number[]>([])
const eligible = computed(() =>
  archived.value ? [] : rows.value.filter((t) => !t.deleted_at && ['OPEN', 'ASSIGNED', 'IN_PROGRESS'].includes(t.status)),
)
const selected = computed(() => eligible.value.filter((t) => checked.value.includes(t.id)))
const all = computed(
  () => eligible.value.length > 0 && selected.value.length === eligible.value.length,
)
const invalid = computed(
  () => !!filters.value.start && !!filters.value.end && filters.value.start > filters.value.end,
)
const ownerName = (id: number) => agents.value.find((a) => a.id === id)?.display_name || '#' + id

function filterQuery(): Omit<TicketListParams, 'page' | 'page_size'> {
  const f = filters.value
  const query: TicketListParams = { sort: f.sort }
  if (archived.value) query.archived = true
  if (f.keyword) query.keyword = f.keyword
  if (f.priority) query.priority = f.priority
  if (f.status) query.status = f.status
  if (f.category) query.category_id = f.category
  if (f.urge) query.urged = f.urge === 'yes'
  if (f.start) query.created_from = midnight(f.start)
  if (f.end) query.created_before = midnight(f.end, true)
  if (admin.value && f.owner) {
    if (f.owner === 'none') query.unassigned = true
    else query.assignee_id = f.owner
  }
  return query
}

const exportOpen = ref(false)
const exportFields = ref<TicketExportField[]>([])
const exporting = ref(false)
const canExport = computed(
  () =>
    !props.personal &&
    !archived.value &&
    ['ADMIN', 'AGENT'].includes(auth.user?.role_code || '') &&
    !loading.value &&
    !error.value &&
    !invalid.value &&
    !busy.value &&
    !pendingSearch.value &&
    total.value > 0,
)
function openExport() {
  if (!canExport.value) return
  exportFields.value = ticketExportFields.filter((f) => f.key !== 'description').map((f) => f.key)
  exportOpen.value = true
}
watch(
  [filters, search, size],
  () => {
    if (!exporting.value) exportOpen.value = false
  },
  { deep: true },
)
async function downloadExport() {
  if (!canExport.value || !exportFields.value.length || total.value > 10000) return
  busy.value = exporting.value = true
  notice.value = ''
  failed.value = false
  try {
    const fields = ticketExportFields
      .filter((f) => exportFields.value.includes(f.key))
      .map((f) => f.key)
    const { data } = await exportTickets(filterQuery(), fields)
    const url = URL.createObjectURL(data)
    const link = document.createElement('a')
    link.href = url
    link.download = 'flowdesk-tickets-' + new Date().toISOString().slice(0, 10) + '.csv'
    document.body.appendChild(link)
    link.click()
    link.remove()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
    exportOpen.value = false
    notice.value = '已生成 CSV 导出文件，请查看浏览器下载。'
  } catch (err) {
    failed.value = true
    const response = (err as { response?: { data?: Blob; status?: number } }).response
    notice.value = response?.status === 403 ? '没有导出权限。' : '导出失败，请稍后重试。'
    if (response?.data instanceof Blob) {
      try {
        const detail = JSON.parse(await response.data.text()).detail
        if (typeof detail === 'string') notice.value = detail
      } catch {
        /* 保留通用反馈 */
      }
    }
  } finally {
    busy.value = exporting.value = false
  }
}

let latest = 0
async function load(target = 1, keepNotice = false): Promise<void> {
  const request = ++latest
  if (!keepNotice) notice.value = ''
  if (!exporting.value) exportOpen.value = false
  checked.value = []
  rows.value = []
  error.value = ''
  pages.value = total.value = 0
  page.value = target
  loading.value = !invalid.value
  if (invalid.value) return
  try {
    const query = { ...filterQuery(), page: target, page_size: size.value }
    const { data } = await getTickets(query)
    if (request !== latest) return
    if (target > Math.max(1, data.total_pages))
      return await load(Math.max(1, data.total_pages), keepNotice)
    rows.value = data.items
    total.value = data.total
    pages.value = data.total_pages
  } catch {
    if (request === latest) error.value = '工单加载失败，请稍后重试。'
  } finally {
    if (request === latest) loading.value = false
  }
}

function reset() {
  search.value = ''
  filters.value = defaults(archived.value)
}
function find() {
  if (filters.value.keyword === search.value.trim()) void load()
  else filters.value.keyword = search.value.trim()
}
watch(search, (value) => {
  if (pendingSearch.value) checked.value = []
  if (!value.trim()) filters.value.keyword = ''
})
watch(checked, (ids) => {
  if (ids.length) notice.value = ''
})
watch([filters, size], () => void load(), { deep: true })
watch(() => props.initialArchived, (value) => { filters.value.archived = admin.value && !!value })
onMounted(() => {
  void options()
  void load()
})

async function submit(action: BatchAction) {
  if (!admin.value || archived.value || busy.value || !selected.value.length) return
  busy.value = true
  notice.value = ''
  failed.value = false
  try {
    const { data } = await submitTicketBatch(selected.value, action)
    notice.value =
      action.kind === 'assign'
        ? `已成功分配 ${data.count} 张工单。`
        : `已调整 ${data.count} 张工单的优先级。`
  } catch (err) {
    failed.value = true
    const code = (err as { response?: { status?: number } })?.response?.status
    notice.value =
      code === 409 || code === 422
        ? (err instanceof Error ? err.message : '工单已变化，本批未修改。') + ' 请核对后重新选择。'
        : code === 403
          ? '没有批量操作权限。'
          : '无法确认提交结果，请先核对工单历史，避免重复操作。'
    if (code === 409) void options()
  } finally {
    await load(page.value, true)
    busy.value = false
  }
}
</script>

<template>
  <section class="ticket-list">
    <header>
      <div>
        <h2>{{ personal ? '我提交的工单' : admin ? '全部工单' : '我负责的工单' }}</h2>
        <p>
          {{
            personal
              ? '跟踪你提交的工单进度'
              : admin
                ? '查看全部工单，按条件筛选后可批量处理'
                : '查看分配给你的工单'
          }}
        </p>
      </div>
      <button v-if="!personal && !archived" :disabled="!canExport" @click="openExport">导出筛选结果 CSV</button>
    </header>
    <div v-if="exportOpen" class="export-panel" role="region" aria-label="导出设置">
      <h3>选择导出字段</h3>
      <p>当前筛选约 {{ total }} 张；导出全部匹配记录，不受分页限制。下载时会重新查询。</p>
      <p>最多 10,000 张、30 MiB。时间以 UTC 输出；问题描述默认不导出。</p>
      <div class="export-fields">
        <label v-for="field in ticketExportFields" :key="field.key">
          <input v-model="exportFields" type="checkbox" :value="field.key" :disabled="exporting" />
          {{ field.label }}
        </label>
      </div>
      <p v-if="total > 10000" role="alert" class="warning">请缩小筛选范围后再导出。</p>
      <div class="line">
        <button :disabled="exporting" @click="exportFields = ticketExportFields.map((f) => f.key)">
          全选字段
        </button>
        <button :disabled="exporting" @click="exportFields = []">清空字段</button>
        <button :disabled="exporting" @click="exportOpen = false">取消</button>
        <button
          class="primary"
          :disabled="!canExport || !exportFields.length || total > 10000"
          @click="downloadExport"
        >
          {{ exporting ? '正在生成 CSV…' : '确认导出' }}
        </button>
      </div>
    </div>
    <div class="card">
      <form @submit.prevent="find">
        <fieldset :disabled="busy">
          <div class="line">
            <div class="search">
              <input
                v-model="search"
                type="search"
                maxlength="200"
                placeholder="工单编号或标题"
                aria-label="工单编号或标题"
              />
              <button class="primary">搜索</button>
            </div>
            <select v-if="admin" v-model="filters.archived" aria-label="工单范围">
              <option :value="false">有效工单</option>
              <option :value="true">已删除工单（只读）</option>
            </select>
            <select v-model="filters.status" aria-label="工单状态">
              <option value="">全部状态</option>
              <option v-for="(label, key) in statuses" :key="key" :value="key">{{ label }}</option>
            </select>
            <select v-model="filters.priority" aria-label="优先级">
              <option value="">全部优先级</option>
              <option v-for="(label, key) in priorities" :key="key" :value="key">
                {{ label }}
              </option>
            </select>
            <select v-model="filters.category" aria-label="分类">
              <option value="">全部分类</option>
              <option v-for="c in categories" :key="c.id" :value="c.id">{{ c.name }}</option>
            </select>
            <select v-model="filters.urge" aria-label="催办情况">
              <option value="">全部催办情况</option>
              <option value="yes">已催办</option>
              <option value="no">未催办</option>
            </select>
            <select v-if="admin" v-model="filters.owner" aria-label="负责人">
              <option value="">全部负责人</option>
              <option value="none">未分配</option>
              <option v-for="a in agents" :key="a.id" :value="a.id">
                {{ a.display_name }}（{{ a.username }}）
              </option>
            </select>
          </div>
          <div class="line">
            <span>创建日期</span>
            <input
              v-model="filters.start"
              type="date"
              aria-label="开始日期"
              min="1001-01-01"
              max="9998-12-31"
            />
            <span>至</span>
            <input
              v-model="filters.end"
              type="date"
              aria-label="结束日期"
              min="1001-01-01"
              max="9998-12-31"
            />
            <select v-model="filters.sort" aria-label="排序方式">
              <option value="newest">最新创建</option>
              <option value="oldest">最早创建</option>
              <option value="priority">优先级从高到低</option>
            </select>
            <button type="button" @click="reset">清除全部筛选</button>
            <button type="button" :disabled="loading" @click="load(page)">刷新</button>
          </div>
        </fieldset>
      </form>
      <p v-if="pendingSearch" class="feedback pending" role="status">
        关键词尚未应用，请点击「搜索」或按回车键。
      </p>
      <p v-if="optionsError" class="feedback warning" role="alert">
        {{ optionsError }} <button :disabled="busy" @click="options">重试</button>
      </p>
      <p
        v-if="notice"
        :role="failed ? 'alert' : 'status'"
        class="feedback"
        :class="{ warning: failed }"
      >
        {{ notice }}
      </p>
      <TicketBatchBar
        v-if="admin && !archived && selected.length"
        :key="checked.join(',')"
        :rows="selected"
        :agents="agents"
        :busy="busy"
        @clear="checked = []"
        @submit="submit"
      />
      <div v-if="invalid" role="alert" class="empty warning">开始日期不能晚于结束日期。</div>
      <div v-else-if="loading" class="empty" role="status">正在加载工单…</div>
      <div v-else-if="error" class="empty warning" role="alert">
        {{ error }} <button @click="load(page, true)">重新加载</button>
      </div>
      <div v-else-if="!rows.length" class="empty">{{ archived ? '没有符合当前条件的已删除工单。' : '没有符合当前条件的工单。' }}</div>
      <div v-else class="table-wrap">
        <table>
          <thead>
            <tr>
              <th v-if="admin && !archived">
                <input
                  type="checkbox"
                  aria-label="全选本页可操作工单"
                  :checked="all"
                  :indeterminate="!!selected.length && !all"
                  :disabled="!eligible.length || busy || pendingSearch"
                  @change="checked = all ? [] : eligible.map((t) => t.id)"
                />
              </th>
              <th>工单编号</th>
              <th>标题 / 分类</th>
              <th>状态</th>
              <th>优先级</th>
              <th v-if="admin">负责人</th>
              <th>创建时间</th>
              <th>{{ archived ? '删除时间' : '更新时间' }}</th>
              <th v-if="!personal">操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="t in rows" :key="t.id" :class="{ selected: checked.includes(t.id) }">
              <td v-if="admin && !archived">
                <input
                  v-model="checked"
                  type="checkbox"
                  :aria-label="'选择 ' + t.ticket_no"
                  :value="t.id"
                  :disabled="busy || pendingSearch || !eligible.includes(t)"
                />
              </td>
              <td>
                <RouterLink :to="'/tickets/' + t.id + (archived ? '?archived=true' : '')">{{ t.ticket_no }}</RouterLink>
              </td>
              <td class="subject">
                {{ t.title }} <TicketUrgeBadge :count="t.urge_count" :status="t.status" />
                <small>{{
                  categories.find((c) => c.id === t.category_id)?.name || '分类 #' + t.category_id
                }}</small>
              </td>
              <td>
                <span class="badge" :class="t.status">{{ statuses[t.status] }}</span>
              </td>
              <td>
                <span class="badge" :class="t.priority">{{ priorities[t.priority] }}</span>
              </td>
              <td v-if="admin">{{ t.assignee_id ? ownerName(t.assignee_id) : '未分配' }}</td>
              <td>{{ localTime(t.created_at) }}</td>
              <td>{{ localTime(archived && t.deleted_at ? t.deleted_at : t.updated_at) }}</td>
              <td v-if="!personal"><RouterLink :to="'/tickets/' + t.id + (archived ? '?archived=true' : '')">查看详情</RouterLink></td>
            </tr>
          </tbody>
        </table>
      </div>
      <footer v-if="!loading && !invalid && !error">
        <span>共 {{ total }} 张</span>
        <select v-model="size" aria-label="每页数量" :disabled="busy">
          <option v-for="n in [1, 5, 10, 20]" :key="n" :value="n">每页 {{ n }} 张</option>
        </select>
        <span v-if="pages" class="page">第 {{ page }} / {{ pages }} 页</span>
        <button :disabled="busy || page <= 1" @click="load(page - 1)">上一页</button>
        <button :disabled="busy || page >= pages" @click="load(page + 1)">下一页</button>
      </footer>
    </div>
  </section>
</template>

<style scoped>
.ticket-list {
  min-width: 0;
  color: #334155;
  font-size: 14px;
}
header,
.line,
.search,
footer {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
}
header {
  justify-content: space-between;
  margin-bottom: 20px;
}
h2 {
  margin: 0;
  font-size: 24px;
  color: #17253f;
}
p {
  margin: 6px 0 0;
  color: #64748b;
}
.export-panel {
  background: white;
  border: 1px solid #dfe6ef;
  border-radius: 12px;
  padding: 20px;
  margin-bottom: 14px;
}
.export-panel h3 {
  margin: 0;
  color: #17253f;
}
.export-fields {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
  gap: 12px;
  margin: 16px 0;
}
.export-fields label {
  display: flex;
  align-items: center;
  gap: 8px;
}
.card {
  background: white;
  border: 1px solid #dfe6ef;
  border-radius: 12px;
  overflow: hidden;
}
fieldset {
  min-width: 0;
  border: none;
  padding: 20px;
  margin: 0;
}
.line + .line {
  margin-top: 12px;
}
.search {
  flex: 1 1 255px;
  flex-wrap: nowrap;
  min-width: 0;
}
.search input {
  min-width: 0;
  width: 100%;
}
select,
button,
input:not([type='checkbox']) {
  box-sizing: border-box;
  border-radius: 7px;
  height: 36px;
  font: inherit;
  background: white;
  color: #334155;
  padding: 0 11px;
  max-width: 100%;
  border: 1px solid #cbd5e1;
}
input[type='checkbox'] {
  width: 16px;
  height: 16px;
  margin: 0;
  accent-color: #1d4ed8;
  vertical-align: middle;
}
button,
select,
input[type='checkbox'] {
  cursor: pointer;
}
button {
  white-space: nowrap;
}
button.primary {
  background: #1d4ed8;
  color: white;
  border-color: #1d4ed8;
}
button:hover:enabled {
  border-color: #1d4ed8;
}
:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
.feedback,
.empty {
  padding: 14px 20px;
  margin: 0;
  background: #ecfdf5;
  color: #047857;
}
.empty {
  padding-block: 48px;
  text-align: center;
  color: #64748b;
  background: #f8fafc;
}
.pending {
  color: #1e40af;
  background: #eff6ff;
}
.warning {
  color: #b42318;
  background: #fff7ed;
}
.table-wrap {
  overflow-x: auto;
}
table {
  width: 100%;
  border-collapse: collapse;
  white-space: nowrap;
  font-size: 13px;
}
th,
td {
  text-align: left;
  padding: 14px 12px;
  border-top: 1px solid #e2e8f0;
}
th {
  background: #f8fafc;
  color: #52637a;
}
tr.selected {
  background: #eff6ff;
}
.subject {
  min-width: 155px;
  max-width: 360px;
  white-space: normal;
  overflow-wrap: anywhere;
  font-size: 14px;
}
small {
  display: block;
  color: #64748b;
  margin-top: 4px;
}
a {
  text-decoration: none;
  color: #1d4ed8;
}
a:hover {
  text-decoration: underline;
}
.badge {
  display: inline-block;
  padding: 4px 9px;
  border-radius: 20px;
  font-size: 12px;
  font-weight: 600;
  background: #f1f5f9;
  color: #475569;
}
.HIGH {
  background: #fef2f2;
  color: #b91c1c;
}
.OPEN {
  background: #fff7ed;
  color: #c2410c;
}
.ASSIGNED,
.NORMAL {
  background: #eff6ff;
  color: #1d4ed8;
}
.IN_PROGRESS {
  background: #f5f3ff;
  color: #6d28d9;
}
.RESOLVED {
  background: #ecfdf5;
  color: #047857;
}
footer {
  border-top: 1px solid #e2e8f0;
  padding: 16px 20px;
  color: #64748b;
}
.page {
  margin-left: auto;
}
@media (max-width: 640px) {
  fieldset,
  footer {
    padding: 12px;
  }
  .line select {
    flex: 1 1 120px;
    min-width: 0;
  }
  .search {
    flex-basis: 100%;
  }
  .page {
    flex-basis: 100%;
  }
}
</style>
