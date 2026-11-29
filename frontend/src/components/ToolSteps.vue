<script setup lang="ts">
import type { ToolStep } from '../types/chat'

defineProps<{ steps: ToolStep[] }>()

const TOOL_LABELS: Record<string, string> = {
  load_skill: '加载 skill',
  read_skill_file: '读取文件',
  search_skills: '搜索 skill',
}

/** 一次调用的简短说明，例如「short-drama-character」或「short-drama-character · templates/bio.md」 */
function targetOf(step: ToolStep): string {
  if (step.skill) return step.path ? `${step.skill} · ${step.path}` : step.skill
  const query = typeof step.arguments === 'object' && step.arguments !== null && 'query' in step.arguments
    ? String(step.arguments.query)
    : ''
  return query ? `「${query}」` : ''
}
</script>

<template>
  <ol class="steps">
    <li v-for="step in steps" :key="step.callId" class="steps__item" :class="`steps__item--${step.status}`">
      <span class="steps__icon" aria-hidden="true">
        <template v-if="step.status === 'running'">◌</template>
        <template v-else-if="step.status === 'done'">✓</template>
        <template v-else-if="step.status === 'failed'">×</template>
        <template v-else>–</template>
      </span>
      <span class="steps__text">
        {{ TOOL_LABELS[step.tool] ?? step.tool }}
        <template v-if="targetOf(step)">
          <code>{{ targetOf(step) }}</code>
        </template>
        <span v-if="step.status === 'running'" class="steps__state">执行中…</span>
        <span v-else-if="step.status === 'failed'" class="steps__state">失败</span>
        <span v-else-if="step.status === 'abandoned'" class="steps__state">已中断，没有结果</span>
      </span>
    </li>
  </ol>
</template>

<style scoped>
.steps {
  margin: 0;
  padding: 0;
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: 13px;
}

.steps__item {
  display: flex;
  align-items: baseline;
  gap: 8px;
  color: var(--muted);
}

.steps__item--failed {
  color: var(--danger);
}

.steps__icon {
  flex: none;
  width: 14px;
  text-align: center;
}

.steps__item--running .steps__icon {
  color: var(--primary);
  animation: steps-spin 1s linear infinite;
  display: inline-block;
}

.steps__item--done .steps__icon {
  color: var(--level-team);
}

.steps__text {
  word-break: break-all;
}

.steps__state {
  margin-left: 6px;
  font-size: 12px;
}

@keyframes steps-spin {
  to {
    transform: rotate(360deg);
  }
}

@media (prefers-reduced-motion: reduce) {
  .steps__item--running .steps__icon {
    animation: none;
  }
}
</style>
