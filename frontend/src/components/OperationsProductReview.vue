<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { getProductReview, type ProductMetrics, type ProductReviewReport, type ProductReviewRow } from '@/api/operations'
import type { GrowthPeriod } from '@/api/dashboard'
import { useAccountsStore } from '@/stores/accounts'
import { useAuthStore } from '@/stores/auth'
import { fmtMoney } from '@/utils/format'

const props = defineProps<{ accountId?: number; productId?: number; period: GrowthPeriod; week?: string; active: boolean }>()
const router = useRouter()
const accounts = useAccountsStore()
const auth = useAuthStore()
const report = ref<ProductReviewReport>()
const loading = ref(false)
const failed = ref(false)
let request: AbortController | undefined

const metrics = [
  { key: 'inquiries', label: '商品咨询', sortKey: 'inquiry_change' },
  { key: 'paid_orders', label: '付款订单', sortKey: 'orders_change' },
  { key: 'paid_amount', label: '付款金额', sortKey: 'amount_change' },
] as const
const numberFormat = new Intl.NumberFormat('zh-CN')
const timeFormat = new Intl.DateTimeFormat('zh-CN', {
  timeZone: 'Asia/Shanghai', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
})
const diagnosisLabels = { observed: '已观察', hypothesis: '优先排查', insufficient: '证据不足' } as const

function valueFor(key: keyof ProductMetrics, value: number | null) {
  if (value == null) return '—'
  return key === 'paid_amount' ? fmtMoney(value) : numberFormat.format(value)
}

function deltaFor(key: keyof ProductMetrics, current: ProductMetrics, previous: ProductMetrics) {
  const before = previous[key]
  const after = current[key]
  if (before == null || after == null) return { text: '—', tone: '' }
  const delta = Math.round((after - before) * 100) / 100
  const sign = delta > 0 ? '+' : delta < 0 ? '−' : ''
  const percent = before > 0 ? ` (${sign}${Math.round(Math.abs(delta / before) * 1000) / 10}%)` : ''
  return { text: sign + valueFor(key, Math.abs(delta)) + percent, tone: delta > 0 ? 'up' : delta < 0 ? 'down' : '' }
}

function goToProductHistory(row: ProductReviewRow, path: '/messages/inbox' | '/orders/list') {
  void router.push({ path, query: { account_id: row.account_id, item_id: row.item_id } })
}

function range(window: ProductReviewReport['current']) {
  return `${timeFormat.format(new Date(window.start))} 至 ${timeFormat.format(new Date(window.end))}`
}

const diagnosisLink = computed(() => {
  const row = report.value?.products[0]
  const diagnosis = report.value?.diagnosis
  if (!row || !diagnosis) return undefined
  const query = { account_id: row.account_id, item_id: row.item_id }
  if (diagnosis.destination === 'orders') return { path: '/orders/list', query }
  if (diagnosis.destination === 'messages') {
    return auth.hasStoreRole('support', row.account_id) ? { path: '/messages/inbox', query } : undefined
  }
  return { path: '/goods/items', query: { account_id: row.account_id } }
})
const diagnosisLinkLabels = { catalog: '打开商品管理', orders: '查看对应订单', messages: '查看对应会话' } as const
const peerSummary = computed(() => {
  const peers = report.value?.diagnosis?.peer_inquiries
  if (!peers) return undefined
  const counts = `同店其他在售商品中，${peers.eligible} 件有可比样本，${peers.dropped} 件咨询明显下降。`
  if (peers.eligible < 3) return `${counts}样本偏少，暂无法判断影响范围。`
  if (peers.dropped * 3 >= peers.eligible * 2) return `${counts}优先排查同期的店铺共同变化。`
  return `${counts}先核对该链接的具体变化，再用同类商品验证。`
})

function signedMoney(value: number) {
  return (value > 0 ? '+' : value < 0 ? '−' : '') + fmtMoney(Math.abs(value))
}

const rows = computed(() => (report.value?.products ?? []).map((row) => ({
  ...row,
  inquiry_change: row.current.inquiries - row.previous.inquiries,
  orders_change: row.current.paid_orders - row.previous.paid_orders,
  amount_change: row.current.paid_amount != null && row.previous.paid_amount != null
    ? Math.round((row.current.paid_amount - row.previous.paid_amount) * 100) / 100 : null,
})))

