<script setup lang="ts">
import { computed } from 'vue'
import { ArrowRight } from '@element-plus/icons-vue'
import type { Dashboard } from '@/api/dashboard'
import DashboardLlmUsage from '@/components/DashboardLlmUsage.vue'
import { accountStatusMap, parseDate } from '@/utils/format'

const props = defineProps<{
  system: Dashboard['system']
  events: Dashboard['risk_events']
  accounts: { id: number; label: string }[]
}>()

const numbers = new Intl.NumberFormat('zh-CN')
const beijingTime = new Intl.DateTimeFormat('zh-CN', {
  timeZone: 'Asia/Shanghai', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
})
const tiers = [
  { key: 'chat', label: '客服问答' }, { key: 'vision', label: '多模态视觉' }, { key: 'fast', label: '意图分类' },
]
const providers: Record<string, string> = {
  openai_compatible: 'OpenAI 兼容接口', anthropic: 'Anthropic',
}
const jobNames: Record<string, string> = {
  'account.keepalive': '账号保活检查',
  'guard.heal': '风控状态巡检',
  'buyer.price_watch': '关注商品价格监控',
  'goods.publish_due': '定时商品发布',
  'goods.polish_all': '在售商品定时擦亮',
  'order.retry_failed': '失败发货重试',
  'order.remind_unshipped': '未发货订单提醒',
  'order.sync': '店铺订单同步',
}

const engine = computed(() => props.system.llm)
const tokenCount = computed(() => engine.value.usage_today.input_tokens + engine.value.usage_today.output_tokens)
const budget = computed(() => engine.value.usage_today.budget)
const exhausted = computed(() => budget.value > 0 && tokenCount.value >= budget.value)
const engineLabel = computed(() => engine.value.available ? '可用' : exhausted.value ? '已达今日限额' : '不可用')
const accountNames = computed(() => new Map(props.accounts.map(({ id, label }) => [id, label])))
const pendingRiskCount = computed(() => props.events.filter(({ resolved }) => !resolved).length)
const risks = computed(() => [...props.events].sort((a, b) => Number(a.resolved) - Number(b.resolved) || b.id - a.id))
const jobs = computed(() => [...props.system.jobs].sort((a, b) => {
  const aTime = parseDate(a.next_run)?.getTime() ?? Infinity
  const bTime = parseDate(b.next_run)?.getTime() ?? Infinity
  return (aTime === bTime ? 0 : aTime - bTime) || a.id.localeCompare(b.id)
}))

function jobLabel(id: string) {
  const task = /^buyer\.task\.(\d+)(\.retry)?$/.exec(id)
  if (task) return `选品监控 #${task[1]}${task[2] ? '重试' : ''}`
  return jobNames[id] ?? id
}

function formatTime(iso: string | null) {
  const date = parseDate(iso)
  return date ? beijingTime.format(date) : '—'
}
</script>

