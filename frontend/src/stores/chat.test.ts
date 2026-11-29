import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { useChatStore } from './chat'

const encoder = new TextEncoder()

type EventSpec = [event: string, data: object]

function sseText(...events: EventSpec[]): string {
  return events.map(([event, data]) => `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`).join('')
}

function sseResponse(...events: EventSpec[]): Response {
  return new Response(sseText(...events), {
    status: 200,
    headers: { 'Content-Type': 'text/event-stream' },
  })
}

const DONE: EventSpec = ['turn_end', { finish_reason: 'stop' }]

/** 让接下来几次 fetch 依次返回这些响应 */
function mockFetch(...responses: Array<Response | Promise<Response>>): void {
  fetchMock.mockReset()
  for (const response of responses) fetchMock.mockImplementationOnce(() => Promise.resolve(response))
}

const fetchMock = vi.fn<(input: string | URL | Request, init?: RequestInit) => Promise<Response>>()

function lastReply() {
  const messages = useChatStore().messages
  return messages[messages.length - 1]!
}

describe('chat store', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.stubGlobal('fetch', fetchMock)
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('把回复流式写入同一条消息，并带上 token 用量', async () => {
    mockFetch(
      sseResponse(
        ['turn_start', { turn_id: 't1', skill_count: 8, index_mode: 'full', index_tokens: 337 }],
        ['delta', { content: '你' }],
        ['delta', { content: '好' }],
        ['usage', { prompt_tokens: 10, completion_tokens: 2, total_tokens: 12 }],
        DONE,
      ),
    )
    const chat = useChatStore()

    await chat.send('  打个招呼  ')

    expect(chat.messages.map((m) => [m.role, m.content])).toEqual([
      ['user', '打个招呼'],
      ['assistant', '你好'],
    ])
    expect(lastReply()).toMatchObject({
      streaming: false,
      finishReason: 'stop',
      usage: { promptTokens: 10, completionTokens: 2, totalTokens: 12 },
    })
    expect(lastReply().error).toBeUndefined()
    expect(lastReply().stopped).toBeUndefined()
    expect(chat.streaming).toBe(false)
    // 这一轮注入 prompt 的 skill 索引信息，来自 turn_start 事件
    expect(lastReply().skillCount).toBe(8)
    expect(lastReply().indexTokens).toBe(337)
  })

  it('正常结束的回复不会被标记成"已停止"', async () => {
    mockFetch(sseResponse(['delta', { content: '好' }], DONE))
    await useChatStore().send('在吗')
    expect(lastReply().stopped).toBeUndefined()
  })

  it('发送的是完整对话，最后一条是本轮输入', async () => {
    mockFetch(sseResponse(['delta', { content: '第一答' }], DONE), sseResponse(['delta', { content: '第二答' }], DONE))
    const chat = useChatStore()

    await chat.send('第一问')
    await chat.send('第二问')

    const [, init] = fetchMock.mock.calls[1]!
    expect(JSON.parse(init!.body as string)).toEqual({
      messages: [
        { role: 'user', content: '第一问' },
        { role: 'assistant', content: '第一答' },
        { role: 'user', content: '第二问' },
      ],
    })
  })

  it('上一轮出错没有产生内容时，下一轮不发送空的 assistant 消息', async () => {
    mockFetch(
      sseResponse(['error', { code: 'rate_limited', message: '稍后重试' }]),
      sseResponse(['delta', { content: '好' }], DONE),
    )
    const chat = useChatStore()

    await chat.send('第一问')
    await chat.send('第二问')

    const [, init] = fetchMock.mock.calls[1]!
    expect(JSON.parse(init!.body as string)).toEqual({
      messages: [
        { role: 'user', content: '第一问' },
        { role: 'user', content: '第二问' },
      ],
    })
  })

  it('思考过程单独存放，不混入回复正文', async () => {
    mockFetch(sseResponse(['reasoning', { content: '想一想' }], ['delta', { content: '答案' }], DONE))
    await useChatStore().send('为什么')
    expect(lastReply().reasoning).toBe('想一想')
    expect(lastReply().content).toBe('答案')
  })

  it('后端推送 error 事件时，在回复上显示原因', async () => {
    mockFetch(
      sseResponse(
        ['delta', { content: '已经写了一半' }],
        ['error', { code: 'rate_limited', message: '请求过于频繁或额度不足，请稍后重试' }],
        ['delta', { content: '出错后不应再显示' }],
      ),
    )
    await useChatStore().send('你好')

    expect(lastReply().content).toBe('已经写了一半')
    expect(lastReply().error).toBe('请求过于频繁或额度不足，请稍后重试')
    expect(lastReply().streaming).toBe(false)
  })

  it('开流之前就失败时（例如没有配置 API Key），显示后端给出的说明', async () => {
    mockFetch(new Response(JSON.stringify({ detail: '服务端未配置 GLM_API_KEY' }), { status: 500 }))
    await useChatStore().send('你好')

    expect(lastReply().content).toBe('')
    expect(lastReply().error).toBe('服务端未配置 GLM_API_KEY')
    expect(lastReply().streaming).toBe(false)
  })

  it('后端连不上时给出提示', async () => {
    fetchMock.mockReset()
    fetchMock.mockImplementation(() => Promise.reject(new TypeError('Failed to fetch')))
    await useChatStore().send('你好')

    expect(lastReply().error).toBe('无法连接后端服务，请确认后端已经启动')
  })

  it('回复没有正常结束就断开时，提示回复可能不完整', async () => {
    mockFetch(sseResponse(['delta', { content: '只有一半' }]))
    await useChatStore().send('你好')

    expect(lastReply().error).toBe('连接中断，回复可能不完整')
  })

  it('用户停止后保留已生成的内容，并标记为已停止', async () => {
    // 只吐出一段内容，之后既没有数据也不会关闭
    const body = new ReadableStream<Uint8Array>({
      start(stream) {
        stream.enqueue(encoder.encode(sseText(['delta', { content: '部分回答' }])))
      },
    })
    mockFetch(new Response(body, { status: 200 }))
    const chat = useChatStore()

    const sending = chat.send('讲个长一点的故事')
    await vi.waitFor(() => expect(lastReply().content).toBe('部分回答'))
    expect(chat.streaming).toBe(true)
    expect(lastReply().streaming).toBe(true)

    chat.stop()
    await sending

    expect(lastReply()).toMatchObject({ content: '部分回答', stopped: true, streaming: false })
    expect(lastReply().error).toBeUndefined()
    expect(chat.streaming).toBe(false)
  })

  it('回复在生成过程中处于 streaming 状态，结束后才显示用量', async () => {
    const body = new ReadableStream<Uint8Array>({
      start(stream) {
        stream.enqueue(encoder.encode(sseText(['delta', { content: '生成中' }], ['usage', { prompt_tokens: 1, completion_tokens: 1, total_tokens: 2 }])))
      },
    })
    mockFetch(new Response(body, { status: 200 }))
    const chat = useChatStore()

    const sending = chat.send('你好')
    await vi.waitFor(() => expect(lastReply().content).toBe('生成中'))
    expect(lastReply().streaming).toBe(true)

    chat.stop()
    await sending
    expect(lastReply().streaming).toBe(false)
  })

  it('生成过程中不接受新的发送', async () => {
    const body = new ReadableStream<Uint8Array>({
      start(stream) {
        stream.enqueue(encoder.encode(sseText(['delta', { content: '生成中' }])))
      },
    })
    mockFetch(new Response(body, { status: 200 }))
    const chat = useChatStore()

    const sending = chat.send('第一个问题')
    await vi.waitFor(() => expect(lastReply().content).toBe('生成中'))
    await chat.send('第二个问题')

    expect(chat.messages).toHaveLength(2)
    expect(fetchMock).toHaveBeenCalledTimes(1)

    chat.stop()
    await sending
  })

  it('不接受空白消息', async () => {
    mockFetch()
    const chat = useChatStore()
    await chat.send('   ')
    expect(chat.messages).toHaveLength(0)
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it('新对话会清空消息', async () => {
    mockFetch(sseResponse(['delta', { content: '好' }], DONE))
    const chat = useChatStore()
    await chat.send('你好')
    chat.reset()
    expect(chat.messages).toHaveLength(0)
  })

  it('健康检查：读取模型名，并识别出没有配置 API Key', async () => {
    mockFetch(Response.json({ status: 'ok', model: 'glm-5.4', api_key_configured: false }))
    const chat = useChatStore()
    await chat.loadHealth()

    expect(chat.model).toBe('glm-5.4')
    expect(chat.apiKeyMissing).toBe(true)
    expect(chat.healthError).toBe('')
  })

  it('健康检查：后端不可用时记录原因', async () => {
    fetchMock.mockReset()
    fetchMock.mockImplementation(() => Promise.reject(new TypeError('Failed to fetch')))
    const chat = useChatStore()
    await chat.loadHealth()

    expect(chat.healthError).toBe('无法连接后端服务，请确认后端已经启动')
    expect(chat.apiKeyMissing).toBe(false)
  })
})
