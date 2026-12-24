<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import {
  createManagedUser,
  getManagedUsers,
  resetManagedUserPassword,
  updateManagedUser,
  updateManagedUserStatus,
  type ManagedRoleCode,
  type ManagedUser,
  type ManagedUserQuery
} from '../api/user'

const users = ref<ManagedUser[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = 10
const keyword = ref('')
const roleFilter = ref<'ALL' | 'ADMIN' | ManagedRoleCode>('ALL')
const statusFilter = ref<'ALL' | 'ACTIVE' | 'DISABLED'>('ALL')
const loading = ref(false)
const saving = ref(false)
const message = ref('')
const messageType = ref<'success' | 'error'>('success')

const showCreate = ref(false)
const editingUser = ref<ManagedUser | null>(null)
const resetTarget = ref<ManagedUser | null>(null)

const createForm = reactive({
  username: '',
  password: '',
  display_name: '',
  email: '',
  role_code: 'AGENT' as ManagedRoleCode
})

const editForm = reactive({
  display_name: '',
  email: '',
  role_code: 'AGENT' as ManagedRoleCode
})

const resetPassword = ref('')

const totalPages = computed(() => Math.max(1, Math.ceil(total.value / pageSize)))
const firstRow = computed(() => total.value === 0 ? 0 : (page.value - 1) * pageSize + 1)
const lastRow = computed(() => Math.min(page.value * pageSize, total.value))

function notify(text: string, type: 'success' | 'error' = 'success') {
  message.value = text
  messageType.value = type
}

function errorMessage(error: unknown): string {
  if (error instanceof Error && error.message) return error.message
  return '操作失败，请稍后重试'
}

async function loadUsers() {
  loading.value = true
  message.value = ''
  const params: ManagedUserQuery = {
    page: page.value,
    page_size: pageSize
  }
  const search = keyword.value.trim()
  if (search) params.q = search
  if (roleFilter.value !== 'ALL') params.role_code = roleFilter.value
  if (statusFilter.value !== 'ALL') params.is_active = statusFilter.value === 'ACTIVE'

  try {
    const response = await getManagedUsers(params)
    users.value = response.data.items
    total.value = response.data.total
  } catch (error) {
    notify(errorMessage(error), 'error')
  } finally {
    loading.value = false
  }
}

function searchUsers() {
  page.value = 1
  void loadUsers()
}

function changeFilters() {
  page.value = 1
  void loadUsers()
}

function resetCreateForm() {
  createForm.username = ''
  createForm.password = ''
  createForm.display_name = ''
  createForm.email = ''
  createForm.role_code = 'AGENT'
}

async function submitCreate() {
  if (createForm.password.length < 10) {
    notify('初始密码至少需要 10 个字符', 'error')
    return
  }
  saving.value = true
  try {
    await createManagedUser({
      username: createForm.username.trim().toLowerCase(),
      password: createForm.password,
      display_name: createForm.display_name.trim(),
      email: createForm.email.trim() || null,
      role_code: createForm.role_code
    })
    showCreate.value = false
    resetCreateForm()
    page.value = 1
    notify('用户创建成功')
    await loadUsers()
  } catch (error) {
    notify(errorMessage(error), 'error')
  } finally {
    saving.value = false
  }
}

function startEdit(user: ManagedUser) {
  editingUser.value = user
  editForm.display_name = user.display_name
  editForm.email = user.email ?? ''
  editForm.role_code = user.role_code === 'USER' ? 'USER' : 'AGENT'
  resetTarget.value = null
  showCreate.value = false
}

function cancelEdit() {
  editingUser.value = null
}

async function submitEdit() {
  if (!editingUser.value) return
  saving.value = true
  try {
    await updateManagedUser(editingUser.value.id, {
      display_name: editForm.display_name.trim(),
      email: editForm.email.trim() || null,
      role_code: editForm.role_code
    })
    editingUser.value = null
    notify('用户资料已更新')
    await loadUsers()
  } catch (error) {
    notify(errorMessage(error), 'error')
  } finally {
    saving.value = false
  }
}

async function toggleStatus(user: ManagedUser) {
  const action = user.is_active ? '禁用' : '启用'
  const detail = user.is_active
    ? `确定禁用账号 ${user.username} 吗？禁用后该用户无法登录，已有 Token 也会立即失效。`
    : `确定重新启用账号 ${user.username} 吗？`
  if (!window.confirm(detail)) return

  saving.value = true
  try {
    await updateManagedUserStatus(user.id, !user.is_active)
    notify(`${user.username} 已${action}`)
    await loadUsers()
  } catch (error) {
    notify(errorMessage(error), 'error')
  } finally {
    saving.value = false
  }
}

function startResetPassword(user: ManagedUser) {
  resetTarget.value = user
  resetPassword.value = ''
  editingUser.value = null
  showCreate.value = false
}

async function submitResetPassword() {
  if (!resetTarget.value) return
  if (resetPassword.value.length < 10) {
    notify('新密码至少需要 10 个字符', 'error')
    return
  }
  saving.value = true
  try {
    await resetManagedUserPassword(resetTarget.value.id, resetPassword.value)
    notify(`已重置 ${resetTarget.value.username} 的密码`)
    resetTarget.value = null
    resetPassword.value = ''
  } catch (error) {
    notify(errorMessage(error), 'error')
  } finally {
    saving.value = false
  }
}

function roleLabel(role: ManagedUser['role_code']) {
  return role === 'ADMIN' ? '管理员' : role === 'AGENT' ? 'Agent' : '普通用户'
}

function formatDate(value: string) {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return date.toLocaleString('zh-CN', { hour12: false })
}

function goToPage(nextPage: number) {
  if (nextPage < 1 || nextPage > totalPages.value || nextPage === page.value) return
  page.value = nextPage
  void loadUsers()
}

onMounted(() => {
  void loadUsers()
})
</script>

<template>
  <div class="users-page">
    <header class="page-heading">
      <div>
        <p class="eyebrow">FLOWDESK WORKSPACE</p>
        <h1>用户管理</h1>
        <p class="subtitle">管理系统账号、角色和访问状态。</p>
      </div>
      <button class="primary-button" type="button" @click="showCreate = !showCreate; editingUser = null; resetTarget = null">
        {{ showCreate ? '收起表单' : '＋ 新增用户' }}
      </button>
    </header>

    <div v-if="message" class="notice" :class="messageType" role="status">
      {{ message }}
    </div>

    <section v-if="showCreate" class="panel form-panel">
      <div class="panel-heading">
        <div>
          <h2>创建用户</h2>
          <p>管理员可以创建 Agent 或普通用户，不能通过此页面创建管理员账号。</p>
        </div>
      </div>
      <form class="form-grid" @submit.prevent="submitCreate">
        <label>
          登录账号
          <input v-model="createForm.username" required minlength="3" maxlength="50" pattern="[a-z0-9_]+" autocomplete="off" placeholder="例如：agent_zhang">
        </label>
        <label>
          初始密码
          <input v-model="createForm.password" required minlength="10" maxlength="128" type="password" autocomplete="new-password" placeholder="至少 10 个字符">
        </label>
        <label>
          用户昵称
          <input v-model="createForm.display_name" required maxlength="100" placeholder="请输入显示名称">
        </label>
        <label>
          通知邮箱（可选）
          <input v-model="createForm.email" type="email" maxlength="254" placeholder="name@example.com">
        </label>
        <label>
          账号角色
          <select v-model="createForm.role_code">
            <option value="AGENT">Agent（工单处理人员）</option>
            <option value="USER">普通用户</option>
          </select>
        </label>
        <div class="form-actions">
          <button class="secondary-button" type="button" @click="showCreate = false">取消</button>
          <button class="primary-button" type="submit" :disabled="saving">{{ saving ? '正在创建…' : '创建账号' }}</button>
        </div>
      </form>
    </section>

    <section v-if="editingUser" class="panel form-panel">
      <div class="panel-heading">
        <div>
          <h2>编辑用户：{{ editingUser.username }}</h2>
          <p>登录账号不可修改；管理员账号受到保护。</p>
        </div>
      </div>
      <form class="form-grid" @submit.prevent="submitEdit">
        <label>
          用户昵称
          <input v-model="editForm.display_name" required maxlength="100">
        </label>
        <label>
          通知邮箱
          <input v-model="editForm.email" type="email" maxlength="254" placeholder="留空表示清除邮箱">
        </label>
        <label>
          账号角色
          <select v-model="editForm.role_code">
            <option value="AGENT">Agent（工单处理人员）</option>
            <option value="USER">普通用户</option>
          </select>
        </label>
        <div class="form-actions">
          <button class="secondary-button" type="button" @click="cancelEdit">取消</button>
          <button class="primary-button" type="submit" :disabled="saving">{{ saving ? '正在保存…' : '保存修改' }}</button>
        </div>
      </form>
    </section>

    <section v-if="resetTarget" class="panel form-panel">
      <div class="panel-heading">
        <div>
          <h2>重置密码：{{ resetTarget.username }}</h2>
          <p>新密码至少 10 个字符。重置后请通过安全渠道告知用户。</p>
        </div>
      </div>
      <form class="form-grid reset-grid" @submit.prevent="submitResetPassword">
        <label>
          新密码
          <input v-model="resetPassword" required minlength="10" maxlength="128" type="password" autocomplete="new-password">
        </label>
        <div class="form-actions">
          <button class="secondary-button" type="button" @click="resetTarget = null">取消</button>
          <button class="primary-button" type="submit" :disabled="saving">{{ saving ? '正在重置…' : '确认重置' }}</button>
        </div>
      </form>
    </section>

    <section class="panel">
      <div class="filters">
        <form class="search-form" @submit.prevent="searchUsers">
          <input v-model="keyword" type="search" placeholder="搜索账号、昵称或邮箱">
          <button class="secondary-button" type="submit">搜索</button>
        </form>
        <select v-model="roleFilter" aria-label="按角色筛选" @change="changeFilters">
          <option value="ALL">全部角色</option>
          <option value="ADMIN">管理员</option>
          <option value="AGENT">Agent</option>
          <option value="USER">普通用户</option>
        </select>
        <select v-model="statusFilter" aria-label="按状态筛选" @change="changeFilters">
          <option value="ALL">全部状态</option>
          <option value="ACTIVE">已启用</option>
          <option value="DISABLED">已禁用</option>
        </select>
        <button class="text-button" type="button" @click="keyword = ''; roleFilter = 'ALL'; statusFilter = 'ALL'; searchUsers()">重置筛选</button>
      </div>

      <div class="table-summary">
        <strong>用户列表</strong>
        <span>共 {{ total }} 个账号</span>
      </div>

      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>用户</th>
              <th>邮箱</th>
              <th>角色</th>
              <th>状态</th>
              <th>创建时间</th>
              <th class="operations-heading">操作</th>
            </tr>
          </thead>
          <tbody v-if="loading">
            <tr><td colspan="6" class="empty-cell">正在加载用户…</td></tr>
          </tbody>
          <tbody v-else-if="users.length === 0">
            <tr><td colspan="6" class="empty-cell">没有找到符合条件的用户</td></tr>
          </tbody>
          <tbody v-else>
            <tr v-for="user in users" :key="user.id">
              <td>
                <div class="user-cell">
                  <strong>{{ user.display_name }}</strong>
                  <span>@{{ user.username }}</span>
                </div>
              </td>
              <td>{{ user.email || '—' }}</td>
              <td><span class="role-pill" :class="user.role_code.toLowerCase()">{{ roleLabel(user.role_code) }}</span></td>
              <td><span class="status-pill" :class="user.is_active ? 'active' : 'disabled'">{{ user.is_active ? '已启用' : '已禁用' }}</span></td>
              <td class="date-cell">{{ formatDate(user.created_at) }}</td>
              <td class="operations">
                <template v-if="user.role_code !== 'ADMIN'">
                  <button class="small-button" type="button" @click="startEdit(user)">编辑</button>
                  <button class="small-button" type="button" @click="startResetPassword(user)">重置密码</button>
                  <button class="small-button" :class="user.is_active ? 'danger' : 'success'" type="button" :disabled="saving" @click="toggleStatus(user)">
                    {{ user.is_active ? '禁用' : '启用' }}
                  </button>
                </template>
                <span v-else class="protected-label">受保护账号</span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <footer class="pagination">
        <span>显示 {{ firstRow }}–{{ lastRow }} 条，共 {{ total }} 条</span>
        <div>
          <button class="secondary-button" type="button" :disabled="page <= 1 || loading" @click="goToPage(page - 1)">上一页</button>
          <span>第 {{ page }} / {{ totalPages }} 页</span>
          <button class="secondary-button" type="button" :disabled="page >= totalPages || loading" @click="goToPage(page + 1)">下一页</button>
        </div>
      </footer>
    </section>
  </div>
</template>

<style scoped>
.users-page { display: flex; flex-direction: column; gap: 20px; color: #172033; }
.page-heading { display: flex; align-items: center; justify-content: space-between; gap: 20px; }
.eyebrow { margin: 0 0 8px; color: #64748b; font-size: 11px; letter-spacing: .14em; font-weight: 700; }
h1 { margin: 0; font-size: 28px; }
.subtitle, .panel-heading p { margin: 7px 0 0; color: #7185a7; font-size: 13px; }
.panel { background: #fff; border: 1px solid #dce5f2; border-radius: 14px; padding: 22px; box-shadow: 0 3px 12px rgba(20, 40, 80, .025); }
.panel-heading { margin-bottom: 18px; }
.panel-heading h2 { margin: 0; font-size: 18px; }
.primary-button, .secondary-button, .small-button { border: 1px solid transparent; border-radius: 8px; padding: 10px 15px; font: inherit; font-size: 13px; cursor: pointer; }
.primary-button { background: #2563eb; color: #fff; }
.primary-button:hover { background: #1d4ed8; }
.secondary-button { background: #fff; border-color: #d5dfed; color: #31517e; }
.secondary-button:hover { background: #f6f8fc; }
button:disabled { opacity: .55; cursor: not-allowed; }
.notice { border-radius: 9px; padding: 12px 15px; font-size: 13px; }
.notice.success { color: #047857; background: #ecfdf5; border: 1px solid #a7f3d0; }
.notice.error { color: #b91c1c; background: #fef2f2; border: 1px solid #fecaca; }
.form-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; align-items: end; }
.form-grid label { display: flex; flex-direction: column; gap: 8px; color: #415b7d; font-size: 13px; font-weight: 600; }
input, select { width: 100%; min-width: 0; box-sizing: border-box; border: 1px solid #d5dfed; border-radius: 8px; padding: 11px 12px; background: #fff; color: #172033; font: inherit; font-size: 14px; }
input:focus, select:focus { outline: 2px solid #bfdbfe; border-color: #60a5fa; }
.form-actions { display: flex; justify-content: flex-end; gap: 9px; }
.reset-grid { grid-template-columns: minmax(220px, 1fr) auto; }
.filters { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; margin-bottom: 22px; }
.search-form { display: flex; flex: 1 1 300px; gap: 8px; }
.search-form input { max-width: 440px; }
.filters select { width: auto; min-width: 125px; }
.text-button { border: 0; background: transparent; color: #2563eb; padding: 9px 4px; cursor: pointer; font: inherit; font-size: 13px; }
.table-summary { display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px; }
.table-summary strong { font-size: 16px; }
.table-summary span, .pagination { color: #7185a7; font-size: 12px; }
.table-wrap { width: 100%; overflow-x: auto; }
table { width: 100%; border-collapse: collapse; min-width: 900px; font-size: 13px; }
th { padding: 13px 12px; text-align: left; color: #7185a7; background: #f8fafc; font-weight: 600; white-space: nowrap; }
td { padding: 14px 12px; border-bottom: 1px solid #edf1f7; color: #334155; white-space: nowrap; }
.user-cell { display: flex; flex-direction: column; gap: 4px; }
.user-cell strong { color: #172033; }
.user-cell span, .date-cell { color: #7185a7; font-size: 12px; }
.role-pill, .status-pill { display: inline-flex; border-radius: 999px; padding: 4px 9px; font-size: 11px; }
.role-pill.admin { color: #6d28d9; background: #f3e8ff; }
.role-pill.agent { color: #1d4ed8; background: #dbeafe; }
.role-pill.user { color: #475569; background: #f1f5f9; }
.status-pill.active { color: #047857; background: #d1fae5; }
.status-pill.disabled { color: #b91c1c; background: #fee2e2; }
.operations { display: flex; align-items: center; gap: 6px; }
.small-button { padding: 6px 9px; background: #f8fafc; border-color: #dce5f2; color: #31517e; font-size: 12px; white-space: nowrap; }
.small-button.danger { color: #b91c1c; }
.small-button.success { color: #047857; }
.protected-label { color: #94a3b8; font-size: 12px; }
.empty-cell { padding: 48px 12px; text-align: center; color: #94a3b8; }
.pagination { display: flex; justify-content: space-between; align-items: center; gap: 12px; padding-top: 18px; }
.pagination div { display: flex; align-items: center; gap: 12px; }
.pagination .secondary-button { padding: 7px 10px; font-size: 12px; }
@media (max-width: 760px) {
  .page-heading { align-items: flex-start; flex-direction: column; }
  .form-grid, .reset-grid { grid-template-columns: 1fr; }
  .filters { align-items: stretch; }
  .filters select { flex: 1 1 120px; }
  .pagination { align-items: flex-start; flex-direction: column; }
}
</style>
