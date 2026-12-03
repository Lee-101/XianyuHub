<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Plus, Refresh, Search } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { getDashboard, type Dashboard, type GrowthPeriod } from '@/api/dashboard'
import { listItems, type MyItem } from '@/api/goods'
import {
  createCandidate,
  createCandidateDraft,
  linkCandidateListing,
  listCandidates,
  listWeeklyReviews,
  saveWeeklyReview,
  updateCandidate,
  type Candidate,
  type CandidateStage,
  type WeeklyReview,
} from '@/api/operations'
import { useMobile } from '@/composables/useMobile'
import OperationsProductReview from '@/components/OperationsProductReview.vue'
import OperationsWeeklyReport from '@/components/OperationsWeeklyReport.vue'
import OperationsSourcing from '@/components/OperationsSourcing.vue'
import { useAccountsStore } from '@/stores/accounts'
import { useAuthStore } from '@/stores/auth'
import { fmtMoney, itemUrl } from '@/utils/format'

const router = useRouter()
const route = useRoute()
const accounts = useAccountsStore()
const auth = useAuthStore()
const operationsAccounts = computed(() => accounts.list.filter(({ id }) => auth.hasStoreRole('operations', id)))
const mobile = useMobile()
const tabs = ['products', 'product-review', 'recommendations', 'candidates', 'review']
const tab = computed({
  get: () => typeof route.query.tab === 'string' && tabs.includes(route.query.tab) ? route.query.tab : 'products',
  set: (value: string) => { void router.replace({ query: { ...route.query, tab: value === 'products' ? undefined : value } }) },
})
const items = ref<MyItem[]>([])
const productsLoading = ref(true)
const productsFailed = ref(false)
const productSearch = ref('')

function queryId(value: unknown) {
  return typeof value === 'string' && /^[1-9]\d*$/.test(value) && Number.isSafeInteger(Number(value)) ? Number(value) : undefined
}

const productAccount = computed({
  get: () => queryId(route.query.account_id),
  set: (value: number | undefined) => {
    void router.replace({ query: { ...route.query, account_id: value || undefined, product_id: undefined } })
  },
})
const selectedProduct = computed({
  get: () => queryId(route.query.product_id),
  set: (value: number | undefined) => {
    void router.replace({ query: { ...route.query, product_id: value || undefined } })
  },
})
const weeklyWeek = computed(() => typeof route.query.review_week === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(route.query.review_week)
  ? route.query.review_week : undefined)
const period = computed<GrowthPeriod>({
  get: () => route.query.period === 'day' || route.query.period === 'month' ? route.query.period : 'week',
  set: (value) => { void router.replace({ query: { ...route.query, period: value === 'week' ? undefined : value } }) },
})
const periods = [{ label: '日', value: 'day' }, { label: '周', value: 'week' }, { label: '月', value: 'month' }]
const accountProducts = computed(() => productAccount.value
  ? items.value.filter((item) => item.account_id === productAccount.value) : items.value)
const activeProducts = computed(() => {
  const query = productSearch.value.trim().toLowerCase()
  return accountProducts.value.filter((item) => item.status === 'on_sale'
    && (!query || item.title.toLowerCase().includes(query) || item.item_id.includes(query)))
})
const productCount = new Intl.NumberFormat('zh-CN')

function showProductReview(item: MyItem) {
  void router.push({ query: { ...route.query, tab: 'product-review', account_id: item.account_id, product_id: item.id,
    review_week: undefined } })
}

async function loadProducts() {
  productsLoading.value = true
  productsFailed.value = false
  try {
    const [list] = await Promise.all([listItems({}), accounts.load()])
    items.value = list
  } catch {
    productsFailed.value = true
  } finally {
    productsLoading.value = false
  }
}

