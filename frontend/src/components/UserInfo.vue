<script setup lang="ts">
import { useAuthStore } from '../stores/auth'

const authStore = useAuthStore()
</script>

<template>
  <div>
    <h3>用户信息</h3>

    <div v-if="authStore.user">
      <p>用户名：{{ authStore.user.username }}</p>
      <p>用户角色：{{ authStore.user.role_code }}</p>
    </div>

    <p v-else>
      当前尚未登录
    </p>
  </div>
</template>