<script setup lang="ts">
import { onMounted } from 'vue'
import ChatPanel from './components/ChatPanel.vue'
import SkillSidebar from './components/SkillSidebar.vue'
import { useChatStore } from './stores/chat'

const chat = useChatStore()

onMounted(() => {
  void chat.loadHealth()
})
</script>

<template>
  <div class="app">
    <SkillSidebar />
    <ChatPanel />
  </div>
</template>
