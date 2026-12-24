<script setup lang="ts">
import { computed, onUnmounted, ref, watch } from 'vue'
import { adoptGuidance, getGuidance, type TicketGuidance } from '../api/aiAssistant'
import type { TicketRead } from '../api/ticket'

const props = defineProps<{ ticket: TicketRead; comment: string; locked: boolean }>()
const emit = defineEmits<{
  updated: [ticket: TicketRead]
  insert: [id: number, text: string]
}>()
const result = ref<TicketGuidance | null>(null)
const loading = ref(false)
const saving = ref(false)
const review = ref(false)
const consent = ref(false)
const error = ref('')
const draft = ref('')
const initialDraft = ref('')
const priority = { LOW: '低', NORMAL: '普通', HIGH: '高' }
const engines = { LOCAL_RULES: '本地分析', REMOTE_AI: '模型分析', LOCAL_FALLBACK: '已回退本地' }
const modified = computed(() => draft.value !== initialDraft.value)
const remaining = computed(() => 5000 - props.comment.length - (props.comment ? 2 : 0) - draft.value.trim().length)
const busy = computed(() => loading.value || saving.value || props.locked)
let sequence = 0

async function analyse(remote = false, preserveDraft = true) {
  if (loading.value || saving.value) return
  const run = ++sequence
  const id = props.ticket.id
  const keep = preserveDraft && modified.value
  loading.value = true
  review.value = false
  consent.value = false
  error.value = ''
  try {
    const { data } = await getGuidance(id, remote)
    if (run !== sequence) return
    if (data.ticket_id !== id || data.status !== props.ticket.status ||
        data.current_category_id !== props.ticket.category_id || data.current_priority !== props.ticket.priority) {
      result.value = null
      error.value = '工单信息已变化，请先刷新详情页。'
      return
    }
    result.value = data
    initialDraft.value = data.reply_draft
    if (!keep) draft.value = data.reply_draft
  } catch (e) {
    if (run === sequence) {
      result.value = null
      error.value = e instanceof Error ? e.message : '分析失败，请稍后重试。'
    }
  } finally {
    if (run === sequence) loading.value = false
  }
}

watch(() => props.ticket, (current, previous) => {
  sequence++
  loading.value = saving.value = false
  result.value = null
  const same = previous?.id === current.id
  if (!same) draft.value = initialDraft.value = ''
  void analyse(false, same)
}, { immediate: true })
onUnmounted(() => { sequence++ })

async function confirm() {
  const suggestion = result.value?.proposal
  if (!review.value || !suggestion || busy.value) return
  const run = ++sequence
  saving.value = true
  error.value = ''
  try {
    const { data } = await adoptGuidance(props.ticket.id, suggestion)
    if (run === sequence && data.id === props.ticket.id) emit('updated', data)
  } catch (e) {
    if (run === sequence) {
      error.value = e instanceof Error ? e.message : '操作失败，请核查最新工单。'
      if (result.value) result.value.proposal = null
    }
  } finally {
    if (run === sequence) saving.value = review.value = false
  }
}

function insert() {
  if (busy.value || !draft.value.trim() || remaining.value < 0 || props.ticket.status === 'CLOSED') return
  emit('insert', props.ticket.id, draft.value.trim())
}
</script>