async function load() {
  request?.abort()
  if (!props.active) return
  const pending = new AbortController()
  request = pending
  loading.value = true
  failed.value = false
  report.value = undefined
  try {
    const result = await getProductReview({ period: props.period, account_id: props.accountId, product_id: props.productId,
      week: props.period === 'week' ? props.week : undefined }, pending.signal)
    if (!pending.signal.aborted) report.value = result
  } catch {
    if (!pending.signal.aborted) failed.value = true
  } finally {
    if (!pending.signal.aborted) loading.value = false
  }
}

watch(() => [props.accountId, props.productId, props.period, props.week, props.active], load, { immediate: true })
onBeforeUnmount(() => request?.abort())
</script>

<template>
  <div v-if="failed" class="state" role="status">
    商品复盘加载失败 <el-button link type="primary" @click="load">重试</el-button>
  </div>
  <el-skeleton v-else-if="loading" :rows="5" animated />
  <template v-else-if="report && rows.length">
    <div class="ranges">
      <span><b>本期</b> {{ range(report.current) }}</span>
      <span><b>上期</b> {{ range(report.previous) }}</span>
      <span>北京时间{{ report.clipped ? ' · 按较短月份对齐' : '' }}</span>
    </div>
    <div class="review-metrics">
      <div v-for="metric in metrics" :key="metric.key" class="metric">
        <span>{{ metric.label }}</span>
        <strong>{{ valueFor(metric.key, report.current.totals[metric.key]) }}</strong>
        <small>上期 {{ valueFor(metric.key, report.previous.totals[metric.key]) }}</small>
        <small :class="deltaFor(metric.key, report.current.totals, report.previous.totals).tone">
          {{ deltaFor(metric.key, report.current.totals, report.previous.totals).text }}
        </small>
      </div>
    </div>
    <section v-if="report.diagnosis" class="diagnosis" aria-label="单品归因">
      <div class="diagnosis-heading">
        <h3>单品归因</h3>
        <el-tag size="small" effect="plain" :type="report.diagnosis.level === 'insufficient' ? 'info' : 'warning'">
          {{ diagnosisLabels[report.diagnosis.level] }}
        </el-tag>
      </div>
      <strong>{{ report.diagnosis.title }}</strong>
      <ul>
        <li v-for="point in report.diagnosis.evidence" :key="point">{{ point }}</li>
        <li v-if="peerSummary">{{ peerSummary }}</li>
        <li v-if="report.diagnosis.payment_data_gap">{{ report.diagnosis.payment_data_gap }}</li>
      </ul>
      <div v-if="report.diagnosis.payment_breakdown" class="breakdown">
        <b>付款金额变化 {{ signedMoney(report.diagnosis.payment_breakdown.total) }}</b>
        <span>单量影响 {{ signedMoney(report.diagnosis.payment_breakdown.volume) }}</span>
        <span>客单价影响 {{ signedMoney(report.diagnosis.payment_breakdown.average_order) }}</span>
      </div>
      <p><b>优先核对</b> {{ report.diagnosis.action }}</p>
      <p v-if="report.diagnosis.verify"><b>下轮验证</b> {{ report.diagnosis.verify }}</p>
      <div class="diagnosis-actions">
        <el-button v-if="diagnosisLink" link type="primary" @click="router.push(diagnosisLink)">
          {{ diagnosisLinkLabels[report.diagnosis.destination] }}
        </el-button>
        <el-button link type="primary" @click="router.push({ path: '/operations', query: { tab: 'materials' } })">查看归因方法论</el-button>
      </div>
      <small class="snapshot">
        <span>曝光暂无数据</span>
        <span>累计浏览 {{ valueFor('inquiries', report.diagnosis.browse) }}</span>
        <span>累计想要 {{ valueFor('inquiries', report.diagnosis.want) }}</span>
        <span>累计值更新 {{ report.diagnosis.stats_at ? timeFormat.format(new Date(report.diagnosis.stats_at)) : '—' }}</span>
        <span>商品同步 {{ report.diagnosis.synced_at ? timeFormat.format(new Date(report.diagnosis.synced_at)) : '—' }}</span>
      </small>
    </section>
    <el-table :data="rows" row-key="id" :default-sort="{ prop: 'orders_change', order: 'descending' }">
      <el-table-column label="商品 / 账号" min-width="190">
        <template #default="{ row }">
          <div class="product-title" :title="row.title">{{ row.title || row.item_id }}</div>
          <small>{{ accounts.nameOf(row.account_id) }}<template v-if="row.status !== 'on_sale'"> · {{ row.status === 'sold' ? '已售' : '已下架' }}</template></small>
        </template>
      </el-table-column>
      <el-table-column v-for="metric in metrics" :key="metric.key" :label="metric.label" min-width="130"
        :prop="metric.sortKey" sortable>
        <template #default="{ row }">
          <div>{{ valueFor(metric.key, row.current[metric.key]) }} <small>上期 {{ valueFor(metric.key, row.previous[metric.key]) }}</small></div>
          <small :class="deltaFor(metric.key, row.current, row.previous).tone">{{ deltaFor(metric.key, row.current, row.previous).text }}</small>
        </template>
      </el-table-column>
      <el-table-column label="商品记录" width="135">
        <template #default="{ row }">
          <el-button v-if="auth.hasStoreRole('support', row.account_id)" link type="primary" @click="goToProductHistory(row as ProductReviewRow, '/messages/inbox')">会话</el-button>
          <el-button link type="primary" @click="goToProductHistory(row as ProductReviewRow, '/orders/list')">订单</el-button>
        </template>
      </el-table-column>
    </el-table>
    <p class="review-note">仅统计已同步且能关联到商品的记录。咨询按会话去重，付款按核实时间统计，金额未扣退款。上期为 0 时只显示增减量。</p>
  </template>
  <el-empty v-else-if="report" description="所选范围暂无已同步的商品" :image-size="70" />
