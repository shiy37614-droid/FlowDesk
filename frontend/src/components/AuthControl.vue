<script setup lang="ts">
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '../stores/auth'
const authStore=useAuthStore()
const router=useRouter()
const displayName=computed(()=>authStore.user?.display_name||authStore.user?.username||'用户')
const avatarText=computed(()=>displayName.value.trim().slice(0,1).toUpperCase()||'U')
const roleLabel=computed(()=>{const role=authStore.user?.role_code;if(role==='ADMIN')return '系统管理员';if(role==='AGENT')return '服务专员';if(role==='USER')return '普通用户';return '访客'})
async function handleLogout(){authStore.logout();await router.replace({name:'login'})}
</script>
<template>
  <div v-if="authStore.isLoggedIn" class="auth-control">
    <div class="user-avatar" aria-hidden="true">{{ avatarText }}</div>
    <div class="user-meta"><strong>{{ displayName }}</strong><span>{{ roleLabel }}</span></div>
    <span class="role-chip">{{ authStore.user?.role_code }}</span>
    <button class="logout-button" type="button" @click="handleLogout"><span class="logout-icon">↗</span><span>退出登录</span></button>
  </div>
  <RouterLink v-else class="login-link" to="/login">前往登录</RouterLink>
</template>
<style scoped>
.auth-control{display:flex;align-items:center;gap:11px;min-width:0}.user-avatar{width:39px;height:39px;flex:0 0 39px;display:grid;place-items:center;border-radius:13px;color:#fff;background:linear-gradient(145deg,#4b83f5,#285bd5);font-size:15px;font-weight:800;box-shadow:0 5px 12px rgba(50,104,232,.2)}.user-meta{display:flex;flex-direction:column;gap:3px;min-width:0}.user-meta strong{max-width:190px;overflow:hidden;color:#24344f;font-size:12px;font-weight:700;text-overflow:ellipsis;white-space:nowrap}.user-meta span{color:#8796aa;font-size:10px}.role-chip{padding:5px 8px;border-radius:7px;background:#edf3ff;color:#3568d5;font-size:9px;font-weight:800;letter-spacing:.04em}.logout-button{display:inline-flex;align-items:center;gap:7px;min-height:36px;margin-left:5px;padding:0 12px;border:1px solid #e0e7f1;border-radius:10px;background:#fff;color:#596a83;font-size:11px;font-weight:650}.logout-button:hover{border-color:#f2caca;background:#fff7f7;color:#c34c52}.logout-icon{font-size:14px;line-height:1}.login-link{color:#3268e8;text-decoration:none;font-weight:650}@media(max-width:760px){.auth-control{width:100%}.user-meta{flex:1}.user-meta strong{max-width:100%}.role-chip{margin-left:auto}.logout-button{margin-left:0}}
</style>
