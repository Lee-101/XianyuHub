<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Refresh } from '@element-plus/icons-vue'
import { http } from '@/api/http'
import type { OperationsMaterial } from '@/content/operationsLibrary'
import { useAuthStore } from '@/stores/auth'
import {
  buildMindMapPreview,
  isOperationsMaterialLink,
  MAP_POSITION_EVENT,
  parseReadingPosition,
  renderOperationsMarkdown,
  type ReadingPosition,
} from '@/utils/operationsPreview'
import { getItem, setItem } from '@/utils/storage'

const props = defineProps<{ material: OperationsMaterial; uploadedText?: string }>()
const auth = useAuthStore()
const route = useRoute()
const router = useRouter()
const isConflictGuide = props.material.id === 'methodology-audit'
const readingPane = ref<HTMLElement>()
const mapFrame = ref<HTMLIFrameElement>()
const selectedSection = ref<string>()
const documentPreview = shallowRef<
  | { kind: 'map'; source: string }
  | { kind: 'markdown'; html: string; sections: { id: string; title: string }[] }
>()
const failed = ref(false)
let request: AbortController | undefined
let pendingPosition: ReadingPosition | undefined
let saveTimer: ReturnType<typeof setTimeout> | undefined

function positionKey() {
  return auth.user ? `xh_material_position:${auth.user.id}:${props.material.id}` : null
}

function savedPosition(): ReadingPosition | null {
  const key = positionKey()
  if (!key) return null
  try {
    return parseReadingPosition(JSON.parse(getItem(key) ?? 'null'))
  } catch {
    return null
  }
}

function savePosition() {
  clearTimeout(saveTimer)
  saveTimer = undefined
  const key = positionKey()
  if (key && pendingPosition) setItem(key, JSON.stringify(pendingPosition))
  pendingPosition = undefined
}

function recordPosition(position: ReadingPosition) {
  pendingPosition = position
  saveTimer ??= setTimeout(savePosition, 250)
}

function onPaneScroll() {
  if (readingPane.value) recordPosition({ top: Math.max(0, readingPane.value.scrollTop) })
}

function onMapMessage(event: MessageEvent) {
  if (event.source !== mapFrame.value?.contentWindow || event.data?.type !== MAP_POSITION_EVENT) return
  const position = parseReadingPosition(event.data.position)
  if (position) recordPosition(position)
}

async function load() {
  request?.abort()
  const current = new AbortController()
  request = current
  failed.value = false
  try {
    let source = props.uploadedText
    if (source === undefined) {
      const response = await http.get<Blob>(`/operations/materials/${props.material.id}`, {
        responseType: 'blob',
        signal: current.signal,
        silent: true,
      })
      source = await response.data.text()
    }
    if (current.signal.aborted) return
    const position = savedPosition()
    documentPreview.value =
      props.uploadedText === undefined && props.material.format === 'HTML'
        ? { kind: 'map', source: buildMindMapPreview(source, getComputedStyle(document.documentElement), position) }
        : { kind: 'markdown', ...renderOperationsMarkdown(source, isConflictGuide) }
    await nextTick()
    if (!openCitedSection() && position && readingPane.value) readingPane.value.scrollTop = position.top
  } catch {
    if (!current.signal.aborted) failed.value = true
  }
}

function jumpToSection(id: string, immediate = false) {
  const pane = readingPane.value
  if (!/^section-\d+$/.test(id)) return false
  const heading = pane?.querySelector(`#${id}`)
  if (!pane || !heading) return false
  const offset = heading.getBoundingClientRect().top - pane.getBoundingClientRect().top
  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches
  pane.scrollTo({ top: pane.scrollTop + offset - 12, behavior: reducedMotion || immediate ? 'auto' : 'smooth' })
  return true
}

function openCitedSection() {
  const section = route.query.section
  if (typeof section !== 'string' || !jumpToSection(section, true)) return false
  selectedSection.value = section
  return true
}

function goToConflictGroup(id: string) {
  selectedSection.value = id
  jumpToSection(id)
}

