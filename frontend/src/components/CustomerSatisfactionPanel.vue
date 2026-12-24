<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { TicketStatus } from '../api/ticket'
import {
  getTicketSatisfaction,
  submitTicketSatisfaction,
  type SatisfactionRead
} from '../api/satisfaction'

const props = defineProps<{
  ticketId: number
  ticketStatus: TicketStatus
}>()

const eligible = computed(() => ['RESOLVED', 'CLOSED'].includes(props.ticketStatus))
const record = ref<SatisfactionRead | null>(null)
const rating = ref(0)
const hoverRating = ref(0)
const feedback = ref('')
const loading = ref(false)
const submitting = ref(false)
const errorMessage = ref('')
const successMessage = ref('')

const displayedRating = computed(() => hoverRating.value || rating.value)

async function loadRating() {
  if (!eligible.value) {
    record.value = null
    errorMessage.value = ''
    successMessage.value = ''
    return
  }

  loading.value = true
  errorMessage.value = ''
  try {
    const response = await getTicketSatisfaction(props.ticketId)
    record.value = response.data
    if (response.data) {
      rating.value = response.data.rating
      feedback.value = response.data.feedback ?? ''
    }
  } catch (error) {
    console.error('加载工单满意度失败：', error)
    errorMessage.value = '评价状态加载失败，请刷新页面重试。'
  } finally {
    loading.value = false
  }
}

async function submitRating() {
  if (rating.value < 1 || rating.value > 5 || submitting.value || record.value) return
  submitting.value = true
  errorMessage.value = ''
  successMessage.value = ''
  try {
    const response = await submitTicketSatisfaction(props.ticketId, {
      rating: rating.value,
      feedback: feedback.value.trim() || null
    })
    record.value = response.data
    successMessage.value = '感谢评价！你的反馈已成功提交。'
  } catch (error) {
    const apiError = error as { response?: { status?: number; data?: { detail?: string } } }
    if (apiError.response?.status === 409) {
      errorMessage.value = '该工单已评价，或当前工单状态暂不允许评价。请刷新查看最新状态。'
      void loadRating()
    } else {
      errorMessage.value = apiError.response?.data?.detail || '提交评价失败，请稍后重试。'
    }
  } finally {
    submitting.value = false
  }
}

function formatDate(value: string) {
  const date = new Date(value.endsWith('Z') ? value : `${value}Z`)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString('zh-CN', { timeZone: 'UTC' }) + ' UTC'
}

watch(
  () => [props.ticketId, props.ticketStatus] as const,
  () => {
    rating.value = 0
    hoverRating.value = 0
    feedback.value = ''
    record.value = null
    void loadRating()
  },
  { immediate: true }
)
</script>

<template>
  <section v-if="eligible" class="satisfaction-card">
    <header class="satisfaction-heading">
      <div>
        <p class="eyebrow">CUSTOMER EXPERIENCE</p>
        <h3>服务满意度评价</h3>
        <p>工单已解决，请为本次服务体验评分。</p>
      </div>
      <span class="completed-tag" v-if="record">已评价</span>
    </header>

    <div v-if="loading" class="muted-state">正在加载评价信息……</div>

    <template v-else-if="record">
      <div class="rating-display" aria-label="已提交评分">
        <span v-for="star in 5" :key="star" :class="{ filled: star <= record.rating }">★</span>
        <strong>{{ record.rating }} / 5</strong>
      </div>
      <p v-if="record.feedback" class="saved-feedback">{{ record.feedback }}</p>
      <p v-else class="muted-state">未填写文字反馈。</p>
      <small class="submitted-at">提交时间：{{ formatDate(record.created_at) }}</small>
      <p v-if="successMessage" class="success-message" role="status">{{ successMessage }}</p>
    </template>

    <form v-else @submit.prevent="submitRating">
      <div class="star-picker" role="radiogroup" aria-label="满意度评分">
        <button
          v-for="star in 5"
          :key="star"
          type="button"
          class="star-button"
          :class="{ selected: star <= displayedRating }"
          :aria-label="`${star} 星`"
          :aria-checked="rating === star"
          role="radio"
          @mouseenter="hoverRating = star"
          @mouseleave="hoverRating = 0"
          @focus="hoverRating = star"
          @blur="hoverRating = 0"
          @click="rating = star"
        >★</button>
        <span class="rating-hint">{{ rating ? `${rating} 星` : '请选择评分' }}</span>
      </div>
      <label class="feedback-label">
        服务反馈（选填）
        <textarea v-model="feedback" maxlength="2000" rows="3" placeholder="告诉我们本次服务有哪些做得好或需要改进的地方……" />
        <small>{{ feedback.length }}/2000</small>
      </label>
      <p v-if="errorMessage" class="error-message" role="alert">{{ errorMessage }}</p>
      <div class="form-actions">
        <span class="muted-state">每张工单只能提交一次，提交后不可修改。</span>
        <button type="submit" class="submit-button" :disabled="rating === 0 || submitting">
          {{ submitting ? '提交中……' : '提交评价' }}
        </button>
      </div>
    </form>
  </section>
