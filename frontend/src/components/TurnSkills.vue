<script setup lang="ts">
import type { LoadedSkill } from '../types/chat'

defineProps<{ skills: LoadedSkill[] }>()

/** 同一个 skill 的正文和引用文件分行显示 */
function labelOf(skill: LoadedSkill): string {
  if (skill.via === 'read_skill_file') return `${skill.name} · ${skill.path ?? ''}`
  return skill.name
}
</script>

<template>
  <div class="loaded">
    <span class="loaded__label">本轮加载的 skill</span>
    <span
      v-for="skill in skills"
      :key="`${skill.via}:${skill.name}:${skill.path ?? ''}`"
      class="loaded__chip"
      :class="{ 'loaded__chip--failed': !skill.ok }"
      :title="skill.ok ? '' : '这个 skill 没有加载成功'"
    >
      {{ labelOf(skill) }}
      <template v-if="!skill.ok">（失败）</template>
    </span>
    <span v-if="skills.length === 0" class="loaded__none">没有加载 skill 正文</span>
  </div>
</template>

<style scoped>
.loaded {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  font-size: 12px;
}

.loaded__label {
  color: var(--muted);
}

.loaded__chip {
  padding: 1px 8px;
  border-radius: 999px;
  color: var(--primary);
  background: var(--primary-soft);
  word-break: break-all;
}

.loaded__chip--failed {
  color: var(--danger);
  background: var(--danger-soft);
}

.loaded__none {
  color: var(--muted);
}
</style>
