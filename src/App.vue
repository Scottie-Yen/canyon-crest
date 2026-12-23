<script setup>
import { ref, computed, watch, onMounted, onBeforeUnmount } from "vue";
import { RouterLink, RouterView, useRouter, useRoute } from "vue-router";
import { useAuth } from "./composables/useAuth";
import { APP_MODULES } from "./constants/modules";

const router = useRouter();
const route = useRoute();
const {
  user,
  isLoggedIn,
  isAdmin,
  isGuest,
  authReady,
  pendingUsersCount,
  isModuleVisibleToUser,
  isModuleHiddenForPublic,
  fetchMe,
  logout
} = useAuth();

const isCollapsed = ref(false);
const isMobile = ref(false);
const isMobileMenuOpen = ref(false);
const isUserMenuOpen = ref(false);
const userMenuRef = ref(null);

const userInitial = computed(() => {
  if (user.value?.id === "guest") return "遊";
  const name = (user.value?.display_name || user.value?.username || "?").trim();
  return name ? name.slice(0, 1).toUpperCase() : "?";
});

const visibleMenuItems = computed(() =>
  APP_MODULES.filter((item) => isModuleVisibleToUser(item.id)).map((item) => ({
    ...item,
    ready: true,
    isHiddenForPublic: isAdmin.value && isModuleHiddenForPublic(item.id)
  }))
);

function isMenuItemActive(item) {
  return item.ready && route.path === item.to;
}

function checkViewport() {
  const mobile = window.innerWidth <= 768;
  isMobile.value = mobile;
  if (!mobile) {
    isMobileMenuOpen.value = false;
  }
}

function handleToggleMenu() {
  if (isMobile.value) {
    isMobileMenuOpen.value = !isMobileMenuOpen.value;
  } else {
    isCollapsed.value = !isCollapsed.value;
  }
}

function handleMenuClick(item, event) {
  if (!item.ready) {
    event.preventDefault();
    return;
  }
  if (isMobile.value) {
    isMobileMenuOpen.value = false;
  }
}

function goToLogin() {
  if (route.path === "/login") return;
  router.push({ path: "/login", query: { redirect: route.fullPath } });
}

function toggleUserMenu() {
  isUserMenuOpen.value = !isUserMenuOpen.value;
}

function closeUserMenu() {
  isUserMenuOpen.value = false;
}

function goToProfile() {
  closeUserMenu();
  isMobileMenuOpen.value = false;
  router.push("/profile");
}

function handleDocumentClick(event) {
  if (!isUserMenuOpen.value) return;
  if (userMenuRef.value && !userMenuRef.value.contains(event.target)) {
    isUserMenuOpen.value = false;
  }
}

function handleDocumentKeydown(event) {
  if (event.key === "Escape" && isUserMenuOpen.value) {
    isUserMenuOpen.value = false;
  }
}

async function handleLogout() {
  closeUserMenu();
  await logout();
  isMobileMenuOpen.value = false;
  router.push("/login");
}

watch(
  () => route.fullPath,
  () => {
    closeUserMenu();
  }
);

let adminPollTimer = null;

function refreshAdminBadgeIfNeeded() {
  if (!isAdmin.value || document.hidden) return;
  fetchMe(true);
}

onMounted(() => {
  fetchMe();
  checkViewport();
  window.addEventListener("resize", checkViewport);
  document.addEventListener("click", handleDocumentClick);
  document.addEventListener("keydown", handleDocumentKeydown);
  document.addEventListener("visibilitychange", refreshAdminBadgeIfNeeded);
  adminPollTimer = setInterval(refreshAdminBadgeIfNeeded, 60000);
});

onBeforeUnmount(() => {
  window.removeEventListener("resize", checkViewport);
  document.removeEventListener("click", handleDocumentClick);
  document.removeEventListener("keydown", handleDocumentKeydown);
  document.removeEventListener("visibilitychange", refreshAdminBadgeIfNeeded);
  if (adminPollTimer) {
    clearInterval(adminPollTimer);
    adminPollTimer = null;
  }
});
</script>

