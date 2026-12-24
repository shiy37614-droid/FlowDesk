<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  confirmChange, getCandidates, previewChange, searchAgent,
  type AgentTicket, type Candidate, type Change, type Preview, type SearchResult
} from '../api/aiAgent'

import { useAuthStore } from '../stores/auth'
import { readConversations, saveConversations, type Conversation } from '../stores/agentMemory'

const route = useRoute()
const router = useRouter()
const prompts = ['待分配工单', '高优先级未解决工单', '今天创建的工单', '处理中工单', '知识库 VPN']
const statuses = { OPEN: '待分配', ASSIGNED: '已分配', IN_PROGRESS: '处理中', RESOLVED: '已解决', CLOSED: '已关闭' }
const levels = { HIGH: '高', NORMAL: '普通', LOW: '低' }
const verbs = { IN_PROGRESS: '开始处理', RESOLVED: '标记已解决', CLOSED: '关闭工单' }
const input = ref('')
const remote = ref(false)
const result = ref<SearchResult | null>(null)
const current = ref<AgentTicket | null>(null)
const people = ref<Candidate[]>([])
const selected = ref<number | null>(null)
const preview = ref<Preview | null>(null)
const busy = ref('')
const error = ref('')
const success = ref('')
const lastQuery = ref('')
const auth = useAuthStore()
const owner = auth.user?.id
const sessions = ref<Conversation[]>(owner ? readConversations(owner) : [])
const active = computed(() => sessions.value[0])
const transcript = ref<HTMLElement | null>(null)
const inputBox = ref<HTMLInputElement | null>(null)
const askDelete = ref(false)
const storageFailed = ref(false)
const promptsNow = computed(() => {
  const ctx = active.value?.context
  if (!ctx) return prompts
  if (ctx.single) return ['返回列表', ...(ctx.ids.indexOf(ctx.focus!) < ctx.ids.length - 1 ?
    [ctx.filters.scope === 'tickets' ? '下一张' : '下一篇'] : []), '待分配工单', '知识库 VPN']
  if (ctx.filters.scope === 'knowledge') return [...(ctx.ids.length ? ['查看第一篇'] : []), '知识库', '最近工单']
  return [
    ctx.filters.priority === 'HIGH' ? '不限优先级' : '只看高优先级的',
    ...(ctx.ids.length ? ['这张谁负责', '这张有相关文章吗'] : []),
    '本周的呢', '最近工单', '知识库 VPN'
  ]
})
function save() {
  if (owner && auth.user?.id === owner) storageFailed.value = !saveConversations(owner, sessions.value)
}
function showLatest() {
  void nextTick(() => {
    if (transcript.value) transcript.value.scrollTop = transcript.value.scrollHeight
  })
}
function resetView() {
  resetDetail()
  askDelete.value = false
  remote.value = false
  input.value = ''
  lastQuery.value = ''
  result.value = null
  error.value = ''
  success.value = ''
}
function startNew() {
  if (busy.value) return
  resetView()
  if (!active.value || active.value.turns.length) {
    sessions.value.unshift({ title: '新对话', turns: [], context: null })
    sessions.value = sessions.value.slice(0, 10)
  }
  save()
  inputBox.value?.focus()
}
async function restoreActive() {
  resetView()
  const session = active.value
  if (!session) return
  lastQuery.value = session.turns[session.turns.length - 1]?.question ?? ''
  showLatest()
  if (session.context) await search('恢复会话', false, 'resume')
}
function switchTo(event: Event) {
  if (busy.value) return
  const picker = event.target as HTMLSelectElement
  const index = Number(picker.value)
  const session = sessions.value.splice(index, 1)[0]
  if (!session) return
  if (!active.value?.turns.length) sessions.value.shift()
  sessions.value.unshift(session)
  picker.value = '0'
  save()
  void restoreActive()
}
function revisit(index: number) {
  const chat = active.value
  const saved = chat?.turns[index]?.snapshot
  if (busy.value || !chat || !saved) return
  chat.context = JSON.parse(JSON.stringify(saved))
  void restoreActive()
}
function removeActive() {
  if (busy.value) return
  sessions.value.shift()
  save()
  void restoreActive()
}

