<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import EChart from '@/components/EChart.vue'
import { getWeeklyReport, type WeeklyReport } from '@/api/operations'
import { useAccountsStore } from '@/stores/accounts'
import { fmtMoney } from '@/utils/format'
import { useChartPalette } from '@/composables/useChartPalette'

const props = defineProps<{ accountId?: number; week?: string; active: boolean }>()
const router = useRouter()
const route = useRoute()
const accounts = useAccountsStore()
const chartPalette = useChartPalette()
const report = ref<WeeklyReport>()
const loading = ref(false)
const failed = ref(false)
let request: AbortController | undefined

const metrics = [
  { key: 'inquiries', label: '商品咨询' }, { key: 'paid_orders', label: '付款订单' },
  { key: 'paid_amount', label: '付款金额' }, { key: 'order_average', label: '客单价' },
] as const
type MetricKey = (typeof metrics)[number]['key']
const chartMetric = ref<MetricKey>('paid_orders')
const numbers = new Intl.NumberFormat('zh-CN')
const dateFormat = new Intl.DateTimeFormat('zh-CN', {
  timeZone: 'Asia/Shanghai', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
})

async function load() {
  request?.abort()
  if (!props.active) return
  const pending = new AbortController()
  request = pending
  report.value = undefined
  failed.value = false
  loading.value = true
  try {
    const data = await getWeeklyReport({ account_id: props.accountId, week: props.week }, pending.signal)
    if (!pending.signal.aborted) report.value = data
  } catch {
    if (!pending.signal.aborted) failed.value = true
  } finally {
    if (!pending.signal.aborted) loading.value = false
  }
}

watch(() => [props.accountId, props.week, props.active], load, { immediate: true })
onBeforeUnmount(() => request?.abort())

function range(window: WeeklyReport['current']) {
  const end = new Date(window.end).getTime() - (report.value?.completed ? 1 : 0)
  return `${dateFormat.format(new Date(window.start))} 至 ${dateFormat.format(end)}`
}

function money(key: MetricKey) {
  return key === 'paid_amount' || key === 'order_average'
}

function format(key: MetricKey, value: number | null) {
  if (value == null) return '—'
  return money(key) ? fmtMoney(value) : numbers.format(value)
}

function tone(value: number | null) {
  return value == null || value === 0 ? '' : value > 0 ? 'increase' : 'decrease'
}

function signed(key: MetricKey, value: number | null) {
  if (value == null) return '—'
  return `${value > 0 ? '+' : value < 0 ? '−' : ''}${format(key, Math.abs(value))}`
}

const cards = computed(() => {
  const data = report.value
  if (!data) return []
  return metrics.map(({ key, label }) => {
    const now = data.current.totals[key]
    const before = data.previous.totals[key]
    const delta = now == null || before == null ? null : Math.round((now - before) * 100) / 100
    const pct = delta != null && before && before > 0 ? Math.round(delta / before * 1000) / 10 : null
    return { key, label, now, before, delta, pct }
  })
})

const hasActivity = computed(() => [report.value?.current, report.value?.previous].some((window) =>
  window && (window.totals.inquiries > 0 || window.totals.paid_orders > 0),
))
const hasUnmatched = computed(() => Object.values(report.value?.unmatched ?? {}).some((item) => item.inquiries || item.paid_orders))
const option = computed(() => {
  const points = report.value?.points ?? []
  const key = chartMetric.value
  const { primary, muted, border } = chartPalette.value
  return {
    grid: { left: 6, right: 16, top: 32, bottom: 0, containLabel: true },
    legend: { top: 0, right: 8, textStyle: { color: muted } },
    tooltip: { trigger: 'axis', renderMode: 'richText', valueFormatter: (value: unknown) => typeof value === 'number' ? format(key, value) : '—' },
    xAxis: { type: 'category', data: points.map(({ label }) => label), axisLabel: { color: muted }, axisTick: { show: false } },
    yAxis: { type: 'value', minInterval: money(key) ? 0.01 : 1, splitNumber: 4,
      axisLabel: { color: muted, formatter: (value: number) => format(key, value) }, splitLine: { lineStyle: { color: border, type: 'dashed' } } },
    series: [
      { name: '本期', type: 'bar', data: points.map((point) => point.current?.[key] ?? null), itemStyle: { color: primary }, barMaxWidth: 18 },
      { name: '上期', type: 'bar', data: points.map((point) => point.previous?.[key] ?? null), itemStyle: { color: muted }, barMaxWidth: 18 },
    ],
  }
})

function openProduct(id: number, accountId = props.accountId) {
  void router.push({ query: {
    ...route.query, tab: 'product-review', period: undefined, review_week: props.week, product_id: id, account_id: accountId,
  } })
}
</script>

