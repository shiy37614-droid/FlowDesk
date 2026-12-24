<script setup lang="ts">
import { onMounted, ref } from 'vue'
import {
  getSLAPolicies,
  updateSLAPolicy,
  type SLAPolicy,
  type SLAPriority
} from '../api/sla'

interface SLAFormRow extends SLAPolicy {
  saving: boolean
  error: string
  success: string
}

const policies = ref<SLAFormRow[]>([])
const loading = ref(true)
const loadError = ref('')

const priorityLabels: Record<SLAPriority, string> = {
  HIGH: '高优先级',
  NORMAL: '普通优先级',
  LOW: '低优先级'
}

async function loadPolicies() {
  loading.value = true
  loadError.value = ''

  try {
    const response = await getSLAPolicies()
    policies.value = response.data.map(policy => ({
      ...policy,
      saving: false,
      error: '',
      success: ''
    }))
  } catch (error) {
    console.error('加载 SLA 策略失败：', error)
    loadError.value = 'SLA 策略加载失败，请稍后重试。'
  } finally {
    loading.value = false
  }
}

async function savePolicy(row: SLAFormRow) {
  row.error = ''
  row.success = ''

  if (
    row.first_response_hours === null ||
    !Number.isInteger(row.first_response_hours) ||
    row.first_response_hours < 1 ||
    row.resolution_hours === null ||
    !Number.isInteger(row.resolution_hours) ||
    row.resolution_hours < 1
  ) {
    row.error = '请填写大于或等于 1 的整数小时数。'
    return
  }

  row.saving = true

  try {
    const response = await updateSLAPolicy(row.priority, {
      first_response_hours: row.first_response_hours,
      resolution_hours: row.resolution_hours,
      enabled: row.enabled
    })
    Object.assign(row, response.data)
    row.success = '保存成功'
  } catch (error) {
    console.error('保存 SLA 策略失败：', error)
    row.error = '保存失败，请检查网络和后端日志。'
  } finally {
    row.saving = false
  }
}

onMounted(loadPolicies)
</script>

<template>
  <section class="sla-settings-page">
    <header class="page-heading">
      <div>
        <p class="eyebrow">FLOWDESK SERVICE MANAGEMENT</p>
        <h2>SLA 策略设置</h2>
        <p>为不同优先级工单配置首次响应和首次解决时限。</p>
      </div>
      <button class="secondary-button" type="button" :disabled="loading" @click="loadPolicies">
        重新加载
      </button>
    </header>

    <div v-if="loading" class="state-panel">正在加载 SLA 策略…</div>
    <div v-else-if="loadError" class="state-panel error-state" role="alert">
      <p>{{ loadError }}</p>
      <button class="primary-button" type="button" @click="loadPolicies">重试</button>
    </div>
    <div v-else-if="policies.length === 0" class="state-panel">
      暂无 SLA 策略配置。
    </div>

    <div v-else class="policy-list">
      <article v-for="row in policies" :key="row.priority" class="policy-card">
        <div class="policy-heading">
          <div>
            <h3>{{ priorityLabels[row.priority] }}</h3>
            <p>{{ row.priority }}</p>
          </div>
          <label class="enabled-toggle">
            <input v-model="row.enabled" type="checkbox">
            <span>{{ row.enabled ? '已启用' : '未启用' }}</span>
          </label>
        </div>

        <div class="target-grid">
          <label class="target-field">
            <span>首次响应时限</span>
            <div>
              <input v-model.number="row.first_response_hours" type="number" min="1" max="8760" step="1" placeholder="小时">
              <small>小时</small>
            </div>
          </label>
          <label class="target-field">
            <span>首次解决时限</span>
            <div>
              <input v-model.number="row.resolution_hours" type="number" min="1" max="8760" step="1" placeholder="小时">
              <small>小时</small>
            </div>
          </label>
        </div>

        <div class="policy-footer">
          <span v-if="row.error" class="inline-error" role="alert">{{ row.error }}</span>
          <span v-else-if="row.success" class="inline-success" role="status">{{ row.success }}</span>
          <span v-else class="updated-at">最近更新：{{ new Date(row.updated_at).toLocaleString('zh-CN') }}</span>
          <button class="primary-button" type="button" :disabled="row.saving" @click="savePolicy(row)">
            {{ row.saving ? '保存中…' : '保存策略' }}
          </button>
        </div>
      </article>
    </div>
  </section>
</template>

<style scoped>
.sla-settings-page { display: flex; flex-direction: column; gap: 20px; }
.page-heading { display: flex; align-items: center; justify-content: space-between; gap: 16px; }
.page-heading h2 { margin: 0; color: #172033; font-size: 24px; }
.page-heading p:not(.eyebrow) { margin: 7px 0 0; color: #64748b; font-size: 13px; }
.eyebrow { margin: 0 0 7px; color: #2563eb; font-size: 10px; font-weight: 750; letter-spacing: .12em; }
.notice-panel, .policy-card { padding: 20px; border: 1px solid #e2e8f0; border-radius: 12px; background: #fff; }
.notice-panel strong { color: #1e293b; font-size: 13px; }
.notice-panel p { margin: 7px 0 0; color: #64748b; font-size: 12px; line-height: 1.7; }
.policy-list { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 16px; }
.policy-card { display: flex; flex-direction: column; gap: 20px; min-width: 0; }
.policy-heading, .policy-footer { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.policy-heading h3 { margin: 0; color: #1e293b; font-size: 16px; }
.policy-heading p { margin: 5px 0 0; color: #94a3b8; font-size: 10px; }
.enabled-toggle { display: inline-flex; align-items: center; gap: 7px; color: #475569; font-size: 11px; white-space: nowrap; }
.enabled-toggle input { accent-color: #2563eb; }
.target-grid { display: grid; grid-template-columns: 1fr; gap: 14px; }
.target-field { display: flex; flex-direction: column; gap: 7px; color: #64748b; font-size: 11px; }
.target-field div { display: flex; align-items: center; gap: 8px; }
.target-field input { width: 100%; min-width: 0; height: 38px; padding: 0 10px; border: 1px solid #dbe2ea; border-radius: 7px; color: #1e293b; font: inherit; font-size: 13px; }
.target-field small { color: #94a3b8; }
.primary-button, .secondary-button { min-height: 36px; padding: 0 13px; border: 0; border-radius: 7px; font-size: 11px; font-weight: 650; cursor: pointer; white-space: nowrap; }
.primary-button { background: #2563eb; color: #fff; }
.primary-button:disabled, .secondary-button:disabled { opacity: .55; cursor: not-allowed; }
.secondary-button { border: 1px solid #dbe2ea; background: #fff; color: #475569; }
.policy-footer { align-items: flex-end; margin-top: auto; }
.updated-at { color: #94a3b8; font-size: 9px; line-height: 1.5; }
.inline-error { color: #b91c1c; font-size: 10px; }
.inline-success { color: #059669; font-size: 10px; }
.state-panel { display: grid; min-height: 180px; place-items: center; padding: 24px; border: 1px solid #e2e8f0; border-radius: 12px; background: #fff; color: #64748b; font-size: 12px; text-align: center; }
.error-state { color: #b91c1c; }
.error-state p { margin: 0 0 12px; }
@media (max-width: 1050px) { .policy-list { grid-template-columns: 1fr; } }
@media (max-width: 600px) { .page-heading { align-items: flex-start; flex-direction: column; } .policy-card { padding: 16px; } }
</style>
