<script setup lang="ts">
import { computed, ref } from 'vue'
import type { AgentRead } from '../api/user'

const props = defineProps<{
  agents: AgentRead[]
  owner: number
  ownerLabel: string
  statusLabel: string
  loading: boolean
  busy: boolean
  locked: boolean
}>()
const emit = defineEmits<{
  confirm: [assigneeId: number, reason: string]
  reload: []
  reset: []
}>()

const step = ref<'closed' | 'edit' | 'review'>('closed')
const selected = ref<number | ''>('')
const reason = ref('')
const candidates = computed(() => props.agents.filter(person => person.id !== props.owner))
const next = computed(() => candidates.value.find(person => person.id === selected.value))
const disabled = computed(() => props.locked || props.busy || props.loading)
const ready = computed(() => !!next.value && !!reason.value.trim() && !disabled.value)

function reset() {
  selected.value = ''
  reason.value = ''
  step.value = 'closed'
  emit('reset')
}

function confirm() {
  if (step.value !== 'review' || !next.value || !ready.value) return
  emit('confirm', next.value.id, reason.value.trim())
}
</script>

<template>
  <div class="transfer">
    <p v-if="loading" role="status">正在获取可选负责人……</p>
    <div v-else-if="!candidates.length" class="controls">
      <span>暂无其他可选处理人员。</span>
      <button type="button" :disabled="disabled" @click="emit('reload')">刷新人员列表</button>
    </div>
    <button v-else-if="step === 'closed'" type="button" class="open-transfer"
      :disabled="disabled" @click="emit('reset'); step = 'edit'">转派工单</button>
    <div v-else-if="step === 'edit' || !next" class="editor">
      <label for="transfer-agent">新负责人</label>
      <select id="transfer-agent" v-model.number="selected" :disabled="disabled">
        <option value="" disabled>请选择其他处理人员</option>
        <option v-for="person in candidates" :key="person.id" :value="person.id">
          {{ person.display_name }}（{{ person.username }}）
        </option>
      </select>
      <label for="transfer-reason">转派原因 <span>必填</span></label>
      <textarea id="transfer-reason" v-model="reason" rows="3" maxlength="300"
        :disabled="disabled" placeholder="例如：网络组已接手排查，转交值班同事跟进。"
        aria-describedby="transfer-note" />
      <div id="transfer-note" class="hint">
        <span>原因仅写入管理员审计日志。交接信息请另发工单评论。</span>
        <span>{{ reason.length }}/300</span>
      </div>
      <div class="controls">
        <button type="button" class="primary" :disabled="!ready" @click="step = 'review'">核对转派</button>
        <button type="button" :disabled="busy" @click="reset">取消</button>
      </div>
    </div>
    <div v-else class="review">
      <strong>确认转派给 {{ next.display_name }}（{{ next.username }}）？</strong>
      <p>原负责人为 {{ ownerLabel }}。工单保持「{{ statusLabel }}」，新负责人将收到站内通知。</p>
      <p class="reason">转派原因：{{ reason.trim() }}</p>
      <div class="controls">
        <button type="button" class="primary confirm-transfer" :disabled="!ready" @click="confirm">
          {{ busy ? '正在转派……' : '确认转派' }}
        </button>
        <button type="button" :disabled="busy" @click="step = 'edit'; emit('reset')">返回修改</button>
        <button type="button" :disabled="busy" @click="reset">取消</button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.transfer { color: #475569; font-size: 14px; line-height: 1.6; overflow-wrap: anywhere; }
.editor, .review { display: grid; gap: 10px; padding: 16px; background: #f8fafc; border: 1px solid #dbe5f2; border-radius: 10px; }
.transfer p { margin: 0; }
label, strong { color: #1e293b; font-weight: 600; }
label span { margin-left: 4px; color: #b45309; font-size: 12px; }
select, textarea { width: 100%; min-width: 0; box-sizing: border-box; padding: 10px; background: white; color: #1e293b; border: 1px solid #cbd5e1; border-radius: 7px; font: inherit; }
textarea { resize: vertical; }
.reason { white-space: pre-wrap; }
.hint, .controls { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.hint { justify-content: space-between; color: #52647d; font-size: 12px; }
.controls { margin-top: 4px; }
button { background: white; border: 1px solid #cbd5e1; border-radius: 8px; color: #334155; padding: 8px 14px; min-height: 38px; font: inherit; font-weight: 600; cursor: pointer; }
.open-transfer { color: #1d4ed8; border-color: #93b4f8; }
.primary { background: #2563eb; color: white; border-color: #2563eb; }
button:hover:not(:disabled) { border-color: #2563eb; background: #eff6ff; color: #1d4ed8; }
button:disabled { opacity: .55; cursor: not-allowed; }
:is(button, textarea, select):focus-visible { outline: 3px solid #93c5fd; outline-offset: 2px; }
@media (max-width: 560px) {
  .editor, .review { padding: 12px; grid-template-columns: minmax(0, 1fr); }
  .controls button { flex: 1 0 auto; }
}
</style>
