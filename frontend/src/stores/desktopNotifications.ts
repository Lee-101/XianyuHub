import { defineStore } from 'pinia'
import { ref, watch } from 'vue'
import type { RouteLocationRaw } from 'vue-router'
import {
  claimDesktopNotice, desktopNoticeFor, desktopNoticeLabels, type DesktopNoticeKind,
} from '@/utils/desktopNotifications'
import { getItem, setItem, TOKEN_KEY } from '@/utils/storage'
import { useAccountsStore } from './accounts'
import { useAuthStore } from './auth'
import type { RealtimeEvent } from './realtime'

type Preferences = { enabled: boolean; muted: DesktopNoticeKind[] }
const freshPreferences = (): Preferences => ({ enabled: false, muted: [] })

export const useDesktopNotificationsStore = defineStore('desktopNotifications', () => {
  const auth = useAuthStore()
  const accounts = useAccountsStore()
  const preferences = ref(freshPreferences())
  const permission = ref<NotificationPermission | 'unavailable'>('unavailable')
  const preferenceKey = () => `xh_desktop_notifications:${auth.user?.id}`

  function refresh() {
    permission.value = window.isSecureContext && typeof window.Notification === 'function'
      ? Notification.permission : 'unavailable'
  }

  function reloadPreferences() {
    preferences.value = freshPreferences()
    const raw = auth.user && getItem(preferenceKey())
    if (!raw) return
    try {
      const data = JSON.parse(raw) as Partial<Preferences>
      preferences.value = { enabled: data.enabled === true, muted: Array.isArray(data.muted) ? data.muted : [] }
    } catch {
      // A corrupt local preference leaves notifications disabled.
    }
  }

  watch(() => auth.user?.id, reloadPreferences, { immediate: true })

  function onStorage(event: StorageEvent) {
    if (!event.key || event.key === preferenceKey()) reloadPreferences()
  }

  function save(data: Preferences) {
    if (!auth.user) return
    preferences.value = data
    setItem(preferenceKey(), JSON.stringify(data))
  }

  async function setEnabled(enabled: boolean) {
    const userId = auth.user?.id
    refresh()
    if (enabled && permission.value === 'default') {
      await Notification.requestPermission()
      refresh()
    }
    if (auth.user?.id !== userId || (enabled && permission.value !== 'granted')) return false
    save({ ...preferences.value, enabled })
    return true
  }

  function setKind(kind: DesktopNoticeKind, enabled: boolean) {
    const muted = preferences.value.muted.filter((key) => key !== kind)
    if (!enabled) muted.push(kind)
    save({ ...preferences.value, muted })
  }

  function test() {
    refresh()
    if (permission.value !== 'granted') return false
    const notice = new Notification('鱼塘管家 · 测试通知', {
      body: '此浏览器可以发送桌面通知。', icon: '/icon.svg', tag: 'xianyuhub:test',
    })
    notice.onclick = () => { window.focus(); notice.close() }
    return true
  }

  async function receive(event: RealtimeEvent, open: (target: RouteLocationRaw) => void) {
    const message = desktopNoticeFor(event.event, event.data)
    const userId = auth.user?.id
    const token = auth.token
    if (!message || !userId || !token || !preferences.value.enabled || preferences.value.muted.includes(message.kind)) return
    const { kind, id, account, target } = message
    const tag = `xianyuhub:${userId}:${account}:${kind}:${id}`
    const allowed = () => {
      refresh()
      return auth.user?.id === userId && getItem(TOKEN_KEY) === token && permission.value === 'granted' &&
        preferences.value.enabled && !preferences.value.muted.includes(kind)
    }
    if (!allowed() || !(await claimDesktopNotice(tag)) || !allowed()) return
    const shop = accounts.list.find((shop) => shop.id === account)
    const notice = new Notification(`鱼塘管家 · ${desktopNoticeLabels[kind]}`, {
      body: (shop?.remark || shop?.nickname || '闲鱼店铺').slice(0, 80), icon: '/icon.svg', tag,
    })
    notice.onclick = () => {
      notice.close()
      window.focus()
      if (getItem(TOKEN_KEY) === token) open(target)
    }
  }

  return { preferences, permission, refresh, onStorage, setEnabled, setKind, test, receive }
})
