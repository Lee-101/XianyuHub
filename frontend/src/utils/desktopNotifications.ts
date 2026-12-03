export const desktopNoticeLabels = {
  buyer_message: '买家新消息',
  pending_pay: '新订单待付款',
  paid: '订单已付款',
  refunding: '收到退款申请',
  refunded: '退款已完成',
} as const

export type DesktopNoticeKind = keyof typeof desktopNoticeLabels
type DesktopNotice = {
  kind: DesktopNoticeKind
  id: number
  account: number
  target: { path: string; query: Record<string, string> }
}

export function positiveId(value: unknown): number | undefined {
  const id = typeof value === 'number' || typeof value === 'string' ? Number(value) : NaN
  return Number.isSafeInteger(id) && id > 0 ? id : undefined
}

export function desktopNoticeFor(event: string, data: Record<string, unknown>): DesktopNotice | undefined {
  const id = positiveId(data.id)
  const account = positiveId(data.account_id)
  if (!id || !account) return
  const account_id = String(account)
  if (event === 'message' && data.source === 'buyer') {
    const conversation = positiveId(data.conversation_id)
    if (conversation) return {
      kind: 'buyer_message',
      id,
      account,
      target: { path: '/messages/inbox', query: { account_id, conv: String(conversation) } },
    }
  }
  if (event === 'order' && data.desktop === true) {
    const kind = data.status
    if (kind === 'pending_pay' || kind === 'paid' || kind === 'refunding' || kind === 'refunded') return {
      kind,
      id,
      account,
      target: { path: '/orders/list', query: { account_id, order: String(id) } },
    }
  }
}

const recentLifetimeMs = 5 * 60_000
let recentDb: Promise<IDBDatabase> | undefined

function openRecentNotices(): Promise<IDBDatabase> {
  recentDb ??= new Promise((resolve, reject) => {
    const request = indexedDB.open('xh_desktop_notifications', 1)
    request.onupgradeneeded = () => {
      request.result.createObjectStore('recent').createIndex('timestamp', 'at')
    }
    request.onsuccess = () => resolve(request.result)
    request.onerror = () => reject(request.error)
  })
  return recentDb
}

export async function claimDesktopNotice(tag: string) {
  try {
    const db = await openRecentNotices()
    return await new Promise<boolean>((resolve, reject) => {
      // One read/write transaction makes the claim atomic across browser tabs.
      const tx = db.transaction('recent', 'readwrite')
      const store = tx.objectStore('recent')
      const now = Date.now()
      const previous = store.get(tag)
      let claimed = false
      previous.onsuccess = () => {
        if ((previous.result?.at ?? 0) > now - recentLifetimeMs) return
        store.put({ at: now }, tag)
        claimed = true
        const expired = store.index('timestamp').openCursor(IDBKeyRange.upperBound(now - recentLifetimeMs))
        expired.onsuccess = () => {
          const row = expired.result
          if (row) {
            row.delete()
            row.continue()
          }
        }
      }
      tx.oncomplete = () => resolve(claimed)
      tx.onabort = () => reject(tx.error)
    })
  } catch {
    // When storage is unavailable, the browser can still replace notices with the same tag.
    return true
  }
}
