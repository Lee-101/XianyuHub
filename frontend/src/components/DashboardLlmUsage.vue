<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { Refresh } from '@element-plus/icons-vue'
import { listLlmUsage, refreshLlmUsage, type LlmProviderUsage } from '@/api/llm'
import { errorMessage } from '@/api/http'
import { fmtTime } from '@/utils/format'
import { formatUsageAmount } from '@/utils/llmUsage'

const providers = ref<LlmProviderUsage[]>([])
const selectedId = ref<number>()
const selected = computed(() => providers.value.find(({ provider_id }) => selectedId.value === provider_id))
const loading = ref(true)
const refreshing = ref(false)
const failure = ref('')
let timer: number | undefined
const loadingList = ref(false)

const metrics = [
  { label: '可用余额', key: 'balance' },
  { label: '累计消费', key: 'total_spending' },
  { label: '今日消费', key: 'today_spending' },
  { label: '近 7 天消费', key: 'seven_day_spending' },
] as const

async function load() {
  if (loadingList.value || refreshing.value || document.hidden) return
  loadingList.value = true
  try {
    providers.value = await listLlmUsage()
    if (!selected.value) selectedId.value = providers.value[0]?.provider_id
    failure.value = ''
  } catch (err) {
    failure.value = errorMessage(err)
  } finally {
    loading.value = false
    loadingList.value = false
  }
}

async function refresh() {
  const provider = selected.value
  if (!provider || refreshing.value) return
  refreshing.value = true
  try {
    provider.snapshot = await refreshLlmUsage(provider.provider_id)
    failure.value = ''
  } catch (err) {
    failure.value = errorMessage(err)
  } finally {
    refreshing.value = false
  }
}

onMounted(() => {
  void load()
  timer = window.setInterval(load, 15_000)
  document.addEventListener('visibilitychange', load)
})
onUnmounted(() => {
  window.clearInterval(timer)
  document.removeEventListener('visibilitychange', load)
})
</script>

<template>
  <div class="usage">
    <div class="usage-head">
      <h4>服务商余额与消费</h4>
      <el-select v-if="providers.length > 1" v-model="selectedId" size="small" aria-label="用量服务商">
        <el-option v-for="provider in providers" :key="provider.provider_id" :value="provider.provider_id" :label="provider.provider_name" />
      </el-select>
      <span v-else-if="selected" class="hint">{{ selected.provider_name }}</span>
      <el-button v-if="selected" link :icon="Refresh" :loading="refreshing" :disabled="loadingList" @click="refresh">
        刷新余额
      </el-button>
      <router-link v-else-if="!loading && !failure" to="/llm">去配置</router-link>
    </div>
    <template v-if="selected">
      <div class="metrics">
        <div v-for="metric in metrics" :key="metric.key">
          <span>{{ metric.label }}</span>
          <strong>{{ formatUsageAmount(selected.snapshot?.[metric.key], selected.currency) }}</strong>
        </div>
      </div>
      <p class="hint">
        服务商账户口径 ·
        <template v-if="selected.snapshot?.updated_at">上次更新 {{ fmtTime(selected.snapshot.updated_at) }}</template>
        <template v-else-if="selected.snapshot">暂无可用数据</template>
        <template v-else>尚未查询</template>
        · {{ selected.refresh_minutes ? `每 ${selected.refresh_minutes} 分钟刷新` : '手动刷新' }}
      </p>
      <p v-if="selected.snapshot?.error" class="warning" role="status">{{ selected.snapshot.error }}</p>
    </template>
    <p v-else-if="!failure" class="hint">{{ loading ? '正在读取用量设置…' : '暂无启用用量查询的服务商' }}</p>
    <p v-if="failure" class="warning" role="status">{{ failure }} <el-button link @click="load">重试</el-button></p>
  </div>
</template>

<style scoped>
.usage { border-top: 1px solid var(--xh-border); margin-top: 14px; padding-top: 14px; }
.usage-head { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; margin-bottom: 8px; }
.usage-head h4 { font-size: var(--xh-fs-sm); margin: 0 auto 0 0; font-weight: 600; }
.usage-head .el-select { width: min(145px, 100%); }
.usage-head a, .usage-head .el-button { color: var(--xh-primary); text-decoration: none; }
.metrics { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 8px; }
.metrics div { display: grid; gap: 3px; background: var(--xh-fill); padding: 9px; border-radius: var(--xh-radius-md); }
.metrics strong { overflow-wrap: anywhere; font-variant-numeric: tabular-nums; }
.hint, .metrics span, .warning { font-size: var(--xh-fs-xs); color: var(--xh-muted); }
p.hint, .warning { margin: 8px 0 0; }
.warning { color: var(--el-color-warning); }
@media (max-width: 640px) { .metrics { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
</style>
