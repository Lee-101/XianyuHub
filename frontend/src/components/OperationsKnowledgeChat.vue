<script setup lang="ts">
import { nextTick, ref } from 'vue'
import { Loading, Promotion } from '@element-plus/icons-vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { askOperationsKnowledge, type KnowledgeAnswer, type KnowledgeCitation, type KnowledgeProgress } from '@/api/operations'
import { notifyError } from '@/api/http'
import { renderOperationsAnswer } from '@/utils/operationsPreview'

interface Turn {
  id: number
  question: string
  progress: KnowledgeProgress
  result?: KnowledgeAnswer
}

const router = useRouter()
const question = ref('')
const turns = ref<Turn[]>([])
const busy = ref(false)
const log = ref<HTMLElement>()
let nextId = 1

function citationUrl(citation: KnowledgeCitation) {
  return router.resolve({
    path: `/operations/materials/${citation.material_id}`,
    query: citation.anchor ? { section: citation.anchor } : {},
  }).href
}

function progressText({ stage, matches }: KnowledgeProgress) {
  if (stage === 'refining') return '正在补充检索资料'
  if (stage === 'generating') {
    return matches ? `已找到 ${matches} 段相关资料，正在归纳答案` : '正在判断需要补查的内容'
  }
  return '正在检索相关资料'
}

async function scrollToLatest() {
  await nextTick()
  if (log.value) log.value.scrollTop = log.value.scrollHeight
}

async function submit() {
  const text = question.value.trim()
  if (busy.value) return
  if (text.length < 2) {
    ElMessage.warning('请至少输入两个字符')
    return
  }
  const history = turns.value.slice(-3).map(turn => ({
    question: turn.question,
    answer: turn.result?.answer.slice(0, 1200) ?? '',
  }))
  const id = nextId++
  turns.value.push({ id, question: text, progress: { stage: 'retrieving', matches: null } })
  question.value = ''
  busy.value = true
  await scrollToLatest()
  try {
    const result = await askOperationsKnowledge(text, history, (progress) => {
      const turn = turns.value.find((item) => item.id === id)
      if (turn) turn.progress = progress
      void scrollToLatest()
    })
    turns.value = turns.value.map((turn) => turn.id === id ? { ...turn, result } : turn)
  } catch (err) {
    turns.value = turns.value.filter((turn) => turn.id !== id)
    question.value = text
    notifyError(err, '知识库问答失败，请重试')
  } finally {
    busy.value = false
    await scrollToLatest()
  }
}
</script>

<template>
  <section class="knowledge-chat">
    <div ref="log" class="conversation" role="log" aria-label="知识问答记录">
      <el-empty v-if="!turns.length" description="问一个关于运营资料的问题">
        <el-button plain @click="question = '供应商缺货怎么处理？'">供应商缺货怎么处理？</el-button>
      </el-empty>
      <article v-for="turn in turns" :key="turn.id" class="turn">
        <p class="question">{{ turn.question }}</p>
        <div class="reply">
          <div v-if="!turn.result" class="progress" role="status">
            <el-icon class="is-loading" aria-hidden="true"><Loading /></el-icon>
            {{ progressText(turn.progress) }}
          </div>
          <template v-else>
            <el-tag v-if="turn.result.mode === 'retrieval'" type="info" effect="plain" size="small">仅资料检索</el-tag>
            <el-tag v-else-if="turn.result.mode === 'clarify'" effect="plain" size="small">需要补充</el-tag>
            <div v-if="turn.result.mode === 'answer'" class="markdown" v-html="renderOperationsAnswer(turn.result.answer)" />
            <p v-else class="answer">{{ turn.result.answer }}</p>
            <details v-if="turn.result.citations.length" class="citations">
              <summary>{{ turn.result.mode === 'answer' ? '参考资料' : '相关资料' }} · {{ turn.result.citations.length }} 段</summary>
              <ol>
                <li v-for="(citation, index) in turn.result.citations" :key="index">
                  <el-link :href="citationUrl(citation)" target="_blank" rel="noopener" type="primary">
                    {{ citation.title }} · {{ citation.section }}
                  </el-link>
                  <div class="markdown excerpt" v-html="renderOperationsAnswer(citation.excerpt)" />
                </li>
              </ol>
            </details>
          </template>
        </div>
      </article>
    </div>
    <form class="toolbar prompt" @submit.prevent="submit">
      <el-input
        v-model="question"
        :maxlength="350"
        placeholder="在运营知识库里查什么？"
        aria-label="在运营知识库提问"
        :disabled="busy"
      />
      <el-button native-type="submit" type="primary" :icon="Promotion" :loading="busy">提问</el-button>
    </form>
  </section>
</template>

<style scoped>
.knowledge-chat {
  display: flex;
  flex-direction: column;
  gap: var(--xh-space-3);
}

.conversation {
  min-height: 280px;
  max-height: max(320px, calc(100dvh - 306px));
  overflow: auto;
  border: 1px solid var(--xh-border);
  border-radius: var(--xh-radius-md);
  padding: var(--xh-space-4);
}

.turn + .turn {
  margin-top: var(--xh-space-4);
}

.question, .reply {
  padding: var(--xh-space-3) var(--xh-space-4);
  border-radius: var(--xh-radius-md);
  overflow-wrap: anywhere;
}

.question {
  white-space: pre-wrap;
  width: fit-content;
  max-width: 85%;
  margin: 0 0 var(--xh-space-2) auto;
  color: var(--xh-text);
  background: var(--xh-primary-soft);
}

.reply {
  background: var(--xh-bg);
  border: 1px solid var(--xh-border);
}

.answer {
  margin: var(--xh-space-1) 0;
  white-space: pre-wrap;
}

.progress {
  display: flex;
  align-items: center;
  gap: var(--xh-space-2);
  color: var(--xh-text-2);
}

.progress .el-icon {
  color: var(--xh-primary);
}

.markdown {
  line-height: 1.65;
}

.markdown :deep(h1), .markdown :deep(h2), .markdown :deep(h3), .markdown :deep(h4) {
  font-size: var(--xh-fs-md);
  color: var(--xh-text);
}

.markdown :deep(p), .markdown :deep(ol), .markdown :deep(ul) {
  margin: var(--xh-space-2) 0;
}

.markdown :deep(ol), .markdown :deep(ul) {
  padding-left: 1.4em;
}

.markdown :deep(blockquote) {
  margin-inline: 0;
  padding-inline-start: var(--xh-space-3);
  border-inline-start: 2px solid var(--xh-border);
}

.markdown :deep(table), .markdown :deep(pre) {
  display: block;
  max-width: 100%;
  overflow-x: auto;
}

.citations {
  margin: var(--xh-space-3) 0 0;
  padding-top: var(--xh-space-2);
  border-top: 1px solid var(--xh-border);
}

.citations summary {
  cursor: pointer;
  color: var(--xh-primary);
}

.citations ol {
  padding-left: 1.4em;
  margin-bottom: 0;
}

.citations li + li {
  margin-top: var(--xh-space-3);
}

.excerpt {
  color: var(--xh-text-2);
}

.prompt :deep(.el-input) {
  width: 0;
  flex: 1;
}
</style>