<template>
  <section class="guide" aria-label="AI 处理建议">
    <header>
      <div class="heading"><span class="spark" aria-hidden="true">✦</span><h3>AI 处理建议</h3>
        <span class="tag" v-if="result">{{ engines[result.engine] }}</span>
      </div>
      <div class="actions">
        <button :disabled="busy" @click="analyse(false)">重新分析</button>
        <button class="model" :disabled="busy" @click="consent = !consent; review = false">{{ consent ? '取消' : '使用远程模型' }}</button>
      </div>
    </header>
    <div v-if="consent" class="notice">
      本次将发送工单标题、描述前 5000 字和分类列表，可能产生费用。请先确认其中没有敏感信息。不会发送历史案例、评论或附件。
      <button class="primary remote" :disabled="busy" @click="analyse(true)">确认调用一次</button>
    </div>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
    <p v-if="loading" role="status">正在分析工单并匹配历史案例…</p>
    <template v-else-if="result">
      <p class="summary">{{ result.summary }}</p>
      <div class="triage">
        <div><small>工单分类</small>
          <strong>{{ result.current_category }}</strong>
          <b v-if="result.recommended_category_id && result.current_category_id !== result.recommended_category_id"> → {{ result.recommended_category_name }}</b>
          <small v-else-if="!result.recommended_category_id"> · 暂无建议</small>
        </div>
        <div><small>优先级</small>
          <strong>{{ priority[result.current_priority] }}</strong>
          <b v-if="result.current_priority !== result.recommended_priority"> → {{ priority[result.recommended_priority] }}</b>
        </div>
        <button class="adopt" v-if="result.proposal && !review" :disabled="busy" @click="review = true; consent = false">采纳建议</button>
        <small v-else-if="!result.proposal && !error">{{ ['CLOSED','RESOLVED'].includes(ticket.status) ? '已办结，仅供参考' : '无待采纳变更' }}</small>
      </div>
      <p>{{ result.priority_reason }}</p>
      <div v-if="review && result.proposal" class="notice approval">
        <strong>{{ ticket.ticket_no }}</strong>
        <span v-if="result.proposal.category_id">分类改为「{{ result.recommended_category_name }}」</span>
        <span v-if="result.proposal.priority">优先级改为「{{ priority[result.proposal.priority] }}」</span>
        <span>确认后写入工单历史和操作审计。</span>
        <div class="actions">
          <button :disabled="saving" @click="review = false">取消</button>
          <button class="primary confirm" :disabled="busy" @click="confirm">{{ saving ? '保存中…' : '确认采纳' }}</button>
        </div>
      </div>
      <div class="columns">
        <div>
          <h4>建议解决方案 <small>{{ result.model_solution ? '模型建议' : '本地建议' }}</small></h4>
          <p class="solution">{{ result.solution }}</p>
          <h4>建议排查步骤</h4>
          <ol><li v-for="(step, i) in result.suggested_steps" :key="i">{{ step }}</li></ol>
          <details v-if="result.knowledge_articles.length" class="knowledge">
            <summary>相关知识库 · {{ result.knowledge_articles.length }} 篇</summary>
            <p v-for="article in result.knowledge_articles" :key="article.id"><strong>{{ article.title }}</strong> · {{ article.summary }}</p>
          </details>
        </div>
        <div>
          <h4>相似历史工单 <span class="tag">{{ result.cases.length }}</span></h4>
          <p class="empty" v-if="!result.cases.length">可见的近期已办结工单中暂无匹配案例。</p>
          <article v-for="item in result.cases" :key="item.id">
            <RouterLink :to="{ name: 'ticket-detail', params: { ticketId: item.id } }" target="_blank" rel="noopener">{{ item.title }} ↗</RouterLink>
            <small>{{ item.number }} · {{ item.status === 'CLOSED' ? '已关闭' : '已解决' }} · {{ item.reason }}</small>
            <details v-if="item.excerpt">
              <summary>查看处理人最后一条评论</summary>
              <p class="excerpt">{{ item.excerpt }}</p>
            </details>
          </article>
        </div>
      </div>
      <div class="reply" v-if="ticket.status !== 'CLOSED'">
        <h4>回复草稿 <small>{{ modified ? '已编辑' : result.model_draft ? '模型生成' : '本地生成' }}</small></h4>
        <textarea v-model="draft" :disabled="busy" aria-label="回复草稿" rows="3" maxlength="5000"></textarea>
        <div class="footer">
          <small v-if="remaining < 0" class="error">合并后超出评论长度 {{ -remaining }} 字，请先精简。</small>
          <small v-else>请核实内容并删除敏感信息。填入后仍需点击「发表评论」。</small>
          <div class="actions">
            <button v-if="modified" :disabled="busy" @click="draft = initialDraft">恢复生成稿</button>
            <button class="primary insert" :disabled="busy || remaining < 0 || !draft.trim()" @click="insert">{{ comment ? '追加到评论' : '填入评论' }} ↓</button>
          </div>
        </div>
      </div>
      <small class="source">{{ result.engine_message }}
        <span v-if="result.usage_receipt"> · {{ result.usage_receipt.total_tokens ?? '未知' }} Token
          <span v-if="result.usage_receipt.record_id"> · 记录 #{{ result.usage_receipt.record_id }}</span>
        </span>
      </small>
    </template>
  </section>
