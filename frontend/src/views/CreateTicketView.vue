
<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import KnowledgeLookup from '../components/KnowledgeLookup.vue'
import TicketAIAssistant from '../components/TicketAIAssistant.vue'

import {
  getCategories,
  type CategoryRead
} from '../api/category'

import {
  createTicket,
  type TicketCreate,
  type TicketPriority
} from '../api/ticket'

// ==================================
// 1. 分类数据
// ==================================

const categories = ref<CategoryRead[]>([])

const categoriesLoading = ref(false)
const categoriesError = ref('')

// ==================================
// 2. 表单状态
// ==================================

const form = reactive({
  title: '',
  description: '',
  category_id: 0,
  priority: 'NORMAL' as TicketPriority
})

// ==================================
// 3. 提交状态
// ==================================

const submitting = ref(false)

const errorMessage = ref('')
const successMessage = ref('')
const createdTicketNo = ref('')
const aiAppliedMessage = ref('')

// ==================================
// 4. 获取工单分类
// ==================================

async function loadCategories() {

  categoriesLoading.value = true
  categoriesError.value = ''

  try {

    const response = await getCategories()

    categories.value = response.data

  } catch (error) {

    console.error('获取工单分类失败：', error)

    categoriesError.value =
      error instanceof Error
        ? error.message
        : '获取工单分类失败'

  } finally {

    categoriesLoading.value = false

  }
}

// 采纳智能助手建议：只更新表单，不会直接提交工单。
function applyAIAssistance(value: { categoryId: number | null; priority: TicketPriority }) {
  if (value.categoryId && categories.value.some(item => item.id === value.categoryId)) {
    form.category_id = value.categoryId
  }
  form.priority = value.priority
  aiAppliedMessage.value = '已采纳智能助手建议，请检查后再提交工单。'
}

// ==================================
// 5. 提交创建工单
// ==================================

async function submitTicket() {

  errorMessage.value = ''
  successMessage.value = ''
  createdTicketNo.value = ''
  aiAppliedMessage.value = ''

  // 前端基础验证
  if (!form.title.trim()) {
    errorMessage.value = '请输入工单标题'
    return
  }

  if (!form.description.trim()) {
    errorMessage.value = '请输入问题描述'
    return
  }

  if (form.category_id <= 0) {
    errorMessage.value = '请选择工单分类'
    return
  }

  // 创建请求数据
  const ticketData: TicketCreate = {
    title: form.title.trim(),
    description: form.description.trim(),
    category_id: form.category_id,
    priority: form.priority
  }

  submitting.value = true

  try {

    // 调用后端创建工单接口
    const response = await createTicket(ticketData)

    // 保存创建成功的信息
    createdTicketNo.value = response.data.ticket_no

    successMessage.value = '工单创建成功！'

    // 清空表单
    form.title = ''
    form.description = ''
    form.category_id = 0
    form.priority = 'NORMAL'

  } catch (error) {

    console.error('创建工单失败：', error)

    errorMessage.value =
      error instanceof Error
        ? error.message
        : '创建工单失败，请稍后重试'

  } finally {

    submitting.value = false

  }
}

// ==================================
// 6. 页面初始化
// ==================================

onMounted(loadCategories)

</script>