<template>
  <div class="system-panels">
    <div class="system-grid">
      <section class="system-card" aria-label="AI 大模型服务引擎">
        <div class="panel-head">
          <h3>AI 大模型服务引擎</h3>
          <el-tag size="small" :type="engine.available ? 'success' : 'warning'">{{ engineLabel }}</el-tag>
          <router-link to="/llm" class="more">模型配置<el-icon><ArrowRight /></el-icon></router-link>
        </div>
        <div class="engine-stats">
          <div><span>当前接入</span><strong>{{ providers[engine.provider] || engine.provider || '—' }}</strong></div>
          <div><span>今日调用</span><strong>{{ numbers.format(engine.usage_today.calls) }} 次</strong></div>
          <div>
            <span>今日 Token</span>
            <strong>{{ numbers.format(tokenCount) }}<template v-if="budget > 0"> / {{ numbers.format(budget) }}</template></strong>
          </div>
        </div>
        <dl class="models">
          <div v-for="tier in tiers" :key="tier.key"><dt>{{ tier.label }}</dt><dd>{{ engine.models[tier.key] || '—' }}</dd></div>
        </dl>
        <DashboardLlmUsage />
      </section>

      <section class="system-card" aria-label="风控记录">
        <div class="panel-head">
          <h3>风控记录</h3>
          <span class="hint">近 7 天</span>
          <el-tag v-if="pendingRiskCount" class="risk-count" size="small" type="warning">{{ pendingRiskCount }} 项待处理</el-tag>
        </div>
        <p v-if="!risks.length" class="empty">近 7 天暂无风控记录</p>
        <ul v-else class="risk-list">
          <li v-for="risk in risks" :key="risk.id">
            <div class="risk-head">
              <strong>{{ risk.account_id == null ? '系统' : accountNames.get(risk.account_id) || `账号 ${risk.account_id}` }}</strong>
              <el-tag size="small" :type="risk.resolved ? 'success' : 'warning'">
                {{ risk.resolved ? '已处理' : accountStatusMap[risk.state]?.label || '待处理' }}
              </el-tag>
            </div>
            <p v-if="risk.reason" class="reason">{{ risk.reason }}</p>
            <time class="hint" :datetime="risk.created_at">{{ formatTime(risk.created_at) }}</time>
          </li>
        </ul>
      </section>
    </div>

    <section class="system-card" aria-label="常驻自动化巡检队列">
      <div class="panel-head">
        <h3>常驻自动化巡检队列</h3>
        <span v-if="jobs.length" class="hint">{{ jobs.length }} 个任务 · 北京时间</span>
      </div>
      <p v-if="!jobs.length" class="empty">暂无可展示的调度任务</p>
      <table v-else class="queue">
        <thead><tr><th scope="col">任务</th><th scope="col">调度状态</th><th scope="col">下次执行</th></tr></thead>
        <tbody>
          <tr v-for="job in jobs" :key="job.id">
            <td>{{ jobLabel(job.id) }}</td>
            <td><el-tag size="small" :type="job.next_run ? 'success' : 'info'">{{ job.next_run ? '已调度' : '未排期' }}</el-tag></td>
            <td>
              <time v-if="job.next_run" :datetime="job.next_run">{{ formatTime(job.next_run) }}</time>
              <span v-else>—</span>
            </td>
          </tr>
        </tbody>
      </table>
    </section>
  </div>
</template>

<style scoped>
.system-panels { display: grid; gap: 16px; }
.system-grid { display: grid; grid-template-columns: minmax(0, 2fr) minmax(0, 1fr); gap: 16px; }
.system-card { min-width: 0; padding: 20px; border: 1px solid var(--xh-border); border-radius: var(--xh-radius-lg); background: var(--xh-card); }
.panel-head, .risk-head { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 10px; }
.panel-head { margin-bottom: 14px; }
.panel-head h3 { margin: 0; font-size: var(--xh-fs-lg); font-weight: 600; }
.hint { color: var(--xh-muted); font-size: var(--xh-fs-xs); }
.more { display: inline-flex; align-items: center; gap: 2px; margin-left: auto; color: var(--xh-primary); text-decoration: none; }
.risk-count { margin-left: auto; }
.engine-stats { display: grid; grid-template-columns: 1.4fr 1fr 1fr; gap: 8px; }
.engine-stats div { display: grid; gap: 3px; min-width: 0; padding: 10px; border-radius: var(--xh-radius-md); background: var(--xh-fill); }
.engine-stats span { color: var(--xh-muted); font-size: var(--xh-fs-xs); }
.engine-stats strong, .models dd, .risk-head strong, .queue td { overflow-wrap: anywhere; }
.models { margin: 10px 0 0; }
.models div { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 2fr); gap: 8px; padding: 7px 0; border-bottom: 1px solid var(--xh-border); }
.models dt { color: var(--xh-text-2); }
.models dd { margin: 0; text-align: right; }
.risk-list { max-height: 240px; margin: 0; padding: 0; list-style: none; overflow: auto; }
.risk-list li { padding: 8px 0; border-bottom: 1px solid var(--xh-border); }
.risk-head { justify-content: space-between; }
.reason { margin: 4px 0 0; color: var(--xh-text-2); overflow-wrap: anywhere; }
.queue { width: 100%; border-collapse: collapse; text-align: left; }
.queue th, .queue td { padding: 9px 10px; border-bottom: 1px solid var(--xh-border); }
.queue th { color: var(--xh-text-2); background: var(--xh-fill); font-weight: 500; }
.queue th:last-child, .queue td:last-child { text-align: right; }
.empty { margin: 0; padding: 14px 0; color: var(--xh-muted); }
@media (max-width: 1100px) { .system-grid { grid-template-columns: minmax(0, 1fr); } }
@media (max-width: 640px) { .system-card { padding: 16px; } .queue th, .queue td { padding: 8px 4px; } }
</style>
