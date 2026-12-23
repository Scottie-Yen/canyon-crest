<script setup>
import { ref, computed, watch, onMounted, onBeforeUnmount } from "vue";
import { RouterLink } from "vue-router";
import { APP_MODULES } from "../constants/modules";
import { useAuth } from "../composables/useAuth";

const {
  user: currentUser,
  moduleVisibility,
  layoutUpdatedAt,
  fetchLayoutVisibility,
  updateModuleVisibility,
  setPendingUsersCount
} = useAuth();

const activeTab = ref("users"); // "users" | "feedback" | "layout" | "logs"
const permissionSavingId = ref("");

const layoutLoading = ref(false);
const layoutSavingId = ref("");
const layoutNotice = ref("");
let layoutNoticeTimer = null;

const layoutModules = APP_MODULES;
const totalModuleCount = APP_MODULES.length;

const hiddenModuleCount = computed(
  () =>
    layoutModules.filter((m) => moduleVisibility.value?.[m.id] === false).length
);

function showLayoutNotice(msg) {
  layoutNotice.value = msg;
  if (layoutNoticeTimer) clearTimeout(layoutNoticeTimer);
  layoutNoticeTimer = setTimeout(() => {
    layoutNotice.value = "";
    layoutNoticeTimer = null;
  }, 2600);
}

async function loadLayoutVisibility() {
  layoutLoading.value = true;
  try {
    await fetchLayoutVisibility();
  } finally {
    layoutLoading.value = false;
  }
}

async function saveLayoutVisibilityMap(nextMap, savingKey, successMsg) {
  layoutSavingId.value = savingKey;
  errorMsg.value = "";
  try {
    const res = await fetch("/api/admin/layout/visibility", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin",
      body: JSON.stringify({ visibility: nextMap })
    });
    const data = await res.json();
    if (!res.ok || !data.ok) {
      throw new Error(data.error || "更新版面設定失敗");
    }
    updateModuleVisibility(data.visibility || nextMap, data.updated_at || "");
    showLayoutNotice(successMsg);
  } catch (err) {
    errorMsg.value = err.message || "更新版面設定失敗";
  } finally {
    layoutSavingId.value = "";
  }
}

async function toggleModuleVisibility(mod) {
  if (layoutSavingId.value) return;
  const current = moduleVisibility.value[mod.id] !== false;
  const nextVal = !current;
  const nextMap = { ...moduleVisibility.value, [mod.id]: nextVal };
  await saveLayoutVisibilityMap(
    nextMap,
    mod.id,
    nextVal
      ? `已開放「${mod.label}」給一般會員與遊客使用`
      : `已隱藏「${mod.label}」（目前僅管理者可見）`
  );
}

async function setAllModulesVisibility(visible) {
  if (layoutSavingId.value) return;
  const nextMap = {};
  for (const m of APP_MODULES) {
    nextMap[m.id] = visible;
  }
  await saveLayoutVisibilityMap(
    nextMap,
    "__all__",
    visible ? "已開啟全部功能的公開顯示" : "已隱藏全部功能（目前僅管理者可見）"
  );
}

const users = ref([]);
const loading = ref(false);
const errorMsg = ref("");
const filterStatus = ref("all");

const logs = ref([]);
const logsLoading = ref(false);
const logsLastSeenAt = ref("");
const logsMarkingRead = ref(false);
const logsSearch = ref("");
const nicknameOnly = ref(false);

const feedbackReports = ref([]);
const feedbackLoading = ref(false);
const feedbackFilterStatus = ref("all");
const feedbackSearch = ref("");
const feedbackTarget = ref(null);
const feedbackEditStatus = ref("pending");
const feedbackEditReply = ref("");
const feedbackSaving = ref(false);
const feedbackLightboxUrl = ref("");

const resetTarget = ref(null);
const newPassword = ref("");
const resetLoading = ref(false);

const detailTarget = ref(null);
const detailLogs = ref([]);
const detailLogsLoading = ref(false);
const copyNotice = ref("");

const feedbackStatusOptions = [
  { value: "pending", label: "待處理" },
  { value: "resolved", label: "已處理完成（待提案人確認）" },
  { value: "closed", label: "已結案" }
];

const feedbackStatusLabel = {
  pending: "待處理",
  resolved: "已處理完成",
  closed: "已結案"
};

const feedbackPendingCount = computed(
  () => feedbackReports.value.filter((r) => r.status === "pending").length
);

const filteredFeedbackReports = computed(() => {
  const kw = feedbackSearch.value.trim().toLowerCase();
  return feedbackReports.value.filter((r) => {
    if (
      feedbackFilterStatus.value !== "all" &&
      r.status !== feedbackFilterStatus.value
    ) {
      return false;
    }
    if (!kw) return true;
    const hay = [
      r.category === "feature" ? "許願功能" : "問題回報",
      r.subject,
      r.page_name,
      r.feature_name,
      r.content,
      r.reporter_name,
      r.reporter_username,
      r.admin_reply,
      ...(r.messages || []).map((m) => m.content)
    ]
      .join(" ")
      .toLowerCase();
    return hay.includes(kw);
  });
});

const pendingCount = computed(
  () => users.value.filter((u) => u.status === "pending").length
);

watch(pendingCount, (cnt) => {
  setPendingUsersCount(cnt);
});

const permissionCount = computed(() => {
  const counts = { admin: 0, member: 0, guest: 0, rejected: 0 };
  for (const u of users.value) {
    if (u.status === "rejected") {
      counts.rejected += 1;
    } else if (u.status === "approved") {
      if (u.role === "admin") counts.admin += 1;
      else if (u.role === "guest") counts.guest += 1;
      else counts.member += 1;
    }
  }
  return counts;
});

const filteredUsers = computed(() => {
  if (filterStatus.value === "all") return users.value;
  if (filterStatus.value === "pending") {
    return users.value.filter((u) => u.status === "pending");
  }
  if (filterStatus.value === "rejected") {
    return users.value.filter((u) => u.status === "rejected");
  }
  if (filterStatus.value === "admin") {
    return users.value.filter((u) => u.status === "approved" && u.role === "admin");
  }
  if (filterStatus.value === "member") {
    return users.value.filter(
      (u) => u.status === "approved" && (!u.role || u.role === "member")
    );
  }
  if (filterStatus.value === "guest") {
    return users.value.filter((u) => u.status === "approved" && u.role === "guest");
  }
  return users.value;
});

function getUserPermissionKey(u) {
  if (u.status === "pending") return "pending";
  if (u.status === "rejected") return "suspended";
  if (u.role === "admin") return "admin";
  if (u.role === "guest") return "guest";
  return "member";
}

function getUserPermissionBadge(u) {
  if (u.status === "pending") {
    return { label: "待審核", className: "status-pending" };
  }
  if (u.status === "rejected") {
    return { label: "停權", className: "status-rejected" };
  }
  if (u.role === "admin") {
    return { label: "管理員", className: "perm-admin" };
  }
  if (u.role === "guest") {
    return { label: "遊客（唯讀）", className: "perm-guest" };
  }
  return { label: "一般會員", className: "status-approved" };
}

const permissionLabels = {
  admin: "管理員（擁有全部權限與後台管理）",
  member: "一般會員（可查閱、上傳與儲存雲端）",
  guest: "遊客（唯讀・僅供查閱與產出，無法上傳或異動雲端）",
  suspended: "停權（禁止登入系統）"
};

async function handlePermissionSelectChange(u, event) {
  const nextPerm = event.target.value;
  const prevPerm = getUserPermissionKey(u);
  if (!nextPerm || nextPerm === prevPerm || nextPerm === "pending") {
    event.target.value = prevPerm;
    return;
  }

  const label = permissionLabels[nextPerm] || nextPerm;
  if (
    !confirm(
      `確定要將「${u.display_name}（${u.username}）」的權限修改為「${label}」嗎？`
    )
  ) {
    event.target.value = prevPerm;
    return;
  }

  permissionSavingId.value = u.id;
  errorMsg.value = "";
  try {
    const res = await fetch("/api/admin/users/permission", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin",
      body: JSON.stringify({ user_id: u.id, permission: nextPerm })
    });
    const data = await res.json();
    if (!res.ok || !data.ok) {
      alert(data.error || "更新權限失敗");
      event.target.value = prevPerm;
      return;
    }
    await loadUsers();
  } catch {
    alert("連線失敗，請稍後再試");
    event.target.value = prevPerm;
  } finally {
    permissionSavingId.value = "";
  }
}

const nicknameLogCount = computed(
  () => logs.value.filter((l) => l.nickname_changed).length
);
const unreadLogsCount = computed(
  () => logs.value.filter((l) => l.is_unread).length
);
const unreadNicknameLogCount = computed(
  () => logs.value.filter((l) => l.is_unread && l.nickname_changed).length
);

