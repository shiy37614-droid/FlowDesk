
<script setup lang="ts">
import { useRoute } from 'vue-router'
import AppLayout from './layouts/AppLayout.vue'

const route = useRoute()
</script>

<template>
  <!-- 需要登录的页面使用统一布局 -->
  <AppLayout v-if="route.meta.requiresAuth">
    <RouterView />
  </AppLayout>

  <!-- 登录、注册等访客页面不使用后台布局 -->
  <RouterView v-else />
</template>
