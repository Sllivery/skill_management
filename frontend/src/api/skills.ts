import { getJson } from './client'
import type { SkillsResponse } from '../types/skill'

export function fetchSkills(signal?: AbortSignal): Promise<SkillsResponse> {
  return getJson<SkillsResponse>('/api/skills', signal)
}
