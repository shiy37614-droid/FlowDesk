
<script setup lang="ts">
import { ticketDate } from '../components/ticketListUtils'
import TicketUrgeBadge from '../components/TicketUrgeBadge.vue'
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { useAuthStore } from '../stores/auth'
import CustomerSatisfactionPanel from '../components/CustomerSatisfactionPanel.vue'
import TicketKnowledgeCapture from '../components/TicketKnowledgeCapture.vue'
import TicketStaffPanel from '../components/TicketStaffPanel.vue'
import TicketUrgePanel from '../components/TicketUrgePanel.vue'
import TicketReassignment from '../components/TicketReassignment.vue'
import TicketGuidancePanel from '../components/TicketGuidancePanel.vue'
import TicketEditPanel from '../components/TicketEditPanel.vue'

import {
  getTicket,
  deleteTicket,
  assignTicket,
  reassignTicket,
  updateTicketStatus,
  getTicketComments,
  createTicketComment,
  getTicketHistories,
  getTicketAttachments,
  uploadTicketAttachment,
  downloadTicketAttachment,
  deleteTicketAttachment,
  type TicketRead,
  type TicketStatus,
  type TicketPriority,
  type TicketCommentRead,
  type TicketHistoryRead,
  type TicketAttachmentRead
} from '../api/ticket'


import {
  getAgents,
  type AgentRead
} from '../api/user'

// ==================================
// 1. 初始化
// ==================================

const route = useRoute()
const router = useRouter()
const authStore = useAuthStore()

// 工单数据
const ticket = ref<TicketRead | null>(null)
const staffSaving = ref(false)
const editingBasic = ref(false)
const archivedMode = computed(() => route.query?.archived === 'true')
const deleteCommitted = ref(false)
const readOnly = computed(() => !!ticket.value?.deleted_at || archivedMode.value || deleteCommitted.value)
const confirmDelete = ref(false)
const deletingTicket = ref(false)
const deleteError = ref('')
const canEditBasic = computed(() => {
  const current = ticket.value
  const user = authStore.user
  if (!current || !user || readOnly.value || current.status === 'CLOSED') return false
  return user.role_code === 'ADMIN' ||
    (user.role_code === 'USER' && current.creator_id === user.id &&
      current.status === 'OPEN' && current.assignee_id === null)
})
// 即使切换到别的工单后又返回，同一 ID 的旧请求也不能覆盖新页面。
let detailVersion = 0
let historyVersion = 0
const statusNeedsRefresh = ref(false)

// ==================================
// 负责人分配状态
// ==================================

const agents = ref<AgentRead[]>([])

const selectedAssigneeId = ref<number | ''>('')

const agentsLoading = ref(false)

const assigning = ref(false)

const assignmentError = ref('')

const assignmentSuccess = ref('')

// ==================================
// 工单状态流转状态
// ==================================

const pendingStatus = ref<TicketStatus | null>(null)
const pendingWorkflow = ref<{ status: TicketStatus; assignee_id: number | null; revision?: string } | null>(null)

const updatingStatus = ref(false)

const statusTransitionError = ref('')

const statusTransitionSuccess = ref('')

// 加载状态
const loading = ref(true)

// 错误信息
const errorMessage = ref('')


/* =====================================
   评论状态
===================================== */

const comments = ref<TicketCommentRead[]>([])

const commentContent = ref('')

const commentTotal = ref(0)

const commentPage = ref(1)

const commentTotalPages = ref(0)

// 首次加载评论
const commentsLoading = ref(false)

// 加载更多评论
const loadingMoreComments = ref(false)

// 提交评论
const submittingComment = ref(false)

// 评论加载错误
const commentsLoadError = ref('')

// 评论提交错误
const commentSubmitError = ref('')

// 记录加载失败的页码
const commentsErrorPage = ref(1)

// 记录失败请求是否为加载更多
const commentsErrorAppend = ref(false)


/* =====================================
   操作历史状态
===================================== */

const histories = ref<TicketHistoryRead[]>([])
const showAllHistories = ref(false)
const visibleHistories = computed(() =>
  showAllHistories.value ? histories.value : histories.value.slice(0, 5)
)

const historyTotal = ref(0)

const historyPage = ref(1)

const historyTotalPages = ref(0)

const historiesLoading = ref(false)

const historiesError = ref('')

// 加载更多历史记录
const loadingMoreHistories = ref(false)

// 记录失败请求的页码
const historiesErrorPage = ref(1)

// 记录失败请求是否为加载更多
const historiesErrorAppend = ref(false)

/* =====================================
   工单附件状态
===================================== */

// 附件列表
const attachments = ref<TicketAttachmentRead[]>([])

// 附件总数
const attachmentTotal = ref(0)

// 当前页码
const attachmentPage = ref(1)

// 总页数
const attachmentTotalPages = ref(0)

// 附件首次加载
const attachmentsLoading = ref(false)

// 加载更多附件
const loadingMoreAttachments = ref(false)

// 上传状态
const uploadingAttachment = ref(false)

// 下载中的附件 ID
const downloadingAttachmentId = ref<number | null>(null)

// 删除中的附件 ID
const deletingAttachmentId = ref<number | null>(null)

// 附件加载错误
const attachmentsError = ref('')

// 附件操作错误
const attachmentActionError = ref('')

// 附件操作成功提示
const attachmentSuccess = ref('')

// 记录附件加载失败的页码，供重试使用
const attachmentsErrorPage = ref(1)

// 记录失败请求是否为加载更多
const attachmentsErrorAppend = ref(false)


// ==================================
// 获取工单处理人员
// ==================================

async function loadAgents() {

  // 只有管理员可以获取处理人员列表
  if (authStore.user?.role_code !== 'ADMIN') {
    return
  }

  const version = detailVersion
  agentsLoading.value = true
  assignmentError.value = ''

  try {

    const response = await getAgents()

    if (version === detailVersion) agents.value = response.data

  } catch (error) {

    if (version !== detailVersion) return
    console.error('获取处理人员失败：', error)

    assignmentError.value =
      '处理人员列表加载失败，请稍后重试。'

  } finally {

    if (version === detailVersion) agentsLoading.value = false

  }
}


// 根据用户 ID 获取负责人显示名称
function getAssigneeLabel(
  assigneeId: number | null
): string {

  if (assigneeId === null) {
    return '暂未分配'
  }

  const agent = agents.value.find(
    item => item.id === assigneeId
  )

  if (!agent) {
    return `用户 #${assigneeId}`
  }

  return `${agent.display_name}（${agent.username}）`
}
// ==================================
// 分配工单负责人
// ==================================

async function submitAssignment() {

  const version = detailVersion
  const ticketId = Number(route.params.ticketId)

  const assigneeId = selectedAssigneeId.value

  // 基本验证
  if (
    !ticket.value ||
    !Number.isSafeInteger(ticketId) ||
    ticketId <= 0 ||
    assigning.value || statusNeedsRefresh.value ||
    assigneeId === ''
  ) {
    return
  }

  // 只有管理员可以分配
  if (authStore.user?.role_code !== 'ADMIN') {
    return
  }

  // 只允许分配待处理且尚未分配的工单
  if (
    ticket.value.status !== 'OPEN' ||
    ticket.value.assignee_id !== null
  ) {
    assignmentError.value =
      '当前工单状态不允许分配负责人。'

    return
  }

  assigning.value = true

  assignmentError.value = ''
  assignmentSuccess.value = ''

  try {

    // 请求后端分配接口
    const response = await assignTicket(
      ticketId,
      {
        assignee_id: assigneeId
      }
    )

    // 防止切换工单后旧请求覆盖新数据
    if (version !== detailVersion || ticketId !== Number(route.params.ticketId)) {
      return
    }

    // 更新工单信息
    ticket.value = { ...ticket.value, ...response.data, workflow_revision: response.data.workflow_revision ?? ticket.value?.workflow_revision }

    selectedAssigneeId.value =
      response.data.assignee_id ?? ''

    assignmentSuccess.value =
      '负责人分配成功，工单状态已更新为已分配。'

    // 刷新操作历史
    await loadHistories(1, false, ticketId)

  } catch (error) {

    // 防止切换工单后，旧请求的错误覆盖当前页面
    if (version !== detailVersion || ticketId !== Number(route.params.ticketId)) {
      return
    }

    console.error('分配负责人失败：', error)

    const apiError = error as {
      response?: {
        status?: number
        data?: {
          detail?: string
        }
      }
    }

    switch (apiError.response?.status) {

      case 403:
        assignmentError.value =
          '当前账号没有分配工单的权限。'
        break

      case 404:
        assignmentError.value =
          '工单或指定的处理人员不存在。'
        break

      case 409:
        assignmentError.value = '工单已变化，正在核对最新负责人。'
        statusNeedsRefresh.value = true
        assigning.value = false
        await refreshAfterConflict()
        if (version === detailVersion) assignmentError.value = '本次分配未执行，请核对工单及负责人。'
        break

      case 422:
        selectedAssigneeId.value = ''
        agents.value = []
        await loadAgents()
        if (version === detailVersion && !assignmentError.value) {
          assignmentError.value = '该处理人员已停用或不具备处理权限，请重新选择。'
        }
        break

      default:
        assignmentError.value =
          apiError.response?.data?.detail ||
          '负责人分配失败，请稍后重试。'
    }

  } finally {

    if (version === detailVersion && ticketId === Number(route.params.ticketId)) {
      assigning.value = false
    }

  }
}


function resetAssignmentFeedback() {
  assignmentError.value = ''
  assignmentSuccess.value = ''
}

async function submitReassignment(assigneeId: number, reason: string) {
  const version = detailVersion
  const current = ticket.value
  if (!current || current.id !== Number(route.params.ticketId) ||
      authStore.user?.role_code !== 'ADMIN' || !current.assignee_id ||
      (current.status !== 'ASSIGNED' && current.status !== 'IN_PROGRESS') ||
      assigning.value || updatingStatus.value || statusNeedsRefresh.value ||
      pendingStatus.value || !reason.trim() || assigneeId === current.assignee_id) return

  resetAssignmentFeedback()
  statusTransitionSuccess.value = ''
  statusTransitionError.value = ''
  assigning.value = true
  try {
    const response = await reassignTicket(current.id, {
      assignee_id: assigneeId,
      expected_assignee_id: current.assignee_id,
      expected_status: current.status,
      ...(current.workflow_revision != null ? { expected_workflow_revision: current.workflow_revision } : {}),
      reason: reason.trim(),
    })
    if (version !== detailVersion) return
    ticket.value = { ...ticket.value, ...response.data, workflow_revision: response.data.workflow_revision ?? ticket.value?.workflow_revision }
    selectedAssigneeId.value = response.data.assignee_id ?? ''
    assignmentSuccess.value = `已转派给${getAssigneeLabel(assigneeId)}，站内通知已发送。`
    await loadHistories(1, false, current.id)
  } catch (error) {
    if (version !== detailVersion) return
    const code = (error as { response?: { status?: number } }).response?.status
    if (code === 409) {
      statusNeedsRefresh.value = true
      await refreshAfterConflict()
      if (version !== detailVersion) return
      assignmentError.value = statusNeedsRefresh.value
        ? '转派未执行，请重新获取工单后再操作。'
        : '转派未执行。已刷新负责人和状态，请重新核对。'
    } else if (code === 422) {
      await loadAgents()
      if (version === detailVersion) assignmentError.value = '请检查转派原因并重新选择有效的处理人员。'
    } else if (code === 403 || code === 404) {
      assignmentError.value = '工单不存在或当前账号无权转派。'
    } else {
      assignmentError.value = '无法确认转派结果，请先刷新页面核对当前负责人。'
    }
  } finally {
    if (version === detailVersion) assigning.value = false
  }
}

// 选择一个状态操作，先显示确认区域，不立即提交。
function requestStatusTransition(targetStatus: TicketStatus) {
  const isAllowed = availableStatusActions.value.some(
    action => action.status === targetStatus
  )

  if (!ticket.value || !isAllowed || updatingStatus.value || assigning.value) {
    return
  }

  pendingWorkflow.value = {
    status: ticket.value.status, assignee_id: ticket.value.assignee_id,
    revision: ticket.value.workflow_revision ?? undefined,
  }
  pendingStatus.value = targetStatus
  statusTransitionError.value = ''
  statusTransitionSuccess.value = ''
}

function cancelStatusTransition() {
  if (updatingStatus.value) {
    return
  }

  pendingStatus.value = null

  pendingWorkflow.value = null
  statusTransitionError.value = ''
}

