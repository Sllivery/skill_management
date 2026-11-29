/**
 * 输入框里的斜杠命令。输入以 / 开头时先在这里匹配，匹配到就不作为对话发送。
 * 新增命令只需往 COMMANDS 里加一项。
 */
import type { SkillChanges, SkillsResponse } from '../types/skill'

export interface CommandContext {
  /** 重新扫描 skill 目录 */
  reloadSkills: () => Promise<SkillsResponse>
}

export interface Command {
  /** 不带斜杠的名字，例如 reload */
  name: string
  /** 一句话说明，显示在输入框的提示里 */
  description: string
  /** 执行命令，返回显示在对话区里的一段文字 */
  run: (context: CommandContext) => Promise<string>
}

function countChanges(changes: SkillChanges): string {
  const parts = [
    changes.added.length && `新增 ${changes.added.length}`,
    changes.removed.length && `移除 ${changes.removed.length}`,
    changes.updated.length && `修改 ${changes.updated.length}`,
  ].filter(Boolean)
  return parts.length ? `（${parts.join(' / ')}）` : '（没有变化）'
}

export const COMMANDS: Command[] = [
  {
    name: 'reload',
    description: '重新扫描 skill 目录',
    async run({ reloadSkills }) {
      const result = await reloadSkills()
      const { ready, shadowed, error } = result.summary
      return `已重新加载 skill：成功 ${ready} · 已覆盖 ${shadowed} · 失败 ${error}${countChanges(result.changes ?? { added: [], removed: [], updated: [] })}`
    },
  },
]

const COMMAND_NAMES = COMMANDS.map((command) => command.name)

export interface ParsedCommand {
  command: Command
}

/**
 * 整条输入是不是一个"/命令名"。
 * "/reload 并解释一下"这样的输入是在跟模型说话，只是话里恰好有个斜杠，不算命令；
 * 只有一个斜杠、还没有命令名时也不算。
 */
export function isBareCommand(text: string): boolean {
  const trimmed = text.trim()
  return /^\/\S+$/.test(trimmed)
}

/** 匹配输入框里的命令。不是"/命令名"的形式，或者命令不存在时返回 null */
export function parseCommand(text: string): ParsedCommand | null {
  const match = /^\/(\S+)\s*$/.exec(text.trim())
  if (!match) return null
  const command = COMMANDS.find((item) => item.name === match[1]!.toLowerCase())
  return command ? { command } : null
}

/** 输入是"/xxx"但不是已知命令时，给出的提示 */
export function unknownCommandHint(text: string): string {
  return `没有命令 ${text.trim()}。可用的命令：${COMMAND_NAMES.map((name) => `/${name}`).join('、')}`
}

export const COMMAND_HINT = COMMANDS.map((command) => `/${command.name} ${command.description}`).join('；')