</template>

<style scoped>
.guide{display:grid;gap:14px;padding:22px;border:1px solid #d4e1f8;border-radius:16px;background:linear-gradient(135deg,#f4f8ff,white 50%);color:#203454;line-height:1.6;font-size:14px;overflow-wrap:anywhere;min-width:0;grid-template-columns:minmax(0,1fr)}
header,.heading,.actions,.triage,.footer,.notice{display:flex;align-items:center;flex-wrap:wrap;gap:10px}
header,.footer{justify-content:space-between}
h3,h4,p,ol{margin:0}
h3{font-size:18px}h4{font-size:15px;margin-bottom:8px}
.spark{display:grid;place-items:center;border-radius:11px;background:#3064eb;color:white;width:34px;height:34px;font-size:20px}
.tag{font-size:12px;font-weight:500;background:#e8f0ff;color:#315cb6;padding:3px 8px;border-radius:8px}
button{cursor:pointer;padding:8px 14px;border:1px solid #ccdbf3;border-radius:9px;background:white;color:#294a89;font-weight:600;white-space:nowrap}
button:hover:enabled{border-color:#5081f3}button:disabled{opacity:.55;cursor:not-allowed}
.primary{background:#2d61db;border-color:#2d61db;color:white}
small{font-size:12px;color:#546986;font-weight:400}
.summary{white-space:pre-wrap;max-height:110px;overflow:auto}
.triage{background:#eff5ff;border-radius:10px;padding:12px 16px;gap:14px 32px}
.triage small{margin-right:10px}.triage b,summary,a{color:#2458bb}
.triage>button,.triage>small{margin-left:auto}
.notice{padding:12px 14px;background:#fff8e7;border-radius:10px;color:#80500c}
.notice .actions,.remote{margin-left:auto}
.columns{display:grid;grid-template-columns:1fr 1fr;gap:22px;border-block:1px solid #e6edf7;padding:16px 0}
.columns>div{min-width:0}
.solution{margin-bottom:14px;white-space:pre-wrap}ol{padding-left:22px}li+li{margin-top:6px}li::marker{color:#2d61db;font-weight:600}
article+article,.knowledge{margin-top:12px}article small{display:block}
a{font-weight:600;text-decoration:none}a:hover{text-decoration:underline}
summary{cursor:pointer;font-size:13px;margin-top:5px}
details p,.empty{font-size:13px;color:#526582;margin-top:6px}
.excerpt{white-space:pre-wrap;background:#f5f8fe;padding:10px;border-radius:8px}
textarea{display:block;box-sizing:border-box;width:100%;padding:12px;border-radius:10px;border:1px solid #c9d9f5;font:inherit;color:inherit;resize:vertical;margin-bottom:10px}
textarea:focus{outline:2px solid #88abff}.error{color:#ad3434}
@media(max-width:850px){.columns{grid-template-columns:minmax(0,1fr)}.guide{padding:15px}.triage{align-items:flex-start;flex-direction:column;gap:6px}.triage>button,.triage>small,.notice .actions,.remote{margin-left:0}.reply textarea{min-height:155px}}
</style>
