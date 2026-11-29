<script setup lang="ts">
import { onMounted } from 'vue'
import ChatPanel from './components/ChatPanel.vue'
import SkillSidebar from './components/SkillSidebar.vue'
import { useChatStore } from './stores/chat'
import { useSkillsStore } from './stores/skills'

const chat = useChatStore()
const skills = useSkillsStore()

onMounted(() => {
  void chat.loadHealth()
  void skills.load()
})
</script>

<template>
  <div class="app">
    <SkillSidebar />
    <ChatPanel />
  </div>
</template>
