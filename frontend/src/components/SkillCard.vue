<script setup lang="ts">
import { computed } from 'vue'
import { LEVEL_LABELS, type Skill } from '../types/skill'

const props = defineProps<{
  skill: Skill
  /** 本次会话里 agent 读过它的正文或引用文件 */
  used?: boolean
}>()
// 把鼠标所在的卡片一并带出去，悬停浮层据此定位
const emit = defineEmits<{ hover: [element: HTMLElement]; leave: [] }>()

const levelLabel = computed(() => LEVEL_LABELS[props.skill.level])

/** 与同名 skill 之间的覆盖关系，没有重名时为空 */
const overrideNote = computed(() => {
  const { status, overridden_by, overrides } = props.skill
  if (status === 'shadowed' && overridden_by) return `被${LEVEL_LABELS[overridden_by]}覆盖`
  if (overrides.length > 0) return `覆盖了 ${overrides.length} 个同名 skill`
  return ''
})
</script>

<template>
  <li
    class="skill-card"
    :class="[
      `skill-card--${skill.status}`,
      `skill-card--${skill.level}`,
      { 'skill-card--used': used && skill.status === 'ready' },
    ]"
    @mouseenter="emit('hover', $event.currentTarget as HTMLElement)"
    @mouseleave="emit('leave')"
  >
    <div class="skill-card__head">
      <span class="skill-card__name" :title="skill.name">{{ skill.name }}</span>
      <span class="skill-card__level">{{ levelLabel }}</span>
    </div>
    <p v-if="skill.status === 'error'" class="skill-card__error" :title="skill.error ?? ''">
      {{ skill.error }}
    </p>
    <p v-else class="skill-card__desc">{{ skill.description }}</p>
    <div v-if="overrideNote || (used && skill.status === 'ready')" class="skill-card__notes">
      <span v-if="used && skill.status === 'ready'" class="skill-card__used">本次会话已读取</span>
      <span v-if="overrideNote" class="skill-card__note">{{ overrideNote }}</span>
    </div>
  </li>
</template>

<style scoped>
.skill-card {
  padding: 10px 12px;
  background: var(--panel);
  border: 1px solid var(--border);
  border-radius: 10px;
  transition:
    border-color 0.15s,
    box-shadow 0.15s;
}

.skill-card:hover {
  border-color: var(--primary);
  box-shadow: 0 2px 10px rgb(0 0 0 / 0.08);
}

.skill-card--shadowed {
  opacity: 0.62;
}

.skill-card--error {
  border-color: var(--danger);
}

.skill-card__head {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  justify-content: space-between;
  gap: 2px 8px;
}

.skill-card__name {
  min-width: 0;
  font-size: 13px;
  font-weight: 600;
  overflow-wrap: anywhere;
}

.skill-card__level {
  flex: none;
  margin-top: 1px;
  padding: 0 7px;
  border-radius: 999px;
  font-size: 11px;
  line-height: 18px;
  color: var(--level-color);
  background: var(--level-bg);
}

.skill-card--company {
  --level-color: var(--level-company);
  --level-bg: var(--level-company-bg);
}

.skill-card--team {
  --level-color: var(--level-team);
  --level-bg: var(--level-team-bg);
}

.skill-card--personal {
  --level-color: var(--level-personal);
  --level-bg: var(--level-personal-bg);
}

.skill-card__desc,
.skill-card__error {
  display: -webkit-box;
  margin: 6px 0 0;
  font-size: 13px;
  line-height: 1.5;
  overflow: hidden;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 3;
}

.skill-card__desc {
  color: var(--muted);
}

/* 本次会话里被读取过：左侧一条高亮边 */
.skill-card--used {
  border-left: 3px solid var(--primary);
  padding-left: 10px;
}

.skill-card__notes {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 6px;
  font-size: 12px;
  color: var(--muted);
}

.skill-card__used {
  color: var(--primary);
}

.skill-card__error {
  color: var(--danger);
}

.skill-card__note {
  color: var(--muted);
}
</style>
