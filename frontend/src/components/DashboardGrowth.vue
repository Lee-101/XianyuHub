<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { DataLine, Star, View } from '@element-plus/icons-vue'
import { getDashboardGrowth, type GrowthMetric, type GrowthPeriod } from '@/api/dashboard'
import type { MyItem } from '@/api/goods'
import { fmtMoney } from '@/utils/format'
import { useChartPalette } from '@/composables/useChartPalette'
import EChart from './EChart.vue'

const props = defineProps<{ accounts: { id: number; label: string }[]; items: MyItem[]; embedded?: boolean }>()
const chartPalette = useChartPalette()

const periods: { label: string; value: GrowthPeriod }[] = [
  { label: '日', value: 'day' }, { label: '周', value: 'week' }, { label: '月', value: 'month' },
]
const period = ref<GrowthPeriod>('week')
const account = ref<number | 'all'>('all')
const metric = ref<GrowthMetric>('paid_amount')
const growth = ref<Awaited<ReturnType<typeof getDashboardGrowth>> | null>(null)
const failed = ref(false)
let request: AbortController | undefined
let timer: number | undefined

async function load() {
  request?.abort()
  const pending = new AbortController()
  request = pending
  failed.value = false
  try {
    const result = await getDashboardGrowth(period.value, account.value === 'all' ? undefined : account.value, pending.signal)
    if (!pending.signal.aborted) growth.value = result
  } catch {
    if (!pending.signal.aborted) failed.value = true
  }
}

watch([period, account], () => {
  growth.value = null
  void load()
}, { immediate: true })
watch(() => props.accounts, (accounts) => {
  if (account.value !== 'all' && (accounts.length < 2 || !accounts.some(({ id }) => id === account.value))) {
    account.value = 'all'
  }
})
onMounted(() => { timer = window.setInterval(load, 60_000) })
onBeforeUnmount(() => {
  window.clearInterval(timer)
  request?.abort()
})

const labels: Record<GrowthMetric, string> = {
  paid_amount: '付款金额', paid_orders: '付款订单', inquiries: '商品咨询', order_average: '客单价',
}
const metricKeys = Object.keys(labels) as GrowthMetric[]
const periodNames = { day: ['今日', '昨日'], week: ['本周', '上周'], month: ['本月', '上月'] }
const countFormat = new Intl.NumberFormat('zh-CN')
const rangeFormat = new Intl.DateTimeFormat('zh-CN', {
  timeZone: 'Asia/Shanghai', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
})

const comparisonRanges = computed(() => {
  if (!growth.value) return []
  return [growth.value.current, growth.value.previous].map(({ start, end }, i) =>
    `${periodNames[period.value][i]} ${rangeFormat.format(new Date(start))} 至 ${rangeFormat.format(new Date(end))}`,
  )
})

function isMoney(key: GrowthMetric) {
  return key === 'paid_amount' || key === 'order_average'
}

function formatValue(key: GrowthMetric, value: number | null | undefined) {
  if (value == null || !growth.value?.has_accounts) return '—'
  return isMoney(key) ? fmtMoney(value) : countFormat.format(value)
}

const cards = computed(() => metricKeys.map((key) => {
  const current = growth.value?.current.totals[key]
  const previous = growth.value?.previous.totals[key]
  const available = growth.value?.has_accounts && current != null && previous != null
  const change = available ? Math.round((current - previous) * 100) / 100 : null
  const percent = change != null && previous ? Math.round(change / previous * 1000) / 10 : null
  return { key, current, previous, change, percent }
}))

const productStats = computed(() => {
  const accountIds = new Set(account.value === 'all' ? props.accounts.map(({ id }) => id) : [account.value])
  const active = props.items.filter((item) => item.status === 'on_sale' && accountIds.has(item.account_id))
  const available = ([['browse_cnt', '浏览', View], ['want_cnt', '想要', Star]] as const).map(([key, label, icon]) => {
    const known = active.filter((item) => item[key] != null)
    return {
      label,
      icon,
      value: known.length ? countFormat.format(known.reduce((sum, item) => sum + (item[key] ?? 0), 0)) : '—',
      hint: known.length ? `${known.length}/${active.length} 件在售商品有数据` : '暂无同步数据',
    }
  })
  return [...available, { label: '曝光', icon: DataLine, value: '—', hint: '暂无曝光数据源' }]
})