// 调用后端状态流转接口；后端仍是最终权限和状态规则的唯一判定方。
async function submitStatusTransition() {
  const version = detailVersion
  const ticketId = Number(route.params.ticketId)
  const targetStatus = pendingStatus.value
  const expected = pendingWorkflow.value

  if (
    !ticket.value ||
    !targetStatus || !expected ||
    assigning.value ||
    statusNeedsRefresh.value ||
    !Number.isSafeInteger(ticketId) ||
    ticketId <= 0 ||
    updatingStatus.value
  ) {
    return
  }

  updatingStatus.value = true
  statusTransitionError.value = ''
  statusTransitionSuccess.value = ''

  try {
    const response = await updateTicketStatus(
      ticketId,
      { status: targetStatus, expected_status: expected.status, expected_assignee_id: expected.assignee_id,
        ...(expected.revision !== undefined ? { expected_workflow_revision: expected.revision } : {}) }
    )

    // 防止切换工单后，旧请求覆盖当前页面。
    if (version !== detailVersion || ticketId !== Number(route.params.ticketId)) {
      return
    }

    ticket.value = { ...ticket.value, ...response.data, workflow_revision: response.data.workflow_revision ?? ticket.value?.workflow_revision }
    resetAssignmentFeedback()
    pendingStatus.value = null
    pendingWorkflow.value = null

    statusTransitionSuccess.value =
      `工单状态已更新为「${statusLabels[response.data.status]}」。`

    // 状态变更与操作历史由后端在同一事务中写入，成功后刷新历史。
    await loadHistories(1, false, ticketId)

  } catch (error) {
    if (version !== detailVersion || ticketId !== Number(route.params.ticketId)) {
      return
    }

    console.error('修改工单状态失败：', error)

    const apiError = error as {
      response?: {
        status?: number
        data?: {
          detail?: string
        }
      }
    }

    switch (apiError.response?.status) {
      case 403:
      case 404:
        pendingStatus.value = null
        pendingWorkflow.value = null
        statusNeedsRefresh.value = true
        updatingStatus.value = false
        await refreshAfterConflict(apiError.response?.status === 403
          ? '当前账号无权执行此状态变更，请核对负责人和权限。'
          : '工单不存在，或者当前账号已无权访问。')
        break

      case 409:
        pendingStatus.value = null
        pendingWorkflow.value = null
        statusNeedsRefresh.value = true
        updatingStatus.value = false
        await refreshAfterConflict(apiError.response?.data?.detail?.startsWith('原负责人已停用')
          ? apiError.response.data.detail : undefined)
        break

      default:
        statusTransitionError.value =
          apiError.response?.data?.detail ||
          '状态更新失败，请稍后重试。'
    }

  } finally {
    if (version === detailVersion && ticketId === Number(route.params.ticketId)) {
      updatingStatus.value = false
    }
  }
}

// 只同步工单与历史，避免整页重载清空未提交的评论。
async function refreshAfterConflict(reason?: string) {
  const version = detailVersion
  const ticketId = Number(route.params.ticketId)
  if (updatingStatus.value || !statusNeedsRefresh.value || ticket.value?.id !== ticketId) return

  updatingStatus.value = true
  statusTransitionError.value = '工单状态有变化，正在获取最新状态……'
  try {
    const response = await getTicket(ticketId)
    if (version !== detailVersion) return
    ticket.value = response.data
    selectedAssigneeId.value = response.data.assignee_id ?? ''
    statusNeedsRefresh.value = false
    statusTransitionError.value = reason || '本次操作未执行。已刷新工单，请核对最新状态。'
    await loadHistories(1, false, ticketId)
  } catch {
    if (version === detailVersion) {
      statusTransitionError.value = (reason ? reason + ' ' : '') + '无法确认最新状态，请重新获取工单后再操作。'
    }
  } finally {
    if (version === detailVersion) updatingStatus.value = false
  }
}

async function loadComments(
  page = 1,
  append = false,
  ticketId = Number(route.params.ticketId)
) {

  if (append) {
    if (loadingMoreComments.value) return
    loadingMoreComments.value = true
  } else {
    if (commentsLoading.value) return
    commentsLoading.value = true
  }

  const version = detailVersion
  commentsLoadError.value = ''
  // 记录本次请求参数，失败后用于重试
  commentsErrorPage.value = page
  commentsErrorAppend.value = append
  try {

    const response = await getTicketComments(
      ticketId,
      page,
      20,
      archivedMode.value
    )

    if (version !== detailVersion || ticketId !== Number(route.params.ticketId)) {
      return
    }

    const data = response.data

    comments.value = append
      ? [...comments.value, ...data.items]
      : data.items

    commentTotal.value = data.total
    commentPage.value = data.page
    commentTotalPages.value = data.total_pages

  } catch (error) {

    console.error('查询评论失败：', error)

    if (version === detailVersion && ticketId === Number(route.params.ticketId)) {
      commentsLoadError.value = '评论加载失败，请重试'
    }

  } finally {

    if (version === detailVersion && ticketId === Number(route.params.ticketId)) {

      if (append) {
        loadingMoreComments.value = false
      } else {
        commentsLoading.value = false
      }

    }

  }
}


const guidanceNotice = ref('')
const commentBox = ref<HTMLTextAreaElement | null>(null)

function onBasicUpdated(updated: TicketRead) {
  if (ticket.value?.id !== updated.id || updated.id !== Number(route.params.ticketId)) return
  ticket.value = { ...ticket.value, ...updated, workflow_revision: updated.workflow_revision ?? ticket.value?.workflow_revision }
  guidanceNotice.value = ''
  void loadHistories(1, false, updated.id)
}

function onPriorityUpdated(updated: TicketRead) {
  if (ticket.value?.id !== updated.id || updated.id !== Number(route.params.ticketId)) return
  ticket.value = { ...ticket.value, ...updated, workflow_revision: updated.workflow_revision ?? ticket.value?.workflow_revision }
  guidanceNotice.value = ''
  void loadHistories(1, false, updated.id)
}

function onUrgeUpdated(updated: TicketRead) {
  if (ticket.value?.id !== updated.id || updated.id !== Number(route.params.ticketId)) return
  ticket.value = { ...ticket.value, ...updated, workflow_revision: updated.workflow_revision ?? ticket.value?.workflow_revision }
  void loadHistories(1, false, updated.id)
}

function acceptGuidance(updated: TicketRead) {
  if (ticket.value?.id !== updated.id || updated.id !== Number(route.params.ticketId)) return
  ticket.value = { ...ticket.value, ...updated, workflow_revision: updated.workflow_revision ?? ticket.value?.workflow_revision }
  guidanceNotice.value = '已采纳建议，工单和操作历史已更新。'
  void loadHistories(1, false, updated.id)
}

function insertDraft(id: number, text: string) {
  if (ticket.value?.id !== id || ticket.value.status === 'CLOSED' || submittingComment.value) return
  const combined = commentContent.value ? commentContent.value + '\n\n' + text : text
  if (combined.length > 5000) return
  commentContent.value = combined
  commentSubmitError.value = ''
  commentBox.value?.focus({ preventScroll: true })
  commentBox.value?.scrollIntoView?.({ block: 'center', behavior: 'smooth' })
}

async function submitComment() {

  if (readOnly.value) return
  const content = commentContent.value.trim()

  if (!content) {
    return
  }

  const ticketId = Number(route.params.ticketId)

  if (!Number.isSafeInteger(ticketId) || ticketId <= 0) {
    return
  }

  if (content.length > 5000) {
    commentSubmitError.value =
      '评论不能超过 5000 个字符'

    return
  }

  submittingComment.value = true
  commentSubmitError.value = ''

  try {

    await createTicketComment(
      ticketId,
      { content }
    )

    // 防止切换工单后旧请求影响新页面
    if (ticketId !== Number(route.params.ticketId)) {
      return
    }

    commentContent.value = ''

    // 重新加载第一页评论
    await loadComments(1, false, ticketId)

  } catch (error) {

    if (ticketId !== Number(route.params.ticketId)) {
      return
    }

    console.error('提交评论失败：', error)

    const apiError = error as {
      response?: {
        status?: number
        data?: {
          detail?: string
        }
      }
    }

    if (apiError.response?.status === 409) {

      commentSubmitError.value =
        '工单已关闭，不允许新增评论'

    } else {

      commentSubmitError.value =
        apiError.response?.data?.detail ||
        '评论提交失败，请重试'

    }

  } finally {

    if (ticketId === Number(route.params.ticketId)) {
      submittingComment.value = false
    }

  }
}


async function loadHistories(
  page = 1,
  append = false,
  ticketId = Number(route.params.ticketId)
) {

  // 状态更新后的第一页优先于任何较早的请求，包括尚未完成的翻页。
  if (append && (loadingMoreHistories.value || historiesLoading.value)) return
  const version = ++historyVersion
  loadingMoreHistories.value = append
  historiesLoading.value = !append

  historiesError.value = ''

  historiesErrorPage.value = page
  historiesErrorAppend.value = append

  try {

    const response = await getTicketHistories(
      ticketId,
      page,
      20,
      true,
      archivedMode.value
    )

    if (version !== historyVersion || ticketId !== Number(route.params.ticketId)) {
      return
    }

    const data = response.data

    // 翻页期间若出现新记录，下一页可能包含上一页的末尾条目。
    if (append) {
      const existing = new Set(histories.value.map(item => item.id))
      histories.value.push(...data.items.filter(item => !existing.has(item.id)))
    } else {
      histories.value = data.items
    }

    historyTotal.value = data.total
    historyPage.value = data.page
    historyTotalPages.value = data.total_pages

  } catch (error) {

    if (version !== historyVersion || ticketId !== Number(route.params.ticketId)) {
      return
    }

    console.error('查询操作历史失败：', error)

    historiesError.value = '操作历史加载失败，请重试'

  } finally {

    if (version === historyVersion && ticketId === Number(route.params.ticketId)) {

      if (append) {
        loadingMoreHistories.value = false
      } else {
        historiesLoading.value = false
      }

    }

  }

}


/* =====================================
   工单附件功能
===================================== */

// 查询工单附件
async function loadAttachments(
  page = 1,
  append = false,
  ticketId = Number(route.params.ticketId)
) {

  if (append) {
    if (loadingMoreAttachments.value) return
    loadingMoreAttachments.value = true
  } else {
    if (attachmentsLoading.value) return
    attachmentsLoading.value = true
  }

  attachmentsError.value = ''

  // 记录本次请求参数，失败后用于准确重试
  attachmentsErrorPage.value = page
  attachmentsErrorAppend.value = append

  try {
    const response = await getTicketAttachments(
      ticketId,
      page,
      20
    )

    // 防止切换工单后旧请求覆盖新数据
    if (ticketId !== Number(route.params.ticketId)) {
      return
    }

    const data = response.data

    attachments.value = append
      ? [...attachments.value, ...data.items]
      : data.items

    attachmentTotal.value = data.total
    attachmentPage.value = data.page
    attachmentTotalPages.value = data.total_pages

  } catch (error) {
    if (ticketId !== Number(route.params.ticketId)) {
      return
    }

    console.error('查询附件失败：', error)
    attachmentsError.value = '附件加载失败，请稍后重试。'

  } finally {
    if (ticketId === Number(route.params.ticketId)) {
      if (append) {
        loadingMoreAttachments.value = false
      } else {
        attachmentsLoading.value = false
      }
    }
  }
}


// 文件大小格式化
function formatFileSize(size: number): string {
  if (size < 1024) {
    return `${size} B`
  }

  if (size < 1024 * 1024) {
    return `${(size / 1024).toFixed(1)} KB`
  }

  return `${(size / (1024 * 1024)).toFixed(2)} MB`
}


// 判断当前用户是否可以删除附件
function canDeleteAttachment(
  attachment: TicketAttachmentRead
): boolean {
  const user = authStore.user

  if (!user) {
    return false
  }

  // 管理员可以删除所有附件
  if (user.role_code === 'ADMIN') {
    return true
  }

  // 其他角色只能删除自己上传的附件
  return attachment.uploader_id === user.id
}