</template>

<style scoped>
.satisfaction-card { margin: 22px 0; padding: 24px; border: 1px solid #dbe4f0; border-radius: 14px; background: #fff; box-shadow: 0 5px 18px rgba(15, 23, 42, .035); }
.satisfaction-heading { display: flex; justify-content: space-between; align-items: flex-start; gap: 16px; margin-bottom: 18px; }
.eyebrow { margin: 0 0 5px; color: #2563eb; font-size: 10px; font-weight: 800; letter-spacing: .12em; }
.satisfaction-heading h3 { margin: 0; color: #14213a; font-size: 19px; }
.satisfaction-heading p:not(.eyebrow) { margin: 7px 0 0; color: #7183a0; font-size: 13px; }
.completed-tag { padding: 6px 10px; border-radius: 20px; background: #ecfdf5; color: #047857; font-size: 12px; white-space: nowrap; }
.star-picker, .rating-display { display: flex; align-items: center; gap: 9px; margin: 8px 0 18px; }
.star-button { border: 0; padding: 0; background: transparent; color: #cbd5e1; font-size: 34px; line-height: 1; cursor: pointer; }
.star-button.selected, .rating-display span.filled { color: #f59e0b; }
.star-button:focus-visible { outline: 2px solid #2563eb; outline-offset: 3px; border-radius: 4px; }
.rating-hint { margin-left: 6px; color: #64748b; font-size: 13px; }
.rating-display span { color: #cbd5e1; font-size: 26px; }
.rating-display strong { margin-left: 8px; color: #172033; }
.feedback-label { display: grid; gap: 8px; color: #334155; font-size: 13px; font-weight: 600; }
.feedback-label textarea { width: 100%; box-sizing: border-box; resize: vertical; border: 1px solid #d6dfec; border-radius: 9px; padding: 11px 12px; font: inherit; font-weight: 400; color: #1e293b; }
.feedback-label small { justify-self: end; color: #94a3b8; font-weight: 400; }
.form-actions { display: flex; justify-content: space-between; align-items: center; gap: 16px; margin-top: 16px; }
.muted-state, .submitted-at { color: #8492a8; font-size: 12px; }
.submit-button { border: 0; border-radius: 8px; padding: 10px 18px; background: #2563eb; color: white; font-weight: 700; cursor: pointer; }
.submit-button:disabled { opacity: .5; cursor: not-allowed; }
.saved-feedback { margin: 0 0 12px; padding: 12px; border-radius: 8px; background: #f8fafc; color: #475569; white-space: pre-wrap; }
.error-message { color: #dc2626; font-size: 13px; }
.success-message { color: #059669; font-size: 13px; }
@media (max-width: 600px) { .satisfaction-card { padding: 18px; } .form-actions { align-items: flex-start; flex-direction: column; } .submit-button { width: 100%; } }
</style>
