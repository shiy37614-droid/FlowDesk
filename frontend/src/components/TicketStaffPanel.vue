<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import type { TicketPriority, TicketRead } from '../api/ticket'
import { addStaffNote, changePriority, staffNotes, type StaffNote } from '../api/ticketStaff'

const props = defineProps<{ ticket: TicketRead; admin: boolean; locked: boolean }>()
const emit = defineEmits<{ updated: [ticket: TicketRead]; saving: [value: boolean] }>()
const levels = { LOW: '低', NORMAL: '普通', HIGH: '高' }
const active = computed(() => ['OPEN', 'ASSIGNED', 'IN_PROGRESS'].includes(props.ticket.status))
const notes = ref<StaffNote[]>([])
const before = ref<number | null>(null)
const loading = ref(false)
const saving = ref(false)
const denied = ref(false)
const conflict = ref(false)
const mode = ref<'note' | 'priority' | null>(null)
const draft = ref('')
const reason = ref('')
const target = ref<TicketPriority | ''>('')
const error = ref('')
const readError = ref('')
const notice = ref('')
const busy = computed(() => props.locked || saving.value || conflict.value || denied.value)
const valid = computed(() => mode.value === 'priority'
  ? props.admin && target.value && target.value !== props.ticket.priority && reason.value.trim()
  : mode.value === 'note' && draft.value.trim())
let disposed = false
let version = 0

function failure(e: unknown, reading: boolean) {
  const res = (e as { response?: { status?: number; data?: { detail?: unknown } } }).response
  if (res?.status === 403 || res?.status === 404 || res?.status === 401) {
    denied.value = true
    version++
    notes.value = []
    draft.value = reason.value = ''
    mode.value = null
    return '已无权查看内部协作记录，请返回工单列表。'
  }
  if (res?.status === 409) {
    conflict.value = true
    return '工单已变化，本次未保存。请保留草稿并刷新详情后重新核对。'
  }
  return typeof res?.data?.detail === 'string' ? res.data.detail :
    reading ? '内部记录读取失败，请重新加载。' : '无法确认提交结果，请刷新内部记录后核对。'
}

async function load(older = false) {
  const seq = ++version
  readError.value = ''
  loading.value = true
  try {
    const { data } = await staffNotes(props.ticket.id, older ? before.value : null)
    if (seq !== version) return
    notes.value = older ? [...notes.value, ...data.items] : data.items
    before.value = data.next_before
  } catch (e) {
    if (seq === version) readError.value = failure(e, true)
  } finally {
    if (seq === version || denied.value) loading.value = false
  }
}

function cancel() {
  if (mode.value === 'note') draft.value = ''
  else reason.value = target.value = ''
  mode.value = null
  error.value = notice.value = ''
}
function edit(next: 'note' | 'priority') {
  error.value = notice.value = ''
  mode.value = next
}

async function submit() {
  if (busy.value || !valid.value || !active.value) return
  const t = props.ticket
  const context = { expected_status: t.status, expected_assignee_id: t.assignee_id }
  const priority = mode.value === 'priority' ? target.value : ''
  saving.value = true
  emit('saving', true)
  error.value = notice.value = ''
  try {
    const { data } = priority
      ? await changePriority(t.id, { ...context, expected_priority: t.priority, priority, reason: reason.value.trim() })
      : await addStaffNote(t.id, { ...context, content: draft.value.trim() })
    if (disposed || t.id !== data.id || denied.value) return
    cancel()
    if (priority) emit('updated', data)
    notice.value = priority ? '优先级已更新，原因已保存到内部记录。' : '内部备注已保存。'
    await load()
  } catch (e) {
    if (!disposed) error.value = failure(e, false)
  } finally {
    saving.value = false
    if (!disposed) emit('saving', false)
  }
}

watch(() => [props.ticket.status, props.ticket.assignee_id, props.ticket.priority] as const, (now, old) => {
  if (now.every((v, i) => v === old[i])) return
  if (saving.value || denied.value) return
  if (mode.value) {
    mode.value = null
    target.value = ''
    notice.value = '工单信息已更新。重新打开编辑区可核对原草稿。'
  }
  conflict.value = false
  error.value = ''
  void load()
})
onMounted(() => load())
onUnmounted(() => {
  disposed = true
  version++
  if (saving.value) emit('saving', false)
})
</script>