// 上传附件
async function handleAttachmentUpload(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]

  if (!file) {
    return
  }

  // 清空 input，允许重复选择同一个文件
  input.value = ''

  const ticketId = Number(route.params.ticketId)

  if (
    !ticket.value ||
    !Number.isSafeInteger(ticketId) ||
    ticketId <= 0
  ) {
    return
  }

  // 已关闭工单不允许上传
  if (ticket.value.status === 'CLOSED') {
    attachmentActionError.value =
      '工单已关闭，不允许上传附件。'
    return
  }

  // 文件大小验证
  const MAX_FILE_SIZE = 10 * 1024 * 1024

  if (file.size === 0) {
    attachmentActionError.value = '不能上传空文件。'
    return
  }

  if (file.size > MAX_FILE_SIZE) {
    attachmentActionError.value = '文件大小不能超过 10MB。'
    return
  }

  // 文件扩展名验证
  const allowedExtensions = [
    '.png',
    '.jpg',
    '.jpeg',
    '.pdf',
    '.txt'
  ]

  const extension = file.name
    .slice(file.name.lastIndexOf('.'))
    .toLowerCase()

  if (!allowedExtensions.includes(extension)) {
    attachmentActionError.value =
      '仅支持 PNG、JPG、JPEG、PDF 和 TXT 文件。'
    return
  }

  uploadingAttachment.value = true
  attachmentActionError.value = ''
  attachmentSuccess.value = ''

  try {
    await uploadTicketAttachment(ticketId, file)

    if (ticketId !== Number(route.params.ticketId)) {
      return
    }

    attachmentSuccess.value = '附件上传成功。'

    // 上传成功后重新加载第一页
    await loadAttachments(1, false, ticketId)

  } catch (error) {
    if (ticketId !== Number(route.params.ticketId)) {
      return
    }

    console.error('上传附件失败：', error)

    const apiError = error as {
      response?: {
        status?: number
      }
      message?: string
    }

    switch (apiError.response?.status) {
      case 403:
        attachmentActionError.value =
          '当前账号没有上传附件的权限。'
        break
      case 404:
        attachmentActionError.value = '工单不存在。'
        break
      case 409:
        attachmentActionError.value =
          '工单已关闭，不允许上传附件。'
        break
      case 413:
        attachmentActionError.value = '文件超过 10MB 限制。'
        break
      case 415:
        attachmentActionError.value =
          '不支持该文件类型或文件格式不正确。'
        break
      case 422:
        attachmentActionError.value =
          '文件内容无效，请检查文件。'
        break
      default:
        attachmentActionError.value =
          apiError.message || '附件上传失败，请稍后重试。'
    }

  } finally {
    if (ticketId === Number(route.params.ticketId)) {
      uploadingAttachment.value = false
    }
  }
}


// 下载附件；同一时间只允许一个下载请求，避免状态互相覆盖
async function handleAttachmentDownload(
  attachment: TicketAttachmentRead
) {
  if (downloadingAttachmentId.value !== null) {
    return
  }

  const ticketId = Number(route.params.ticketId)
  downloadingAttachmentId.value = attachment.id
  attachmentActionError.value = ''

  try {
    const response = await downloadTicketAttachment(attachment.id)

    if (ticketId !== Number(route.params.ticketId)) {
      return
    }

    const blob = new Blob(
      [response.data],
      { type: attachment.content_type }
    )

    const downloadUrl = window.URL.createObjectURL(blob)
    const link = document.createElement('a')

    link.href = downloadUrl
    link.download = attachment.original_filename

    document.body.appendChild(link)
    link.click()
    document.body.removeChild(link)

    window.setTimeout(() => {
      window.URL.revokeObjectURL(downloadUrl)
    }, 1000)

  } catch (error) {
    if (ticketId !== Number(route.params.ticketId)) {
      return
    }

    console.error('下载附件失败：', error)
    attachmentActionError.value =
      '附件下载失败，请检查附件是否存在或稍后重试。'

  } finally {
    if (ticketId === Number(route.params.ticketId)) {
      downloadingAttachmentId.value = null
    }
  }
}


// 删除附件
async function handleAttachmentDelete(
  attachment: TicketAttachmentRead
) {
  if (!canDeleteAttachment(attachment)) {
    return
  }

  if (deletingAttachmentId.value !== null) {
    return
  }

  const confirmed = window.confirm(
    `确定要删除附件「${attachment.original_filename}」吗？`
  )

  if (!confirmed) {
    return
  }

  const ticketId = Number(route.params.ticketId)
  deletingAttachmentId.value = attachment.id
  attachmentActionError.value = ''
  attachmentSuccess.value = ''

  try {
    await deleteTicketAttachment(attachment.id)

    if (ticketId !== Number(route.params.ticketId)) {
      return
    }

    attachmentSuccess.value = '附件删除成功。'

    // 删除成功后重新加载第一页
    await loadAttachments(1, false, ticketId)

  } catch (error) {
    if (ticketId !== Number(route.params.ticketId)) {
      return
    }

    console.error('删除附件失败：', error)

    const apiError = error as {
      response?: {
        status?: number
      }
      message?: string
    }

    switch (apiError.response?.status) {
      case 403:
        attachmentActionError.value =
          '当前账号没有删除该附件的权限。'
        break
      case 404:
        attachmentActionError.value =
          '附件不存在，或者已经被删除。'
        break
      default:
        attachmentActionError.value =
          apiError.message || '附件删除失败，请稍后重试。'
    }

  } finally {
    if (ticketId === Number(route.params.ticketId)) {
      deletingAttachmentId.value = null
    }
  }
}


function formatHistoryValue(value: unknown): string {

  if (value === null || value === undefined) {
    return '无'
  }

  if (typeof value === 'string') {
    return value
  }

  if (
    typeof value === 'number' ||
    typeof value === 'boolean'
  ) {
    return String(value)
  }

  return JSON.stringify(value, null, 2)

}


function historyActionLabel(
  action: string,
  field: string,
  previous: unknown
): string {

  if (action === 'ASSIGN') {

    if (field === 'assignee_id') {
      return previous == null ? '分配负责人' : '转派工单'
    }

    if (field === 'status') {
      return '自动更新工单状态'
    }

  }

  const labels: Record<string, string> = {
    URGE: '催办工单',
    CREATE: '创建工单',
    UPDATE: '修改工单',
    STATUS_CHANGE: '状态变更',
    TICKET_DELETED: '逻辑删除工单',
    ASSIGN: '分配工单'
  }

  return labels[action] ?? action

}


function historyFieldLabel(field: string): string {

  const labels: Record<string, string> = {
    ticket: '工单',
    title: '标题',
    description: '问题描述',
    priority: '优先级',
    status: '状态',
    category_id: '工单分类',
    assignee_id: '负责人',
    deleted_at: '删除时间'
  }

  return labels[field] ?? field

}

// ==================================
// 2. 状态中文映射
// ==================================

const statusLabels: Record<TicketStatus, string> = {
  OPEN: '待处理',
  ASSIGNED: '已分配',
  IN_PROGRESS: '处理中',
  RESOLVED: '已解决',
  CLOSED: '已关闭'
}

// 优先级中文映射
const priorityLabels: Record<TicketPriority, string> = {
  LOW: '低',
  NORMAL: '普通',
  HIGH: '高'
}

// ==================================
// 根据后端规则计算当前用户可执行的状态操作
// ==================================

interface StatusTransitionAction {
  status: TicketStatus
  label: string
  description: string
}

const availableStatusActions = computed<StatusTransitionAction[]>(() => {
  const currentTicket = ticket.value
  const currentUser = authStore.user

  if (!currentTicket || !currentUser || readOnly.value || statusNeedsRefresh.value) {
    return []
  }

  // 必须与后端 VALID_STATUS_TRANSITIONS 保持一致。
  // OPEN -> ASSIGNED 由管理员分配接口完成，不通过状态接口执行。
  const validTransitions: Record<TicketStatus, TicketStatus[]> = {
    OPEN: [],
    ASSIGNED: ['IN_PROGRESS'],
    IN_PROGRESS: ['RESOLVED'],
    RESOLVED: ['CLOSED', 'IN_PROGRESS'],
    CLOSED: []
  }

  const candidates = validTransitions[currentTicket.status]
  let allowedTargets: TicketStatus[] = []

  if (currentUser.role_code === 'ADMIN') {
    // ADMIN 可以执行所有合法状态转换。
    allowedTargets = candidates
  } else if (
    currentUser.role_code === 'AGENT' &&
    currentTicket.assignee_id === currentUser.id
  ) {
    // AGENT 只能处理分配给自己的工单，且只能开始处理或标记解决。
    allowedTargets = candidates.filter(target =>
      (currentTicket.status === 'ASSIGNED' && target === 'IN_PROGRESS') ||
      (currentTicket.status === 'IN_PROGRESS' && target === 'RESOLVED')
    )
  } else if (
    currentUser.role_code === 'USER' &&
    currentTicket.creator_id === currentUser.id
  ) {
    // USER 只能操作自己创建的工单：确认关闭或重新打开已解决工单。
    allowedTargets = candidates.filter(target =>
      currentTicket.status === 'RESOLVED' &&
      (target === 'CLOSED' || target === 'IN_PROGRESS')
    )
  }

  return allowedTargets.map(status => {
    if (currentTicket.status === 'RESOLVED' && status === 'IN_PROGRESS') {
      return {
        status,
        label: '重新打开工单',
        description: '问题仍未解决，重新将工单交回处理流程。'
      }
    }

    const actionDetails: Record<TicketStatus, { label: string; description: string }> = {
      OPEN: {
        label: '待处理',
        description: '等待管理员分配处理人员。'
      },
      ASSIGNED: {
        label: '已分配',
        description: '工单已分配给处理人员。'
      },
      IN_PROGRESS: {
        label: '开始处理',
        description: '将工单标记为处理中。'
      },
      RESOLVED: {
        label: '标记为已解决',
        description: '处理完成后，将工单标记为已解决。'
      },
      CLOSED: {
        label: '确认关闭',
        description: '确认问题已经解决并关闭工单。'
      }
    }

    return {
      status,
      ...actionDetails[status]
    }
  })
})

// ==================================
// 操作历史展示辅助函数
// ==================================

interface HistoryDisplayField {
  key: string
  label: string
  value: string
}

// 判断是否为普通对象
function isRecord(
  value: unknown
): value is Record<string, unknown> {
  return (
    typeof value === 'object' &&
    value !== null &&
    !Array.isArray(value)
  )
}

// 根据字段类型转换为用户友好的文字
function formatHistoryFieldValue(
  field: string,
  value: unknown
): string {

  if (value === null || value === undefined) {
    return field === 'assignee_id' ? '未分配' : '—'
  }

  // 状态转换为中文
  if (field === 'status' && typeof value === 'string') {
    return statusLabels[value as TicketStatus] ?? value
  }

  // 优先级转换为中文
  if (field === 'priority' && typeof value === 'string') {
    return priorityLabels[value as TicketPriority] ?? value
  }

  // 分类 ID
  if (field === 'category_id') {
    return `分类 #${value}`
  }

  // 负责人 ID
  if (field === 'assignee_id') {
    return getAssigneeLabel(Number(value))
  }

  if (
    typeof value === 'string' ||
    typeof value === 'number' ||
    typeof value === 'boolean'
  ) {
    return String(value)
  }

  return JSON.stringify(value)
}

// 将创建工单记录转换成可展示的字段列表
function getCreateHistoryFields(
  value: unknown
): HistoryDisplayField[] {

  if (!isRecord(value)) {
    return []
  }

  const fieldDefinitions = [
    { key: 'title', label: '工单标题' },
    { key: 'ticket_no', label: '工单编号' },
    { key: 'status', label: '工单状态' },
    { key: 'priority', label: '工单优先级' },
    { key: 'category_id', label: '工单分类' }
  ]

  return fieldDefinitions
    .filter(field => value[field.key] !== undefined)
    .map(field => ({
      ...field,
      value: formatHistoryFieldValue(
        field.key,
        value[field.key]
      )
    }))
}



// ==================================
// 3. 格式化时间
// ==================================

function formatDate(value: string) {
  const date = ticketDate(value)

  if (Number.isNaN(date.getTime())) {
    return value
  }

  return date.toLocaleString('zh-CN')
}

// ==================================
// 4. 获取工单详情
// ==================================


async function removeTicket() {
  const current = ticket.value
  if (!current || readOnly.value || authStore.user?.role_code !== 'ADMIN' ||
      !confirmDelete.value || deletingTicket.value || editingBasic.value || assigning.value || updatingStatus.value ||
      staffSaving.value || submittingComment.value || uploadingAttachment.value || deletingAttachmentId.value !== null) return
  const version = detailVersion
  deletingTicket.value = true
  deleteError.value = ''
  try {
    await deleteTicket(current.id)
    if (version !== detailVersion) return
    deleteCommitted.value = true
    confirmDelete.value = false
    await router.push({ name: 'ticket-detail', params: { ticketId: String(current.id) }, query: { archived: 'true' } })
  } catch {
    if (version === detailVersion) deleteError.value = '无法确认删除结果。可以重试，或前往已删除工单列表核对。'
  } finally {
    if (version === detailVersion) deletingTicket.value = false
  }
}

