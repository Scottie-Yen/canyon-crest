<script setup>
import { ref } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { useAuth } from '../composables/useAuth'

const router = useRouter()
const route = useRoute()
const { login, loginAsGuest, register, authLoading } = useAuth()

const mode = ref('login') // 'login' | 'register'
const displayName = ref('')
const username = ref('')
const password = ref('')
const showPassword = ref(false)
const referralSource = ref('')
const joinReason = ref('')
const rememberMe = ref(true)

const errorMsg = ref('')
const successMsg = ref('')

function switchMode(nextMode) {
  mode.value = nextMode
  showPassword.value = false
  errorMsg.value = ''
  successMsg.value = ''
}

async function handleSubmit() {
  errorMsg.value = ''
  successMsg.value = ''

  try {
    if (mode.value === 'register') {
      const res = await register({
        display_name: displayName.value.trim(),
        username: username.value.trim(),
        password: password.value,
        referral_source: referralSource.value.trim(),
        join_reason: joinReason.value.trim(),
      })
      displayName.value = ''
      username.value = ''
      password.value = ''
      showPassword.value = false
      referralSource.value = ''
      joinReason.value = ''
      mode.value = 'login'
      successMsg.value = res.message || '註冊申請已送出，請等待管理者審核通過後再登入。'
    } else {
      await login({
        username: username.value.trim(),
        password: password.value,
        remember_me: rememberMe.value,
      })
      const redirect = typeof route.query.redirect === 'string' ? route.query.redirect : '/'
      router.push(redirect)
    }
  } catch (err) {
    errorMsg.value = err.message || '無法連線到後端伺服器'
  }
}

async function handleGuestLogin() {
  errorMsg.value = ''
  successMsg.value = ''
  try {
    await loginAsGuest()
    const redirect = typeof route.query.redirect === 'string' ? route.query.redirect : '/'
    router.push(redirect)
  } catch (err) {
    errorMsg.value = err.message || '無法進入遊客模式，請稍後再試'
  }
}
</script>

<template>
  <div class="auth-page">
    <div class="auth-card">
      <h1 class="auth-title">CanyonCrest 會員系統</h1>

      <div class="auth-tabs">
        <button
          type="button"
          :class="['tab-btn', { active: mode === 'login' }]"
          @click="switchMode('login')"
        >
          會員登入
        </button>
        <button
          type="button"
          :class="['tab-btn', { active: mode === 'register' }]"
          @click="switchMode('register')"
        >
          申請新帳號
        </button>
      </div>

      <form @submit.prevent="handleSubmit">
        <div v-if="mode === 'register'" class="form-group">
          <label for="displayName">暱稱 *</label>
          <input
            id="displayName"
            v-model="displayName"
            type="text"
            required
            maxlength="30"
            placeholder="請輸入暱稱"
          />
        </div>

        <div class="form-group">
          <label for="username">帳號 *</label>
          <input
            id="username"
            v-model="username"
            type="text"
            required
            minlength="3"
            maxlength="40"
            autocomplete="username"
            placeholder="3～40 碼英數"
          />
        </div>

        <div class="form-group">
          <label for="password">密碼（至少 8 碼）*</label>
          <div class="password-wrap">
            <input
              id="password"
              v-model="password"
              :type="showPassword ? 'text' : 'password'"
              required
              minlength="8"
              maxlength="128"
              :autocomplete="mode === 'register' ? 'new-password' : 'current-password'"
              placeholder="請輸入密碼"
              class="password-input"
            />
            <button
              type="button"
              class="toggle-pw-btn"
              :aria-label="showPassword ? '隱藏密碼' : '顯示密碼'"
              @click="showPassword = !showPassword"
            >
              {{ showPassword ? '隱藏' : '顯示' }}
            </button>
          </div>
        </div>

        <template v-if="mode === 'register'">
          <div class="form-group">
            <label for="referralSource">從哪裡看到這個網頁 *</label>
            <input
              id="referralSource"
              v-model="referralSource"
              type="text"
              required
              maxlength="200"
              placeholder="例如：朋友介紹、溪降社團、IG..."
            />
          </div>

          <div class="form-group">
            <label for="joinReason">加入理由 *</label>
            <textarea
              id="joinReason"
              v-model="joinReason"
              rows="3"
              required
              maxlength="500"
              placeholder="簡單說明想使用的功能或戶外活動背景"
            ></textarea>
          </div>
        </template>

        <div v-if="mode === 'login'" class="remember-row">
          <label class="checkbox-label">
            <input v-model="rememberMe" type="checkbox" />
            <span>保持自動登入（直到按登出才需重新輸入）</span>
          </label>
        </div>

        <p v-if="successMsg" class="msg-box msg-success">{{ successMsg }}</p>
        <p v-if="errorMsg" class="msg-box msg-error">{{ errorMsg }}</p>

        <button type="submit" class="submit-btn" :disabled="authLoading">
          {{ authLoading ? '處理中...' : mode === 'register' ? '送出註冊申請' : '登入' }}
        </button>
      </form>

      <div v-if="mode === 'login'" class="guest-section">
        <div class="guest-divider"><span>或免註冊快速體驗</span></div>
        <button
          type="button"
          class="guest-btn"
          :disabled="authLoading"
          @click="handleGuestLogin"
        >
          遊客登入（免註冊瀏覽與產出）
        </button>
        <p class="guest-hint">
          遊客模式可查閱既有共享資料與匯出檔案，無法上傳或修改雲端資料庫。
        </p>
      </div>
    </div>
  </div>
