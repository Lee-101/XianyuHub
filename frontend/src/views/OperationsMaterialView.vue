<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ArrowLeft, Download } from '@element-plus/icons-vue'
import { useRoute, useRouter } from 'vue-router'
import { downloadOperationsMaterial, readOperationsDocument, type UploadedReading } from '@/api/operations'
import OperationsMaterialPreview from '@/components/OperationsMaterialPreview.vue'
import { operationsMaterials } from '@/content/operationsLibrary'

const route = useRoute()
const router = useRouter()
const uploaded = ref<UploadedReading>()
const material = computed(() => {
  if (uploaded.value) {
    const { id, title, filename, source } = uploaded.value
    return { id, title, filename, description: source, format: filename.split('.').pop()?.toUpperCase() ?? '资料' }
  }
  return operationsMaterials.find((item) => item.id === route.params.materialId)
})
const downloading = ref(false)
const loading = ref(false)
const loadFailed = ref(false)
let loadSeq = 0

async function loadUpload() {
  const seq = ++loadSeq
  const id = route.params.materialId
  uploaded.value = undefined
  loadFailed.value = false
  if (typeof id !== 'string' || !/^upload-\d+$/.test(id)) {
    loading.value = false
    return
  }
  loading.value = true
  try {
    const doc = await readOperationsDocument(id)
    if (seq !== loadSeq) return
    uploaded.value = doc
  } catch {
    if (seq !== loadSeq) return
    loadFailed.value = true
  } finally {
    if (seq === loadSeq) loading.value = false
  }
}

watch(
  () => route.params.materialId,
  () => {
    void loadUpload()
  },
  { immediate: true },
)

function backToMaterials() {
  router.push({ path: '/operations', query: { tab: 'materials' } })
}

async function downloadOriginal() {
  const document = material.value
  if (!document) return
  downloading.value = true
  try {
    await downloadOperationsMaterial(document.id, document.filename)
  } catch {
    // 请求错误由现有 API 拦截器提示。
  } finally {
    downloading.value = false
  }
}
</script>

<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h2>{{ material?.title ?? '资料阅读' }}</h2>
        <div v-if="material" class="sub">{{ material.description }}</div>
      </div>
      <div class="toolbar">
        <el-button :icon="ArrowLeft" @click="backToMaterials">返回资料库</el-button>
        <el-button v-if="material?.id === 'methodology-current'" @click="router.push('/operations/materials/methodology')">查看原稿</el-button>
        <el-button v-if="material?.id === 'mind-map'" @click="router.push('/operations/materials/outline')">查看文字大纲</el-button>
        <el-button v-if="material?.id === 'outline'" @click="router.push('/operations/materials/mind-map')">返回思维导图</el-button>
        <el-button v-if="material" :icon="Download" :loading="downloading" @click="downloadOriginal">下载原件</el-button>
      </div>
    </div>
    <el-alert
      v-if="material && 'category' in material && material.category === 'archive'"
      title="历史资料中有过时或高风险做法，可参照现行完整版和风险提示。"
      type="warning"
      :closable="false"
      show-icon
      class="archive-notice"
    >
      <el-button link type="primary" @click="router.push('/operations/materials/methodology-current')">阅读现行完整版</el-button>
      <el-button link type="primary" @click="router.push('/operations/materials/methodology-audit')">查看风险提示</el-button>
    </el-alert>
    <el-card shadow="never">
      <el-skeleton v-if="loading" :rows="7" animated />
      <OperationsMaterialPreview
        v-else-if="material"
        :key="material.id"
        :material="material"
        :uploaded-text="uploaded?.reading_text"
      />
      <el-empty v-else-if="loadFailed" description="暂时无法读取资料">
        <el-button @click="loadUpload">重试</el-button>
      </el-empty>
      <el-empty v-else description="资料不存在" />
    </el-card>
  </div>
</template>

<style scoped>
.archive-notice {
  margin-bottom: var(--xh-space-3);
}
</style>
