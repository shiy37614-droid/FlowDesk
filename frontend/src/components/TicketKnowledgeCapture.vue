<script setup lang="ts">
import { ref } from 'vue'
import { previewCapture, submitCapture, type CaptureDraft, type CaptureSource } from '../api/knowledge'

const props = defineProps<{ ticketId: number; canReview: boolean }>()
const draft = ref<CaptureDraft | null>(null)
const saved = ref<CaptureSource | null>(null)
const confirmed = ref(false)
const consent = ref(false)
const action = ref<'preview' | 'remote' | 'submit' | null>(null)
const error = ref('')

const engineLabels = {
  LOCAL_RULES: '本地草稿', REMOTE_AI: '模型草稿', LOCAL_FALLBACK: '远程生成未完成，已使用本地草稿',
}

async function preview(remote = false) {
  if (action.value || (remote && (!draft.value || !consent.value))) return
  action.value = remote ? 'remote' : 'preview'
  error.value = ''
  try {
    const { data } = await previewCapture(props.ticketId, remote ? draft.value?.stamp : undefined)
    draft.value = 'existing' in data ? null : data
    saved.value = 'existing' in data ? data.existing : null
    confirmed.value = false
    consent.value = false
  } catch (err) {
    error.value = err instanceof Error ? err.message : '草稿生成失败，请重试'
  } finally {
    action.value = null
  }
}

async function submit() {
  if (!draft.value || !confirmed.value || action.value) return
  action.value = 'submit'
  error.value = ''
  try {
    const { data } = await submitCapture(props.ticketId, {
      stamp: draft.value.stamp, article: draft.value.article, checked: confirmed.value,
    })
    saved.value = data
    draft.value = null
  } catch (err) {
    error.value = err instanceof Error ? err.message : '草稿提交失败，请重试'
  } finally {
    action.value = null
  }
}
</script>

<template>
  <section class="capture-card" aria-labelledby="capture-heading">
    <header>
      <h3 id="capture-heading">知识沉淀</h3>
      <button v-if="!saved" class="capture-button" type="button" :disabled="!!action"
        @click="preview()">{{ action === 'preview' ? '生成中…' : draft ? '重新生成本地草稿' : '生成知识草稿' }}</button>
    </header>
    <p v-if="error" class="capture-error" role="alert">{{ error }}</p>
    <p v-if="saved" role="status">
      此工单已提交知识草稿。
      <RouterLink v-if="canReview" :to="{ name: 'knowledge', query: { article: String(saved.article_id) } }">
        前往知识库审核
      </RouterLink>
    </p>
    <template v-if="draft">
      <p role="status">{{ engineLabels[draft.stamp.engine] }}</p>
      <details>
        <summary>核对已脱敏的工单来源</summary>
        <strong>{{ draft.source.title }}</strong>
        <p class="source-text">{{ draft.source.description }}</p>
        <p v-for="(note, index) in draft.source.notes" :key="index" class="source-text">{{ note }}</p>
        <div v-if="draft.stamp.engine === 'LOCAL_RULES'" class="capture-actions">
          <label class="capture-check"><input v-model="consent" type="checkbox" :disabled="!!action" />
            我已核对并同意将上方脱敏内容发送给远程模型，调用可能产生费用。
          </label>
          <button type="button" class="capture-button" :disabled="!consent || !!action" @click="preview(true)">
            {{ action === 'remote' ? '生成中…' : '用模型整理' }}
          </button>
        </div>
      </details>
      <p v-if="draft.matches.length" class="related-articles">核查同分类已发布文章
        <RouterLink v-for="match in draft.matches" :key="match.id"
          :to="{ name: 'knowledge', query: { article: String(match.id) } }" target="_blank" rel="noopener">
          {{ match.title }}
        </RouterLink>
      </p>
      <form class="capture-form" @submit.prevent="submit">
        <fieldset :disabled="!!action">
          <label>标题<input v-model="draft.article.title" required maxlength="200" /></label>
          <label>摘要<textarea v-model="draft.article.summary" required maxlength="300" rows="2"></textarea></label>
          <label>正文<textarea v-model="draft.article.content" required maxlength="12000" rows="10"></textarea></label>
          <label class="capture-check"><input v-model="confirmed" type="checkbox" />
            我已核查草稿中的工单信息和敏感内容，同意交由管理员审核。
          </label>
          <button type="submit" class="capture-button primary" :disabled="!confirmed || !!action">
            {{ action === 'submit' ? '提交中…' : '提交审核' }}
          </button>
        </fieldset>
      </form>
    </template>
  </section>
</template>

<style scoped>
.capture-card{border:1px solid #e1e8f3;background:#fff;border-radius:16px;padding:20px;display:grid;gap:12px;color:#263c58}
.capture-card header,.capture-actions{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}
.capture-card h3,.capture-card p{margin:0}.capture-card h3{font-size:17px}.capture-card p,.capture-card label{font-size:14px}
.capture-card a{color:#285fc5}.capture-card details{background:#f4f7fc;border-radius:10px;padding:12px;overflow-wrap:anywhere}
.capture-card details p,.capture-card details strong,.capture-actions{margin:10px 0 0}.capture-card summary{cursor:pointer;font-weight:600}
.source-text{white-space:pre-wrap}.related-articles a{margin-left:10px}
.capture-form fieldset{border:0;padding:0;margin:0;display:grid;gap:12px;min-width:0}
.capture-form label{display:grid;gap:6px}.capture-form input:not([type=checkbox]),.capture-form textarea{width:100%;padding:9px;border:1px solid #cfdced;border-radius:8px;font:inherit}
.capture-form textarea{resize:vertical}.capture-card label.capture-check{display:flex;align-items:flex-start;gap:8px}
.capture-button{justify-self:start;border:1px solid #cfdced;border-radius:9px;background:#fff;padding:8px 12px;min-height:40px;color:#285fc5;font:inherit;cursor:pointer}
.capture-button.primary{background:#2864ed;border-color:#2864ed;color:white}.capture-button:disabled{cursor:default;opacity:.55}
.capture-card .capture-error{color:#a93333}
</style>
