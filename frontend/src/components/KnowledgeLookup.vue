<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { getArticle, getArticles, type ArticleRead, type ArticleSummary } from '../api/knowledge'

const props = defineProps<{ title: string; categoryId: number }>()
const keyword = computed(() => props.title.trim().slice(0, 200))
const loading = ref(false)
const detailLoading = ref(false)
const searched = ref(false)
const error = ref('')
const rows = ref<ArticleSummary[]>([])
const article = ref<ArticleRead | null>(null)
let sequence = 0
let detailSequence = 0

watch(() => [props.title, props.categoryId], () => {
  sequence++
  detailSequence++
  loading.value = false
  detailLoading.value = false
  searched.value = false
  rows.value = []
  article.value = null
  error.value = ''
})

async function search(byCategory = false) {
  if (loading.value) return
  const current = ++sequence
  detailSequence++
  error.value = ''
  rows.value = []
  article.value = null
  detailLoading.value = false
  searched.value = true
  loading.value = true
  try {
    const response = await getArticles({
      keyword: byCategory ? undefined : keyword.value || undefined,
      category_id: props.categoryId || undefined,
      status: 'PUBLISHED',
      page_size: 5
    })
    if (current === sequence) rows.value = response.data.items
  } catch (err) {
    if (current === sequence) error.value = err instanceof Error ? err.message : '知识库搜索失败'
  } finally { if (current === sequence) loading.value = false }
}
async function read(id: number) {
  if (article.value?.id === id) {
    detailSequence++
    article.value = null
    detailLoading.value = false
    return
  }
  const current = ++detailSequence
  article.value = null
  error.value = ''
  detailLoading.value = true
  try {
    const response = await getArticle(id)
    if (current === detailSequence) article.value = response.data
  } catch (err) {
    if (current === detailSequence) error.value = err instanceof Error ? err.message : '文章加载失败'
  } finally { if (current === detailSequence) detailLoading.value = false }
}
</script>

<template>
  <aside class="knowledge-lookup" aria-label="查找常见解决方案">
    <div class="lookup-heading">
      <div><strong>知识库</strong><p>查找解决方案，无需离开当前工单。</p></div>
      <button type="button" class="secondary-button lookup-button" :disabled="loading" @click="search()">
        {{ loading ? '查找中…' : '查找相关方案' }}
      </button>
    </div>
    <p v-if="error" class="lookup-state" role="alert">{{ error }}</p>
    <p v-if="searched && !loading && !error && !rows.length" class="lookup-state">
      暂无匹配文章。
      <button v-if="keyword" type="button" class="lookup-link" @click="search(true)">查看更多文章</button>
    </p>
    <ul v-if="rows.length" class="lookup-list">
      <li v-for="row in rows" :key="row.id">
        <button type="button" class="lookup-result" @click="read(row.id)">
          <strong>{{ row.title }}</strong><span>{{ row.category_name }} · {{ article?.id === row.id ? '收起' : '查看' }}</span>
        </button>
        <p v-if="article?.id === row.id" class="lookup-body">{{ article.content }}</p>
      </li>
    </ul>
    <p v-if="detailLoading" class="lookup-state" role="status">正在加载文章…</p>
  </aside>
</template>

<style scoped>
.knowledge-lookup{border:1px solid #dbe7fa;background:#f5f9ff;border-radius:12px;padding:16px 18px}.lookup-heading{display:flex;justify-content:space-between;align-items:center;gap:12px}.lookup-heading strong{font-size:13px;color:#315481}.lookup-heading p{margin:5px 0 0;font-size:12px;color:#768ca8}.lookup-button{font-size:12px;padding:9px 12px;white-space:nowrap;cursor:pointer}.lookup-state{color:#6b819e;font-size:12px;margin:12px 0 0}.lookup-list{list-style:none;margin:12px 0 0;padding:0}.lookup-list li{border-top:1px solid #dce7f6}.lookup-result{display:flex;justify-content:space-between;align-items:center;gap:12px;width:100%;border:0;background:transparent;padding:12px 0;color:#315fb0;text-align:left;cursor:pointer;font-size:12px}.lookup-result strong{overflow-wrap:anywhere}.lookup-result span{color:#8b9bb1;white-space:nowrap}.lookup-body{margin:0 0 12px;padding:12px 14px;border:1px solid #dfe8f6;border-radius:9px;background:#fff;color:#3b516e;white-space:pre-wrap;overflow-wrap:anywhere;line-height:1.85;font-size:13px;max-height:350px;overflow:auto}.lookup-link{background:none;border:none;color:#3166c9;font-size:12px;cursor:pointer}@media(max-width:600px){.lookup-heading,.lookup-result{align-items:flex-start;flex-direction:column}}
</style>
