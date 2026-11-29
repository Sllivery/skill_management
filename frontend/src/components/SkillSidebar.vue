<script setup lang="ts">
import { ref } from 'vue'
import SkillCard from './SkillCard.vue'
import SkillTooltip from './SkillTooltip.vue'
import { useChatStore } from '../stores/chat'
import { useSkillsStore } from '../stores/skills'
import { skillKey, type Skill, type SkillStatus } from '../types/skill'

const skills = useSkillsStore()
const chat = useChatStore()

// 分组里的卡片超过这个数量时，才跳过屏幕外卡片的渲染。
// 数量少时不启用：被跳过渲染的内容对页内查找和读屏软件不可见
const LONG_LIST = 100

// "已加载"默认展开，另外两组默认折叠
const collapsed = ref<Record<SkillStatus, boolean>>({ ready: false, shadowed: true, error: true })

// 悬停浮层：鼠标停稳一小会儿再出现，避免快速划过时闪烁
const hovered = ref<Skill | null>(null)
const anchor = ref<DOMRect | null>(null)
let showTimer: number | undefined

function show(skill: Skill, element: HTMLElement): void {
  window.clearTimeout(showTimer)
  showTimer = window.setTimeout(() => {
    anchor.value = element.getBoundingClientRect()
    hovered.value = skill
  }, 120)
}

function hide(): void {
  window.clearTimeout(showTimer)
  hovered.value = null
}

/** 搜索时显示"匹配数 / 总数"，否则只显示总数 */
function countLabel(status: SkillStatus, matched: number): string {
  if (!skills.query.trim()) return String(matched)
  return `${matched} / ${skills.summary[status]}`
}

/** 重新扫描 skill 目录。和输入框里的 /reload 是同一个动作，共用同一套提示文字 */
async function reload(): Promise<void> {
  await chat.runCommand('/reload')
}

const indexTitle =
  '每个已加载的 skill 以「名字 + 描述」的形式注入到 prompt。' +
  'token 数是本地估算值，超出预算时只注入名字，再超出则不注入。'
</script>

<template>
  <aside class="sidebar">
    <header class="sidebar__header">
      <h1 class="sidebar__title">Skills</h1>
      <button
        class="btn btn--small"
        type="button"
        title="重新扫描 skill 目录（等同于在输入框里执行 /reload）"
        :disabled="skills.reloading"
        @click="reload"
      >
        {{ skills.reloading ? '扫描中…' : '重新扫描' }}
      </button>
    </header>

    <div class="sidebar__tools">
      <input
        v-model="skills.query"
        class="sidebar__search"
        type="search"
        placeholder="搜索名称或描述"
        aria-label="搜索 skill"
      />
      <p v-if="skills.response" class="sidebar__counts">
        已加载 {{ skills.summary.ready }} · 已覆盖 {{ skills.summary.shadowed }} · 失败
        {{ skills.summary.error }}
      </p>
      <!-- 注入 prompt 的 skill 索引占用了多少预算 -->
      <div v-if="skills.index" class="sidebar__index" :title="indexTitle">
        <span class="sidebar__index-text">{{ skills.indexSummary }}</span>
        <span class="sidebar__usage" aria-hidden="true">
          <span class="sidebar__usage-fill" :style="{ width: `${skills.indexUsage * 100}%` }" />
        </span>
      </div>
      <p v-for="warning in skills.warnings" :key="warning" class="sidebar__warning">{{ warning }}</p>
    </div>

    <div class="sidebar__body">
      <p v-if="skills.loading && !skills.response" class="sidebar__note">正在加载 skill…</p>

      <div v-else-if="skills.error && !skills.response" class="sidebar__note sidebar__note--error">
        <span>无法加载 skill：{{ skills.error }}</span>
        <button class="btn btn--small" type="button" @click="skills.load()">重试</button>
      </div>

      <p v-else-if="skills.total === 0" class="sidebar__note">
        没有找到 skill。在 skills/ 目录下添加 SKILL.md 后点"重新扫描"。
      </p>

      <p v-else-if="skills.visible.length === 0" class="sidebar__note">
        没有匹配「{{ skills.query.trim() }}」的 skill
      </p>

      <template v-for="group in skills.groups" :key="group.status">
        <section v-if="group.skills.length > 0" class="skill-group" :class="`skill-group--${group.status}`">
          <button
            class="skill-group__toggle"
            type="button"
            :aria-expanded="!collapsed[group.status]"
            @click="collapsed[group.status] = !collapsed[group.status]"
          >
            <span class="skill-group__chevron" :class="{ 'is-open': !collapsed[group.status] }">▸</span>
            <span class="skill-group__label">{{ group.label }}</span>
            <span class="skill-group__count">{{ countLabel(group.status, group.skills.length) }}</span>
          </button>
          <ul
            v-if="!collapsed[group.status]"
            class="skill-group__list"
            :class="{ 'skill-group__list--long': group.skills.length > LONG_LIST }"
          >
            <SkillCard
              v-for="skill in group.skills"
              :key="skillKey(skill)"
              :skill="skill"
              :used="chat.loadedSkillNames.has(skill.name)"
              @hover="show(skill, $event)"
              @leave="hide"
            />
          </ul>
        </section>
      </template>
    </div>

    <SkillTooltip :skill="hovered" :anchor="anchor" />
  </aside>
