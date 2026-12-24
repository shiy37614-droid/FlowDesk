import { createRouter, createWebHistory } from 'vue-router'
import { useAuthStore } from '../stores/auth'

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    {
      path: '/',
      name: 'home',
      component: () => import('../views/DashboardView.vue'),
      meta: { requiresAuth: true, title: '数据仪表盘' }
    },
    {
      path: '/ticket-report',
      name: 'ticket-report',
      component: () => import('../views/TicketReportView.vue'),
      meta: { requiresAuth: true, title: '工单数据报表' }
    },
    {
      path: '/login',
      name: 'login',
      component: () => import('../views/LoginView.vue'),
      meta: { guestOnly: true, title: '登录' }
    },
    {
      path: '/register',
      name: 'register',
      component: () => import('../views/RegisterView.vue'),
      meta: { guestOnly: true, title: '注册' }
    },
    {
      path: '/tickets',
      name: 'tickets',
      props: (route) => ({ initialArchived: route.query.archived === 'true' }),
      component: () => import('../views/TicketListView.vue'),
      meta: { requiresAuth: true, title: '工单管理' }
    },
    {
      path: '/tickets/create',
      name: 'ticket-create',
      component: () => import('../views/CreateTicketView.vue'),
      meta: { requiresAuth: true, title: '创建工单' }
    },
    {
      path: '/my-tickets',
      name: 'my-tickets',
      component: () => import('../views/MyTicketListView.vue'),
      meta: { requiresAuth: true, title: '我的工单' }
    },
    {
      path: '/settings/sla',
      name: 'sla-settings',
      component: () => import('../views/SLASettingsView.vue'),
      meta: { requiresAuth: true, title: 'SLA 策略设置' }
    },
    {
      path: '/agent-performance',
      name: 'agent-performance',
      component: () => import('../views/AgentPerformanceView.vue'),
      meta: { requiresAuth: true, title: 'Agent 绩效总览' }
    },
    {
      path: '/my-performance',
      name: 'my-performance',
      component: () => import('../views/AgentPerformanceView.vue'),
      meta: { requiresAuth: true, title: '我的绩效' }
    },
    {
      path: '/satisfaction',
      name: 'satisfaction',
      component: () => import('../views/SatisfactionView.vue'),
      meta: { requiresAuth: true, title: '客户满意度' }
    },
    {
      path: '/my-satisfaction',
      name: 'my-satisfaction',
      component: () => import('../views/SatisfactionView.vue'),
      meta: { requiresAuth: true, title: '我的满意度' }
    },
    {
      path: '/users',
      name: 'users',
      component: () => import('../views/UsersView.vue'),
      meta: { requiresAuth: true, title: '用户管理' }
    },
    {
      path: '/audit-logs',
      name: 'audit-logs',
      component: () => import('../views/AuditLogsView.vue'),
      meta: { requiresAuth: true, title: '系统操作审计' }
    },
    {
      path: '/ai-agent',
      name: 'ai-agent',
      component: () => import('../views/AIAgentView.vue'),
      meta: { requiresAuth: true, title: 'AI 工单助手' }
    },
    {
      path: '/ai-management',
      name: 'ai-management',
      component: () => import('../views/AIManagementView.vue'),
      meta: { requiresAuth: true, title: 'AI 管理中心' }
    },
    {
      path: '/settings/automation',
      name: 'automation-rules',
      component: () => import('../views/AutomationRulesView.vue'),
      meta: { requiresAuth: true, title: '工单自动化规则' }
    },
    {
      path: '/knowledge',
      name: 'knowledge',
      component: () => import('../views/KnowledgeView.vue'),
      meta: { requiresAuth: true, title: '知识库' }
    },
    {
      path: '/notifications',
      name: 'notifications',
      component: () => import('../views/NotificationsView.vue'),
      meta: { requiresAuth: true, title: '消息通知' }
    },
    {
      path: '/settings/email',
      name: 'email-settings',
      component: () => import('../views/EmailSettingsView.vue'),
      meta: { requiresAuth: true, title: '邮件通知设置' }
    },
    {
      path: '/tickets/:ticketId',
      name: 'ticket-detail',
      component: () => import('../views/TicketDetailView.vue'),
      meta: { requiresAuth: true, title: '工单详情' }
    }
  ]
})

router.beforeEach(async (to) => {
  const authStore = useAuthStore()
  await authStore.initializeAuth()

  if (to.meta.requiresAuth && !authStore.isLoggedIn) {
    return { name: 'login' }
  }

  if (to.meta.guestOnly && authStore.isLoggedIn) {
    return { name: 'home' }
  }

  if (to.name === 'automation-rules' && authStore.user?.role_code !== 'ADMIN') {
    return { name: 'home' }
  }

  if (to.name === 'audit-logs' && authStore.user?.role_code !== 'ADMIN') {
    return { name: 'home' }
  }

  if ((to.name === 'ai-management' || to.name === 'ai-agent') && authStore.user?.role_code !== 'ADMIN') {
    return { name: 'home' }
  }

  if (to.name === 'users' && authStore.user?.role_code !== 'ADMIN') {
    return { name: 'home' }
  }

  if (to.name === 'sla-settings' && authStore.user?.role_code !== 'ADMIN') {
    return { name: 'home' }
  }

  if (to.name === 'agent-performance' && authStore.user?.role_code !== 'ADMIN') {
    return { name: 'home' }
  }

  if (to.name === 'my-performance' && authStore.user?.role_code !== 'AGENT') {
    return { name: 'home' }
  }

  if (to.name === 'satisfaction' && authStore.user?.role_code !== 'ADMIN') {
    return { name: 'home' }
  }

  if (to.name === 'my-satisfaction' && authStore.user?.role_code !== 'AGENT') {
    return { name: 'home' }
  }

  if (to.name === 'tickets') {
    const role = authStore.user?.role_code
    if (role !== 'ADMIN' && role !== 'AGENT') return { name: 'home' }
  }

  if (to.name === 'ticket-create' && authStore.user?.role_code !== 'USER') {
    return { name: 'home' }
  }

  if (to.name === 'my-tickets' && authStore.user?.role_code !== 'USER') {
    return { name: 'home' }
  }
})

export default router