</template>

<style scoped>
.auth-page {
  min-height: calc(100vh - 56px);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 28px 16px;
  background-color: #f8fafc;
}

.auth-card {
  width: 100%;
  max-width: 440px;
  background-color: #ffffff;
  color: #0f172a;
  border: 1px solid #e2e8f0;
  border-radius: 14px;
  padding: 28px;
  box-shadow: 0 10px 24px rgba(15, 23, 42, 0.06);
}

.auth-title {
  margin: 0 0 20px;
  font-size: 1.25rem;
  font-weight: 800;
  text-align: center;
  color: #0284c7;
}

.auth-tabs {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 6px;
  background-color: #f1f5f9;
  padding: 4px;
  border-radius: 10px;
  margin-bottom: 20px;
}

.tab-btn {
  padding: 8px;
  border: none;
  border-radius: 8px;
  background: transparent;
  color: #64748b;
  font-weight: 600;
  font-size: 0.9rem;
  cursor: pointer;
}

.tab-btn.active {
  background-color: #ffffff;
  color: #0284c7;
  box-shadow: 0 1px 3px rgba(15, 23, 42, 0.08);
}

.form-group {
  margin-bottom: 14px;
}

.form-group label {
  display: block;
  font-size: 0.85rem;
  font-weight: 600;
  margin-bottom: 6px;
  color: #334155;
}

.form-group input,
.form-group textarea {
  width: 100%;
  padding: 10px 12px;
  border-radius: 8px;
  border: 1px solid #cbd5e1;
  background-color: #ffffff;
  color: #0f172a;
  font-size: 0.95rem;
  font-family: inherit;
  box-sizing: border-box;
}

.form-group input:focus,
.form-group textarea:focus {
  outline: none;
  border-color: #0284c7;
  box-shadow: 0 0 0 3px rgba(2, 132, 199, 0.12);
}

.password-wrap {
  position: relative;
  display: flex;
  align-items: center;
}

.password-input {
  padding-right: 64px !important;
}

.toggle-pw-btn {
  position: absolute;
  right: 8px;
  padding: 4px 10px;
  border: 1px solid #e2e8f0;
  border-radius: 6px;
  background-color: #f8fafc;
  color: #475569;
  font-size: 0.8rem;
  font-weight: 600;
  cursor: pointer;
}

.toggle-pw-btn:hover {
  background-color: #e2e8f0;
  color: #0f172a;
}

.remember-row {
  margin: 4px 0 16px;
}

.checkbox-label {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-size: 0.875rem;
  color: #475569;
  cursor: pointer;
  user-select: none;
}

.checkbox-label input {
  width: 16px;
  height: 16px;
  accent-color: #0284c7;
  cursor: pointer;
}

.msg-box {
  margin: 0 0 14px;
  padding: 10px 12px;
  border-radius: 8px;
  font-size: 0.85rem;
  line-height: 1.5;
}

.msg-error {
  background-color: #fef2f2;
  border: 1px solid #fecaca;
  color: #b91c1c;
}

.msg-success {
  background-color: #f0fdf4;
  border: 1px solid #bbf7d0;
  color: #15803d;
}

.submit-btn {
  width: 100%;
  padding: 11px;
  border: none;
  border-radius: 8px;
  background-color: #0284c7;
  color: #ffffff;
  font-size: 0.95rem;
  font-weight: 700;
  cursor: pointer;
}

.submit-btn:hover:not(:disabled) {
  background-color: #0369a1;
}

.submit-btn:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.guest-section {
  margin-top: 18px;
}

.guest-divider {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 12px;
  font-size: 0.8rem;
  color: #94a3b8;
}

.guest-divider::before,
.guest-divider::after {
  content: '';
  flex: 1;
  height: 1px;
  background-color: #e2e8f0;
}

.guest-btn {
  width: 100%;
  padding: 10px 12px;
  border-radius: 8px;
  border: 1px solid #cbd5e1;
  background-color: #f8fafc;
  color: #334155;
  font-size: 0.9rem;
  font-weight: 700;
  cursor: pointer;
  transition: background-color 0.15s, border-color 0.15s, color 0.15s;
}

.guest-btn:hover:not(:disabled) {
  background-color: #f1f5f9;
  border-color: #94a3b8;
  color: #0f172a;
}

.guest-btn:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.guest-hint {
  margin: 8px 0 0;
  font-size: 0.78rem;
  color: #64748b;
  text-align: center;
  line-height: 1.45;
}
</style>