<template>
  <div class="app-shell">
    <!-- 頂部明亮導覽列 -->
    <header class="topbar">
      <div class="topbar-left">
        <button
          v-if="isLoggedIn"
          class="toggle-btn"
          :title="
            isMobile
              ? isMobileMenuOpen
                ? '關閉功能選單'
                : '開啟功能選單'
              : isCollapsed
                ? '展開功能選單'
                : '收合功能選單'
          "
          @click="handleToggleMenu"
        >
          {{ isMobile && isMobileMenuOpen ? "✕" : "☰" }}
        </button>
        <RouterLink
          to="/"
          class="brand-title"
          title="回到首頁"
          @click="isMobileMenuOpen = false"
        >
          CanyonCrest
        </RouterLink>
        <span class="brand-sub">登山・溯溪・溪降 GPX 工具站</span>
      </div>

      <!-- 右側：管理者後台按鈕 + 個人下拉選單 -->
      <div v-if="authReady" class="topbar-right">
        <template v-if="isLoggedIn">
          <RouterLink
            v-if="isAdmin"
            to="/admin"
            :class="['admin-nav-btn', { active: route.path === '/admin' }]"
            :title="
              pendingUsersCount > 0
                ? `管理者後台（${pendingUsersCount} 位新帳號待審核）`
                : '管理者後台'
            "
          >
            <span>🛡️</span>
            <span class="admin-nav-text">管理者後台</span>
            <span
              v-if="pendingUsersCount > 0"
              class="admin-pending-badge"
              :aria-label="`${pendingUsersCount} 位待審核帳號申請`"
            >
              {{ pendingUsersCount > 99 ? "99+" : pendingUsersCount }}
            </span>
          </RouterLink>

          <span
            v-if="isGuest"
            class="guest-mode-pill"
            title="僅供查閱與產出檔案，無法異動雲端資料"
          >
            {{ user.id === "guest" ? "遊客模式" : "遊客權限（唯讀）" }}
          </span>

          <div ref="userMenuRef" class="user-menu-wrap">
            <button
              type="button"
              :class="['user-menu-trigger', { open: isUserMenuOpen }]"
              :title="isGuest ? '遊客模式（唯讀）' : `${user.display_name}（${user.username}）`"
              aria-haspopup="menu"
              :aria-expanded="isUserMenuOpen"
              @click="toggleUserMenu"
            >
              <img
                v-if="user.avatar_url"
                :src="user.avatar_url"
                :alt="user.display_name"
                class="user-avatar-img"
              />
              <span v-else class="user-avatar-fallback">{{ userInitial }}</span>
              <span class="user-display-name">{{ user.display_name }}</span>
              <span class="user-caret" aria-hidden="true">▾</span>
            </button>

            <div v-if="isUserMenuOpen" class="user-dropdown" role="menu">
              <div class="user-dropdown-head">
                <img
                  v-if="user.avatar_url"
                  :src="user.avatar_url"
                  :alt="user.display_name"
                  class="dropdown-avatar-img"
                />
                <span v-else class="dropdown-avatar-fallback">{{ userInitial }}</span>
                <div class="dropdown-user-meta">
                  <div class="dropdown-user-name">{{ user.display_name }}</div>
                  <div class="dropdown-user-account">
                    {{
                      user.id === "guest"
                        ? "唯讀瀏覽・不可異動雲端"
                        : isGuest
                          ? `@${user.username}（唯讀權限）`
                          : `@${user.username}`
                    }}
                  </div>
                </div>
              </div>

              <div class="dropdown-divider"></div>

              <button
                v-if="!isGuest"
                type="button"
                class="dropdown-item"
                role="menuitem"
                @click="goToProfile"
              >
                編輯個人資訊
              </button>

              <button
                type="button"
                class="dropdown-item dropdown-item-danger"
                role="menuitem"
                @click="handleLogout"
              >
                {{ user.id === "guest" ? "切換會員登入" : "登出" }}
              </button>
            </div>
          </div>
        </template>
        <button
          v-else-if="route.path !== '/login'"
          type="button"
          class="auth-btn auth-btn-primary"
          @click="goToLogin"
        >
          登入
        </button>
      </div>
    </header>

    <!-- 下方主體：左側選單 + 右側動態頁面區 -->
    <div class="workspace-body">
      <div
        v-if="isMobile && isMobileMenuOpen"
        class="sidebar-backdrop"
        @click="isMobileMenuOpen = false"
      ></div>

      <aside
        v-if="isLoggedIn"
        :class="[
          'sidebar',
          {
            collapsed: !isMobile && isCollapsed,
            'mobile-open': isMobile && isMobileMenuOpen
          }
        ]"
      >
        <nav class="menu-list">
          <RouterLink
            v-for="item in visibleMenuItems"
            :key="item.id"
            :to="item.to"
            :title="item.isHiddenForPublic ? `${item.label}（目前僅管理者可見）` : item.label"
            :class="[
              'menu-item',
              {
                active: isMenuItemActive(item),
                disabled: !item.ready,
                'menu-item-hidden': item.isHiddenForPublic
              }
            ]"
            @click="handleMenuClick(item, $event)"
          >
            <span class="menu-icon">{{ item.icon }}</span>
            <span v-show="isMobile || !isCollapsed" class="menu-text">
              {{ item.label }}
            </span>
            <span
              v-if="item.isHiddenForPublic"
              v-show="isMobile || !isCollapsed"
              class="menu-hidden-tag"
            >
              隱藏
            </span>
          </RouterLink>
        </nav>
      </aside>

      <main class="content-area">
        <RouterView />
      </main>
    </div>
  </div>
