<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { CopyDocument, Download, Upload, View } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import OperationsKnowledgeChat from '@/components/OperationsKnowledgeChat.vue'
import {
  downloadOperationsMaterial,
  listBundledOperationsMaterials,
  listOperationsDocuments,
  uploadOperationsDocument,
  type UploadedDocument,
} from '@/api/operations'
import {
  materialCategories,
  operationsLessons,
  operationsMaterials,
  operationsTemplates,
  uploadedMaterialCategory,
  type OperationsMaterial,
} from '@/content/operationsLibrary'
import { copyText } from '@/utils/format'
import { useAuthStore } from '@/stores/auth'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const activeTab = ref('learning')
const activeLesson = ref<string>(operationsLessons[0].id)
const activeTemplate = ref<string>(operationsTemplates[0].id)
const downloading = ref<string | null>(null)
const uploading = ref(false)
const uploads = ref<UploadedDocument[]>([])
const availableMaterials = ref<string[] | null>(null)
const materialInput = ref<HTMLInputElement>()
const materials = computed<OperationsMaterial[]>(() => [
  ...uploads.value.map((item) => ({
    ...item,
    format: item.filename.split('.').pop()?.toUpperCase() ?? '资料',
    description: item.source,
    category: uploadedMaterialCategory(item.filename),
  })),
  ...operationsMaterials.filter((material) => availableMaterials.value?.includes(material.id)),
])
const materialGroups = computed(() => materialCategories.map((category) => ({
  ...category,
  materials: materials.value.filter((item) => item.category === category.id && item.listed !== false),
})).filter((group) => group.materials.length))

watch(
  () => route.query,
  ({ lesson, tab }) => {
    activeTab.value = tab === 'materials' || tab === 'templates' || tab === 'questions' ? tab : 'learning'
    const selected = operationsLessons.find((item) => item.id === lesson)
    if (selected) {
      activeTab.value = 'learning'
      activeLesson.value = selected.id
    }
  },
  { immediate: true },
)

async function refreshDocuments() {
  try {
    uploads.value = await listOperationsDocuments()
  } catch {
    // 请求错误由现有 API 拦截器提示。
  }
}

watch(activeTab, (tab) => {
  if (tab === 'materials') refreshDocuments()
}, { immediate: true })

onMounted(async () => {
  try {
    availableMaterials.value = await listBundledOperationsMaterials()
  } catch {
    // The API interceptor reports any failure when loading the material list.
  }
})

async function uploadMaterial(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file || uploading.value) return
  if (file.size > 10 * 1024 * 1024) {
    ElMessage.warning('原件不能超过 10MB')
    return
  }
  uploading.value = true
  try {
    const document = await uploadOperationsDocument(file, '')
    uploads.value = [document, ...uploads.value]
    ElMessage.success('资料已上传，可直接阅读')
  } catch {
    // 请求错误由现有 API 拦截器提示。
  } finally {
    uploading.value = false
  }
}

async function downloadMaterial(material: OperationsMaterial) {
  downloading.value = material.id
  try {
    await downloadOperationsMaterial(material.id, material.filename)
  } catch {
    // 请求错误由现有 API 拦截器提示。
  } finally {
    downloading.value = null
  }
}
</script>

