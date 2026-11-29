import { defineStore } from 'pinia'
import { computed, reactive, ref } from 'vue'
import { ApiError } from '../api/client'
import { fetchHealth, streamChat } from '../api/chat'
import type { ChatEvent, ChatMessage, ChatMessageDto, HealthInfo } from '../types/chat'

let nextId = 1

/** 把异常转成给用户看的说明 */
export function describeError(error: unknown): string {
  if (error instanceof ApiError) return error.message
  // fetch 在断网、跨域失败等情况下抛出 TypeError
  if (error instanceof TypeError) return '无法连接后端服务，请确认后端已经启动'
  return error instanceof Error ? error.message : '发生未知错误'
}

function applyEvent(reply: ChatMessage, event: ChatEvent): void {
  switch (event.type) {
    case 'reasoning':
      reply.reasoning = (reply.reasoning ?? '') + event.data.content
      break
    case 'delta':
      reply.content += event.data.content
      break
    case 'usage':
      reply.usage = {
        promptTokens: event.data.prompt_tokens,
        completionTokens: event.data.completion_tokens,
        totalTokens: event.data.total_tokens,
      }
      break
    case 'turn_end':
      reply.finishReason = event.data.finish_reason
      break
    default:
      // turn_start 目前没有需要展示的信息
      break
  }
}

export const useChatStore = defineStore('chat', () => {
  const messages = ref<ChatMessage[]>([])
  const streaming = ref(false)
  const health = ref<HealthInfo | null>(null)
  const healthError = ref('')
  let controller: AbortController | null = null

  const model = computed(() => health.value?.model ?? '')
  const apiKeyMissing = computed(() => health.value?.api_key_configured === false)

  async function loadHealth(): Promise<void> {
    healthError.value = ''
    try {
      health.value = await fetchHealth()
    } catch (error) {
      healthError.value = describeError(error)
    }
  }

  async function send(text: string): Promise<void> {
    const content = text.trim()
    if (!content || streaming.value) return

    messages.value.push(reactive<ChatMessage>({ id: String(nextId++), role: 'user', content }))

    // 必须在放入空的回复占位之前构造：后端要求最后一条是本轮的用户输入
    // 没有内容的消息（例如出错的那一轮）不算对话，不发送
    const history: ChatMessageDto[] = messages.value.flatMap((message) =>
      message.role === 'system' || !message.content
        ? []
        : [{ role: message.role, content: message.content }],
    )

    const reply = reactive<ChatMessage>({
      id: String(nextId++),
      role: 'assistant',
      content: '',
      streaming: true,
    })
    messages.value.push(reply)

    controller = new AbortController()
    const { signal } = controller
    streaming.value = true
    let completed = false
    let stoppedByUser = false
    try {
      for await (const event of streamChat(history, signal)) {
        if (event.type === 'error') {
          reply.error = event.data.message
          break
        }
        if (event.type === 'turn_end') completed = true
        applyEvent(reply, event)
      }
    } catch (error) {
      if (!signal.aborted) reply.error = describeError(error)
    } finally {
      // 必须在主动断开之前读取，否则每一轮都会被当成"用户停止"
      stoppedByUser = signal.aborted
      // 提前退出时断开与后端的连接
      controller.abort()
      controller = null
      streaming.value = false
      reply.streaming = false
    }

    if (stoppedByUser) reply.stopped = true
    else if (!completed && !reply.error) reply.error = '连接中断，回复可能不完整'
  }

  function stop(): void {
    controller?.abort()
  }

  function reset(): void {
    stop()
    messages.value = []
  }

  return { messages, streaming, health, healthError, model, apiKeyMissing, loadHealth, send, stop, reset }
})
