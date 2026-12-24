<script setup lang="ts">
import type { TicketStatus } from '../api/ticket'
defineProps<{ count?: number; status: TicketStatus }>()
</script>

<template>
  <span v-if="count" class="urge-badge" :class="{ archived: status === 'RESOLVED' || status === 'CLOSED' }">
    已催办 {{ count }} 次
  </span>
</template>

<style scoped>
.urge-badge {
  display: inline-block;
  margin-inline-start: 4px;
  padding: 2px 8px;
  border-radius: 6px;
  color: #92400e;
  background: #fef3c7;
  font-size: 12px;
  font-weight: 600;
  white-space: nowrap;
}
.archived { color: #475569; background: #f1f5f9; }
</style>