</template>

<style scoped>
.app-shell {
  display: flex;
  flex-direction: column;
  height: 100%;
  background-color: #f8fafc;
}

.topbar {
  height: 56px;
  background-color: #ffffff;
  border-bottom: 1px solid #e2e8f0;
  padding: 0 20px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-shrink: 0;
  position: relative;
  z-index: 1300;
}

.topbar-left {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 0;
}

.topbar-right {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}

.admin-nav-btn {
  height: 34px;
  padding: 0 12px;
  border-radius: 8px;
  background-color: #0f172a;
  color: #ffffff;
  font-size: 0.85rem;
  font-weight: 700;
  text-decoration: none;
  display: inline-flex;
  align-items: center;
  gap: 5px;
  white-space: nowrap;
  transition: background-color 0.15s;
}

.admin-nav-btn:hover {
  background-color: #1e293b;
}

.admin-nav-btn.active {
  background-color: #0284c7;
}

.admin-pending-badge {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 18px;
  height: 18px;
  padding: 0 5px;
  border-radius: 999px;
  background-color: #ef4444;
  color: #ffffff;
  font-size: 0.72rem;
  font-weight: 800;
  line-height: 1;
  box-shadow: 0 0 0 1.5px rgba(255, 255, 255, 0.28);
}

.guest-mode-pill {
  padding: 4px 10px;
  border-radius: 999px;
  background-color: #fef3c7;
  border: 1px solid #fcd34d;
  color: #92400e;
  font-size: 0.76rem;
  font-weight: 700;
  white-space: nowrap;
}

.user-menu-wrap {
  position: relative;
}

.user-menu-trigger {
  height: 36px;
  padding: 3px 10px 3px 4px;
  border-radius: 999px;
  border: 1px solid #e2e8f0;
  background-color: #f8fafc;
  color: #0f172a;
  font-size: 0.85rem;
  font-weight: 600;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  gap: 7px;
  transition: background-color 0.15s, border-color 0.15s;
}

.user-menu-trigger:hover,
.user-menu-trigger.open {
  background-color: #f1f5f9;
  border-color: #cbd5e1;
}

.user-avatar-img,
.user-avatar-fallback {
  width: 28px;
  height: 28px;
  border-radius: 999px;
  flex-shrink: 0;
}

.user-avatar-img {
  object-fit: cover;
  display: block;
  background-color: #e2e8f0;
}

.user-avatar-fallback {
  background-color: #0284c7;
  color: #ffffff;
  font-size: 0.78rem;
  font-weight: 800;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}

