<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import {
  getLlmUsageSettings, saveLlmUsageSettings, testLlmUsage,
  type LlmProvider, type LlmUsageSnapshot,
} from '@/api/llm'
import { errorMessage, notifyError } from '@/api/http'
import { useMobile } from '@/composables/useMobile'
import { formatUsageAmount } from '@/utils/llmUsage'

const props = defineProps<{ provider: LlmProvider }>()
const emit = defineEmits<{ close: [] }>()
const isMobile = useMobile()
const settings = ref<Awaited<ReturnType<typeof getLlmUsageSettings>>>({
  enabled: false, template: 'newapi', base_url: '', user_id: '', has_access_token: false,
  timeout_seconds: 10, refresh_minutes: 5, quota_per_unit: 500_000, currency: 'USD',
})
const loaded = ref(false)
const loadedAddress = ref('')
const token = ref('')
const loadError = ref('')
const saving = ref(false)
const testing = ref(false)
const tested = ref<LlmUsageSnapshot>()

async function load() {
  loadError.value = ''
  try {
    settings.value = await getLlmUsageSettings(props.provider.id)
    loadedAddress.value = settings.value.base_url
    loaded.value = true
  } catch (err) {
    loadError.value = errorMessage(err)
  }
}

async function submit(test: boolean) {
  if (!loaded.value) return
  const { has_access_token: _saved, ...config } = settings.value
  const body = { ...config, access_token: token.value.trim() || undefined }
  if (test) {
    testing.value = true
    tested.value = undefined
  } else {
    saving.value = true
  }
  try {
    if (test) {
      tested.value = await testLlmUsage(props.provider.id, body)
    } else {
      await saveLlmUsageSettings(props.provider.id, body)
      token.value = ''
      ElMessage.success('用量查询设置已保存')
      emit('close')
    }
  } catch (err) {
    notifyError(err)
  } finally {
    testing.value = false
    saving.value = false
  }
}

onMounted(load)
</script>

<template>
  <el-dialog
    :model-value="true" :title="`用量查询 · ${provider.name}`" :width="isMobile ? '94%' : '600px'"
    :close-on-click-modal="false" @close="emit('close')"
  >
    <div v-if="loadError" class="load-error">
      <el-alert :title="loadError" type="error" :closable="false" show-icon />
      <el-button size="small" @click="load">重试</el-button>
    </div>
    <el-form v-else-if="loaded" :model="settings" label-position="top">
      <div class="template-row">
        <el-form-item label="用量查询"><el-switch v-model="settings.enabled" /></el-form-item>
        <el-form-item label="接口模板"><el-tag>NewAPI</el-tag></el-form-item>
      </div>
      <el-form-item label="请求地址">
        <el-input v-model.trim="settings.base_url" placeholder="https://console.example.com" />
        <small>填写服务商控制台的 HTTPS 根地址。</small>
      </el-form-item>
      <el-form-item label="系统访问令牌">
        <el-input
          v-model="token" type="password" show-password autocomplete="new-password"
          :placeholder="settings.has_access_token && settings.base_url === loadedAddress ? '已保存，留空沿用' : '从服务商个人安全设置获取'"
        />
      </el-form-item>
      <div class="fields">
        <el-form-item label="用户 ID">
          <el-input v-model.trim="settings.user_id" inputmode="numeric" maxlength="20" placeholder="控制台中的数字 ID" />
        </el-form-item>
        <el-form-item label="超时（秒）">
          <el-input-number v-model="settings.timeout_seconds" :min="1" :max="30" />
        </el-form-item>
        <el-form-item label="自动查询间隔（分钟）">
          <el-input-number v-model="settings.refresh_minutes" :min="0" :max="1440" />
          <small>设为 0 时只手动刷新。</small>
        </el-form-item>
        <el-form-item label="每显示单位对应的原始额度">
          <el-input-number v-model="settings.quota_per_unit" :min="1" :max="1000000000" />
        </el-form-item>
        <el-form-item label="显示单位">
          <el-select v-model="settings.currency">
            <el-option label="美元 (USD)" value="USD" />
            <el-option label="人民币 (CNY)" value="CNY" />
            <el-option label="欧元 (EUR)" value="EUR" />
            <el-option label="额度" value="credits" />
          </el-select>
          <small>金额按原始额度除以上方换算比例显示。</small>
        </el-form-item>
      </div>
      <el-alert
        v-if="tested?.updated_at"
        :title="`查询成功 · 余额 ${formatUsageAmount(tested.balance, settings.currency)} · 累计消费 ${formatUsageAmount(tested.total_spending, settings.currency)}`"
        type="success" :closable="false" show-icon
      />
      <el-alert v-if="tested?.error" :title="tested.error" type="warning" :closable="false" show-icon />
    </el-form>
    <el-skeleton v-else :rows="5" animated />
    <template #footer>
      <el-button :disabled="!loaded || saving" :loading="testing" @click="submit(true)">测试查询</el-button>
      <el-button @click="emit('close')">取消</el-button>
      <el-button type="primary" :disabled="!loaded || testing" :loading="saving" @click="submit(false)">保存设置</el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.template-row { display: flex; column-gap: 22px; }
.fields { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); column-gap: 16px; }
.fields :deep(.el-input-number) { width: 100%; }
small { color: var(--xh-muted); line-height: 1.5; margin-top: 4px; }
.el-alert + .el-alert { margin-top: 8px; }
.load-error { display: grid; gap: 12px; justify-items: start; }
</style>
