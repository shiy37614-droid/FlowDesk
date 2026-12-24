<script setup lang="ts">
import TicketListPanel from '../components/TicketListPanel.vue'
defineProps<{ initialArchived?: boolean }>()
</script>

<template>
  <TicketListPanel :initial-archived="initialArchived" />
</template>
