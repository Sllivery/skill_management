import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { describeError } from '../api/client'
import { fetchSkills, reloadSkills } from '../api/skills'
import { INDEX_MODE_LABELS, type Skill, type SkillStatus, type SkillIndexInfo, type SkillsResponse } from '../types/skill'

export interface SkillGroup {
  status: SkillStatus
  label: string
  skills: Skill[]
}

/** 三个分组及其固定顺序 */
const GROUPS: ReadonlyArray<{ status: SkillStatus; label: string }> = [
  { status: 'ready', label: '已加载' },
  { status: 'shadowed', label: '已覆盖' },
  { status: 'error', label: '加载失败' },
]

function matches(skill: Skill, keyword: string): boolean {
  return (
    skill.name.toLowerCase().includes(keyword) ||
    (skill.description ?? '').toLowerCase().includes(keyword)
  )
}

export const useSkillsStore = defineStore('skills', () => {
  const response = ref<SkillsResponse | null>(null)
  const loading = ref(false)
  const error = ref('')
  const query = ref('')

  const skills = computed(() => response.value?.skills ?? [])
  const summary = computed(() => response.value?.summary ?? { ready: 0, shadowed: 0, error: 0 })
  const warnings = computed(() => response.value?.warnings ?? [])
  const total = computed(() => skills.value.length)
  const index = computed<SkillIndexInfo | null>(() => response.value?.index ?? null)

  /** 按搜索词过滤后的 skill；搜索词匹配名称或描述，不区分大小写 */
  const visible = computed(() => {
    const keyword = query.value.trim().toLowerCase()
    return keyword ? skills.value.filter((skill) => matches(skill, keyword)) : skills.value
  })

  const groups = computed<SkillGroup[]>(() =>
    GROUPS.map((group) => ({
      ...group,
      skills: visible.value.filter((skill) => skill.status === group.status),
    })),
  )

  async function load(): Promise<void> {
    loading.value = true
    error.value = ''
    try {
      response.value = await fetchSkills()
    } catch (cause) {
      // 刷新失败时保留上一次的列表，只在界面上提示
      error.value = describeError(cause)
    } finally {
      loading.value = false
    }
  }

  /** 重新加载中 */
  const reloading = ref(false)

  async function reload(): Promise<SkillsResponse> {
    reloading.value = true
    error.value = ''
    try {
      // 重新扫描失败时抛出异常，由调用方决定怎么提示；上一次的列表保留
      const result = await reloadSkills()
      response.value = result
      return result
    } catch (cause) {
      error.value = describeError(cause)
      throw cause
    } finally {
      reloading.value = false
    }
  }

  /** 侧边栏顶部显示的索引占用说明 */
  const indexSummary = computed(() => {
    const info = index.value
    if (!info) return ''
    const head = `${INDEX_MODE_LABELS[info.mode]} · ${info.skill_count} 个 skill`
    if (info.mode === 'retrieval') return `${head} · 连名字都超出了 ${info.budget} tokens 的预算`
    const detail = info.mode === 'compact' ? '（只含名字）' : ''
    return `${head}${detail} · 约 ${info.tokens} / ${info.budget} tokens`
  })

  /** 索引占用的预算比例，0 到 1 */
  const indexUsage = computed(() => {
    const info = index.value
    return info && info.budget > 0 ? Math.min(info.tokens / info.budget, 1) : 0
  })

  return {
    response,
    loading,
    reloading,
    error,
    query,
    skills,
    summary,
    warnings,
    total,
    index,
    indexSummary,
    indexUsage,
    visible,
    groups,
    load,
    reload,
  }
})