const filteredLogs = computed(() => {
  const kw = logsSearch.value.trim().toLowerCase();
  return logs.value.filter((l) => {
    if (nicknameOnly.value && !l.nickname_changed) return false;
    if (!kw) return true;
    const hay = [
      l.username,
      l.current_display_name,
      l.old_display_name,
      l.new_display_name,
      ...(l.changes || []).map((c) => `${c.label} ${c.old} ${c.new}`)
    ]
      .join(" ")
      .toLowerCase();
    return hay.includes(kw);
  });
});

const statusLabel = {
  pending: "待審核",
  approved: "可登入",
  rejected: "已拒絕/停權"
};

const profileFieldList = [
  { key: "real_name", label: "真實姓名" },
  { key: "gender", label: "性別" },
  { key: "birth_date", label: "出生年月日" },
  { key: "nationality", label: "國籍" },
  { key: "id_number", label: "身分證字號／護照號碼" },
  { key: "email", label: "Email" },
  { key: "phone", label: "手機號碼" },
  { key: "address", label: "聯絡地址", full: true },
  { key: "emergency_contact_name", label: "緊急聯絡人" },
  { key: "emergency_contact_relation", label: "緊急聯絡人關係" },
  { key: "emergency_contact_phone", label: "緊急聯絡人電話" },
  { key: "blood_type", label: "血型" },
  { key: "medical_note", label: "醫療／過敏／病史備註", full: true },
  { key: "safety_note", label: "保險／衛星通訊／留守備註", full: true }
];

function getInitial(name, fallback = "?") {
  const text = String(name || fallback).trim();
  return text ? text.slice(0, 1).toUpperCase() : "?";
}

function formatDevice(ua) {
  if (!ua) return "—";
  const os = /Windows/i.test(ua)
    ? "Windows"
    : /iPhone|iPad/i.test(ua)
      ? "iOS"
      : /Android/i.test(ua)
        ? "Android"
        : /Mac OS X/i.test(ua)
          ? "macOS"
          : /Linux/i.test(ua)
            ? "Linux"
            : "其他裝置";
  const browser = /Edg\//i.test(ua)
    ? "Edge"
    : /Chrome\//i.test(ua)
      ? "Chrome"
      : /Firefox\//i.test(ua)
        ? "Firefox"
        : /Safari\//i.test(ua)
          ? "Safari"
          : "瀏覽器";
  return `${os} / ${browser}`;
}

async function loadUsers() {
  loading.value = true;
  errorMsg.value = "";
  try {
    const res = await fetch("/api/admin/users", { credentials: "same-origin" });
    const data = await res.json();
    if (!res.ok || !data.ok) {
      throw new Error(data.error || "無法讀取會員資料");
    }
    users.value = data.users || [];
    setPendingUsersCount(pendingCount.value);
  } catch (err) {
    errorMsg.value = err.message;
  } finally {
    loading.value = false;
  }
}

async function loadLogs() {
  logsLoading.value = true;
  try {
    const res = await fetch("/api/admin/profile-logs", {
      credentials: "same-origin"
    });
    const data = await res.json();
    if (!res.ok || !data.ok) {
      throw new Error(data.error || "無法讀取異動紀錄");
    }
    logs.value = data.logs || [];
    logsLastSeenAt.value = data.last_seen_at || "";
  } catch (err) {
    errorMsg.value = err.message;
  } finally {
    logsLoading.value = false;
  }
}

async function markLogsAsRead() {
  if (logsMarkingRead.value || unreadLogsCount.value === 0) return;
  logsMarkingRead.value = true;
  errorMsg.value = "";
  try {
    const res = await fetch("/api/admin/profile-logs/mark-read", {
      method: "POST",
      credentials: "same-origin"
    });
    const data = await res.json();
    if (!res.ok || !data.ok) {
      throw new Error(data.error || "標記已讀失敗");
    }
    logsLastSeenAt.value = data.last_seen_at || "";
    logs.value = logs.value.map((item) => ({ ...item, is_unread: false }));
  } catch (err) {
    errorMsg.value = err.message || "標記已讀失敗";
  } finally {
    logsMarkingRead.value = false;
  }
}

async function loadFeedback() {
  feedbackLoading.value = true;
  try {
    const res = await fetch("/api/admin/feedback", {
      credentials: "same-origin"
    });
    const data = await res.json();
    if (!res.ok || !data.ok) {
      throw new Error(data.error || "無法讀取意見回報");
    }
    feedbackReports.value = data.reports || [];
  } catch (err) {
    errorMsg.value = err.message;
  } finally {
    feedbackLoading.value = false;
  }
}

async function refreshAll() {
  await Promise.all([
    loadUsers(),
    loadLogs(),
    loadFeedback(),
    loadLayoutVisibility()
  ]);
}

function openFeedbackModal(report) {
  feedbackTarget.value = report;
  feedbackEditStatus.value = report.status || "pending";
  feedbackEditReply.value = "";
}

function closeFeedbackModal() {
  if (feedbackSaving.value) return;
  feedbackTarget.value = null;
  feedbackEditStatus.value = "pending";
  feedbackEditReply.value = "";
}

async function submitFeedbackUpdate() {
  if (!feedbackTarget.value) return;
  feedbackSaving.value = true;
  try {
    const res = await fetch(
      `/api/admin/feedback/${encodeURIComponent(feedbackTarget.value.id)}`,
      {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        credentials: "same-origin",
        body: JSON.stringify({
          status: feedbackEditStatus.value,
          reply: feedbackEditReply.value
        })
      }
    );
    const data = await res.json();
    if (!res.ok || !data.ok) {
      alert(data.error || "更新意見回報失敗");
      return;
    }
    if (data.report) {
      const idx = feedbackReports.value.findIndex((r) => r.id === data.report.id);
      if (idx !== -1) {
        feedbackReports.value.splice(idx, 1, data.report);
      } else {
        await loadFeedback();
      }
      feedbackTarget.value = data.report;
      feedbackEditStatus.value = data.report.status || "pending";
      feedbackEditReply.value = "";
    } else {
      await loadFeedback();
    }
    feedbackSaving.value = false;
    closeFeedbackModal();
  } catch {
    alert("連線失敗，請稍後再試");
  } finally {
    feedbackSaving.value = false;
  }
}

async function deleteFeedbackReport(report) {
  if (!confirm(`確定要永久刪除「${report.subject}」這筆意見回報嗎？`)) {
    return;
  }
  try {
    const res = await fetch(
      `/api/admin/feedback/${encodeURIComponent(report.id)}`,
      {
        method: "DELETE",
        credentials: "same-origin"
      }
    );
    const data = await res.json();
    if (!res.ok || !data.ok) {
      alert(data.error || "刪除失敗");
      return;
    }
    feedbackReports.value = feedbackReports.value.filter(
      (r) => r.id !== report.id
    );
    if (feedbackTarget.value?.id === report.id) {
      closeFeedbackModal();
    }
  } catch {
    alert("連線失敗，請稍後再試");
  }
}

function handleAdminKeydown(event) {
  if (event.key !== "Escape") return;
  if (feedbackLightboxUrl.value) {
    feedbackLightboxUrl.value = "";
  } else if (feedbackTarget.value) {
    closeFeedbackModal();
  }
}

async function updateStatus(user, nextStatus) {
  const actionName = nextStatus === "approved" ? "同意登入" : "拒絕 / 停權";
  if (
    !confirm(
      `確定要將「${user.display_name}（${user.username}）」設為「${actionName}」嗎？`
    )
  ) {
    return;
  }

  try {
    const res = await fetch("/api/admin/users/status", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin",
      body: JSON.stringify({ user_id: user.id, status: nextStatus })
    });
    const data = await res.json();
    if (!res.ok || !data.ok) {
      alert(data.error || "更新失敗");
      return;
    }
    await loadUsers();
  } catch {
    alert("連線失敗，請稍後再試");
  }
}

function openResetModal(user) {
  resetTarget.value = user;
  newPassword.value = "";
}

function closeResetModal() {
  resetTarget.value = null;
  newPassword.value = "";
}

async function submitResetPassword() {
  if (!resetTarget.value) return;
  if (newPassword.value.length < 8) {
    alert("新密碼至少需要 8 個字元");
    return;
  }

  resetLoading.value = true;
  try {
    const res = await fetch("/api/admin/users/reset-password", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin",
      body: JSON.stringify({
        user_id: resetTarget.value.id,
        new_password: newPassword.value
      })
    });
    const data = await res.json();
    if (!res.ok || !data.ok) {
      alert(data.error || "重設失敗");
      return;
    }
    alert(`已重設「${resetTarget.value.username}」的密碼`);
    closeResetModal();
  } catch {
    alert("連線失敗，請稍後再試");
  } finally {
    resetLoading.value = false;
  }
}

async function openDetailModal(user) {
  detailTarget.value = user;
  detailLogs.value = [];
  copyNotice.value = "";
  detailLogsLoading.value = true;
  try {
    const res = await fetch(
      `/api/admin/profile-logs?user_id=${encodeURIComponent(user.id)}`,
      { credentials: "same-origin" }
    );
    const data = await res.json();
    if (res.ok && data.ok) {
      detailLogs.value = data.logs || [];
    }
  } catch {
    detailLogs.value = [];
  } finally {
    detailLogsLoading.value = false;
  }
}

