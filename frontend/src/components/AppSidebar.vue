<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useAuthStore } from '../stores/auth'
import type { UserRole } from '../api/auth'
import { getUnreadNotificationCount } from '../api/notifications'

interface MenuItem {
  label: string
  icon: string
  path: string
  disabled: boolean
  roles: UserRole[]
}

const menuItems: MenuItem[] = [
  {
    label: '工作台', icon: '▦', path: '/', disabled: false,
    roles: ['ADMIN', 'AGENT', 'USER']
  },
  {
    label: '工单报表', icon: '▥', path: '/ticket-report', disabled: false,
    roles: ['ADMIN', 'AGENT', 'USER']
  },
  {
    label: '消息通知', icon: '♧', path: '/notifications', disabled: false,
    roles: ['ADMIN', 'AGENT', 'USER']
  },
  {
    label: '创建工单', icon: '＋', path: '/tickets/create', disabled: false,
    roles: ['USER']
  },
  {
    label: '工单管理', icon: '▤', path: '/tickets', disabled: false,
    roles: ['ADMIN', 'AGENT']
  },
  {
    label: '我的工单', icon: '◷', path: '/my-tickets', disabled: false,
    roles: ['USER']
  },
  {
    label: '知识库', icon: '▧', path: '/knowledge', disabled: false,
    roles: ['ADMIN', 'AGENT', 'USER']
  },
  {
    label: '自动化规则', icon: '⚙', path: '/settings/automation', disabled: false,
    roles: ['ADMIN']
  },
  {
    label: 'SLA 策略', icon: '◷', path: '/settings/sla', disabled: false,
    roles: ['ADMIN']
  },
  {
    label: 'Agent 绩效', icon: '▥', path: '/agent-performance', disabled: false,
    roles: ['ADMIN']
  },
  {
    label: '我的绩效', icon: '▥', path: '/my-performance', disabled: false,
    roles: ['AGENT']
  },
  {
    label: '客户满意度', icon: '★', path: '/satisfaction', disabled: false,
    roles: ['ADMIN']
  },
  {
    label: '我的满意度', icon: '★', path: '/my-satisfaction', disabled: false,
    roles: ['AGENT']
  },
  {
    label: '邮箱设置', icon: '✉', path: '/settings/email', disabled: false,
    roles: ['ADMIN', 'AGENT', 'USER']
  },
  {
    label: '用户管理', icon: '♙', path: '/users', disabled: false,
    roles: ['ADMIN']
  },
  {
    label: '操作审计', icon: '▣', path: '/audit-logs', disabled: false,
    roles: ['ADMIN']
  },
  {
    label: 'AI 助手', icon: '✧', path: '/ai-agent', disabled: false,
    roles: ['ADMIN']
  },
  {
    label: 'AI 管理', icon: '✦', path: '/ai-management', disabled: false,
    roles: ['ADMIN']
  }
]

const authStore = useAuthStore()
const currentRole = computed(() => authStore.user?.role_code)
const unreadCount = ref(0)
let refreshTimer: number | undefined

const visibleMenuItems = computed(() => {
  const role = currentRole.value
  if (!role) return []
  return menuItems.filter(item => item.roles.includes(role))
})

const enabledMenuCount = computed(() =>
  visibleMenuItems.value.filter(item => !item.disabled).length
)

const unreadLabel = computed(() => unreadCount.value > 99 ? '99+' : String(unreadCount.value))

async function refreshUnreadCount() {
  if (!authStore.isLoggedIn) {
    unreadCount.value = 0
    return
  }
  try {
    const response = await getUnreadNotificationCount()
    unreadCount.value = response.data.unread_count
  } catch {
    // Notification count is supplementary; keep the rest of navigation usable.
  }
}

function handleNotificationCountChanged() {
  void refreshUnreadCount()
}

onMounted(() => {
  void refreshUnreadCount()
  window.addEventListener('flowdesk-notifications-updated', handleNotificationCountChanged)
  refreshTimer = window.setInterval(() => void refreshUnreadCount(), 60_000)
})

onUnmounted(() => {
  window.removeEventListener('flowdesk-notifications-updated', handleNotificationCountChanged)
  if (refreshTimer !== undefined) window.clearInterval(refreshTimer)
})
</script>

