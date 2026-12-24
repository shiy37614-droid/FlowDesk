<script setup lang="ts">
import { computed, onUnmounted, ref } from 'vue'
import { getCategories, type CategoryRead } from '../api/category'
import { getTicket, updateTicket, type TicketEditFields, type TicketRead } from '../api/ticket'

const props = defineProps<{ ticket: TicketRead; allowPriority: boolean; locked: boolean }>()
const emit = defineEmits<{ updated: [TicketRead]; editingChange: [boolean] }>()
type Fields = Pick<TicketRead, 'title' | 'description' | 'category_id' | 'priority'>
const fieldsOf = (ticket: TicketRead): Fields => ({
  title: ticket.title, description: ticket.description,
  category_id: ticket.category_id, priority: ticket.priority,
})
const original = ref(fieldsOf(props.ticket))
const draft = ref(fieldsOf(props.ticket))
const editing = ref(false)
const saving = ref(false)
const categories = ref<CategoryRead[]>([])
const categoryLoading = ref(false)
const categoryError = ref('')
const error = ref('')
const conflict = ref(false)
const notice = ref('')
let alive = true

const patch = computed(() => {
  const changes: TicketEditFields = {}
  const expected: TicketEditFields = {}
  // 不触碰用户没改的原始字段，避免把其他人的并发修改重新覆盖。
  const baseline = original.value
  const values = draft.value
  if (values.title !== baseline.title && values.title.trim() !== baseline.title) {
    changes.title = values.title.trim()
    expected.title = baseline.title
  }
  if (values.description !== baseline.description && values.description.trim() !== baseline.description) {
    changes.description = values.description.trim()
    expected.description = baseline.description
  }
  if (values.category_id !== baseline.category_id) {
    changes.category_id = values.category_id
    expected.category_id = baseline.category_id
  }
  if (props.allowPriority && values.priority !== baseline.priority) {
    changes.priority = values.priority
    expected.priority = baseline.priority
  }
  return { changes, expected }
})
const dirty = computed(() => Object.keys(patch.value.changes).length > 0)
const valid = computed(() => !!draft.value.title.trim() && [...draft.value.title.trim()].length <= 200 &&
  !!draft.value.description.trim() && Number.isSafeInteger(draft.value.category_id) &&
  draft.value.category_id > 0)

async function loadCategories() {
  if (categoryLoading.value) return
  categoryLoading.value = true
  categoryError.value = ''
  try {
    const { data } = await getCategories()
    if (alive) categories.value = data
  } catch {
    if (alive) categoryError.value = '分类加载失败，可以重试；其他字段仍可编辑。'
  } finally {
    if (alive) categoryLoading.value = false
  }
}

function start() {
  if (props.locked || saving.value) return
  original.value = fieldsOf(props.ticket)
  draft.value = { ...original.value }
  editing.value = true
  error.value = notice.value = ''
  conflict.value = false
  emit('editingChange', true)
  void loadCategories()
}

function cancel() {
  if (saving.value) return
  editing.value = false
  error.value = ''
  conflict.value = false
  emit('editingChange', false)
}

async function submit() {
  if (!editing.value || props.locked || saving.value || !valid.value || !dirty.value || conflict.value) return
  saving.value = true
  error.value = ''
  const id = props.ticket.id
  try {
    const { data } = await updateTicket(id, { ...patch.value.changes, expected: patch.value.expected })
    if (!alive || props.ticket.id !== id) return
    if (data.id !== id) throw Error('返回工单不匹配')
    emit('updated', data)
    editing.value = false
    emit('editingChange', false)
    notice.value = '工单信息已保存，操作历史已更新。'
  } catch (e) {
    if (!alive) return
    const code = (e as { response?: { status?: number } }).response?.status
    conflict.value = code === 409 || code === 403 || code === 404
    if (conflict.value) {
      error.value = '工单内容、状态、分类或权限已变化，草稿尚未保存。请核对最新工单后再编辑。'
    } else if (code === 422) {
      error.value = '提交内容不符合要求，请检查标题、描述和分类。'
    } else {
      error.value = '暂时无法确认保存结果。草稿已保留，可重试或刷新核对。'
    }
  } finally {
    if (alive) saving.value = false
  }
}