function openDetailByUserId(userId) {
  const found = users.value.find((u) => u.id === userId);
  if (found) {
    openDetailModal(found);
  }
}

function closeDetailModal() {
  detailTarget.value = null;
  detailLogs.value = [];
  copyNotice.value = "";
}

async function copyProfileText() {
  if (!detailTarget.value) return;
  const u = detailTarget.value;
  const p = u.profile || {};
  const lines = [
    `暱稱：${u.display_name}（@${u.username}）`,
    ...profileFieldList
      .filter((f) => Boolean(p[f.key]))
      .map((f) => `${f.label}：${p[f.key]}`)
  ];
  try {
    await navigator.clipboard.writeText(lines.join("\n"));
    copyNotice.value = "已複製到剪貼簿";
    setTimeout(() => {
      copyNotice.value = "";
    }, 2400);
  } catch {
    copyNotice.value = "複製失敗，請手動選取";
  }
}

onMounted(() => {
  refreshAll();
  document.addEventListener("keydown", handleAdminKeydown);
});

onBeforeUnmount(() => {
  if (layoutNoticeTimer) clearTimeout(layoutNoticeTimer);
  document.removeEventListener("keydown", handleAdminKeydown);
});
</script>

<template>
  <div class="admin-page">
    <div class="admin-header">
      <div>
        <h1 class="page-title">管理者後台</h1>
        <p class="page-sub">
          審核會員註冊、處理使用者意見回報、檢視登山安全聯絡資訊與追蹤異動紀錄
        </p>
      </div>
      <button
        type="button"
        class="btn btn-outline"
        :disabled="loading || logsLoading || feedbackLoading || layoutLoading"
        @click="refreshAll"
      >
        {{
          loading || logsLoading || feedbackLoading || layoutLoading
            ? "載入中..."
            : "重新整理"
        }}
      </button>
    </div>

    <!-- 頂部主頁籤 -->
    <div class="tab-bar">
      <button
        type="button"
        :class="['tab-btn', { active: activeTab === 'users' }]"
        @click="activeTab = 'users'"
      >
        會員管理（{{ users.length }}）
        <span v-if="pendingCount > 0" class="badge-pending">{{ pendingCount }}</span>
      </button>
      <button
        type="button"
        :class="['tab-btn', { active: activeTab === 'feedback' }]"
        @click="activeTab = 'feedback'"
      >
        意見回報（{{ feedbackReports.length }}）
        <span v-if="feedbackPendingCount > 0" class="badge-pending">
          {{ feedbackPendingCount }}
        </span>
      </button>
      <button
        type="button"
        :class="['tab-btn', { active: activeTab === 'layout' }]"
        @click="activeTab = 'layout'"
      >
        版面控制
        <span v-if="hiddenModuleCount > 0" class="badge-nick">
          隱藏 {{ hiddenModuleCount }}
        </span>
      </button>
      <button
        type="button"
        :class="['tab-btn', { active: activeTab === 'logs' }]"
        @click="activeTab = 'logs'"
      >
        資料異動紀錄
        <span v-if="unreadLogsCount > 0" class="badge-pending">
          {{ unreadLogsCount }}
        </span>
        <span v-if="unreadNicknameLogCount > 0" class="badge-nick">
          改名 {{ unreadNicknameLogCount }}
        </span>
      </button>
    </div>

    <p v-if="errorMsg" class="error-banner">{{ errorMsg }}</p>

    <!-- 分頁一：會員管理 -->
    <template v-if="activeTab === 'users'">
      <div class="filter-bar">
        <button
          type="button"
          :class="['filter-btn', { active: filterStatus === 'all' }]"
          @click="filterStatus = 'all'"
        >
          全部（{{ users.length }}）
        </button>
        <button
          type="button"
          :class="['filter-btn', { active: filterStatus === 'pending' }]"
          @click="filterStatus = 'pending'"
        >
          待審核
          <span v-if="pendingCount > 0" class="badge-pending">{{ pendingCount }}</span>
        </button>
        <button
          type="button"
          :class="['filter-btn', { active: filterStatus === 'admin' }]"
          @click="filterStatus = 'admin'"
        >
          管理員（{{ permissionCount.admin }}）
        </button>
        <button
          type="button"
          :class="['filter-btn', { active: filterStatus === 'member' }]"
          @click="filterStatus = 'member'"
        >
          一般會員（{{ permissionCount.member }}）
        </button>
        <button
          type="button"
          :class="['filter-btn', { active: filterStatus === 'guest' }]"
          @click="filterStatus = 'guest'"
        >
          遊客（{{ permissionCount.guest }}）
        </button>
        <button
          type="button"
          :class="['filter-btn', { active: filterStatus === 'rejected' }]"
          @click="filterStatus = 'rejected'"
        >
          停權（{{ permissionCount.rejected }}）
        </button>
      </div>

      <div class="table-card">
        <div class="table-wrap">
          <table class="user-table">
            <thead>
              <tr>
                <th>權限 / 狀態</th>
                <th>暱稱 / 帳號</th>
                <th>來源與加入理由</th>
                <th>連線 / 追查資訊</th>
                <th>申請時間</th>
                <th>管理操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-if="!loading && filteredUsers.length === 0">
                <td colspan="6" class="empty-cell">目前沒有符合條件的會員資料</td>
              </tr>
              <tr v-for="u in filteredUsers" :key="u.id">
                <td>
                  <span
                    :class="['status-tag', getUserPermissionBadge(u).className]"
                  >
                    {{ getUserPermissionBadge(u).label }}
                  </span>
                  <div v-if="u.is_super_admin" class="super-tag">最高管理者</div>
                </td>
                <td>
                  <div class="user-identity">
                    <img
                      v-if="u.avatar_url"
                      :src="u.avatar_url"
                      :alt="u.display_name"
                      class="row-avatar-img"
                    />
                    <span v-else class="row-avatar-fallback">
                      {{ getInitial(u.display_name, u.username) }}
                    </span>
                    <div class="user-identity-meta">
                      <div class="user-name">{{ u.display_name }}</div>
                      <code class="user-account">{{ u.username }}</code>
                      <div
                        v-if="u.previous_display_names && u.previous_display_names.length"
                        class="prev-nick-tag"
                        :title="`曾使用過的暱稱：${u.previous_display_names.join('、')}`"
                      >
                        曾用暱稱：{{ u.previous_display_names.join("、") }}
                      </div>
                      <div class="user-sub-tags">
                        <span v-if="u.has_profile" class="profile-filled-tag">
                          已填聯絡資料
                        </span>
                        <span
                          v-if="u.profile_change_count > 0"
                          class="profile-log-tag"
                        >
                          異動 {{ u.profile_change_count }} 次
                        </span>
                      </div>
                    </div>
                  </div>
                </td>
                <td class="text-col">
                  <div class="info-line">
                    <span class="info-label">來源：</span>{{ u.referral_source }}
                  </div>
                  <div class="info-line">
                    <span class="info-label">理由：</span>{{ u.join_reason }}
                  </div>
                </td>
                <td class="audit-col">
                  <div class="audit-line">
                    <span class="info-label">註冊 IP：</span>
                    <code>{{ u.register_ip || "—" }}</code>
                    <span v-if="u.register_location" class="loc-tag">
                      {{ u.register_location }}
                    </span>
                  </div>
                  <div
                    class="audit-line"
                    :title="u.register_user_agent || '無裝置紀錄'"
                  >
                    <span class="info-label">註冊裝置：</span>
                    <span>{{ formatDevice(u.register_user_agent) }}</span>
                  </div>
                  <div class="audit-line">
                    <span class="info-label">最後登入：</span>
                    <code>{{ u.last_login_ip || "尚未登入" }}</code>
                    <span v-if="u.last_login_at" class="sub-time">
                      （{{ u.last_login_at }}）
                    </span>
                  </div>
                </td>
                <td class="time-col">{{ u.created_at }}</td>
                <td>
                  <div class="action-group">
                    <template v-if="!u.is_super_admin && u.id !== currentUser?.id">
                      <select
                        class="perm-select"
                        :value="getUserPermissionKey(u)"
                        :disabled="permissionSavingId === u.id"
                        :aria-label="`修改 ${u.display_name} 的權限`"
                        @change="handlePermissionSelectChange(u, $event)"
                      >
                        <option v-if="u.status === 'pending'" value="pending" disabled>
                          待審核（選擇權限）
                        </option>
                        <option value="admin">管理員</option>
                        <option value="member">一般會員</option>
                        <option value="guest">遊客（唯讀）</option>
                        <option value="suspended">停權</option>
                      </select>
                      <button
                        v-if="u.status === 'pending'"
                        type="button"
                        class="btn btn-approve"
                        @click="updateStatus(u, 'approved')"
                      >
                        同意為一般會員
                      </button>
                    </template>
                    <button
                      type="button"
                      class="btn btn-info"
                      @click="openDetailModal(u)"
                    >
                      個人資料／紀錄
                    </button>
                    <button
                      type="button"
                      class="btn btn-outline"
                      @click="openResetModal(u)"
                    >
                      重設密碼
                    </button>
                  </div>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </template>

    <!-- 分頁二：意見回報管理 -->
    <template v-else-if="activeTab === 'feedback'">
      <div class="filter-bar">
        <button
          type="button"
          :class="['filter-btn', { active: feedbackFilterStatus === 'all' }]"
          @click="feedbackFilterStatus = 'all'"
        >
          全部（{{ feedbackReports.length }}）
        </button>
        <button
          type="button"
          :class="['filter-btn', { active: feedbackFilterStatus === 'pending' }]"
          @click="feedbackFilterStatus = 'pending'"
        >
          待處理
          <span v-if="feedbackPendingCount > 0" class="badge-pending">
            {{ feedbackPendingCount }}
          </span>
        </button>
        <button
          type="button"
          :class="['filter-btn', { active: feedbackFilterStatus === 'resolved' }]"
          @click="feedbackFilterStatus = 'resolved'"
        >
          已處理完成
        </button>
        <button
          type="button"
          :class="['filter-btn', { active: feedbackFilterStatus === 'closed' }]"
          @click="feedbackFilterStatus = 'closed'"
        >
          已結案
        </button>
      </div>

      <div class="logs-toolbar">
        <input
          v-model="feedbackSearch"
          type="search"
          class="logs-search-input"
          placeholder="搜尋主題、問題頁面、功能、內容、提案人或管理員回覆..."
        />
      </div>

      <div class="table-card">
        <div class="table-wrap">
          <table class="user-table">
            <thead>
              <tr>
                <th>處理狀態</th>
                <th>提案人</th>
                <th>問題頁面 / 功能</th>
                <th>主題與回報內容</th>
                <th>管理員回覆</th>
                <th>回報時間</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-if="!feedbackLoading && filteredFeedbackReports.length === 0">
                <td colspan="7" class="empty-cell">目前沒有符合條件的意見回報</td>
              </tr>
              <tr v-for="rep in filteredFeedbackReports" :key="rep.id">
                <td>
                  <span :class="['status-tag', `fb-status-${rep.status}`]">
                    {{ feedbackStatusLabel[rep.status] || rep.status }}
                  </span>
                </td>
                <td>
                  <div class="user-identity">
                    <img
                      v-if="rep.reporter_avatar_url"
                      :src="rep.reporter_avatar_url"
                      :alt="rep.reporter_name"
                      class="row-avatar-img"
                    />
                    <span v-else class="row-avatar-fallback">
                      {{ getInitial(rep.reporter_name, rep.reporter_username) }}
                    </span>
                    <div class="user-identity-meta">
                      <div class="user-name">{{ rep.reporter_name }}</div>
                      <code class="user-account">{{ rep.reporter_username }}</code>
                    </div>
                  </div>
                </td>
                <td class="fb-page-col">
                  <div
                    :class="[
                      'fb-cat-badge',
                      rep.category === 'feature' ? 'is-feature' : 'is-bug'
                    ]"
                  >
                    {{ rep.category === "feature" ? "💡 許願功能" : "🛠️ 問題回報" }}
                  </div>
                  <div
                    v-if="rep.page_name && !(rep.category === 'feature' && rep.page_name === '許願功能')"
                    class="fb-chip"
                  >
                    📄 {{ rep.page_name }}
                  </div>
                  <div v-if="rep.feature_name" class="fb-feature-text">
                    ⚙️ {{ rep.feature_name }}
                  </div>
                </td>
                <td class="fb-content-col">
                  <div class="fb-subject">{{ rep.subject }}</div>
                  <div class="fb-body-preview">{{ rep.content }}</div>
                  <div
                    v-if="rep.image_urls && rep.image_urls.length > 0"
                    class="fb-thumbs"
                  >
                    <button
                      v-for="(imgUrl, idx) in rep.image_urls"
                      :key="imgUrl"
                      type="button"
                      class="fb-thumb-btn"
                      :title="`點擊放大第 ${idx + 1} 張照片`"
                      @click="feedbackLightboxUrl = imgUrl"
                    >
                      <img :src="imgUrl" alt="附圖" class="fb-thumb-img" />
                    </button>
                  </div>
                </td>
                <td class="fb-reply-col">
                  <template v-if="rep.messages && rep.messages.length > 0">
                    <div class="fb-thread-count">
                      共 {{ rep.messages.length }} 則對話
                    </div>
                    <div class="fb-reply-preview">
                      <strong>
                        {{
                          rep.messages[rep.messages.length - 1].sender_role === "admin"
                            ? "管理員："
                            : "提案人："
                        }}
                      </strong>
                      {{ rep.messages[rep.messages.length - 1].content }}
                    </div>
                    <div class="sub-time">
                      {{
                        rep.messages[rep.messages.length - 1].created_at ||
                        rep.updated_at
                      }}
                    </div>
                  </template>
                  <span v-else class="detail-empty-val">尚未回覆</span>
                </td>
                <td class="time-col">{{ rep.created_at }}</td>
                <td>
                  <div class="action-group">
                    <button
                      type="button"
                      class="btn btn-approve"
                      @click="openFeedbackModal(rep)"
                    >
                      處理 / 回覆
                    </button>
                    <button
                      type="button"
                      class="btn btn-reject"
                      @click="deleteFeedbackReport(rep)"
                    >
                      刪除
                    </button>
                  </div>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </template>

    <!-- 分頁四：全站個人資料異動紀錄 -->
    <template v-else-if="activeTab === 'logs'">
      <div class="logs-toolbar">
        <input
          v-model="logsSearch"
          type="search"
          class="logs-search-input"
          placeholder="搜尋帳號、目前暱稱、曾用暱稱或修改欄位..."
        />
        <label class="nick-only-toggle">
          <input v-model="nicknameOnly" type="checkbox" />
          <span>只看暱稱變更（{{ nicknameLogCount }}）</span>
        </label>
        <button
          type="button"
          class="btn btn-mark-read"
          :disabled="logsMarkingRead || unreadLogsCount === 0"
          @click="markLogsAsRead"
        >
          {{
            logsMarkingRead
              ? "處理中..."
              : unreadLogsCount > 0
                ? `✓ 全部標為已讀（${unreadLogsCount}）`
                : "✓ 已全部已讀"
          }}
        </button>
      </div>

      <div class="table-card">
        <div class="table-wrap">
          <table class="user-table">
            <thead>
              <tr>
                <th>異動時間</th>
                <th>會員</th>
                <th>異動項目與前後對照</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-if="!logsLoading && filteredLogs.length === 0">
                <td colspan="4" class="empty-cell">目前尚無符合條件的異動紀錄</td>
              </tr>
              <tr
                v-for="log in filteredLogs"
                :key="log.id"
                :class="{ 'row-unread': log.is_unread }"
              >
                <td class="time-col">
                  <div class="time-with-badge">
                    <span v-if="log.is_unread" class="badge-unread-new">新</span>
                    <span>{{ log.created_at }}</span>
                  </div>
                </td>
                <td>
                  <div class="user-identity">
                    <img
                      v-if="log.avatar_url"
                      :src="log.avatar_url"
                      :alt="log.current_display_name || log.username"
                      class="row-avatar-img"
                    />
                    <span v-else class="row-avatar-fallback">
                      {{ getInitial(log.current_display_name, log.username) }}
                    </span>
                    <div class="user-identity-meta">
                      <div class="user-name">
                        {{ log.current_display_name || "（已刪除）" }}
                      </div>
                      <code class="user-account">{{ log.username }}</code>
                    </div>
                  </div>
                </td>
                <td>
                  <div v-if="log.nickname_changed" class="nick-change-banner">
                    暱稱變更：<strong>{{ log.old_display_name }}</strong>
                    <span class="diff-arrow">→</span>
                    <strong>{{ log.new_display_name }}</strong>
                  </div>
                  <ul class="diff-list">
                    <li
                      v-for="(ch, idx) in log.changes"
                      :key="`${log.id}-${idx}`"
                      :class="['diff-item', { 'diff-item-nick': ch.field === 'display_name' }]"
                    >
                      <span class="diff-label">{{ ch.label }}：</span>
                      <span class="diff-old">{{ ch.old || "（未填）" }}</span>
                      <span class="diff-arrow">→</span>
                      <span class="diff-new">{{ ch.new || "（已清空）" }}</span>
                    </li>
                  </ul>
                </td>
                <td>
                  <button
                    type="button"
                    class="btn btn-outline"
                    @click="openDetailByUserId(log.user_id)"
                  >
                    檢視會員
                  </button>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </template>

    <!-- 分頁三：版面控制（決定哪些功能對一般會員與遊客開放顯示） -->
    <template v-else-if="activeTab === 'layout'">
      <div class="layout-control-card">
        <div class="layout-control-head">
          <div>
            <h2 class="layout-control-title">功能顯示版面控制</h2>
            <p class="layout-control-desc">
              關閉顯示的功能將從一般會員與遊客的左側選單及首頁隱藏，且無法直接輸入網址進入；
              <strong>管理者帳號仍可看到全部功能</strong>並繼續進行開發與測試。
            </p>
          </div>
          <div class="layout-bulk-btns">
            <button
              type="button"
              class="btn btn-outline"
              :disabled="Boolean(layoutSavingId) || hiddenModuleCount === 0"
              @click="setAllModulesVisibility(true)"
            >
              全部顯示
            </button>
            <button
              type="button"
              class="btn btn-outline"
              :disabled="Boolean(layoutSavingId) || hiddenModuleCount === totalModuleCount"
              @click="setAllModulesVisibility(false)"
            >
              全部隱藏
            </button>
          </div>
        </div>

        <div class="layout-meta-row">
          <span class="layout-summary-text">
            目前對外開放
            <strong>{{ totalModuleCount - hiddenModuleCount }} / {{ totalModuleCount }}</strong>
            個功能
            <template v-if="layoutUpdatedAt">
              ・最後更新：{{ layoutUpdatedAt }}
            </template>
          </span>
          <span v-if="layoutNotice" class="layout-notice-pill">
            ✅ {{ layoutNotice }}
          </span>
        </div>

        <div class="layout-module-list">
          <div
            v-for="mod in layoutModules"
            :key="mod.id"
            :class="[
              'layout-module-row',
              { 'is-hidden': moduleVisibility?.[mod.id] === false }
            ]"
          >
            <div class="layout-module-info">
              <div class="layout-module-title-row">
                <span class="layout-mod-icon">{{ mod.icon }}</span>
                <strong class="layout-mod-name">{{ mod.label }}</strong>
                <code class="layout-mod-path">{{ mod.to }}</code>
                <span
                  :class="[
                    'status-tag',
                    moduleVisibility?.[mod.id] === false
                      ? 'layout-status-hidden'
                      : 'layout-status-visible'
                  ]"
                >
                  {{
                    moduleVisibility?.[mod.id] === false
                      ? "已隱藏（僅管理者可見）"
                      : "公開顯示中"
                  }}
                </span>
                <span v-if="mod.guestAllowed === false" class="layout-member-tag">
                  僅限正式會員
                </span>
              </div>
              <p class="layout-mod-desc">{{ mod.desc }}</p>
            </div>

            <div class="layout-module-controls">
              <RouterLink :to="mod.to" class="btn btn-outline layout-test-link">
                前往測試 ↗
              </RouterLink>
              <button
                type="button"
                role="switch"
                :aria-checked="moduleVisibility?.[mod.id] !== false"
                :aria-label="`切換「${mod.label}」對外顯示狀態`"
                :disabled="Boolean(layoutSavingId)"
                :class="[
                  'layout-switch',
                  { on: moduleVisibility?.[mod.id] !== false }
                ]"
                @click="toggleModuleVisibility(mod)"
              >
                <span class="layout-switch-thumb"></span>
              </button>
            </div>
          </div>
        </div>
      </div>
    </template>

    <p class="security-note">
      安全機制說明：所有會員密碼均以 PBKDF2-SHA256
      單向雜湊保存，不留存明碼；個人安全通報資料與異動紀錄僅限管理者於本頁查閱。
    </p>

    <!-- 會員個人資料與異動紀錄彈窗 -->
    <div
      v-if="detailTarget"
      class="adm-modal-backdrop"
      @mousedown.self="closeDetailModal"
    >
      <div class="adm-modal-card adm-modal-wide">
        <div class="detail-modal-head">
          <div class="detail-user-header">
            <img
              v-if="detailTarget.avatar_url"
              :src="detailTarget.avatar_url"
              :alt="detailTarget.display_name"
              class="detail-avatar-img"
            />
            <span v-else class="detail-avatar-fallback">
              {{ getInitial(detailTarget.display_name, detailTarget.username) }}
            </span>
            <div>
              <h2 class="modal-title detail-title">
                {{ detailTarget.display_name }}
                <code class="user-account">@{{ detailTarget.username }}</code>
              </h2>
              <div
                v-if="detailTarget.previous_display_names?.length"
                class="prev-nick-tag"
              >
                曾用暱稱：{{ detailTarget.previous_display_names.join("、") }}
              </div>
            </div>
          </div>
          <button
            type="button"
            class="close-x-btn"
            aria-label="關閉"
            @click="closeDetailModal"
          >
            ✕
          </button>
        </div>

        <div class="detail-modal-body">
          <div class="detail-section-head">
            <h3 class="detail-section-title">個人聯絡與登山安全資料</h3>
            <div class="copy-row">
              <span v-if="copyNotice" class="copy-notice">{{ copyNotice }}</span>
              <button
                v-if="detailTarget.has_profile"
                type="button"
                class="btn btn-outline"
                @click="copyProfileText"
              >
                複製通報／保險資料
              </button>
            </div>
          </div>

          <div v-if="!detailTarget.has_profile" class="detail-empty-box">
            此會員尚未填寫額外的個人聯絡或緊急通報資料。
          </div>

          <div v-else class="detail-grid">
            <div
              v-for="field in profileFieldList"
              :key="field.key"
              :class="['detail-item', { 'detail-item-full': field.full }]"
            >
              <span class="detail-label">{{ field.label }}</span>
              <span
                :class="[
                  'detail-value',
                  { 'detail-empty-val': !detailTarget.profile?.[field.key] }
                ]"
              >
                {{ detailTarget.profile?.[field.key] || "未填寫" }}
              </span>
            </div>
          </div>

          <div class="detail-section-head detail-logs-head">
            <h3 class="detail-section-title">
              資料異動紀錄（{{ detailLogs.length }} 筆）
            </h3>
          </div>

          <div v-if="detailLogsLoading" class="detail-empty-box">
            載入異動紀錄中...
          </div>
          <div v-else-if="detailLogs.length === 0" class="detail-empty-box">
            此會員目前沒有任何個人資料或暱稱修改紀錄。
          </div>
          <div v-else class="detail-log-list">
            <div
              v-for="log in detailLogs"
              :key="log.id"
              class="detail-log-card"
            >
              <div class="detail-log-time">
                <span>{{ log.created_at }}</span>
                <span v-if="log.nickname_changed" class="badge-nick">
                  暱稱變更
                </span>
              </div>
              <ul class="diff-list">
                <li
                  v-for="(ch, idx) in log.changes"
                  :key="`${log.id}-${idx}`"
                  :class="['diff-item', { 'diff-item-nick': ch.field === 'display_name' }]"
                >
                  <span class="diff-label">{{ ch.label }}：</span>
                  <span class="diff-old">{{ ch.old || "（未填）" }}</span>
                  <span class="diff-arrow">→</span>
                  <span class="diff-new">{{ ch.new || "（已清空）" }}</span>
                </li>
              </ul>
            </div>
          </div>
        </div>
      </div>
    </div>

    <!-- 意見回報處理與回覆彈窗 -->
    <div
      v-if="feedbackTarget"
      class="adm-modal-backdrop"
      @mousedown.self="closeFeedbackModal"
    >
      <div class="adm-modal-card adm-modal-wide">
        <div class="detail-modal-head">
          <div class="detail-user-header">
            <img
              v-if="feedbackTarget.reporter_avatar_url"
              :src="feedbackTarget.reporter_avatar_url"
              :alt="feedbackTarget.reporter_name"
              class="detail-avatar-img"
            />
            <span v-else class="detail-avatar-fallback">
              {{ getInitial(feedbackTarget.reporter_name, feedbackTarget.reporter_username) }}
            </span>
            <div>
              <h2 class="modal-title detail-title">
                {{ feedbackTarget.subject }}
              </h2>
              <div class="sub-time">
                提案人：{{ feedbackTarget.reporter_name }}（@{{ feedbackTarget.reporter_username }}） · {{ feedbackTarget.created_at }}
              </div>
            </div>
          </div>
          <button
            type="button"
            class="close-x-btn"
            aria-label="關閉"
            @click="closeFeedbackModal"
          >
            ✕
          </button>
        </div>

        <div class="detail-modal-body">
          <div class="fb-modal-meta">
            <span
              :class="[
                'fb-cat-badge',
                feedbackTarget.category === 'feature' ? 'is-feature' : 'is-bug'
              ]"
            >
              {{ feedbackTarget.category === "feature" ? "💡 許願功能" : "🛠️ 問題回報" }}
            </span>
            <span
              v-if="
                feedbackTarget.page_name &&
                !(feedbackTarget.category === 'feature' && feedbackTarget.page_name === '許願功能')
              "
              class="fb-chip"
            >
              📄 {{ feedbackTarget.category === "feature" ? "相關頁面" : "頁面" }}：{{ feedbackTarget.page_name }}
            </span>
            <span v-if="feedbackTarget.feature_name" class="fb-chip">
              ⚙️ 功能：{{ feedbackTarget.feature_name }}
            </span>
          </div>

          <div class="fb-modal-content-box">
            <div class="detail-label">
              {{ feedbackTarget.category === "feature" ? "許願功能說明" : "問題詳細內容" }}
            </div>
            <div class="fb-modal-content-text">{{ feedbackTarget.content }}</div>
          </div>

          <div
            v-if="feedbackTarget.image_urls && feedbackTarget.image_urls.length > 0"
            class="fb-modal-photos"
          >
            <div class="detail-label">
              夾帶照片（{{ feedbackTarget.image_urls.length }} 張，點擊可放大）
            </div>
            <div class="fb-thumbs">
              <button
                v-for="(imgUrl, idx) in feedbackTarget.image_urls"
                :key="imgUrl"
                type="button"
                class="fb-thumb-btn fb-thumb-lg"
                :title="`放大檢視第 ${idx + 1} 張照片`"
                @click="feedbackLightboxUrl = imgUrl"
              >
                <img :src="imgUrl" alt="回報附圖" class="fb-thumb-img" />
              </button>
            </div>
          </div>

          <!-- 既有對話紀錄串（可持續疊加） -->
          <div
            v-if="feedbackTarget.messages && feedbackTarget.messages.length > 0"
            class="fb-modal-thread"
          >
            <div class="detail-label">
              處理對話紀錄（共 {{ feedbackTarget.messages.length }} 則）
            </div>
            <div class="fb-thread-list">
              <div
                v-for="msg in feedbackTarget.messages"
                :key="msg.id"
                :class="[
                  'fb-thread-item',
                  msg.action === 'user_confirm_resolved'
                    ? 'is-resolved'
                    : msg.sender_role === 'admin'
                      ? 'is-admin'
                      : 'is-user'
                ]"
              >
                <div class="fb-thread-head">
                  <span class="fb-thread-who">
                    {{
                      msg.action === "user_confirm_resolved"
                        ? "✅ 提案人確認已解決"
                        : msg.sender_role === "admin"
                          ? `🛡️ 管理員（${msg.sender_name}）`
                          : `👤 提案人（${msg.sender_name}）`
                    }}
                  </span>
                  <span class="sub-time">{{ msg.created_at }}</span>
                </div>
                <div class="fb-thread-body">{{ msg.content }}</div>
              </div>
            </div>
          </div>

          <form class="fb-admin-form" @submit.prevent="submitFeedbackUpdate">
            <label class="modal-label" for="fbAdminStatus">處理狀態</label>
            <select
              id="fbAdminStatus"
              v-model="feedbackEditStatus"
              class="modal-input"
              :disabled="feedbackSaving"
            >
              <option
                v-for="opt in feedbackStatusOptions"
                :key="opt.value"
                :value="opt.value"
              >
                {{ opt.label }}
              </option>
            </select>

            <label class="modal-label" for="fbAdminReply">
              新增管理員回覆（會疊加到上方對話紀錄，不會覆蓋先前訊息；只改狀態可留空）
            </label>
            <textarea
              id="fbAdminReply"
              v-model="feedbackEditReply"
              rows="4"
              maxlength="3000"
              class="modal-textarea"
              :disabled="feedbackSaving"
              placeholder="例如：已修正這個問題，請再幫我測試看看功能有沒有正常，確認沒問題可按「已解決」結案！"
            ></textarea>

            <div class="modal-actions">
              <button
                type="button"
                class="btn btn-outline"
                :disabled="feedbackSaving"
                @click="closeFeedbackModal"
              >
                取消
              </button>
              <button
                type="submit"
                class="btn btn-approve"
                :disabled="feedbackSaving"
              >
                {{ feedbackSaving ? "儲存中..." : "送出狀態與回覆" }}
              </button>
            </div>
          </form>
        </div>
      </div>
    </div>

    <!-- 意見回報照片放大預覽 -->
    <div
      v-if="feedbackLightboxUrl"
      class="adm-lightbox-backdrop"
      @click.self="feedbackLightboxUrl = ''"
    >
      <div class="adm-lightbox-inner">
        <button
          type="button"
          class="adm-lightbox-close"
          aria-label="關閉預覽"
          @click="feedbackLightboxUrl = ''"
        >
          ✕
        </button>
        <img :src="feedbackLightboxUrl" alt="回報附圖原圖" class="adm-lightbox-img" />
      </div>
    </div>

    <!-- 重設密碼彈窗 -->
    <div
      v-if="resetTarget"
      class="adm-modal-backdrop"
      @mousedown.self="closeResetModal"
    >
      <div class="adm-modal-card">
        <h2 class="modal-title">
          重設密碼：{{ resetTarget.display_name }}（{{ resetTarget.username }}）
        </h2>
        <form @submit.prevent="submitResetPassword">
          <label class="modal-label" for="newPw">輸入新密碼（至少 8 碼）</label>
          <input
            id="newPw"
            v-model="newPassword"
            type="text"
            required
            minlength="8"
            maxlength="128"
            class="modal-input"
            placeholder="請輸入新密碼"
          />
          <div class="modal-actions">
            <button
              type="button"
              class="btn btn-outline"
              @click="closeResetModal"
            >
              取消
            </button>
            <button
              type="submit"
              class="btn btn-approve"
              :disabled="resetLoading"
            >
              {{ resetLoading ? "處理中..." : "確認重設" }}
            </button>
          </div>
        </form>
      </div>
    </div>
  </div>
