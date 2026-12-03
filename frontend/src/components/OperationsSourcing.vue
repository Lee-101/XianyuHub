<script setup lang="ts">
import { onBeforeUnmount, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import {
  addRecommendedCandidate, getSourcingProfile, getSourcingRecommendations, saveSourcingProfile,
  type SourcingProfile, type SourcingRecommendation, type SourcingRecommendations,
} from '@/api/operations'
import { fmtMoney, fmtTime, itemUrl } from '@/utils/format'

const props = defineProps<{ active: boolean; accountId?: number }>()
const emit = defineEmits<{ viewCandidates: [accountId: number] }>()
const form = reactive({ keywords: '', excluded: '', min: undefined as number | undefined,
  max: undefined as number | undefined, profit: undefined as number | undefined })
const report = ref<SourcingRecommendations>()
const loading = ref(false)
const saving = ref(false)
const failed = ref(false)
const adding = ref<string>()
let request: AbortController | undefined
let saveRequest: AbortController | undefined
let addRequest: AbortController | undefined

const amountFields = [
  { key: 'min', label: '最低售价（元）' }, { key: 'max', label: '最高售价（元）' },
  { key: 'profit', label: '目标单笔利润（元）' },
] as const

function applyProfile(profile: SourcingProfile) {
  Object.assign(form, {
    keywords: profile.keywords.join('、'), excluded: profile.excluded_keywords.join('、'),
    min: profile.min_price_cents == null ? undefined : profile.min_price_cents / 100,
    max: profile.max_price_cents == null ? undefined : profile.max_price_cents / 100,
    profit: profile.target_profit_cents == null ? undefined : profile.target_profit_cents / 100,
  })
}

function words(value: string) {
  return [...new Set(value.split(/[,，、;；\n]/).map((part) => part.trim()).filter(Boolean))]
}

function cents(value?: number) {
  return value == null || !Number.isFinite(value) ? null : Math.round(value * 100)
}

function price(value: number) { return fmtMoney(value / 100) }

async function load() {
  request?.abort()
  report.value = undefined
  failed.value = false
  const id = props.accountId
  if (!props.active || id == null) return
  const pending = new AbortController()
  request = pending
  loading.value = true
  try {
    const [profile, recommendations] = await Promise.all([
      getSourcingProfile(id, pending.signal), getSourcingRecommendations(id, pending.signal),
    ])
    if (pending.signal.aborted) return
    applyProfile(profile)
    report.value = recommendations
  } catch {
    if (!pending.signal.aborted) failed.value = true
  } finally {
    if (!pending.signal.aborted) loading.value = false
  }
}

async function save() {
  const id = props.accountId
  if (id == null || saving.value) return
  const keywords = words(form.keywords)
  const excluded = words(form.excluded)
  if (!keywords.length || keywords.length > 8 || excluded.length > 12 || [...keywords, ...excluded].some((word) => word.length > 32)) {
    ElMessage.warning('请填写 1 至 8 个主打关键词和最多 12 个排除词，每个词最多 32 个字符')
    return
  }
  if (form.max != null && ((form.min != null && form.min > form.max) || (form.profit != null && form.profit > form.max))) {
    ElMessage.warning('最高售价需大于或等于最低售价和目标利润')
    return
  }
  saving.value = true
  const pending = new AbortController()
  saveRequest = pending
  try {
    await saveSourcingProfile(id, {
      keywords, excluded_keywords: excluded,
      min_price_cents: cents(form.min), max_price_cents: cents(form.max), target_profit_cents: cents(form.profit),
    }, pending.signal)
    if (!pending.signal.aborted && id === props.accountId && props.active) {
      ElMessage.success('店铺定位已保存')
      await load()
    }
  } catch {
    // API client reports rejected writes.
  } finally {
    saving.value = false
  }
}

async function shortlist(item: SourcingRecommendation) {
  const accountId = props.accountId
  if (accountId == null || adding.value) return
  if (item.candidate_id != null) {
    emit('viewCandidates', accountId)
    return
  }
  const pending = new AbortController()
  addRequest = pending
  adding.value = item.item_id
  try {
    const saved = await addRecommendedCandidate(accountId, item.item_id, pending.signal)
    if (!pending.signal.aborted && accountId === props.accountId && props.active) {
      const current = report.value?.items.find(({ item_id }) => item_id === item.item_id)
      if (current) current.candidate_id = saved.id
      ElMessage.success('已加入本店候选')
    }
  } catch {
    // The API client reports errors when the recommendation has changed.
  } finally {
    adding.value = undefined
  }
}

watch(() => [props.active, props.accountId], load, { immediate: true })
onBeforeUnmount(() => {
  request?.abort()
  saveRequest?.abort()
  addRequest?.abort()
})
</script>

<template>
  <el-empty v-if="accountId == null" description="先选择要做选品的店铺" :image-size="72" />
  <el-skeleton v-else-if="loading" :rows="5" animated />
  <div v-else-if="failed" class="sub">选品数据加载失败 <el-button link type="primary" @click="load">重试</el-button></div>
  <div v-else-if="report" class="sourcing">
    <section class="profile" aria-label="店铺定位">
      <h3>店铺定位</h3>
      <el-form label-position="top" :disabled="saving" @submit.prevent="save">
        <div class="keywords">
          <el-form-item label="主打品类关键词" required><el-input v-model="form.keywords" placeholder="例如 收纳盒、桌面支架" maxlength="280" /></el-form-item>
          <el-form-item label="排除关键词"><el-input v-model="form.excluded" placeholder="例如 二手、残次" maxlength="400" /></el-form-item>
        </div>
        <div class="prices">
          <el-form-item v-for="field in amountFields" :key="field.key" :label="field.label">
            <el-input-number v-model="form[field.key]" :min="0" :max="1000000" :precision="2" :controls="false" placeholder="选填" />
          </el-form-item>
        </div>
        <el-button type="primary" native-type="submit" :loading="saving">保存定位并推荐</el-button>
      </el-form>
    </section>

    <section aria-label="候选商品推荐">
      <div class="result-head">
        <h3>候选商品推荐</h3>
        <span v-if="report.configured" class="sub">近 {{ report.sample_days }} 天雷达样本 {{ report.sample_count }} 件 · 符合定位 {{ report.matched_count }} 件</span>
      </div>
      <el-empty v-if="!report.configured" description="保存店铺定位后查看推荐" :image-size="60" />
      <el-empty v-else-if="!report.sample_count" description="该店铺暂无近期可用雷达样本。可在选品雷达关联店铺并运行任务。" :image-size="60" />
      <el-empty v-else-if="!report.items.length" description="近期样本暂无符合定位的商品，可以调整关键词或价格范围。" :image-size="60" />
      <div v-else class="results">
        <article v-for="item in report.items" :key="item.item_id" class="recommendation">
          <div class="result-head entry-head">
            <h4>{{ item.title || item.item_id }}</h4>
            <el-tag :type="item.verdict === 'recommend' ? 'success' : 'warning'" size="small">{{ item.verdict === 'recommend' ? '雷达推荐' : '需核实' }}</el-tag>
          </div>
          <p class="sub">符合「{{ item.keyword }}」· {{ item.task_name }} · {{ fmtTime(item.last_seen_at) }}</p>
          <dl class="numbers">
            <div><dt>样本挂牌价</dt><dd>{{ price(item.listing_price_cents) }}</dd></div>
            <div><dt>想要</dt><dd>{{ item.want_count ?? '—' }}</dd></div>
            <div><dt>浏览</dt><dd>{{ item.browse_count ?? '—' }}</dd></div>
          </dl>
          <p v-if="item.comparison_prices.count > 1">同类带内挂牌 {{ price(item.comparison_prices.min_cents) }} 至 {{ price(item.comparison_prices.max_cents) }} · {{ item.comparison_prices.count }} 个样本</p>
          <p v-else class="sub">同类暂有 1 个样本，价格需要再核实。</p>
          <p v-if="item.max_total_cost_cents != null">按该挂牌价和目标利润，总成本需不超过 <b>{{ price(item.max_total_cost_cents) }}</b>。</p>
          <p class="sub">待核查 · {{ item.checks.length ? item.checks.join('、') : '实际进货价、运费和售后条件' }}</p>
          <div class="result-actions">
            <el-link type="primary" :href="itemUrl(item.item_id)" target="_blank" rel="noopener">查看雷达样本</el-link>
            <el-button link type="primary" :loading="adding === item.item_id" :disabled="!!adding" @click="shortlist(item)">
              {{ item.candidate_id == null ? '加入本店候选' : '查看本店候选' }}
            </el-button>
          </div>
        </article>
      </div>
    </section>
  </div>
</template>

<style scoped>
.sourcing { display: grid; gap: 16px; }
.profile, .recommendation { padding: 14px; border: 1px solid var(--xh-border); border-radius: var(--xh-radius-md); }
h3, h4, p { margin: 0; }
h3 { font-size: var(--xh-fs-lg); }
h4 { font-size: var(--xh-fs-md); overflow-wrap: anywhere; }
.profile > h3 { margin-bottom: 12px; }
.keywords, .prices, .results { display: grid; gap: 0 12px; }
.keywords, .results { grid-template-columns: repeat(2,minmax(0,1fr)); }
.prices { grid-template-columns: repeat(3,minmax(0,1fr)); }
.results { gap: 10px; }
.prices :deep(.el-input-number) { width: 100%; }
.result-head, .result-actions { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 4px 8px; }
.result-head { margin-bottom: 9px; }
.entry-head { margin-bottom: 0; }
.recommendation { display: grid; align-content: start; gap: 6px; }
.sub { color: var(--xh-muted); font-size: var(--xh-fs-xs); overflow-wrap: anywhere; }
.numbers { display: grid; grid-template-columns: 1.35fr 1fr 1fr; gap: 8px; margin: 4px 0; padding: 8px; border-radius: var(--xh-radius-sm); background: var(--xh-fill); }
.numbers div { min-width: 0; overflow-wrap: anywhere; }
.numbers dt { color: var(--xh-text-2); font-size: var(--xh-fs-xs); }
.numbers dd { margin: 0; font-weight: 600; }
@media (max-width: 720px) { .results, .keywords, .prices { grid-template-columns: 1fr; } }
</style>
