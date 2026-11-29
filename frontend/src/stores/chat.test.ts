import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { useChatStore } from './chat'
import { useSkillsStore } from './skills'
import type { SkillsResponse } from '../types/skill'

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

  it('记录工具调用的过程和结果', async () => {
    mockFetch(
      sseResponse(
        ['turn_start', { turn_id: 't1', skill_count: 2, index_mode: 'full', index_tokens: 80 }],
        ['tool_call', { call_id: 'c1', tool: 'load_skill', arguments: { name: 'outline' } }],
        ['skill_loaded', { name: 'outline', via: 'load_skill', path: null, ok: true }],
        ['tool_call', { call_id: 'c2', tool: 'read_skill_file', arguments: { name: 'outline', path: 'references/style.md' } }],
        ['skill_loaded', { name: 'outline', via: 'read_skill_file', path: 'references/style.md', ok: true }],
        ['tool_call', { call_id: 'c3', tool: 'load_skill', arguments: { name: 'nope' } }],
        ['skill_loaded', { name: 'nope', via: 'load_skill', path: null, ok: false }],
        ['tool_call', { call_id: 'c4', tool: 'search_skills', arguments: { query: '大纲' } }],
        ['delta', { content: '回答' }],
        ['turn_end', {
          finish_reason: 'stop',
          tool_rounds: 4,
          skills: [
            { name: 'outline', via: 'load_skill', path: null, ok: true },
            { name: 'outline', via: 'read_skill_file', path: 'references/style.md', ok: true },
            { name: 'nope', via: 'load_skill', path: null, ok: false },
          ],
        }],
      ),
    )
    const chat = useChatStore()

    await chat.send('写个大纲')

    expect(lastReply().steps).toEqual([
      { callId: 'c1', tool: 'load_skill', arguments: { name: 'outline' }, skill: 'outline', status: 'done', path: null },
      { callId: 'c2', tool: 'read_skill_file', arguments: { name: 'outline', path: 'references/style.md' }, skill: 'outline', status: 'done', path: 'references/style.md' },
      { callId: 'c3', tool: 'load_skill', arguments: { name: 'nope' }, skill: 'nope', status: 'failed', path: null },
      // search_skills 不针对单个 skill，后端不为它发 skill_loaded；一轮结束时收尾
      { callId: 'c4', tool: 'search_skills', arguments: { query: '大纲' }, skill: null, status: 'done' },
    ])
    // 加载了哪些 skill 以后端在 turn_end 里给出的为准
    expect(lastReply().skills).toHaveLength(3)
    expect(lastReply().toolRounds).toBe(4)
  })

  it('这次会话里读过的 skill 汇总成一组名字，供侧边栏高亮', async () => {
    mockFetch(
      sseResponse(
        ['tool_call', { call_id: 'c1', tool: 'load_skill', arguments: { name: 'outline' } }],
        ['skill_loaded', { name: 'outline', via: 'load_skill', path: null, ok: true }],
        ['turn_end', { finish_reason: 'stop', tool_rounds: 1, skills: [{ name: 'outline', via: 'load_skill', path: null, ok: true }] }],
      ),
      sseResponse(
        ['tool_call', { call_id: 'c2', tool: 'load_skill', arguments: { name: 'hook' } }],
        ['skill_loaded', { name: 'hook', via: 'load_skill', path: null, ok: true }],
        ['turn_end', { finish_reason: 'stop', tool_rounds: 1, skills: [{ name: 'hook', via: 'load_skill', path: null, ok: true }] }],
      ),
    )
    const chat = useChatStore()

    expect([...chat.loadedSkillNames]).toEqual([])
    await chat.send('第一问')
    expect([...chat.loadedSkillNames]).toEqual(['outline'])
    await chat.send('第二问')
    expect([...chat.loadedSkillNames]).toEqual(['outline', 'hook'])

    chat.reset()
    expect([...chat.loadedSkillNames]).toEqual([])
  })

  it('中途中断时，用已收到的结果补上这一轮加载的 skill', async () => {
    const body = new ReadableStream<Uint8Array>({
      start(stream) {
        stream.enqueue(
          encoder.encode(
            sseText(
              ['tool_call', { call_id: 'c1', tool: 'load_skill', arguments: { name: 'outline' } }],
              ['skill_loaded', { name: 'outline', via: 'load_skill', path: null, ok: true }],
              ['delta', { content: '写到一半' }],
            ),
          ),
        )
      },
    })
    mockFetch(new Response(body, { status: 200 }))
    const chat = useChatStore()

    const sending = chat.send('写个大纲')
    await vi.waitFor(() => expect(lastReply().content).toBe('写到一半'))
    chat.stop()
    await sending

    expect(lastReply().skills).toEqual([{ name: 'outline', via: 'load_skill', path: null, ok: true }])
    expect(lastReply().error).toBeUndefined()
  })

  it('/reload 重新扫描 skill，并把结果作为系统提示显示', async () => {
    const reloadResponse: SkillsResponse = {
      loaded_at: '2026-11-29T13:00:00',
      summary: { ready: 9, shadowed: 1, error: 0 },
      warnings: [],
      index: { mode: 'full', tokens: 400, budget: 8000, skill_count: 9 },
      changes: { added: ['new-skill'], removed: [], updated: ['old-skill'] },
      skills: [],
    }
    fetchMock.mockReset()
    fetchMock.mockResolvedValue(Response.json(reloadResponse))
    const chat = useChatStore()
    const skills = useSkillsStore()
    const { changes: _changes, ...previous } = reloadResponse
    skills.response = { ...previous, summary: { ready: 8, shadowed: 1, error: 1 } }

    await chat.send('/reload')

    expect(fetchMock).toHaveBeenCalledTimes(1)
    const [url, init] = fetchMock.mock.calls[0]!
    expect(url).toBe('/api/skills/reload')
    expect(init?.method).toBe('POST')
    // 不作为对话发送，所以只有一条系统提示
    expect(chat.messages).toHaveLength(1)
    expect(chat.messages[0]).toMatchObject({ role: 'system' })
    expect(chat.messages[0]!.content).toBe('已重新加载 skill：成功 9 · 已覆盖 1 · 失败 0（新增 1 / 修改 1）')
    expect(skills.summary.ready).toBe(9)
  })

  it('/reload 失败时提示原因，并保留上一次的列表', async () => {
    fetchMock.mockReset()
    fetchMock.mockResolvedValue(Response.json({ detail: 'Skill 注册表尚未初始化' }, { status: 500 }))
    const chat = useChatStore()
    const skills = useSkillsStore()
    skills.response = {
      loaded_at: '',
      summary: { ready: 3, shadowed: 0, error: 0 },
      warnings: [],
      index: { mode: 'full', tokens: 1, budget: 8000, skill_count: 3 },
      skills: [],
    }

    await chat.send('/reload')

    expect(chat.messages[0]!.content).toBe('/reload 执行失败：Skill 注册表尚未初始化')
    expect(skills.summary.ready).toBe(3)
  })

  it('不认识的命令给出可用的命令', async () => {
    mockFetch()
    const chat = useChatStore()

    await chat.send('/clear')

    expect(chat.messages[0]!.content).toBe('没有命令 /clear。可用的命令：/reload')
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it('中途中断时，还没有结果的工具步骤标为已中断', async () => {
    const body = new ReadableStream<Uint8Array>({
      start(stream) {
        stream.enqueue(
          encoder.encode(
            sseText(
              ['turn_start', { turn_id: 't1', skill_count: 2, index_mode: 'full', index_tokens: 80 }],
              ['tool_call', { call_id: 'c1', tool: 'load_skill', arguments: { name: 'outline' } }],
              ['skill_loaded', { name: 'outline', via: 'load_skill', path: null, ok: true }],
              ['tool_call', { call_id: 'c2', tool: 'load_skill', arguments: { name: 'hook' } }],
            ),
          ),
        )
      },
    })
    mockFetch(new Response(body, { status: 200 }))
    const chat = useChatStore()

    const sending = chat.send('写个大纲')
    await vi.waitFor(() => expect(lastReply().steps).toHaveLength(2))
    expect(lastReply().steps![1]!.status).toBe('running')
    chat.stop()
    await sending

    expect(lastReply().steps!.map((step) => step.status)).toEqual(['done', 'abandoned'])
    // 已经拿到结果的 skill 仍然算这一轮加载过
    expect(lastReply().skills).toEqual([{ name: 'outline', via: 'load_skill', path: null, ok: true }])
  })

  it('被安全拦截时，没有结果的工具步骤标为已中断', async () => {
    mockFetch(
      sseResponse(
        ['tool_call', { call_id: 'c1', tool: 'load_skill', arguments: { name: 'hook' } }],
        ['error', { code: 'content_filtered', message: '内容触发安全审核，已被拦截' }],
      ),
    )
    await useChatStore().send('写个钩子')

    expect(lastReply().steps!.map((step) => step.status)).toEqual(['abandoned'])
    // 没有拿到结果的 skill 不算加载过
    expect(lastReply().skills ?? []).toEqual([])
  })

  it('只输入一个斜杠时不做任何事', async () => {
    mockFetch()
    const chat = useChatStore()

    await chat.send('/')

    expect(chat.messages).toHaveLength(0)
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it('以 / 开头但后面还有其它文字的输入，仍然作为对话发送', async () => {
    mockFetch(sseResponse(['delta', { content: '好的' }], DONE))
    const chat = useChatStore()

    await chat.send('/reload 并告诉我现在有哪些 skill')

    expect(chat.messages.map((m) => m.role)).toEqual(['user', 'assistant'])
    expect(JSON.parse(fetchMock.mock.calls[0]![1]!.body as string)).toEqual({
      messages: [{ role: 'user', content: '/reload 并告诉我现在有哪些 skill' }],
    })
  })

  it('系统提示不会作为历史发给后端', async () => {
    fetchMock.mockReset()
    fetchMock.mockResolvedValue(
      Response.json({
        loaded_at: '',
        summary: { ready: 1, shadowed: 0, error: 0 },
        warnings: [],
        index: { mode: 'full', tokens: 1, budget: 8000, skill_count: 1 },
        changes: { added: [], removed: [], updated: [] },
        skills: [],
      }),
    )
    const chat = useChatStore()
    await chat.send('/reload')
    fetchMock.mockResolvedValue(sseResponse(['delta', { content: '好' }], DONE))

    await chat.send('你好')

    expect(JSON.parse(fetchMock.mock.calls[1]![1]!.body as string)).toEqual({ messages: [{ role: 'user', content: '你好' }] })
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