</template>

<style scoped>
.admin-page {
  max-width: 1240px;
  margin: 0 auto;
  padding: 24px 20px 44px;
}

.admin-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
  margin-bottom: 16px;
}

.page-title {
  margin: 0;
  font-size: 1.4rem;
  font-weight: 800;
  color: #0f172a;
}

.page-sub {
  margin: 4px 0 0;
  font-size: 0.875rem;
  color: #64748b;
}

.tab-bar {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  border-bottom: 1px solid #e2e8f0;
  padding-bottom: 12px;
  margin-bottom: 16px;
}

.tab-btn {
  padding: 8px 16px;
  border-radius: 10px;
  border: 1px solid #cbd5e1;
  background-color: #ffffff;
  color: #475569;
  font-size: 0.88rem;
  font-weight: 700;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  gap: 7px;
  transition: background-color 0.15s, border-color 0.15s, color 0.15s;
}

.tab-btn.active {
  background-color: #0f172a;
  border-color: #0f172a;
  color: #ffffff;
}

.filter-bar {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 16px;
}

.filter-btn {
  padding: 7px 14px;
  border-radius: 999px;
  border: 1px solid #cbd5e1;
  background-color: #ffffff;
  color: #475569;
  font-size: 0.85rem;
  font-weight: 600;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.filter-btn.active {
  background-color: #0284c7;
  border-color: #0284c7;
  color: #ffffff;
}

.badge-pending {
  background-color: #ef4444;
  color: #ffffff;
  font-size: 0.72rem;
  padding: 1px 7px;
  border-radius: 999px;
}

.badge-nick {
  background-color: #fef3c7;
  color: #b45309;
  font-size: 0.72rem;
  font-weight: 700;
  padding: 2px 7px;
  border-radius: 999px;
}

.logs-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
  margin-bottom: 14px;
}

