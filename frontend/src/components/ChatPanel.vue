<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import ChatInput from './ChatInput.vue'
import ChatMessageView from './ChatMessage.vue'
import { useChatStore } from '../stores/chat'

const chat = useChatStore()
const listEl = ref<HTMLElement | null>(null)
// 用户往上翻历史时暂停自动滚动
const stickToBottom = ref(true)

const streamedLength = computed(() =>
  chat.messages.reduce((sum, m) => sum + m.content.length + (m.reasoning?.length ?? 0), 0),
)

function scrollToBottom(): void {
  const el = listEl.value
  if (el) el.scrollTop = el.scrollHeight
}

// 新消息总是滚到底；流式输出和收尾（出现用量信息等）时，只在本来就贴着底部的情况下跟随。
// flush: 'post' 保证在界面更新之后再滚动
watch(
  [streamedLength, () => chat.messages.length, () => chat.streaming],
  ([, length], [, previousLength]) => {
    if (length !== previousLength) stickToBottom.value = true
    if (stickToBottom.value) scrollToBottom()
  },
  { flush: 'post' },
)

function onScroll(): void {
  const el = listEl.value
  if (!el) return
  stickToBottom.value = el.scrollHeight - el.scrollTop - el.clientHeight < 80
}
</script>

<template>
  <section class="chat">
    <header class="chat__header">
      <div class="chat__heading">
        <h1 class="chat__title">对话</h1>
        <span v-if="chat.model" class="chat__model">{{ chat.model }}</span>
      </div>
      <button
        class="btn"
        type="button"
        :disabled="chat.messages.length === 0"
        @click="chat.reset()"
      >
        新对话
      </button>
    </header>

    <div v-if="chat.healthError" class="banner">
      <span>后端不可用：{{ chat.healthError }}</span>
      <button class="btn btn--small" type="button" @click="chat.loadHealth()">重试</button>
    </div>
    <div v-else-if="chat.apiKeyMissing" class="banner">
      <span>
        后端还没有配置 GLM API Key。把 <code>backend/.env.example</code> 复制为
        <code>backend/.env</code>，填写 <code>GLM_API_KEY</code> 后重启后端。
      </span>
      <button class="btn btn--small" type="button" @click="chat.loadHealth()">重新检查</button>
    </div>

    <div ref="listEl" class="chat__list" @scroll="onScroll">
      <p v-if="chat.messages.length === 0" class="chat__empty">输入消息开始对话，回复会实时显示。</p>
      <ol v-else class="chat__messages">
        <ChatMessageView v-for="message in chat.messages" :key="message.id" :message="message" />
      </ol>
    </div>

    <ChatInput />
  </section>
</template>

<style scoped>
.chat {
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
}

.chat__header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  height: 56px;
  padding: 0 20px;
  background: var(--panel);
  border-bottom: 1px solid var(--border);
}

.chat__heading {
  display: flex;
  align-items: baseline;
  gap: 10px;
  min-width: 0;
}

.chat__title {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
}

.chat__model {
  color: var(--muted);
  font-size: 13px;
}

.banner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 8px 20px;
  font-size: 14px;
  color: var(--warn);
  background: var(--warn-soft);
  border-bottom: 1px solid var(--border);
}

.banner code {
  background: rgb(0 0 0 / 0.06);
}

.chat__list {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 20px;
  scroll-behavior: auto;
}

.chat__empty {
  margin: 0;
  color: var(--muted);
  text-align: center;
}

.chat__messages {
  display: flex;
  flex-direction: column;
  gap: 20px;
  max-width: 820px;
  margin: 0 auto;
  padding: 0;
  list-style: none;
}
</style>