<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h2>运营知识库</h2>
        <div class="sub">平台规则、运营手册、复盘方法与常用模板</div>
      </div>
    </div>

    <el-card shadow="never" class="library-card">
      <el-tabs
        v-model="activeTab"
        @tab-change="(tab) => router.replace({ query: { tab: tab === 'learning' ? undefined : tab } })"
      >
        <el-tab-pane label="新手上手" name="learning">
          <el-button v-if="availableMaterials?.includes('methodology-current')" link type="primary" class="methodology-link"
            @click="router.push('/operations/materials/methodology-current')">
            阅读完整实操方法论
          </el-button>
          <el-collapse v-model="activeLesson" accordion>
            <el-collapse-item v-for="lesson in operationsLessons" :key="lesson.id" :name="lesson.id" :title="lesson.title">
              <p class="lesson-summary">{{ lesson.summary }}</p>
              <ul class="checklist">
                <li v-for="check in lesson.checks" :key="check">{{ check }}</li>
              </ul>
              <el-button v-if="'action' in lesson" link type="primary" @click="router.push(lesson.action.path)">
                {{ lesson.action.label }}
              </el-button>
            </el-collapse-item>
          </el-collapse>
        </el-tab-pane>

        <el-tab-pane label="按问题查" name="templates" lazy>
          <el-collapse v-model="activeTemplate" accordion>
            <el-collapse-item
              v-for="template in operationsTemplates"
              :key="template.id"
              :name="template.id"
              :title="template.title"
            >
              <div class="template-text">
                <p v-for="line in template.lines" :key="line">{{ line }}</p>
              </div>
              <el-button link type="primary" :icon="CopyDocument" @click="copyText(template.lines.join('\n'))">
                复制模板
              </el-button>
            </el-collapse-item>
          </el-collapse>
        </el-tab-pane>

        <el-tab-pane label="资料库" name="materials" lazy>
          <div v-if="auth.isAdmin" class="material-upload">
            <input
              ref="materialInput"
              type="file"
              accept=".md,.txt,.docx,.pdf,.html,.htm"
              hidden
              @change="uploadMaterial"
            />
            <el-button type="primary" :icon="Upload" :loading="uploading" @click="materialInput?.click()">上传资料</el-button>
            <span>支持 Markdown、TXT、Word、文字版 PDF 和 HTML，单份最多 10MB</span>
          </div>
          <el-empty v-if="availableMaterials && !materialGroups.length" description="暂无运营资料，可由管理员上传。" />
          <section v-for="group in materialGroups" :key="group.id" class="material-group">
            <h3>{{ group.label }}</h3>
            <ul class="materials">
              <li v-for="material in group.materials" :key="material.id" class="material">
                <div class="material-main">
                  <div class="material-title">
                    <h4>{{ material.title }}</h4>
                    <el-tag size="small" type="info" effect="plain">{{ material.format }}</el-tag>
                  </div>
                  <p>{{ material.description }}</p>
                </div>
                <div class="material-actions">
                  <el-button
                    type="primary"
                    plain
                    :icon="View"
                    :aria-label="`阅读${material.title}`"
                    @click="router.push(`/operations/materials/${material.id}`)"
                  >
                    阅读
                  </el-button>
                  <el-button
                    :icon="Download"
                    :loading="downloading === material.id"
                    :disabled="downloading !== null && downloading !== material.id"
                    :aria-label="`下载${material.title}`"
                    @click="downloadMaterial(material)"
                  >
                    下载
                  </el-button>
                </div>
              </li>
            </ul>
          </section>
        </el-tab-pane>
        <el-tab-pane label="知识问答" name="questions" lazy>
          <OperationsKnowledgeChat />
        </el-tab-pane>
      </el-tabs>
    </el-card>

  </div>
</template>

<style scoped>
.library-card :deep(.el-tabs__header) {
  margin-bottom: var(--xh-space-4);
}

.lesson-summary {
  margin: 0 0 var(--xh-space-2);
  color: var(--xh-text);
  font-weight: 500;
}

.methodology-link {
  margin-bottom: var(--xh-space-3);
}

.checklist {
  padding-left: 1.4em;
  margin: 0 0 var(--xh-space-3);
  color: var(--xh-text-2);
}

.checklist li + li {
  margin-top: var(--xh-space-2);
}

.template-text {
  margin-bottom: var(--xh-space-3);
  padding: var(--xh-space-3) var(--xh-space-4);
  border-radius: var(--xh-radius-sm);
  background: var(--xh-fill);
  color: var(--xh-text-2);
  overflow-wrap: anywhere;
}

.template-text p,
.material p {
  margin: 0;
}

.materials {
  padding: 0;
  margin: var(--xh-space-2) 0 var(--xh-space-4);
  list-style: none;
}

.material-upload {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--xh-space-2);
  margin-bottom: var(--xh-space-3);
  color: var(--xh-muted);
}

.material {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--xh-space-3);
  padding: var(--xh-space-3) 0;
  border-bottom: 1px solid var(--xh-border);
}

.material-main {
  min-width: 0;
}

.material-actions {
  display: flex;
  flex-shrink: 0;
  gap: var(--xh-space-2);
}

.material-actions .el-button + .el-button {
  margin-left: 0;
}

.material-title {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--xh-space-2) var(--xh-space-3);
}

.material-group > h3,
.material-title h4 {
  margin: 0;
  font-size: var(--xh-fs-sm);
  font-weight: 600;
}

.material-group > h3 {
  padding: var(--xh-space-2) var(--xh-space-3);
  border-radius: var(--xh-radius-sm);
  background: var(--xh-fill);
}

.material p {
  margin-top: var(--xh-space-1);
  color: var(--xh-muted);
}

@media (max-width: 640px) {
  .material {
    flex-direction: column;
    align-items: stretch;
  }

  .material-actions {
    justify-content: flex-end;
  }
}
</style>