.logs-search-input {
  flex: 1;
  min-width: 240px;
  padding: 8px 12px;
  border-radius: 8px;
  border: 1px solid #cbd5e1;
  font-size: 0.88rem;
  background-color: #ffffff;
}

.logs-search-input:focus {
  outline: none;
  border-color: #0284c7;
}

.nick-only-toggle {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 0.86rem;
  font-weight: 600;
  color: #334155;
  cursor: pointer;
  user-select: none;
}

.error-banner {
  padding: 10px 14px;
  border-radius: 8px;
  background-color: #fef2f2;
  border: 1px solid #fecaca;
  color: #b91c1c;
  font-size: 0.9rem;
}

.table-card {
  background-color: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  overflow: hidden;
  box-shadow: 0 4px 12px rgba(15, 23, 42, 0.04);
}

.table-wrap {
  overflow-x: auto;
}

.user-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 0.86rem;
}

.user-table th {
  text-align: left;
  padding: 12px 14px;
  background-color: #f8fafc;
  border-bottom: 1px solid #e2e8f0;
  color: #475569;
  font-weight: 700;
  white-space: nowrap;
}

.user-table td {
  padding: 12px 14px;
  border-bottom: 1px solid #f1f5f9;
  vertical-align: top;
  color: #1e293b;
}