async function loadTicket() {
  detailVersion++
  deleteCommitted.value = false
  confirmDelete.value = false
  deletingTicket.value = false
  deleteError.value = ''
  staffSaving.value = false
  editingBasic.value = false
  agents.value = []
  agentsLoading.value = false
  historyVersion++
  statusNeedsRefresh.value = false

  const version = detailVersion
  const ticketId = Number(route.params.ticketId)

  if (!Number.isSafeInteger(ticketId) || ticketId <= 0) {
    ticket.value = null
    errorMessage.value = '工单编号无效'
    loading.value = false
    return
  }

  loading.value = true
  errorMessage.value = ''

  guidanceNotice.value = ''
  // 清空上一张工单的数据
  ticket.value = null

  comments.value = []

commentTotal.value = 0
commentPage.value = 1
commentTotalPages.value = 0

// 清理评论错误
commentsLoadError.value = ''
commentSubmitError.value = ''

// 清理评论加载状态
commentsLoading.value = false
loadingMoreComments.value = false

// 清理评论提交状态
submittingComment.value = false
commentsErrorPage.value = 1
commentsErrorAppend.value = false
// 切换工单时清空评论草稿
commentContent.value = ''

  histories.value = []
  showAllHistories.value = false
  historyTotal.value = 0
  historyPage.value = 1
  historyTotalPages.value = 0
  historiesLoading.value = false
  historiesError.value = ''
  // 重置操作历史分页和重试状态
  loadingMoreHistories.value = false
  historiesErrorPage.value = 1
  historiesErrorAppend.value = false



  assigning.value = false
  assignmentError.value = ''
  assignmentSuccess.value = ''

  pendingStatus.value = null

  pendingWorkflow.value = null
  updatingStatus.value = false
  statusTransitionError.value = ''
  statusTransitionSuccess.value = ''

  // 清理上一张工单的附件状态
  attachments.value = []
  attachmentTotal.value = 0
  attachmentPage.value = 1
  attachmentTotalPages.value = 0
  attachmentsLoading.value = false
  loadingMoreAttachments.value = false
  uploadingAttachment.value = false
  downloadingAttachmentId.value = null
  deletingAttachmentId.value = null
  attachmentsError.value = ''
  attachmentActionError.value = ''
  attachmentSuccess.value = ''
  attachmentsErrorPage.value = 1
  attachmentsErrorAppend.value = false

  try {

    const response = await getTicket(ticketId, archivedMode.value)

    // 防止旧请求覆盖新工单
    if (version !== detailVersion || ticketId !== Number(route.params.ticketId)) {
      return
    }

    ticket.value = response.data

    selectedAssigneeId.value =
      response.data.assignee_id ?? ''

    if (!readOnly.value) void loadAgents()

    void loadComments(1, false, ticketId)

    void loadHistories(1, false, ticketId)

    if (!readOnly.value) void loadAttachments(1, false, ticketId)

  } catch (error) {

    if (version !== detailVersion || ticketId !== Number(route.params.ticketId)) {
      return
    }

    console.error('获取工单详情失败：', error)

    errorMessage.value =
      '工单不存在，或者当前账号没有查看权限。'

  } finally {

    // 只有当前工单的请求可以结束加载状态
    if (version === detailVersion && ticketId === Number(route.params.ticketId)) {
      loading.value = false
    }

  }
}


// ==================================
// 5. 返回工单列表
// ==================================

function goBack() {

  if (authStore.user?.role_code === 'USER') {

    router.push({ name: 'my-tickets' })

  } else {

    router.push({ name: 'tickets', ...((archivedMode.value || deleteCommitted.value) ? { query: { archived: 'true' } } : {}) })

  }

}

// ==================================
// 6. 监听工单 ID，自动加载工单详情
// ==================================

watch(
  () => [route.params.ticketId, archivedMode.value],
  () => {
    void loadTicket()
  },
  {
    immediate: true
  }
)

</script>

<template>
  <section class="detail-page">

    <!-- 页面标题 -->
    <div class="page-heading">

      <div>
        <h2>工单概览</h2>
        <p>查看工单基本信息和处理情况</p>
      </div>

      <button
        type="button"
        class="back-button"
        @click="goBack"
      >
        返回工单列表
      </button>

    </div>

    <!-- 加载状态 -->
    <div v-if="loading" class="state-card">
      正在加载工单详情……
    </div>

    <!-- 错误状态 -->
    <div v-else-if="errorMessage" class="state-card error">
      {{ errorMessage }}

      <button @click="loadTicket">
        重新加载
      </button>
    </div>

    <!-- 正常显示 -->
    <template v-else-if="ticket">

      <div v-if="readOnly" class="detail-card archive-notice" role="status">
        <strong>已删除工单 · 只读</strong>
        <p>{{ ticket.deleted_at ? '删除时间：' + formatDate(ticket.deleted_at) + '。' : '删除已提交；请返回归档列表核对。' }}可查看基本信息、评论与操作历史；附件及内部协作不开放。</p>
      </div>
      <div v-else-if="authStore.user?.role_code === 'ADMIN'" class="detail-card">
        <div class="card-header">
          <div><h3>工单管理</h3><p>删除后保留历史记录，但不能恢复或继续处理。</p></div>
          <button type="button" class="archive-delete-button"
            :disabled="deletingTicket || editingBasic || assigning || updatingStatus || staffSaving || submittingComment || uploadingAttachment || deletingAttachmentId !== null"
            @click="confirmDelete = true">删除工单</button>
        </div>
        <div v-if="confirmDelete" class="status-confirmation">
          <p>确定逻辑删除 <strong>{{ ticket.ticket_no }}</strong> 吗？</p>
          <div class="status-confirmation-actions">
            <button type="button" class="status-cancel-button" :disabled="deletingTicket" @click="confirmDelete = false">取消</button>
            <button type="button" class="archive-delete-button"
              :disabled="deletingTicket || editingBasic || assigning || updatingStatus || staffSaving || submittingComment || uploadingAttachment || deletingAttachmentId !== null"
              @click="removeTicket">{{ deletingTicket ? '正在删除…' : '确认删除' }}</button>
          </div>
        </div>
        <p v-if="deleteError" role="alert" class="status-transition-error">{{ deleteError }}</p>
      </div>

      <!-- 管理员负责人分配区域 -->
      <div
        v-if="!readOnly && authStore.user?.role_code === 'ADMIN'"
        class="detail-card"
      >
      
        <div class="card-header">
          <h3>负责人分配</h3>
        </div>
      
        <div class="assignment-section">
      
          <!-- 当前负责人 -->
          <div class="assignment-current">
            <label>当前负责人：</label>
      
            <strong>
              {{ getAssigneeLabel(ticket.assignee_id) }}
            </strong>
          </div>
      
          <!-- 只有待处理且未分配的工单允许分配 -->
          <template
            v-if="
              ticket.status === 'OPEN' &&
              ticket.assignee_id === null
            "
          >
      
            <div v-if="agentsLoading">
              正在加载处理人员……
            </div>
      
            <div v-else class="assignment-form">
      
              <label for="assignee-select">
                选择处理人员
              </label>
      
              <select
                id="assignee-select"
                v-model.number="selectedAssigneeId"
                :disabled="editingBasic || staffSaving || assigning || statusNeedsRefresh || updatingStatus"
              >
      
                <option value="">
                  请选择处理人员
                </option>
      
                <option
                  v-for="agent in agents"
                  :key="agent.id"
                  :value="agent.id"
                >
                  {{ agent.display_name }}
                  （{{ agent.username }}）
                </option>
      
              </select>
      
              <button
                type="button"
                class="assign-button"
                :disabled="
                  editingBasic || staffSaving || assigning || statusNeedsRefresh || updatingStatus ||
                  selectedAssigneeId === '' ||
                  agents.length === 0
                "
                @click="submitAssignment"
              >
                {{ assigning ? '分配中……' : '分配负责人' }}
              </button>
      
            </div>
      
            <p
              v-if="!agentsLoading && agents.length === 0"
              class="assignment-error"
            >
              暂无可分配的处理人员。
            </p>
      
          </template>
      
          <TicketReassignment
            v-else-if="ticket.assignee_id !== null && ['ASSIGNED', 'IN_PROGRESS'].includes(ticket.status) && !statusNeedsRefresh"
            :key="`${ticket.id}:${ticket.status}:${ticket.assignee_id}:${ticket.workflow_revision}`"
            :owner="ticket.assignee_id"
            :owner-label="getAssigneeLabel(ticket.assignee_id)"
            :status-label="statusLabels[ticket.status]"
            :agents="agents"
            :loading="agentsLoading"
            :busy="assigning"
            :locked="editingBasic || staffSaving || updatingStatus || !!pendingStatus"
            @confirm="submitReassignment"
            @reload="loadAgents"
            @reset="resetAssignmentFeedback"
          />
          <div v-else class="assignment-notice">
            {{ statusNeedsRefresh ? '请先核对最新工单状态。' : '当前工单状态不支持转派。' }}
          </div>
      
          <!-- 错误提示 -->
          <p
            v-if="assignmentError"
            class="assignment-error" role="alert"
          >
            {{ assignmentError }}
          </p>
      
          <!-- 成功提示 -->
          <p
            v-if="assignmentSuccess"
            class="assignment-success" role="status"
          >
            {{ assignmentSuccess }}
          </p>
      
        </div>
      
      </div>

      <!-- 工单基本信息 -->
      <div class="detail-card">
        
        <div class="card-header">
          <div>
            <h3>{{ ticket.title }}</h3>
            <p>{{ ticket.ticket_no }} <TicketUrgeBadge :count="ticket.urge_count" :status="ticket.status" /></p>
          </div>

          <span
            class="status-badge"
            :class="'status-' + ticket.status.toLowerCase()"
          >
            {{ statusLabels[ticket.status] }}
          </span>
        </div>

        <div class="detail-content">

          <div class="info-grid">

            <div class="info-item">
              <label>工单编号</label>
              <span>{{ ticket.ticket_no }}</span>
            </div>

            <div class="info-item">
              <label>工单优先级</label>
              <span
                class="priority-badge"
                :class="'priority-' + ticket.priority.toLowerCase()"
              >
                {{ priorityLabels[ticket.priority] }}
              </span>
            </div>

            <div class="info-item">
              <label>工单分类 ID</label>
              <span>{{ ticket.category_id }}</span>
            </div>

            <div class="info-item">
              <label>创建人 ID</label>
              <span>{{ ticket.creator_id }}</span>
            </div>

            <div class="info-item">
              <label>负责人 ID</label>
              <span>
                {{ ticket.assignee_id ?? '暂未分配' }}
              </span>
            </div>

            <div class="info-item">
              <label>创建时间</label>
              <span>{{ formatDate(ticket.created_at) }}</span>
            </div>

            <div class="info-item">
              <label>更新时间</label>
              <span>{{ formatDate(ticket.updated_at) }}</span>
            </div>

          </div>

          <div class="description-section">

            <h4>问题描述</h4>

            <p>{{ ticket.description }}</p>

          </div>

          <TicketEditPanel
            v-if="canEditBasic"
            :key="ticket.id"
            :ticket="ticket"
            :allow-priority="authStore.user?.role_code === 'USER'"
            :locked="staffSaving || assigning || updatingStatus || !!pendingStatus || statusNeedsRefresh || deletingTicket || confirmDelete"
            @editing-change="editingBasic = $event"
            @updated="onBasicUpdated"
          />

        </div>

      </div>

      <TicketStaffPanel
        v-if="!readOnly && (authStore.user?.role_code === 'ADMIN' ||
          (authStore.user?.role_code === 'AGENT' && ticket.assignee_id === authStore.user.id))"
        :key="ticket.id" :ticket="ticket" :admin="authStore.user?.role_code === 'ADMIN'"
        :locked="editingBasic || assigning || updatingStatus || !!pendingStatus || statusNeedsRefresh"
        @saving="staffSaving = $event" @updated="onPriorityUpdated"
      />

      <TicketUrgePanel
        v-if="!readOnly && authStore.user?.role_code === 'USER' && authStore.user.id === ticket.creator_id"
        :key="ticket.id" :ticket="ticket" :blocked="editingBasic || updatingStatus || statusNeedsRefresh"
        @updated="onUrgeUpdated"
      />

      <RouterLink v-if="!readOnly && authStore.user?.role_code === 'ADMIN'"
        :to="{ name: 'ai-agent', query: { ticket: String(ticket.id) } }" class="agent-entry">
        在 AI 助手中{{ ticket.status === 'OPEN' ? '查看分配建议' : '查看工单' }} →
      </RouterLink>

      <p v-if="guidanceNotice" role="status" class="adoption-status">{{ guidanceNotice }}</p>
      <TicketGuidancePanel
        v-if="!readOnly && (authStore.user?.role_code === 'ADMIN' || authStore.user?.role_code === 'AGENT')"
        :ticket="ticket" :comment="commentContent"
        :locked="editingBasic || staffSaving || assigning || updatingStatus || submittingComment || statusNeedsRefresh"
        @updated="acceptGuidance" @insert="insertDraft"
      />

      <TicketKnowledgeCapture
        v-if="!readOnly && ['RESOLVED', 'CLOSED'].includes(ticket.status) && (
          authStore.user?.role_code === 'ADMIN' ||
          (authStore.user?.role_code === 'AGENT' && ticket.assignee_id === authStore.user.id)
        )"
        :key="`${ticket.id}:${ticket.status}`" :ticket-id="ticket.id" :can-review="authStore.user?.role_code === 'ADMIN'"
      />

      <!-- 工单状态流转 -->
      <div
        v-if="
          !readOnly && (availableStatusActions.length > 0 ||
          pendingStatus ||
          statusTransitionError ||
          statusTransitionSuccess)
        "
        class="detail-card"
      >
        <div class="card-header">
          <div>
            <h3>工单状态流转</h3>
            <p>根据当前工单状态和用户角色显示可执行操作</p>
          </div>

          <span
            class="status-badge"
            :class="'status-' + ticket.status.toLowerCase()"
          >
            {{ statusLabels[ticket.status] }}
          </span>
        </div>

        <div class="status-transition-section">
          <div
            v-if="availableStatusActions.length > 0"
            class="status-action-list"
          >
            <button
              v-for="action in availableStatusActions"
              :key="action.status"
              type="button"
              class="status-action-button"
              :title="action.description"
              :class="{
                'status-action-close': action.status === 'CLOSED',
                'status-action-reopen':
                  ticket.status === 'RESOLVED' && action.status === 'IN_PROGRESS'
              }"
              :disabled="editingBasic || staffSaving || updatingStatus || assigning"
              @click="requestStatusTransition(action.status)"
            >
              {{ action.label }}
            </button>
          </div>

          <p
            v-else-if="ticket.status === 'OPEN'"
            class="status-transition-hint"
          >
            当前工单尚未分配。请管理员先分配处理人员，之后才能开始状态流转。
          </p>

          <p
            v-else-if="ticket.status === 'CLOSED'"
            class="status-transition-hint"
          >
            工单已关闭，当前没有可执行的状态操作。
          </p>

          <p
            v-else-if="!statusTransitionSuccess && !statusTransitionError"
            class="status-transition-hint"
          >
            当前账号没有可执行的状态操作。
          </p>

          <!-- 状态变更二次确认 -->
          <div
            v-if="pendingStatus"
            class="status-confirmation"
          >
            <p>
              确认将工单状态从
              <strong>{{ statusLabels[pendingWorkflow?.status ?? ticket.status] }}</strong>
              修改为
              <strong>{{ statusLabels[pendingStatus] }}</strong>
              吗？
            </p>

            <div class="status-confirmation-actions">
              <button
                type="button"
                class="status-cancel-button"
                :disabled="editingBasic || staffSaving || updatingStatus || assigning"
                @click="cancelStatusTransition"
              >
                取消
              </button>

              <button
                type="button"
                class="status-confirm-button"
                :disabled="editingBasic || staffSaving || updatingStatus || assigning"
                @click="submitStatusTransition"
              >
                {{ updatingStatus ? '提交中……' : '确认变更' }}
              </button>
            </div>
          </div>

          <p
            v-if="statusTransitionError"
            class="status-transition-error"
            role="alert"
          >
            {{ statusTransitionError }}
            <button
              v-if="statusNeedsRefresh && !updatingStatus"
              type="button"
              class="status-cancel-button"
              @click="refreshAfterConflict()"
            >重新获取工单</button>
          </p>

          <p
            v-if="statusTransitionSuccess"
            class="status-transition-success"
            role="status"
          >
            {{ statusTransitionSuccess }}
          </p>
        </div>
      </div>

      <!-- 用户在工单解决后提交一次服务评价 -->
      <CustomerSatisfactionPanel
        v-if="!readOnly && authStore.user?.role_code === 'USER'"
        :ticket-id="ticket.id"
        :ticket-status="ticket.status"
      />

      <!-- 工单评论 -->
