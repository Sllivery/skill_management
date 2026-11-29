import { describe, expect, it, vi } from 'vitest'
import { COMMANDS, COMMAND_HINT, isBareCommand, parseCommand, unknownCommandHint } from './commands'
import type { SkillsResponse } from '../types/skill'

function reloaded(overrides: { added?: string[]; removed?: string[]; updated?: string[] } = {}): SkillsResponse {
  return {
    loaded_at: '',
    summary: { ready: 8, shadowed: 1, error: 1 },
    warnings: [],
    index: { mode: 'full', tokens: 337, budget: 8000, skill_count: 8 },
    skills: [],
    changes: { added: [], removed: [], updated: [], ...overrides },
  }
}

describe('commands', () => {
  it('只有整条输入恰好是"/命令名"时才算命令', () => {
    expect(isBareCommand('/reload')).toBe(true)
    expect(isBareCommand('  /RELOAD  ')).toBe(true)
    expect(isBareCommand('/clear')).toBe(true)
    // 以 / 开头但后面还有别的话，是在跟模型说话
    expect(isBareCommand('/reload 并解释一下')).toBe(false)
    // 斜杠后面是空格、再跟着别的话
    expect(isBareCommand('/ 帮我写个大纲')).toBe(false)
    expect(isBareCommand('请执行 /reload')).toBe(false)
    expect(isBareCommand('/')).toBe(false)
  })

  it('只匹配已注册的命令', () => {
    expect(parseCommand('/reload')?.command.name).toBe('reload')
    expect(parseCommand('  /RELOAD  ')?.command.name).toBe('reload')
    expect(parseCommand('/clear')).toBeNull()
    expect(parseCommand('/reload 并解释一下')).toBeNull()
    expect(parseCommand('你好')).toBeNull()
  })

  it('没匹配到时提示可用的命令', () => {
    expect(unknownCommandHint('/clear')).toBe('没有命令 /clear。可用的命令：/reload')
    expect(COMMAND_HINT).toBe('/reload 重新扫描 skill 目录')
  })

  it('reload 汇总重新加载的结果', async () => {
    const reloadSkills = vi.fn().mockResolvedValue(reloaded({ added: ['a', 'b'], removed: ['c'], updated: ['d'] }))

    const text = await COMMANDS[0]!.run({ reloadSkills })

    expect(text).toBe('已重新加载 skill：成功 8 · 已覆盖 1 · 失败 1（新增 2 / 移除 1 / 修改 1）')
    expect(reloadSkills).toHaveBeenCalledTimes(1)
  })

  it('没有任何变化时如实说明', async () => {
    const text = await COMMANDS[0]!.run({ reloadSkills: vi.fn().mockResolvedValue(reloaded()) })

    expect(text).toBe('已重新加载 skill：成功 8 · 已覆盖 1 · 失败 1（没有变化）')
  })

  it('只报告发生变化的那几类', async () => {
    const text = await COMMANDS[0]!.run({ reloadSkills: vi.fn().mockResolvedValue(reloaded({ updated: ['d'] })) })

    expect(text).toBe('已重新加载 skill：成功 8 · 已覆盖 1 · 失败 1（修改 1）')
  })

  it('执行出错时把异常抛给调用方', async () => {
    const failing = vi.fn().mockRejectedValue(new Error('后端不可用'))

    await expect(COMMANDS[0]!.run({ reloadSkills: failing })).rejects.toThrow('后端不可用')
  })

  it('每个命令都有名字、说明和处理函数，名字不重复', () => {
    const names = COMMANDS.map((command) => command.name)
    for (const command of COMMANDS) {
      expect(command.name).toMatch(/^[a-z][a-z-]*$/)
      expect(command.description).not.toBe('')
      expect(typeof command.run).toBe('function')
    }
    expect(new Set(names).size).toBe(names.length)
  })
})