</template>

<style scoped>
.sidebar {
  display: flex;
  flex-direction: column;
  min-height: 0;
  background: var(--panel);
  border-right: 1px solid var(--border);
}

.sidebar__header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  height: 56px;
  padding: 0 12px 0 20px;
  border-bottom: 1px solid var(--border);
}

.sidebar__title {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
}

.sidebar__tools {
  padding: 12px 16px;
  border-bottom: 1px solid var(--border);
}

.sidebar__search {
  width: 100%;
  height: 34px;
  font: inherit;
  font-size: 14px;
  color: var(--text);
  background: var(--bg);
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 0 10px;
  outline: none;
}

.sidebar__search:focus {
  border-color: var(--primary);
}

.sidebar__search::placeholder {
  color: var(--muted);
}

.sidebar__counts {
  margin: 8px 0 0;
  color: var(--muted);
  font-size: 12px;
}

.sidebar__index {
  margin-top: 8px;
}

.sidebar__index-text {
  display: block;
  color: var(--muted);
  font-size: 12px;
  cursor: help;
}

.sidebar__usage {
  display: block;
  height: 3px;
  margin-top: 6px;
  border-radius: 2px;
  background: var(--code-bg);
  overflow: hidden;
}

.sidebar__usage-fill {
  display: block;
  height: 100%;
  min-width: 2px;
  border-radius: 2px;
  background: var(--primary);
  transition: width 0.3s;
}

.sidebar__warning {
  margin: 8px 0 0;
  padding: 6px 8px;
  border-radius: 6px;
  color: var(--warn);
  background: var(--warn-soft);
  font-size: 12px;
  overflow-wrap: anywhere;
}

.sidebar__body {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 12px 12px 16px;
}

.sidebar__note {
  margin: 0;
  padding: 4px;
  color: var(--muted);
  font-size: 13px;
}

.sidebar__note--error {
  display: flex;
  flex-direction: column;
  gap: 8px;
  color: var(--danger);
}

.skill-group + .skill-group {
  margin-top: 12px;
}

.skill-group__toggle {
  display: flex;
  align-items: center;
  gap: 6px;
  width: 100%;
  padding: 4px 4px 6px;
  font: inherit;
  font-size: 13px;
  font-weight: 600;
  color: var(--text);
  background: none;
  border: 0;
  cursor: pointer;
}

.skill-group__chevron {
  display: inline-block;
  color: var(--muted);
  transition: transform 0.15s;
}

.skill-group__chevron.is-open {
  transform: rotate(90deg);
}

.skill-group__count {
  padding: 0 7px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 400;
  line-height: 18px;
  color: var(--muted);
  background: var(--code-bg);
}

.skill-group--error .skill-group__count {
  color: var(--danger);
  background: var(--danger-soft);
}

.skill-group__list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.skill-group__list--long :deep(.skill-card) {
  content-visibility: auto;
  contain-intrinsic-size: auto 110px;
}

/* 窄屏下把空间留给对话区 */
@media (max-width: 720px) {
  .sidebar {
    display: none;
  }
}
</style>
