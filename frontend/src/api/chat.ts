import { getJson, toApiError } from './client'
import { readSseStream } from './sse'
import type { ChatEvent, ChatMessageDto, HealthInfo } from '../types/chat'

const KNOWN_EVENTS = new Set<string>([
  'turn_start',
  'reasoning',
  'tool_call',
  'skill_loaded',
  'delta',
  'usage',
  'turn_end',
  'error',
])

export function fetchHealth(signal?: AbortSignal): Promise<HealthInfo> {
  return getJson<HealthInfo>('/api/health', signal)
}

/**
 * 发送一轮对话，按到达顺序产出后端事件。
 * messages 是完整对话，最后一条是本轮输入。
 */
export async function* streamChat(
  messages: ChatMessageDto[],
  signal?: AbortSignal,
): AsyncGenerator<ChatEvent> {
  const response = await fetch('/api/chat', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ messages }),
    signal,
  })
  if (!response.ok) throw await toApiError(response)
  if (!response.body) throw new Error('当前浏览器不支持流式读取响应')

  for await (const { event, data } of readSseStream(response.body, signal)) {
    // 不认识的事件先跳过，方便后端以后新增事件
    if (!KNOWN_EVENTS.has(event)) continue
    yield { type: event, data: JSON.parse(data) } as ChatEvent
  }
}