<div class="detail-card">

  <div class="card-header">
    <h3>工单评论</h3>
  </div>

  <div class="comment-section">

    <!-- 首次加载 -->
    <div v-if="commentsLoading && comments.length === 0">
      正在加载评论……
    </div>

    <!-- 加载失败 -->
    <div
      v-else-if="commentsLoadError && comments.length === 0"
      class="comment-error"
    >
      {{ commentsLoadError }}

      <button
        @click="loadComments(
          commentsErrorPage,
          commentsErrorAppend
        )"
      >
        重新加载
      </button>
    </div>

    <!-- 暂无评论 -->
    <div v-else-if="comments.length === 0">
      暂无评论
    </div>

    <!-- 评论列表 -->
    <template v-else>

      <div
        v-for="comment in comments"
        :key="comment.id"
        class="comment-item"
      >

        <div class="comment-header">

          <div class="comment-author">

            <strong>
              {{ comment.user_display_name }}
            </strong>

            <span class="comment-username">
              @{{ comment.username }}
            </span>

          </div>

          <time>
            {{ formatDate(comment.created_at) }}
          </time>

        </div>

        <p>{{ comment.content }}</p>

      </div>

    </template>

    <!-- 已有评论时的加载错误 -->
    <p
      v-if="commentsLoadError && comments.length > 0"
      class="comment-error"
    >
      {{ commentsLoadError }}

      <button
        @click="loadComments(
          commentsErrorPage,
          commentsErrorAppend
        )"
      >
        重试
      </button>
    </p>

    <!-- 加载更多 -->
    <button
      v-if="commentPage < commentTotalPages"
      :disabled="loadingMoreComments"
      @click="loadComments(commentPage + 1, true)"
    >
      {{ loadingMoreComments ? '加载中……' : '加载更多评论' }}
    </button>

    <p class="total-count">
      共 {{ commentTotal }} 条评论
    </p>

    <!-- 提交评论 -->
    <form v-if="!readOnly" @submit.prevent="submitComment">

      <textarea
          ref="commentBox"
          v-model="commentContent"
          maxlength="5000"
          rows="4"
          :placeholder="
            ticket.status === 'CLOSED'
              ? '工单已关闭，无法发表评论'
              : '请输入评论内容……'
          "
          :disabled="
            ticket.status === 'CLOSED' ||
            submittingComment
          "
          @input="commentSubmitError = ''"
        />

        <p
          v-if="commentSubmitError"
          class="comment-error"
          role="alert"
        >
          {{ commentSubmitError }}
        </p>

        <p
          v-if="ticket.status === 'CLOSED'"
          class="comment-closed-hint"
        >
          当前工单已关闭，评论区为只读状态。
        </p>

      <div class="comment-actions">

        <span>
          {{ commentContent.length }}/5000
        </span>

        <button
          type="submit"
          :disabled="
            !commentContent.trim() ||
            submittingComment ||
            ticket.status === 'CLOSED'
          "
        >
          {{ submittingComment ? '提交中……' : '发表评论' }}
        </button>

      </div>

    </form>

  </div>

</div>

      <!-- ==================================
           工单附件
      ================================== -->
      <div v-if="!readOnly" class="detail-card">
        <div class="card-header">
          <div>
            <h3>工单附件</h3>
            <p>上传、下载和管理工单相关文件</p>
          </div>

          <span class="attachment-count">
            共 {{ attachmentTotal }} 个附件
          </span>
        </div>

        <div class="attachment-section">
          <!-- 上传区域 -->
          <div class="attachment-upload-area">
            <div class="attachment-upload-info">
              <strong>上传附件</strong>
              <p>
                支持 PNG、JPG、JPEG、PDF、TXT，单个文件最大 10MB
              </p>
            </div>

            <input
              type="file"
              accept=".png,.jpg,.jpeg,.pdf,.txt"
              :disabled="
                uploadingAttachment ||
                ticket.status === 'CLOSED'
              "
              @change="handleAttachmentUpload"
            />

            <p
              v-if="ticket.status === 'CLOSED'"
              class="attachment-hint"
            >
              工单已关闭，不能上传新附件。
            </p>

            <p
              v-if="uploadingAttachment"
              class="attachment-hint"
            >
              正在上传附件，请稍候……
            </p>
          </div>

          <!-- 操作成功提示 -->
          <p
            v-if="attachmentSuccess"
            class="attachment-success"
            role="status"
          >
            {{ attachmentSuccess }}
          </p>

          <!-- 操作失败提示 -->
          <p
            v-if="attachmentActionError"
            class="attachment-error"
            role="alert"
          >
            {{ attachmentActionError }}
          </p>

          <!-- 首次加载 -->
          <div
            v-if="attachmentsLoading && attachments.length === 0"
            class="attachment-empty"
          >
            正在加载附件……
          </div>

          <!-- 加载失败 -->
          <div
            v-else-if="attachmentsError && attachments.length === 0"
            class="attachment-empty attachment-error"
          >
            {{ attachmentsError }}
            <button
              type="button"
              @click="loadAttachments(
                attachmentsErrorPage,
                attachmentsErrorAppend
              )"
            >
              重新加载
            </button>
          </div>

          <!-- 暂无附件 -->
          <div
            v-else-if="attachments.length === 0"
            class="attachment-empty"
          >
            <p>暂无附件</p>
            <span>上传文件后会显示在这里。</span>
          </div>

          <!-- 附件列表 -->
          <div v-else class="attachment-list">
            <div
              v-for="attachment in attachments"
              :key="attachment.id"
              class="attachment-item"
            >
              <div class="attachment-file-info">
                <div
                  class="attachment-file-icon"
                  :class="'file-type-' + (
                    attachment.original_filename
                      .split('.')
                      .pop()
                      ?.toLowerCase() || 'file'
                  )"
                >
                  <span>
                    {{
                      attachment.original_filename
                        .split('.')
                        .pop()
                        ?.toUpperCase() || 'FILE'
                    }}
                  </span>
                </div>
                <div class="attachment-file-details">
                  <strong>
                    {{ attachment.original_filename }}
                  </strong>

                  <div class="attachment-meta">
                    <span>
                      上传人：用户 #{{ attachment.uploader_id }}
                    </span>
                    <span>
                      {{ formatFileSize(attachment.file_size) }}
                    </span>
                    <span>
                      {{ formatDate(attachment.created_at) }}
                    </span>
                  </div>
                </div>
              </div>

              <div class="attachment-actions">
                <button
                  type="button"
                  class="attachment-download-button"
                  :disabled="downloadingAttachmentId !== null"
                  @click="handleAttachmentDownload(attachment)"
                >
                  {{
                    downloadingAttachmentId === attachment.id
                      ? '下载中……'
                      : '下载'
                  }}
                </button>

                <button
                  v-if="canDeleteAttachment(attachment)"
                  type="button"
                  class="attachment-delete-button"
                  :disabled="deletingAttachmentId !== null"
                  @click="handleAttachmentDelete(attachment)"
                >
                  {{
                    deletingAttachmentId === attachment.id
                      ? '删除中……'
                      : '删除'
                  }}
                </button>
              </div>
            </div>
          </div>

          <!-- 已有附件时的加载错误 -->
          <div
            v-if="attachmentsError && attachments.length > 0"
            class="attachment-error"
          >
            {{ attachmentsError }}
            <button
              type="button"
              @click="loadAttachments(
                attachmentsErrorPage,
                attachmentsErrorAppend
              )"
            >
              重试
            </button>
          </div>

          <!-- 加载更多 -->
          <button
            v-if="attachmentPage < attachmentTotalPages"
            type="button"
            class="attachment-more-button"
            :disabled="
              loadingMoreAttachments ||
              attachmentsLoading
            "
            @click="loadAttachments(attachmentPage + 1, true)"
          >
            {{
              loadingMoreAttachments
                ? '加载中……'
                : '加载更多附件'
            }}
          </button>
        </div>
      </div>

      <!-- 操作历史 -->
      <div class="detail-card">
        <div class="card-header">
          <h3>操作历史</h3>
        </div>

        <div class="history-section">

            <div v-if="historiesLoading && histories.length === 0">
                正在加载操作历史……
            </div>

            <div v-else-if="historiesError && histories.length === 0">
                {{ historiesError }}

                <button
                  type="button"
                  @click="loadHistories(
                    historiesErrorPage,
                    historiesErrorAppend
                  )"
                >
                  重新加载
                </button>
            </div>

            <div v-else-if="histories.length === 0">
                暂无操作历史
            </div>

            <div
              v-if="histories.length > 0 && historyTotal > 5"
              class="history-toolbar"
            >
              <span>最新记录在前</span>
              <button
                type="button"
                class="history-toggle-button"
                @click="showAllHistories = !showAllHistories"
              >
                {{ showAllHistories ? '收起历史' : `展开记录（已加载 ${histories.length} / ${historyTotal} 条）` }}
              </button>
            </div>

            <div
  v-for="history in visibleHistories"
  :key="history.id"
  class="history-item"
