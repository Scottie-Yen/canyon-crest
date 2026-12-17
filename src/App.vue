<script setup>
import { ref, onMounted, onBeforeUnmount } from "vue";
import { RouterLink, RouterView, useRoute } from "vue-router";

// 取得目前的路由資訊，用來判斷左側選單哪一項要亮底色
const route = useRoute();

// 電腦版：控制左側選單折疊（240px <-> 68px）
const isCollapsed = ref(false);

// 手機版：控制抽屜選單開關（預設完全隱藏）
const isMobile = ref(false);
const isMobileMenuOpen = ref(false);

// 未來只要在這個陣列新增項目，就能不斷擴充左側選單功能
const menuItems = [
  {
    id: "home",
    label: "首頁",
    icon: "🏠",
    to: "/",
    ready: true
  },
  {
    id: "gpx",
    label: "GPX 軌跡工作台",
    icon: "🗺️",
    to: "/gpx",
    ready: true
  },
  {
    id: "topo",
    label: "TOPO 剖面圖",
    icon: "📐",
    to: "/topo",
    ready: true
  },
  {
    id: "sunriver",
    label: "百岳上河行程規劃",
    icon: "⛰️",
    to: "/sunriver",
    ready: true
  }
];

/**
 * 判斷左側選單項目是否為目前正在瀏覽的頁面
 * 只有已啟用（ready）且目前網址與該項目的 to 完全一致時，才回傳 true 套用亮底樣式
 */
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

onMounted(() => {
  checkViewport();
  window.addEventListener("resize", checkViewport);
});

onBeforeUnmount(() => {
  window.removeEventListener("resize", checkViewport);
});
</script>

<template>
  <div class="app-shell">
    <!-- 頂部明亮導覽列 -->
    <header class="topbar">
      <div class="topbar-left">
        <button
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
        <span class="brand-title">CanyonCrest</span>
        <span class="brand-sub">登山・溯溪・溪降 GPX 工具站</span>
      </div>
    </header>

    <!-- 下方主體：左側選單 + 右側動態頁面區 -->
    <div class="workspace-body">
      <!-- 手機版展開抽屜時的背景遮罩 -->
      <div
        v-if="isMobile && isMobileMenuOpen"
        class="sidebar-backdrop"
        @click="isMobileMenuOpen = false"
      ></div>

      <aside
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
            v-for="item in menuItems"
            :key="item.id"
            :to="item.to"
            :title="item.label"
            :class="[
              'menu-item',
              { active: isMenuItemActive(item), disabled: !item.ready }
            ]"
            @click="handleMenuClick(item, $event)"
          >
            <span class="menu-icon">{{ item.icon }}</span>
            <span v-show="isMobile || !isCollapsed" class="menu-text">
              {{ item.label }}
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

/* 可折疊左側欄（電腦版） */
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

.sidebar-section-label {
  font-size: 0.75rem;
  font-weight: 700;
  color: #94a3b8;
  padding: 0 10px 8px;
  letter-spacing: 0.5px;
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

/* 右側內容區可獨立捲動 */
.content-area {
  flex: 1;
  min-width: 0;
  overflow-y: auto;
}

/* 手機版：左側欄改為完全隱藏的覆蓋抽屜，不佔用主畫面寬度 */
@media (max-width: 768px) {
  .topbar {
    height: 50px;
    padding: 0 12px;
  }

  .brand-title {
    font-size: 1.08rem;
  }

  .brand-sub {
    font-size: 0.75rem;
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

@media (max-width: 420px) {
  .brand-sub {
    display: none;
  }
}
</style>
