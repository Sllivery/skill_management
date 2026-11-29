export interface SseEvent {
  event: string
  data: string
}

/**
 * 事件块之间用空行分隔，兼容 \r\n、\r、\n。
 * `\r(?!\n)` 是为了让一个 \r\n 只算一个换行，否则回溯时会把它拆成两个，单个换行就被误判成空行。
 */
const BLOCK_SEPARATOR = /(?:\r\n|\r(?!\n)|\n){2}/
const LINE_SEPARATOR = /\r\n|\r|\n/

/** 从已接收的文本里切出完整的事件块，剩下不完整的部分留待后续拼接 */
export function takeCompleteBlocks(buffer: string): { blocks: string[]; rest: string } {
  const blocks: string[] = []
  let rest = buffer
  while (true) {
    const match = BLOCK_SEPARATOR.exec(rest)
    if (!match) break
    blocks.push(rest.slice(0, match.index))
    rest = rest.slice(match.index + match[0].length)
  }
  return { blocks, rest }
}

/** 解析一个事件块。没有 data 的块（例如以冒号开头的心跳注释）返回 null */
export function parseBlock(block: string): SseEvent | null {
  let event = 'message'
  const dataLines: string[] = []
  for (const line of block.split(LINE_SEPARATOR)) {
    if (line === '' || line.startsWith(':')) continue
    const colon = line.indexOf(':')
    const field = colon === -1 ? line : line.slice(0, colon)
    let value = colon === -1 ? '' : line.slice(colon + 1)
    // 规范允许冒号后跟一个可选空格
    if (value.startsWith(' ')) value = value.slice(1)
    if (field === 'event') event = value
    else if (field === 'data') dataLines.push(value)
  }
  if (dataLines.length === 0) return null
  return { event, data: dataLines.join('\n') }
}

/** 逐个读出响应体里的 SSE 事件。传入 signal 后，中断时会立刻结束读取 */
export async function* readSseStream(
  body: ReadableStream<Uint8Array>,
  signal?: AbortSignal,
): AsyncGenerator<SseEvent> {
  const reader = body.getReader()
  const decoder = new TextDecoder()
  const stop = () => {
    void reader.cancel(signal?.reason).catch(() => {})
  }
  signal?.addEventListener('abort', stop, { once: true })

  let buffer = ''
  try {
    while (true) {
      const { done, value } = await reader.read()
      if (done) break
      // stream: true 让被截断的多字节字符留到下一个分片再解码
      buffer += decoder.decode(value, { stream: true })
      const { blocks, rest } = takeCompleteBlocks(buffer)
      buffer = rest
      for (const block of blocks) {
        const parsed = parseBlock(block)
        if (parsed) yield parsed
      }
    }
    // 中断时剩下的只是残缺的事件，不必再解析
    if (signal?.aborted) return
    // 流结束时可能还有一个没跟上空行的事件
    const last = parseBlock(buffer + decoder.decode())
    if (last) yield last
  } finally {
    signal?.removeEventListener('abort', stop)
    reader.releaseLock()
  }
}