const candidates = ref<Candidate[]>([])
const candidatesLoading = ref(false)
const candidatesFailed = ref(false)
let candidateRequest: AbortController | undefined
const reviews = ref<WeeklyReview[]>([])
const dashboard = ref<Dashboard>()
const loading = ref(true)
const saving = ref(false)
const candidateOpen = ref(false)
const flowShop = ref<number>()
const flowItem = ref<number>()
const flowBusy = ref(false)
const reviewOpen = ref(false)
const reviewOriginalWeek = ref<string>()
const stageFilter = ref<CandidateStage>()
const stages: Record<CandidateStage, string> = {
  candidate: '候选',
  sampled: '已验样',
  listed: '已上架',
  paused: '暂停',
}
const candidateFields = [
  { key: 'price', label: '预计售价' },
  { key: 'cost', label: '采购价' },
  { key: 'shipping', label: '发货运费' },
  { key: 'extras', label: '平台费及预计售后' },
] as const
const candidate = reactive({
  id: undefined as number | undefined,
  accountId: null as number | null,
  title: '',
  stage: 'candidate' as CandidateStage,
  supplier: '',
  price: undefined as number | undefined,
  cost: undefined as number | undefined,
  shipping: undefined as number | undefined,
  extras: undefined as number | undefined,
  next_step: '',
})
const review = reactive({
  week: '',
  paid_orders: undefined as number | undefined,
  refunds: undefined as number | undefined,
  settlement: undefined as number | undefined,
  expenses: undefined as number | undefined,
  findings: '',
  next_step: '',
})
const filteredCandidates = computed(() =>
  stageFilter.value ? candidates.value.filter((item) => item.stage === stageFilter.value) : candidates.value,
)
const pendingCandidates = computed(() => candidates.value.filter((item) => !item.listing_id && item.stage !== 'paused').slice(0, 5))
const focusedCandidate = computed(() => candidates.value.find((item) => item.id === candidate.id))
const flowItems = computed(() => items.value.filter((item) => item.account_id === flowShop.value))

function candidateStep(item: Candidate) {
  if (item.stage === 'paused') return stages.paused
  if (item.listing_id) return '已关联商品'
  if (item.draft_status === 'published') return '已发布，待同步'
  if (item.draft_status === 'unknown') return '待核对发布结果'
  if (item.draft_status === 'publishing') return '发布中'
  if (item.draft_status === 'scheduled') return '定时发布'
  if (item.draft_status === 'failed') return '发布失败'
  if (item.draft_id) return '发布草稿'
  return stages[item.stage]
}

async function loadCandidates() {
  candidateRequest?.abort()
  if (tab.value !== 'candidates' && tab.value !== 'products') return
  const pending = new AbortController()
  candidateRequest = pending
  candidates.value = []
  candidatesLoading.value = true
  candidatesFailed.value = false
  try {
    const items = await listCandidates(productAccount.value, pending.signal)
    if (!pending.signal.aborted) candidates.value = items
  } catch {
    if (!pending.signal.aborted) candidatesFailed.value = true
  } finally {
    if (!pending.signal.aborted) candidatesLoading.value = false
  }
}

function cents(value: number | null | undefined) {
  return value == null || !Number.isFinite(value) ? null : Math.round(value * 100)
}

function yuan(value: number | null | undefined) {
  return value == null ? undefined : value / 100
}

function showMoney(amount: number | null) {
  return amount == null ? '待补录' : `¥${(amount / 100).toFixed(2)}`
}

function mondayOf(date?: string) {
  const chinaDate = date ? new Date(`${date}T00:00:00Z`) : new Date(Date.now() + 8 * 60 * 60 * 1000)
  chinaDate.setUTCDate(chinaDate.getUTCDate() - ((chinaDate.getUTCDay() + 6) % 7))
  return chinaDate.toISOString().slice(0, 10)
}

const lastMonday = () => {
  const day = new Date(`${mondayOf()}T00:00:00Z`)
  day.setUTCDate(day.getUTCDate() - 7)
  return day.toISOString().slice(0, 10)
}

function selectWeek(date?: unknown) {
  const week = typeof date === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(date) ? mondayOf(date) : undefined
  void router.replace({ query: { ...route.query, review_week: week === mondayOf() ? undefined : week } })
}

async function refresh() {
  loading.value = true
  try {
    await Promise.allSettled([
      listWeeklyReviews().then((items) => { reviews.value = items }),
      getDashboard().then((data) => { dashboard.value = data }),
    ])
  } finally {
    loading.value = false
  }
}

