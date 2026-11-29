<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { LEVEL_LABELS, STATUS_LABELS, type Skill } from '../types/skill'

const props = defineProps<{
  skill: Skill | null
  /** 鼠标所在卡片的视口坐标，浮层显示在它的右侧 */
  anchor: DOMRect | null
}>()

const el = ref<HTMLElement | null>(null)
// 实测高度后算出的 top。第一次渲染时还没有，先用卡片自身的位置，避免闪到窗口顶部
const measuredTop = ref<number | null>(null)

watch(
  () => props.skill,
  async (skill) => {
    measuredTop.value = null
    if (!skill || !props.anchor) return
    await nextTick()
    const height = el.value?.offsetHeight ?? 0
    // 贴近窗口底部时上移，保证整个浮层都在窗口内
    measuredTop.value = Math.min(Math.max(props.anchor.top, 8), window.innerHeight - height - 8)
  },
  { flush: 'post' },
)

const style = computed(() =>
  props.anchor
    ? { left: `${props.anchor.right + 12}px`, top: `${measuredTop.value ?? props.anchor.top}px` }
    : undefined,
)

const overrideText = computed(() => {
  const skill = props.skill
  if (!skill) return ''
  if (skill.status === 'shadowed' && skill.overridden_by) {
    return `是，被${LEVEL_LABELS[skill.overridden_by]}的同名 skill 覆盖`
  }
  if (skill.overrides.length > 0) {
    const levels = skill.overrides.map((level) => LEVEL_LABELS[level]).join('、')
    return `否，覆盖了${levels}的同名 skill`
  }
  return '否'
})

const tokenText = computed(() => {
  const skill = props.skill
  if (!skill) return ''
  if (skill.status === 'error') return '—'
  const body = `正文 ${skill.body_tokens} tokens`
  // 被覆盖的 skill 不会被注入 prompt，只有正文占用
  return skill.status === 'shadowed' ? `未注入 · ${body}` : `索引 ${skill.index_tokens} · ${body}`
})

const statusText = computed(() => {
  const skill = props.skill
  if (!skill) return ''
  if (skill.status === 'error') return skill.error ?? STATUS_LABELS.error
  if (skill.status === 'shadowed') return '已被覆盖，不加载'
  return '已加载'
})
</script>

<template>
  <Teleport to="body">
    <div v-if="skill" ref="el" class="skill-tip" :style="style" role="tooltip">
      <div class="skill-tip__head">
        <span class="skill-tip__name">{{ skill.name }}</span>
        <span class="skill-tip__status" :class="`skill-tip__status--${skill.status}`">
          {{ STATUS_LABELS[skill.status] }}
        </span>
      </div>
      <dl class="skill-tip__rows">
        <dt>来源目录</dt>
        <dd><code>{{ skill.source_dir }}</code></dd>
        <dt>级别</dt>
        <dd>{{ LEVEL_LABELS[skill.level] }}</dd>
        <dt>是否被覆盖</dt>
        <dd>{{ overrideText }}</dd>
        <dt>token 占用</dt>
        <dd>{{ tokenText }}</dd>
        <dt>加载状态</dt>
        <dd>{{ statusText }}</dd>
        <template v-if="skill.files.length > 0">
          <dt>引用文件</dt>
          <dd>
            <ul class="skill-tip__files">
              <li v-for="file in skill.files" :key="file"><code>{{ file }}</code></li>
            </ul>
          </dd>
        </template>
      </dl>
    </div>
  </Teleport>
</template>

<style scoped>
.skill-tip {
  position: fixed;
  z-index: 1000;
  width: min(400px, calc(100vw - 24px));
  padding: 12px 14px;
  font-size: 13px;
  background: var(--panel);
  border: 1px solid var(--border);
  border-radius: 10px;
  box-shadow: 0 8px 28px rgb(0 0 0 / 0.16);
  /* 浮层只用来展示信息，不响应鼠标，避免它在卡片和浮层之间闪烁 */
  pointer-events: none;
}

.skill-tip__head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 8px;
}

.skill-tip__name {
  font-weight: 600;
  word-break: break-all;
}

.skill-tip__status {
  flex: none;
  padding: 0 8px;
  border-radius: 999px;
  font-size: 12px;
  line-height: 20px;
  color: var(--muted);
  background: var(--code-bg);
}

.skill-tip__status--ready {
  color: var(--level-team);
  background: var(--level-team-bg);
}

.skill-tip__status--shadowed {
  color: var(--muted);
}

.skill-tip__status--error {
  color: var(--danger);
  background: var(--danger-soft);
}

.skill-tip__rows {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  gap: 6px 14px;
  margin: 0;
}

.skill-tip__rows dt {
  color: var(--muted);
  white-space: nowrap;
}

.skill-tip__rows dd {
  margin: 0;
  overflow-wrap: anywhere;
}

.skill-tip__rows code {
  font-size: 12px;
}

.skill-tip__files {
  margin: 0;
  padding-left: 1.2em;
}
</style>
