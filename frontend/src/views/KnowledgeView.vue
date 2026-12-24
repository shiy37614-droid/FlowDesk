<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { getCategories, type CategoryRead } from '../api/category'
import {
  createArticle, getArticle, getArticles, updateArticle,
  type ArticleSummary, type ArticleRead, type ArticleStatus, type ArticleWrite
} from '../api/knowledge'
import { useAuthStore } from '../stores/auth'

const route = useRoute()
const auth = useAuthStore()
const isAdmin = computed(() => auth.user?.role_code === 'ADMIN')
const categories = ref<CategoryRead[]>([])
const categoryError = ref('')
const items = ref<ArticleSummary[]>([])
const keyword = ref('')
const appliedKeyword = ref('')
const categoryId = ref(0)
const status = ref<ArticleStatus | ''>('')
const fromTickets = ref(false)
const reviewed = ref(false)
const page = ref(1)
const total = ref(0)
const totalPages = ref(1)
const loading = ref(false)
const error = ref('')
const notice = ref('')
const mode = ref<'list' | 'detail' | 'editor'>('list')
const selected = ref<ArticleRead | null>(null)
const detailLoading = ref(false)
const saving = ref(false)
const editId = ref<number | null>(null)
const blankForm = (): ArticleWrite => ({
  category_id: 0, title: '', summary: '', content: '', status: 'DRAFT'
})
const form = reactive<ArticleWrite>(blankForm())
const original = ref('')
let listSequence = 0
let detailSequence = 0

const labels: Record<ArticleStatus, string> = {
  DRAFT: '草稿', PUBLISHED: '已发布', ARCHIVED: '已归档'
}
const formatDate = (value: string) => {
  const date = new Date(/Z$|[+-]\d\d:\d\d$/.test(value) ? value : value + 'Z')
  return Number.isNaN(date.getTime()) ? value : date.toLocaleDateString('zh-CN')
}
const message = (err: unknown) => err instanceof Error ? err.message : '请求失败，请重试'

