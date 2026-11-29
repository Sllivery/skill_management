import { getJson, toApiError } from './client'
import type { SkillsResponse } from '../types/skill'

export function fetchSkills(signal?: AbortSignal): Promise<SkillsResponse> {
  return getJson<SkillsResponse>('/api/skills', signal)
}

/** 重新扫描所有来源目录，返回新的列表和相比上一次的变更 */
export async function reloadSkills(): Promise<SkillsResponse> {
  const response = await fetch('/api/skills/reload', { method: 'POST' })
  if (!response.ok) throw await toApiError(response)
  return (await response.json()) as SkillsResponse
}
