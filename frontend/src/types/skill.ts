/** 与后端 `app/schemas.py` 里的 SkillOut、SkillsResponse 对应 */
export type SkillLevel = 'company' | 'team' | 'personal'

export type SkillStatus = 'ready' | 'shadowed' | 'error'

/** skill 索引的注入模式：全量（名字 + 描述）、精简（只含名字）、检索（不注入） */
export type IndexMode = 'full' | 'compact' | 'retrieval'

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
  /** 在索引里自己那一行占用的估算 token，没有被注入索引时为 0 */
  index_tokens: number
  /** 正文占用的估算 token */
  body_tokens: number
}

export interface SkillsSummary {
  ready: number
  shadowed: number
  error: number
}

export interface SkillIndexInfo {
  mode: IndexMode
  /** 注入 prompt 的整段索引的估算 token 数 */
  tokens: number
  budget: number
  /** 索引里 skill 的个数，只算已加载的 */
  skill_count: number
}

/** 重新加载之后，相比上一次有哪些 skill 被新增、移除或修改 */
export interface SkillChanges {
  added: string[]
  removed: string[]
  updated: string[]
}

export interface SkillsResponse {
  loaded_at: string
  summary: SkillsSummary
  /** 不影响加载的提醒，例如同一级别下有同名的 skill */
  warnings: string[]
  index: SkillIndexInfo
  /** 按已加载、已覆盖、加载失败排列，各组内按名字排序 */
  skills: Skill[]
  /** 只有 POST /api/skills/reload 的响应里才有 */
  changes?: SkillChanges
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

export const INDEX_MODE_LABELS: Record<IndexMode, string> = {
  full: '全量索引',
  compact: '精简索引',
  retrieval: '未注入索引',
}

/** 同名的 skill 可能同时出现在"已加载"和"已覆盖"里，需要用更多信息区分 */
export function skillKey(skill: Skill): string {
  return `${skill.status}:${skill.level}:${skill.source_dir}`
}