async function refresh() {
  if (saving.value) return
  saving.value = true
  error.value = ''
  const id = props.ticket.id
  try {
    const { data } = await getTicket(id)
    if (!alive || data.id !== id) return
    original.value = fieldsOf(data)
    draft.value = { ...original.value }
    conflict.value = false
    emit('updated', data)
    notice.value = '已加载最新工单，请重新填写需要修改的内容。'
    void loadCategories()
  } catch {
    if (alive) error.value = '无法获取最新工单，请取消编辑后返回列表核对。'
  } finally {
    if (alive) saving.value = false
  }
}

onUnmounted(() => {
  alive = false
  if (editing.value) emit('editingChange', false)
})
</script>

<template>
  <section class="edit-panel" aria-label="编辑工单基本信息">
    <div v-if="!editing" class="edit-actions">
      <button type="button" class="edit-button" :disabled="locked" @click="start">编辑工单</button>
      <p v-if="notice" role="status">{{ notice }}</p>
    </div>
    <form v-else class="edit-form" @submit.prevent="submit">
      <h4>编辑基本信息</h4>
      <label>
        工单标题
        <input v-model="draft.title" maxlength="200" required :disabled="saving" />
      </label>
      <label>
        问题描述
        <textarea v-model="draft.description" rows="5" required :disabled="saving" />
      </label>
      <div class="edit-grid">
        <label>
          工单分类
          <select v-model="draft.category_id" :disabled="saving || categoryLoading || !!categoryError">
            <option v-if="!categories.some(c => c.id === draft.category_id)" :value="draft.category_id">
              分类 #{{ draft.category_id }}
            </option>
            <option v-for="c in categories" :key="c.id" :value="c.id">{{ c.name }}</option>
          </select>
        </label>
        <label v-if="allowPriority">
          优先级
          <select v-model="draft.priority" :disabled="saving">
            <option value="LOW">低</option>
            <option value="NORMAL">普通</option>
            <option value="HIGH">高</option>
          </select>
        </label>
        <p v-else class="edit-hint">优先级请使用内部协作区的专用调级操作。</p>
      </div>
      <p v-if="categoryError" role="alert" class="edit-error">
        {{ categoryError }}
        <button type="button" :disabled="saving" @click="loadCategories">重试分类</button>
      </p>
      <p v-if="notice" role="status">{{ notice }}</p>
      <p v-if="error" role="alert" class="edit-error">{{ error }}</p>
      <div class="edit-actions">
        <button type="button" :disabled="saving" @click="cancel">取消编辑</button>
        <button v-if="error" type="button" :disabled="saving" @click="refresh">放弃草稿并刷新</button>
        <button class="edit-primary" type="submit" :disabled="saving || locked || !valid || !dirty || conflict">
          {{ saving ? '保存中…' : '保存修改' }}
        </button>
      </div>
    </form>
  </section>
</template>

<style scoped>
.edit-panel { margin-top: 16px; }
.edit-form { display: grid; gap: 14px; border: 1px solid #dbe4ef; border-radius: 10px;
  padding: 18px; background: #f8fafc; color: #334155; }
.edit-form h4 { margin: 0; font-size: 15px; color: #1e293b; }
.edit-form label { display: grid; gap: 6px; font-size: 13px; font-weight: 600; min-width: 0; }
.edit-form input, .edit-form textarea, .edit-form select {
  display: block; width: 100%; box-sizing: border-box; font: inherit; font-weight: 400;
  padding: 10px 12px; border: 1px solid #cbd5e1; border-radius: 8px; background: white; color: #1e293b;
}
.edit-form textarea { resize: vertical; min-height: 90px; }
.edit-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; align-items: end; }
.edit-actions { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.edit-panel button { border: 1px solid #cbd5e1; background: white; border-radius: 8px;
  padding: 9px 14px; color: #334155; font: inherit; cursor: pointer; }
.edit-panel button:hover:not(:disabled) { border-color: #93c5fd; color: #1d4ed8; }
.edit-panel button.edit-primary { background: #2563eb; color: white; border-color: #2563eb; }
.edit-panel button:disabled { opacity: .55; cursor: not-allowed; }
.edit-panel p { margin: 0; font-size: 13px; line-height: 1.6; }
.edit-hint { color: #64748b; }
.edit-panel .edit-error { color: #b91c1c; }
@media (max-width: 600px) {
  .edit-grid { grid-template-columns: 1fr; }
  .edit-form { padding: 14px; }
}
</style>