<template>
  <section class="staff-panel" aria-label="内部协作">
    <div class="heading">
      <div>
        <h3>内部协作 <span>仅管理员和当前负责人可见</span></h3>
        <p>转派后新负责人可以查看以往的备注。内部备注不计入首次响应。</p>
      </div>
      <button v-if="!denied" class="refresh-notes" :disabled="loading || saving" type="button" @click="load()">刷新记录</button>
    </div>
    <template v-if="!denied">
      <div v-if="active" class="actions">
        <button type="button" class="new-note" :aria-pressed="mode === 'note'" :disabled="busy" @click="edit('note')">写内部备注</button>
        <button v-if="admin" type="button" class="edit-priority" :aria-pressed="mode === 'priority'" :disabled="busy" @click="edit('priority')">调整优先级</button>
      </div>
      <p v-else>工单已解决或已关闭，内部记录只读。</p>
      <form v-if="mode && active" @submit.prevent="submit">
        <template v-if="mode === 'priority'">
          <label for="staff-level">当前优先级为「{{ levels[ticket.priority] }}」</label>
          <select id="staff-level" v-model="target" :disabled="busy" required>
            <option value="" disabled>选择新优先级</option>
            <option v-for="(label, code) in levels" :key="code" :value="code" :disabled="code === ticket.priority">{{ label }}</option>
          </select>
          <p>用户能看到等级变化。SLA 按新等级和原创建时间计算，可能立即超时。</p>
          <label for="staff-reason">调整原因（仅内部可见）</label>
          <textarea id="staff-reason" v-model="reason" rows="3" maxlength="300" :disabled="saving" required />
        </template>
        <template v-else>
          <label for="staff-text">内部备注（不会发送给工单创建人）</label>
          <textarea id="staff-text" v-model="draft" rows="3" maxlength="2000" :disabled="saving" required placeholder="记录排查进展、交接事项或需要协助的内容" />
        </template>
        <div class="actions">
          <span>{{ mode === 'note' ? draft.length + '/2000' : reason.length + '/300' }}</span>
          <button type="button" :disabled="saving" @click="cancel">取消</button>
          <button type="submit" class="staff-submit" :disabled="busy || !valid">
            {{ saving ? '提交中…' : mode === 'note' ? '保存内部备注' : target ? '确认调整为「' + levels[target] + '」' : '确认调整' }}
          </button>
        </div>
      </form>
      <p v-if="notice" role="status">{{ notice }}</p>
      <p v-if="loading" role="status">正在读取内部记录…</p>
      <p v-else-if="!notes.length && !readError" class="empty">暂无内部记录</p>
      <div v-if="notes.length" class="records">
        <article v-for="note in notes" :key="note.id" class="staff-record">
          <div><strong>{{ note.author }}</strong>
            <span v-if="note.old_priority && note.new_priority">优先级 · {{ levels[note.old_priority] }} → {{ levels[note.new_priority] }}</span>
            <time :datetime="note.created_at">{{ new Date(note.created_at).toLocaleString('zh-CN') }}</time>
          </div>
          <p>{{ note.content }}</p>
        </article>
        <button v-if="before" type="button" class="older-notes" :disabled="loading || saving" @click="load(true)">加载更早记录</button>
      </div>
    </template>
    <p v-if="readError" role="alert">{{ readError }}</p>
    <p v-if="error" role="alert">{{ error }}</p>
  </section>
</template>

<style scoped>
.staff-panel { padding: 20px; border-radius: 16px; background: #f6f8ff; border: 1px solid #dbe4fa; font-size: 14px; color: #24385d; min-width: 0; }
.heading, .actions, article div, h3 { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.heading { justify-content: space-between; }
h3 { font-size: 17px; margin: 0; }
h3 span, article span { font-size: 12px; font-weight: 500; border-radius: 6px; padding: 3px 8px; color: #374abb; background: #e6ebff; }
p { margin: 6px 0 0; color: #566680; line-height: 1.6; }
.actions { margin-top: 14px; }
button, select, textarea { font: inherit; color: inherit; background: white; padding: 8px 12px; border-radius: 8px; border: 1px solid #c7d4e9; }
button { cursor: pointer; font-weight: 500; }
button:hover:enabled, button[aria-pressed=true] { border-color: #395cce; color: #2346b7; }
button.staff-submit { background: #285cce; color: white; }
button.staff-submit:hover:enabled { background: #1946af; color: white; }
button:disabled { opacity: .55; cursor: not-allowed; }
label { display: block; margin: 15px 0 7px; font-weight: 600; }
textarea { box-sizing: border-box; width: 100%; resize: vertical; }
form .actions { justify-content: flex-end; }
form span { margin-right: auto; }
.empty, time, form span { color: #596d8a; font-size: 13px; }
.records { margin-top: 14px; max-height: 340px; overflow-y: auto; }
article { border-top: 1px solid #d8e2f2; padding: 12px 0; overflow-wrap: anywhere; }
article p { white-space: pre-wrap; color: #253956; }
time { margin-left: auto; }
[role=status] { color: #13644a; }
[role=alert] { color: #b42318; }
</style>