function openMaterialLink(event: MouseEvent) {
  if (event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return
  const link = event.target instanceof Element ? event.target.closest('a') : null
  const href = link?.getAttribute('href')
  if (!href || !isOperationsMaterialLink(href)) return
  event.preventDefault()
  savePosition()
  void router.push(href)
}

watch(() => route.query.section, openCitedSection)
onMounted(() => {
  window.addEventListener('message', onMapMessage)
  window.addEventListener('pagehide', savePosition)
  load()
})
onBeforeUnmount(() => {
  savePosition()
  request?.abort()
  window.removeEventListener('message', onMapMessage)
  window.removeEventListener('pagehide', savePosition)
})
</script>

<template>
  <div>
    <el-result v-if="failed" icon="warning" title="暂时无法读取资料">
      <template #extra>
        <el-button :icon="Refresh" type="primary" @click="load">重试</el-button>
      </template>
    </el-result>
    <el-skeleton v-else-if="!documentPreview" :rows="7" animated aria-label="正在读取资料" />
    <iframe
      v-else-if="documentPreview.kind === 'map'"
      ref="mapFrame"
      class="mind-map-reader"
      :title="material.title"
      :srcdoc="documentPreview.source"
      sandbox="allow-scripts"
      referrerpolicy="no-referrer"
    />
    <div v-else class="markdown-reader">
      <div v-if="documentPreview.sections.length" class="reader-toolbar">
        <div v-if="isConflictGuide" class="conflict-nav" role="group" aria-label="风险分组">
          <el-button
            v-for="section in documentPreview.sections"
            :key="section.id"
            :type="selectedSection === section.id ? 'primary' : 'default'"
            :aria-pressed="selectedSection === section.id"
            size="small"
            @click="goToConflictGroup(section.id)"
          >
            {{ section.title }}
          </el-button>
        </div>
        <el-select
          v-else
          v-model="selectedSection"
          placeholder="跳转章节"
          aria-label="跳转章节"
          filterable
          class="section-select"
          @change="jumpToSection"
        >
          <el-option
            v-for="section in documentPreview.sections"
            :key="section.id"
            :label="section.title"
            :value="section.id"
          />
        </el-select>
      </div>
      <div
        ref="readingPane"
        class="reading-pane"
        tabindex="0"
        role="region"
        aria-label="资料正文"
        @scroll.passive="onPaneScroll"
      >
        <article class="markdown-content" @click="openMaterialLink" v-html="documentPreview.html"></article>
      </div>
    </div>
  </div>
</template>

<style scoped>
.mind-map-reader {
  display: block;
  width: 100%;
  height: max(350px, calc(100dvh - 188px));
  border: 1px solid var(--xh-border);
  border-radius: var(--xh-radius-md);
}

.markdown-reader {
  display: flex;
  flex-direction: column;
  max-height: max(350px, calc(100dvh - 188px));
  border: 1px solid var(--xh-border);
  border-radius: var(--xh-radius-md);
  background: var(--xh-card);
}

.reader-toolbar {
  padding: var(--xh-space-3) var(--xh-space-4);
  border-bottom: 1px solid var(--xh-border);
  background: var(--xh-bg);
  border-radius: var(--xh-radius-md) var(--xh-radius-md) 0 0;
}

.section-select {
  width: min(100%, 320px);
}

.conflict-nav {
  display: flex;
  flex-wrap: wrap;
  gap: var(--xh-space-2);
}

.conflict-nav .el-button {
  margin-left: 0;
}

.reading-pane {
  min-height: 0;
  padding: var(--xh-space-4) clamp(16px, 4vw, 40px) var(--xh-space-5);
  overflow-y: auto;
  overscroll-behavior: contain;
}

.reading-pane:focus-visible {
  outline: 2px solid var(--xh-primary);
  outline-offset: -2px;
}

.markdown-content {
  max-width: 840px;
  margin: 0 auto;
  color: var(--xh-text-2);
  font-size: var(--xh-fs-md);
  line-height: 1.8;
  overflow-wrap: anywhere;
}

.markdown-content :deep(h1),
.markdown-content :deep(h2),
.markdown-content :deep(h3) {
  color: var(--xh-text);
  line-height: 1.4;
  font-weight: 600;
}

.markdown-content :deep(h1) {
  margin: 0 0 var(--xh-space-4);
  font-size: var(--xh-fs-xxl);
}

.markdown-content :deep(h2) {
  margin: var(--xh-space-5) 0 var(--xh-space-3);
  padding-bottom: var(--xh-space-2);
  border-bottom: 1px solid var(--xh-border);
  font-size: var(--xh-fs-xl);
}

.markdown-content :deep(h3) {
  margin: var(--xh-space-4) 0 var(--xh-space-2);
  font-size: var(--xh-fs-lg);
}

.markdown-content :deep(p),
.markdown-content :deep(ul),
.markdown-content :deep(ol) {
  margin: 0 0 var(--xh-space-3);
}

.markdown-content :deep(ul),
.markdown-content :deep(ol) {
  padding-left: 1.5em;
}

.markdown-content :deep(li > ul),
.markdown-content :deep(li > ol) {
  margin-bottom: var(--xh-space-1);
}

.markdown-content :deep(blockquote) {
  margin: 0 0 var(--xh-space-4);
  padding: var(--xh-space-3) var(--xh-space-4);
  border-left: 3px solid var(--xh-primary);
  background: var(--xh-bg);
}

.markdown-content :deep(blockquote p:last-child) {
  margin-bottom: 0;
}

.markdown-content :deep(.conflict-card) {
  --conflict-color: var(--xh-info);
  border: 1px solid var(--xh-border);
  border-left: 4px solid var(--conflict-color);
  border-radius: var(--xh-radius-md);
  background: var(--xh-card);
}

.markdown-content :deep(.conflict-card--stop) {
  --conflict-color: var(--xh-danger);
}

.markdown-content :deep(.conflict-card--check) {
  --conflict-color: var(--xh-warning-text);
}

.markdown-content :deep(.conflict-card h3) {
  margin-top: 0;
}

.markdown-content :deep(.conflict-card > p:first-child > strong) {
  display: inline-block;
  padding: 1px var(--xh-space-2);
  border-radius: var(--xh-radius-sm);
  color: var(--conflict-color);
  background: color-mix(in srgb, var(--conflict-color) 12%, var(--xh-card));
  font-size: var(--xh-fs-sm);
}

.markdown-content :deep(a) {
  color: var(--xh-primary);
  text-decoration: underline;
}

.markdown-content :deep(hr) {
  margin: var(--xh-space-4) 0;
  border: 0;
  border-top: 1px solid var(--xh-border);
}

.markdown-content :deep(table) {
  display: block;
  overflow-x: auto;
  margin: 0 0 var(--xh-space-4);
  border-collapse: collapse;
}

.markdown-content :deep(th),
.markdown-content :deep(td) {
  padding: var(--xh-space-2) var(--xh-space-3);
  border: 1px solid var(--xh-border);
  text-align: left;
  vertical-align: top;
}

.markdown-content :deep(th) {
  background: var(--xh-fill);
  color: var(--xh-text);
}

@media (max-width: 767px) {
  .mind-map-reader {
    height: max(320px, calc(100dvh - 190px));
  }

  .markdown-reader {
    max-height: max(320px, calc(100dvh - 190px));
  }

  .markdown-content :deep(h1) {
    font-size: var(--xh-fs-xl);
  }
}
</style>
