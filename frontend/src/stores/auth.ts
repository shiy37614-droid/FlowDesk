
import { defineStore } from 'pinia'
import { ref, computed } from 'vue'

import {
  login as loginApi,
  register as registerApi,
  getCurrentUser,
  type LoginRequest,
  type RegisterRequest,
  type UserResponse
} from '../api/auth'

import {
  setAccessToken,
  getAccessToken
} from '../api/http'

export const useAuthStore = defineStore('auth', () => {

  // ==============================
  // 1. State：用户状态
  // ==============================

  const user = ref<UserResponse | null>(null)
  // 是否已经完成登录状态初始化
  const isInitialized = ref(false)

  // ==============================
  // 2. Getters：计算登录状态
  // ==============================

  const isLoggedIn = computed(() => {
    return user.value !== null
  })

  // ==============================
  // 3. Actions：用户登录
  // ==============================

  async function login(credentials: LoginRequest) {

    // 第一步：请求后端登录接口
    const response = await loginApi(credentials)

    // 第二步：保存后端签发的 JWT
    setAccessToken(response.data.access_token)

    try {

      // 第三步：携带 JWT 获取当前用户
      const userResponse = await getCurrentUser()

      // 第四步：保存用户信息
      user.value = userResponse.data
      isInitialized.value = true
      return user.value

    } catch (error) {

      // 如果获取用户信息失败，清理登录状态
      setAccessToken(null)
      user.value = null

      throw error
    }
  }

  // ==============================
  // 4. Actions：用户注册
  // ==============================

  async function register(data: RegisterRequest) {

    const response = await registerApi(data)

    return response.data
  }

  // ==============================
  // 5. Actions：获取当前用户
  // ==============================

  async function fetchCurrentUser() {

    const response = await getCurrentUser()

    user.value = response.data

    return user.value
  }

  // 初始化登录状态
  async function initializeAuth() {

    // 防止重复初始化
    if (isInitialized.value) return

    // 检查浏览器中是否存在 Token
    const token = getAccessToken()

    if (!token) {
      isInitialized.value = true
      return
    }

    try {

      // 使用已有 Token 获取当前用户
      await fetchCurrentUser()

    } catch (error) {

      // Token 无效时，清除登录状态
      logout()

    } finally {

      isInitialized.value = true

    }
  }

  // ==============================
  // 6. Actions：退出登录
  // ==============================

  function logout() {

    setAccessToken(null)

    user.value = null

    isInitialized.value = true
  }

  return {
    user,
    isLoggedIn,
    isInitialized,
    initializeAuth,
    login,
    register,
    fetchCurrentUser,
    logout
  }
})
