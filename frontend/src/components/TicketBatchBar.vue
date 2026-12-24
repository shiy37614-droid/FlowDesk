<script setup lang="ts">
import { computed, ref } from 'vue'
import type { BatchAction, TicketPriority, TicketRead } from '../api/ticket'
import type { AgentRead } from '../api/user'
import { priorities } from './ticketListUtils'

const props = defineProps<{ rows: TicketRead[]; agents: AgentRead[]; busy: boolean }>()
const emit = defineEmits<{ clear: []; submit: [action: BatchAction] }>()
const mode = ref<'assign' | 'priority' | null>(null)
const agentId = ref<number | ''>('')
const priority = ref<TicketPriority | ''>('')
const reason = ref('')
const assignable = computed(() =>
  props.rows.every((t) => t.status === 'OPEN' && t.assignee_id === null),
)
const available = computed(() =>
  Object.entries(priorities).filter(([key]) => props.rows.every((t) => t.priority !== key)),
)
const agent = computed(() => props.agents.find((a) => a.id === agentId.value))
const valid = computed(() =>
  mode.value === 'assign'
    ? assignable.value && !!agent.value
    : !!reason.value.trim() && available.value.some(([key]) => priority.value === key),
)

function reset() {
  mode.value = null
  agentId.value = priority.value = reason.value = ''
}

function submit() {
  if (!valid.value || props.busy || !props.rows.length) return
  if (mode.value === 'assign' && agent.value) {
    emit('submit', { kind: 'assign', assignee_id: agent.value.id })
  } else if (mode.value === 'priority' && priority.value) {
    emit('submit', { kind: 'priority', priority: priority.value, reason: reason.value.trim() })
  }
}
</script>

<template>
  <section class="batch" aria-label="批量操作">
    <div class="actions">
      <strong>本页已选 {{ rows.length }} 张</strong>
      <template v-if="!mode">
        <button :disabled="!assignable || !agents.length" @click="mode = 'assign'">批量分配</button>
        <button :disabled="!available.length" @click="mode = 'priority'">批量调整优先级</button>
        <button class="secondary" @click="emit('clear')">取消选择</button>
        <span v-if="!assignable">只有未分配的待处理工单可以首次分配。</span>
        <span v-else-if="!agents.length">暂无可选处理人员。</span>
        <span v-if="!available.length">已选工单包含全部等级，请先取消勾选目标等级的工单。</span>
      </template>
    </div>
    <form v-if="mode" @submit.prevent="submit">
      <p>{{ rows.map((t) => t.ticket_no).join('、') }}</p>
      <label v-if="mode === 'assign'"
        >分配给
        <select v-model="agentId" :disabled="busy" required>
          <option value="">请选择处理人员</option>
          <option v-for="a in agents" :key="a.id" :value="a.id">
            {{ a.display_name }}（{{ a.username }}）
          </option>
        </select>
      </label>
      <template v-else>
        <label
          >统一调整为
          <select v-model="priority" :disabled="busy" required>
            <option value="">请选择不同的优先级</option>
            <option v-for="[key, label] in available" :key="key" :value="key">{{ label }}</option>
          </select>
        </label>
        <label
          >调整原因（仅内部可见）
          <textarea
            v-model="reason"
            :disabled="busy"
            maxlength="300"
            rows="2"
            required
            placeholder="填写这批工单共同的调整原因，最多 300 字"
          ></textarea>
        </label>
      </template>
      <div class="actions">
        <button :disabled="busy || !valid" type="submit">
          {{
            busy
              ? '提交中…'
              : (mode === 'assign' ? '确认分配' : '确认调级') + ' ' + rows.length + ' 张'
          }}
        </button>
        <button class="secondary" type="button" :disabled="busy" @click="reset">取消</button>
        <span>如有工单状态、负责人或优先级冲突，整批取消。</span>
      </div>
    </form>
  </section>
</template>

<style scoped>
.batch {
  padding: 16px 20px;
  background: #eff6ff;
  color: #1e40af;
  font-size: 14px;
}
.actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}
span,
p {
  color: #475569;
  font-size: 13px;
  overflow-wrap: anywhere;
}
form {
  display: grid;
  gap: 12px;
  margin-top: 10px;
}
p {
  margin: 0;
}
label {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
select,
textarea,
button {
  padding: 8px 12px;
  border-radius: 7px;
  border: 1px solid #cbd5e1;
  background: white;
  color: #334155;
  font: inherit;
  max-width: 100%;
}
textarea {
  width: min(100%, 500px);
  resize: vertical;
  box-sizing: border-box;
}
button {
  background: #1d4ed8;
  color: white;
  border: 0;
  cursor: pointer;
}
button.secondary {
  background: white;
  color: #334155;
  border: 1px solid #cbd5e1;
}
button:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
</style>