const recommended = computed(() => people.value[0])
const panel = ref<HTMLElement | null>(null)
const message = (e: unknown) => e instanceof Error ? e.message : '操作失败，请稍后重试。'

function resetDetail() {
  preview.value = null
  current.value = null
  people.value = []
  selected.value = null
}

async function selectTicket(item: AgentTicket, focus = true) {
  if (busy.value) return
  resetDetail()
  error.value = ''
  current.value = item
  const context = active.value?.context
  if (context && context.ids.includes(item.id)) {
    context.focus = item.id
    save()
  }
  if (focus && window.innerWidth < 960) panel.value?.scrollIntoView?.({ behavior: 'smooth', block: 'start' })
  if (item.status !== 'OPEN') return
  busy.value = 'candidates'
  try {
    people.value = (await getCandidates(item.id)).data
    selected.value = recommended.value?.id ?? null
  } catch (e) {
    error.value = message(e)
  } finally {
    busy.value = ''
  }
}

async function search(text: string, useModel = false, mode: 'manual' | 'quick' | 'resume' | 'updated' = 'quick') {
  text = text.trim()
  if (busy.value || !text) return
  const session = active.value
  const resume = mode === 'resume'
  const manual = mode === 'manual'
  const history = useModel && manual ? (session?.turns ?? []).filter(t => t.shared).slice(-3)
    .map(t => ({ question: t.question, advice: t.advice ? t.answer : '' })) : []
  const context = mode === 'updated' ? null : session?.context
  busy.value = 'search'
  preview.value = null
  askDelete.value = false
  error.value = ''
  if (mode !== 'updated') success.value = ''
  remote.value = false
  try {
    const response = context || history.length || resume
      ? await searchAgent(text, useModel, { context, history, resume })
      : await searchAgent(text, useModel)
    if (auth.user?.id !== owner) return
    const data = response.data
    resetDetail()
    result.value = data.scope === 'advice' ? null : data
    if (!session) sessions.value.unshift({ title: text, turns: [], context: null })
    const chat = sessions.value[0]!
    chat.context = data.context ?? null
    if (!resume) {
      lastQuery.value = text
      if (!chat.turns.length) chat.title = text.slice(0, 32)
      const usage = data.receipt ? ' · #' + data.receipt.record_id + ' · ' + (data.receipt.total_tokens ?? '未知') + ' Token' : ''
      chat.turns.push({
        question: mode === 'updated' ? '刷新工单 ' + text : text,
        answer: mode === 'updated' ? success.value : data.answer || data.criteria,
        origin: (data.scope === 'advice' ? '模型建议 · 请核实' : data.engine) + usage,
        advice: data.scope === 'advice', shared: manual && useModel && !!data.receipt,
        snapshot: data.context ? JSON.parse(JSON.stringify(data.context)) : null
      })
      chat.turns = chat.turns.slice(-20)
      sessions.value = sessions.value.slice(0, 10)
    }
    if (manual) input.value = ''
    save()
    showLatest()
  } catch (e) {
    error.value = message(e)
    if (manual) input.value = text
    return
  } finally {
    busy.value = ''
  }
  const first = result.value?.tickets.find(t => t.id === active.value?.context?.focus) ?? result.value?.tickets[0]
  if (first) await selectTicket(first, false)
}
async function propose(change: Change) {
  if (busy.value) return
  busy.value = 'preview'
  error.value = ''
  success.value = ''
  try {
    preview.value = (await previewChange(change)).data
  } catch (e) {
    error.value = message(e)
  } finally {
    busy.value = ''
  }
}