const chartData = computed(() => growth.value?.points ?? [])
const hasChart = computed(() => growth.value?.has_accounts && chartData.value.some((point) =>
  point.current?.[metric.value] != null || point.previous?.[metric.value] != null,
))
const chartOption = computed(() => {
  const key = metric.value
  const [current, previous] = periodNames[period.value]
  const { primary, border, muted } = chartPalette.value
  return {
    grid: { left: 6, right: 16, top: 36, bottom: 4, containLabel: true },
    legend: { top: 4, right: 10, textStyle: { color: muted } },
    tooltip: { trigger: 'axis', renderMode: 'richText', valueFormatter: (value: unknown) =>
      typeof value === 'number' ? formatValue(key, value) : '—' },
    xAxis: {
      type: 'category', data: chartData.value.map((point) => point.label),
      axisTick: { show: false }, axisLabel: { color: muted, hideOverlap: true },
      axisLine: { lineStyle: { color: border } },
    },
    yAxis: {
      type: 'value', min: 0, minInterval: isMoney(key) ? 0.01 : 1, splitNumber: 4,
      axisLabel: { color: muted, formatter: (value: number) => formatValue(key, value) },
      splitLine: { lineStyle: { color: border, type: 'dashed' } },
    },
    series: [
      { type: 'line', name: current, data: chartData.value.map((point) => point.current?.[key] ?? null),
        itemStyle: { color: primary }, symbol: 'circle', symbolSize: 5 },
      { type: 'line', name: previous, data: chartData.value.map((point) => point.previous?.[key] ?? null),
        itemStyle: { color: muted }, lineStyle: { type: 'dashed' }, symbol: 'circle', symbolSize: 4 },
    ],
  }
})
</script>

<template>
  <div :class="{ embedded }">
    <div v-if="!embedded || accounts.length > 1" class="panel-head">
      <h3 v-if="!embedded">经营趋势</h3>
      <div v-if="accounts.length > 1" class="account-filter">
        <span>闲鱼账号</span>
        <el-select v-model="account" aria-label="筛选经营与商品数据的闲鱼账号" size="small" class="account-select">
          <el-option label="全部账号" value="all" />
          <el-option v-for="option in accounts" :key="option.id" :label="option.label" :value="option.id" />
        </el-select>
      </div>
    </div>

    <div class="analytics">
      <div class="trend">
        <div class="trend-toolbar">
          <el-segmented v-model="period" :options="periods" size="small" aria-label="趋势统计周期" />
          <span v-if="growth" class="hint">北京时间{{ growth.clipped ? ' · 按较短月份对齐' : '' }}</span>
        </div>
        <div v-if="growth" class="ranges">
          <span v-for="range in comparisonRanges" :key="range">{{ range }}</span>
        </div>

        <div v-if="failed" class="status">
          {{ growth ? '刷新失败，当前为上次加载的数据' : '经营趋势加载失败' }}
          <el-button text type="primary" size="small" @click="load">重试</el-button>
        </div>
        <el-skeleton v-if="!growth && !failed" class="trend-loading" :rows="5" animated />
        <template v-if="growth">
          <div class="metric-grid">
            <button v-for="card in cards" :key="card.key" class="metric" :class="{ selected: metric === card.key }"
              type="button" :aria-pressed="metric === card.key" @click="metric = card.key">
              <span class="metric-label">{{ labels[card.key] }}</span>
              <strong>{{ formatValue(card.key, card.current) }}</strong>
              <span class="hint">{{ periodNames[period][1] }} {{ formatValue(card.key, card.previous) }}</span>
              <span v-if="card.change != null" class="hint" :class="{ up: card.change > 0, down: card.change < 0 }">
                {{ card.change > 0 ? '+' : card.change < 0 ? '−' : '' }}{{ formatValue(card.key, Math.abs(card.change)) }}
                <template v-if="card.percent != null">（{{ card.percent > 0 ? '+' : '' }}{{ card.percent }}%）</template>
              </span>
              <span v-else class="hint">增减量 —</span>
            </button>
          </div>
          <EChart v-if="hasChart" :option="chartOption" height="212px" />
          <div v-else class="status chart-empty">{{ growth.has_accounts ? '该指标暂无时间分布' : '接入闲鱼账号并同步后可查看趋势' }}</div>
          <p v-if="growth.has_accounts" class="hint basis">
            <template v-if="metric === 'inquiries'">按收到买家消息的时间统计关联商品的会话，周期内同一会话只计一次。</template>
            <template v-else>按已核实的付款时间统计，金额未扣退款。金额和客单价使用有金额记录的订单。</template>
            仅统计已同步记录，上期为 0 时省略百分比。
          </p>
        </template>
      </div>

      <div class="snapshot">
        <div class="panel-head snapshot-head">
          <h4>商品数据</h4>
          <span class="hint">在售商品 · 最新累计</span>
        </div>
        <div v-for="stat in productStats" :key="stat.label" class="snapshot-row">
          <el-icon class="snapshot-icon"><component :is="stat.icon" /></el-icon>
          <div class="snapshot-label">
            <span class="metric-label">{{ stat.label }}</span>
            <span class="hint">{{ stat.hint }}</span>
          </div>
          <strong :class="{ missing: stat.value === '—' }">{{ stat.value }}</strong>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.panel-head { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 12px; }
