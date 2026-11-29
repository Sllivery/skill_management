/** 与后端 `app/schemas.py` 对应 */
export type Role = 'user' | 'assistant'

export interface ChatMessageDto {
  role: Role
  content: string
}

/** 后端 SSE 事件，与 `docs/DESIGN.md` 第 6 节对应 */
export type ChatEvent =
  | { type: 'turn_start'; data: { turn_id: string } }
  | { type: 'reasoning'; data: { content: string } }
  | { type: 'delta'; data: { content: string } }
  | {
      type: 'usage'
      data: { prompt_tokens: number; completion_tokens: number; total_tokens: number }
    }
  | { type: 'turn_end'; data: { finish_reason: string | null } }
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