async function execute() {
  if (!preview.value || busy.value) return
  busy.value = 'confirm'
  error.value = ''
  let id: number
  try {
    const { data } = await confirmChange(preview.value)
    success.value = data.number + ' 已更新 · ' + data.label
    id = data.id
  } catch (e) {
    error.value = message(e) + ' 请核对最新工单后再操作。'
    resetDetail()
    return
  } finally {
    busy.value = ''
  }
  await search('#' + id, false, 'updated')
}

onUnmounted(() => window.removeEventListener('resize', showLatest))
onMounted(() => {
  window.addEventListener('resize', showLatest)
  const id = route.query.ticket
  if (typeof id === 'string' && /^[1-9][0-9]{0,14}$/.test(id)) {
    const query = { ...route.query }
    delete query.ticket
    void router.replace({ query })
    const ctx = active.value?.context
    const sameTicket = ctx?.filters.scope === 'tickets' && ctx.focus === Number(id)
    if (active.value?.turns.length && !sameTicket) startNew()
    if (sameTicket) void restoreActive()
    else void search('#' + id)
  } else if (active.value) void restoreActive()
  else void search('待分配工单')
})
</script>

<template>
  <div class="agent-space">
    <section class="query-box">
      <div class="conversation-tools">
        <div class="line grow">
          <div class="mark" aria-hidden="true">✦</div>
          <select aria-label="切换对话" :disabled="!!busy || !sessions.length" @change="switchTo">
            <option v-if="!sessions.length">新对话</option>
            <option v-for="(chat, i) in sessions" :value="i" :key="i">{{ chat.title }}（{{ chat.turns.length }} 轮）</option>
          </select>
        </div>
        <div class="line">
          <button class="plain" :disabled="!!busy" @click="startNew">＋ 新对话</button>
          <button class="remove" v-if="active" :disabled="!!busy" @click="askDelete = !askDelete">{{ askDelete ? '取消' : '删除对话' }}</button>
        </div>
      </div>
      <div v-if="askDelete" class="notice warn">删除当前对话和记忆？工单与审计记录会保留。
        <button class="remove" :disabled="!!busy" @click="removeActive">确认删除</button>
      </div>
      <div class="transcript" ref="transcript" role="log" aria-label="对话记录" v-if="active?.turns.length">
        <div v-for="(turn,i) in active.turns" :key="i" class="turn">
          <div class="question">{{ turn.question }}</div>
          <div class="response">
            <small>{{ turn.origin }}</small>
            <div>{{ turn.answer }}</div>
            <button class="revisit" v-if="turn.snapshot && i < active.turns.length - 1 && !turn.advice"
              :disabled="!!busy" @click="revisit(i)">恢复这轮查询</button>
          </div>
        </div>
      </div>
      <div class="greeting" v-else-if="!busy">
        <h2>从哪一组工单开始？</h2>
        <p>可连续追问，例如先查“最近工单”，再问“只看高优先级的”。</p>
      </div>
      <div class="line top settings">
        <span>{{ storageFailed ? '无法保存到浏览器，仅当前页面可用' : '仅在本标签页保留最近 10 个对话，每个 20 轮。退出登录后清除。' }}</span>
        <label class="model"><input type="checkbox" v-model="remote" :disabled="!!busy"> 本次用模型问答</label>
      </div>
      <p class="remote-note" v-if="remote">将发送本次问题，以及本对话中最近 3 次已发送给模型的问题和对应模型建议，可能产生费用。请勿输入敏感信息。</p>
      <form class="ask" @submit.prevent="search(input, remote, 'manual')">
        <input ref="inputBox" aria-label="输入问题" v-model="input" :disabled="!!busy" maxlength="300" autocomplete="off"
          :placeholder="active?.turns.length ? '继续追问，或输入新问题…' : '查询工单、搜索知识库，或勾选模型问答…'">
        <button class="primary" :disabled="!!busy || !input.trim()">{{ busy === 'search' ? '处理中…' : '发送 →' }}</button>
      </form>
      <div class="chips">
        <button v-for="q in promptsNow" :key="q" :disabled="!!busy" :class="{ picked: lastQuery === q }"
          @click="search(q)">{{ q }}</button>
      </div>
    </section>

    <div v-if="success" role="status" class="notice">{{ success }}</div>
    <div v-if="error" role="alert" class="notice warn">{{ error }}</div>

    <div v-if="result" class="workspace" :class="{ full: result.scope === 'knowledge' }">
      <section class="surface matches">
        <div class="heading">
          <div class="line top">
            <h3>{{ result.criteria }} <span class="count">{{ result.total }}</span></h3>
            <span class="origin">{{ result.scope === 'tickets' ? '工单结果' : '已发布文章' }}</span>
          </div>
          <p v-if="result.total > result.tickets.length + result.articles.length">仅展示最近 {{ result.tickets.length + result.articles.length }} 条，请缩小查询范围</p>
        </div>
        <div v-if="!result.total" class="empty">
          <strong>没有匹配的{{ result.scope === 'knowledge' ? '已发布文章' : '工单' }}</strong>
          <p>试试更短的关键词，或选择上方快捷查询。</p>
          <button class="plain" :disabled="!!busy" @click="search(result.scope === 'knowledge' ? '知识库' : '最近工单')">查看最近{{ result.scope === 'knowledge' ? '文章' : '工单' }}</button>
        </div>
        <button v-for="(t,i) in result.tickets" :key="t.id" class="ticket" :disabled="!!busy"
          :aria-pressed="current?.id === t.id" @click="selectTicket(t)">
          <span class="line top"><span class="number">{{ result.context?.single ? '' : (i+1) + ' · ' }}{{ t.number }}</span><span class="state" :class="t.status">{{ statuses[t.status] }}</span></span>
          <strong>{{ t.title }}</strong>
          <span class="meta"><b :class="t.priority">{{ levels[t.priority] }}优先级</b> · {{ t.category }} · {{ t.owner || '暂无负责人' }}</span>
        </button>
        <details v-for="(a,i) in result.articles" :key="a.id" :open="result.context?.single">
          <summary>{{ result.context?.single ? '' : (i+1) + ' · ' }}{{ a.title }} <span class="number">{{ a.category }}</span></summary>
          <p>{{ a.summary }}</p>
          <div class="content">{{ a.content }}</div>
        </details>
      </section>

      <aside ref="panel" class="surface detail" v-if="result.scope === 'tickets'">
        <div v-if="!current" class="empty">选择工单后可查看处理建议。</div>
        <template v-else>
          <div class="line top">
            <h3>{{ preview ? '确认变更' : current.status === 'OPEN' ? '分配建议' : '状态管理' }}</h3>
            <RouterLink :to="'/tickets/' + current.id">工单详情 ↗</RouterLink>
          </div>
          <div class="subject">
            <span class="number">{{ preview?.number ?? current.number }}</span>
            <h4>{{ preview?.title ?? current.title }}</h4>
            <p>{{ statuses[preview?.previous ?? current.status] }} · {{ current.owner || '暂无负责人' }}</p>
          </div>
          <template v-if="preview">
            <div class="review">
              <strong>{{ preview.label }}</strong>
              <p>确认后将更新工单并写入操作审计，按现有规则发送邮件通知。预览有效期为 5 分钟。</p>
            </div>
            <div class="line">
              <button class="plain" :disabled="!!busy" @click="preview = null">取消</button>
              <button class="primary grow" :disabled="!!busy" @click="execute">{{ busy ? '正在执行…' : '确认执行' }}</button>
            </div>
          </template>
          <template v-else-if="current.status === 'OPEN'">
            <p v-if="busy === 'candidates'">正在计算在办量…</p>
            <p v-else-if="!people.length">{{ error ? '无法读取候选人。' : '暂无可分配的在职处理人，请检查账号设置。' }}</p>
            <template v-else>
              <p>优先推荐在办量较少的处理人。数量相同时，优先选择解决过更多同类工单的人。</p>
              <label v-for="person in people" class="person" :key="person.id" :class="{ chosen: selected === person.id }">
                <input type="radio" name="person" v-model="selected" :value="person.id" :disabled="!!busy">
                <span class="grow"><strong>{{ person.name }}</strong> <small>@{{ person.username }}</small>
                  <small class="work">在办 {{ person.active }} 单 · 同类已解决 {{ person.similar }} 单</small>
                </span>
                <span v-if="person.id === recommended?.id" class="state">推荐</span>
              </label>
              <button class="primary wide" :disabled="!!busy || !selected" @click="propose({ ticket_id: current.id, assignee_id: selected })">预览分配</button>
            </template>
          </template>
          <template v-else>
            <p v-if="!current.next_statuses.length">当前工单已关闭，没有可执行的状态变更。</p>
            <button v-for="status in current.next_statuses" :key="status" class="plain wide" :disabled="!!busy"
              @click="propose({ ticket_id: current.id, status })">预览{{ current.status === 'RESOLVED' && status === 'IN_PROGRESS' ? '重新打开' : verbs[status] }}</button>
          </template>
        </template>
      </aside>
    </div>
  </div>