function editCandidate(item?: Candidate) {
  Object.assign(candidate, {
    id: item?.id,
    accountId: item ? item.account_id : productAccount.value ?? null,
    title: item?.title ?? '',
    stage: item?.stage ?? 'candidate',
    supplier: item?.supplier ?? '',
    price: yuan(item?.price_cents),
    cost: yuan(item?.cost_cents),
    shipping: yuan(item?.shipping_cents),
    extras: yuan(item?.extras_cents),
    next_step: item?.next_step ?? '',
  })
  flowShop.value = candidate.accountId ?? productAccount.value
  flowItem.value = item?.listing_id ?? undefined
  candidateOpen.value = true
}

async function openCandidateDraft() {
  const item = focusedCandidate.value
  const accountId = flowShop.value
  if (!item || !accountId) return
  flowBusy.value = true
  try {
    const draftId = item.draft_id ?? (await createCandidateDraft(item.id, accountId)).draft_id
    candidateOpen.value = false
    await router.push({ path: '/goods/publish', query: { draft_id: draftId, from: 'candidate', account_id: accountId } })
  } catch {
    // API 错误由拦截器提示。
  } finally {
    flowBusy.value = false
  }
}

async function attachListing() {
  if (!candidate.id || !flowItem.value) return
  flowBusy.value = true
  try {
    const linked = await linkCandidateListing(candidate.id, flowItem.value)
    candidate.accountId = linked.account_id
    candidate.stage = linked.stage
    ElMessage.success('已关联店铺商品')
    await loadCandidates()
  } catch {
    // API 错误由拦截器提示。
  } finally {
    flowBusy.value = false
  }
}

function reviewCandidate(item: Candidate) {
  candidateOpen.value = false
  void router.push({ query: { ...route.query, tab: 'product-review', account_id: item.account_id,
    product_id: item.listing_id, review_week: undefined } })
}

function viewCandidates(accountId: number) {
  void router.push({ query: { ...route.query, tab: 'candidates', account_id: accountId } })
}

function editReview(item?: WeeklyReview, loadCurrent = true) {
  const reportWeek = weeklyWeek.value ?? mondayOf()
  item ??= loadCurrent ? reviews.value.find((entry) => entry.week === reportWeek) : undefined
  reviewOriginalWeek.value = item?.week
  Object.assign(review, {
    week: item?.week ?? (loadCurrent ? reportWeek : ''),
    paid_orders: item?.paid_orders ?? undefined,
    refunds: item?.refunds ?? undefined,
    settlement: yuan(item?.settlement_cents),
    expenses: yuan(item?.expenses_cents),
    findings: item?.findings ?? '',
    next_step: item?.next_step ?? '',
  })
  reviewOpen.value = true
}

async function submitCandidate() {
  const title = candidate.title.trim()
  if (!title) {
    ElMessage.warning('请填写商品名称')
    return
  }
  saving.value = true
  try {
    const body = {
      title, stage: candidate.stage, supplier: candidate.supplier.trim(),
      price_cents: cents(candidate.price), cost_cents: cents(candidate.cost),
      shipping_cents: cents(candidate.shipping), extras_cents: cents(candidate.extras),
      next_step: candidate.next_step.trim(),
    }
    await (candidate.id ? updateCandidate(candidate.id, body) : createCandidate({ ...body, account_id: candidate.accountId }))
    candidateOpen.value = false
    ElMessage.success('商品跟进已保存')
    await loadCandidates()
  } catch {
    // 请求错误由现有 API 拦截器提示。
  } finally {
    saving.value = false
  }
}

async function submitReview() {
  if (!review.week) {
    ElMessage.warning('请选择复盘周的周一')
    return
  }
  if (reviewOriginalWeek.value !== review.week && reviews.value.some((item) => item.week === review.week)) {
    ElMessage.warning('该周已有复盘，请从列表编辑')
    return
  }
  saving.value = true
  try {
    const saved = await saveWeeklyReview(review.week, {
      paid_orders: review.paid_orders ?? null,
      refunds: review.refunds ?? null,
      settlement_cents: cents(review.settlement),
      expenses_cents: cents(review.expenses),
      findings: review.findings.trim(),
      next_step: review.next_step.trim(),
    })
    reviews.value = [saved, ...reviews.value.filter((item) => item.week !== saved.week)]
      .sort((a, b) => b.week.localeCompare(a.week))
    reviewOpen.value = false
    ElMessage.success('每周复盘已保存')
  } catch {
    // 请求错误由现有 API 拦截器提示。
  } finally {
    saving.value = false
  }
}

