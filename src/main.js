/* global __APP_VERSION__ */
import './assets/main.css'

import { createApp } from 'vue'
import { createPinia } from 'pinia'

import App from './App.vue'
import router from './router'

const app = createApp(App)

app.use(createPinia())
app.use(router)

app.mount('#app')

// 線上環境自動版本偵測：部署新版後，切回分頁或換頁時自動刷新，避免瀏覽器卡在舊快取
if (import.meta.env.PROD && typeof window !== 'undefined') {
  const CURRENT_VERSION = typeof __APP_VERSION__ === 'string' ? __APP_VERSION__ : ''
  let lastCheckAt = 0
  let isChecking = false

  const checkForAppUpdate = async (force = false) => {
    if (!CURRENT_VERSION || isChecking) return
    const now = Date.now()
    if (!force && now - lastCheckAt < 20000) return
    lastCheckAt = now
    isChecking = true

    try {
      const res = await fetch(`/version.json?t=${now}`, { cache: 'no-store' })
      if (!res.ok) return
      const data = await res.json()
      const remoteVersion = typeof data?.version === 'string' ? data.version : ''
      if (remoteVersion && remoteVersion !== CURRENT_VERSION) {
        const lastReloaded = sessionStorage.getItem('cc_reloaded_version')
        if (lastReloaded !== remoteVersion) {
          sessionStorage.setItem('cc_reloaded_version', remoteVersion)
          window.location.reload()
        }
      }
    } catch {
      // 離線或網路波動時靜默略過
    } finally {
      isChecking = false
    }
  }

  checkForAppUpdate(true)

  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible') {
      checkForAppUpdate(true)
    }
  })

  window.addEventListener('pageshow', (event) => {
    if (event.persisted) {
      checkForAppUpdate(true)
    }
  })

  router.afterEach(() => {
    checkForAppUpdate(false)
  })
}