<template>
  <aside class="sidebar">
    <div class="brand">
      <div class="brand-icon">F</div>
      <div class="brand-text">
        <strong>FlowDesk</strong>
        <span>工单管理系统</span>
      </div>
    </div>

    <div class="nav-section">
      <p class="nav-title"><span>工作空间</span><span class="nav-count">{{ enabledMenuCount }}</span></p>
      <nav class="nav-list">
        <template v-for="item in visibleMenuItems" :key="item.path">
          <RouterLink
            v-if="!item.disabled"
            :to="item.path"
            class="nav-item"
            exact-active-class="active"
          >
            <span class="nav-icon">{{ item.icon }}</span>
            <span>{{ item.label }}</span>
            <span
              v-if="item.path === '/notifications' && unreadCount > 0"
              class="unread-badge"
              aria-label="未读通知数量"
            >{{ unreadLabel }}</span>
          </RouterLink>
          <div v-else class="nav-item disabled">
            <span class="nav-icon">{{ item.icon }}</span>
            <span>{{ item.label }}</span>
            <small>开发中</small>
          </div>
        </template>
      </nav>
    </div>

    <div class="sidebar-footer"><span class="footer-dot"></span><span>FlowDesk Workspace</span><span class="footer-version">SERVICE DESK</span></div>
  </aside>
</template>

<style scoped>
.sidebar{position:sticky;top:0;height:100vh;min-height:100vh;display:flex;flex-direction:column;padding:25px 15px 18px;overflow-y:auto;background:#17243a;color:#fff;box-sizing:border-box;scrollbar-width:thin;scrollbar-color:#40516b transparent}.sidebar,.sidebar *{box-sizing:border-box}.brand{display:flex;align-items:center;gap:12px;padding:4px 8px 22px;border-bottom:1px solid rgba(218,230,249,.1)}.brand-icon{width:43px;height:43px;display:grid;place-items:center;flex:0 0 43px;border-radius:14px;background:linear-gradient(145deg,#4a83f5,#2860df);box-shadow:0 7px 18px rgba(27,91,218,.3);color:#fff;font-size:23px;font-weight:850}.brand-text{display:flex;flex-direction:column;gap:4px}.brand-text strong{color:#fff;font-size:19px;font-weight:750;letter-spacing:-.035em}.brand-text span{color:#9aabc4;font-size:11px;letter-spacing:.02em}.nav-section{margin-top:27px}.nav-title{display:flex;align-items:center;justify-content:space-between;margin:0 8px 12px;padding:0 3px;color:#92a4be;font-size:10px;font-weight:750;letter-spacing:.12em;text-transform:uppercase}.nav-count{display:inline-grid;min-width:21px;height:19px;place-items:center;border-radius:6px;background:rgba(255,255,255,.08);color:#bdc9d9;font-size:9px;letter-spacing:0}.nav-list{display:flex;flex-direction:column;gap:5px}.nav-item{position:relative;min-height:43px;display:flex;align-items:center;gap:12px;padding:0 12px;border:1px solid transparent;border-radius:11px;color:#c4d0e0;text-decoration:none;font-size:12px;font-weight:550;transition:background .18s ease,color .18s ease,border-color .18s ease}.nav-item.active{border-color:rgba(120,161,255,.22);color:#fff;background:linear-gradient(100deg,rgba(52,108,231,.98),rgba(43,91,204,.92));box-shadow:0 6px 16px rgba(12,46,122,.22)}.nav-item:not(.disabled):not(.active):hover{border-color:rgba(255,255,255,.07);background:rgba(255,255,255,.075);color:#fff}.nav-icon{width:20px;flex:0 0 20px;text-align:center;color:#aebfda;font-size:17px;line-height:1}.nav-item.active .nav-icon{color:#fff}.nav-item.disabled{opacity:.48;cursor:default}.nav-item small{margin-left:auto;color:#a9b8cd;font-size:9px}.unread-badge{margin-left:auto;min-width:20px;padding:3px 6px;border-radius:999px;background:#f05d67;color:#fff;text-align:center;font-size:9px;font-weight:800}.sidebar-footer{display:flex;align-items:center;gap:8px;margin-top:auto;padding:17px 8px 3px;border-top:1px solid rgba(218,230,249,.1);color:#91a2ba;font-size:10px}.footer-dot{width:7px;height:7px;border-radius:50%;background:#39c78a;box-shadow:0 0 0 4px rgba(57,199,138,.1)}.footer-version{margin-left:auto;color:#657894;font-size:8px;font-weight:800;letter-spacing:.1em}@media(max-width:1050px){.sidebar{padding-left:12px;padding-right:12px}}@media(max-width:760px){.sidebar{position:relative;z-index:20;width:100%;height:auto;min-height:0;padding:12px 14px 10px;overflow:visible}.brand{padding:0 3px 11px;border-bottom:0}.brand-icon{width:36px;height:36px;flex-basis:36px;border-radius:11px;font-size:19px}.brand-text strong{font-size:16px}.brand-text span{font-size:10px}.nav-section{margin-top:8px}.nav-title{display:none}.nav-list{flex-direction:row;gap:6px;overflow-x:auto;padding:2px 0 5px;scrollbar-width:thin}.nav-item{min-height:36px;flex:0 0 auto;gap:7px;padding:0 10px;font-size:11px;white-space:nowrap}.nav-icon{width:15px;flex-basis:15px;font-size:14px}.sidebar-footer{display:none}}
</style>