.empty-cell {
  text-align: center;
  color: #94a3b8;
  padding: 32px !important;
}

.status-tag {
  display: inline-block;
  padding: 3px 9px;
  border-radius: 999px;
  font-size: 0.78rem;
  font-weight: 700;
  white-space: nowrap;
}

.status-pending {
  background-color: #fef3c7;
  color: #b45309;
}

.status-approved {
  background-color: #dcfce7;
  color: #15803d;
}

.status-rejected {
  background-color: #fee2e2;
  color: #b91c1c;
}

.super-tag {
  margin-top: 4px;
  font-size: 0.72rem;
  font-weight: 700;
  color: #0284c7;
}

.user-identity {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  min-width: 170px;
}

.row-avatar-img,
.row-avatar-fallback {
  width: 34px;
  height: 34px;
  border-radius: 999px;
  flex-shrink: 0;
  margin-top: 2px;
}

.row-avatar-img {
  object-fit: cover;
  display: block;
  border: 1px solid #e2e8f0;
  background-color: #f1f5f9;
}

.row-avatar-fallback {
  background-color: #0284c7;
  color: #ffffff;
  font-size: 0.85rem;
  font-weight: 800;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}

.user-identity-meta {
  min-width: 0;
}

.user-name {
  font-weight: 700;
  color: #0f172a;
}

