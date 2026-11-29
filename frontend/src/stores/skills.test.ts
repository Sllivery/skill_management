import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { useSkillsStore } from './skills'
import type { Skill, SkillIndexInfo, SkillsResponse } from '../types/skill'

function skill(partial: Partial<Skill>): Skill {
  return {
    name: 'demo',
    description: '示例描述',
    level: 'team',
    source_dir: `/skills/team/demo`,
    status: 'ready',
    overridden_by: null,
    overrides: [],
    files: [],
    error: null,
    index_tokens: 20,
    body_tokens: 300,
    ...partial,
  }
}

function responseOf(
  skills: Skill[],
  warnings: string[] = [],
  index: Partial<SkillIndexInfo> = {},
): SkillsResponse {
  const count = (status: Skill['status']) => skills.filter((item) => item.status === status).length
  return {
    loaded_at: '2026-11-29T12:00:00',
    summary: { ready: count('ready'), shadowed: count('shadowed'), error: count('error') },
    warnings,
    index: { mode: 'full', tokens: 100, budget: 8000, skill_count: count('ready'), ...index },
    skills,
  }
}

const SAMPLE: Skill[] = [
  skill({ name: 'review', level: 'company', overrides: ['team'] }),
  skill({ name: 'outline', level: 'team', description: '规划短剧的分集大纲时使用' }),
  skill({ name: 'title', level: 'personal', description: '起剧名时使用' }),
  skill({ name: 'review', level: 'team', status: 'shadowed', overridden_by: 'company' }),
  skill({ name: 'broken', level: 'personal', status: 'error', description: null, error: '缺少 description' }),
]

const fetchMock = vi.fn<(input: string | URL | Request, init?: RequestInit) => Promise<Response>>()

function mockResponse(body: SkillsResponse, status = 200) {
  fetchMock.mockReset()
  fetchMock.mockImplementation(() => Promise.resolve(Response.json(body, { status })))
}

describe('skills store', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.stubGlobal('fetch', fetchMock)
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('从 /api/skills 加载列表，并统计三种状态的数量', async () => {
    mockResponse(responseOf(SAMPLE, ['同一级别下存在同名的 skill']))
    const store = useSkillsStore()

    await store.load()

    expect(fetchMock.mock.calls[0]?.[0]).toBe('/api/skills')
    expect(store.summary).toEqual({ ready: 3, shadowed: 1, error: 1 })
    expect(store.total).toBe(5)
    expect(store.warnings).toEqual(['同一级别下存在同名的 skill'])
    expect(store.loading).toBe(false)
    expect(store.error).toBe('')
  })

  it('按已加载、已覆盖、加载失败的固定顺序分组', () => {
    mockResponse(responseOf(SAMPLE))
    const store = useSkillsStore()
    store.response = responseOf(SAMPLE)

    expect(store.groups.map((group) => [group.label, group.skills.map((item) => `${item.level}/${item.name}`)])).toEqual([
      ['已加载', ['company/review', 'team/outline', 'personal/title']],
      ['已覆盖', ['team/review']],
      ['加载失败', ['personal/broken']],
    ])
  })

  it('搜索同时匹配名称和描述，不区分大小写', () => {
    const store = useSkillsStore()
    store.response = responseOf(SAMPLE)

    store.query = 'REVIEW'
    expect(store.visible.map((item) => `${item.status}/${item.name}`)).toEqual(['ready/review', 'shadowed/review'])

    store.query = '大纲'
    expect(store.visible.map((item) => item.name)).toEqual(['outline'])

    store.query = '   '
    expect(store.visible).toHaveLength(5)
  })

  it('搜索后各分组只保留匹配的 skill', () => {
    const store = useSkillsStore()
    store.response = responseOf(SAMPLE)

    store.query = 'review'

    expect(store.groups.map((group) => group.skills.length)).toEqual([1, 1, 0])
    expect(store.summary).toEqual({ ready: 3, shadowed: 1, error: 1 })
  })

  it('没有加载到数据时是空列表', () => {
    const store = useSkillsStore()

    expect(store.total).toBe(0)
    expect(store.groups.map((group) => group.skills)).toEqual([[], [], []])
  })

  it('后端不可用时记录原因', async () => {
    fetchMock.mockReset()
    fetchMock.mockImplementation(() => Promise.reject(new TypeError('Failed to fetch')))
    const store = useSkillsStore()

    await store.load()

    expect(store.error).toBe('无法连接后端服务，请确认后端已经启动')
    expect(store.response).toBeNull()
    expect(store.loading).toBe(false)
  })

  it('后端返回错误时使用后端给出的说明', async () => {
    fetchMock.mockReset()
    fetchMock.mockImplementation(() => Promise.resolve(Response.json({ detail: 'Skill 注册表尚未初始化' }, { status: 500 })))
    const store = useSkillsStore()

    await store.load()

    expect(store.error).toBe('Skill 注册表尚未初始化')
  })

  it('索引占用说明随注入模式变化', () => {
    const store = useSkillsStore()

    store.response = responseOf(SAMPLE)
    expect(store.indexSummary).toBe('全量索引 · 3 个 skill · 约 100 / 8000 tokens')
    expect(store.indexUsage).toBeCloseTo(100 / 8000)

    store.response = responseOf(SAMPLE, [], { mode: 'compact', tokens: 4000 })
    expect(store.indexSummary).toBe('精简索引 · 3 个 skill（只含名字） · 约 4000 / 8000 tokens')

    store.response = responseOf(SAMPLE, [], { mode: 'retrieval', tokens: 0 })
    expect(store.indexSummary).toBe('未注入索引 · 3 个 skill · 连名字都超出了 8000 tokens 的预算')
    expect(store.indexUsage).toBe(0)
  })

  it('索引占用不会超过预算', () => {
    const store = useSkillsStore()
    store.response = responseOf(SAMPLE, [], { tokens: 9000 })

    expect(store.indexUsage).toBe(1)
  })

  it('还没有数据时没有索引说明', () => {
    const store = useSkillsStore()

    expect(store.index).toBeNull()
    expect(store.indexSummary).toBe('')
    expect(store.indexUsage).toBe(0)
  })

  it('刷新失败时保留上一次的列表', async () => {
    mockResponse(responseOf(SAMPLE))
    const store = useSkillsStore()
    await store.load()
    expect(store.total).toBe(5)

    fetchMock.mockImplementation(() => Promise.reject(new TypeError('Failed to fetch')))
    await store.load()

    expect(store.error).toBe('无法连接后端服务，请确认后端已经启动')
    expect(store.total).toBe(5)
  })
})