>

  <div class="history-marker"></div>

  <div class="history-content">

    <!-- 操作标题 -->
    <div class="history-heading">

      <strong>
        {{ historyActionLabel(history.action_type, history.field_name, history.old_value) }}
      </strong>

      <time>
        {{ formatDate(history.created_at) }}
      </time>

    </div>

    <!-- 操作人 -->
    <p class="history-operator">
      操作人：<span class="history-operator">
        {{ history.operator_display_name }}
        （{{ history.operator_username }}）
      </span>
    </p>

    <!-- 情况一：创建工单 -->
    <div
      v-if="history.action_type === 'CREATE'"
      class="history-create-card"
    >

      <h4>工单创建信息</h4>

      <div class="history-create-grid">

        <div
          v-for="field in getCreateHistoryFields(history.new_value)"
          :key="field.key"
          class="history-create-field"
        >

          <label>{{ field.label }}</label>

          <span>{{ field.value }}</span>

        </div>

      </div>

    </div>

    <div v-else-if="history.action_type === 'URGE'" class="history-change-card">
      <strong>催办原因</strong>
      <p class="urge-reason">{{ history.new_value }}</p>
    </div>

    <!-- 情况二：修改工单 -->
    <div v-else class="history-change-card">

      <p class="history-field">
        操作字段：
        {{ historyFieldLabel(history.field_name) }}
      </p>

      <div class="history-values">

        <div class="history-value-item">

          <label>修改前</label>

          <div class="history-value old-value">
            {{ formatHistoryFieldValue(
              history.field_name,
              history.old_value
            ) }}
          </div>

        </div>

        <div class="history-value-item">

          <label>修改后</label>

          <div class="history-value new-value">
            {{ formatHistoryFieldValue(
              history.field_name,
              history.new_value
            ) }}
          </div>

        </div>

      </div>

    </div>

  </div>

</div>

<p
  v-if="historiesError && histories.length > 0"
  class="history-error"
  role="alert"
>
  {{ historiesError }}

  <button
    type="button"
    @click="loadHistories(
      historiesErrorPage,
      historiesErrorAppend
    )"
  >
    重试
  </button>
</p>

            <button
              v-if="showAllHistories && historyPage < historyTotalPages"
              type="button"
              :disabled="loadingMoreHistories || historiesLoading"
              @click="loadHistories(historyPage + 1, true)"
            >
              {{
                loadingMoreHistories
                  ? '加载中……'
                  : '加载更早记录'
              }}
            </button>

            <p class="total-count">
                共 {{ historyTotal }} 条操作历史
            </p>

            </div>
      </div>

    </template>

  </section>
</template>

<style scoped>
.detail-card.archive-notice {
  padding: 16px 24px;
  border-left: 4px solid #b45309;
  box-sizing: border-box;
}
.archive-notice strong {
  display: block;
  font-size: 15px;
  line-height: 1.6;
}
.archive-notice p {
  margin: 6px 0 0;
  line-height: 1.7;
  overflow-wrap: anywhere;
}
@media (max-width: 520px) {
  .detail-card.archive-notice {
    padding: 14px 16px;
  }
}
.archive-delete-button {
  background: #fff; color: #b91c1c; border: 1px solid #fca5a5;
  padding: 10px 16px; border-radius: 8px; font: inherit; cursor: pointer;
}
.archive-delete-button:hover:not(:disabled) { background: #fef2f2; }
.archive-delete-button:disabled { opacity: .55; cursor: not-allowed; }

.urge-reason { white-space: pre-wrap; overflow-wrap: anywhere; margin: 6px 0 0; }
.adoption-status{margin:0;color:#067255;background:#e9faf3;padding:10px 16px;border-radius:10px}
.agent-entry{display:inline-flex;align-items:center;margin:12px 0;color:#285bc4;font-weight:600;text-decoration:none}

.detail-page {
  display: flex;
  flex-direction: column;
  gap: 24px;
}

.page-heading {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 16px;
}

.page-heading h2 {
  margin: 0;
  font-size: 24px;
  color: #1e293b;
}

.page-heading p {
  margin: 8px 0 0;
  color: #64748b;
  font-size: 14px;
}

.detail-card {
  background: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 14px;
  overflow: hidden;
  box-shadow: 0 2px 8px rgba(15, 23, 42, 0.04);
  transition:
    box-shadow 0.2s ease,
    border-color 0.2s ease;
}

.detail-card:hover {
  border-color: #cbd5e1;
  box-shadow: 0 8px 24px rgba(15, 23, 42, 0.06);
}

.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 16px;
  padding: 20px 24px;
  border-bottom: 1px solid #e2e8f0;
  background: #fbfdff;
}

.card-header h3 {
  margin: 0;
  font-size: 18px;
  font-weight: 650;
  color: #1e293b;
}

.card-header p {
  margin: 8px 0 0;
  font-size: 13px;
  color: #64748b;
  line-height: 1.6;
}

.card-header h3 {
  margin: 0;
  font-size: 18px;
  color: #1e293b;
}

.card-header p {
  margin: 8px 0 0;
  font-size: 13px;
  color: #64748b;
}

.detail-content {
  padding: 24px;
}

.info-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 24px;
}

.info-item {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.info-item label {
  font-size: 13px;
  color: #94a3b8;
}

.info-item span {
  font-size: 14px;
  color: #334155;
}

.description-section {
  margin-top: 32px;
  padding-top: 24px;
  border-top: 1px solid #e2e8f0;
}

.description-section h4 {
  margin: 0 0 12px;
  color: #1e293b;
}

.description-section p {
  margin: 0;
  color: #475569;
  font-size: 14px;
  line-height: 1.8;
  white-space: pre-wrap;
}

.status-badge,
.priority-badge {
  display: inline-block;
  width: fit-content;
  padding: 5px 10px;
  border-radius: 20px;
  font-size: 12px;
  font-weight: 600;
}

.status-open {
  background: #fff7ed;
  color: #ea580c;
}

.status-assigned {
  background: #eff6ff;
  color: #2563eb;
}

.status-in_progress {
  background: #f5f3ff;
  color: #7c3aed;
}

.status-resolved {
  background: #ecfdf5;
  color: #059669;
}

.status-closed {
  background: #f1f5f9;
  color: #64748b;
}

.priority-low {
  background: #f1f5f9;
  color: #64748b;
}

.priority-normal {
  background: #eff6ff;
  color: #2563eb;
}

.priority-high {
  background: #fef2f2;
  color: #dc2626;
}

.back-button {
  padding: 9px 16px;
  border: 1px solid #e2e8f0;
  border-radius: 6px;
  background: white;
  color: #334155;
  cursor: pointer;
}

.state-card {
  padding: 50px;
  text-align: center;
  background: white;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  color: #64748b;
}

.state-card.error {
  color: #dc2626;
}

.state-card button {
  display: block;
  margin: 16px auto 0;
  padding: 8px 16px;
  border: none;
  border-radius: 6px;
  background: #2563eb;
  color: white;
  cursor: pointer;
}

.placeholder {
  padding: 35px;
  text-align: center;
  color: #94a3b8;
  font-size: 14px;
}

@media (max-width: 760px) {
  .info-grid {
    grid-template-columns: 1fr;
  }

  .page-heading {
    align-items: flex-start;
    flex-direction: column;
  }
    .card-header {
    padding: 16px;
    align-items: flex-start;
    gap: 10px;
  }

  .detail-content,
  .comment-section,
  .history-section,
  .attachment-section,
  .status-transition-section,
  .assignment-section {
    padding: 18px 16px;
  }
}


/* ==================================
   工单状态流转
================================== */

.status-transition-section {
  padding: 24px;
}

.status-action-list {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
}

.status-action-button,
.status-confirm-button,
.status-cancel-button {
  padding: 10px 18px;
  border: 1px solid transparent;
  border-radius: 7px;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
  transition: background 0.15s ease, border-color 0.15s ease;
}

.status-action-button {
  background: #2563eb;
  color: white;
}

.status-action-button:hover:not(:disabled) {
  background: #1d4ed8;
}

.status-action-button.status-action-close {
  background: #dc2626;
}

.status-action-button.status-action-close:hover:not(:disabled) {
  background: #b91c1c;
}

.status-action-button.status-action-reopen {
  background: #fff7ed;
  border-color: #fed7aa;
  color: #c2410c;
}

.status-action-button.status-action-reopen:hover:not(:disabled) {
  background: #ffedd5;
}

.status-action-button:disabled,
.status-confirm-button:disabled,
.status-cancel-button:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}

.status-transition-hint {
  margin: 0;
  color: #64748b;
  font-size: 13px;
  line-height: 1.7;
}

.status-confirmation {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
  margin-top: 18px;
  padding: 16px;
  border: 1px solid #bfdbfe;
  border-radius: 8px;
  background: #eff6ff;
}

.status-confirmation p {
  margin: 0;
  color: #1e3a8a;
  font-size: 14px;
  line-height: 1.7;
}

.status-confirmation-actions {
  display: flex;
  gap: 10px;
}

.status-cancel-button {
  border-color: #cbd5e1;
  background: white;
  color: #475569;
}

.status-confirm-button {
  background: #2563eb;
  color: white;
}

.status-confirm-button:hover:not(:disabled) {
  background: #1d4ed8;
}

.status-transition-error,
.status-transition-success {
  margin: 14px 0 0;
  font-size: 13px;
  line-height: 1.6;
}

.status-transition-error {
  color: #dc2626;
}

.status-transition-success {
  color: #059669;
}

@media (max-width: 760px) {
  .status-confirmation {
    align-items: stretch;
    flex-direction: column;
  }

  .status-confirmation-actions {
    justify-content: flex-end;
  }
}

/* 评论区域 */

/* ==================================
   工单评论区域
================================== */

.comment-section {
  padding: 24px;
}

.comment-item {
  padding: 20px 0;
  border-bottom: 1px solid #e2e8f0;
}

.comment-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
}

