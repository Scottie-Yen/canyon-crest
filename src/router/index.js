import { createRouter, createWebHistory } from "vue-router";
import HomeView from "../views/HomeView.vue";
import GpxWorkbenchView from "../views/GpxWorkbenchView.vue";
import TopoView from "../views/TopoView.vue";
import SunriverPlannerView from "../views/SunriverPlannerView.vue";
import SegmentStatsView from "../views/SegmentStatsView.vue";
import WeatherView from "../views/WeatherView.vue";
import TechNotesView from "../views/TechNotesView.vue";
import LoginView from "../views/LoginView.vue";
import AdminView from "../views/AdminView.vue";
import ProfileView from "../views/ProfileView.vue";
import FeedbackView from "../views/FeedbackView.vue";
import { useAuth } from "../composables/useAuth";

// 定義各個網址路徑對應要顯示的頁面元件
const routes = [
  {
    path: "/",
    name: "home",
    component: HomeView
  },
  {
    path: "/admin",
    name: "admin",
    component: AdminView,
    meta: { requiresAdmin: true }
  },
  {
    path: "/profile",
    name: "profile",
    component: ProfileView,
    meta: { requiresMember: true }
  },
  {
    path: "/login",
    name: "login",
    component: LoginView,
    meta: { public: true }
  },
  {
    path: "/gpx",
    name: "gpx-workbench",
    component: GpxWorkbenchView,
    meta: { moduleId: "gpx" }
  },
  {
    path: "/topo",
    name: "topo",
    component: TopoView,
    meta: { moduleId: "topo" }
  },
  {
    path: "/sunriver",
    name: "sunriver-planner",
    component: SunriverPlannerView,
    meta: { moduleId: "sunriver" }
  },
  {
    path: "/segments",
    name: "segment-stats",
    component: SegmentStatsView,
    meta: { moduleId: "segments" }
  },
  {
    path: "/weather",
    name: "weather",
    component: WeatherView,
    meta: { moduleId: "weather" }
  },
  {
    path: "/notes",
    name: "tech-notes",
    component: TechNotesView,
    meta: { moduleId: "notes" }
  },
  {
    path: "/feedback",
    name: "feedback",
    component: FeedbackView,
    meta: { moduleId: "feedback", requiresMember: true }
  }
];

// 建立 Vue Router 實例，使用 HTML5 History 模式管理網址切換
const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes
});

router.beforeEach(async (to) => {
  const {
    authReady,
    isLoggedIn,
    isAdmin,
    isGuest,
    isModuleVisibleToUser,
    fetchMe
  } = useAuth();

  // 重新整理或直接貼網址進入時，先向後端確認登入狀態與版面顯示設定
  if (!authReady.value) {
    await fetchMe();
  }

  // 未登入且目標不是公開頁 -> 一律導向 /login（並記住原本想去的網址）
  if (!to.meta.public && !isLoggedIn.value) {
    return {
      path: "/login",
      query: to.fullPath !== "/" ? { redirect: to.fullPath } : undefined
    };
  }

  // 已登入卻進入 /login -> 直接導回首頁
  if (to.path === "/login" && isLoggedIn.value) {
    return { path: "/" };
  }

  // 管理者專屬頁面權限檢查
  if (to.meta.requiresAdmin && !isAdmin.value) {
    return { path: "/" };
  }

  // 正式會員專屬頁面（遊客不可進入個人資訊、意見回報等）
  if (to.meta.requiresMember && isGuest.value) {
    return { path: "/" };
  }

  // 版面功能顯示控制檢查（非管理者無法透過網址進入已隱藏的功能頁）
  if (to.meta.moduleId && !isModuleVisibleToUser(to.meta.moduleId)) {
    return { path: "/" };
  }
});

export default router;