.user-display-name {
  max-width: 120px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.user-caret {
  font-size: 0.72rem;
  color: #64748b;
  transition: transform 0.15s;
}

.user-menu-trigger.open .user-caret {
  transform: rotate(180deg);
}

.user-dropdown {
  position: absolute;
  top: calc(100% + 8px);
  right: 0;
  width: 224px;
  background-color: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  box-shadow: 0 12px 28px rgba(15, 23, 42, 0.14);
  padding: 6px;
  z-index: 1500;
}

.user-dropdown-head {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 10px;
}

.dropdown-avatar-img,
.dropdown-avatar-fallback {
  width: 36px;
  height: 36px;
  border-radius: 999px;
  flex-shrink: 0;
}

.dropdown-avatar-img {
  object-fit: cover;
  display: block;
  background-color: #e2e8f0;
}

.dropdown-avatar-fallback {
  background-color: #0284c7;
  color: #ffffff;
  font-size: 0.95rem;
  font-weight: 800;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}

.dropdown-user-meta {
  min-width: 0;
}

.dropdown-user-name {
  font-size: 0.9rem;
  font-weight: 700;
  color: #0f172a;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.dropdown-user-account {
  font-size: 0.76rem;
  color: #64748b;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.dropdown-divider {
  height: 1px;
  background-color: #f1f5f9;
  margin: 4px 0;
}

.dropdown-item {
  width: 100%;
  border: none;
  background: transparent;
  padding: 9px 10px;
  border-radius: 8px;
  color: #1e293b;
  font-size: 0.86rem;
  font-weight: 600;
  cursor: pointer;
  display: flex;
  align-items: center;
  gap: 8px;
  text-align: left;
  transition: background-color 0.12s, color 0.12s;
}

.dropdown-item:hover {
  background-color: #f1f5f9;
  color: #0f172a;
}

.dropdown-item-danger {
  color: #be123c;
}

.dropdown-item-danger:hover {
  background-color: #fff1f2;
  color: #9f1239;
}

.auth-btn {
  height: 34px;
  padding: 0 14px;
  border-radius: 8px;
  font-size: 0.875rem;
  font-weight: 600;
  cursor: pointer;
  white-space: nowrap;
  transition:
    background-color 0.15s,
    border-color 0.15s;
}

.auth-btn-primary {
  background-color: #0284c7;
  color: #ffffff;
  border: 1px solid #0284c7;
}

.auth-btn-primary:hover {
  background-color: #0369a1;
  border-color: #0369a1;
}

.auth-btn-outline {
  background-color: #ffffff;
  color: #334155;
  border: 1px solid #cbd5e1;
}

.auth-btn-outline:hover {
  background-color: #f1f5f9;
  color: #0f172a;
}

.toggle-btn {
  background-color: #f1f5f9;
  border: 1px solid #e2e8f0;
  color: #334155;
  width: 34px;
  height: 34px;
  border-radius: 8px;
  cursor: pointer;
  font-size: 1rem;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.toggle-btn:hover {
  background-color: #e2e8f0;
}

.brand-title {
  font-size: 1.2rem;
  font-weight: 800;
  color: #0284c7;
  letter-spacing: 0.3px;
  white-space: nowrap;
  text-decoration: none;
  cursor: pointer;
}

.brand-title:hover {
  color: #0369a1;
}

.brand-sub {
  font-size: 0.85rem;
  color: #64748b;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.workspace-body {
  flex: 1;
  display: flex;
  overflow: hidden;
  position: relative;
}

.sidebar {
  width: 240px;
  background-color: #ffffff;
  border-right: 1px solid #e2e8f0;
  display: flex;
  flex-direction: column;
  padding: 16px 12px;
  transition:
    width 0.2s ease,
    transform 0.22s ease;
  flex-shrink: 0;
}

.sidebar.collapsed {
  width: 68px;
  align-items: center;
}

.sidebar-backdrop {
  position: fixed;
  top: 56px;
  right: 0;
  bottom: 0;
  left: 0;
  background-color: rgba(15, 23, 42, 0.4);
  z-index: 1200;
}

.menu-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  width: 100%;
}

.menu-item {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 10px 12px;
  border-radius: 8px;
  text-decoration: none;
  color: #334155;
  font-size: 0.9rem;
  font-weight: 500;
  white-space: nowrap;
  overflow: hidden;
  transition: all 0.15s;
}

.sidebar.collapsed .menu-item {
  justify-content: center;
  padding: 10px;
}

.menu-text {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
}

.menu-item-hidden {
  border: 1px dashed #cbd5e1;
}

.menu-hidden-tag {
  flex-shrink: 0;
  padding: 1px 6px;
  border-radius: 999px;
  background-color: #fef3c7;
  color: #92400e;
  font-size: 0.68rem;
  font-weight: 700;
}

.menu-item:not(.disabled):not(.active):hover {
  background-color: #f1f5f9;
  color: #0f172a;
}

.menu-item.active {
  background-color: #e0f2fe;
  color: #0369a1;
  font-weight: 600;
}

.menu-item.disabled {
  color: #94a3b8;
  cursor: not-allowed;
}

.menu-icon {
  font-size: 1.1rem;
  flex-shrink: 0;
}

.content-area {
  flex: 1;
  min-width: 0;
  overflow-y: auto;
  overflow-x: hidden;
}

@media (max-width: 768px) {
  .topbar {
    height: 50px;
    padding: 0 12px;
  }

  .brand-title {
    font-size: 1.08rem;
  }

  .brand-sub {
    display: none;
  }

  .admin-nav-btn {
    height: 32px;
    padding: 0 9px;
    font-size: 0.8rem;
  }

  .user-menu-trigger {
    height: 32px;
    padding: 2px 8px 2px 3px;
    font-size: 0.8rem;
    gap: 5px;
  }

  .user-avatar-img,
  .user-avatar-fallback {
    width: 24px;
    height: 24px;
    font-size: 0.72rem;
  }

  .user-display-name {
    max-width: 78px;
  }

  .auth-btn {
    height: 32px;
    padding: 0 10px;
    font-size: 0.82rem;
  }

  .sidebar-backdrop {
    top: 50px;
  }

  .sidebar {
    position: fixed;
    top: 50px;
    left: 0;
    bottom: 0;
    width: 240px;
    z-index: 1250;
    transform: translateX(-100%);
    box-shadow: 4px 0 20px rgba(15, 23, 42, 0.16);
  }

  .sidebar.mobile-open {
    transform: translateX(0);
  }
}

@media (max-width: 480px) {
  .admin-nav-text {
    display: none;
  }
}
</style>
