import { ref, computed } from "vue";
import {
  APP_MODULES,
  APP_MODULE_MAP,
  createDefaultVisibilityMap
} from "../constants/modules";

const user = ref(null);
const authReady = ref(false);
const authLoading = ref(false);
const moduleVisibility = ref(createDefaultVisibilityMap());
const layoutUpdatedAt = ref("");
const pendingUsersCount = ref(0);
let fetchMePromise = null;

function applyVisibilityMap(incoming) {
  if (!incoming || typeof incoming !== "object") return;
  const next = createDefaultVisibilityMap();
  for (const mod of APP_MODULES) {
    if (mod.id in incoming) {
      next[mod.id] = Boolean(incoming[mod.id]);
    }
  }
  moduleVisibility.value = next;
}

export function useAuth() {
  const isLoggedIn = computed(() => Boolean(user.value));
  const isAdmin = computed(() => user.value?.role === "admin");
  const isGuest = computed(
    () => Boolean(user.value?.is_guest) || user.value?.role === "guest"
  );
  const canWriteCloud = computed(
    () => Boolean(user.value) && user.value.role !== "guest"
  );

  function isModuleHiddenForPublic(moduleId) {
    return moduleVisibility.value[moduleId] === false;
  }

  function isModuleVisibleToUser(moduleId) {
    const meta = APP_MODULE_MAP[moduleId];
    if (!meta) return true;
    // 遊客無法使用需要寫入資料庫的專屬頁面（如意見回報）
    if (isGuest.value && meta.guestAllowed === false) {
      return false;
    }
    // 管理者永遠可以看到全部功能，方便測試尚未公開的頁面
    if (isAdmin.value) {
      return true;
    }
    return moduleVisibility.value[moduleId] !== false;
  }

  async function fetchMe(force = false) {
    if (authReady.value && !force) return user.value;
    if (fetchMePromise) return fetchMePromise;

    fetchMePromise = (async () => {
      try {
        const res = await fetch("/api/auth/me", { credentials: "same-origin" });
        const data = await res.json();
        user.value = data.authenticated ? data.user : null;
        pendingUsersCount.value =
          data.authenticated && data.user?.role === "admin"
            ? Number(data.pending_users_count || 0)
            : 0;
        if (data.layout_visibility) {
          applyVisibilityMap(data.layout_visibility);
        }
      } catch {
        user.value = null;
        pendingUsersCount.value = 0;
      } finally {
        authReady.value = true;
        fetchMePromise = null;
      }
      return user.value;
    })();

    return fetchMePromise;
  }

  async function fetchLayoutVisibility() {
    try {
      const res = await fetch("/api/layout/visibility", {
        credentials: "same-origin"
      });
      const data = await res.json();
      if (res.ok && data.ok && data.visibility) {
        applyVisibilityMap(data.visibility);
        layoutUpdatedAt.value = data.updated_at || "";
      }
    } catch {
      // ignore
    }
    return moduleVisibility.value;
  }

  function updateModuleVisibility(nextMap, updatedAt = "") {
    applyVisibilityMap(nextMap);
    if (updatedAt) {
      layoutUpdatedAt.value = updatedAt;
    }
  }

  function setPendingUsersCount(count) {
    pendingUsersCount.value = Math.max(0, Number(count) || 0);
  }

  async function login({ username, password, remember_me }) {
    authLoading.value = true;
    try {
      const res = await fetch("/api/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "same-origin",
        body: JSON.stringify({ username, password, remember_me })
      });
      const data = await res.json();
      if (!res.ok || !data.ok) {
        throw new Error(data.error || "登入失敗");
      }
      user.value = data.user;
      pendingUsersCount.value =
        data.user?.role === "admin" ? Number(data.pending_users_count || 0) : 0;
      if (data.layout_visibility) {
        applyVisibilityMap(data.layout_visibility);
      }
      authReady.value = true;
      return data.user;
    } finally {
      authLoading.value = false;
    }
  }

  async function loginAsGuest() {
    authLoading.value = true;
    try {
      const res = await fetch("/api/auth/guest", {
        method: "POST",
        credentials: "same-origin"
      });
      const data = await res.json();
      if (!res.ok || !data.ok) {
        throw new Error(data.error || "無法進入遊客模式");
      }
      user.value = data.user;
      pendingUsersCount.value = 0;
      if (data.layout_visibility) {
        applyVisibilityMap(data.layout_visibility);
      }
      authReady.value = true;
      return data.user;
    } finally {
      authLoading.value = false;
    }
  }

  async function register({
    display_name,
    username,
    password,
    referral_source,
    join_reason
  }) {
    authLoading.value = true;
    try {
      const res = await fetch("/api/auth/register", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "same-origin",
        body: JSON.stringify({
          display_name,
          username,
          password,
          referral_source,
          join_reason
        })
      });
      const data = await res.json();
      if (!res.ok || !data.ok) {
        throw new Error(data.error || "註冊失敗");
      }
      return data;
    } finally {
      authLoading.value = false;
    }
  }

  function updateUser(nextUser) {
    if (!nextUser || typeof nextUser !== "object") return;
    user.value = { ...user.value, ...nextUser };
  }

  async function logout() {
    await fetch("/api/auth/logout", {
      method: "POST",
      credentials: "same-origin"
    });
    user.value = null;
    pendingUsersCount.value = 0;
  }

  return {
    user,
    isLoggedIn,
    isAdmin,
    isGuest,
    canWriteCloud,
    authReady,
    authLoading,
    moduleVisibility,
    layoutUpdatedAt,
    pendingUsersCount,
    isModuleHiddenForPublic,
    isModuleVisibleToUser,
    fetchMe,
    fetchLayoutVisibility,
    updateModuleVisibility,
    setPendingUsersCount,
    login,
    loginAsGuest,
    register,
    updateUser,
    logout
  };
}