async function loadCategories() {
  categoryError.value = ''
  try { categories.value = (await getCategories()).data }
  catch (err) { categoryError.value = message(err) }
}
async function loadList() {
  const sequence = ++listSequence
  loading.value = true
  error.value = ''
  try {
    const { data } = await getArticles({
      page: page.value, page_size: 12,
      keyword: appliedKeyword.value || undefined, category_id: categoryId.value || undefined,
      from_tickets: isAdmin.value && fromTickets.value || undefined,
      status: isAdmin.value && status.value ? status.value : undefined
    })
    if (sequence !== listSequence) return
    items.value = data.items
    total.value = data.total
    totalPages.value = Math.max(1, data.total_pages)
    if (page.value > totalPages.value) {
      page.value = totalPages.value
      await loadList()
    }
  } catch (err) {
    if (sequence !== listSequence) return
    items.value = []
    total.value = 0
    totalPages.value = 1
    error.value = message(err)
  } finally {
    if (sequence === listSequence) loading.value = false
  }
}
function search() {
  appliedKeyword.value = keyword.value.trim()
  page.value = 1
  void loadList()
}
function setCategory(id: number) {
  categoryId.value = id
  search()
}
function resetFilters() {
  keyword.value = ''
  categoryId.value = 0
  status.value = ''
  fromTickets.value = false
  search()
}
function changePage(next: number) {
  if (next < 1 || next > totalPages.value || loading.value) return
  page.value = next
  void loadList()
}
async function openArticle(id: number) {
  const sequence = ++detailSequence
  mode.value = 'detail'
  selected.value = null
  error.value = ''
  notice.value = ''
  detailLoading.value = true
  try {
    const response = await getArticle(id)
    if (sequence === detailSequence) selected.value = response.data
  } catch (err) {
    if (sequence === detailSequence) error.value = message(err)
  } finally {
    if (sequence === detailSequence) detailLoading.value = false
  }
}
function openEditor(article?: ArticleRead) {
  if (!isAdmin.value) return
  editId.value = article?.id ?? null
  reviewed.value = false
  Object.assign(form, article ? {
    category_id: article.category_id, title: article.title,
    summary: article.summary, content: article.content, status: article.status
  } : blankForm())
  original.value = JSON.stringify(form)
  error.value = ''
  notice.value = ''
  mode.value = 'editor'
  if (!categories.value.length) void loadCategories()
}
function goBack() {
  if (saving.value) return
  if (mode.value === 'editor' && JSON.stringify(form) !== original.value &&
      !window.confirm('尚有未保存的修改，确定放弃吗？')) return
  ++detailSequence
  detailLoading.value = false
  error.value = ''
  if (mode.value === 'editor' && editId.value !== null && selected.value) mode.value = 'detail'
  else {
    mode.value = 'list'
    selected.value = null
    void loadList()
  }
}
async function save() {
  if (saving.value || !isAdmin.value) return
  error.value = ''
  const payload = {
    ...form, title: form.title.trim(), summary: form.summary.trim(), content: form.content.trim()
  }
  if (!payload.category_id || !payload.title || !payload.summary || !payload.content) {
    error.value = '请选择分类并填写标题、摘要和正文'
    return
  }
  const source = editId.value !== null ? selected.value?.source : undefined
  if (source && payload.status === 'PUBLISHED' && !reviewed.value) {
    error.value = '请核对来源和正文，并确认已完成审核'
    return
  }
  if (payload.status === 'PUBLISHED' && !window.confirm('发布后，所有登录用户都能阅读此文章。确认保存？')) return
  if (payload.status === 'ARCHIVED' && !window.confirm('归档后，普通用户和 Agent 将无法查看。确认保存？')) return
  saving.value = true
  try {
    const response = editId.value === null
      ? await createArticle(payload)
      : await updateArticle(editId.value, source
        ? { ...payload, revision: source.revision, reviewed: reviewed.value }
        : payload)
    selected.value = response.data
    mode.value = 'detail'
    notice.value = '文章已保存'
    original.value = JSON.stringify(form)
  } catch (err) { error.value = message(err) }
  finally { saving.value = false }
}
function openFromQuery() {
  const id = Number(route.query.article)
  if (Number.isSafeInteger(id) && id > 0) void openArticle(id)
  else {
    fromTickets.value = isAdmin.value && route.query.from === 'tickets'
    mode.value = 'list'
    void loadList()
  }
}

onMounted(() => { void loadCategories(); openFromQuery() })
watch(() => [route.query.article, route.query.from], openFromQuery)
</script>

