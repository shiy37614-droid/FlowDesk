
<script setup lang="ts">

// 1. 接收父组件传递的数据
defineProps<{
  title: string
  description: string
}>()

// 2. 声明子组件可以向父组件发送的事件
const emit = defineEmits<{
  (event: 'create-ticket'): void
}>()

</script>

<template>
  <div class="welcome-panel">

    <h1>{{ title }}</h1>

    <p>{{ description }}</p>

    <!-- 3. 用户点击按钮时，触发自定义事件 -->
    <button @click="emit('create-ticket')">
      创建工单
    </button>

  </div>
</template>

<style scoped>
.welcome-panel {
  padding: 40px;
  text-align: center;
  background-color: #f0f7ff;
  border-radius: 12px;
}

h1 {
  color: #2563eb;
}

p {
  color: #64748b;
}

button {
  padding: 10px 24px;
  color: white;
  background-color: #2563eb;
  border: none;
  border-radius: 6px;
  cursor: pointer;
}
</style>