.user-account {
  display: inline-block;
  margin-top: 2px;
  font-size: 0.78rem;
  color: #475569;
  background-color: #f1f5f9;
  padding: 1px 6px;
  border-radius: 4px;
}

.prev-nick-tag {
  margin-top: 5px;
  display: inline-block;
  font-size: 0.74rem;
  font-weight: 700;
  color: #b45309;
  background-color: #fef3c7;
  border: 1px solid #fde68a;
  padding: 2px 7px;
  border-radius: 6px;
  line-height: 1.35;
}

.user-sub-tags {
  margin-top: 5px;
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}

.profile-filled-tag {
  font-size: 0.72rem;
  font-weight: 600;
  color: #0369a1;
  background-color: #e0f2fe;
  padding: 1px 6px;
  border-radius: 4px;
}

.profile-log-tag {
  font-size: 0.72rem;
  font-weight: 600;
  color: #475569;
  background-color: #f1f5f9;
  padding: 1px 6px;
  border-radius: 4px;
}

.text-col {
  min-width: 190px;
  max-width: 260px;
  white-space: pre-wrap;
  word-break: break-word;
  line-height: 1.5;
}

.audit-col {
  min-width: 210px;
  font-size: 0.8rem;
  line-height: 1.65;
}

.info-line,
.audit-line {
  margin-bottom: 3px;
}

.info-label {
  color: #64748b;
  font-weight: 600;
}

.audit-col code {
  background-color: #f1f5f9;
  color: #0f172a;
  padding: 1px 5px;
  border-radius: 4px;
  font-size: 0.78rem;
}

.loc-tag {
  margin-left: 4px;
  color: #0369a1;
  background-color: #e0f2fe;
  padding: 1px 6px;
  border-radius: 4px;
  font-size: 0.74rem;
  font-weight: 600;
}

.sub-time {
  color: #64748b;
  font-size: 0.75rem;
}

.time-col {
  white-space: nowrap;
  color: #64748b;
  font-size: 0.8rem;
}

.time-with-badge {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.badge-unread-new {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  padding: 1px 6px;
  border-radius: 999px;
  background-color: #0284c7;
  color: #ffffff;
  font-size: 0.7rem;
  font-weight: 700;
  line-height: 1.3;
}

.row-unread td {
  background-color: #f0f9ff;
}

.btn-mark-read {
  background-color: #0284c7;
  color: #ffffff;
  border: 1px solid #0284c7;
  white-space: nowrap;
}

.btn-mark-read:hover:not(:disabled) {
  background-color: #0369a1;
  border-color: #0369a1;
}

.btn-mark-read:disabled {
  background-color: #f1f5f9;
  color: #94a3b8;
  border-color: #e2e8f0;
  cursor: not-allowed;
}

.action-group {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.btn {
  padding: 6px 11px;
  border-radius: 7px;
  font-size: 0.8rem;
  font-weight: 600;
  cursor: pointer;
  white-space: nowrap;
  border: 1px solid transparent;
}

.btn-info {
  background-color: #f0f9ff;
  color: #0369a1;
  border-color: #bae6fd;
}

.btn-info:hover {
  background-color: #e0f2fe;
}

.btn-approve {
  background-color: #0284c7;
  color: #ffffff;
}

.btn-approve:hover {
  background-color: #0369a1;
}

.btn-reject {
  background-color: #fff1f2;
  color: #be123c;
  border-color: #fecdd3;
}

.btn-reject:hover {
  background-color: #ffe4e6;
}

.btn-outline {
  background-color: #ffffff;
  color: #334155;
  border-color: #cbd5e1;
}

.btn-outline:hover {
  background-color: #f1f5f9;
}

.nick-change-banner {
  display: inline-flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 5px;
  background-color: #fffbeb;
  border: 1px solid #fde68a;
  color: #92400e;
  padding: 4px 9px;
  border-radius: 7px;
  font-size: 0.8rem;
  margin-bottom: 6px;
}

.diff-list {
  margin: 0;
  padding-left: 16px;
  display: flex;
  flex-direction: column;
  gap: 3px;
}

.diff-item {
  font-size: 0.82rem;
  line-height: 1.5;
  color: #334155;
  word-break: break-word;
}

.diff-item-nick {
  font-weight: 600;
  color: #92400e;
}

.diff-label {
  font-weight: 700;
  color: #475569;
}

.diff-old {
  color: #64748b;
}

.diff-arrow {
  margin: 0 5px;
  color: #94a3b8;
}

.diff-new {
  color: #0f172a;
  font-weight: 600;
}

.security-note {
  margin-top: 14px;
  font-size: 0.82rem;
  color: #64748b;
}

/* 彈窗（z-index 高於 topbar 1300） */
.adm-modal-backdrop {
  position: fixed;
  inset: 0;
  background-color: rgba(15, 23, 42, 0.5);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 20px 16px;
  z-index: 2500;
}

.adm-modal-card {
  width: 100%;
  max-width: 420px;
  max-height: calc(100vh - 48px);
  overflow-y: auto;
  background-color: #ffffff;
  border-radius: 14px;
  padding: 22px;
  box-shadow: 0 18px 40px rgba(15, 23, 42, 0.24);
}

.adm-modal-wide {
  max-width: 720px;
  padding: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.detail-modal-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  padding: 18px 22px;
  border-bottom: 1px solid #e2e8f0;
  background-color: #f8fafc;
}

.detail-user-header {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 0;
}

.detail-avatar-img,
.detail-avatar-fallback {
  width: 48px;
  height: 48px;
  border-radius: 999px;
  flex-shrink: 0;
}

.detail-avatar-img {
  object-fit: cover;
  border: 1px solid #cbd5e1;
}

.detail-avatar-fallback {
  background-color: #0284c7;
  color: #ffffff;
  font-size: 1.15rem;
  font-weight: 800;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}

.detail-title {
  margin: 0;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.close-x-btn {
  border: 1px solid #cbd5e1;
  background-color: #ffffff;
  color: #475569;
  width: 32px;
  height: 32px;
  border-radius: 8px;
  cursor: pointer;
  font-size: 0.9rem;
  flex-shrink: 0;
}

.close-x-btn:hover {
  background-color: #f1f5f9;
  color: #0f172a;
}

.detail-modal-body {
  padding: 18px 22px 24px;
  overflow-y: auto;
}

.detail-section-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 12px;
}

.detail-logs-head {
  margin-top: 22px;
}

.detail-section-title {
  margin: 0;
  font-size: 0.96rem;
  font-weight: 800;
  color: #0f172a;
}

.copy-row {
  display: flex;
  align-items: center;
  gap: 8px;
}

.copy-notice {
  font-size: 0.78rem;
  font-weight: 600;
  color: #15803d;
}

.detail-empty-box {
  background-color: #f8fafc;
  border: 1px dashed #cbd5e1;
  border-radius: 10px;
  padding: 16px;
  text-align: center;
  font-size: 0.85rem;
  color: #64748b;
}

.detail-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px 14px;
  background-color: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  padding: 14px;
}

.detail-item {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.detail-item-full {
  grid-column: 1 / -1;
}

.detail-label {
  font-size: 0.75rem;
  font-weight: 700;
  color: #64748b;
}

.detail-value {
  font-size: 0.88rem;
  color: #0f172a;
  white-space: pre-wrap;
  word-break: break-word;
}

.detail-empty-val {
  color: #94a3b8;
}

.detail-log-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.detail-log-card {
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  padding: 11px 14px;
  background-color: #ffffff;
}

.detail-log-time {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.78rem;
  font-weight: 700;
  color: #64748b;
  margin-bottom: 6px;
}

.modal-title {
  margin: 0 0 14px;
  font-size: 1.05rem;
  color: #0f172a;
}

.modal-label {
  display: block;
  font-size: 0.85rem;
  font-weight: 600;
  color: #334155;
  margin-bottom: 6px;
}

.modal-input {
  width: 100%;
  padding: 10px 12px;
  border-radius: 8px;
  border: 1px solid #cbd5e1;
  font-size: 0.95rem;
  box-sizing: border-box;
  margin-bottom: 16px;
}

.modal-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}

.fb-status-pending {
  background-color: #fef3c7;
  color: #b45309;
}

.fb-status-in_progress {
  background-color: #e0f2fe;
  color: #0369a1;
}

.fb-status-resolved {
  background-color: #dcfce7;
  color: #15803d;
}

.fb-status-closed {
  background-color: #f1f5f9;
  color: #475569;
}

.fb-page-col {
  min-width: 150px;
}

.fb-chip {
  display: inline-block;
  font-size: 0.76rem;
  font-weight: 700;
  color: #334155;
  background-color: #f1f5f9;
  padding: 2px 8px;
  border-radius: 6px;
}

.fb-feature-text {
  margin-top: 5px;
  font-size: 0.8rem;
  color: #475569;
  word-break: break-word;
}

.fb-content-col {
  min-width: 240px;
  max-width: 340px;
}

.fb-subject {
  font-weight: 800;
  color: #0f172a;
  margin-bottom: 4px;
  word-break: break-word;
}

.fb-body-preview {
  font-size: 0.82rem;
  color: #334155;
  white-space: pre-wrap;
  word-break: break-word;
  line-height: 1.5;
  max-height: 96px;
  overflow-y: auto;
}

.fb-thumbs {
  margin-top: 8px;
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.fb-thumb-btn {
  padding: 0;
  width: 54px;
  height: 54px;
  border: 1px solid #cbd5e1;
  border-radius: 6px;
  overflow: hidden;
  background-color: #f8fafc;
  cursor: zoom-in;
}

.fb-thumb-lg {
  width: 84px;
  height: 84px;
}

.fb-thumb-img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}

.fb-reply-col {
  min-width: 180px;
  max-width: 240px;
}

.fb-reply-preview {
  font-size: 0.82rem;
  color: #0369a1;
  white-space: pre-wrap;
  word-break: break-word;
  line-height: 1.45;
  margin-bottom: 4px;
}

.fb-modal-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 12px;
}

