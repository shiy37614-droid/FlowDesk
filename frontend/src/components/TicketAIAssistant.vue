<script setup lang="ts">
import { ref, watch } from 'vue'
import { assistTicket, type TicketAssistResponse } from '../api/aiAssistant'
import type { TicketPriority } from '../api/ticket'

const props = withDefaults(defineProps<{ title: string; description: string; currentCategoryId?: number; allowApply?: boolean }>(), { allowApply: true })
const emit = defineEmits<{
  apply: [value: { categoryId: number | null; priority: TicketPriority }]
}>()

const loading = ref(false)
const error = ref('')
const result = ref<TicketAssistResponse | null>(null)
const applied = ref(false)
let requestSequence = 0

watch(() => [props.title, props.description], () => {
  requestSequence++
  result.value = null
  error.value = ''
  applied.value = false
})

const priorityLabels: Record<TicketPriority, string> = {
  LOW: '低优先级', NORMAL: '普通', HIGH: '高优先级'
}

const engineLabels: Record<TicketAssistResponse['engine'], string> = {
  LOCAL_RULES: '本地规则分析',
  REMOTE_AI: 'AI 模型分析',
  LOCAL_FALLBACK: '本地规则兜底'
}

async function analyse() {
  if (loading.value || !props.title.trim() || !props.description.trim()) return
  const sequence = ++requestSequence
  loading.value = true
  error.value = ''
  result.value = null
  applied.value = false
  try {
    const response = await assistTicket({
      title: props.title.trim(),
      description: props.description.trim(),
      current_category_id: props.currentCategoryId || undefined
    })
    if (sequence === requestSequence) result.value = response.data
  } catch (err) {
    if (sequence === requestSequence) {
      error.value = err instanceof Error ? err.message : '智能分析失败，请稍后重试'
    }
  } finally {
    loading.value = false
  }
}

function applySuggestion() {
  if (!result.value) return
  emit('apply', {
    categoryId: result.value.recommended_category_id,
    priority: result.value.recommended_priority
  })
  applied.value = true
}
</script>

<template>
  <section class="ai-assistant" aria-label="AI 智能工单助手">
    <div class="ai-heading">
      <div class="ai-title-wrap">
        <span class="ai-mark" aria-hidden="true">✦</span>
        <div>
          <h3>AI 智能工单助手</h3>
          <p>分析问题描述，推荐分类、优先级和排查方向。</p>
        </div>
      </div>
      <button
        type="button"
        class="ai-run-button"
        :disabled="loading || !title.trim() || !description.trim()"
        @click="analyse"
      >
        {{ loading ? '分析中…' : result ? '重新分析' : '开始分析' }}
      </button>
    </div>

    <p class="ai-privacy">默认使用本地规则分析；启用远程 AI 后，工单标题、描述及分类信息会发送到配置的模型服务，每次分析都可能产生费用。请勿填写密码、令牌等敏感信息。</p>

    <p v-if="error" class="ai-error" role="alert">{{ error }}</p>
    <div v-else-if="loading" class="ai-loading" role="status">
      <span class="ai-spinner" aria-hidden="true"></span>
      正在分析工单内容，请稍候…
    </div>

    <div v-else-if="result" class="ai-result">
      <div class="ai-result-top">
        <span class="engine-label">{{ engineLabels[result.engine] }}</span>
        <span class="confidence-label" v-if="result.recommended_category_name">分类参考置信度 {{ result.category_confidence }}%</span>
      </div>

      <p v-if="result.usage_receipt" class="usage-receipt" role="status">
        远程调用已记录<span v-if="result.usage_receipt.record_id"> #{{ result.usage_receipt.record_id }}</span>
        · {{ result.usage_receipt.total_tokens == null ? '服务商未返回用量' : result.usage_receipt.total_tokens.toLocaleString('zh-CN') + ' Token' }}
      </p>
      <p v-else-if="result.engine === 'LOCAL_RULES'" class="usage-receipt">本次仅使用本地规则，未调用远程模型。</p>
      <div class="recommendation-grid">
        <div class="recommendation-item">
          <span>推荐分类</span>
          <strong>{{ result.recommended_category_name || '暂无法判断' }}</strong>
        </div>
        <div class="recommendation-item">
          <span>推荐优先级</span>
          <strong :class="`priority-${result.recommended_priority.toLowerCase()}`">{{ priorityLabels[result.recommended_priority] }}</strong>
        </div>
      </div>

      <p class="ai-reason">{{ result.priority_reason }}</p>
      <div v-if="result.keywords.length" class="ai-keywords">
        <span v-for="keyword in result.keywords" :key="keyword">{{ keyword }}</span>
      </div>

      <div class="ai-detail-grid">
        <div>
          <h4>建议排查步骤</h4>
          <ol>
            <li v-for="(step, index) in result.suggested_steps" :key="`${index}-${step}`">{{ step }}</li>
          </ol>
        </div>
        <div>
          <h4>相关知识库文章</h4>
          <ul v-if="result.knowledge_articles.length" class="article-list">
            <li v-for="article in result.knowledge_articles" :key="article.id">
              <strong>{{ article.title }}</strong>
              <span>{{ article.category_name }} · {{ article.summary }}</span>
            </li>
          </ul>
          <p v-else class="ai-empty">暂未找到匹配的已发布文章。</p>
        </div>
      </div>

      <div class="ai-result-footer">
        <p>{{ result.engine_message }} 推荐结果仅供参考，请确认后再采纳。</p>
        <button v-if="allowApply" type="button" class="apply-button" @click="applySuggestion">{{ applied ? '已采纳建议' : '采纳分类与优先级' }}</button>
      </div>
    </div>
  </section>