<template>
  <section class="knowledge-page">
    <template v-if="mode === 'list'">
      <header class="kb-heading">
        <div>
          <h2>知识库</h2>
          <p>查找常见问题、操作指南与解决方案</p>
        </div>
        <button v-if="isAdmin" class="primary-button kb-button" @click="openEditor()">＋ 新建文章</button>
      </header>

      <div class="kb-search-panel">
        <h3>有什么问题需要解决？</h3>
        <form class="kb-search" @submit.prevent="search">
          <input v-model="keyword" aria-label="搜索知识库" maxlength="200" placeholder="搜索标题、摘要或文章内容" />
          <button class="primary-button kb-button" type="submit">搜索</button>
        </form>
        <div class="kb-categories" aria-label="文章分类">
          <button :class="{ active: categoryId === 0 }" :aria-pressed="categoryId === 0" @click="setCategory(0)">全部分类</button>
          <button v-for="category in categories" :key="category.id" :class="{ active: categoryId === category.id }"
            :aria-pressed="categoryId === category.id" @click="setCategory(category.id)">{{ category.name }}</button>
        </div>
        <p v-if="categoryError" class="kb-muted">分类加载失败 <button class="kb-link" @click="loadCategories">重试</button></p>
      </div>

      <div class="kb-results-heading">
        <div><h3>{{ appliedKeyword ? '搜索结果' : '全部文章' }}</h3><span>{{ total }} 篇文章</span></div>
        <div class="kb-actions">
          <label v-if="isAdmin" class="kb-filter">状态
            <select v-model="status" @change="search">
              <option value="">全部状态</option>
              <option value="DRAFT">草稿</option>
              <option value="PUBLISHED">已发布</option>
              <option value="ARCHIVED">已归档</option>
            </select>
          </label>
          <label v-if="isAdmin" class="kb-filter"><input v-model="fromTickets" type="checkbox" @change="search" /> 工单来源</label>
          <button v-if="keyword || categoryId || status || fromTickets" class="kb-link" @click="resetFilters">清除筛选</button>
        </div>
      </div>
      <div v-if="loading" class="kb-state" role="status">正在加载文章…</div>
      <div v-else-if="error" class="kb-state" role="alert">{{ error }} <button class="kb-link" @click="loadList">重试</button></div>
      <div v-else-if="!items.length" class="kb-state">
        <strong>{{ appliedKeyword || categoryId || status ? '未找到匹配文章' : '暂无文章' }}</strong>
        <button v-if="isAdmin && !appliedKeyword && !categoryId && !status" class="primary-button kb-button" @click="openEditor()">创建第一篇文章</button>
        <button v-else-if="appliedKeyword || categoryId || status" class="secondary-button kb-button" @click="resetFilters">查看全部</button>
      </div>
      <div v-else class="kb-grid">
        <button v-for="article in items" :key="article.id" class="kb-article-card" @click="openArticle(article.id)">
          <div class="kb-card-top">
            <span class="kb-category">{{ article.category_name }}</span>
            <span v-if="isAdmin" class="kb-status" :class="article.status.toLowerCase()">{{ labels[article.status] }}</span>
          </div>
          <h3>{{ article.title }}</h3>
          <p>{{ article.summary }}</p>
          <div class="kb-card-footer"><time>更新于 {{ formatDate(article.updated_at) }}</time><span class="kb-read">阅读 →</span></div>
        </button>
      </div>
      <div v-if="!loading && !error && totalPages > 1" class="kb-pagination">
        <button class="secondary-button kb-button" :disabled="page === 1" @click="changePage(page - 1)">上一页</button>
        <span>第 {{ page }} / {{ totalPages }} 页</span>
        <button class="secondary-button kb-button" :disabled="page === totalPages" @click="changePage(page + 1)">下一页</button>
      </div>
    </template>

    <template v-else>
      <button class="kb-link kb-back" :disabled="saving" @click="goBack">← {{ mode === 'editor' && editId !== null ? '返回文章' : '返回知识库' }}</button>
      <div v-if="notice" class="success-banner kb-notice" role="status">{{ notice }}</div>
      <div v-if="error" class="error-banner kb-notice" role="alert">{{ error }}</div>

      <template v-if="mode === 'detail'">
        <div v-if="detailLoading" class="kb-state" role="status">正在加载文章…</div>
        <article v-else-if="selected" class="kb-detail">
          <div class="kb-detail-top">
            <div class="kb-actions"><span class="kb-category">{{ selected.category_name }}</span>
              <span v-if="isAdmin" class="kb-status" :class="selected.status.toLowerCase()">{{ labels[selected.status] }}</span></div>
            <button v-if="isAdmin" class="secondary-button kb-button" @click="openEditor(selected)">编辑文章</button>
          </div>
          <h2>{{ selected.title }}</h2>
          <p class="kb-muted">更新于 {{ formatDate(selected.updated_at) }}</p>
          <p v-if="isAdmin && selected.source" class="kb-muted">
            来源工单 <RouterLink :to="{ name: 'ticket-detail', params: { ticketId: selected.source.ticket_id } }">#{{ selected.source.ticket_id }}</RouterLink>
            · 审核版本 {{ selected.source.revision }}
          </p>
          <p class="kb-summary">{{ selected.summary }}</p>
          <div class="kb-body">{{ selected.content }}</div>
        </article>
      </template>
      <section v-else class="kb-detail">
        <h2>{{ editId === null ? '新建文章' : '编辑文章' }}</h2>
        <form class="kb-editor" @submit.prevent="save">
          <fieldset :disabled="saving">
            <label>标题<input v-model="form.title" required maxlength="200" placeholder="文章标题" /></label>
            <div class="kb-form-grid">
              <label>分类<select v-model="form.category_id" required>
                <option :value="0" disabled>请选择分类</option>
                <option v-for="category in categories" :key="category.id" :value="category.id">{{ category.name }}</option>
              </select></label>
              <label>文章状态<select v-model="form.status">
                <option value="DRAFT">草稿</option><option value="PUBLISHED">已发布</option><option value="ARCHIVED">已归档</option>
              </select></label>
            </div>
            <p v-if="categoryError" class="error-banner kb-notice">{{ categoryError }} <button type="button" class="kb-link" @click="loadCategories">重试</button></p>
            <label>摘要 <span class="kb-counter">{{ form.summary.length }}/300</span>
              <textarea v-model="form.summary" required rows="3" maxlength="300" placeholder="简要描述文章解决的问题"></textarea>
            </label>
            <label>正文 <span class="kb-counter">{{ form.content.length }}/12000</span>
              <textarea v-model="form.content" required rows="13" maxlength="12000" placeholder="填写适用场景、排查步骤和解决方法"></textarea>
            </label>
            <label v-if="editId !== null && selected?.source && form.status === 'PUBLISHED'" class="kb-review">
              <span><input v-model="reviewed" type="checkbox" /> 我已核对来源工单并审核正文，可以公开发布。</span>
            </label>
            <div class="kb-editor-actions">
              <button type="button" class="secondary-button kb-button" @click="goBack">取消</button>
              <button type="submit" class="primary-button kb-button">{{ saving ? '保存中…' : '保存文章' }}</button>
            </div>
          </fieldset>
        </form>
      </section>
    </template>
  </section>