<template>
  <section class="create-ticket-page">

    <!-- 页面标题 -->
    <div class="page-heading">
      <h2>创建工单</h2>
      <p>填写工单信息，提交问题。</p>
    </div>

    <!-- 创建工单卡片 -->
    <div class="ticket-card">

      <div class="card-header">
        <h3>工单信息</h3>
      </div>

      <form
        class="ticket-form"
        @submit.prevent="submitTicket"
      >

        <!-- 工单标题 -->
        <div class="form-group">

          <label for="ticket-title">
            工单标题
          </label>

          <input
            id="ticket-title"
            v-model="form.title"
            type="text"
            maxlength="200"
            placeholder="请输入工单标题"
            required
          />

        </div>

        <!-- 问题描述 -->
        <div class="form-group">

          <label for="ticket-description">
            问题描述
          </label>

          <textarea
            id="ticket-description"
            v-model="form.description"
            rows="6"
            placeholder="请详细描述遇到的问题"
            required
          ></textarea>

        </div>

        <!-- 工单分类 -->
        <div class="form-group">

          <label for="ticket-category">
            工单分类
          </label>

          <select
            id="ticket-category"
            v-model.number="form.category_id"
            required
          >

            <option :value="0" disabled>
              请选择工单分类
            </option>

            <option
              v-for="category in categories"
              :key="category.id"
              :value="category.id"
            >
              {{ category.name }}
            </option>

          </select>

          <p
            v-if="categoriesLoading"
            class="help-text"
          >
            正在加载分类……
          </p>

          <div
            v-if="categoriesError"
            class="error-state"
          >
            {{ categoriesError }}

            <button
              type="button"
              @click="loadCategories"
            >
              重新加载分类
            </button>
          </div>

        </div>

        <!-- 工单优先级 -->
        <div class="form-group">

          <label for="ticket-priority">
            工单优先级
          </label>

          <select
            id="ticket-priority"
            v-model="form.priority"
          >

            <option value="LOW">
              低优先级
            </option>

            <option value="NORMAL">
              普通
            </option>

            <option value="HIGH">
              高优先级
            </option>

          </select>

        </div>

        <TicketAIAssistant
          :title="form.title"
          :description="form.description"
          :current-category-id="form.category_id || undefined"
          @apply="applyAIAssistance"
        />

        <KnowledgeLookup :title="form.title" :category-id="form.category_id" />

        <div v-if="aiAppliedMessage" class="message success-message">
          {{ aiAppliedMessage }}
        </div>

        <!-- 提交结果 -->
        <div
          v-if="errorMessage"
          class="message error-message"
        >
          {{ errorMessage }}
        </div>

        <div
          v-if="successMessage"
          class="message success-message"
        >
          <strong>{{ successMessage }}</strong>

          <p>
            工单编号：{{ createdTicketNo }}
          </p>
        </div>

        <!-- 提交按钮 -->
        <div class="form-actions">

          <button
            type="submit"
            class="submit-button"
            :disabled="
              submitting ||
              categoriesLoading ||
              categories.length === 0
            "
          >
            {{ submitting ? '正在提交……' : '提交工单' }}
          </button>

        </div>

      </form>

    </div>

  </section>
</template>

<style scoped>

.create-ticket-page {
  display: flex;
  flex-direction: column;
  gap: 24px;
}

.page-heading h2 {
  margin: 0;
  font-size: 24px;
  color: #1e293b;
}

.page-heading p {
  margin: 8px 0 0;
  font-size: 14px;
  color: #64748b;
}

.ticket-card {
  background: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  overflow: hidden;
}

.card-header {
  padding: 20px 24px;
  border-bottom: 1px solid #e2e8f0;
}

.card-header h3 {
  margin: 0;
  font-size: 16px;
  color: #1e293b;
}

.ticket-form {
  display: flex;
  flex-direction: column;
  gap: 22px;
  padding: 24px;
}

.form-group {
  display: flex;
  flex-direction: column;
  gap: 9px;
}

.form-group label {
  font-size: 14px;
  font-weight: 600;
  color: #334155;
}

.form-group input,
.form-group textarea,
.form-group select {
  width: 100%;
  box-sizing: border-box;
  padding: 11px 13px;
  border: 1px solid #cbd5e1;
  border-radius: 7px;
  background: #ffffff;
  color: #334155;
  font-size: 14px;
  font-family: inherit;
  outline: none;
}

.form-group input:focus,
.form-group textarea:focus,
.form-group select:focus {
  border-color: #2563eb;
}

.form-group textarea {
  resize: vertical;
  min-height: 120px;
}

.help-text {
  margin: 0;
  font-size: 13px;
  color: #64748b;
}

.form-actions {
  display: flex;
  justify-content: flex-end;
  padding-top: 8px;
}

.submit-button {
  padding: 11px 30px;
  border: none;
  border-radius: 7px;
  background: #2563eb;
  color: #ffffff;
  font-size: 14px;
  font-weight: 600;
  cursor: pointer;
}

.submit-button:hover {
  background: #1d4ed8;
}

.submit-button:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.message {
  padding: 14px 16px;
  border-radius: 7px;
  font-size: 14px;
}

.error-message,
.error-state {
  color: #dc2626;
  background: #fef2f2;
}

.success-message {
  color: #15803d;
  background: #f0fdf4;
}

.success-message p {
  margin: 7px 0 0;
}

.error-state {
  padding: 12px;
  border-radius: 7px;
  font-size: 13px;
}

.error-state button {
  margin-left: 10px;
  cursor: pointer;
}

</style>
