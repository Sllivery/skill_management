export class ApiError extends Error {
  readonly status: number

  constructor(status: number, detail: string) {
    super(detail)
    this.name = 'ApiError'
    this.status = status
  }
}

/** 后端处理请求出错时返回 {"detail": "…"}；请求体校验失败（422）时 detail 是数组 */
export async function toApiError(response: Response): Promise<ApiError> {
  let detail = `请求失败（HTTP ${response.status}）`
  try {
    const body: unknown = await response.json()
    if (typeof body === 'object' && body !== null && 'detail' in body) {
      const raw: unknown = body.detail
      if (typeof raw === 'string') detail = raw
      else if (Array.isArray(raw) && typeof raw[0]?.msg === 'string') detail = raw[0].msg
    }
  } catch {
    // 响应体不是 JSON，沿用默认说明
  }
  return new ApiError(response.status, detail)
}

export async function getJson<T>(url: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch(url, { signal })
  if (!response.ok) throw await toApiError(response)
  return (await response.json()) as T
}

/** 把异常转成给用户看的说明 */
export function describeError(error: unknown): string {
  if (error instanceof ApiError) return error.message
  // fetch 在断网、跨域失败等情况下抛出 TypeError
  if (error instanceof TypeError) return '无法连接后端服务，请确认后端已经启动'
  return error instanceof Error ? error.message : '发生未知错误'
}