</template>

<style scoped>
.usage-receipt{margin:8px 0 0;color:#36537d;font-size:12px;font-variant-numeric:tabular-nums}
.ai-assistant{padding:18px 20px;border:1px solid #cfe0fb;border-radius:13px;background:linear-gradient(145deg,#f7faff 0%,#fff 78%);display:flex;flex-direction:column;gap:13px}.ai-heading,.ai-title-wrap,.ai-result-top,.ai-result-footer{display:flex;align-items:center;justify-content:space-between;gap:14px}.ai-title-wrap{justify-content:flex-start}.ai-mark{width:36px;height:36px;display:grid;place-items:center;flex:0 0 36px;border-radius:11px;background:#e8f0ff;color:#2865df;font-size:20px}.ai-heading h3{margin:0;color:#17345e;font-size:14px}.ai-heading p{margin:5px 0 0;color:#7b91b0;font-size:12px}.ai-run-button,.apply-button{border:0;border-radius:8px;padding:10px 15px;background:#2864e5;color:#fff;font-size:12px;font-weight:700;cursor:pointer;white-space:nowrap}.ai-run-button:disabled{opacity:.45;cursor:not-allowed}.ai-privacy,.ai-result-footer p{margin:0;color:#7c90aa;font-size:11px;line-height:1.65}.ai-loading{display:flex;align-items:center;gap:9px;color:#57749b;font-size:12px;padding:12px 0}.ai-spinner{width:15px;height:15px;border:2px solid #d7e4f8;border-top-color:#3475ed;border-radius:50%;animation:ai-spin .8s linear infinite}@keyframes ai-spin{to{transform:rotate(360deg)}}.ai-error{margin:0;padding:10px 12px;border-radius:8px;background:#fff1f1;color:#c33b46;font-size:12px}.ai-result{padding-top:13px;border-top:1px solid #e1eafa;display:flex;flex-direction:column;gap:12px}.engine-label{padding:4px 8px;border-radius:999px;background:#eaf2ff;color:#3569c2;font-size:10px;font-weight:700}.confidence-label{color:#8294ad;font-size:10px}.recommendation-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}.recommendation-item{padding:12px 14px;border:1px solid #e4ebf5;border-radius:9px;background:#fff;display:flex;flex-direction:column;gap:6px}.recommendation-item span{color:#8294ad;font-size:11px}.recommendation-item strong{color:#203c63;font-size:14px}.recommendation-item .priority-high{color:#dc4a52}.recommendation-item .priority-normal{color:#bd7b18}.recommendation-item .priority-low{color:#16865c}.ai-reason{margin:0;color:#5f7594;font-size:11px;line-height:1.7}.ai-keywords{display:flex;flex-wrap:wrap;gap:6px}.ai-keywords span{padding:4px 8px;border-radius:999px;background:#edf3fb;color:#587292;font-size:10px}.ai-detail-grid{display:grid;grid-template-columns:1fr 1fr;gap:16px}.ai-detail-grid h4{margin:0 0 8px;color:#284568;font-size:12px}.ai-detail-grid ol{margin:0;padding-left:19px;color:#617895;font-size:11px;line-height:1.8}.article-list{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:8px}.article-list li{display:flex;flex-direction:column;gap:4px;padding:8px 10px;border:1px solid #e6edf7;border-radius:8px;background:#fff}.article-list strong{color:#315fa9;font-size:11px}.article-list span,.ai-empty{margin:0;color:#7d91ab;font-size:10px;line-height:1.6}.ai-result-footer{align-items:flex-end}.ai-result-footer p{max-width:70%}.apply-button{background:#173c73}.apply-button:hover,.ai-run-button:not(:disabled):hover{filter:brightness(.95)}@media(max-width:680px){.ai-heading,.ai-result-footer{align-items:stretch;flex-direction:column}.ai-run-button,.apply-button{width:100%}.recommendation-grid,.ai-detail-grid{grid-template-columns:1fr}.ai-result-footer p{max-width:none}}
</style>