.comment-author {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.comment-author strong {
  color: #1e293b;
  font-size: 14px;
}

.comment-username {
  padding: 3px 8px;
  border-radius: 20px;
  background: #f1f5f9;
  color: #64748b;
  font-size: 12px;
}

.comment-header time {
  flex-shrink: 0;
  color: #94a3b8;
  font-size: 12px;
}

.comment-item p {
  margin: 12px 0 0;
  padding: 12px 14px;
  border-radius: 8px;
  background: #f8fafc;
  color: #475569;
  font-size: 14px;
  line-height: 1.8;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.comment-section textarea {
  width: 100%;
  box-sizing: border-box;
  margin-top: 24px;
  padding: 12px;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  resize: vertical;
}

.comment-actions {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-top: 12px;
  color: #94a3b8;
  font-size: 12px;
}

.comment-actions button {
  padding: 9px 18px;
  border: none;
  border-radius: 6px;
  background: #2563eb;
  color: white;
  cursor: pointer;
}

.comment-actions button:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.comment-error {
  margin: 12px 0;
  color: #dc2626;
  font-size: 13px;
}



/* ==================================
   操作历史
================================== */

.history-section {
  padding: 24px;
}

.history-item {
  position: relative;
  display: flex;
  gap: 16px;
  padding-bottom: 28px;
}

/* 时间线圆点 */
.history-marker {
  flex-shrink: 0;
  width: 10px;
  height: 10px;
  margin-top: 5px;
  border-radius: 50%;
  background: #2563eb;
}

/* 历史记录主体 */
.history-content {
  flex: 1;
  min-width: 0;
}

/* 标题和时间 */
.history-heading {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 16px;
}

.history-heading strong {
  color: #1e293b;
  font-size: 15px;
}

.history-heading time {
  color: #94a3b8;
  font-size: 12px;
}

.history-operator {
  margin: 12px 0;
  color: #64748b;
  font-size: 13px;
}

/* 创建工单信息卡片 */
.history-create-card {
  margin-top: 14px;
  padding: 18px;
  background: #f8fafc;
  border-radius: 8px;
}

.history-create-card h4 {
  margin: 0 0 16px;
  font-size: 14px;
  color: #334155;
}

/* 创建信息网格 */
.history-create-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 18px;
}

.history-create-field {
  display: flex;
  flex-direction: column;
  gap: 7px;
  min-width: 0;
}

.history-create-field label,
.history-value-item label {
  font-size: 12px;
  color: #94a3b8;
}

.history-create-field span {
  font-size: 14px;
  color: #334155;
  overflow-wrap: anywhere;
}

/* 修改工单区域 */
.history-change-card {
  margin-top: 12px;
}

.history-field {
  margin: 0 0 12px;
  color: #64748b;
  font-size: 13px;
}
/* 操作历史加载错误 */
.history-error {
  margin: 14px 0;
  padding: 12px 14px;
  border: 1px solid #fecaca;
  border-radius: 8px;
  background: #fef2f2;
  color: #dc2626;
  font-size: 13px;
  line-height: 1.6;
}

.history-error button {
  margin-left: 10px;
  padding: 5px 12px;
  border: 1px solid #fecaca;
  border-radius: 6px;
  background: white;
  color: #dc2626;
  cursor: pointer;
}

.history-error button:hover {
  background: #fff1f2;
}
/* 修改前后 */
.history-values {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}

.history-value-item {
  min-width: 0;
}

.history-value {
  margin-top: 8px;
  padding: 13px;
  border-radius: 7px;
  font-size: 13px;
  overflow-wrap: anywhere;
  white-space: pre-wrap;
}

.old-value {
  background: #f8fafc;
  color: #64748b;
}

.new-value {
  background: #eff6ff;
  color: #1d4ed8;
}

/* 历史记录总数 */
.total-count {
  color: #94a3b8;
  font-size: 12px;
  margin-top: 16px;
}

/* 移动端 */
@media (max-width: 760px) {

  .history-create-grid,
  .history-values {
    grid-template-columns: 1fr;
  }

  .history-heading {
    align-items: flex-start;
    flex-direction: column;
  }

}


/* ==================================
   负责人分配区域
================================== */

.assignment-section {
  padding: 24px;
}

.assignment-current {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 22px;
  font-size: 14px;
}

.assignment-current label {
  color: #64748b;
}

.assignment-current strong {
  overflow-wrap: anywhere;
  color: #1e293b;
}

.assignment-form {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}

.assignment-form label {
  font-size: 14px;
  color: #64748b;
}

.assignment-form select {
  min-width: 260px;
  padding: 10px 12px;
  border: 1px solid #cbd5e1;
  border-radius: 6px;
  background: white;
  color: #334155;
}

.assign-button {
  padding: 10px 20px;
  border: none;
  border-radius: 6px;
  background: #2563eb;
  color: white;
  cursor: pointer;
}

.assign-button:hover {
  background: #1d4ed8;
}

.assign-button:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.assignment-notice {
  color: #64748b;
  font-size: 13px;
}

.assignment-error {
  margin-top: 12px;
  color: #dc2626;
  font-size: 13px;
}

.assignment-success {
  margin-top: 12px;
  color: #059669;
  font-size: 13px;
}

.history-operator {
  color: #334155;
  font-weight: 600;
}


.comment-error {
  margin: 12px 0;
  color: #dc2626;
  font-size: 13px;
}


/* ==================================
   工单附件
================================== */

.attachment-section {
  padding: 24px;
}

.attachment-count {
  color: #64748b;
  font-size: 13px;
}

.attachment-upload-area {
  padding: 20px;
  border: 1px dashed #cbd5e1;
  border-radius: 9px;
  background: #f8fafc;
}

.attachment-upload-info strong {
  color: #1e293b;
  font-size: 14px;
}

.attachment-upload-info p {
  margin: 7px 0 14px;
  color: #64748b;
  font-size: 12px;
}

.attachment-upload-area input[type="file"] {
  max-width: 100%;
  font-size: 13px;
  color: #475569;
}

.attachment-upload-area input[type="file"]:disabled {
  cursor: not-allowed;
  opacity: 0.5;
}

.attachment-hint {
  margin: 12px 0 0;
  color: #64748b;
  font-size: 12px;
}

.attachment-list {
  margin-top: 20px;
}

.attachment-item {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 16px;
  padding: 18px 0;
  border-bottom: 1px solid #e2e8f0;
}

.attachment-file-info {
  display: flex;
  align-items: center;
  gap: 14px;
  min-width: 0;
  flex: 1;
}

.attachment-file-icon {
  flex-shrink: 0;
  display: flex;
  justify-content: center;
  align-items: center;
  width: 46px;
  height: 46px;
  border-radius: 9px;
  background: #eff6ff;
  color: #2563eb;
  font-size: 11px;
  font-weight: 700;
}

.attachment-file-details {
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.attachment-file-details strong {
  color: #334155;
  font-size: 14px;
  overflow-wrap: anywhere;
}

.attachment-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 14px;
  color: #94a3b8;
  font-size: 12px;
}

.attachment-actions {
  display: flex;
  flex-shrink: 0;
  gap: 8px;
}

.attachment-download-button,
.attachment-delete-button,
.attachment-more-button {
  padding: 8px 13px;
  border: 1px solid #e2e8f0;
  border-radius: 6px;
  background: white;
  font-size: 12px;
  cursor: pointer;
}

.attachment-download-button {
  color: #2563eb;
}

.attachment-download-button:hover:not(:disabled) {
  background: #eff6ff;
  border-color: #bfdbfe;
}

.attachment-delete-button {
  color: #dc2626;
}

.attachment-delete-button:hover:not(:disabled) {
  background: #fef2f2;
  border-color: #fecaca;
}

.attachment-download-button:disabled,
.attachment-delete-button:disabled,
.attachment-more-button:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.attachment-empty {
  padding: 30px 10px;
  text-align: center;
  color: #94a3b8;
  font-size: 13px;
}

.attachment-empty p {
  margin: 0 0 8px;
}

.attachment-empty span {
  font-size: 12px;
}

.attachment-empty button,
.attachment-error button {
  margin-left: 10px;
  border: none;
  background: transparent;
  color: #2563eb;
  cursor: pointer;
}

.attachment-success {
  margin: 14px 0;
  color: #059669;
  font-size: 13px;
}

.attachment-error {
  margin: 14px 0;
  color: #dc2626;
  font-size: 13px;
}

.attachment-more-button {
  display: block;
  margin: 20px auto 0;
  color: #2563eb;
}

@media (max-width: 760px) {
  .attachment-item {
    align-items: flex-start;
    flex-direction: column;
  }

  .attachment-actions {
    width: 100%;
    justify-content: flex-end;
  }

  .attachment-meta {
    flex-direction: column;
    gap: 5px;
  }
}


/* ==================================
   附件区域专业化视觉优化
================================== */

/* 附件列表悬停效果 */
.attachment-item {
  padding: 16px 12px;
  border-radius: 10px;
  transition: background-color 0.2s ease;
}

.attachment-item:hover {
  background: #f8fafc;
}

/* 文件图标 */
.attachment-file-icon {
  width: 48px;
  height: 48px;
  border: 1px solid #dbeafe;
  border-radius: 12px;
  box-shadow: 0 2px 5px rgba(15, 23, 42, 0.04);
}

.attachment-file-icon span {
  font-size: 10px;
  font-weight: 800;
  letter-spacing: 0.3px;
}

/* PDF 文件 */
.file-type-pdf {
  background: #fff1f2;
  border-color: #fecdd3;
  color: #be123c;
}

/* 图片文件 */
.file-type-png,
.file-type-jpg,
.file-type-jpeg {
  background: #ecfdf5;
  border-color: #a7f3d0;
  color: #047857;
}

/* TXT 文件 */
.file-type-txt {
  background: #f1f5f9;
  border-color: #cbd5e1;
  color: #475569;
}

/* 其他文件 */
.file-type-file {
  background: #eff6ff;
  border-color: #bfdbfe;
  color: #1d4ed8;
}

/* 附件操作按钮 */
.attachment-download-button,
.attachment-delete-button {
  border-radius: 8px;
  padding: 9px 16px;
}

/* 文件名称 */
.attachment-file-details strong {
  line-height: 1.5;
  font-weight: 650;
}

/* 附件元信息 */
.attachment-meta {
  line-height: 1.6;
}


/* ==================================
   操作历史按钮优化
================================== */

.history-section button {
  padding: 8px 14px;
  border: 1px solid #bfdbfe;
  border-radius: 6px;
  background: #eff6ff;
  color: #1d4ed8;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  transition: all 0.2s ease;
}

.history-section button:hover:not(:disabled) {
  background: #dbeafe;
  border-color: #93c5fd;
}

.history-section button:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.history-error {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin: 14px 0;
  padding: 12px 14px;
  border: 1px solid #fecaca;
  border-radius: 8px;
  background: #fef2f2;
  color: #b91c1c;
  font-size: 13px;
}

.history-error button {
  flex-shrink: 0;
  margin: 0;
  background: white;
}

.history-section > button {
  display: block;
  margin: 20px auto 0;
}





/* ==================================
   统一按钮基础样式
================================== */

.detail-page button {
  box-sizing: border-box;
  font-family: inherit;
  font-weight: 600;
  border-radius: 8px;

  transition:
    background-color 0.18s ease,
    border-color 0.18s ease,
    color 0.18s ease,
    box-shadow 0.18s ease,
    transform 0.18s ease;
}

/* 统一主要操作按钮尺寸 */

.back-button,
.status-action-button,
.status-confirm-button,
.status-cancel-button,
.comment-actions button,
.assign-button,
.attachment-download-button,
.attachment-delete-button,
.attachment-more-button {
  min-height: 38px;
  font-size: 13px;
  line-height: 1.2;
}

/* 键盘焦点效果 */

.detail-page button:focus-visible {
  outline: 3px solid rgba(37, 99, 235, 0.22);
  outline-offset: 2px;
}

/* 禁用状态 */

.detail-page button:disabled {
  opacity: 0.55;
  cursor: not-allowed;
  box-shadow: none;
  transform: none;
}

/* 返回和取消按钮悬停 */

.back-button:hover:not(:disabled),
.status-cancel-button:hover:not(:disabled) {
  background: #f8fafc;
  border-color: #cbd5e1;
}

/* 主操作按钮悬停 */

.comment-actions button:hover:not(:disabled),
.assign-button:hover:not(:disabled) {
  background: #1d4ed8;
}

/* 附件更多按钮悬停 */

.attachment-more-button:hover:not(:disabled) {
  background: #eff6ff;
  border-color: #bfdbfe;
}

/* ==================================
   评论区视觉优化
================================== */

.comment-item {
  padding: 18px;
  margin-bottom: 14px;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  background: #ffffff;
  transition: border-color 0.2s ease,
              background 0.2s ease;
}

.comment-item:hover {
  border-color: #cbd5e1;
  background: #fcfdff;
}

.comment-header {
  align-items: flex-start;
}

.comment-author strong {
  font-size: 14px;
  font-weight: 650;
}

.comment-username {
  background: #eff6ff;
  color: #2563eb;
}

.comment-header time {
  white-space: nowrap;
}

.comment-item p {
  border-left: 3px solid #bfdbfe;
  background: #f8fafc;
  line-height: 1.8;
}

.comment-section textarea {
  min-height: 110px;
  font-family: inherit;
  font-size: 14px;
  line-height: 1.7;
  transition: border-color 0.2s ease,
              box-shadow 0.2s ease;
}

.comment-section textarea:focus {
  outline: none;
  border-color: #60a5fa;
  box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.1);
}

.comment-section textarea:disabled {
  background: #f8fafc;
  color: #94a3b8;
  cursor: not-allowed;
}

.comment-closed-hint {
  margin: 10px 0 0;
  padding: 10px 12px;
  border-radius: 7px;
  background: #f1f5f9;
  color: #64748b;
  font-size: 13px;
}