</template>

<style scoped>
.knowledge-page{display:flex;flex-direction:column;gap:22px;color:var(--fd-ink,#17243b)}
.kb-heading,.kb-results-heading,.kb-detail-top,.kb-card-top,.kb-card-footer,.kb-actions{display:flex;align-items:center;justify-content:space-between;gap:12px}
.kb-heading h2,.kb-detail h2{font-size:25px;line-height:1.35;margin:0;color:#17243b;overflow-wrap:anywhere}.kb-heading p{margin:7px 0 0;font-size:13px;color:#73849c}
.kb-button{padding:10px 17px;min-height:40px;cursor:pointer;font-size:12px;white-space:nowrap}
.kb-search-panel{border:1px solid #dce6f5;background:linear-gradient(115deg,#fff,#eff5ff);border-radius:17px;padding:26px 28px}.kb-search-panel h3{margin:0 0 16px;font-size:19px;color:#213752}
.kb-search{display:flex;gap:10px;max-width:780px}.kb-search input{min-width:0;flex:1;min-height:46px;padding:12px 15px;font-size:14px}
.kb-categories{display:flex;gap:8px;flex-wrap:wrap;margin-top:18px}.kb-categories button{border:1px solid #dae4f3;background:#fff;color:#587096;border-radius:9px;padding:8px 12px;font-size:12px;cursor:pointer}.kb-categories button.active{border-color:#a7c3ff;background:#e9f1ff;color:#285fd1;font-weight:700}.kb-categories button:hover{border-color:#8eb1f7}
.kb-results-heading h3{margin:0 0 4px;font-size:16px}.kb-results-heading span{font-size:12px;color:#8795aa}.kb-filter{display:flex;align-items:center;gap:8px;font-size:12px;color:#586c8a}.kb-filter select{padding:7px 10px}
.kb-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:16px}.kb-article-card{display:flex;flex-direction:column;gap:12px;text-align:left;background:#fff;border:1px solid #e1e8f3;border-radius:15px;padding:20px;min-height:200px;cursor:pointer;box-shadow:0 3px 12px #1b365409;transition:border-color .15s,box-shadow .15s}.kb-article-card:hover,.kb-article-card:focus-visible{border-color:#8fb4f8;box-shadow:0 5px 18px #2a60a915}.kb-article-card h3{margin:0;color:#203653;font-size:16px;line-height:1.5;overflow-wrap:anywhere;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}.kb-article-card p{margin:0;color:#6e819b;font-size:13px;line-height:1.65;overflow-wrap:anywhere;display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden}
.kb-category,.kb-status{font-size:11px;font-weight:650;padding:5px 9px;border-radius:7px;background:#eef4ff;color:#3265c6;overflow-wrap:anywhere}.kb-status.draft{background:#fff4e2;color:#966515}.kb-status.published{background:#e7f7ee;color:#168456}.kb-status.archived{background:#edf0f5;color:#64748b}.kb-card-footer{margin-top:auto;padding-top:13px;border-top:1px solid #edf1f6;font-size:11px;color:#8c9ab0}.kb-read{color:#3268d5;font-weight:650;white-space:nowrap}
.kb-state{display:flex;align-items:center;justify-content:center;flex-wrap:wrap;gap:12px;background:#fff;border:1px solid #e2e9f3;border-radius:14px;min-height:150px;padding:24px;color:#7789a1}.kb-state strong{font-size:14px;color:#526783}.kb-pagination{display:flex;justify-content:flex-end;align-items:center;gap:12px;color:#6d7f97;font-size:12px}
.kb-link{border:none;background:transparent;color:#3268d5;cursor:pointer;padding:5px 0;font-weight:650;font-size:12px}.kb-back{align-self:flex-start}.kb-notice{padding:12px 15px;font-size:13px;margin:0}
.kb-detail{padding:30px 36px;background:#fff;border:1px solid #e1e8f3;border-radius:16px;box-shadow:0 3px 14px #253a5a08}.kb-detail-top{margin-bottom:20px}.kb-muted{font-size:12px;color:#8493a7}.kb-summary{font-size:15px;color:#536982;line-height:1.8;padding:17px 20px;background:#f4f7fc;border-left:3px solid #6692ee;border-radius:4px 10px 10px 4px;white-space:pre-wrap;overflow-wrap:anywhere}.kb-body{font-size:15px;color:#33465f;line-height:1.95;white-space:pre-wrap;overflow-wrap:anywhere;padding:12px 0 20px}
.kb-editor fieldset{display:flex;flex-direction:column;gap:18px;border:0;margin:22px 0 0;padding:0;min-width:0}.kb-editor label{display:flex;flex-direction:column;gap:8px;font-size:13px;font-weight:650;color:#384e6c;position:relative}.kb-editor input,.kb-editor textarea,.kb-editor select{width:100%;padding:11px 12px;font-size:14px;font-weight:400}.kb-editor textarea{resize:vertical;line-height:1.7}.kb-form-grid{display:grid;grid-template-columns:1fr 1fr;gap:15px}.kb-counter{position:absolute;right:0;top:0;color:#9ba9ba;font-size:11px;font-weight:400}.kb-editor-actions{display:flex;justify-content:flex-end;gap:10px}
.kb-review input[type=checkbox]{width:auto;margin-right:5px}.kb-actions{flex-wrap:wrap}
@media(max-width:1200px){.kb-grid{grid-template-columns:repeat(2,minmax(0,1fr))}}@media(max-width:760px){.kb-heading,.kb-results-heading{align-items:flex-start;flex-wrap:wrap}.kb-grid,.kb-form-grid{grid-template-columns:1fr}.kb-detail,.kb-search-panel{padding:20px}.kb-actions{flex-wrap:wrap}.kb-search input{font-size:13px}}
</style>
