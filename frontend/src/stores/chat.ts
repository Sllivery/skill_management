import { defineStore } from 'pinia'
import { computed, reactive, ref } from 'vue'
import { describeError } from '../api/client'
import { fetchHealth, streamChat } from '../api/chat'
import { isBareCommand, parseCommand, unknownCommandHint } from '../commands/commands'
import { useSkillsStore } from './skills'
import type { ChatEvent, ChatMessage, ChatMessageDto, HealthInfo, LoadedSkill, ToolStep } from '../types/chat'

let nextId = 1

function applyEvent(reply: ChatMessage, event: ChatEvent): void {
  switch (event.type) {
    case 'turn_start':
      reply.skillCount = event.data.skill_count
      reply.indexTokens = event.data.index_tokens
      break
    case 'reasoning':
      reply.reasoning = (reply.reasoning ?? '') + event.data.content
      break
    case 'delta':
      reply.content += event.data.content
      break
    case 'tool_call': {
      const args = event.data.arguments
      reply.steps ??= []
      reply.steps.push(
        reactive<ToolStep>({
          callId: event.data.call_id,
          tool: event.data.tool,
          arguments: args,
          // load_skill 和 read_skill_file 的参数里有目标 skill；search_skills 不针对单个 skill
          skill: isRecord(args) && typeof args.name === 'string' ? args.name : null,
          status: 'running',
        }),
      )
      break
    }
    case 'skill_loaded': {
      // 后端按顺序报告每次工具调用的结果，对应最早一个还在执行中的那一步
      const step = reply.steps?.find((item) => item.status === 'running')
      if (step) {
        step.status = event.data.ok ? 'done' : 'failed'
        step.path = event.data.path
      }
      break
    }
    case 'usage':
      reply.usage = {
        promptTokens: event.data.prompt_tokens,
        completionTokens: event.data.completion_tokens,
        totalTokens: event.data.total_tokens,
      }
      break
    case 'turn_end':
      reply.finishReason = event.data.finish_reason
      reply.skills = event.data.skills
      reply.toolRounds = event.data.tool_rounds
      settlePendingSteps(reply.steps)
      break
    default:
      // error 由调用方处理，不会走到这里
      break
  }
}

/**
 * 一轮正常结束时，把还没有结果的工具步骤收尾。
 * search_skills 不针对单个 skill，后端不会为它发 skill_loaded，但这一轮已经结束，说明它执行过了。
 */
function settlePendingSteps(steps: ToolStep[] | undefined): void {
  for (const step of steps ?? []) {
    if (step.status === 'running') step.status = 'done'
  }
}

/** 一轮被中断时，还在执行中的步骤不会再有结果了 */
function abandonPendingSteps(steps: ToolStep[] | undefined): void {
  for (const step of steps ?? []) {
    if (step.status === 'running') step.status = 'abandoned'
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

export const useChatStore = defineStore('chat', () => {
  const messages = ref<ChatMessage[]>([])
  const streaming = ref(false)
  const health = ref<HealthInfo | null>(null)
  const healthError = ref('')
  let controller: AbortController | null = null

  const model = computed(() => health.value?.model ?? '')
  const apiKeyMissing = computed(() => health.value?.api_key_configured === false)

  /** 本次会话里正文或引用文件被读取过的 skill 名字，侧边栏据此高亮 */
  const loadedSkillNames = computed(
    () => new Set(messages.value.flatMap((message) => (message.skills ?? []).map((skill) => skill.name))),
  )

  async function loadHealth(): Promise<void> {
    healthError.value = ''
    try {
      health.value = await fetchHealth()
    } catch (error) {
      healthError.value = describeError(error)
    }
  }

  /** 在对话区里追加一条系统提示。它只在界面上显示，不会发给后端 */
  function notice(content: string): void {
    messages.value.push(reactive<ChatMessage>({ id: String(nextId++), role: 'system', content }))
  }

  /**
   * 执行输入框里的斜杠命令，结果作为系统提示显示。
   * 只有整条输入恰好是"/命令名"时才算命令；"/ 开头但后面还带着别的话"是在跟模型说话，照常发送。
   * 返回 true 表示这条输入已经被当作命令处理，不再作为对话发送。
   */
  async function runCommand(text: string): Promise<boolean> {
    const parsed = parseCommand(text)
    if (parsed) {
      if (streaming.value) {
        notice('回复还在生成，等它结束或者先点"停止"再执行命令。')
        return true
      }
      try {
        notice(await parsed.command.run({ reloadSkills: () => useSkillsStore().reload() }))
      } catch (error) {
        notice(`/${parsed.command.name} 执行失败：${describeError(error)}`)
      }
      return true
    }
    // 看起来是想用命令但名字写错了，给出提示，而不是把 "/xx" 发给模型
    if (isBareCommand(text)) {
      notice(unknownCommandHint(text))
      return true
    }
    return false
  }

  async function send(text: string): Promise<void> {
    const content = text.trim()
    if (!content || streaming.value) return
    // 只敲了一个斜杠、命令名还没打完：既不执行命令，也不拿去问模型
    if (content === '/') return

    if (await runCommand(content)) return

    messages.value.push(reactive<ChatMessage>({ id: String(nextId++), role: 'user', content }))

    // 必须在放入空的回复占位之前构造：后端要求最后一条是本轮的用户输入。
    // 没有内容的消息（例如出错的那一轮）不算对话，不发送；系统提示也不发送
    const history: ChatMessageDto[] = messages.value.flatMap((message) =>
      message.role === 'system' || !message.content
        ? []
        : [{ role: message.role, content: message.content }],
    )

    const reply = reactive<ChatMessage>({
      id: String(nextId++),
      role: 'assistant',
      content: '',
      streaming: true,
    })
    messages.value.push(reply)

    controller = new AbortController()
    const { signal } = controller
    streaming.value = true
    let completed = false
    let stoppedByUser = false
    try {
      for await (const event of streamChat(history, signal)) {
        if (event.type === 'error') {
          reply.error = event.data.message
          break
        }
        if (event.type === 'turn_end') completed = true
        applyEvent(reply, event)
      }
    } catch (error) {
      if (!signal.aborted) reply.error = describeError(error)
    } finally {
      // 必须在主动断开之前读取，否则每一轮都会被当成"用户停止"
      stoppedByUser = signal.aborted
      // 提前退出时断开与后端的连接
      controller.abort()
      controller = null
      streaming.value = false
      reply.streaming = false
    }

    // 提前中断时后端不会发 turn_end，用已经收到的 skill_loaded 事件补上这一轮加载的 skill
    if (!completed) {
      reply.skills ??= skillsFromSteps(reply.steps ?? [])
      abandonPendingSteps(reply.steps)
    }

    if (stoppedByUser) reply.stopped = true
    else if (!completed && !reply.error) reply.error = '连接中断，回复可能不完整'
  }

  function stop(): void {
    controller?.abort()
  }

  function reset(): void {
    stop()
    messages.value = []
  }

  return {
    messages,
    streaming,
    health,
    healthError,
    model,
    apiKeyMissing,
    loadedSkillNames,
    loadHealth,
    notice,
    runCommand,
    send,
    stop,
    reset,
  }
})

/** 从工具调用的记录里还原加载过的 skill，用于后端没来得及发 turn_end 的情况 */
function skillsFromSteps(steps: ToolStep[]): LoadedSkill[] {
  return steps.flatMap((step) =>
    step.skill && step.status !== 'running'
      ? [{ name: step.skill, via: step.tool === 'read_skill_file' ? 'read_skill_file' : 'load_skill', path: step.path ?? null, ok: step.status === 'done' }]
      : [],
  )
}