.comment-error {
  padding: 10px 12px;
  border: 1px solid #fecaca;
  border-radius: 8px;
  background: #fef2f2;
  color: #dc2626;
}

.comment-error button {
  margin-left: 8px;
  padding: 5px 10px;
  border: 1px solid #fecaca;
  border-radius: 6px;
  background: white;
  color: #dc2626;
  cursor: pointer;
}

/* ==================================
   操作历史时间线优化
================================== */

.history-item {
  gap: 16px;
  padding-bottom: 32px;
}

/* 时间线连接线 */
.history-item::before {
  content: "";
  position: absolute;
  left: 4px;
  top: 15px;
  bottom: -32px;
  width: 2px;
  background: #dbeafe;
}

.history-item:last-of-type::before {
  display: none;
}

/* 时间线节点 */
.history-marker {
  position: relative;
  z-index: 1;
  width: 10px;
  height: 10px;
  margin-top: 5px;
  border-radius: 50%;
  background: #2563eb;
  box-shadow: 0 0 0 4px #eff6ff;
}

/* 历史记录内容卡片 */
.history-content {
  padding: 18px;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  background: #ffffff;
  box-shadow: 0 2px 6px rgba(15, 23, 42, 0.03);
}

/* 操作标题 */
.history-heading strong {
  font-size: 15px;
  font-weight: 650;
}

/* 操作人信息 */
.history-operator {
  margin: 12px 0;
  color: #64748b;
  font-size: 13px;
}

/* 创建记录 */
.history-create-card {
  border: 1px solid #e2e8f0;
  background: #f8fafc;
}

/* 修改记录 */
.history-value {
  border: 1px solid #e2e8f0;
  line-height: 1.7;
}

.old-value {
  background: #f8fafc;
}

.new-value {
  background: #eff6ff;
  border-color: #bfdbfe;
}

/* 历史加载错误 */
.history-error {
  padding: 12px 14px;
  border: 1px solid #fecaca;
  border-radius: 8px;
  background: #fef2f2;
  color: #dc2626;
  font-size: 13px;
}
@media (max-width: 760px) {
  .comment-item {
    padding: 14px;
  }

  .comment-header {
    flex-direction: column;
    gap: 8px;
  }

  .history-content {
    padding: 14px;
  }

  .history-item {
    gap: 12px;
  }
}


/* ==================================
   FlowDesk 附件区域专业化优化
================================== */

/* 附件数量 */
.attachment-count {
  padding: 6px 12px;
  border-radius: 20px;
  background: #eff6ff;
  color: #2563eb;
  font-weight: 600;
}

/* 上传区域 */
.attachment-upload-area {
  padding: 24px;
  border: 1px dashed #93c5fd;
  border-radius: 12px;
  background: #f8fbff;
  transition: all 0.2s ease;
}

.attachment-upload-area:hover {
  border-color: #3b82f6;
  background: #f1f7ff;
}

.attachment-upload-info strong {
  font-size: 15px;
  font-weight: 650;
  color: #1e293b;
}

.attachment-upload-info p {
  margin: 8px 0 16px;
  color: #64748b;
  font-size: 13px;
  line-height: 1.6;
}

/* 文件选择框 */
.attachment-upload-area input[type="file"] {
  display: block;
  width: 100%;
  box-sizing: border-box;
  padding: 12px;
  border: 1px solid #dbeafe;
  border-radius: 8px;
  background: white;
  font-size: 13px;
}

.attachment-upload-area input[type="file"]::file-selector-button {
  margin-right: 12px;
  padding: 8px 14px;
  border: none;
  border-radius: 6px;
  background: #2563eb;
  color: white;
  font-size: 12px;
  cursor: pointer;
}

.attachment-upload-area input[type="file"]::file-selector-button:hover {
  background: #1d4ed8;
}

/* 附件列表 */
.attachment-list {
  display: flex;
  flex-direction: column;
  gap: 12px;
  margin-top: 22px;
}

/* 单个附件卡片 */
.attachment-item {
  padding: 16px;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  background: white;
  transition: all 0.2s ease;
}

.attachment-item:hover {
  border-color: #bfdbfe;
  background: #fcfdff;
  box-shadow: 0 3px 10px rgba(37, 99, 235, 0.05);
}

/* 文件图标 */
.attachment-file-icon {
  width: 48px;
  height: 48px;
  border-radius: 10px;
  font-size: 11px;
  font-weight: 750;
}

/* PDF */
.attachment-file-icon.file-type-pdf {
  background: #fef2f2;
  color: #dc2626;
}

/* 图片 */
.attachment-file-icon.file-type-png,
.attachment-file-icon.file-type-jpg,
.attachment-file-icon.file-type-jpeg {
  background: #eff6ff;
  color: #2563eb;
}

/* TXT */
.attachment-file-icon.file-type-txt {
  background: #ecfdf5;
  color: #059669;
}

/* 文件名称 */
.attachment-file-details strong {
  font-size: 14px;
  font-weight: 650;
  line-height: 1.6;
  overflow-wrap: anywhere;
}

/* 文件信息 */
.attachment-meta {
  align-items: center;
  color: #94a3b8;
  line-height: 1.6;
}

/* 附件操作按钮 */
.attachment-download-button,
.attachment-delete-button {
  padding: 9px 16px;
  border-radius: 7px;
  font-size: 12px;
  font-weight: 600;
  transition: all 0.2s ease;
}

.attachment-download-button {
  border-color: #bfdbfe;
  background: #eff6ff;
  color: #2563eb;
}

.attachment-download-button:hover:not(:disabled) {
  background: #dbeafe;
}

.attachment-delete-button {
  border-color: #fecaca;
  background: #fff7f7;
  color: #dc2626;
}

.attachment-delete-button:hover:not(:disabled) {
  background: #fee2e2;
}

/* 空附件状态 */
.attachment-empty {
  margin-top: 18px;
  padding: 36px 16px;
  border: 1px dashed #cbd5e1;
  border-radius: 10px;
  background: #f8fafc;
  line-height: 1.8;
}

/* 成功提示 */
.attachment-success {
  padding: 12px 14px;
  border: 1px solid #bbf7d0;
  border-radius: 8px;
  background: #f0fdf4;
  color: #15803d;
}

/* 错误提示 */
.attachment-error {
  padding: 12px 14px;
  border: 1px solid #fecaca;
  border-radius: 8px;
  background: #fef2f2;
  color: #dc2626;
}

/* 加载更多 */
.attachment-more-button {
  padding: 10px 20px;
  border: 1px solid #bfdbfe;
  border-radius: 7px;
  background: #eff6ff;
  color: #2563eb;
  font-weight: 600;
  transition: all 0.2s ease;
}

.attachment-more-button:hover:not(:disabled) {
  background: #dbeafe;
}

/* 移动端 */
@media (max-width: 760px) {
  .attachment-upload-area {
    padding: 16px;
  }

  .attachment-item {
    align-items: flex-start;
    flex-direction: column;
    gap: 14px;
  }

  .attachment-file-info {
    width: 100%;
  }

  .attachment-actions {
    width: 100%;
    justify-content: flex-end;
  }

  .attachment-meta {
    align-items: flex-start;
    flex-direction: column;
    gap: 4px;
  }
}

/* ==================================
   FlowDesk 操作历史时间线专业优化
================================== */

/* 时间线整体 */
.history-section {
  padding: 24px;
}

.history-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin: 0 0 18px 26px;
  color: #8796ab;
  font-size: 12px;
}

.history-toggle-button {
  flex: 0 0 auto;
  min-height: 34px;
  padding: 7px 12px;
  border: 1px solid #d9e4f3;
  border-radius: 9px;
  background: #f8faff;
  color: #3268e8;
  font-size: 12px;
  font-weight: 650;
}

.history-toggle-button:hover {
  border-color: #b9cdf0;
  background: #eef4ff;
}

/* 每条历史记录 */
.history-item {
  position: relative;
  display: flex;
  gap: 16px;
  padding-bottom: 26px;
}

/* 时间线连接线 */
.history-item::before {
  content: "";
  position: absolute;
  left: 4px;
  top: 16px;
  bottom: -2px;
  width: 2px;
  background: #dbeafe;
}

/* 最后一条记录不显示延长线 */
.history-item:last-of-type::before {
  display: none;
}

/* 时间线节点 */
.history-marker {
  position: relative;
  z-index: 1;
  flex-shrink: 0;
  width: 10px;
  height: 10px;
  margin-top: 6px;
  border-radius: 50%;
  background: #2563eb;
  box-shadow: 0 0 0 4px #eff6ff;
}

/* 历史记录卡片 */
.history-content {
  flex: 1;
  min-width: 0;
  padding: 18px;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  background: #ffffff;
  transition: all 0.2s ease;
}

/* 鼠标悬停 */
.history-content:hover {
  border-color: #bfdbfe;
  box-shadow: 0 4px 12px rgba(37, 99, 235, 0.06);
}

/* 操作标题 */
.history-heading {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
}

.history-heading strong {
  color: #1e293b;
  font-size: 14px;
  font-weight: 700;
}

.history-heading time {
  flex-shrink: 0;
  color: #94a3b8;
  font-size: 12px;
}

/* 操作人 */
.history-operator {
  margin: 12px 0;
  color: #64748b;
  font-size: 12px;
}

/* 创建记录 */
.history-create-card {
  margin-top: 14px;
  padding: 18px;
  border: 1px solid #e2e8f0;
  border-radius: 9px;
  background: #f8fafc;
}

/* 修改前后信息 */
.history-values {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
}

.history-value {
  min-height: 42px;
  border-radius: 8px;
  line-height: 1.7;
}

/* 移动端适配 */
@media (max-width: 760px) {
  .history-section {
    padding: 18px 14px;
  }

  .history-item {
    gap: 12px;
    padding-bottom: 20px;
  }

  .history-content {
    padding: 14px;
  }

  .history-heading {
    align-items: flex-start;
    flex-direction: column;
    gap: 7px;
  }

  .history-values {
    grid-template-columns: 1fr;
  }
}

/* ==================================
   FlowDesk 工单详情整体布局优化
================================== */

/* 页面整体间距 */
.detail-page {
  gap: 22px;
}

/* 所有信息卡片 */
.detail-card {
  border-radius: 14px;
  border-color: #e2e8f0;
  box-shadow: 0 2px 8px rgba(15, 23, 42, 0.035);
  transition: box-shadow 0.2s ease;
}

.detail-card:hover {
  box-shadow: 0 5px 16px rgba(15, 23, 42, 0.055);
}

/* 卡片标题区域 */
.card-header {
  padding: 20px 24px;
  background: #ffffff;
}

.card-header h3 {
  font-size: 17px;
  font-weight: 700;
  line-height: 1.5;
}

.card-header p {
  line-height: 1.6;
}

/* 工单基本信息 */
.detail-content {
  padding: 26px 24px;
}

/* 信息网格：桌面端四列，窄屏逐级收缩 */
.info-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 16px;
}

@media (max-width: 1100px) {
  .info-grid {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
}

@media (max-width: 760px) {
  .info-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

/* 信息小卡片 */
.info-item {
  min-width: 0;
  padding: 15px;
  border: 1px solid #edf2f7;
  border-radius: 9px;
  background: #f8fafc;
  gap: 8px;
}

.info-item label {
  font-size: 12px;
  font-weight: 500;
  color: #94a3b8;
}

.info-item span {
  font-size: 14px;
  font-weight: 600;
  line-height: 1.6;
  overflow-wrap: anywhere;
}

/* 问题描述区域 */
.description-section {
  margin-top: 26px;
  padding-top: 24px;
}

.description-section h4 {
  font-size: 15px;
  font-weight: 700;
}

.description-section p {
  padding: 16px;
  border-radius: 9px;
  background: #f8fafc;
  line-height: 1.9;
}

/* 返回按钮 */
.back-button {
  border-radius: 8px;
  font-weight: 600;
  transition: all 0.2s ease;
}

.back-button:hover {
  border-color: #bfdbfe;
  background: #eff6ff;
  color: #2563eb;
}

/* 移动端适配 */
@media (max-width: 520px) {
  .detail-page {
    gap: 16px;
  }

  .card-header {
    padding: 16px;
  }

  .detail-content {
    padding: 18px 16px;
  }

  .info-grid {
    grid-template-columns: 1fr;
    gap: 12px;
  }

  .history-toolbar {
    align-items: flex-start;
    flex-direction: column;
    margin-left: 0;
  }

  .info-item {
    padding: 13px;
  }

  .description-section {
    margin-top: 20px;
    padding-top: 18px;
  }
}

</style>