</template>

<style scoped>
.ranges { display: flex; flex-wrap: wrap; gap: 4px 16px; margin: 12px 0; color: var(--xh-muted); font-size: var(--xh-fs-xs); }
.ranges b { color: var(--xh-text-2); }
.review-metrics { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; margin-bottom: 16px; }
.metric { display: grid; gap: 3px; padding: 12px 16px; border-radius: var(--xh-radius-md); background: var(--xh-fill); color: var(--xh-text-2); font-size: var(--xh-fs-sm); }
.metric strong { color: var(--xh-text); font-size: var(--xh-fs-xxl); font-variant-numeric: tabular-nums; overflow-wrap: anywhere; }
small, .review-note, .state { color: var(--xh-muted); font-size: var(--xh-fs-xs); }
.product-title { overflow: hidden; white-space: nowrap; text-overflow: ellipsis; font-weight: 600; }
.up { color: var(--xh-success); }
.down { color: var(--xh-danger); }
.review-note { margin-bottom: 0; line-height: 1.55; }
.diagnosis { margin-bottom: 16px; padding: 14px 16px; border-radius: var(--xh-radius-md); background: var(--xh-fill); }
.diagnosis-heading, .snapshot { display: flex; align-items: center; flex-wrap: wrap; gap: 6px 12px; }
.diagnosis h3 { margin: 0 0 4px; font-size: var(--xh-fs-md); }
.diagnosis ul { margin: 6px 0; padding-inline-start: 20px; }
.diagnosis p { margin: 6px 0; }
.diagnosis p b { margin-inline-end: 6px; }
.diagnosis-actions, .breakdown { display: flex; flex-wrap: wrap; gap: 4px 12px; align-items: center; }
.diagnosis-actions .el-button + .el-button { margin-left: 0; }
.breakdown { padding: 8px 0; font-size: var(--xh-fs-sm); color: var(--xh-text-2); }
.snapshot { margin-top: 8px; }
@media (max-width: 580px) {
  .review-metrics { gap: 6px; }
  .metric { padding: 9px; }
  .metric strong { font-size: var(--xh-fs-xl); }
}
</style>