<template>
  <div class="weekly-report">
    <div v-if="failed" class="report-state" role="status">自动周报加载失败 <el-button link type="primary" @click="load">重试</el-button></div>
    <el-skeleton v-else-if="loading" :rows="6" animated />
    <el-empty v-else-if="report && !report.has_accounts" description="接入闲鱼账号并同步后即可自动生成周报" :image-size="68" />
    <template v-else-if="report">
      <div class="report-ranges">
        <span><b>本期</b> {{ range(report.current) }}</span>
        <span><b>上期</b> {{ range(report.previous) }}</span>
        <span>北京时间 · {{ report.completed ? '完整自然周' : '按同等进度对比' }}</span>
      </div>
      <div class="metric-grid">
        <button v-for="card in cards" :key="card.key" type="button" class="metric-card"
          :class="{ selected: chartMetric === card.key }" :aria-pressed="chartMetric === card.key" @click="chartMetric = card.key">
          <span>{{ card.label }}</span>
          <strong>{{ format(card.key, card.now) }}</strong>
          <small>上期 {{ format(card.key, card.before) }}</small>
          <small :class="tone(card.delta)">{{ signed(card.key, card.delta) }}
            <template v-if="card.pct != null">（{{ card.pct > 0 ? '+' : '' }}{{ card.pct }}%）</template>
          </small>
        </button>
      </div>
      <p v-if="!hasActivity" class="report-state">这两周的所选时段暂无已同步的付款或商品咨询记录。可以先到商品管理和订单管理核对同步情况。</p>
      <EChart v-else :option="option" height="200px" />

      <section v-if="report.findings.length" class="report-section" aria-label="数据发现与优化建议">
        <h3>数据发现与优化建议</h3>
        <div class="finding-grid">
          <article v-for="finding in report.findings" :key="finding.title" class="finding">
            <h4>{{ finding.title }}</h4>
            <p class="evidence">{{ finding.evidence }}</p>
            <p>{{ finding.action }}</p>
            <el-button v-if="finding.product_id" link type="primary" @click="openProduct(finding.product_id)">查看商品复盘</el-button>
          </article>
        </div>
      </section>
      <section v-if="report.products.length" class="report-section" aria-label="变化较大的商品">
        <h3>变化较大的商品</h3>
        <el-table :data="report.products" row-key="id">
          <el-table-column label="商品 / 账号" min-width="190">
            <template #default="{ row }"><div class="item-title" :title="row.title">{{ row.title || row.item_id }}</div><small>{{ accounts.nameOf(row.account_id) }}</small></template>
          </el-table-column>
          <el-table-column v-for="metric in metrics.slice(0, 3)" :key="metric.key" :label="metric.label" min-width="118">
            <template #default="{ row }">
              <span>{{ format(metric.key, row.previous[metric.key]) }} → {{ format(metric.key, row.current[metric.key]) }}</span>
              <small class="delta" :class="tone(row.delta[metric.key])">{{ signed(metric.key, row.delta[metric.key]) }}</small>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="95">
            <template #default="{ row }"><el-button link type="primary" @click="openProduct(row.id, row.account_id)">商品复盘</el-button></template>
          </el-table-column>
        </el-table>
      </section>
      <p v-if="hasUnmatched" class="report-note">
        本期有 {{ report.unmatched.current.paid_orders }} 笔付款、{{ report.unmatched.current.inquiries }} 个咨询会话未匹配到已同步商品，上期分别为 {{ report.unmatched.previous.paid_orders }} 笔和 {{ report.unmatched.previous.inquiries }} 个。这些记录计入上方汇总。
      </p>
      <p class="report-note">咨询按商品会话去重，付款按核实时间统计，金额未扣退款。增幅仅在上期大于 0 时计算。浏览和想要目前只有最新累计值。</p>
    </template>
  </div>
</template>

<style scoped>
.report-ranges { display: flex; gap: 4px 16px; flex-wrap: wrap; margin-bottom: 12px; color: var(--xh-muted); font-size: var(--xh-fs-xs); }
.report-ranges b { color: var(--xh-text-2); }
.metric-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 10px; }
.metric-card { display: grid; gap: 3px; padding: 12px 16px; min-width: 0; border: 1px solid transparent; border-radius: var(--xh-radius-md); background: var(--xh-fill); color: var(--xh-text-2); text-align: left; font: inherit; cursor: pointer; }
.metric-card.selected { background: var(--xh-primary-soft); border-color: var(--xh-primary); }
.metric-card:hover, .metric-card:focus-visible { border-color: var(--xh-primary); }
.metric-card strong { color: var(--xh-text); font-size: var(--xh-fs-xxl); font-variant-numeric: tabular-nums; overflow-wrap: anywhere; }
small, .report-state, .report-note { color: var(--xh-muted); font-size: var(--xh-fs-xs); line-height: 1.55; }
.increase { color: var(--xh-success); }
.decrease { color: var(--xh-danger); }
.report-section { margin-top: 18px; }
.report-section h3 { margin: 0 0 10px; font-size: var(--xh-fs-lg); }
.finding-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(240px, 100%), 1fr)); gap: 10px; }
.finding { padding: 12px 14px; border: 1px solid var(--xh-border); border-radius: var(--xh-radius-md); color: var(--xh-text-2); }
.finding h4 { color: var(--xh-text); margin: 0; }
.finding p { margin: 6px 0; line-height: 1.55; overflow-wrap: anywhere; }
.evidence { font-weight: 500; }
.report-note { margin: 10px 0 0; }
.item-title { font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.delta { display: block; }
@media (max-width: 640px) {
  .metric-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
  .metric-card { padding: 9px 10px; }
}
</style>
