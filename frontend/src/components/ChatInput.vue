<script setup lang="ts">
import { computed, ref } from 'vue'
import { useChatStore } from '../stores/chat'
import { COMMAND_HINT } from '../commands/commands'

const chat = useChatStore()
const draft = ref('')
const textareaEl = ref<HTMLTextAreaElement | null>(null)

// 输入以 / 开头时提示有哪些命令
const commandHint = computed(() => (draft.value.trimStart().startsWith('/') ? COMMAND_HINT : ''))

function submit(): void {
  const text = draft.value.trim()
  if (!text || chat.streaming) return
  draft.value = ''
  resize()
  void chat.send(text)
}

function onKeydown(event: KeyboardEvent): void {
  // 输入法正在选词时的回车不能当作发送
  if (event.key !== 'Enter' || event.shiftKey || event.isComposing || event.keyCode === 229) {
    return
  }
  event.preventDefault()
  submit()
}

function resize(): void {
  const el = textareaEl.value
  if (!el) return
  el.style.height = 'auto'
  el.style.height = `${Math.min(el.scrollHeight, 200)}px`
}
</script>

<template>
  <form class="composer" @submit.prevent="submit">
    <div class="composer__field">
      <textarea
        ref="textareaEl"
        v-model="draft"
        class="composer__input"
        rows="1"
        placeholder="输入消息，Enter 发送，Shift + Enter 换行"
        aria-label="输入消息"
        @keydown="onKeydown"
        @input="resize"
      />
      <p v-if="commandHint" class="composer__hint">命令：{{ commandHint }}</p>
    </div>
    <button v-if="chat.streaming" class="btn" type="button" @click="chat.stop()">停止</button>
    <button v-else class="btn btn--primary" type="submit" :disabled="!draft.trim()">发送</button>
  </form>
</template>

<style scoped>
.composer {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  max-width: 860px;
  width: 100%;
  margin: 0 auto;
  padding: 12px 20px 20px;
}

.composer__field {
  flex: 1;
  min-width: 0;
}

.composer__hint {
  margin: 4px 2px 0;
  color: var(--muted);
  font-size: 12px;
}

.composer__input {
  /* 外层容器不是 flex 布局，这里靠块级元素撑满宽度 */
  display: block;
  width: 100%;
  min-height: 44px;
  max-height: 200px;
  resize: none;
  font: inherit;
  color: var(--text);
  background: var(--panel);
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 10px 14px;
  outline: none;
  transition: border-color 0.15s;
}

.composer__input:focus {
  border-color: var(--primary);
}

.composer__input::placeholder {
  color: var(--muted);
}

.composer .btn {
  height: 44px;
  padding: 0 20px;
}
</style>
