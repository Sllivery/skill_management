<template>
  <aside class="sidebar">
    <header class="sidebar__header">Skills</header>
    <p class="sidebar__empty">Skill 列表会在后续功能中接入。</p>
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
  height: 56px;
  padding: 0 20px;
  border-bottom: 1px solid var(--border);
  font-weight: 600;
}

.sidebar__empty {
  margin: 0;
  padding: 20px;
  color: var(--muted);
  font-size: 14px;
}

/* 窄屏下把空间留给对话区 */
@media (max-width: 720px) {
  .sidebar {
    display: none;
  }
}
</style>
