import assert from 'node:assert/strict'
import test from 'node:test'
import { desktopNoticeFor } from '../src/utils/desktopNotifications.ts'

test('only buyer events produce an inbox notification with a safe target', () => {
  const data = { id: 11, account_id: 3, conversation_id: 5, text: '不出现在弹窗' }
  const notice = desktopNoticeFor('message', { ...data, source: 'buyer' })
  assert.deepEqual(notice, {
    kind: 'buyer_message', id: 11, account: 3,
    target: { path: '/messages/inbox', query: { account_id: '3', conv: '5' } },
  })
  for (const source of ['seller_app', 'web_manual', 'auto_ai', 'system', 'delivery']) {
    assert.equal(desktopNoticeFor('message', { ...data, source }), undefined)
  }
  assert.equal(desktopNoticeFor('message', { ...data, source: 'buyer', conversation_id: '/other' }), undefined)
})

test('committed action states remain distinguishable and history refreshes stay silent', () => {
  const data = { id: 25, account_id: 7 }
  for (const status of ['pending_pay', 'paid', 'refunding', 'refunded']) {
    assert.deepEqual(desktopNoticeFor('order', { ...data, desktop: true, status }), {
      kind: status, id: 25, account: 7,
      target: { path: '/orders/list', query: { account_id: '7', order: '25' } },
    })
    assert.equal(desktopNoticeFor('order', { ...data, desktop: false, status }), undefined)
  }
  assert.equal(desktopNoticeFor('order', { ...data, desktop: true, status: 'delivered' }), undefined)
  assert.equal(desktopNoticeFor('order', { id: 25, desktop: true, status: 'paid' }), undefined)
})
