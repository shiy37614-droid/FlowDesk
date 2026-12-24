<script setup lang="ts">
import AppSidebar from '../components/AppSidebar.vue'
import AppHeader from '../components/AppHeader.vue'
</script>
<template>
  <div class="app-shell">
    <AppSidebar />
    <div class="main-panel">
      <AppHeader />
      <main class="page-content"><slot /></main>
      <footer class="app-footer"><span>© {{ new Date().getFullYear() }} FlowDesk</span><span>Service Management Workspace</span></footer>
    </div>
  </div>
</template>
<style scoped>
.app-shell{min-height:100vh;display:grid;grid-template-columns:258px minmax(0,1fr);background:var(--fd-page,#f4f7fb);color:var(--fd-ink,#17243b)}.main-panel{min-width:0;display:flex;flex-direction:column}.page-content{width:100%;max-width:1680px;flex:1;margin:0 auto;padding:30px 38px 34px}.app-footer{display:flex;justify-content:space-between;gap:16px;padding:0 38px 22px;color:#9aa7b9;font-size:11px}@media(max-width:1050px){.app-shell{grid-template-columns:224px minmax(0,1fr)}.page-content{padding:26px 24px 30px}.app-footer{padding:0 24px 20px}}@media(max-width:760px){.app-shell{grid-template-columns:minmax(0,1fr)}.page-content{padding:22px 16px 28px}.app-footer{padding:0 16px 18px}}
</style>
