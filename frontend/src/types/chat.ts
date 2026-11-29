/** 与后端 `app/schemas.py` 对应 */
import type { IndexMode } from './skill'

export type Role = 'user' | 'assistant'

export interface ChatMessageDto {
  role: Role
  content: string
}

/** 模型发起的一次工具调用的进度 */
export interface ToolStep {
  callId: string
  tool: string
  /** 模型给出的参数；解析不了时是原始字符串 */
  arguments: unknown
  /** 这次调用针对的 skill；search_skills 不针对单个 skill，为 null */
  skill: string | null
  /**
   * 工具是否执行完，以及是否成功。abandoned 表示这一轮在结果返回之前就中断了，
   * 这一步不会再有结果
   */
  status: 'running' | 'done' | 'failed' | 'abandoned'
  path?: string | null
}

/** 这一轮对话里被读取过的 skill */
export interface LoadedSkill {
  name: string
  /** 通过哪个工具读取的：load_skill 读取正文，read_skill_file 读取引用的文件 */
  via: 'load_skill' | 'read_skill_file'
  /** read_skill_file 读取的文件路径 */
  path: string | null
  ok: boolean
}

/** 后端 SSE 事件，与 `docs/DESIGN.md` 第 6 节对应 */
export type ChatEvent =
  | {
      type: 'turn_start'
      /** 这一轮注入 prompt 的 skill 索引的信息 */
      data: { turn_id: string; skill_count: number; index_mode: IndexMode; index_tokens: number }
    }
  | { type: 'reasoning'; data: { content: string } }
  | { type: 'delta'; data: { content: string } }
  | { type: 'tool_call'; data: { call_id: string; tool: string; arguments: unknown } }
  | {
      type: 'skill_loaded'
      data: { name: string; via: 'load_skill' | 'read_skill_file'; path: string | null; ok: boolean }
    }
  | {
      type: 'usage'
      data: { prompt_tokens: number; completion_tokens: number; total_tokens: number }
    }
  | { type: 'turn_end'; data: { finish_reason: string | null; skills: LoadedSkill[]; tool_rounds: number } }
  | { type: 'error'; data: { code: string; message: string } }

export interface Usage {
  promptTokens: number
  completionTokens: number
  totalTokens: number
}

/** 界面上显示的一条消息 */
export interface ChatMessage {
  id: string
  /** system 表示界面上的提示，不会发给后端 */
  role: Role | 'system'
  content: string
  reasoning?: string
  usage?: Usage
  finishReason?: string | null
  /** 这一轮注入 prompt 的 skill 个数和索引的估算 token 数 */
  skillCount?: number
  indexTokens?: number
  /** 这一轮的工具调用，按发起的顺序 */
  steps?: ToolStep[]
  /** 这一轮读取过的 skill。后端在 turn_end 里给出的权威列表 */
  skills?: LoadedSkill[]
  /** 工具调用的轮数 */
  toolRounds?: number
  /** 回复出错时的说明 */
  error?: string
  /** 用户主动停止了生成 */
  stopped?: boolean
  /** 正在接收回复 */
  streaming?: boolean
}

/** GET /api/health */
export interface HealthInfo {
  status: string
  model: string
  api_key_configured: boolean
}