.panel-head h3, .panel-head h4 { margin: 0; font-size: var(--xh-fs-lg); font-weight: 600; }
.account-filter { display: flex; align-items: center; gap: 8px; min-width: 0; color: var(--xh-text-2); font-size: var(--xh-fs-sm); }
.account-filter > span { flex-shrink: 0; }
.account-select { width: 168px; min-width: 0; }
.analytics { display: grid; grid-template-columns: minmax(0, 2fr) minmax(0, 1fr); gap: 24px; align-items: start; }
.embedded .analytics { grid-template-columns: minmax(0, 1fr); gap: 16px; }
.trend-toolbar { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px 12px; margin-bottom: 8px; }
.ranges { display: flex; flex-wrap: wrap; gap: 4px 14px; margin-bottom: 12px; }
.ranges, .hint { color: var(--xh-muted); font-size: var(--xh-fs-xs); }
.metric-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 8px; }
.metric {
  display: flex; flex-direction: column; align-items: flex-start; gap: 4px; min-width: 0;
  padding: 10px 12px; border-radius: var(--xh-radius-md); border: 1px solid transparent;
  background: var(--xh-fill); color: var(--xh-text); text-align: left; font: inherit;
}
button.metric { cursor: pointer; }
button.metric:hover, button.metric:focus-visible { border-color: var(--xh-primary); }
.metric.selected { background: var(--xh-primary-soft); border-color: var(--xh-primary); }
.metric-label { color: var(--xh-text-2); font-size: var(--xh-fs-sm); }
.metric strong, .snapshot-row strong { font-size: clamp(16px, 2vw, 23px); font-weight: 600; line-height: 1.3; font-variant-numeric: tabular-nums; overflow-wrap: anywhere; }
.up { color: var(--xh-success); }
.down { color: var(--xh-danger); }
.status { margin: 8px 0; color: var(--xh-muted); font-size: var(--xh-fs-sm); }
.chart-empty { padding: 24px 0; text-align: center; }
.trend-loading { min-height: 318px; padding-top: 12px; }
.basis { margin: 8px 0 0; line-height: 1.55; }
.snapshot { padding-left: 24px; border-left: 1px solid var(--xh-border); }
.snapshot-head { min-height: 24px; }
.snapshot-row { display: flex; align-items: center; gap: 10px; min-width: 0; margin-top: 8px; padding: 12px; background: var(--xh-fill); border-radius: var(--xh-radius-md); }
.snapshot-icon { flex: none; width: 32px; height: 32px; border-radius: var(--xh-radius-sm); color: var(--xh-primary); background: var(--xh-primary-soft); }
.snapshot-label { display: flex; flex: 1; flex-direction: column; gap: 2px; min-width: 0; }
.snapshot-row strong { text-align: right; max-width: 45%; }
.snapshot-row strong.missing { color: var(--xh-muted); }
@media (max-width: 1100px) {
  .analytics { grid-template-columns: minmax(0, 1fr); gap: 16px; }
  .snapshot { border-left: 0; padding-left: 0; border-top: 1px solid var(--xh-border); padding-top: 16px; }
}
@media (max-width: 640px) {
  .metric-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .metric { padding: 8px; }
}
</style>
