<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import MarkdownView from './MarkdownView.vue'
import ToolSteps from './ToolSteps.vue'
import TurnSkills from './TurnSkills.vue'
import type { ChatMessage } from '../types/chat'

const props = defineProps<{ message: ChatMessage }>()

const avatar = computed(
  () => ({ user: '我', assistant: 'AI', system: '系统' })[props.message.role],
)

// 还没收到任何内容时显示等待提示
const waiting = computed(
  () =>
    props.message.streaming &&
    !props.message.content &&
    !props.message.reasoning &&
    !props.message.error,
)

const hasSteps = computed(() => (props.message.steps?.length ?? 0) > 0)

// 工具调用的过程：生成中默认展开，让人看得到 agent 在做什么；结束后收起，需要时再点开
const toolsOpen = ref(props.message.streaming)

watch(
  () => props.message.streaming,
  (streaming) => {
    toolsOpen.value = streaming
  },
)
</script>

<template>
  <li class="msg" :class="`msg--${message.role}`">
    <div class="msg__avatar">{{ avatar }}</div>
    <div class="msg__body">
      <details v-if="message.reasoning" class="msg__reasoning">
        <summary>思考过程</summary>
        <div class="msg__reasoning-text">{{ message.reasoning }}</div>
      </details>

      <details v-if="hasSteps" class="msg__tools" :open="toolsOpen" @toggle="toolsOpen = ($event.target as HTMLDetailsElement).open">
        <summary>
          {{ message.streaming ? '正在调用工具' : `工具调用（${message.steps!.length}）` }}
        </summary>
        <ToolSteps :steps="message.steps!" />
      </details>

      <div
        v-if="message.role === 'assistant' && (message.content || waiting)"
        class="msg__bubble msg__bubble--assistant"
      >
        <span v-if="waiting" class="msg__waiting">
          {{ hasSteps ? '正在执行工具…' : '正在思考…' }}
        </span>
        <MarkdownView v-else :source="message.content" />
      </div>
      <div v-else-if="message.role === 'system'" class="msg__notice">{{ message.content }}</div>
      <div v-else-if="message.role === 'user'" class="msg__bubble msg__bubble--user">
        {{ message.content }}
      </div>

      <p v-if="message.error" class="msg__error">{{ message.error }}</p>

      <TurnSkills
        v-if="message.role === 'assistant' && message.skills && message.skills.length > 0"
        :skills="message.skills"
      />

      <div
        v-if="message.role === 'assistant' && !message.streaming"
        class="msg__meta"
      >
        <span v-if="message.stopped" class="msg__tag">已停止</span>
        <span v-else-if="message.finishReason === 'length'" class="msg__tag msg__tag--warn">
          已达到长度上限，回答可能不完整
        </span>
        <span v-if="message.skillCount !== undefined">
          注入 {{ message.skillCount }} 个 skill · 索引约 {{ message.indexTokens }} tokens
        </span>
        <span v-if="message.usage">
          输入 {{ message.usage.promptTokens }} · 输出 {{ message.usage.completionTokens }} tokens
        </span>
      </div>
    </div>
  </li>
</template>

<style scoped>
.msg {
  display: flex;
  gap: 12px;
  align-items: flex-start;
}

.msg--user {
  flex-direction: row-reverse;
}

.msg__avatar {
  flex: none;
  width: 32px;
  height: 32px;
  border-radius: 50%;
  display: grid;
  place-items: center;
  font-size: 12px;
  font-weight: 600;
  color: var(--muted);
  background: var(--panel);
  border: 1px solid var(--border);
}

.msg--user .msg__avatar {
  color: #fff;
  background: var(--primary);
  border-color: var(--primary);
}

.msg__body {
  display: flex;
  flex-direction: column;
  gap: 6px;
  min-width: 0;
  max-width: min(100% - 44px, 760px);
}

.msg__bubble {
  padding: 10px 14px;
  border-radius: 12px;
  word-break: break-word;
}

.msg__bubble--assistant {
  background: var(--panel);
  border: 1px solid var(--border);
  border-top-left-radius: 4px;
}

.msg__bubble--user {
  white-space: pre-wrap;
  color: #fff;
  background: var(--primary);
  border-top-right-radius: 4px;
}

/* 命令的执行结果 */
.msg__notice {
  padding: 8px 12px;
  border-radius: 8px;
  font-size: 13px;
  color: var(--muted);
  background: var(--code-bg);
  border-left: 3px solid var(--border);
  overflow-wrap: anywhere;
}

.msg__waiting {
  color: var(--muted);
}

.msg__reasoning,
.msg__tools {
  font-size: 13px;
  color: var(--muted);
  background: var(--panel);
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 6px 12px;
}

.msg__reasoning summary,
.msg__tools summary {
  cursor: pointer;
  user-select: none;
}

.msg__tools[open] summary {
  margin-bottom: 6px;
}

.msg__reasoning-text {
  margin-top: 6px;
  white-space: pre-wrap;
  border-top: 1px dashed var(--border);
  padding-top: 6px;
}

.msg__error {
  margin: 0;
  color: var(--danger);
  font-size: 14px;
  background: var(--danger-soft);
  border-radius: 8px;
  padding: 8px 12px;
}

.msg__meta {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  color: var(--muted);
  font-size: 12px;
}

.msg__tag {
  padding: 0 8px;
  border-radius: 999px;
  background: var(--code-bg);
}

.msg__tag--warn {
  color: var(--warn);
  background: var(--warn-soft);
}
</style>
