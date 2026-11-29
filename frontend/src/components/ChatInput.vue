<script setup lang="ts">
import { ref } from 'vue'
import { useChatStore } from '../stores/chat'

const chat = useChatStore()
const draft = ref('')
const textareaEl = ref<HTMLTextAreaElement | null>(null)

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
    <textarea
      ref="textareaEl"
      v-model="draft"
      class="composer__input"
      rows="1"
      placeholder="输入消息，Enter 发送，Shift + Enter 换行"
      @keydown="onKeydown"
      @input="resize"
    />
    <button v-if="chat.streaming" class="btn" type="button" @click="chat.stop()">停止</button>
    <button v-else class="btn btn--primary" type="submit" :disabled="!draft.trim()">发送</button>
  </form>
</template>

<style scoped>
.composer {
  display: flex;
  align-items: flex-end;
  gap: 12px;
  max-width: 860px;
  width: 100%;
  margin: 0 auto;
  padding: 12px 20px 20px;
}

.composer__input {
  flex: 1;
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