.fb-modal-content-box {
  background-color: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  padding: 12px 14px;
  margin-bottom: 14px;
}

.fb-modal-content-text {
  margin-top: 6px;
  font-size: 0.9rem;
  color: #0f172a;
  white-space: pre-wrap;
  word-break: break-word;
  line-height: 1.6;
}

.fb-modal-photos {
  margin-bottom: 16px;
}

.fb-admin-form {
  border-top: 1px solid #e2e8f0;
  padding-top: 14px;
}

.modal-textarea {
  width: 100%;
  padding: 10px 12px;
  border-radius: 8px;
  border: 1px solid #cbd5e1;
  font-size: 0.9rem;
  font-family: inherit;
  line-height: 1.55;
  box-sizing: border-box;
  resize: vertical;
  margin-bottom: 14px;
}

.modal-textarea:focus {
  outline: none;
  border-color: #0284c7;
}

.adm-lightbox-backdrop {
  position: fixed;
  inset: 0;
  background-color: rgba(15, 23, 42, 0.8);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 20px;
  z-index: 3200;
}

.adm-lightbox-inner {
  position: relative;
  max-width: 92vw;
  max-height: 90vh;
}

.adm-lightbox-img {
  max-width: 92vw;
  max-height: 86vh;
  border-radius: 10px;
  display: block;
}

.adm-lightbox-close {
  position: absolute;
  top: -12px;
  right: -12px;
  width: 34px;
  height: 34px;
  border-radius: 999px;
  border: 2px solid #ffffff;
  background-color: #0f172a;
  color: #ffffff;
  font-size: 0.95rem;
  font-weight: 700;
  cursor: pointer;
}

/* 版面控制分頁 */
.layout-control-card {
  background-color: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  padding: 20px 22px;
  box-shadow: 0 4px 12px rgba(15, 23, 42, 0.04);
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.layout-control-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  flex-wrap: wrap;
  gap: 12px;
}

.layout-control-title {
  margin: 0 0 4px;
  font-size: 1.08rem;
  font-weight: 800;
  color: #0f172a;
}

.layout-control-desc {
  margin: 0;
  font-size: 0.86rem;
  color: #475569;
  line-height: 1.55;
}

.layout-bulk-btns {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}

.layout-meta-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px;
  padding-bottom: 10px;
  border-bottom: 1px solid #f1f5f9;
}

.layout-summary-text {
  font-size: 0.84rem;
  color: #64748b;
}

.layout-notice-pill {
  padding: 4px 10px;
  border-radius: 999px;
  background-color: #ecfdf5;
  border: 1px solid #a7f3d0;
  color: #047857;
  font-size: 0.8rem;
  font-weight: 700;
}

.layout-module-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.layout-module-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px;
  padding: 14px 16px;
  border-radius: 10px;
  border: 1px solid #e2e8f0;
  background-color: #ffffff;
  transition: background-color 0.15s, border-color 0.15s;
}

.layout-module-row.is-hidden {
  background-color: #fffbeb;
  border-color: #fde68a;
}

.layout-module-info {
  flex: 1 1 320px;
  min-width: 0;
}

.layout-module-title-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 4px;
}

.layout-mod-icon {
  font-size: 1.1rem;
}

.layout-mod-name {
  font-size: 0.96rem;
  font-weight: 800;
  color: #0f172a;
}

.layout-mod-path {
  font-size: 0.78rem;
  padding: 2px 6px;
  border-radius: 5px;
  background-color: #f1f5f9;
  color: #475569;
}

.layout-status-visible {
  background-color: #dcfce7;
  color: #166534;
}

.layout-status-hidden {
  background-color: #fef3c7;
  color: #92400e;
}

.layout-member-tag {
  padding: 2px 7px;
  border-radius: 999px;
  background-color: #eef2ff;
  color: #4338ca;
  font-size: 0.72rem;
  font-weight: 700;
}

.layout-mod-desc {
  margin: 0;
  font-size: 0.83rem;
  color: #64748b;
  line-height: 1.45;
}

.layout-module-controls {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-shrink: 0;
}

.layout-test-link {
  text-decoration: none;
  display: inline-flex;
  align-items: center;
}

.layout-switch {
  position: relative;
  width: 48px;
  height: 26px;
  border-radius: 999px;
  border: none;
  background-color: #cbd5e1;
  cursor: pointer;
  padding: 0;
  transition: background-color 0.18s ease;
  flex-shrink: 0;
}

.layout-switch.on {
  background-color: #0284c7;
}

.layout-switch:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}

.layout-switch-thumb {
  position: absolute;
  top: 3px;
  left: 3px;
  width: 20px;
  height: 20px;
  border-radius: 999px;
  background-color: #ffffff;
  box-shadow: 0 1px 3px rgba(15, 23, 42, 0.25);
  transition: transform 0.18s ease;
}

.layout-switch.on .layout-switch-thumb {
  transform: translateX(22px);
}

.perm-admin {
  background-color: #e0e7ff;
  color: #3730a3;
}

.perm-guest {
  background-color: #f1f5f9;
  color: #475569;
  border: 1px solid #cbd5e1;
}

.perm-select {
  height: 30px;
  padding: 0 8px;
  border-radius: 6px;
  border: 1px solid #cbd5e1;
  background-color: #ffffff;
  color: #0f172a;
  font-size: 0.78rem;
  font-weight: 700;
  cursor: pointer;
}

.perm-select:focus {
  outline: none;
  border-color: #0284c7;
  box-shadow: 0 0 0 2px rgba(2, 132, 199, 0.14);
}

.perm-select:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}

.fb-thread-count {
  display: inline-block;
  margin-bottom: 4px;
  padding: 1px 7px;
  border-radius: 999px;
  background-color: #e0f2fe;
  color: #0369a1;
  font-size: 0.72rem;
  font-weight: 700;
}

.fb-modal-thread {
  margin-bottom: 14px;
}

.fb-thread-list {
  margin-top: 6px;
  display: flex;
  flex-direction: column;
  gap: 8px;
  max-height: 240px;
  overflow-y: auto;
  padding-right: 2px;
}

.fb-thread-item {
  border-radius: 8px;
  padding: 9px 12px;
  border: 1px solid #e2e8f0;
}

.fb-thread-item.is-admin {
  background-color: #f0f9ff;
  border-color: #bae6fd;
  border-left: 3px solid #0284c7;
}

.fb-thread-item.is-user {
  background-color: #f8fafc;
  border-color: #cbd5e1;
  border-left: 3px solid #64748b;
}

.fb-thread-item.is-resolved {
  background-color: #f0fdf4;
  border-color: #bbf7d0;
  border-left: 3px solid #16a34a;
}

.fb-thread-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  margin-bottom: 4px;
}

.fb-thread-who {
  font-size: 0.78rem;
  font-weight: 800;
  color: #0f172a;
}

.fb-thread-body {
  font-size: 0.86rem;
  color: #1e293b;
  white-space: pre-wrap;
  word-break: break-word;
  line-height: 1.5;
}

.fb-cat-badge {
  display: inline-flex;
  align-items: center;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 0.74rem;
  font-weight: 700;
  width: fit-content;
  margin-bottom: 4px;
}

.fb-modal-meta .fb-cat-badge {
  margin-bottom: 0;
}

.fb-cat-badge.is-bug {
  background: #f1f5f9;
  color: #475569;
  border: 1px solid #cbd5e1;
}

.fb-cat-badge.is-feature {
  background: #f5f3ff;
  color: #6d28d9;
  border: 1px solid #ddd6fe;
}

@media (max-width: 640px) {
  .admin-page {
    padding: 16px 12px 36px;
  }

  .detail-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