</template>

<style scoped>
.agent-space{max-width:1250px;margin:auto;display:grid;gap:20px;overflow-wrap:anywhere;grid-template-columns:minmax(0,1fr)}
.query-box,.surface{border:1px solid #dde6f2;border-radius:17px;background:white;box-shadow:var(--fd-shadow)}
.query-box{padding:25px 28px;background:linear-gradient(117deg,#fff 50%,#eef4ff)}
.line,.chips,.ask,.person,.model{display:flex;gap:12px;align-items:center}
.top{justify-content:space-between}
.mark{display:grid;place-items:center;background:#346af1;color:#fff;border-radius:14px;font-size:25px;flex:0 0 46px;height:46px}
h2,h3,h4,p{margin:0}
h2{font-size:21px;letter-spacing:-.5px}
h3{font-size:16px}
p,.meta,.origin,.number,small,.model{font-size:12px;color:#5f718d;line-height:1.7}
p{margin-top:5px}
.model{gap:5px;cursor:pointer;white-space:nowrap}
input{accent-color:#3167e7}
.ask{border:1px solid #cddbf2;background:white;padding:7px;border-radius:14px;margin:22px 0 14px;box-shadow:0 4px 13px #194c9910}
.ask:focus-within{border-color:#5285fa;box-shadow:0 0 0 3px #3071f21c}
.agent-space .query-box .ask input{min-width:0;flex:1;border:none!important;box-shadow:none!important;outline:none;color:#192e50;padding:0 11px;background:transparent}
button{border:none;border-radius:10px;font-size:13px;font-weight:600}
button:disabled:not(.ticket){opacity:.55}
.primary,.plain{padding:11px 20px;white-space:nowrap}
.primary{background:#2e64e5;color:white}
.primary:enabled:hover{background:#2451bf}
.plain,.chips button{background:#fff;border:1px solid #dae3f2;color:#35527e}
.chips{flex-wrap:wrap;gap:8px}
.chips button{font-size:12px;padding:7px 12px;border-radius:20px;font-weight:500}
.chips .picked,.chips button:hover,.plain:hover{color:#285ecf;background:#edf3ff;border-color:#b8ceff}
.workspace{display:grid;grid-template-columns:minmax(0,1.5fr) minmax(350px,1fr);gap:20px;align-items:start}
.workspace.full{grid-template-columns:minmax(0,1fr)}
.surface{min-width:0;overflow:hidden}.detail{scroll-margin-top:110px}
.heading,details,.detail{padding:22px 24px}
.heading .line{flex-wrap:wrap}
.count,.state{font-size:11px;font-weight:600;padding:4px 9px;background:#edf3ff;color:#3061cc;border-radius:7px}
.state{white-space:nowrap}
.state.OPEN{background:#fff4dd;color:#975c0b}
.state.RESOLVED{background:#def6ed;color:#087655}
.state.CLOSED{background:#eef1f6;color:#4d5b70}
.ticket,details{border-top:1px solid #eaf0f7}
.ticket{display:grid;width:100%;text-align:left;gap:5px;background:#fff;border-radius:0;padding:15px 24px;color:inherit;font-weight:400;overflow-wrap:anywhere;grid-template-columns:minmax(0,1fr)}
.ticket:hover{background:#f8faff}
.ticket[aria-pressed=true]{background:#f1f6ff;box-shadow:inset 3px 0 #3268e8}
.ticket strong,h4{font-size:15px;line-height:1.55}
.meta b{font-weight:500}
.HIGH{color:#bb3f29}
.subject,.review,.notice{border-radius:12px;padding:14px 16px;background:#f5f8fc;margin:18px 0}
.subject h4{margin-top:4px}
.person{cursor:pointer;padding:12px 14px;margin:10px 0;border:1px solid #e1e9f4;border-radius:11px}
.chosen{background:#f4f8ff;border-color:#89acfc}
.person input{margin:0}
.work{display:block}
.grow{flex:1;min-width:0}
.wide{margin-top:12px;width:100%}
.review{background:#fff6e3;color:#784d04}
.notice{background:#def7ec;color:#11694f;margin:0}
.warn{background:#ffede9;color:#a53825}
.empty{padding:46px 20px;text-align:center;color:#61718e}
.empty button{margin-top:12px}
summary{cursor:pointer;font-weight:650}
.content{white-space:pre-wrap;line-height:1.85;margin-top:18px}
a{font-size:12px;text-decoration:none}
@media(max-width:959px){.workspace{grid-template-columns:minmax(0,1fr)}.matches{max-height:54vh;overflow:auto}.full .matches{max-height:none}.query-box>.line{align-items:start;flex-direction:column}}
@media(max-width:550px){.query-box,.heading,.detail,details{padding:16px}.ticket{padding:14px 16px}h2{font-size:17px}.ask{gap:2px}.ask input{padding:0 4px;font-size:13px}.primary{padding:11px 13px}.mark{display:none}}
.conversation-tools,.settings{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}
.conversation-tools select{width:min(340px,100%);min-width:0;max-width:100%;padding:8px;font-weight:650}
.conversation-tools .plain{padding:9px 14px}
.remove{color:#9e4336;background:transparent;padding:8px 4px}
.transcript{margin:18px 0;max-height:295px;overflow:auto;scrollbar-width:thin;overscroll-behavior:contain;padding:0 8px 0 0}
.turn{display:flex;flex-direction:column;align-items:flex-start;gap:5px;line-height:1.7;white-space:pre-wrap}
.turn+.turn{margin-top:14px}
.question,.response{overflow-wrap:anywhere;max-width:88%;padding:10px 15px;border-radius:16px;font-size:14px}
.question{align-self:flex-end;background:#3064dd;color:white;border-bottom-right-radius:4px}
.response{background:#f0f4fc;border-bottom-left-radius:4px;color:#203854}
.revisit{padding:4px 0 0;color:#2857bd;background:transparent;font-size:12px}
.response small{display:block;margin-bottom:3px;color:#4c6381;font-size:11px}
.settings{color:#64758e;font-size:12px;gap:6px}
.query-box .ask{margin-top:10px}
.greeting{margin:26px 0}
.remote-note{color:#985600}
@media(max-width:650px){.conversation-tools>.grow{min-width:100%}.conversation-tools select{flex:1}.transcript{max-height:245px}.question,.response{font-size:13px;max-width:96%}.settings{align-items:start;flex-direction:column}}
</style>
