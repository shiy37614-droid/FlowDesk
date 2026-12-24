<script setup lang="ts">
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import AuthControl from './AuthControl.vue'
const route=useRoute()
const pageTitle=computed(()=>typeof route.meta.title==='string'?route.meta.title:'FlowDesk')
</script>
<template>
  <header class="topbar">
    <div class="page-heading"><div class="breadcrumb"><span class="breadcrumb-mark"></span> FLOWDESK <span class="breadcrumb-separator">/</span> WORKSPACE</div><h1>{{ pageTitle }}</h1></div>
    <AuthControl />
  </header>
</template>
<style scoped>
.topbar{position:sticky;top:0;z-index:30;min-height:82px;display:flex;align-items:center;justify-content:space-between;gap:22px;padding:14px 38px;background:rgba(255,255,255,.92);border-bottom:1px solid #e8edf4;box-shadow:0 3px 14px rgba(24,43,76,.035);backdrop-filter:blur(16px)}.page-heading{display:flex;flex-direction:column;gap:6px}.breadcrumb{display:flex;align-items:center;gap:8px;color:#8091aa;font-size:9px;font-weight:800;letter-spacing:.16em}.breadcrumb-mark{width:7px;height:7px;border-radius:50%;background:#3975f2;box-shadow:0 0 0 4px #edf3ff}.breadcrumb-separator{color:#c2ccda}.page-heading h1{margin:0;color:#17243b;font-size:21px;line-height:1.2;font-weight:750;letter-spacing:-.035em}@media(max-width:1050px){.topbar{padding:14px 24px}}@media(max-width:760px){.topbar{position:static;min-height:72px;align-items:flex-start;flex-direction:column;padding:14px 16px;gap:12px}.page-heading h1{font-size:19px}}
</style>
