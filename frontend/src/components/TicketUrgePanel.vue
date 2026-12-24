<script setup lang="ts">
import { computed, onUnmounted, ref, watch } from 'vue'
import { getTicket, urgeTicket, type TicketRead } from '../api/ticket'

const props = defineProps<{ ticket: TicketRead; blocked: boolean }>()
const emit = defineEmits<{ updated: [ticket: TicketRead] }>()
const active = computed(() => ['OPEN', 'ASSIGNED', 'IN_PROGRESS'].includes(props.ticket.status))
const editing = ref(false)
const busy = ref(false)
const reason = ref('')
const error = ref('')
const notice = ref('')
const remaining = ref(0)
const disabled = computed(() => props.blocked || busy.value || remaining.value > 0)
const countdown = computed(() => {
  const seconds = String(remaining.value % 60).padStart(2, '0')
  return Math.floor(remaining.value / 60) + ':' + seconds
})
let disposed = false
let timer: number | undefined

function startTimer(seconds = 0) {
  window.clearInterval(timer)
  remaining.value = seconds
  if (seconds <= 0) return
  const deadline = Date.now() + seconds * 1000
  timer = window.setInterval(() => {
    remaining.value = Math.max(0, Math.ceil((deadline - Date.now()) / 1000))
    if (!remaining.value) {
      window.clearInterval(timer)
      notice.value = ''
    }
  }, 1000)
}

watch(() => props.ticket.urge_retry_after, seconds => startTimer(seconds), { immediate: true })
watch(active, enabled => {
  if (!enabled) {
    editing.value = false
    reason.value = notice.value = ''
  } else {
    error.value = ''
  }
})
onUnmounted(() => {
  disposed = true
  window.clearInterval(timer)
})

function cancel() {
  editing.value = false
  reason.value = error.value = ''
}

async function submit() {
  const text = reason.value.trim()
  if (!active.value || disabled.value || !text || text.length > 300) return
  const id = props.ticket.id
  busy.value = true
  error.value = notice.value = ''
  try {
    const { data } = await urgeTicket(id, text)
    if (disposed) return
    cancel()
    notice.value = '催办已发送，可在操作历史中查看。'
    startTimer(data.urge_retry_after)
    emit('updated', data)
  } catch (e) {
    if (disposed) return
    const response = (e as { response?: {
      status: number; headers?: Record<string, string>; data?: { detail?: unknown }
    } }).response
    if (response?.status === 429 || response?.status === 409) {
      if (response.status === 429) {
        startTimer(Number(response.headers?.['retry-after']) || 0)
        error.value = '近期已有催办，未重复发送。'
      } else {
        error.value = '工单状态已变化，本次催办未发送。'
      }
      try {
        const { data } = await getTicket(id)
        if (!disposed) emit('updated', data)
      } catch {
        if (!disposed) error.value += '请刷新查看最新记录。'
      }
    } else if (typeof response?.data?.detail === 'string') {
      error.value = response.data.detail
    } else {
      error.value = '无法确认发送结果，请刷新核对操作历史。'
    }
  } finally {
    if (!disposed) busy.value = false
  }
}
</script>

<template>
  <section v-if="active || error" class="urge-panel" aria-label="工单催办">
    <div v-if="active" class="urge-row">
      <div>
        <strong>需要加快处理？</strong>
        <p>每张工单每 30 分钟可催办一次。系统会提醒负责人，无可用负责人时提醒管理员。</p>
      </div>
      <button v-if="!editing" class="urge-open" type="button" :disabled="disabled" @click="editing = true">
        {{ remaining ? countdown + ' 后可再次催办' : '催办工单' }}
      </button>
    </div>
    <form v-if="editing && active" @submit.prevent="submit">
      <label for="urge-reason">催办原因（将写入操作历史，请勿填写密码等敏感信息）</label>
      <textarea id="urge-reason" v-model="reason" rows="3" maxlength="300" required :disabled="busy"
        placeholder="请说明当前影响或需要处理的时间" />
      <div class="urge-actions">
        <span>{{ reason.length }}/300</span>
        <button type="button" :disabled="busy" @click="cancel">取消</button>
        <button class="urge-submit" type="submit" :disabled="disabled || !reason.trim() || reason.trim().length > 300">
          {{ busy ? '发送中…' : remaining ? countdown + ' 后可再次催办' : '确认催办' }}
        </button>
      </div>
    </form>
    <p v-if="notice" role="status">{{ notice }}</p>
    <p v-if="error" role="alert">{{ error }}</p>
  </section>
</template>

<style scoped>
.urge-panel { background: #fffbeb; border: 1px solid #fde68a; border-radius: 14px; padding: 18px 20px; color: #78350f; font-size: 14px; }
.urge-row, .urge-actions { display: flex; gap: 12px; align-items: center; flex-wrap: wrap; justify-content: space-between; }
p { line-height: 1.6; margin: 5px 0 0; }
form { margin-top: 16px; }
textarea { display: block; box-sizing: border-box; width: 100%; resize: vertical; margin: 8px 0; padding: 10px; font: inherit; border-radius: 8px; border: 1px solid #d6d3d1; }
.urge-actions span { margin-right: auto; }
button { font: inherit; color: #78350f; background: white; border: 1px solid #fcd34d; padding: 9px 14px; border-radius: 8px; cursor: pointer; }
button:enabled:hover { border-color: #92400e; }
button:disabled { opacity: .68; cursor: not-allowed; }
.urge-submit { background: #92400e; color: white; border-color: #92400e; }
[role=status] { color: #166534; }
[role=alert] { color: #b91c1c; }
</style>