onMounted(() => {
  if (!auth.isStaff) void refresh()
  void loadProducts()
})
watch(() => [tab.value, productAccount.value], loadCandidates, { immediate: true })
onBeforeUnmount(() => candidateRequest?.abort())
</script>

<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h2>运营工作台</h2>
        <div class="sub">跟进选品、发布和商品表现，记录每周行动</div>
      </div>
      <div class="toolbar workbench-actions">
        <el-select v-model="productAccount" clearable
          :placeholder="tab === 'recommendations' ? '选择选品店铺' : tab === 'candidates' ? '全部候选' : '全部闲鱼账号'"
          aria-label="闲鱼账号" class="account-select">
          <el-option v-for="account in operationsAccounts" :key="account.id" :label="accounts.nameOf(account.id)" :value="account.id" />
        </el-select>
        <el-button @click="router.push('/orders/list')">
          订单管理<span v-if="dashboard">（待发货 {{ dashboard.to_ship }}）</span>
        </el-button>
        <el-button @click="router.push('/operations')">运营知识库</el-button>
      </div>
    </div>

    <el-card shadow="never">
      <el-tabs v-model="tab">
        <el-tab-pane label="商品跟进" name="products">
          <section class="candidate-queue" aria-label="候选与待发布">
            <div class="toolbar queue-head">
              <strong>候选与待发布</strong>
              <div class="toolbar">
                <el-button link type="primary" @click="tab = 'candidates'">全部候选</el-button>
                <el-button size="small" :icon="Plus" :disabled="auth.isStaff && productAccount == null" @click="editCandidate()">新增候选</el-button>
              </div>
            </div>
            <p v-if="candidatesFailed" class="listing-account">候选清单加载失败 <el-button link type="primary" @click="loadCandidates">重试</el-button></p>
            <p v-else-if="candidatesLoading" class="listing-account">正在读取候选商品</p>
            <p v-else-if="!pendingCandidates.length" class="listing-account">暂无待跟进候选。可手动新增，或从选品推荐加入。</p>
            <div v-for="item in pendingCandidates" :key="item.id" class="queue-row">
              <div class="listing-name" :title="item.title">{{ item.title }}</div>
              <el-tag effect="plain" size="small">{{ candidateStep(item) }}</el-tag>
              <el-button link type="primary" @click="editCandidate(item)">跟进</el-button>
            </div>
          </section>
          <div class="toolbar pane-actions">
            <el-input v-model="productSearch" :prefix-icon="Search" clearable placeholder="搜索商品名称或 ID" class="product-search" />
            <el-button :icon="Refresh" :loading="productsLoading" @click="loadProducts">刷新列表</el-button>
          </div>
          <el-alert v-if="productsFailed" title="商品列表加载失败，请重新刷新。" type="error" :closable="false" show-icon />
          <el-table v-loading="productsLoading" :data="activeProducts" row-key="id" empty-text="所选范围暂无在售商品">
            <el-table-column label="在售商品 / 账号" min-width="210">
              <template #default="{ row }">
                <div class="listing-name" :title="row.title">{{ row.title || row.item_id }}</div>
                <div class="listing-account">{{ accounts.nameOf(row.account_id) }}</div>
              </template>
            </el-table-column>
            <el-table-column label="售价" min-width="105"><template #default="{ row }">{{ fmtMoney(row.price) }}</template></el-table-column>
            <el-table-column label="累计浏览" min-width="105" sortable prop="browse_cnt"><template #default="{ row }">{{ row.browse_cnt == null ? '—' : productCount.format(row.browse_cnt) }}</template></el-table-column>
            <el-table-column label="累计想要" min-width="105" sortable prop="want_cnt"><template #default="{ row }">{{ row.want_cnt == null ? '—' : productCount.format(row.want_cnt) }}</template></el-table-column>
            <el-table-column label="操作" width="105">
              <template #default="{ row }"><el-button link type="primary" @click="showProductReview(row as MyItem)">商品复盘</el-button></template>
            </el-table-column>
          </el-table>
          <div class="pane-note">
            <span>浏览和想要取最近同步的累计值。</span>
            <router-link to="/goods/items">去商品管理同步</router-link>
          </div>
        </el-tab-pane>

        <el-tab-pane label="商品复盘" name="product-review" lazy>
          <div class="toolbar pane-actions review-toolbar">
            <el-select v-model="selectedProduct" filterable clearable placeholder="全部已同步商品" aria-label="复盘商品" class="product-search">
              <el-option v-for="item in accountProducts" :key="item.id"
                :label="`${item.title || item.item_id} · ${accounts.nameOf(item.account_id)}`" :value="item.id" />
            </el-select>
            <el-segmented v-model="period" :options="periods" aria-label="复盘周期" />
          </div>
          <OperationsProductReview :active="tab === 'product-review'" :account-id="productAccount" :product-id="selectedProduct" :period="period" :week="weeklyWeek" />
        </el-tab-pane>

        <el-tab-pane label="选品推荐" name="recommendations" lazy>
          <OperationsSourcing :active="tab === 'recommendations'" :account-id="productAccount" @view-candidates="viewCandidates" />
        </el-tab-pane>

        <el-tab-pane label="候选商品" name="candidates" lazy>
          <div class="toolbar pane-actions">
            <el-button type="primary" :icon="Plus" :disabled="auth.isStaff && productAccount == null" @click="editCandidate()">新增候选商品</el-button>
            <el-select v-model="stageFilter" clearable placeholder="全部阶段" style="width: 130px">
              <el-option v-for="(label, value) in stages" :key="value" :label="label" :value="value" />
            </el-select>
          </div>
          <p v-if="auth.isStaff && productAccount == null" class="listing-account">手动新增候选时，先选择商品所属店铺。</p>
          <div v-if="candidatesFailed" class="listing-account">候选清单加载失败 <el-button link type="primary" @click="loadCandidates">重试</el-button></div>
          <el-table v-loading="candidatesLoading" :data="filteredCandidates" empty-text="所选范围暂无候选商品">
            <el-table-column label="商品 / 归属" min-width="170">
              <template #default="{ row }">
                <div class="listing-name" :title="row.title">{{ row.title }}</div>
                <div class="listing-account">{{ row.account_id == null ? '共享候选' : accounts.nameOf(row.account_id) }}</div>
                <el-link v-if="row.source_item_id" type="primary" :href="itemUrl(row.source_item_id)" target="_blank" rel="noopener">雷达样本</el-link>
              </template>
            </el-table-column>
            <el-table-column label="阶段" width="100">
              <template #default="{ row }"><el-tag effect="plain">{{ candidateStep(row as Candidate) }}</el-tag></template>
            </el-table-column>
            <el-table-column prop="supplier" label="货源" min-width="160" show-overflow-tooltip />
            <el-table-column label="预计单笔利润" min-width="135">
              <template #default="{ row }">{{ showMoney(row.estimated_profit_cents) }}</template>
            </el-table-column>
            <el-table-column prop="next_step" label="下一步" min-width="160" show-overflow-tooltip />
            <el-table-column label="操作" width="70">
              <template #default="{ row }"><el-button text type="primary" @click="editCandidate(row as Candidate)">跟进</el-button></template>
            </el-table-column>
          </el-table>
        </el-tab-pane>

        <el-tab-pane label="每周复盘" name="review" lazy>
          <div class="toolbar pane-actions weekly-filters">
            <div class="toolbar week-picker">
              <el-button-group>
                <el-button :type="!weeklyWeek ? 'primary' : 'default'" :plain="!weeklyWeek" @click="selectWeek()">本周</el-button>
                <el-button :type="weeklyWeek === lastMonday() ? 'primary' : 'default'" :plain="weeklyWeek === lastMonday()" @click="selectWeek(lastMonday())">上周</el-button>
              </el-button-group>
              <el-date-picker :model-value="weeklyWeek" type="date" value-format="YYYY-MM-DD" placeholder="选择历史周"
                aria-label="选择日期，查看所在自然周" :disabled-date="(d: Date) => d.getTime() > Date.now()" @update:model-value="selectWeek" />
            </div>
            <el-button link type="primary" @click="router.push({ path: '/operations', query: { lesson: 'review' } })">
              查看复盘指南
            </el-button>
          </div>
          <OperationsWeeklyReport :active="tab === 'review'" :account-id="productAccount" :week="weeklyWeek" />

          <el-collapse v-if="!auth.isStaff" class="review-supplement">
            <el-collapse-item title="结算与历史补录" name="review-supplement">
              <p class="form-help">补录记录沿用按周保存的口径。可填写平台净结算和实际支出，或查看之前手填的复盘。</p>
              <div class="toolbar pane-actions">
                <el-button :icon="Plus" @click="editReview()">补录所选周</el-button>
                <el-button @click="editReview(undefined, false)">补录其他周</el-button>
              </div>
              <el-table v-loading="loading" :data="reviews" empty-text="还没有保存过补录">
                <el-table-column prop="week" label="起始周一" width="120" />
                <el-table-column label="付款／退款单数" min-width="150">
                  <template #default="{ row }">{{ row.paid_orders ?? '待补录' }} ／ {{ row.refunds ?? '待补录' }}</template>
                </el-table-column>
                <el-table-column label="填报净收益" min-width="125">
                  <template #default="{ row }">{{ showMoney(row.net_cents) }}</template>
                </el-table-column>
                <el-table-column prop="next_step" label="下一步" min-width="180" show-overflow-tooltip />
                <el-table-column label="操作" width="70">
                  <template #default="{ row }"><el-button text type="primary" @click="editReview(row as WeeklyReview)">编辑</el-button></template>
                </el-table-column>
              </el-table>
            </el-collapse-item>
          </el-collapse>
        </el-tab-pane>
      </el-tabs>
    </el-card>

    <el-dialog v-model="candidateOpen" :title="candidate.id ? '编辑商品跟进' : '新增候选商品'" width="600px" :fullscreen="mobile">
      <section v-if="focusedCandidate" class="flow-panel" aria-label="发布与复盘">
        <div class="toolbar queue-head">
          <strong>发布与复盘</strong>
          <el-tag effect="plain">{{ candidateStep(focusedCandidate) }}</el-tag>
        </div>
        <el-button v-if="focusedCandidate.listing_id" type="primary" plain @click="reviewCandidate(focusedCandidate)">查看商品复盘</el-button>
        <template v-else>
          <el-select v-if="!focusedCandidate.account_id" v-model="flowShop" placeholder="选择要经营的店铺" aria-label="候选目标店铺" @change="flowItem = undefined">
            <el-option v-for="account in operationsAccounts" :key="account.id" :label="accounts.nameOf(account.id)" :value="account.id" />
          </el-select>
          <div class="toolbar">
            <el-button v-if="!auth.isStaff && focusedCandidate.draft_status !== 'published'" type="primary" plain
              :disabled="!flowShop || saving" :loading="flowBusy" @click="openCandidateDraft">
              {{ focusedCandidate.draft_id ? '打开发布草稿' : focusedCandidate.source_item_id ? '创建自家发布草稿' : '用已保存资料建草稿' }}
            </el-button>
            <router-link v-if="focusedCandidate.draft_status === 'published'" :to="{ path: '/goods/items', query: { account_id: flowShop } }">去商品管理同步</router-link>
          </div>
          <span v-if="focusedCandidate.source_item_id && !focusedCandidate.draft_id" class="listing-account">发布草稿请填写自家商品的标题、售价和实拍图。</span>
          <div v-if="flowItems.length && !focusedCandidate.draft_id" class="toolbar">
            <el-select v-model="flowItem" filterable placeholder="或选择已有的自家商品" aria-label="已有店铺商品">
              <el-option v-for="item in flowItems" :key="item.id" :label="`${item.title || item.item_id} · ${item.item_id}`" :value="item.id" />
            </el-select>
            <el-button :disabled="!flowItem || saving" :loading="flowBusy" @click="attachListing">关联商品</el-button>
          </div>
          <span v-if="focusedCandidate.draft_status === 'published'" class="listing-account">同步到同一店铺后，自动接入商品复盘。</span>
        </template>
      </section>
      <el-form label-position="top" @submit.prevent="submitCandidate">
        <el-form-item label="归属">{{ candidate.accountId == null ? '共享候选' : accounts.nameOf(candidate.accountId) }}</el-form-item>
        <el-form-item label="商品名称" required><el-input v-model="candidate.title" :maxlength="160" /></el-form-item>
        <div class="form-grid">
          <el-form-item label="阶段">
            <el-select v-model="candidate.stage">
              <el-option v-for="(label, value) in stages" :key="value" :label="label" :value="value" />
            </el-select>
          </el-form-item>
          <el-form-item label="供应商或货源链接"><el-input v-model="candidate.supplier" :maxlength="240" /></el-form-item>
          <el-form-item v-for="field in candidateFields" :key="field.key" :label="field.label + '（元）'">
            <el-input-number v-model="candidate[field.key]" :controls="false" :min="0" :precision="2" />
          </el-form-item>
        </div>
        <div class="form-help">未知的金额留空，确认没有这项费用时填 0。</div>
        <el-form-item label="下一步"><el-input v-model="candidate.next_step" type="textarea" :maxlength="2000" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="candidateOpen = false">取消</el-button>
        <el-button type="primary" :disabled="flowBusy" :loading="saving" @click="submitCandidate">保存商品</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="reviewOpen" title="每周复盘补录" width="560px" :fullscreen="mobile">
      <el-form label-position="top" @submit.prevent="submitReview">
        <el-form-item label="复盘周一" required>
          <el-date-picker v-model="review.week" value-format="YYYY-MM-DD" type="date" :clearable="false" :disabled="!!reviewOriginalWeek" />
        </el-form-item>
        <div class="form-grid">
          <el-form-item label="付款单数"><el-input-number v-model="review.paid_orders" :min="0" :precision="0" /></el-form-item>
          <el-form-item label="退款单数"><el-input-number v-model="review.refunds" :min="0" :precision="0" /></el-form-item>
          <el-form-item label="平台净结算（元）"><el-input-number v-model="review.settlement" :controls="false" :min="0" :precision="2" /></el-form-item>
          <el-form-item label="实际支出（元）"><el-input-number v-model="review.expenses" :controls="false" :min="0" :precision="2" /></el-form-item>
        </div>
        <div class="form-help">按已扣除退款与平台费用的结算金额填报。实际支出包括自行承担的采购与物流费用。</div>
        <el-form-item label="本周发现"><el-input v-model="review.findings" type="textarea" :maxlength="2000" /></el-form-item>
        <el-form-item label="下周行动"><el-input v-model="review.next_step" type="textarea" :maxlength="2000" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="reviewOpen = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="submitReview">保存复盘</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.pane-actions {
  margin-bottom: var(--xh-space-4);
}
.candidate-queue, .flow-panel {
  display: grid;
  gap: 8px;
  padding: 12px 16px;
  margin-bottom: 16px;
  border-radius: var(--xh-radius-md);
  background: var(--xh-fill);
}
.queue-head { justify-content: space-between; }
.queue-row { display: grid; grid-template-columns: minmax(0, 1fr) auto auto; align-items: center; gap: 10px; }
.candidate-queue p { margin: 0; }
.flow-panel > .el-button, .flow-panel > a { justify-self: start; }
.flow-panel :deep(.el-select) { width: min(100%, 280px); }
.workbench-actions .account-select { width: 165px; }
.product-search { width: min(100%, 270px); }
.review-toolbar { justify-content: space-between; }
.weekly-filters { justify-content: space-between; }
.week-picker :deep(.el-date-editor) { width: 155px; }
.review-supplement { margin-top: var(--xh-space-4); }
.listing-name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-weight: 600; }
.listing-account, .pane-note { color: var(--xh-muted); font-size: var(--xh-fs-xs); }
.pane-note { display: flex; flex-wrap: wrap; gap: 4px 10px; margin-top: 10px; }
.pane-note a { color: var(--xh-primary); }

.form-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0 var(--xh-space-4);
}

.form-grid :deep(.el-input-number),
.form-grid :deep(.el-select) {
  width: 100%;
}

.form-help {
  color: var(--xh-muted);
  margin-bottom: var(--xh-space-3);
}

@media (max-width: 480px) {
  .form-grid {
    grid-template-columns: 1fr;
  }
}
</style>
