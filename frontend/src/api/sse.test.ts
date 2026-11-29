import { describe, expect, it } from 'vitest'
import { parseBlock, readSseStream, takeCompleteBlocks, type SseEvent } from './sse'

const encoder = new TextEncoder()

function streamOf(...chunks: Uint8Array[]): ReadableStream<Uint8Array> {
  return new ReadableStream({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(chunk)
      controller.close()
    },
  })
}

async function collect(body: ReadableStream<Uint8Array>, signal?: AbortSignal): Promise<SseEvent[]> {
  const events: SseEvent[] = []
  for await (const event of readSseStream(body, signal)) events.push(event)
  return events
}

/** 把文本编码后按固定字节数切块 */
function chunked(text: string, size: number): Uint8Array[] {
  const bytes = encoder.encode(text)
  const chunks: Uint8Array[] = []
  for (let i = 0; i < bytes.length; i += size) chunks.push(bytes.slice(i, i + size))
  return chunks
}

const SAMPLE = [
  ': keep-alive',
  '',
  'event: turn_start',
  'data: {"turn_id":"t1"}',
  '',
  'event: delta',
  'data: {"content":"你好，世界"}',
  '',
  'event: delta',
  'data: {"content":"！"}',
  '',
].join('\n')

const EXPECTED: SseEvent[] = [
  { event: 'turn_start', data: '{"turn_id":"t1"}' },
  { event: 'delta', data: '{"content":"你好，世界"}' },
  { event: 'delta', data: '{"content":"！"}' },
]

describe('takeCompleteBlocks', () => {
  it('切出完整的事件块，并保留不完整的尾部', () => {
    expect(takeCompleteBlocks('event: a\ndata: 1\n\nevent: b\ndata: 2\n')).toEqual({
      blocks: ['event: a\ndata: 1'],
      rest: 'event: b\ndata: 2\n',
    })
  })

  it('兼容 CRLF 分隔符', () => {
    expect(takeCompleteBlocks('a\r\n\r\nb').blocks).toEqual(['a'])
  })

  it('CRLF 只算一个换行，不会被拆成空行', () => {
    expect(takeCompleteBlocks('event: a\r\ndata: 1\r\n\r\nevent: b')).toEqual({
      blocks: ['event: a\r\ndata: 1'],
      rest: 'event: b',
    })
  })
})

describe('parseBlock', () => {
  it('读取 event 和 data', () => {
    expect(parseBlock('event: delta\ndata: {"content":"你好"}')).toEqual({
      event: 'delta',
      data: '{"content":"你好"}',
    })
  })

  it('多行 data 用换行拼接', () => {
    expect(parseBlock('data: 第一行\ndata: 第二行')).toEqual({
      event: 'message',
      data: '第一行\n第二行',
    })
  })

  it('没有 data 的块（例如心跳注释）返回 null', () => {
    expect(parseBlock(': ping')).toBeNull()
    expect(parseBlock('')).toBeNull()
  })
})

describe('readSseStream', () => {
  it('按到达顺序产出事件，忽略心跳注释', async () => {
    expect(await collect(streamOf(encoder.encode(SAMPLE)))).toEqual(EXPECTED)
  })

  it('分片边界落在事件中间或多字节字符中间时也能正确解析', async () => {
    // 每个分片 3 字节：既会切断事件块，也会切断占 3 字节的汉字
    expect(await collect(streamOf(...chunked(SAMPLE, 3)))).toEqual(EXPECTED)
  })

  it('流的最后没有空行时，最后一个事件也不会丢', async () => {
    const body = streamOf(encoder.encode('event: delta\ndata: {"content":"好"}'))
    expect(await collect(body)).toEqual([{ event: 'delta', data: '{"content":"好"}' }])
  })

  it('兼容 CRLF 换行', async () => {
    expect(await collect(streamOf(encoder.encode('event: a\r\ndata: 1\r\n\r\nevent: b\r\ndata: 2\r\n\r\n')))).toEqual([
      { event: 'a', data: '1' },
      { event: 'b', data: '2' },
    ])
  })

  it('分片边界落在 CRLF 中间时也能正确解析', async () => {
    const text = 'event: a\r\ndata: 1\r\n\r\nevent: b\r\ndata: 2\r\n\r\n'
    expect(await collect(streamOf(...chunked(text, 1)))).toEqual([
      { event: 'a', data: '1' },
      { event: 'b', data: '2' },
    ])
  })

  it('中断后立即结束读取，不再产出残缺的事件', async () => {
    const controller = new AbortController()
    // 只吐出一段内容，之后一直没有数据也不会关闭
    const body = new ReadableStream<Uint8Array>({
      start(stream) {
        stream.enqueue(
          encoder.encode('event: delta\ndata: {"content":"开始"}\n\nevent: delta\ndata: {"con'),
        )
      },
    })

    const events: SseEvent[] = []
    const reading = (async () => {
      for await (const event of readSseStream(body, controller.signal)) events.push(event)
    })()
    controller.abort()
    await reading

    expect(events).toEqual([{ event: 'delta', data: '{"content":"开始"}' }])
  })
})
