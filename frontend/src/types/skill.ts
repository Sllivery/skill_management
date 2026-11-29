/** 与后端 `app/schemas.py` 里的 SkillOut、SkillsResponse 对应 */
export type SkillLevel = 'company' | 'team' | 'personal'

export type SkillStatus = 'ready' | 'shadowed' | 'error'

export interface Skill {
  name: string
  /** 校验失败的 skill 没有可用的描述，为 null */
  description: string | null
  level: SkillLevel
  /** skill 目录的绝对路径 */
  source_dir: string
  status: SkillStatus
  /** 被哪个级别的同名 skill 覆盖 */
  overridden_by: SkillLevel | null
  /** 覆盖了哪些级别的同名 skill */
  overrides: SkillLevel[]
  /** skill 目录下其它文件的相对路径 */
  files: string[]
  error: string | null
  /** 以下两项在后端接入 token 统计之后才会返回 */
  index_tokens?: number
  body_tokens?: number
}

export interface SkillsSummary {
  ready: number
  shadowed: number
  error: number
}

export interface SkillsResponse {
  loaded_at: string
  summary: SkillsSummary
  /** 不影响加载的提醒，例如同一级别下有同名的 skill */
  warnings: string[]
  /** 按已加载、已覆盖、加载失败排列，各组内按名字排序 */
  skills: Skill[]
}

export const LEVEL_LABELS: Record<SkillLevel, string> = {
  company: '公司级',
  team: '团队级',
  personal: '个人级',
}

export const STATUS_LABELS: Record<SkillStatus, string> = {
  ready: '已加载',
  shadowed: '已被覆盖',
  error: '加载失败',
}

/** 同名的 skill 可能同时出现在"已加载"和"已覆盖"里，需要用更多信息区分 */
export function skillKey(skill: Skill): string {
  return `${skill.status}:${skill.level}:${skill.source_dir}`
}
