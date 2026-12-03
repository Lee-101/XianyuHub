import { createRouter, createWebHistory, type RouteRecordRaw } from 'vue-router'
import { getItem, TOKEN_KEY } from '@/utils/storage'
import { useAuthStore } from '@/stores/auth'
import AppLayout from '@/layouts/AppLayout.vue'

declare module 'vue-router' {
  interface RouteMeta {
    title?: string
    public?: boolean
    adminOnly?: boolean
    staffAccess?: 'identity' | 'support' | 'operations' | 'desktop-notification'
  }
}

const routes: RouteRecordRaw[] = [
  { path: '/login', component: () => import('@/views/LoginView.vue'), meta: { title: '登录', public: true } },
  {
    path: '/',
    component: AppLayout,
    redirect: '/dashboard',
    children: [
      { path: 'dashboard', component: () => import('@/views/DashboardView.vue'), meta: { title: '总览' } },
      { path: 'accounts', component: () => import('@/views/AccountsView.vue'), meta: { title: '账号配置' } },
      { path: 'radar', redirect: '/radar/smart' },
      { path: 'radar/smart', component: () => import('@/views/RadarSmartView.vue'), meta: { title: '选品雷达 · 智能搜索' } },
      { path: 'radar/search', component: () => import('@/views/RadarSearchView.vue'), meta: { title: '选品雷达 · 实时搜货' } },
      { path: 'radar/watch', component: () => import('@/views/RadarWatchView.vue'), meta: { title: '选品雷达 · 价格监控' } },
      // 旧地址（自动搜货 / 好货看板）已合并为智能搜索
      { path: 'radar/tasks', redirect: (to) => ({ path: '/radar/smart', query: to.query }) },
      { path: 'radar/results', redirect: (to) => ({ path: '/radar/smart', query: to.query }) },
      { path: 'messages/inbox', component: () => import('@/views/InboxView.vue'), meta: { title: '在线消息', staffAccess: 'support' } },
      { path: 'messages/rules', component: () => import('@/views/ReplyRulesView.vue'), meta: { title: '自动回复' } },
      { path: 'goods/items', component: () => import('@/views/GoodsItemsView.vue'), meta: { title: '商品管理', staffAccess: 'operations' } },
      { path: 'goods/publish', component: () => import('@/views/GoodsPublishView.vue'), meta: { title: '发布商品' } },
      { path: 'orders/list', component: () => import('@/views/OrdersView.vue'), meta: { title: '订单管理', staffAccess: 'operations' } },
      { path: 'orders/cards', component: () => import('@/views/CardsView.vue'), meta: { title: '自动发货' } },
      { path: 'operations', component: () => import('@/views/OperationsLibraryView.vue'), meta: { title: '运营知识库', staffAccess: 'operations' } },
      { path: 'operations/materials/:materialId', component: () => import('@/views/OperationsMaterialView.vue'), meta: { title: '资料阅读', staffAccess: 'operations' } },
      { path: 'operations-workbench', component: () => import('@/views/OperationsWorkbenchView.vue'), meta: { title: '运营工作台', staffAccess: 'operations' } },
      { path: 'notify', component: () => import('@/views/NotifyView.vue'), meta: { title: '通知设置', staffAccess: 'desktop-notification' } },
      { path: 'llm', component: () => import('@/views/LlmView.vue'), meta: { title: '模型配置', adminOnly: true } },
      { path: 'system', component: () => import('@/views/SystemView.vue'), meta: { title: '系统设置', staffAccess: 'identity' } },
    ],
  },
  { path: '/:pathMatch(.*)*', redirect: '/dashboard' },
]

const router = createRouter({ history: createWebHistory(), routes })

router.beforeEach(async (to) => {
  if (to.meta.public) return true
  if (!getItem(TOKEN_KEY)) return { path: '/login', query: { redirect: to.fullPath } }
  const auth = useAuthStore()
  if (auth.isStaff) {
    await auth.refreshMe().catch(() => undefined)
    const scope = to.meta.staffAccess
    const allowed = scope === 'identity' || (scope === 'support' && auth.canSupport) ||
      (scope === 'operations' && auth.canOperate) || (scope === 'desktop-notification' && (auth.canSupport || auth.canOperate))
    if (auth.isStaff && !allowed) {
      return auth.canSupport ? '/messages/inbox' : auth.canOperate ? '/operations-workbench' : '/system'
    }
  }
  if (to.meta.adminOnly && !auth.isAdmin) return '/dashboard'
  return true
})

router.afterEach((to) => {
  document.title = to.meta.title ? `${to.meta.title} - 鱼塘管家` : '鱼塘管家'
})

export default router
