<script setup>
import { ref, reactive, computed, watch, onMounted, onBeforeUnmount, nextTick } from "vue";
import FeatureHelpModal from "../components/FeatureHelpModal.vue";
import { renderSafeMarkdown, extractNoteImageKeys } from "../utils/markdownRenderer";
import { useAuth } from "../composables/useAuth";

const { isGuest } = useAuth();

const PRESET_CATEGORIES = [
  "溯溪",
  "溪降",
  "繩索技術",
  "山難搜救",
  "登山技巧",
  "裝備整理",
  "練習項目"
];

const UL_STYLE_OPTIONS = [
  { id: "disc", label: "● 圓點清單（自動換層）", prefix: "- " },
  { id: "circle", label: "○ 空心圓清單", prefix: "* " },
  { id: "square", label: "▪ 方塊清單", prefix: "+ " },
  { id: "todo", label: "☐ 待辦核取方塊", prefix: "- [ ] " },
  { id: "done", label: "☑ 已完成項目", prefix: "- [x] " }
];

const OL_STYLE_OPTIONS = [
  { id: "decimal", label: "1. 2. 3. 阿拉伯數字" },
  { id: "lower_alpha", label: "a. b. c. 小寫英文" },
  { id: "upper_alpha", label: "A. B. C. 大寫英文" },
  { id: "paren_num", label: "(1) (2) 括號數字" },
  { id: "chinese", label: "一、二、中文數字" },
  { id: "roman", label: "i. ii. iii. 羅馬數字" }
];

const QUOTE_COLOR_OPTIONS = [
  { id: "blue", label: "藍色・重點資訊", tag: "", swatch: "#0284c7", placeholder: "重點整理內容" },
  { id: "red", label: "紅色・危險／禁止", tag: "[!RED] ", swatch: "#dc2626", placeholder: "危險警告或禁止事項" },
  { id: "yellow", label: "黃色・注意／提醒", tag: "[!YELLOW] ", swatch: "#d97706", placeholder: "安全注意事項" },
  { id: "green", label: "綠色・技巧／正確", tag: "[!GREEN] ", swatch: "#16a34a", placeholder: "正確操作或實用技巧" },
  { id: "purple", label: "紫色・進階／補充", tag: "[!PURPLE] ", swatch: "#7c3aed", placeholder: "補充說明或進階系統" },
  { id: "gray", label: "灰色・一般備註", tag: "[!GRAY] ", swatch: "#64748b", placeholder: "一般引言或備註" }
];

const ZH_NUMS = ["零", "一", "二", "三", "四", "五", "六", "七", "八", "九"];
const ROMAN_LOWER = [
  "",
  "i",
  "ii",
  "iii",
  "iv",
  "v",
  "vi",
  "vii",
  "viii",
  "ix",
  "x",
  "xi",
  "xii",
  "xiii",
  "xiv",
  "xv",
  "xvi",
  "xvii",
  "xviii",
  "xix",
  "xx"
];

function toChineseNumber(n) {
  if (n <= 0) return "一";
  if (n < 10) return ZH_NUMS[n];
  if (n === 10) return "十";
  if (n < 20) return `十${ZH_NUMS[n % 10]}`;
  if (n < 100) {
    const tens = Math.floor(n / 10);
    const ones = n % 10;
    return `${ZH_NUMS[tens]}十${ones ? ZH_NUMS[ones] : ""}`;
  }
  return String(n);
}

function formatOrderedMarker(styleId, oneBasedIndex) {
  const idx = Math.max(1, oneBasedIndex);
  if (styleId === "lower_alpha") {
    return `${String.fromCharCode(97 + ((idx - 1) % 26))}. `;
  }
  if (styleId === "upper_alpha") {
    return `${String.fromCharCode(65 + ((idx - 1) % 26))}. `;
  }
  if (styleId === "paren_num") {
    return `(${idx}) `;
  }
  if (styleId === "chinese") {
    return `${toChineseNumber(idx)}、`;
  }
  if (styleId === "roman") {
    return `${ROMAN_LOWER[idx] || idx}. `;
  }
  return `${idx}. `;
}

function parseChineseNumber(str) {
  const s = String(str || "").trim();
  const idxSingle = ZH_NUMS.indexOf(s);
  if (idxSingle > 0) return idxSingle;
  if (s === "十") return 10;
  if (s.startsWith("十")) {
    const ones = ZH_NUMS.indexOf(s.slice(1));
    return ones > 0 ? 10 + ones : 10;
  }
  const tenPos = s.indexOf("十");
  if (tenPos > 0) {
    const tens = ZH_NUMS.indexOf(s.slice(0, tenPos));
    const onesStr = s.slice(tenPos + 1);
    const ones = onesStr ? ZH_NUMS.indexOf(onesStr) : 0;
    if (tens > 0 && ones >= 0) return tens * 10 + ones;
  }
  return null;
}

const openToolMenu = ref(""); // "" | "ul" | "ol" | "quote"

const VISIBILITY_META = {
  private: { label: "🔒 僅限自己", short: "僅限自己", desc: "只有你自己看得到" },
  shared: { label: "👥 指定可見", short: "指定人員", desc: "僅開放給指定的會員或群組" },
  public: { label: "🌐 公開分享", short: "公開", desc: "所有站內成員與遊客皆可閱讀" }
};

const DRAFT_STORAGE_KEY = "cc_tech_note_draft_v1";

// ===== 全域狀態與提示 =====
const notes = ref([]);
const listLoading = ref(false);
const listError = ref("");

const activeScope = ref("mine"); // "mine" | "shared_with_me" | "public"
const searchKeyword = ref("");
const selectedCategory = ref("all");

const activeNoteId = ref("");
const activeNote = ref(null);
const noteLoading = ref(false);
const noteError = ref("");

const mode = ref("read"); // "read" | "edit"
const editorViewMode = ref("split"); // "write" | "split" | "preview"
const saving = ref(false);
const deletingId = ref("");
const uploadingImage = ref(false);
const uploadingImageProgress = ref("");
const uploadingImageCount = ref({ done: 0, total: 0 });
const editorError = ref("");
const isDragOverEditor = ref(false);

// 手機批次選取圖片前的提醒彈窗（與 GPX 工作台共用 localStorage 偏好）
const PHOTO_TIP_DISMISSED_KEY = "cc_photo_pick_tip_dismissed_v1";
const showNotePhotoTipModal = ref(false);
const dontShowNotePhotoTipAgain = ref(false);

function isNotePhotoTipDismissed() {
  try {
    return localStorage.getItem(PHOTO_TIP_DISMISSED_KEY) === "1";
  } catch {
    return false;
  }
}

function handleOpenNoteImagePicker() {
  if (uploadingImage.value) return;
  if (isNotePhotoTipDismissed()) {
    imageInputRef.value?.click();
    return;
  }
  dontShowNotePhotoTipAgain.value = false;
  showNotePhotoTipModal.value = true;
}

function confirmNotePhotoPickTip() {
  if (dontShowNotePhotoTipAgain.value) {
    try {
      localStorage.setItem(PHOTO_TIP_DISMISSED_KEY, "1");
    } catch {
      // 忽略無痕或空間限制
    }
  }
  showNotePhotoTipModal.value = false;
}

const textareaRef = ref(null);
const imageInputRef = ref(null);
const mdFileInputRef = ref(null);

// ===== 編輯表單 =====
const editor = reactive({
  id: "",
  title: "",
  category: "溯溪",
  tags: [],
  tagInput: "",
  summary: "",
  content_md: "",
  visibility: "private",
  shared_user_ids: [],
  shared_group_ids: []
});

// ===== 會員名單與常用分享群組 =====
const allMembers = ref([]);
const membersLoaded = ref(false);
const shareGroups = ref([]);
const groupsLoaded = ref(false);
const shareMemberSearch = ref("");
const shareMemberDropdownOpen = ref(false);
const MAX_MEMBER_SUGGESTIONS = 8;
const tagDropdownOpen = ref(false);
const tagActiveIndex = ref(-1);
const MAX_TAG_SUGGESTIONS = 8;

// ===== Markdown 編輯器復原／重做歷史（支援 Ctrl+Z / Ctrl+Y / 工具列與圖片縮放還原） =====
const MAX_EDITOR_HISTORY = 120;
const editorHistory = ref([]);
const editorHistoryIndex = ref(-1);
let isApplyingHistory = false;
let pendingTypingInput = false;
let lastTypedSnapshotAt = 0;

const canUndo = computed(() => editorHistoryIndex.value > 0);
const canRedo = computed(
  () =>
    editorHistoryIndex.value >= 0 &&
    editorHistoryIndex.value < editorHistory.value.length - 1
);

function captureEditorSelection() {
  const el = textareaRef.value;
  if (!el) {
    const len = editor.content_md.length;
    return { selStart: len, selEnd: len };
  }
  return {
    selStart: el.selectionStart ?? editor.content_md.length,
    selEnd: el.selectionEnd ?? editor.content_md.length
  };
}

function resetEditorHistory() {
  const { selStart, selEnd } = captureEditorSelection();
  editorHistory.value = [
    { content: editor.content_md, selStart, selEnd }
  ];
  editorHistoryIndex.value = 0;
  pendingTypingInput = false;
  lastTypedSnapshotAt = 0;
}

function handleTextareaBeforeInput(event) {
  const t = event?.inputType || "";
  pendingTypingInput =
    t === "insertText" ||
    t === "deleteContentBackward" ||
    t === "deleteContentForward";
}

function applyHistoryEntry(targetIdx) {
  const entry = editorHistory.value[targetIdx];
  if (!entry) return;
  isApplyingHistory = true;
  try {
    editorHistoryIndex.value = targetIdx;
    editor.content_md = entry.content;
  } finally {
    isApplyingHistory = false;
  }
  lastTypedSnapshotAt = 0;
  nextTick(() => {
    const el = textareaRef.value;
    if (el) {
      const len = editor.content_md.length;
      const s = Math.max(0, Math.min(len, entry.selStart ?? len));
      const e = Math.max(0, Math.min(len, entry.selEnd ?? s));
      el.focus({ preventScroll: true });
      el.setSelectionRange(s, e);
    }
  });
}

function undoEditor() {
  if (!canUndo.value) return;
  applyHistoryEntry(editorHistoryIndex.value - 1);
}

function redoEditor() {
  if (!canRedo.value) return;
  applyHistoryEntry(editorHistoryIndex.value + 1);
}

// ===== 群組管理彈窗 =====
const groupModalOpen = ref(false);
const groupSaving = ref(false);
const groupError = ref("");
const groupMemberSearch = ref("");
const groupMemberDropdownOpen = ref(false);
const groupForm = reactive({
  id: "",
  name: "",
  member_ids: []
});

// ===== 燈箱與 Toast =====
const lightboxUrl = ref("");
const toastMessage = ref("");
let toastTimer = null;

function showToast(msg, duration = 3500) {
  toastMessage.value = msg;
  if (toastTimer) clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    toastMessage.value = "";
    toastTimer = null;
  }, duration);
}

function clearToast() {
  if (toastTimer) {
    clearTimeout(toastTimer);
    toastTimer = null;
  }
  toastMessage.value = "";
}

async function parseJsonSafe(res) {
  const text = await res.text();
  if (!text) throw new Error(`伺服器無回應（HTTP ${res.status}）`);
  try {
    return JSON.parse(text);
  } catch {
    throw new Error(`伺服器回傳格式錯誤（HTTP ${res.status}）`);
  }
}

// ===== 篩選與分類統計 =====
const scopeCounts = computed(() => {
  let mine = 0;
  let shared = 0;
  let pub = 0;
  for (const n of notes.value) {
    if (n.is_mine) mine += 1;
    if (!n.is_mine && n.visibility === "shared") shared += 1;
    if (n.visibility === "public") pub += 1;
  }
  return { mine, shared_with_me: shared, public: pub };
});

const scopedNotes = computed(() => {
  if (isGuest.value || activeScope.value === "public") {
    return notes.value.filter((n) => n.visibility === "public");
  }
  if (activeScope.value === "shared_with_me") {
    return notes.value.filter((n) => !n.is_mine && n.visibility === "shared");
  }
  return notes.value.filter((n) => n.is_mine);
});

const availableCategories = computed(() => {
  const countMap = new Map();
  for (const n of scopedNotes.value) {
    const cat = n.category || "未分類";
    countMap.set(cat, (countMap.get(cat) || 0) + 1);
  }
  return Array.from(countMap.entries())
    .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0], "zh-Hant"))
    .map(([name, count]) => ({ name, count }));
});

const filteredNotes = computed(() => {
  const kw = searchKeyword.value.trim().toLowerCase();
  return scopedNotes.value.filter((n) => {
    if (selectedCategory.value !== "all" && (n.category || "未分類") !== selectedCategory.value) {
      return false;
    }
    if (!kw) return true;
    const hay = [
      n.title,
      n.category,
      ...(n.tags || []),
      n.summary,
      n.preview_text,
      n.author_name,
      n.author_username
    ]
      .join(" ")
      .toLowerCase();
    return hay.includes(kw);
  });
});

// ===== Markdown 即時渲染與目錄 =====
const renderedReading = computed(() =>
  renderSafeMarkdown(activeNote.value?.content_md || "")
);

const renderedPreview = computed(() =>
  renderSafeMarkdown(editor.content_md || "", { editableImages: true })
);

const hasReadingToc = computed(
  () => Boolean(activeNote.value && renderedReading.value.headings.length > 0)
);

const showFloatingToolbar = computed(
  () => !isGuest.value || Boolean(activeNote.value)
);

// ===== 分享會員搜尋 =====
const memberById = computed(() => {
  const m = new Map();
  for (const u of allMembers.value) m.set(u.id, u);
  return m;
});

// 彙整全站可見筆記（優先自己的筆記）已出現過的標籤供自動補全使用
const existingTagStats = computed(() => {
  const map = new Map();
  for (const n of notes.value) {
    if (!Array.isArray(n.tags)) continue;
    for (const rawTag of n.tags) {
      const name = String(rawTag || "").trim();
      if (!name) continue;
      const cur = map.get(name) || { name, count: 0, mineCount: 0 };
      cur.count += 1;
      if (n.is_mine) cur.mineCount += 1;
      map.set(name, cur);
    }
  }
  return Array.from(map.values()).sort(
    (a, b) =>
      b.mineCount - a.mineCount ||
      b.count - a.count ||
      a.name.localeCompare(b.name, "zh-Hant")
  );
});

// 取得目前正在輸入的最後一段標籤關鍵字（支援以逗號／頓號／空白連續輸入）
const activeTagQuery = computed(() => {
  const raw = String(editor.tagInput || "");
  const parts = raw.split(/[,，、\s]+/);
  return (parts[parts.length - 1] || "").trim();
});

const filteredTagSuggestions = computed(() => {
  const kw = activeTagQuery.value.toLowerCase();
  const chosen = new Set(editor.tags);
  const candidates = existingTagStats.value.filter((t) => !chosen.has(t.name));
  if (!kw) return candidates;
  const startsWith = [];
  const includes = [];
  for (const item of candidates) {
    const low = item.name.toLowerCase();
    if (low.startsWith(kw)) {
      startsWith.push(item);
    } else if (low.includes(kw)) {
      includes.push(item);
    }
  }
  return [...startsWith, ...includes];
});

const visibleTagSuggestions = computed(() =>
  filteredTagSuggestions.value.slice(0, MAX_TAG_SUGGESTIONS)
);

const remainingTagSuggestionCount = computed(() =>
  Math.max(0, filteredTagSuggestions.value.length - visibleTagSuggestions.value.length)
);

const shouldShowTagDropdown = computed(() => {
  if (!tagDropdownOpen.value || editor.tags.length >= 12) return false;
  if (visibleTagSuggestions.value.length > 0) return true;
  return Boolean(activeTagQuery.value);
});

const filteredShareMembers = computed(() => {
  const kw = shareMemberSearch.value.trim().toLowerCase();
  if (!kw) return allMembers.value;
  return allMembers.value.filter(
    (m) =>
      (m.display_name || "").toLowerCase().includes(kw) ||
      (m.username || "").toLowerCase().includes(kw)
  );
});

const filteredGroupMembers = computed(() => {
  const kw = groupMemberSearch.value.trim().toLowerCase();
  if (!kw) return allMembers.value;
  return allMembers.value.filter(
    (m) =>
      (m.display_name || "").toLowerCase().includes(kw) ||
      (m.username || "").toLowerCase().includes(kw)
  );
});

const visibleShareMemberSuggestions = computed(() =>
  filteredShareMembers.value.slice(0, MAX_MEMBER_SUGGESTIONS)
);

const remainingShareMemberCount = computed(() =>
  Math.max(0, filteredShareMembers.value.length - MAX_MEMBER_SUGGESTIONS)
);

const visibleGroupMemberSuggestions = computed(() =>
  filteredGroupMembers.value.slice(0, MAX_MEMBER_SUGGESTIONS)
);

const remainingGroupMemberCount = computed(() =>
  Math.max(0, filteredGroupMembers.value.length - MAX_MEMBER_SUGGESTIONS)
);

const effectiveSharedMemberCount = computed(() => {
  const idSet = new Set(editor.shared_user_ids);
  for (const gid of editor.shared_group_ids) {
    const grp = shareGroups.value.find((g) => g.id === gid);
    if (grp?.member_ids) {
      for (const uid of grp.member_ids) idSet.add(uid);
    }
  }
  return idSet.size;
});

function getVisibilityInfo(vis) {
  return VISIBILITY_META[vis] || VISIBILITY_META.private;
}

function getInitial(name, fallback = "?") {
  const s = String(name || fallback || "?").trim();
  return s ? s.slice(0, 1).toUpperCase() : "?";
}

function formatShareBadgeText(note) {
  if (!note || note.visibility !== "shared") return "";
  if (!note.is_mine) {
    return note.shared_via ? `來自 ${note.shared_via}` : "指定分享給你";
  }
  const parts = [];
  if (note.shared_group_count > 0) parts.push(`${note.shared_group_count} 群組`);
  if (note.shared_user_count > 0) parts.push(`${note.shared_user_count} 位會員`);
  return parts.length ? `已分享給 ${parts.join("・")}` : "尚未指定對象";
}

// ===== API 載入 =====
async function loadNotes(autoSelectId = "") {
  listLoading.value = true;
  listError.value = "";
  try {
    const res = await fetch("/api/notes", { credentials: "same-origin" });
    const data = await parseJsonSafe(res);
    if (!res.ok || !data.ok) {
      throw new Error(data.error || "無法載入技術筆記清單");
    }
    notes.value = data.notes || [];

    if (isGuest.value) {
      activeScope.value = "public";
    } else if (
      activeScope.value === "mine" &&
      scopeCounts.value.mine === 0 &&
      scopeCounts.value.public > 0 &&
      !autoSelectId
    ) {
      // 首次進入若自己還沒寫筆記但已有公開筆記，仍留在「我的筆記」方便直接新增；不強跳
    }

    const targetId = autoSelectId || activeNoteId.value;
    if (targetId && notes.value.some((n) => n.id === targetId)) {
      await openNote(targetId);
    } else if (filteredNotes.value.length > 0) {
      await openNote(filteredNotes.value[0].id);
    } else {
      activeNoteId.value = "";
      activeNote.value = null;
    }
  } catch (err) {
    listError.value = err.message || "載入失敗";
  } finally {
    listLoading.value = false;
  }
}

async function openNote(noteId) {
  if (!noteId) return;
  activeNoteId.value = noteId;
  noteLoading.value = true;
  noteError.value = "";
  try {
    const res = await fetch(`/api/notes/${encodeURIComponent(noteId)}`, {
      credentials: "same-origin"
    });
    const data = await parseJsonSafe(res);
    if (!res.ok || !data.ok || !data.note) {
      throw new Error(data.error || "無法讀取筆記內容");
    }
    activeNote.value = data.note;
  } catch (err) {
    noteError.value = err.message || "讀取筆記失敗";
  } finally {
    noteLoading.value = false;
  }
}

async function ensureMembersAndGroupsLoaded() {
  if (isGuest.value) return;
  const tasks = [];
  if (!membersLoaded.value) {
    tasks.push(
      fetch("/api/notes/members", { credentials: "same-origin" })
        .then((r) => parseJsonSafe(r))
        .then((d) => {
          if (d?.ok) {
            allMembers.value = d.members || [];
            membersLoaded.value = true;
          }
        })
        .catch(() => {})
    );
  }
  if (!groupsLoaded.value) {
    tasks.push(loadShareGroups());
  }
  await Promise.all(tasks);
}

async function loadShareGroups() {
  if (isGuest.value) return;
  try {
    const res = await fetch("/api/notes/groups", { credentials: "same-origin" });
    const data = await parseJsonSafe(res);
    if (res.ok && data.ok) {
      shareGroups.value = data.groups || [];
      groupsLoaded.value = true;
    }
  } catch {
    // ignore
  }
}

// ===== 切換分頁 =====
function switchScope(scope) {
  if (isGuest.value && scope !== "public") return;
  activeScope.value = scope;
  selectedCategory.value = "all";
  if (mode.value === "read") {
    nextTick(() => {
      const list = filteredNotes.value;
      if (list.length > 0 && !list.some((n) => n.id === activeNoteId.value)) {
        openNote(list[0].id);
      } else if (list.length === 0) {
        activeNoteId.value = "";
        activeNote.value = null;
      }
    });
  }
}

// ===== 進入新增 / 編輯模式 =====
function checkLocalDraftExists() {
  try {
    const raw = localStorage.getItem(DRAFT_STORAGE_KEY);
    if (!raw) return false;
    const d = JSON.parse(raw);
    if (!d || typeof d !== "object") return false;
    return Boolean(
      String(d.title || "").trim() ||
        String(d.content_md || "").trim() ||
        String(d.summary || "").trim() ||
        (Array.isArray(d.tags) && d.tags.length > 0)
    );
  } catch {
    return false;
  }
}

const hasLocalDraft = ref(checkLocalDraftExists());

function saveLocalDraft() {
  if (mode.value !== "edit" || editor.id) return;
  const hasContent = Boolean(
    editor.title.trim() ||
      editor.content_md.trim() ||
      editor.summary.trim() ||
      editor.tags.length > 0
  );
  if (!hasContent) {
    clearLocalDraft();
    return;
  }
  try {
    localStorage.setItem(
      DRAFT_STORAGE_KEY,
      JSON.stringify({
        title: editor.title,
        category: editor.category,
        tags: editor.tags,
        summary: editor.summary,
        content_md: editor.content_md,
        visibility: editor.visibility,
        shared_user_ids: editor.shared_user_ids,
        shared_group_ids: editor.shared_group_ids
      })
    );
    hasLocalDraft.value = true;
  } catch {
    // ignore quota errors
  }
}

function clearLocalDraft() {
  try {
    localStorage.removeItem(DRAFT_STORAGE_KEY);
  } catch {
    // ignore
  }
  hasLocalDraft.value = false;
}

async function startCreateNote() {
  if (isGuest.value) return;
  editorError.value = "";
  editor.id = "";
  editor.title = "";
  editor.category = "溯溪";
  editor.tags = [];
  editor.tagInput = "";
  editor.summary = "";
  editor.content_md = "";
  editor.visibility = "private";
  editor.shared_user_ids = [];
  editor.shared_group_ids = [];
  shareMemberSearch.value = "";

  // 還原未送出的新筆記草稿
  try {
    const raw = localStorage.getItem(DRAFT_STORAGE_KEY);
    if (raw) {
      const d = JSON.parse(raw);
      if (d && typeof d === "object") {
        editor.title = d.title || "";
        editor.category = d.category || "溯溪";
        editor.tags = Array.isArray(d.tags) ? d.tags : [];
        editor.summary = d.summary || "";
        editor.content_md = d.content_md || "";
        editor.visibility = d.visibility || "private";
        editor.shared_user_ids = Array.isArray(d.shared_user_ids) ? d.shared_user_ids : [];
        editor.shared_group_ids = Array.isArray(d.shared_group_ids) ? d.shared_group_ids : [];
      }
    }
  } catch {
    // ignore
  }

  mode.value = "edit";
  editorViewMode.value = window.innerWidth <= 900 ? "write" : "split";
  resetEditorHistory();
  await ensureMembersAndGroupsLoaded();
}

function startBlankNote() {
  if (isGuest.value || saving.value) return;
  const hasContent = Boolean(
    editor.id ||
      editor.title.trim() ||
      editor.summary.trim() ||
      editor.content_md.trim() ||
      editor.tags.length > 0
  );
  if (
    hasContent &&
    !window.confirm("確定要清空目前編輯內容並開啟全新空白筆記嗎？（未儲存的變更將清除）")
  ) {
    return;
  }
  clearLocalDraft();
  editorError.value = "";
  editor.id = "";
  editor.title = "";
  editor.category = "溯溪";
  editor.tags = [];
  editor.tagInput = "";
  editor.summary = "";
  editor.content_md = "";
  editor.visibility = "private";
  editor.shared_user_ids = [];
  editor.shared_group_ids = [];
  shareMemberSearch.value = "";
  tagDropdownOpen.value = false;
  tagActiveIndex.value = -1;
  resetEditorHistory();
  window.scrollTo({ top: 0, behavior: "smooth" });
  showToast("已開啟全新空白筆記");
}

async function startEditNote(noteObj) {
  if (isGuest.value || !noteObj?.can_edit) return;
  editorError.value = "";
  let full = noteObj;
  if (full.content_md === undefined) {
    await openNote(noteObj.id);
    full = activeNote.value;
  }
  if (!full) return;

  editor.id = full.id;
  editor.title = full.title || "";
  editor.category = full.category || "未分類";
  editor.tags = Array.isArray(full.tags) ? [...full.tags] : [];
  editor.tagInput = "";
  editor.summary = full.summary || "";
  editor.content_md = full.content_md || "";
  editor.visibility = full.visibility || "private";
  editor.shared_user_ids = Array.isArray(full.shared_user_ids) ? [...full.shared_user_ids] : [];
  editor.shared_group_ids = Array.isArray(full.shared_group_ids) ? [...full.shared_group_ids] : [];
  shareMemberSearch.value = "";

  mode.value = "edit";
  editorViewMode.value = window.innerWidth <= 900 ? "write" : "split";
  resetEditorHistory();
  await ensureMembersAndGroupsLoaded();
}

function cancelEdit() {
  mode.value = "read";
  editorError.value = "";
}

// 追蹤 Markdown 內文歷程（同時支援一般打字、工具列格式化、Tab／Enter、圖片縮放與對齊）
watch(
  () => editor.content_md,
  (newVal, oldVal) => {
    if (mode.value !== "edit" || isApplyingHistory) {
      pendingTypingInput = false;
      return;
    }
    const fromTyping = pendingTypingInput;
    pendingTypingInput = false;

    if (editorHistory.value.length === 0) {
      editorHistory.value = [
        { content: oldVal ?? "", selStart: 0, selEnd: 0 }
      ];
      editorHistoryIndex.value = 0;
    }

    const cur = editorHistory.value[editorHistoryIndex.value];
    if (cur && cur.content === newVal) return;

    // 編輯後清掉重做分支
    if (editorHistoryIndex.value < editorHistory.value.length - 1) {
      editorHistory.value = editorHistory.value.slice(0, editorHistoryIndex.value + 1);
    }

    const { selStart, selEnd } = captureEditorSelection();
    const now = Date.now();
    const deltaLen = Math.abs(String(newVal || "").length - String(oldVal || "").length);
    const shouldCoalesceTyping =
      fromTyping &&
      editorHistoryIndex.value > 0 &&
      lastTypedSnapshotAt > 0 &&
      now - lastTypedSnapshotAt < 650 &&
      deltaLen <= 3;

    if (shouldCoalesceTyping) {
      editorHistory.value[editorHistoryIndex.value] = {
        content: newVal,
        selStart,
        selEnd
      };
    } else {
      editorHistory.value.push({ content: newVal, selStart, selEnd });
      if (editorHistory.value.length > MAX_EDITOR_HISTORY) {
        editorHistory.value.shift();
      }
      editorHistoryIndex.value = editorHistory.value.length - 1;
    }

    lastTypedSnapshotAt = fromTyping ? now : 0;
  },
  { flush: "sync" }
);

// 自動暫存新筆記草稿
watch(
  () => [
    editor.title,
    editor.category,
    editor.tags.join(","),
    editor.summary,
    editor.content_md,
    editor.visibility,
    editor.shared_user_ids.join(","),
    editor.shared_group_ids.join(",")
  ],
  () => {
    saveLocalDraft();
  }
);

// ===== 標籤輸入與自動補全 =====
function addSingleTag(rawTag) {
  const clean = String(rawTag || "").trim().slice(0, 30);
  if (clean && !editor.tags.includes(clean) && editor.tags.length < 12) {
    editor.tags.push(clean);
  }
}

function commitTagInput() {
  const raw = editor.tagInput.trim();
  if (!raw) {
    tagActiveIndex.value = -1;
    return;
  }
  const parts = raw.split(/[,，、\s]+/).map((s) => s.trim()).filter(Boolean);
  for (const p of parts) {
    addSingleTag(p);
  }
  editor.tagInput = "";
  tagActiveIndex.value = -1;
}

function selectTagSuggestion(tagName) {
  // 若前面有以逗號／空白隔開的其他標籤，一併加入
  const raw = String(editor.tagInput || "");
  const parts = raw.split(/[,，、\s]+/).map((s) => s.trim());
  if (parts.length > 1) {
    for (const p of parts.slice(0, -1)) {
      if (p) addSingleTag(p);
    }
  }
  addSingleTag(tagName);
  editor.tagInput = "";
  tagActiveIndex.value = -1;
}

function handleTagInputChange() {
  tagDropdownOpen.value = true;
  tagActiveIndex.value = -1;
}

function handleTagKeydown(e) {
  if (e.key === "ArrowDown") {
    if (!visibleTagSuggestions.value.length) return;
    e.preventDefault();
    tagDropdownOpen.value = true;
    tagActiveIndex.value =
      (tagActiveIndex.value + 1) % visibleTagSuggestions.value.length;
    return;
  }
  if (e.key === "ArrowUp") {
    if (!visibleTagSuggestions.value.length) return;
    e.preventDefault();
    tagDropdownOpen.value = true;
    tagActiveIndex.value =
      tagActiveIndex.value <= 0
        ? visibleTagSuggestions.value.length - 1
        : tagActiveIndex.value - 1;
    return;
  }
  if (e.key === "Escape") {
    tagDropdownOpen.value = false;
    tagActiveIndex.value = -1;
    return;
  }
  if (e.key === "Enter") {
    e.preventDefault();
    if (
      tagDropdownOpen.value &&
      tagActiveIndex.value >= 0 &&
      tagActiveIndex.value < visibleTagSuggestions.value.length
    ) {
      selectTagSuggestion(visibleTagSuggestions.value[tagActiveIndex.value].name);
    } else {
      commitTagInput();
    }
  }
}

function handleTagBlur() {
  tagDropdownOpen.value = false;
  tagActiveIndex.value = -1;
  commitTagInput();
}

function removeTag(tag) {
  editor.tags = editor.tags.filter((t) => t !== tag);
}

// ===== 勾選分享群組 / 會員 =====
function toggleShareGroup(groupId) {
  const idx = editor.shared_group_ids.indexOf(groupId);
  if (idx === -1) {
    editor.shared_group_ids.push(groupId);
  } else {
    editor.shared_group_ids.splice(idx, 1);
  }
}

function toggleShareMember(userId) {
  const idx = editor.shared_user_ids.indexOf(userId);
  if (idx === -1) {
    editor.shared_user_ids.push(userId);
    shareMemberSearch.value = "";
  } else {
    editor.shared_user_ids.splice(idx, 1);
  }
}

// ===== Markdown 工具列操作 =====
function insertAroundSelection(before, after = "", placeholder = "") {
  const el = textareaRef.value;
  if (!el) {
    editor.content_md += `${before}${placeholder}${after}`;
    return;
  }
  const start = el.selectionStart ?? editor.content_md.length;
  const end = el.selectionEnd ?? editor.content_md.length;
  const selected = editor.content_md.slice(start, end) || placeholder;
  const next =
    editor.content_md.slice(0, start) +
    before +
    selected +
    after +
    editor.content_md.slice(end);
  editor.content_md = next;
  nextTick(() => {
    el.focus();
    const cursorStart = start + before.length;
    el.setSelectionRange(cursorStart, cursorStart + selected.length);
  });
}

function insertLinePrefix(prefix, placeholder = "標題內容") {
  const el = textareaRef.value;
  if (!el) {
    editor.content_md += `\n${prefix}${placeholder}\n`;
    return;
  }
  const start = el.selectionStart ?? editor.content_md.length;
  const end = el.selectionEnd ?? editor.content_md.length;
  const selected = editor.content_md.slice(start, end);
  const needLeadingNewline = start > 0 && editor.content_md[start - 1] !== "\n";
  const lead = needLeadingNewline ? "\n" : "";
  const body = selected || placeholder;
  const inserted = `${lead}${prefix}${body}`;
  editor.content_md =
    editor.content_md.slice(0, start) + inserted + editor.content_md.slice(end);
  nextTick(() => {
    el.focus();
    const pos = start + lead.length + prefix.length;
    el.setSelectionRange(pos, pos + body.length);
  });
}

function insertLinkTemplate() {
  insertAroundSelection("[", "](https://)", "連結文字");
}

function toggleToolMenu(menuName) {
  openToolMenu.value = openToolMenu.value === menuName ? "" : menuName;
}

const EXISTING_LIST_PREFIX_RE =
  /^(?:[-*+]\s+\[[ xX]\]\s+|[-*+]\s+|\d+\.\s+|\(\d+\)\s+|（\d+）\s*|[一二三四五六七八九十百]+、\s*|(?:x{0,2}(?:ix|iv|v?i{1,3}|v))\.\s+|(?:X{0,2}(?:IX|IV|V?I{1,3}|V))\.\s+|[a-zA-Z]\.\s+)/;

function getSelectedLineRange(text, start, end) {
  const lineStart = text.lastIndexOf("\n", Math.max(0, start - 1)) + 1;
  let lineEnd = text.indexOf("\n", end);
  if (lineEnd === -1) lineEnd = text.length;
  // 若反白停在下一行行首（end > start 且前一個字是 \n），不把下一行算進去
  if (end > start && text[end - 1] === "\n") {
    lineEnd = end - 1;
  }
  return { lineStart, lineEnd };
}

function splitQuotePrefix(line) {
  const m = String(line || "").match(/^(\s*>\s?)(.*)$/);
  if (!m) {
    return { quotePrefix: "", rest: String(line || ""), hasQuote: false };
  }
  const qp = m[1].endsWith(" ") ? m[1] : `${m[1]} `;
  return { quotePrefix: qp, rest: m[2], hasQuote: true };
}

function indentSelection(direction) {
  const el = textareaRef.value;
  if (!el) return;
  const text = editor.content_md;
  const start = el.selectionStart ?? 0;
  const end = el.selectionEnd ?? start;
  const { lineStart, lineEnd } = getSelectedLineRange(text, start, end);
  const block = text.slice(lineStart, lineEnd);
  const lines = block.split("\n");

  let firstDelta = 0;
  let totalDelta = 0;
  const nextLines = lines.map((line, idx) => {
    const { quotePrefix, rest, hasQuote } = splitQuotePrefix(line);
    const target = hasQuote ? rest : line;
    const prefix = hasQuote ? quotePrefix : "";
    if (direction > 0) {
      const d = 2 + (prefix.length - (hasQuote ? (line.match(/^(\s*>\s?)/)?.[1]?.length || 0) : 0));
      if (idx === 0) firstDelta = d;
      totalDelta += d;
      return `${prefix}  ${target}`;
    }
    if (target.startsWith("  ")) {
      if (idx === 0) firstDelta = -2;
      totalDelta -= 2;
      return `${prefix}${target.slice(2)}`;
    }
    if (target.startsWith("\t") || target.startsWith(" ")) {
      if (idx === 0) firstDelta = -1;
      totalDelta -= 1;
      return `${prefix}${target.slice(1)}`;
    }
    return line;
  });

  editor.content_md =
    text.slice(0, lineStart) + nextLines.join("\n") + text.slice(lineEnd);
  nextTick(() => {
    el.focus();
    const newStart = Math.max(lineStart, start + firstDelta);
    const newEnd = Math.max(newStart, end + totalDelta);
    el.setSelectionRange(newStart, newEnd);
  });
}

function applyUlStyle(option) {
  openToolMenu.value = "";
  const el = textareaRef.value;
  if (!el) {
    editor.content_md += `\n${option.prefix}項目內容\n`;
    return;
  }
  const text = editor.content_md;
  const start = el.selectionStart ?? text.length;
  const end = el.selectionEnd ?? start;
  const { lineStart, lineEnd } = getSelectedLineRange(text, start, end);
  const block = text.slice(lineStart, lineEnd);

  const lines = block.split("\n");
  // 單行空白（或單行只有 `> ` 重點區塊前綴）時，直接插入帶佔位字的項目
  if (lines.length === 1) {
    const { quotePrefix, rest } = splitQuotePrefix(lines[0]);
    if (!rest.trim()) {
      const indent = (rest.match(/^(\s*)/) || ["", ""])[1];
      const placeholder =
        option.id === "todo" || option.id === "done" ? "練習項目" : "項目內容";
      const inserted = `${quotePrefix}${indent}${option.prefix}${placeholder}`;
      editor.content_md = text.slice(0, lineStart) + inserted + text.slice(lineEnd);
      nextTick(() => {
        el.focus();
        const pos = lineStart + quotePrefix.length + indent.length + option.prefix.length;
        el.setSelectionRange(pos, pos + placeholder.length);
      });
      return;
    }
  }

  const nextLines = lines.map((line) => {
    if (!line.trim()) return line;
    const { quotePrefix, rest } = splitQuotePrefix(line);
    if (!rest.trim()) return line;
    const indent = (rest.match(/^(\s*)/) || ["", ""])[1];
    const body = rest.slice(indent.length).replace(EXISTING_LIST_PREFIX_RE, "");
    return `${quotePrefix}${indent}${option.prefix}${body}`;
  });
  const replaced = nextLines.join("\n");
  editor.content_md = text.slice(0, lineStart) + replaced + text.slice(lineEnd);
  nextTick(() => {
    el.focus();
    el.setSelectionRange(lineStart, lineStart + replaced.length);
  });
}

function applyOlStyle(styleId) {
  openToolMenu.value = "";
  const el = textareaRef.value;
  if (!el) {
    editor.content_md += `\n${formatOrderedMarker(styleId, 1)}步驟內容\n`;
    return;
  }
  const text = editor.content_md;
  const start = el.selectionStart ?? text.length;
  const end = el.selectionEnd ?? start;
  const { lineStart, lineEnd } = getSelectedLineRange(text, start, end);
  const block = text.slice(lineStart, lineEnd);

  const lines = block.split("\n");
  // 單行空白（或單行只有 `> ` 重點區塊前綴）時，保留 `> ` 並在區塊內插入編號
  if (lines.length === 1) {
    const { quotePrefix, rest } = splitQuotePrefix(lines[0]);
    if (!rest.trim()) {
      const indent = (rest.match(/^(\s*)/) || ["", ""])[1];
      const marker = formatOrderedMarker(styleId, 1);
      const placeholder = "項目內容";
      const inserted = `${quotePrefix}${indent}${marker}${placeholder}`;
      editor.content_md = text.slice(0, lineStart) + inserted + text.slice(lineEnd);
      nextTick(() => {
        el.focus();
        const pos = lineStart + quotePrefix.length + indent.length + marker.length;
        el.setSelectionRange(pos, pos + placeholder.length);
      });
      return;
    }
  }

  let seq = 1;
  const nextLines = lines.map((line) => {
    if (!line.trim()) return line;
    const { quotePrefix, rest } = splitQuotePrefix(line);
    if (!rest.trim()) return line;
    const indent = (rest.match(/^(\s*)/) || ["", ""])[1];
    const body = rest.slice(indent.length).replace(EXISTING_LIST_PREFIX_RE, "");
    const marker = formatOrderedMarker(styleId, seq);
    seq += 1;
    return `${quotePrefix}${indent}${marker}${body}`;
  });
  const replaced = nextLines.join("\n");
  editor.content_md = text.slice(0, lineStart) + replaced + text.slice(lineEnd);
  nextTick(() => {
    el.focus();
    el.setSelectionRange(lineStart, lineStart + replaced.length);
  });
}

function applyQuoteColor(option) {
  openToolMenu.value = "";
  const el = textareaRef.value;
  if (!el) {
    editor.content_md += `\n> ${option.tag}${option.placeholder}\n`;
    return;
  }
  const text = editor.content_md;
  const start = el.selectionStart ?? text.length;
  const end = el.selectionEnd ?? start;
  const { lineStart, lineEnd } = getSelectedLineRange(text, start, end);
  const block = text.slice(lineStart, lineEnd);

  if (!block.trim()) {
    const prefix = `> ${option.tag}`;
    const inserted = `${prefix}${option.placeholder}`;
    editor.content_md = text.slice(0, lineStart) + inserted + text.slice(lineEnd);
    nextTick(() => {
      el.focus();
      const pos = lineStart + prefix.length;
      el.setSelectionRange(pos, pos + option.placeholder.length);
    });
    return;
  }

  const lines = block.split("\n");
  const nextLines = lines.map((line, idx) => {
    let body = line.replace(/^\s*>\s?/, "");
    if (idx === 0) {
      body = body.replace(/^\s*\[![A-Za-z]+\]\s*/, "");
      return `> ${option.tag}${body}`;
    }
    return `> ${body}`;
  });
  const replaced = nextLines.join("\n");
  editor.content_md = text.slice(0, lineStart) + replaced + text.slice(lineEnd);
  nextTick(() => {
    el.focus();
    el.setSelectionRange(lineStart, lineStart + replaced.length);
  });
}

function computeNextLinePrefix(currentLine) {
  // 待辦核取
  let m = currentLine.match(/^(\s*)([-*+]\s+\[[ xX]\]\s+)(.*)$/);
  if (m) return { indent: m[1], nextPrefix: "- [ ] ", body: m[3] };

  // 項目符號
  m = currentLine.match(/^(\s*)([-*+]\s+)(.*)$/);
  if (m) return { indent: m[1], nextPrefix: m[2], body: m[3] };

  // 阿拉伯數字 1.
  m = currentLine.match(/^(\s*)(\d+)\.\s+(.*)$/);
  if (m) return { indent: m[1], nextPrefix: `${Number(m[2]) + 1}. `, body: m[3] };

  // 括號數字 (1) / （1）
  m = currentLine.match(/^(\s*)([(\（])(\d+)([)\）])(\s*)(.*)$/);
  if (m) {
    const nextN = Number(m[3]) + 1;
    return {
      indent: m[1],
      nextPrefix: `${m[2]}${nextN}${m[4]}${m[5] || " "}`,
      body: m[6]
    };
  }

  // 中文數字 一、
  m = currentLine.match(/^(\s*)([一二三四五六七八九十百]+)、(\s*)(.*)$/);
  if (m) {
    const parsed = parseChineseNumber(m[2]);
    if (parsed !== null) {
      return {
        indent: m[1],
        nextPrefix: `${toChineseNumber(parsed + 1)}、${m[3]}`,
        body: m[4]
      };
    }
  }

  // 羅馬數字 i. / ii. / iii.
  m = currentLine.match(/^(\s*)(i{1,3}|iv|vi{0,3}|ix|x|xi{1,3}|xiv|xv|xvi{0,3}|xix)\.\s+(.*)$/);
  if (m) {
    const idx = ROMAN_LOWER.indexOf(m[2]);
    if (idx > 0 && idx + 1 < ROMAN_LOWER.length) {
      return { indent: m[1], nextPrefix: `${ROMAN_LOWER[idx + 1]}. `, body: m[3] };
    }
  }

  // 小寫英文 a. / 大寫英文 A.
  m = currentLine.match(/^(\s*)([a-yA-Y])\.\s+(.*)$/);
  if (m) {
    const nextChar = String.fromCharCode(m[2].charCodeAt(0) + 1);
    return { indent: m[1], nextPrefix: `${nextChar}. `, body: m[3] };
  }

  return null;
}

function handleTextareaKeydown(event) {
  if (event.key === "Tab") {
    event.preventDefault();
    indentSelection(event.shiftKey ? -1 : 1);
    return;
  }

  if (
    event.key === "Enter" &&
    !event.shiftKey &&
    !event.ctrlKey &&
    !event.metaKey &&
    !event.altKey &&
    !event.isComposing
  ) {
    const el = textareaRef.value;
    if (!el || el.selectionStart !== el.selectionEnd) return;
    const pos = el.selectionStart;
    const text = editor.content_md;
    const lineStart = text.lastIndexOf("\n", Math.max(0, pos - 1)) + 1;
    const currentLine = text.slice(lineStart, pos);

    const { quotePrefix, rest: lineWithoutQuote, hasQuote } = splitQuotePrefix(currentLine);
    const listInfo = computeNextLinePrefix(hasQuote ? lineWithoutQuote : currentLine);
    if (listInfo) {
      event.preventDefault();
      // 若該清單行沒有輸入文字再按 Enter：若在重點區塊內先退回 `> `，一般清單則離開清單
      if (!listInfo.body.trim()) {
        const replacement = hasQuote ? quotePrefix : "";
        editor.content_md = text.slice(0, lineStart) + replacement + text.slice(pos);
        nextTick(() => {
          el.focus();
          const nextPos = lineStart + replacement.length;
          el.setSelectionRange(nextPos, nextPos);
        });
      } else {
        const insertion = `\n${hasQuote ? quotePrefix : ""}${listInfo.indent}${listInfo.nextPrefix}`;
        editor.content_md = text.slice(0, pos) + insertion + text.slice(pos);
        nextTick(() => {
          el.focus();
          const nextPos = pos + insertion.length;
          el.setSelectionRange(nextPos, nextPos);
        });
      }
      return;
    }

    // 重點區塊（>）換行自動延續 >，空白行再按 Enter 離開區塊
    const quoteMatch = currentLine.match(/^(\s*>\s?)(.*)$/);
    if (quoteMatch) {
      event.preventDefault();
      const bodyOnly = quoteMatch[2].replace(/^\[![A-Za-z]+\]\s*/, "").trim();
      if (!bodyOnly && !quoteMatch[2].trim()) {
        editor.content_md = text.slice(0, lineStart) + text.slice(pos);
        nextTick(() => {
          el.focus();
          el.setSelectionRange(lineStart, lineStart);
        });
      } else {
        const insertion = `\n> `;
        editor.content_md = text.slice(0, pos) + insertion + text.slice(pos);
        nextTick(() => {
          el.focus();
          const nextPos = pos + insertion.length;
          el.setSelectionRange(nextPos, nextPos);
        });
      }
      return;
    }

    // 一般縮排段落換行時延續相同縮排
    const indentMatch = currentLine.match(/^(\s+)\S/);
    if (indentMatch) {
      event.preventDefault();
      const insertion = `\n${indentMatch[1]}`;
      editor.content_md = text.slice(0, pos) + insertion + text.slice(pos);
      nextTick(() => {
        el.focus();
        const nextPos = pos + insertion.length;
        el.setSelectionRange(nextPos, nextPos);
      });
    }
  }
}

// ===== 圖片壓縮與上傳（支援按鈕選檔、貼上剪貼簿、拖曳） =====
function loadImageFromFile(file) {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(file);
    const img = new Image();
    img.onload = () => {
      URL.revokeObjectURL(url);
      resolve(img);
    };
    img.onerror = () => {
      URL.revokeObjectURL(url);
      reject(new Error(`無法讀取圖片「${file.name || "剪貼簿圖片"}」`));
    };
    img.src = url;
  });
}

function canvasToBlob(canvas, type, quality) {
  return new Promise((resolve) => {
    canvas.toBlob((blob) => resolve(blob), type, quality);
  });
}

async function compressNoteImage(file) {
  const img = await loadImageFromFile(file);
  const srcW = img.naturalWidth || img.width;
  const srcH = img.naturalHeight || img.height;
  if (!srcW || !srcH) throw new Error("圖片尺寸無效");

  const maxEdge = 1600;
  const scale = Math.min(1, maxEdge / Math.max(srcW, srcH));
  const targetW = Math.max(1, Math.round(srcW * scale));
  const targetH = Math.max(1, Math.round(srcH * scale));

  const canvas = document.createElement("canvas");
  canvas.width = targetW;
  canvas.height = targetH;
  const ctx = canvas.getContext("2d");
  ctx.fillStyle = "#ffffff";
  ctx.fillRect(0, 0, targetW, targetH);
  ctx.imageSmoothingEnabled = true;
  ctx.imageSmoothingQuality = "high";
  ctx.drawImage(img, 0, 0, targetW, targetH);

  const maxBytes = 1.5 * 1024 * 1024;
  let mime = "image/webp";
  let blob = await canvasToBlob(canvas, mime, 0.85);
  if (!blob || blob.type !== "image/webp") {
    mime = "image/jpeg";
    blob = await canvasToBlob(canvas, mime, 0.86);
  }
  for (const q of [0.74, 0.62, 0.5]) {
    if (blob && blob.size <= maxBytes) break;
    blob = await canvasToBlob(canvas, mime, q);
  }
  if (!blob || blob.size <= 0) throw new Error("圖片壓縮失敗");
  return blob;
}

async function uploadAndInsertImages(fileList) {
  const files = Array.from(fileList || []).filter((f) => f && f.type.startsWith("image/"));
  if (!files.length) return;
  editorError.value = "";
  uploadingImage.value = true;
  uploadingImageCount.value = { done: 0, total: files.length };
  uploadingImageProgress.value = `準備壓縮並上傳圖片（0 / ${files.length}）...`;
  try {
    const snippets = [];
    for (let i = 0; i < files.length; i += 1) {
      const file = files[i];
      uploadingImageCount.value = { done: i + 1, total: files.length };
      uploadingImageProgress.value = `正在壓縮並上傳圖片（${i + 1} / ${files.length}）...`;
      if (file.size > 20 * 1024 * 1024) {
        throw new Error(`「${file.name}」超過 20 MB 上限`);
      }
      const compressed = await compressNoteImage(file);
      const res = await fetch("/api/notes/upload-image", {
        method: "POST",
        headers: { "Content-Type": compressed.type },
        credentials: "same-origin",
        body: compressed
      });
      const data = await parseJsonSafe(res);
      if (!res.ok || !data.ok || !data.url) {
        throw new Error(data.error || "圖片上傳失敗");
      }
      const rawBase = (file.name || "").replace(/\.[^.]+$/, "").trim();
      const alt = /^(image|screenshot)$/i.test(rawBase) ? "" : rawBase.slice(0, 40);
      snippets.push(`![${alt}](${data.url})`);
    }
    const block = `\n${snippets.join("\n")}\n`;
    insertAroundSelection(block, "", "");
    showToast(`已上傳並插入 ${snippets.length} 張圖片`);
  } catch (err) {
    editorError.value = err.message || "圖片上傳失敗";
  } finally {
    uploadingImage.value = false;
    uploadingImageProgress.value = "";
    uploadingImageCount.value = { done: 0, total: 0 };
  }
}

function handleImageFileChange(event) {
  uploadAndInsertImages(event.target?.files);
  if (event.target) event.target.value = "";
}

function handleEditorPaste(event) {
  const items = event.clipboardData?.items;
  if (!items) return;
  const imgFiles = [];
  for (const item of items) {
    if (item.type && item.type.startsWith("image/")) {
      const f = item.getAsFile();
      if (f) imgFiles.push(f);
    }
  }
  if (imgFiles.length > 0) {
    event.preventDefault();
    uploadAndInsertImages(imgFiles);
  }
}

function handleEditorDrop(event) {
  isDragOverEditor.value = false;
  const files = event.dataTransfer?.files;
  if (files?.length) {
    uploadAndInsertImages(files);
  }
}

// ===== 匯入 / 匯出 Markdown 檔案 =====
function handleImportMdFile(event) {
  const file = event.target?.files?.[0];
  if (!file) return;
  const reader = new FileReader();
  reader.onload = () => {
    const text = String(reader.result || "");
    if (!editor.title.trim()) {
      editor.title = file.name.replace(/\.(md|markdown|txt)$/i, "").slice(0, 120);
    }
    editor.content_md = editor.content_md.trim()
      ? `${editor.content_md}\n\n${text}`
      : text;
    showToast(`已匯入「${file.name}」內容`);
  };
  reader.readAsText(file, "utf-8");
  event.target.value = "";
}

function exportActiveNoteMarkdown() {
  if (!activeNote.value) return;
  const n = activeNote.value;
  const safeName = (n.title || "tech-note").replace(/[\\/:*?"<>|]/g, "_");
  const headerLines = [
    `# ${n.title}`,
    "",
    `> 分類：${n.category || "未分類"}${n.tags?.length ? ` ｜ 標籤：${n.tags.join("、")}` : ""}`,
    ""
  ];
  const fullText = `${headerLines.join("\n")}\n${n.content_md || ""}`;
  const blob = new Blob([fullText], { type: "text/markdown;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `${safeName}.md`;
  a.click();
  URL.revokeObjectURL(url);
  showToast("已匯出 Markdown 檔案");
}

// ===== 儲存與刪除筆記 =====
async function saveNote() {
  if (isGuest.value) return;
  editorError.value = "";
  commitTagInput();

  const title = editor.title.trim();
  const category = editor.category.trim() || "未分類";
  if (!title) {
    editorError.value = "請填寫筆記標題";
    return;
  }
  if (
    editor.visibility === "shared" &&
    editor.shared_user_ids.length === 0 &&
    editor.shared_group_ids.length === 0
  ) {
    editorError.value = "已選擇「指定人員可見」，請至少勾選 1 位會員或 1 個分享群組";
    return;
  }

  saving.value = true;
  try {
    const payload = {
      title,
      category,
      tags: editor.tags,
      summary: editor.summary.trim(),
      content_md: editor.content_md,
      image_keys: extractNoteImageKeys(editor.content_md),
      visibility: editor.visibility,
      shared_user_ids: editor.visibility === "shared" ? editor.shared_user_ids : [],
      shared_group_ids: editor.visibility === "shared" ? editor.shared_group_ids : []
    };

    const isUpdate = Boolean(editor.id);
    const url = isUpdate
      ? `/api/notes/${encodeURIComponent(editor.id)}`
      : "/api/notes";
    const res = await fetch(url, {
      method: isUpdate ? "PUT" : "POST",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin",
      body: JSON.stringify(payload)
    });
    const data = await parseJsonSafe(res);
    if (!res.ok || !data.ok || !data.note) {
      throw new Error(data.error || "儲存筆記失敗");
    }

    if (!isUpdate) {
      clearLocalDraft();
    }
    mode.value = "read";
    activeScope.value = "mine";
    await loadNotes(data.note.id);
    showToast(isUpdate ? "已更新技術筆記" : "已新增技術筆記");
  } catch (err) {
    editorError.value = err.message || "儲存失敗，請稍後再試";
  } finally {
    saving.value = false;
  }
}

async function deleteActiveNote() {
  if (isGuest.value || !activeNote.value?.can_edit) return;
  const target = activeNote.value;
  if (!confirm(`確定要永久刪除筆記「${target.title}」嗎？（含筆記內的雲端圖片，無法復原）`)) {
    return;
  }
  deletingId.value = target.id;
  try {
    const res = await fetch(`/api/notes/${encodeURIComponent(target.id)}`, {
      method: "DELETE",
      credentials: "same-origin"
    });
    const data = await parseJsonSafe(res);
    if (!res.ok || !data.ok) {
      throw new Error(data.error || "刪除失敗");
    }
    activeNoteId.value = "";
    activeNote.value = null;
    await loadNotes();
    showToast("已永久刪除筆記");
  } catch (err) {
    noteError.value = err.message || "刪除失敗";
  } finally {
    deletingId.value = "";
  }
}

// ===== 常用分享群組管理彈窗 =====
async function openGroupModal(editGroup = null) {
  if (isGuest.value) return;
  groupError.value = "";
  groupMemberSearch.value = "";
  await ensureMembersAndGroupsLoaded();
  if (editGroup) {
    groupForm.id = editGroup.id;
    groupForm.name = editGroup.name || "";
    groupForm.member_ids = Array.isArray(editGroup.member_ids) ? [...editGroup.member_ids] : [];
  } else {
    groupForm.id = "";
    groupForm.name = "";
    groupForm.member_ids = [];
  }
  groupModalOpen.value = true;
}

function resetGroupForm() {
  groupForm.id = "";
  groupForm.name = "";
  groupForm.member_ids = [];
  groupError.value = "";
}

function toggleGroupFormMember(userId) {
  const idx = groupForm.member_ids.indexOf(userId);
  if (idx === -1) {
    groupForm.member_ids.push(userId);
    groupMemberSearch.value = "";
  } else {
    groupForm.member_ids.splice(idx, 1);
  }
}

async function saveShareGroup() {
  groupError.value = "";
  const name = groupForm.name.trim();
  if (!name) {
    groupError.value = "請輸入群組名稱（例如：溪降班同學、北搜小組）";
    return;
  }
  groupSaving.value = true;
  try {
    const isEdit = Boolean(groupForm.id);
    const url = isEdit
      ? `/api/notes/groups/${encodeURIComponent(groupForm.id)}`
      : "/api/notes/groups";
    const res = await fetch(url, {
      method: isEdit ? "PUT" : "POST",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin",
      body: JSON.stringify({
        name,
        member_ids: groupForm.member_ids
      })
    });
    const data = await parseJsonSafe(res);
    if (!res.ok || !data.ok) {
      throw new Error(data.error || "儲存群組失敗");
    }
    await loadShareGroups();
    resetGroupForm();
    showToast(isEdit ? `已更新分享群組「${name}」` : `已建立分享群組「${name}」`);
  } catch (err) {
    groupError.value = err.message || "儲存群組失敗";
  } finally {
    groupSaving.value = false;
  }
}

async function deleteShareGroup(grp) {
  if (!confirm(`確定要刪除分享群組「${grp.name}」嗎？已綁定此群組的筆記將不再透過此群組分享。`)) {
    return;
  }
  groupError.value = "";
  try {
    const res = await fetch(`/api/notes/groups/${encodeURIComponent(grp.id)}`, {
      method: "DELETE",
      credentials: "same-origin"
    });
    const data = await parseJsonSafe(res);
    if (!res.ok || !data.ok) {
      throw new Error(data.error || "刪除群組失敗");
    }
    editor.shared_group_ids = editor.shared_group_ids.filter((id) => id !== grp.id);
    if (groupForm.id === grp.id) resetGroupForm();
    await loadShareGroups();
    showToast(`已刪除分享群組「${grp.name}」`);
  } catch (err) {
    groupError.value = err.message || "刪除群組失敗";
  }
}

// ===== TOC 跳轉與圖片放大燈箱 =====
function scrollToHeading(headingId) {
  const el = document.getElementById(headingId);
  if (el) {
    el.scrollIntoView({ behavior: "smooth", block: "start" });
  }
}

function updateMarkdownImageMeta(targetImgIndex, patch) {
  const src = String(editor.content_md || "").replace(/\r\n/g, "\n").replace(/\r/g, "\n");
  const lines = src.split("\n");
  let inFence = false;
  let currentIdx = 0;
  let updated = false;

  const isSafeUrl = (u) => {
    const s = String(u || "").trim();
    return (
      (s.startsWith("/api/notes/media/notes/images/") && !s.includes("..")) ||
      /^https?:\/\/[^\s"'<>]+$/i.test(s)
    );
  };

  const nextLines = lines.map((line) => {
    const trimmed = line.trim();
    if (trimmed.startsWith("```")) {
      inFence = !inFence;
      return line;
    }
    if (inFence || updated) return line;
    return line.replace(/!\[([^\]]*)\]\(([^)\s]+)\)/g, (full, rawAlt, url) => {
      if (!isSafeUrl(url)) return full;
      const thisIdx = currentIdx;
      currentIdx += 1;
      if (thisIdx !== targetImgIndex) return full;
      updated = true;

      const parts = String(rawAlt || "").split("|");
      const baseAlt = (parts[0] || "").trim();
      let curSize = "";
      let curAlign = "left";
      for (let i = 1; i < parts.length; i += 1) {
        const tok = parts[i].trim().toLowerCase();
        if (tok === "left" || tok === "center" || tok === "right") {
          curAlign = tok;
        } else if (/^\d{2,4}(?:px|%)?$/i.test(tok)) {
          curSize = tok;
        }
      }

      const nextSize = patch.size !== undefined ? patch.size : curSize;
      const nextAlign = patch.align !== undefined ? patch.align : curAlign;

      const tokens = [];
      if (nextSize) tokens.push(nextSize);
      if (nextAlign && nextAlign !== "left") tokens.push(nextAlign);

      const nextAlt = tokens.length > 0 ? `${baseAlt}|${tokens.join("|")}` : baseAlt;
      return `![${nextAlt}](${url})`;
    });
  });

  if (updated) {
    editor.content_md = nextLines.join("\n");
  }
}

let activeImgResizeCleanup = null;
let lastResizeEndedAt = 0;

function stopActiveImgResize() {
  if (activeImgResizeCleanup) {
    activeImgResizeCleanup();
    activeImgResizeCleanup = null;
  }
}

function handlePreviewPointerDown(event) {
  const handle = event.target?.closest?.("[data-resize-handle]");
  if (!handle) return;

  const stage = handle.closest(".md-img-stage");
  const imgEl = stage?.querySelector("img");
  const badgeEl = stage?.querySelector(".md-img-size-badge");
  const imgIdx = Number(handle.getAttribute("data-img-index"));
  if (!stage || !imgEl || !Number.isInteger(imgIdx) || imgIdx < 0) return;

  event.preventDefault();
  event.stopPropagation();
  stopActiveImgResize();

  const startX = event.clientX;
  const startWidth = imgEl.getBoundingClientRect().width || 240;
  const containerWidth = stage.closest(".markdown-body")?.clientWidth || 720;
  const maxWidth = Math.max(160, Math.min(1200, Math.round(containerWidth)));
  const align = stage.getAttribute("data-align") || "left";
  const inFigure = Boolean(stage.closest(".md-figure"));
  const inFigureRow = Boolean(stage.closest(".md-figure-row"));
  const dragMultiplier =
    inFigure && !inFigureRow && align === "center"
      ? 2
      : inFigure && !inFigureRow && align === "right"
        ? -1
        : 1;
  let currentWidth = Math.round(startWidth);
  let moved = false;

  stage.classList.add("is-resizing");
  if (badgeEl) badgeEl.textContent = `${currentWidth} px`;

  const onMove = (ev) => {
    const dx = ev.clientX - startX;
    if (Math.abs(dx) > 2) moved = true;
    const rawW = startWidth + dx * dragMultiplier;
    currentWidth = Math.round(Math.max(80, Math.min(maxWidth, rawW)));
    imgEl.style.width = `${currentWidth}px`;
    imgEl.style.maxWidth = "100%";
    imgEl.style.maxHeight = "none";
    if (badgeEl) badgeEl.textContent = `${currentWidth} px`;
  };

  const cleanup = () => {
    stage.classList.remove("is-resizing");
    window.removeEventListener("pointermove", onMove);
    window.removeEventListener("pointerup", onUp);
    window.removeEventListener("pointercancel", onUp);
    document.body.style.userSelect = "";
    document.body.style.cursor = "";
  };

  const onUp = () => {
    cleanup();
    activeImgResizeCleanup = null;
    lastResizeEndedAt = Date.now();
    if (moved) {
      updateMarkdownImageMeta(imgIdx, { size: String(currentWidth) });
    }
  };

  document.body.style.userSelect = "none";
  document.body.style.cursor = align === "right" ? "nesw-resize" : "nwse-resize";
  window.addEventListener("pointermove", onMove);
  window.addEventListener("pointerup", onUp);
  window.addEventListener("pointercancel", onUp);
  activeImgResizeCleanup = cleanup;
}

function handlePreviewDblClick(event) {
  const handle = event.target?.closest?.("[data-resize-handle]");
  if (!handle) return;
  event.preventDefault();
  event.stopPropagation();
  const imgIdx = Number(handle.getAttribute("data-img-index"));
  if (Number.isInteger(imgIdx) && imgIdx >= 0) {
    updateMarkdownImageMeta(imgIdx, { size: "" });
    showToast("已還原圖片原尺寸");
  }
}

function handleMarkdownBodyClick(event) {
  const target = event.target;
  if (!target) return;
  if (Date.now() - lastResizeEndedAt < 200) return;

  const alignBtn = target.closest?.("[data-align-val]");
  if (alignBtn) {
    event.preventDefault();
    event.stopPropagation();
    const imgIdx = Number(alignBtn.getAttribute("data-img-index"));
    const alignVal = alignBtn.getAttribute("data-align-val") || "left";
    if (Number.isInteger(imgIdx) && imgIdx >= 0) {
      updateMarkdownImageMeta(imgIdx, { align: alignVal });
    }
    return;
  }

  if (target.closest?.("[data-resize-handle]")) return;

  const zoomBtn = target.closest?.("[data-lightbox-src]");
  if (zoomBtn) {
    const src = zoomBtn.getAttribute("data-lightbox-src") || zoomBtn.getAttribute("src");
    if (src) {
      lightboxUrl.value = src;
    }
  }
}

function handleKeydown(event) {
  // 編輯模式快捷鍵：Ctrl+Z / Cmd+Z 復原、Ctrl+Y 或 Ctrl+Shift+Z 重做
  if (
    mode.value === "edit" &&
    !groupModalOpen.value &&
    !showNotePhotoTipModal.value &&
    !lightboxUrl.value &&
    !event.isComposing &&
    (event.ctrlKey || event.metaKey) &&
    !event.altKey
  ) {
    const key = String(event.key || "").toLowerCase();
    const target = event.target;
    const isOtherField =
      target &&
      target !== textareaRef.value &&
      (target.tagName === "INPUT" ||
        target.tagName === "TEXTAREA" ||
        target.tagName === "SELECT" ||
        target.isContentEditable);

    if (!isOtherField) {
      if (key === "z" && !event.shiftKey) {
        event.preventDefault();
        undoEditor();
        return;
      }
      if ((key === "z" && event.shiftKey) || (key === "y" && !event.shiftKey)) {
        event.preventDefault();
        redoEditor();
        return;
      }
    }
  }

  if (event.key !== "Escape") return;
  if (openToolMenu.value) {
    openToolMenu.value = "";
  } else if (shareMemberDropdownOpen.value) {
    shareMemberDropdownOpen.value = false;
  } else if (groupMemberDropdownOpen.value) {
    groupMemberDropdownOpen.value = false;
  } else if (showNotePhotoTipModal.value) {
    showNotePhotoTipModal.value = false;
  } else if (lightboxUrl.value) {
    lightboxUrl.value = "";
  } else if (groupModalOpen.value) {
    groupModalOpen.value = false;
  }
}

onMounted(() => {
  if (isGuest.value) {
    activeScope.value = "public";
  } else {
    loadShareGroups();
  }
  loadNotes();
  window.addEventListener("keydown", handleKeydown);
});

onBeforeUnmount(() => {
  clearToast();
  stopActiveImgResize();
  window.removeEventListener("keydown", handleKeydown);
});
</script>

<template>
  <div class="notes-page">
    <!-- 頁首（主要操作已收斂至右側固定垂直置中功能列） -->
    <header class="notes-header">
      <div class="notes-header-copy">
        <div class="page-title-row">
          <h1 class="page-title">個人技術筆記</h1>
          <FeatureHelpModal guide-key="notes" />
        </div>
        <p class="page-sub">
          整理登山、溯溪、溪降與搜救技術筆記，支援圖文排版與自動章節目錄，並可彈性設定僅限自己、指定人員／群組或公開分享。
        </p>
      </div>
    </header>

    <!-- =================================================== -->
    <!-- 模式 A：瀏覽與閱讀筆記 -->
    <!-- =================================================== -->
    <template v-if="mode === 'read'">
      <!-- 分頁與搜尋列 -->
      <section class="toolbar-card">
        <div class="scope-tabs" role="tablist">
          <template v-if="!isGuest">
            <button
              type="button"
              role="tab"
              :aria-selected="activeScope === 'mine'"
              :class="['scope-tab', { active: activeScope === 'mine' }]"
              @click="switchScope('mine')"
            >
              我的筆記
              <span class="scope-count">{{ scopeCounts.mine }}</span>
            </button>
            <button
              type="button"
              role="tab"
              :aria-selected="activeScope === 'shared_with_me'"
              :class="['scope-tab', { active: activeScope === 'shared_with_me' }]"
              @click="switchScope('shared_with_me')"
            >
              分享給我
              <span class="scope-count">{{ scopeCounts.shared_with_me }}</span>
            </button>
          </template>
          <button
            type="button"
            role="tab"
            :aria-selected="activeScope === 'public' || isGuest"
            :class="['scope-tab', { active: activeScope === 'public' || isGuest }]"
            @click="switchScope('public')"
          >
            公開筆記庫
            <span class="scope-count">{{ scopeCounts.public }}</span>
          </button>
        </div>

        <div class="filter-controls">
          <input
            v-model="searchKeyword"
            type="text"
            class="text-input search-input"
            placeholder="搜尋標題、分類、標籤、摘要或作者..."
          />
          <select v-model="selectedCategory" class="text-input category-select">
            <option value="all">全部分類（{{ scopedNotes.length }}）</option>
            <option v-for="cat in availableCategories" :key="cat.name" :value="cat.name">
              {{ cat.name }}（{{ cat.count }}）
            </option>
          </select>
        </div>
      </section>

      <p v-if="listError" class="banner banner-error">{{ listError }}</p>

      <!-- 主閱讀工作區（左清單 ＋ 中正文 ＋ 有標題時自動展開右側目錄） -->
      <div :class="['notes-workspace', { 'has-toc': hasReadingToc }]">
        <!-- 左欄：筆記清單 -->
        <aside class="notes-list-panel">
          <div v-if="listLoading && notes.length === 0" class="empty-state">
            載入筆記中...
          </div>
          <div v-else-if="filteredNotes.length === 0" class="empty-state">
            <p class="empty-title">
              {{
                activeScope === "mine" && !isGuest
                  ? "尚無個人技術筆記"
                  : activeScope === "shared_with_me"
                    ? "目前還沒有人指定分享筆記給你"
                    : "目前尚無符合條件的公開筆記"
              }}
            </p>
            <button
              v-if="!isGuest && activeScope === 'mine'"
              type="button"
              class="btn btn-primary btn-sm"
              @click="startCreateNote"
            >
              ＋ 建立第一篇筆記
            </button>
          </div>
          <div v-else class="note-card-list">
            <button
              v-for="item in filteredNotes"
              :key="item.id"
              type="button"
              :class="['note-list-item', { active: item.id === activeNoteId }]"
              @click="openNote(item.id)"
            >
              <div class="nli-top">
                <span class="cat-chip">{{ item.category || "未分類" }}</span>
                <span :class="['vis-badge', `vis-${item.visibility}`]">
                  {{ getVisibilityInfo(item.visibility).label }}
                </span>
              </div>
              <div class="nli-title">{{ item.title }}</div>
              <div v-if="item.preview_text" class="nli-preview">
                {{ item.preview_text }}
              </div>
              <div v-if="item.tags && item.tags.length > 0" class="nli-tags">
                <span v-for="t in item.tags.slice(0, 3)" :key="t" class="mini-tag">
                  #{{ t }}
                </span>
                <span v-if="item.tags.length > 3" class="mini-tag">
                  +{{ item.tags.length - 3 }}
                </span>
              </div>
              <div class="nli-meta">
                <span>{{ item.author_name }}</span>
                <span>{{ (item.updated_at || item.created_at || "").slice(0, 10) }}</span>
              </div>
              <div
                v-if="item.visibility === 'shared' && formatShareBadgeText(item)"
                class="nli-share-note"
              >
                {{ formatShareBadgeText(item) }}
              </div>
            </button>
          </div>
        </aside>

        <!-- 中欄：筆記正文 -->
        <main class="note-reader-card">
          <div v-if="noteLoading" class="empty-state reader-empty">
            讀取筆記內容中...
          </div>
          <div v-else-if="noteError" class="banner banner-error">
            {{ noteError }}
          </div>
          <div v-else-if="!activeNote" class="empty-state reader-empty">
            <p class="empty-title">請從左側選擇一篇筆記閱讀</p>
            <p class="empty-sub">
              筆記支援多層章節自動目錄、圖文插圖放大與 Markdown 匯出。
            </p>
          </div>
          <template v-else>
            <div class="reader-head">
              <div class="reader-head-badges">
                <span class="cat-chip cat-chip-lg">{{ activeNote.category || "未分類" }}</span>
                <span :class="['vis-badge', `vis-${activeNote.visibility}`]">
                  {{ getVisibilityInfo(activeNote.visibility).label }}
                </span>
                <span
                  v-if="activeNote.visibility === 'shared' && formatShareBadgeText(activeNote)"
                  class="share-info-pill"
                >
                  {{ formatShareBadgeText(activeNote) }}
                </span>
              </div>
            </div>

            <h2 class="reader-title">{{ activeNote.title }}</h2>

            <div class="reader-author-bar">
              <div class="author-chip">
                <img
                  v-if="activeNote.author_avatar_url"
                  :src="activeNote.author_avatar_url"
                  :alt="activeNote.author_name"
                  class="author-avatar"
                />
                <span v-else class="author-avatar-fallback">
                  {{ getInitial(activeNote.author_name, activeNote.author_username) }}
                </span>
                <span class="author-name">{{ activeNote.author_name }}</span>
              </div>
              <span class="reader-time">
                最後更新：{{ activeNote.updated_at || activeNote.created_at }}
              </span>
            </div>

            <div v-if="activeNote.tags && activeNote.tags.length > 0" class="reader-tags">
              <span v-for="t in activeNote.tags" :key="t" class="tag-pill">#{{ t }}</span>
            </div>

            <!-- 作者檢視自己的「指定可見」名單明細 -->
            <div
              v-if="activeNote.is_mine && activeNote.visibility === 'shared'"
              class="share-detail-strip"
            >
              <span class="share-detail-label">可見對象：</span>
              <span
                v-for="g in activeNote.shared_groups || []"
                :key="`sg-${g.id}`"
                class="share-target-chip is-group"
              >
                👥 {{ g.name }}（{{ g.member_count }}人）
              </span>
              <span
                v-for="u in activeNote.shared_users || []"
                :key="`su-${u.id}`"
                class="share-target-chip"
              >
                {{ u.display_name }}
              </span>
              <span
                v-if="!(activeNote.shared_groups?.length || activeNote.shared_users?.length)"
                class="share-detail-empty"
              >
                尚未指定任何會員或群組（目前僅你自己可見）
              </span>
            </div>

            <!-- 小螢幕用收合目錄 -->
            <details
              v-if="renderedReading.headings.length > 0"
              class="mobile-toc-box"
            >
              <summary class="mobile-toc-summary">
                📑 章節目錄（{{ renderedReading.headings.length }} 節）
              </summary>
              <nav class="toc-list">
                <button
                  v-for="h in renderedReading.headings"
                  :key="`m-${h.id}`"
                  type="button"
                  :class="['toc-item', `toc-lvl-${h.level}`]"
                  @click="scrollToHeading(h.id)"
                >
                  {{ h.text }}
                </button>
              </nav>
            </details>

            <!-- 渲染後的 Markdown 正文 -->
            <article
              v-if="activeNote.content_md && activeNote.content_md.trim()"
              class="markdown-body"
              @click="handleMarkdownBodyClick"
              v-html="renderedReading.html"
            ></article>
            <div v-else class="empty-state">這篇筆記目前還沒有內文。</div>
          </template>
        </main>

        <!-- 右欄：自動章節目錄（桌機 sticky） -->
        <aside
          v-if="activeNote && renderedReading.headings.length > 0"
          class="toc-sidebar"
        >
          <div class="toc-card">
            <div class="toc-title">📑 章節目錄</div>
            <nav class="toc-list">
              <button
                v-for="h in renderedReading.headings"
                :key="h.id"
                type="button"
                :class="['toc-item', `toc-lvl-${h.level}`]"
                @click="scrollToHeading(h.id)"
              >
                {{ h.text }}
              </button>
            </nav>
          </div>
        </aside>
      </div>
    </template>

    <!-- =================================================== -->
    <!-- 模式 B：新增 / 編輯筆記工作區（僅正式會員） -->
    <!-- =================================================== -->
    <section v-else class="editor-shell">
      <div class="editor-top-bar">
        <div class="editor-top-left">
          <button type="button" class="btn btn-outline btn-sm" @click="cancelEdit">
            ← 返回清單
          </button>
          <h2 class="editor-heading">
            {{ editor.id ? "編輯技術筆記" : "新增技術筆記" }}
          </h2>
          <span v-if="!editor.id" class="draft-hint">草稿會自動暫存於本機</span>
        </div>
      </div>

      <p v-if="editorError" class="banner banner-error">{{ editorError }}</p>

      <!-- 1. 基本資訊 -->
      <div class="editor-card">
        <div class="editor-meta-grid">
          <div class="field field-title">
            <label class="field-label" for="note-title">
              筆記標題 <span class="req-star">*</span>
            </label>
            <input
              id="note-title"
              v-model="editor.title"
              type="text"
              maxlength="120"
              class="text-input"
              placeholder="例如：沙蛙 - 溯溪 Level 1 筆記、雙固定點垂降架設整理"
            />
          </div>

          <div class="field">
            <label class="field-label" for="note-category">分類／筆記本</label>
            <input
              id="note-category"
              v-model="editor.category"
              type="text"
              maxlength="40"
              class="text-input"
              placeholder="輸入或點下方快速分類"
            />
            <div class="preset-cat-row">
              <button
                v-for="cat in PRESET_CATEGORIES"
                :key="cat"
                type="button"
                :class="['preset-cat-btn', { active: editor.category === cat }]"
                @click="editor.category = cat"
              >
                {{ cat }}
              </button>
            </div>
          </div>

          <div class="field">
            <label class="field-label" for="note-tags">標籤（選填，打字自動補全既有標籤，Enter 或逗號新增）</label>
            <div class="tag-input-row">
              <div class="tag-combobox">
                <input
                  id="note-tags"
                  v-model="editor.tagInput"
                  type="text"
                  maxlength="60"
                  autocomplete="off"
                  class="text-input"
                  placeholder="輸入關鍵字自動補全既有標籤，或直接新增..."
                  @focus="tagDropdownOpen = true"
                  @input="handleTagInputChange"
                  @keydown="handleTagKeydown"
                  @blur="handleTagBlur"
                />
                <div
                  v-if="shouldShowTagDropdown"
                  class="tag-dropdown"
                  role="listbox"
                  @mousedown.prevent
                >
                  <button
                    v-for="(item, idx) in visibleTagSuggestions"
                    :key="item.name"
                    type="button"
                    role="option"
                    :aria-selected="idx === tagActiveIndex"
                    :class="['tag-dd-option', { active: idx === tagActiveIndex }]"
                    @mouseenter="tagActiveIndex = idx"
                    @click="selectTagSuggestion(item.name)"
                  >
                    <span class="tag-dd-name">#{{ item.name }}</span>
                    <span class="tag-dd-count">{{ item.count }} 篇</span>
                  </button>
                  <div v-if="remainingTagSuggestionCount > 0" class="tag-dd-more">
                    還有 {{ remainingTagSuggestionCount }} 個符合，請繼續輸入縮小範圍
                  </div>
                  <div
                    v-if="
                      activeTagQuery &&
                      !existingTagStats.some(
                        (t) => t.name.toLowerCase() === activeTagQuery.toLowerCase()
                      ) &&
                      !editor.tags.includes(activeTagQuery)
                    "
                    class="tag-dd-create"
                    @click="commitTagInput"
                  >
                    ＋ 建立新標籤 <strong>#{{ activeTagQuery }}</strong>（按 Enter）
                  </div>
                </div>
              </div>
              <button
                type="button"
                class="btn btn-outline btn-sm"
                @mousedown.prevent
                @click="commitTagInput"
              >
                加入
              </button>
            </div>
            <div v-if="editor.tags.length > 0" class="editor-tag-list">
              <span v-for="t in editor.tags" :key="t" class="tag-pill editable">
                #{{ t }}
                <button type="button" class="tag-del" @click="removeTag(t)">×</button>
              </span>
            </div>
          </div>

          <div class="field field-full">
            <label class="field-label" for="note-summary">簡短摘要（選填，留空將自動擷取內文開頭）</label>
            <input
              id="note-summary"
              v-model="editor.summary"
              type="text"
              maxlength="300"
              class="text-input"
              placeholder="一句話說明這篇筆記的重點內容..."
            />
          </div>
        </div>
      </div>

      <!-- 2. 隱私與分享權限設定 -->
      <div class="editor-card">
        <div class="card-subhead">
          <h3 class="subhead-title">隱私與可見權限</h3>
          <span v-if="editor.visibility === 'shared'" class="share-count-summary">
            目前共授權 {{ effectiveSharedMemberCount }} 位站內會員可檢視（唯讀）
          </span>
        </div>

        <div class="vis-picker-grid">
          <button
            v-for="vKey in ['private', 'shared', 'public']"
            :key="vKey"
            type="button"
            :class="['vis-option-card', { active: editor.visibility === vKey }]"
            @click="editor.visibility = vKey"
          >
            <span class="vis-opt-title">{{ getVisibilityInfo(vKey).label }}</span>
            <span class="vis-opt-desc">{{ getVisibilityInfo(vKey).desc }}</span>
          </button>
        </div>

        <!-- 選擇「指定人員可見」時顯示：常用分享群組 ＋ 個別指定會員 -->
        <div v-if="editor.visibility === 'shared'" class="share-picker-panel">
          <!-- A. 常用分享群組 -->
          <div class="share-subblock">
            <div class="share-subhead">
              <strong>常用分享群組（一鍵勾選整群）</strong>
              <button
                type="button"
                class="btn-link"
                @click="openGroupModal()"
              >
                ＋ 管理／新增群組
              </button>
            </div>
            <div v-if="shareGroups.length === 0" class="share-empty-hint">
              尚未建立常用分享群組，可點右上「＋ 管理／新增群組」建立（例如：溪降班同學、北搜小組）。
            </div>
            <div v-else class="group-check-grid">
              <label
                v-for="grp in shareGroups"
                :key="grp.id"
                :class="[
                  'group-check-pill',
                  { checked: editor.shared_group_ids.includes(grp.id) }
                ]"
              >
                <input
                  type="checkbox"
                  :checked="editor.shared_group_ids.includes(grp.id)"
                  @change="toggleShareGroup(grp.id)"
                />
                <span class="gc-name">👥 {{ grp.name }}</span>
                <span class="gc-cnt">{{ grp.member_count }} 人</span>
              </label>
            </div>
          </div>

          <!-- B. 個別指定站內會員（打字搜尋下拉＋已選標籤，避免會員多時版面過長） -->
          <div class="share-subblock">
            <div class="share-subhead">
              <strong>個別指定站內會員（已選 {{ editor.shared_user_ids.length }} 位）</strong>
            </div>

            <div class="member-combobox">
              <input
                v-model="shareMemberSearch"
                type="text"
                class="text-input member-combo-input"
                placeholder="輸入姓名或帳號搜尋，點選加入指定會員..."
                @focus="shareMemberDropdownOpen = true"
                @input="shareMemberDropdownOpen = true"
                @blur="shareMemberDropdownOpen = false"
              />
              <div
                v-if="shareMemberDropdownOpen"
                class="member-dropdown"
                @mousedown.prevent
              >
                <div v-if="visibleShareMemberSuggestions.length === 0" class="member-dd-empty">
                  找不到符合的正式會員
                </div>
                <template v-else>
                  <button
                    v-for="m in visibleShareMemberSuggestions"
                    :key="m.id"
                    type="button"
                    :class="[
                      'member-dd-option',
                      { selected: editor.shared_user_ids.includes(m.id) }
                    ]"
                    @click="toggleShareMember(m.id)"
                  >
                    <span class="dd-opt-main">
                      <span class="mc-name">{{ m.display_name }}</span>
                      <span class="mc-user">@{{ m.username }}</span>
                    </span>
                    <span class="dd-opt-state">
                      {{ editor.shared_user_ids.includes(m.id) ? "✓ 已加入" : "＋ 加入" }}
                    </span>
                  </button>
                  <div v-if="remainingShareMemberCount > 0" class="member-dd-more">
                    還有 {{ remainingShareMemberCount }} 位符合，請繼續輸入關鍵字縮小範圍
                  </div>
                </template>
              </div>
            </div>

            <div v-if="editor.shared_user_ids.length > 0" class="selected-members-row">
              <span
                v-for="uid in editor.shared_user_ids"
                :key="`sel-${uid}`"
                class="share-target-chip"
              >
                {{ memberById.get(uid)?.display_name || uid }}
                <small v-if="memberById.get(uid)?.username" class="chip-user">
                  @{{ memberById.get(uid)?.username }}
                </small>
                <button
                  type="button"
                  class="tag-del"
                  title="移除"
                  @click="toggleShareMember(uid)"
                >
                  ×
                </button>
              </span>
            </div>
            <div v-else class="share-empty-inline">
              尚未單獨指定會員（點上方輸入框即可搜尋加入）
            </div>
          </div>
        </div>
      </div>

      <!-- 3. Markdown 編輯器 ＋ 即時預覽 -->
      <div class="editor-card editor-body-card">
        <div class="md-toolbar">
          <div class="md-tool-group">
            <button
              type="button"
              class="md-tool-btn"
              title="復原上一動（Ctrl+Z）"
              :disabled="!canUndo"
              @click="undoEditor"
            >
              ↶
            </button>
            <button
              type="button"
              class="md-tool-btn"
              title="重做（Ctrl+Y / Ctrl+Shift+Z）"
              :disabled="!canRedo"
              @click="redoEditor"
            >
              ↷
            </button>
            <span class="md-tool-sep" aria-hidden="true"></span>
            <button type="button" class="md-tool-btn" title="大標題 H1" @click="insertLinePrefix('# ', '大標題')">H1</button>
            <button type="button" class="md-tool-btn" title="章節標題 H2" @click="insertLinePrefix('## ', '章節標題')">H2</button>
            <button type="button" class="md-tool-btn" title="子標題 H3" @click="insertLinePrefix('### ', '子標題')">H3</button>
            <button type="button" class="md-tool-btn" title="粗體" @click="insertAroundSelection('**', '**', '重點文字')"><strong>B</strong></button>
            <button type="button" class="md-tool-btn" title="斜體" @click="insertAroundSelection('*', '*', '斜體文字')"><em>I</em></button>

            <!-- 項目清單樣式下拉（UL / 核取方塊） -->
            <div class="md-menu-wrap">
              <button
                type="button"
                :class="['md-tool-btn', { active: openToolMenu === 'ul' }]"
                title="選擇項目符號或核取清單類型"
                @click="toggleToolMenu('ul')"
                @blur="openToolMenu === 'ul' && (openToolMenu = '')"
              >
                • 清單 ▾
              </button>
              <div
                v-if="openToolMenu === 'ul'"
                class="md-tool-menu"
                @mousedown.prevent
              >
                <button
                  v-for="opt in UL_STYLE_OPTIONS"
                  :key="opt.id"
                  type="button"
                  class="md-tool-menu-item"
                  @click="applyUlStyle(opt)"
                >
                  {{ opt.label }}
                </button>
              </div>
            </div>

            <!-- 編號清單樣式下拉（多種編號格式） -->
            <div class="md-menu-wrap">
              <button
                type="button"
                :class="['md-tool-btn', { active: openToolMenu === 'ol' }]"
                title="選擇編號清單類型（支援多行反白自動遞增編號）"
                @click="toggleToolMenu('ol')"
                @blur="openToolMenu === 'ol' && (openToolMenu = '')"
              >
                1. 編號 ▾
              </button>
              <div
                v-if="openToolMenu === 'ol'"
                class="md-tool-menu"
                @mousedown.prevent
              >
                <button
                  v-for="opt in OL_STYLE_OPTIONS"
                  :key="opt.id"
                  type="button"
                  class="md-tool-menu-item"
                  @click="applyOlStyle(opt.id)"
                >
                  {{ opt.label }}
                </button>
              </div>
            </div>

            <!-- 縮排與退縮（亦支援 Tab / Shift+Tab） -->
            <button
              type="button"
              class="md-tool-btn"
              title="減少縮排（快捷鍵 Shift + Tab）"
              @click="indentSelection(-1)"
            >
              ⇤ 退縮
            </button>
            <button
              type="button"
              class="md-tool-btn"
              title="增加縮排（快捷鍵 Tab，可多行反白一起縮排）"
              @click="indentSelection(1)"
            >
              ⇥ 縮排
            </button>

            <!-- 重點區塊多色下拉 -->
            <div class="md-menu-wrap">
              <button
                type="button"
                :class="['md-tool-btn', { active: openToolMenu === 'quote' }]"
                title="選擇重點提醒區塊顏色"
                @click="toggleToolMenu('quote')"
                @blur="openToolMenu === 'quote' && (openToolMenu = '')"
              >
                ❝ 重點 ▾
              </button>
              <div
                v-if="openToolMenu === 'quote'"
                class="md-tool-menu"
                @mousedown.prevent
              >
                <button
                  v-for="opt in QUOTE_COLOR_OPTIONS"
                  :key="opt.id"
                  type="button"
                  class="md-tool-menu-item md-quote-opt"
                  @click="applyQuoteColor(opt)"
                >
                  <span class="quote-swatch" :style="{ backgroundColor: opt.swatch }"></span>
                  <span>{{ opt.label }}</span>
                </button>
              </div>
            </div>
            <button type="button" class="md-tool-btn" title="超連結或影片連結" @click="insertLinkTemplate">🔗 連結</button>
            <button
              type="button"
              class="md-tool-btn"
              :disabled="uploadingImage"
              @click="handleOpenNoteImagePicker"
            >
              {{
                uploadingImage
                  ? uploadingImageCount.total > 0
                    ? `上傳中 ${uploadingImageCount.done}/${uploadingImageCount.total}...`
                    : "上傳圖片中..."
                  : "📷 插入圖片"
              }}
            </button>
            <button
              type="button"
              class="md-tool-btn"
              title="從本機匯入 .md 或 .txt 檔"
              @click="mdFileInputRef?.click()"
            >
              📄 匯入 .md
            </button>
            <input
              id="tech-note-image-input"
              ref="imageInputRef"
              type="file"
              accept="image/*"
              multiple
              hidden
              @change="handleImageFileChange"
            />
            <input
              ref="mdFileInputRef"
              type="file"
              accept=".md,.markdown,.txt,text/markdown,text/plain"
              hidden
              @change="handleImportMdFile"
            />
          </div>

          <div class="view-mode-switch">
            <button
              type="button"
              :class="['vm-btn', { active: editorViewMode === 'write' }]"
              @click="editorViewMode = 'write'"
            >
              編輯
            </button>
            <button
              type="button"
              :class="['vm-btn', { active: editorViewMode === 'split' }]"
              @click="editorViewMode = 'split'"
            >
              分割預覽
            </button>
            <button
              type="button"
              :class="['vm-btn', { active: editorViewMode === 'preview' }]"
              @click="editorViewMode = 'preview'"
            >
              預覽
            </button>
          </div>
        </div>

        <!-- 圖片批次壓縮與上傳進度條 -->
        <div
          v-if="uploadingImage"
          class="note-upload-progress"
          role="status"
          aria-live="polite"
        >
          <div class="note-upload-progress-row">
            <span class="note-upload-spinner" aria-hidden="true"></span>
            <span>{{ uploadingImageProgress || "正在壓縮並上傳圖片..." }}</span>
          </div>
          <div v-if="uploadingImageCount.total > 0" class="note-upload-track">
            <div
              class="note-upload-fill"
              :style="{
                width: `${Math.min(100, Math.round((uploadingImageCount.done / uploadingImageCount.total) * 100))}%`
              }"
            ></div>
          </div>
        </div>

        <div
          :class="[
            'editor-panes',
            `mode-${editorViewMode}`,
            { 'is-dragover': isDragOverEditor }
          ]"
          @dragover.prevent="isDragOverEditor = true"
          @dragleave.prevent="isDragOverEditor = false"
          @drop.prevent="handleEditorDrop"
        >
          <div v-if="editorViewMode !== 'preview'" class="editor-write-pane">
            <textarea
              ref="textareaRef"
              v-model="editor.content_md"
              class="md-textarea"
              placeholder="使用 Markdown 撰寫技術筆記（# 章節標題會自動產生目錄）&#10;&#10;按 Tab / Shift+Tab 可快速縮排；Ctrl+Z 復原上一動；清單換行會自動接續編號；支援 Ctrl+V 貼上截圖或拖曳圖片上傳！"
              @beforeinput="handleTextareaBeforeInput"
              @keydown="handleTextareaKeydown"
              @paste="handleEditorPaste"
            ></textarea>
            <div class="editor-write-footer">
              <span>提示：Ctrl+Z 復原／Ctrl+Y 重做；按 Tab／Shift+Tab 縮排；支援直接貼上或拖曳圖片。</span>
              <span>{{ editor.content_md.length }} 字元</span>
            </div>
          </div>

          <div v-if="editorViewMode !== 'write'" class="editor-preview-pane">
            <div class="preview-pane-label">
              即時預覽（共 {{ renderedPreview.headings.length }} 個章節・移到圖片可切左中右對齊與拖曳角落縮放）
            </div>
            <div
              v-if="editor.content_md.trim()"
              class="markdown-body"
              @pointerdown="handlePreviewPointerDown"
              @dblclick="handlePreviewDblClick"
              @click="handleMarkdownBodyClick"
              v-html="renderedPreview.html"
            ></div>
            <div v-else class="preview-empty">左側輸入內容後，這裡會即時顯示排版效果…</div>
          </div>
        </div>
      </div>
    </section>

    <!-- 常用分享群組管理彈窗 -->
    <Teleport to="body">
      <div
        v-if="groupModalOpen"
        class="modal-backdrop"
        role="dialog"
        aria-modal="true"
        aria-labelledby="group-modal-title"
        @mousedown.self="groupModalOpen = false"
      >
        <div class="modal-card group-modal-card">
          <div class="modal-head">
            <div>
              <h3 id="group-modal-title" class="modal-title">👥 常用分享群組管理</h3>
              <p class="modal-sub">
                建立常用夥伴名單（如「溪降班同學」、「北搜小組」），分享筆記時一鍵勾選即可套用；修改群組成員時，已綁定該群組的筆記會自動同步權限。
              </p>
            </div>
            <button
              type="button"
              class="modal-close-btn"
              aria-label="關閉"
              @click="groupModalOpen = false"
            >
              ✕
            </button>
          </div>

          <p v-if="groupError" class="banner banner-error">{{ groupError }}</p>

          <div class="group-modal-grid">
            <!-- 左：現有群組清單 -->
            <div class="group-list-col">
              <div class="group-col-head">
                <strong>我的分享群組（{{ shareGroups.length }}）</strong>
                <button
                  v-if="groupForm.id"
                  type="button"
                  class="btn-link"
                  @click="resetGroupForm"
                >
                  ＋ 改為新增群組
                </button>
              </div>
              <div v-if="shareGroups.length === 0" class="share-empty-hint">
                尚未建立任何群組，請從右側建立第一個分享群組。
              </div>
              <div v-else class="group-saved-list">
                <div
                  v-for="grp in shareGroups"
                  :key="grp.id"
                  :class="['group-saved-item', { editing: groupForm.id === grp.id }]"
                >
                  <div class="gsi-info">
                    <div class="gsi-name">{{ grp.name }}</div>
                    <div class="gsi-sub">{{ grp.member_count }} 位成員</div>
                  </div>
                  <div class="gsi-actions">
                    <button
                      type="button"
                      class="btn btn-outline btn-xs"
                      @click="openGroupModal(grp)"
                    >
                      編輯
                    </button>
                    <button
                      type="button"
                      class="btn btn-danger-outline btn-xs"
                      @click="deleteShareGroup(grp)"
                    >
                      刪除
                    </button>
                  </div>
                </div>
              </div>
            </div>

            <!-- 右：新增 / 編輯群組表單 -->
            <div class="group-form-col">
              <div class="group-col-head">
                <strong>{{ groupForm.id ? "編輯群組" : "新增分享群組" }}</strong>
                <span class="gc-cnt">已勾選 {{ groupForm.member_ids.length }} 人</span>
              </div>

              <div class="field">
                <label class="field-label" for="grp-name">群組名稱 *</label>
                <input
                  id="grp-name"
                  v-model="groupForm.name"
                  type="text"
                  maxlength="50"
                  class="text-input"
                  placeholder="例如：沙蛙溪降班、北搜小組"
                />
              </div>

              <div class="field">
                <label class="field-label" for="grp-member-search">選擇群組成員</label>
                <div class="member-combobox">
                  <input
                    id="grp-member-search"
                    v-model="groupMemberSearch"
                    type="text"
                    class="text-input"
                    placeholder="輸入姓名或帳號搜尋，點選加入群組..."
                    @focus="groupMemberDropdownOpen = true"
                    @input="groupMemberDropdownOpen = true"
                    @blur="groupMemberDropdownOpen = false"
                  />
                  <div
                    v-if="groupMemberDropdownOpen"
                    class="member-dropdown"
                    @mousedown.prevent
                  >
                    <div v-if="visibleGroupMemberSuggestions.length === 0" class="member-dd-empty">
                      找不到符合的正式會員
                    </div>
                    <template v-else>
                      <button
                        v-for="m in visibleGroupMemberSuggestions"
                        :key="`gm-${m.id}`"
                        type="button"
                        :class="[
                          'member-dd-option',
                          { selected: groupForm.member_ids.includes(m.id) }
                        ]"
                        @click="toggleGroupFormMember(m.id)"
                      >
                        <span class="dd-opt-main">
                          <span class="mc-name">{{ m.display_name }}</span>
                          <span class="mc-user">@{{ m.username }}</span>
                        </span>
                        <span class="dd-opt-state">
                          {{ groupForm.member_ids.includes(m.id) ? "✓ 已加入" : "＋ 加入" }}
                        </span>
                      </button>
                      <div v-if="remainingGroupMemberCount > 0" class="member-dd-more">
                        還有 {{ remainingGroupMemberCount }} 位符合，請繼續輸入關鍵字縮小範圍
                      </div>
                    </template>
                  </div>
                </div>
              </div>

              <div v-if="groupForm.member_ids.length > 0" class="selected-members-row modal-selected-box">
                <span
                  v-for="uid in groupForm.member_ids"
                  :key="`gsel-${uid}`"
                  class="share-target-chip"
                >
                  {{ memberById.get(uid)?.display_name || uid }}
                  <small v-if="memberById.get(uid)?.username" class="chip-user">
                    @{{ memberById.get(uid)?.username }}
                  </small>
                  <button
                    type="button"
                    class="tag-del"
                    title="移除"
                    @click="toggleGroupFormMember(uid)"
                  >
                    ×
                  </button>
                </span>
              </div>
              <div v-else class="share-empty-inline">
                尚未加入任何群組成員（點上方搜尋框即可快速挑選）
              </div>

              <div class="group-form-actions">
                <button
                  v-if="groupForm.id"
                  type="button"
                  class="btn btn-outline btn-sm"
                  :disabled="groupSaving"
                  @click="resetGroupForm"
                >
                  取消編輯
                </button>
                <button
                  type="button"
                  class="btn btn-primary btn-sm"
                  :disabled="groupSaving"
                  @click="saveShareGroup"
                >
                  {{ groupSaving ? "儲存中..." : groupForm.id ? "更新群組" : "建立群組" }}
                </button>
              </div>
            </div>
          </div>
        </div>
      </div>
    </Teleport>

    <!-- 圖片放大燈箱 -->
    <Teleport to="body">
      <div
        v-if="lightboxUrl"
        class="lightbox-backdrop"
        @mousedown.self="lightboxUrl = ''"
      >
        <button
          type="button"
          class="lightbox-close"
          aria-label="關閉圖片預覽"
          @click="lightboxUrl = ''"
        >
          ✕
        </button>
        <img :src="lightboxUrl" alt="放大檢視" class="lightbox-img" />
      </div>
    </Teleport>

    <!-- 批次插入圖片前小提醒彈窗（含 iPhone 大量選取說明） -->
    <Teleport to="body">
      <div
        v-if="showNotePhotoTipModal"
        class="modal-backdrop note-photo-tip-backdrop"
        @mousedown.self="showNotePhotoTipModal = false"
      >
        <div
          class="note-photo-tip-card"
          role="dialog"
          aria-modal="true"
          aria-labelledby="note-photo-tip-title"
        >
          <div class="modal-head note-photo-tip-head">
            <h3 id="note-photo-tip-title" class="modal-title">📷 插入圖片小提醒</h3>
            <button
              type="button"
              class="modal-close-btn"
              aria-label="關閉視窗"
              @click="showNotePhotoTipModal = false"
            >
              ✕
            </button>
          </div>

          <div class="note-photo-tip-body">
            <ul class="note-photo-tip-list">
              <li>
                <strong>手機／iPhone 一次選取多張圖片時</strong>：在相簿按下右上角「<strong>✓</strong>」後，手機會先在背景下載並轉檔，畫面可能停留數十秒沒有動靜，<strong>屬正常處理中，請耐心等候、切勿重複點擊「✓」</strong>。
              </li>
              <li>
                <strong>建議分批選取（每次約 20～30 張）</strong>：上傳速度最快也最不易閃退，插入後可隨時再次點選補加更多圖片。
              </li>
            </ul>

            <label class="note-photo-tip-dismiss">
              <input v-model="dontShowNotePhotoTipAgain" type="checkbox" />
              <span>我知道了，之後不再顯示此提醒</span>
            </label>
          </div>

          <div class="note-photo-tip-footer">
            <button
              type="button"
              class="btn btn-outline btn-sm"
              @click="showNotePhotoTipModal = false"
            >
              取消
            </button>
            <label
              for="tech-note-image-input"
              class="btn btn-primary btn-sm note-photo-tip-pick-btn"
              @click="confirmNotePhotoPickTip"
            >
              選擇圖片開始上傳
            </label>
          </div>
        </div>
      </div>
    </Teleport>

    <!-- 右側固定垂直置中功能列（手機版自動改為底部橫排） -->
    <aside v-if="showFloatingToolbar" class="floating-toolbar" aria-label="功能列">
      <template v-if="mode === 'read'">
        <!-- 1. 新增筆記（遊客隱藏） -->
        <button
          v-if="!isGuest"
          type="button"
          class="toolbar-btn toolbar-primary"
          @click="startCreateNote"
        >
          <svg
            class="toolbar-icon"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="2"
            stroke-linecap="round"
            stroke-linejoin="round"
          >
            <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
            <polyline points="14 2 14 8 20 8" />
            <line x1="12" y1="18" x2="12" y2="12" />
            <line x1="9" y1="15" x2="15" y2="15" />
          </svg>
          <span v-if="hasLocalDraft" class="toolbar-draft-dot" aria-hidden="true"></span>
          <span class="mobile-label">{{ hasLocalDraft ? "繼續編輯" : "新增" }}</span>
          <span class="toolbar-tooltip">
            {{ hasLocalDraft ? "繼續編輯筆記" : "新增技術筆記" }}
          </span>
        </button>

        <!-- 2. 常用分享群組管理（遊客隱藏） -->
        <button
          v-if="!isGuest"
          type="button"
          class="toolbar-btn toolbar-group"
          @click="openGroupModal()"
        >
          <svg
            class="toolbar-icon"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="2"
            stroke-linecap="round"
            stroke-linejoin="round"
          >
            <path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2" />
            <circle cx="9" cy="7" r="4" />
            <path d="M23 21v-2a4 4 0 0 0-3-3.87" />
            <path d="M16 3.13a4 4 0 0 1 0 7.75" />
          </svg>
          <span v-if="shareGroups.length > 0" class="toolbar-badge">
            {{ shareGroups.length }}
          </span>
          <span class="mobile-label">群組</span>
          <span class="toolbar-tooltip">
            管理常用分享群組（{{ shareGroups.length }}）
          </span>
        </button>

        <div v-if="!isGuest && activeNote" class="toolbar-divider"></div>

        <!-- 3. 編輯目前筆記（僅作者） -->
        <button
          v-if="!isGuest && activeNote?.can_edit"
          type="button"
          class="toolbar-btn toolbar-edit"
          @click="startEditNote(activeNote)"
        >
          <svg
            class="toolbar-icon"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="2"
            stroke-linecap="round"
            stroke-linejoin="round"
          >
            <path d="M12 20h9" />
            <path d="M16.5 3.5a2.121 2.121 0 0 1 3 3L7 19l-4 1 1-4L16.5 3.5z" />
          </svg>
          <span class="mobile-label">編輯</span>
          <span class="toolbar-tooltip">編輯此篇筆記</span>
        </button>

        <!-- 4. 匯出 Markdown（所有人皆可） -->
        <button
          v-if="activeNote"
          type="button"
          class="toolbar-btn toolbar-export"
          @click="exportActiveNoteMarkdown"
        >
          <svg
            class="toolbar-icon"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="2"
            stroke-linecap="round"
            stroke-linejoin="round"
          >
            <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
            <polyline points="7 10 12 15 17 10" />
            <line x1="12" y1="15" x2="12" y2="3" />
          </svg>
          <span class="mobile-label">匯出</span>
          <span class="toolbar-tooltip">匯出 Markdown（.md）</span>
        </button>

        <!-- 5. 刪除目前筆記（僅作者） -->
        <button
          v-if="!isGuest && activeNote?.can_edit"
          type="button"
          class="toolbar-btn toolbar-danger"
          :disabled="deletingId === activeNote.id"
          @click="deleteActiveNote"
        >
          <svg
            class="toolbar-icon"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="2"
            stroke-linecap="round"
            stroke-linejoin="round"
          >
            <polyline points="3 6 5 6 21 6" />
            <path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6" />
            <path d="M10 11v6" />
            <path d="M14 11v6" />
            <path d="M9 6V4a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2" />
          </svg>
          <span class="mobile-label">刪除</span>
          <span class="toolbar-tooltip">
            {{ deletingId === activeNote.id ? "刪除中..." : "永久刪除此篇筆記" }}
          </span>
        </button>
      </template>

      <template v-else>
        <!-- 編輯模式：1. 儲存／發佈 -->
        <button
          type="button"
          class="toolbar-btn toolbar-primary"
          :disabled="saving || uploadingImage"
          @click="saveNote"
        >
          <svg
            class="toolbar-icon"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="2"
            stroke-linecap="round"
            stroke-linejoin="round"
          >
            <path d="M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2z" />
            <polyline points="17 21 17 13 7 13 7 21" />
            <polyline points="7 3 7 8 15 8" />
          </svg>
          <span class="mobile-label">{{ saving ? "儲存中" : "儲存" }}</span>
          <span class="toolbar-tooltip">
            {{ saving ? "儲存中..." : editor.id ? "儲存變更" : "發佈技術筆記" }}
          </span>
        </button>

        <!-- 編輯模式：2. 開新空白筆記 -->
        <button
          type="button"
          class="toolbar-btn toolbar-edit"
          :disabled="saving || uploadingImage"
          @click="startBlankNote"
        >
          <svg
            class="toolbar-icon"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="2"
            stroke-linecap="round"
            stroke-linejoin="round"
          >
            <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
            <polyline points="14 2 14 8 20 8" />
            <line x1="12" y1="18" x2="12" y2="12" />
            <line x1="9" y1="15" x2="15" y2="15" />
          </svg>
          <span class="mobile-label">開新</span>
          <span class="toolbar-tooltip">開啟全新空白筆記</span>
        </button>

        <!-- 編輯模式：3. 匯入 .md -->
        <button
          type="button"
          class="toolbar-btn toolbar-export"
          :disabled="saving"
          @click="mdFileInputRef?.click()"
        >
          <svg
            class="toolbar-icon"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="2"
            stroke-linecap="round"
            stroke-linejoin="round"
          >
            <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
            <polyline points="17 8 12 3 7 8" />
            <line x1="12" y1="3" x2="12" y2="15" />
          </svg>
          <span class="mobile-label">匯入</span>
          <span class="toolbar-tooltip">從本機匯入 .md 檔</span>
        </button>

        <!-- 編輯模式：3. 管理分享群組 -->
        <button
          type="button"
          class="toolbar-btn toolbar-group"
          @click="openGroupModal()"
        >
          <svg
            class="toolbar-icon"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="2"
            stroke-linecap="round"
            stroke-linejoin="round"
          >
            <path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2" />
            <circle cx="9" cy="7" r="4" />
            <path d="M23 21v-2a4 4 0 0 0-3-3.87" />
            <path d="M16 3.13a4 4 0 0 1 0 7.75" />
          </svg>
          <span v-if="shareGroups.length > 0" class="toolbar-badge">
            {{ shareGroups.length }}
          </span>
          <span class="mobile-label">群組</span>
          <span class="toolbar-tooltip">管理常用分享群組</span>
        </button>

        <div class="toolbar-divider"></div>

        <!-- 編輯模式：4. 取消並返回清單 -->
        <button
          type="button"
          class="toolbar-btn toolbar-back"
          :disabled="saving"
          @click="cancelEdit"
        >
          <svg
            class="toolbar-icon"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="2"
            stroke-linecap="round"
            stroke-linejoin="round"
          >
            <line x1="19" y1="12" x2="5" y2="12" />
            <polyline points="12 19 5 12 12 5" />
          </svg>
          <span class="mobile-label">返回</span>
          <span class="toolbar-tooltip">取消並返回筆記清單</span>
        </button>
      </template>
    </aside>

    <!-- 底部深色浮動小提示（Toast） -->
    <Transition name="notes-toast-fade">
      <div v-if="toastMessage" class="notes-toast" role="status">
        <span>{{ toastMessage }}</span>
        <button type="button" class="notes-toast-close" @click="clearToast">✕</button>
      </div>
    </Transition>
  </div>
</template>

<style scoped>
.notes-page {
  max-width: 1380px;
  margin: 0 auto;
  padding: 20px 84px 48px 20px;
  color: #0f172a;
}

.notes-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
  margin-bottom: 16px;
}

.page-title-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 4px;
}

.page-title {
  margin: 0;
  font-size: 1.55rem;
  font-weight: 800;
  color: #0f172a;
}

.page-sub {
  margin: 0;
  font-size: 0.9rem;
  color: #475569;
  line-height: 1.5;
}

.header-actions {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-shrink: 0;
}

/* 通用按鈕與輸入 */
.btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  padding: 8px 14px;
  border-radius: 9px;
  font-size: 0.88rem;
  font-weight: 600;
  cursor: pointer;
  border: 1px solid transparent;
  transition: background-color 0.15s ease, border-color 0.15s ease, color 0.15s ease;
}

.btn:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}

.btn-sm {
  padding: 6px 12px;
  font-size: 0.82rem;
}

.btn-xs {
  padding: 4px 9px;
  font-size: 0.76rem;
}

.btn-primary {
  background: #0284c7;
  color: #ffffff;
}

.btn-primary:hover:not(:disabled) {
  background: #0369a1;
}

.btn-outline {
  background: #ffffff;
  color: #334155;
  border-color: #cbd5e1;
}

.btn-outline:hover:not(:disabled) {
  background: #f8fafc;
  border-color: #94a3b8;
}

.btn-danger-outline {
  background: #ffffff;
  color: #dc2626;
  border-color: #fecaca;
}

.btn-danger-outline:hover:not(:disabled) {
  background: #fef2f2;
  border-color: #f87171;
}

.btn-link {
  border: none;
  background: transparent;
  color: #0284c7;
  font-size: 0.82rem;
  font-weight: 700;
  cursor: pointer;
  padding: 2px 4px;
}

.btn-link:hover {
  text-decoration: underline;
}

.text-input {
  width: 100%;
  box-sizing: border-box;
  padding: 8px 11px;
  border-radius: 9px;
  border: 1px solid #cbd5e1;
  background: #ffffff;
  color: #0f172a;
  font-size: 0.88rem;
  outline: none;
  transition: border-color 0.15s ease, box-shadow 0.15s ease;
}

.text-input:focus {
  border-color: #0284c7;
  box-shadow: 0 0 0 3px rgba(2, 132, 199, 0.12);
}

.banner {
  padding: 10px 14px;
  border-radius: 10px;
  font-size: 0.88rem;
  margin: 0 0 14px;
}

.banner-error {
  background: #fef2f2;
  border: 1px solid #fecaca;
  color: #b91c1c;
}

/* 頂部分頁與搜尋卡 */
.toolbar-card {
  background: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 13px;
  padding: 12px 16px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  margin-bottom: 16px;
}

.scope-tabs {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.scope-tab {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 7px 13px;
  border-radius: 999px;
  border: 1px solid #cbd5e1;
  background: #f8fafc;
  color: #334155;
  font-size: 0.86rem;
  font-weight: 600;
  cursor: pointer;
  transition: background-color 0.15s ease, border-color 0.15s ease, color 0.15s ease;
}

.scope-tab:hover {
  background: #f0f9ff;
  border-color: #7dd3fc;
  color: #0369a1;
}

.scope-tab.active {
  background: #0284c7;
  border-color: #0284c7;
  color: #ffffff;
}

.scope-count {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 20px;
  height: 18px;
  padding: 0 6px;
  border-radius: 999px;
  font-size: 0.74rem;
  font-weight: 700;
  background: rgba(15, 23, 42, 0.08);
}

.scope-tab.active .scope-count {
  background: rgba(255, 255, 255, 0.24);
  color: #ffffff;
}

.filter-controls {
  display: flex;
  align-items: center;
  gap: 10px;
  flex: 1 1 320px;
  max-width: 520px;
}

.search-input {
  flex: 1 1 auto;
}

.category-select {
  width: 175px;
  flex-shrink: 0;
}

/* 主閱讀工作區（無目錄時 2 欄撐滿，有目錄時自動切 3 欄） */
.notes-workspace {
  display: grid;
  grid-template-columns: 300px minmax(0, 1fr);
  gap: 16px;
  align-items: start;
}

.notes-workspace.has-toc {
  grid-template-columns: 300px minmax(0, 1fr) 220px;
}

.notes-list-panel {
  background: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 13px;
  padding: 10px;
  max-height: calc(100vh - 190px);
  overflow-y: auto;
  position: sticky;
  top: 74px;
}

.note-card-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.note-list-item {
  width: 100%;
  text-align: left;
  padding: 11px 12px;
  border-radius: 10px;
  border: 1px solid #e2e8f0;
  background: #ffffff;
  cursor: pointer;
  display: flex;
  flex-direction: column;
  gap: 6px;
  transition: border-color 0.15s ease, background-color 0.15s ease;
}

.note-list-item:hover {
  background: #f8fafc;
  border-color: #bae6fd;
}

.note-list-item.active {
  background: #f0f9ff;
  border-color: #0284c7;
  box-shadow: 0 0 0 2px rgba(2, 132, 199, 0.12);
}

.nli-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
}

.nli-title {
  font-size: 0.94rem;
  font-weight: 700;
  color: #0f172a;
  line-height: 1.35;
}

.nli-preview {
  font-size: 0.79rem;
  color: #64748b;
  line-height: 1.45;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.nli-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}

.mini-tag {
  font-size: 0.72rem;
  color: #0369a1;
  background: #e0f2fe;
  padding: 1px 6px;
  border-radius: 6px;
}

.nli-meta {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 0.74rem;
  color: #64748b;
}

.nli-share-note {
  font-size: 0.73rem;
  color: #6d28d9;
  background: #f5f3ff;
  padding: 2px 7px;
  border-radius: 6px;
  width: fit-content;
}

.cat-chip {
  display: inline-flex;
  align-items: center;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 0.73rem;
  font-weight: 700;
  background: #f1f5f9;
  color: #334155;
}

.cat-chip-lg {
  font-size: 0.78rem;
  padding: 3px 10px;
}

.vis-badge {
  display: inline-flex;
  align-items: center;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 0.72rem;
  font-weight: 700;
  white-space: nowrap;
}

.vis-private {
  background: #f1f5f9;
  color: #475569;
}

.vis-shared {
  background: #f5f3ff;
  color: #6d28d9;
  border: 1px solid #ddd6fe;
}

.vis-public {
  background: #f0fdf4;
  color: #15803d;
  border: 1px solid #bbf7d0;
}

.share-info-pill {
  font-size: 0.76rem;
  font-weight: 600;
  color: #6d28d9;
  background: #faf5ff;
  border: 1px solid #e9d5ff;
  padding: 2px 9px;
  border-radius: 999px;
}

/* 閱讀主卡片 */
.note-reader-card {
  background: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 14px;
  padding: 22px 26px 32px;
  min-height: 520px;
}

.reader-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  margin-bottom: 12px;
}

.reader-head-badges {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.reader-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.reader-title {
  margin: 0 0 10px;
  font-size: 1.5rem;
  font-weight: 800;
  color: #0f172a;
  line-height: 1.3;
}

.reader-author-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  padding-bottom: 12px;
  border-bottom: 1px solid #e2e8f0;
  margin-bottom: 14px;
}

.author-chip {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}

.author-avatar {
  width: 24px;
  height: 24px;
  border-radius: 999px;
  object-fit: cover;
}

.author-avatar-fallback {
  width: 24px;
  height: 24px;
  border-radius: 999px;
  background: #e0f2fe;
  color: #0369a1;
  font-size: 0.76rem;
  font-weight: 800;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}

.author-name {
  font-size: 0.86rem;
  font-weight: 700;
  color: #334155;
}

.reader-time {
  font-size: 0.8rem;
  color: #64748b;
}

.reader-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-bottom: 14px;
}

.tag-pill {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 3px 10px;
  border-radius: 999px;
  font-size: 0.78rem;
  font-weight: 600;
  background: #f0f9ff;
  color: #0369a1;
  border: 1px solid #bae6fd;
}

.tag-del {
  border: none;
  background: transparent;
  color: inherit;
  font-size: 0.9rem;
  line-height: 1;
  cursor: pointer;
  padding: 0 2px;
}

.share-detail-strip {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  padding: 9px 12px;
  border-radius: 10px;
  background: #faf5ff;
  border: 1px solid #e9d5ff;
  margin-bottom: 16px;
  font-size: 0.8rem;
}

.share-detail-label {
  font-weight: 700;
  color: #6d28d9;
}

.share-detail-empty {
  color: #92400e;
}

.share-target-chip {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 9px;
  border-radius: 999px;
  font-size: 0.76rem;
  font-weight: 600;
  background: #ffffff;
  color: #334155;
  border: 1px solid #cbd5e1;
}

.share-target-chip.is-group {
  background: #f5f3ff;
  color: #6d28d9;
  border-color: #c4b5fd;
}

/* 章節目錄 */
.toc-sidebar {
  position: sticky;
  top: 74px;
}

.toc-card {
  background: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 13px;
  padding: 14px;
  max-height: calc(100vh - 120px);
  overflow-y: auto;
}

.toc-title {
  font-size: 0.84rem;
  font-weight: 800;
  color: #334155;
  margin-bottom: 10px;
}

.toc-list {
  display: flex;
  flex-direction: column;
  gap: 3px;
}

.toc-item {
  width: 100%;
  text-align: left;
  border: none;
  background: transparent;
  color: #475569;
  font-size: 0.81rem;
  line-height: 1.4;
  padding: 5px 8px;
  border-radius: 7px;
  cursor: pointer;
  transition: background-color 0.12s ease, color 0.12s ease;
}

.toc-item:hover {
  background: #f0f9ff;
  color: #0284c7;
}

.toc-lvl-1 {
  font-weight: 700;
  color: #0f172a;
}

.toc-lvl-2 {
  padding-left: 16px;
}

.toc-lvl-3 {
  padding-left: 26px;
  font-size: 0.77rem;
}

.toc-lvl-4 {
  padding-left: 34px;
  font-size: 0.75rem;
  color: #64748b;
}

.mobile-toc-box {
  display: none;
  margin-bottom: 16px;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  background: #f8fafc;
  padding: 8px 12px;
}

.mobile-toc-summary {
  font-size: 0.86rem;
  font-weight: 700;
  color: #334155;
  cursor: pointer;
}

/* Markdown 正文排版（透過 :deep 套用至 v-html 內） */
.markdown-body {
  font-size: 0.95rem;
  line-height: 1.75;
  color: #1e293b;
  word-break: break-word;
}

.markdown-body :deep(.md-h) {
  scroll-margin-top: 82px;
  color: #0f172a;
  font-weight: 800;
  line-height: 1.35;
}

.markdown-body :deep(.md-h1) {
  font-size: 1.36rem;
  margin: 22px 0 10px;
  padding-bottom: 6px;
  border-bottom: 2px solid #e2e8f0;
}

.markdown-body :deep(.md-h2) {
  font-size: 1.18rem;
  margin: 20px 0 8px;
  padding-bottom: 4px;
  border-bottom: 1px solid #e2e8f0;
}

.markdown-body :deep(.md-h3) {
  font-size: 1.04rem;
  margin: 16px 0 6px;
  color: #0369a1;
}

.markdown-body :deep(.md-h4) {
  font-size: 0.96rem;
  margin: 12px 0 4px;
  color: #334155;
}

.markdown-body :deep(.md-p) {
  margin: 0 0 12px;
}

.markdown-body :deep(.md-p.md-indent-1) {
  padding-left: 22px;
}

.markdown-body :deep(.md-p.md-indent-2) {
  padding-left: 44px;
}

.markdown-body :deep(.md-p.md-indent-3) {
  padding-left: 66px;
}

.markdown-body :deep(.md-p.md-indent-4) {
  padding-left: 88px;
}

.markdown-body :deep(.md-p.md-indent-5) {
  padding-left: 110px;
}

.markdown-body :deep(.md-list) {
  margin: 0 0 12px;
  display: flex;
  flex-direction: column;
  gap: 5px;
}

.markdown-body :deep(.md-list-row) {
  display: flex;
  align-items: flex-start;
  gap: 8px;
}

.markdown-body :deep(.md-list-row.depth-1) {
  padding-left: 22px;
}

.markdown-body :deep(.md-list-row.depth-2) {
  padding-left: 44px;
}

.markdown-body :deep(.md-list-row.depth-3) {
  padding-left: 66px;
}

.markdown-body :deep(.md-list-row.depth-4) {
  padding-left: 88px;
}

.markdown-body :deep(.md-list-row.depth-5) {
  padding-left: 110px;
}

.markdown-body :deep(.md-li-dot) {
  color: #0284c7;
  font-weight: 700;
  font-size: 0.85em;
  line-height: 1.95;
  flex-shrink: 0;
  min-width: 14px;
  text-align: center;
}

.markdown-body :deep(.md-li-num) {
  color: #0284c7;
  font-weight: 700;
  flex-shrink: 0;
  min-width: 24px;
}

.markdown-body :deep(.md-li-check) {
  color: #64748b;
  font-size: 1.05em;
  line-height: 1.55;
  flex-shrink: 0;
}

.markdown-body :deep(.md-li-check.checked) {
  color: #16a34a;
}

.markdown-body :deep(.md-list-row.is-done .md-li-body) {
  color: #64748b;
  text-decoration: line-through;
}

.markdown-body :deep(.md-quote) {
  margin: 12px 0;
  padding: 10px 14px;
  border-left: 4px solid #0284c7;
  background: #f0f9ff;
  color: #0c4a6e;
  border-radius: 0 8px 8px 0;
}

.markdown-body :deep(.md-quote-red) {
  border-left-color: #dc2626;
  background: #fef2f2;
  color: #991b1b;
}

.markdown-body :deep(.md-quote-yellow) {
  border-left-color: #d97706;
  background: #fffbeb;
  color: #92400e;
}

.markdown-body :deep(.md-quote-green) {
  border-left-color: #16a34a;
  background: #f0fdf4;
  color: #166534;
}

.markdown-body :deep(.md-quote-purple) {
  border-left-color: #7c3aed;
  background: #f5f3ff;
  color: #5b21b6;
}

.markdown-body :deep(.md-quote-gray) {
  border-left-color: #64748b;
  background: #f8fafc;
  color: #334155;
}

.markdown-body :deep(.md-quote-list) {
  margin: 4px 0 2px;
}

.markdown-body :deep(.md-quote .md-li-num),
.markdown-body :deep(.md-quote .md-li-dot),
.markdown-body :deep(.md-quote .md-li-check) {
  color: inherit;
}

.markdown-body :deep(.md-quote-text + .md-quote-text) {
  margin-top: 4px;
}

.markdown-body :deep(.md-inline-code) {
  background: #f1f5f9;
  color: #0f172a;
  padding: 1px 6px;
  border-radius: 5px;
  font-size: 0.86em;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
}

.markdown-body :deep(.md-pre) {
  background: #0f172a;
  color: #f8fafc;
  padding: 12px 14px;
  border-radius: 10px;
  overflow-x: auto;
  font-size: 0.85rem;
  line-height: 1.55;
  margin: 12px 0;
}

.markdown-body :deep(.md-link) {
  color: #0284c7;
  text-decoration: underline;
  word-break: break-all;
}

.markdown-body :deep(.md-link:hover) {
  color: #0369a1;
}

.markdown-body :deep(.md-figure-row) {
  margin: 14px 0;
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  justify-content: flex-start;
  gap: 12px;
}

.markdown-body :deep(.md-figure-row.md-fig-row-center) {
  justify-content: center;
}

.markdown-body :deep(.md-figure-row.md-fig-row-right) {
  justify-content: flex-end;
}

.markdown-body :deep(.md-figure-row > .md-figure) {
  margin: 0;
  flex: 0 1 auto;
  min-width: 0;
  max-width: 100%;
}

.markdown-body :deep(.md-figure) {
  margin: 14px 0;
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  text-align: left;
}

.markdown-body :deep(.md-figure.md-fig-center) {
  align-items: center;
  text-align: center;
}

.markdown-body :deep(.md-figure.md-fig-right) {
  align-items: flex-end;
  text-align: right;
}

.markdown-body :deep(.md-img-wrap) {
  display: inline-flex;
  flex-direction: column;
  align-items: center;
  vertical-align: top;
  margin: 4px 6px 4px 0;
  max-width: 100%;
}

.markdown-body :deep(.md-img) {
  max-width: 100%;
  max-height: 460px;
  border-radius: 10px;
  border: 1px solid #e2e8f0;
  cursor: zoom-in;
  object-fit: contain;
  background: #f8fafc;
}

.markdown-body :deep(.md-figcaption) {
  margin-top: 6px;
  font-size: 0.78rem;
  color: #64748b;
}

.markdown-body :deep(.md-img-stage) {
  position: relative;
  display: inline-block;
  max-width: 100%;
  line-height: 0;
  border-radius: 10px;
}

.markdown-body :deep(.md-img-stage.is-resizing .md-img),
.markdown-body :deep(.md-img-stage:hover .md-img) {
  outline: 2px solid #38bdf8;
  outline-offset: 2px;
}

.markdown-body :deep(.md-img-stage.is-resizing .md-img) {
  outline-color: #0284c7;
}

.markdown-body :deep(.md-img-align-bar) {
  position: absolute;
  top: 6px;
  left: 50%;
  transform: translateX(-50%);
  display: inline-flex;
  align-items: center;
  gap: 2px;
  padding: 2px;
  border-radius: 999px;
  background: rgba(15, 23, 42, 0.82);
  box-shadow: 0 4px 12px rgba(15, 23, 42, 0.25);
  opacity: 0;
  pointer-events: none;
  transition: opacity 0.14s ease;
  z-index: 6;
  white-space: nowrap;
}

.markdown-body :deep(.md-img-stage:hover .md-img-align-bar) {
  opacity: 1;
  pointer-events: auto;
}

.markdown-body :deep(.md-img-stage.is-resizing .md-img-align-bar) {
  opacity: 0;
  pointer-events: none;
}

.markdown-body :deep(.md-img-align-btn) {
  border: none;
  background: transparent;
  color: #e2e8f0;
  font-size: 0.72rem;
  font-weight: 700;
  padding: 3px 8px;
  border-radius: 999px;
  line-height: 1.2;
  cursor: pointer;
}

.markdown-body :deep(.md-img-align-btn:hover) {
  background: rgba(255, 255, 255, 0.18);
  color: #ffffff;
}

.markdown-body :deep(.md-img-align-btn.active) {
  background: #0284c7;
  color: #ffffff;
}

.markdown-body :deep(.md-img-resize-handle) {
  position: absolute;
  right: -6px;
  bottom: -6px;
  width: 16px;
  height: 16px;
  border-radius: 4px;
  background: #0284c7;
  border: 2px solid #ffffff;
  box-shadow: 0 2px 6px rgba(15, 23, 42, 0.28);
  cursor: nwse-resize;
  opacity: 0;
  transition: opacity 0.15s ease, transform 0.12s ease;
  touch-action: none;
  z-index: 4;
}

.markdown-body :deep(.md-img-resize-handle.handle-left) {
  right: auto;
  left: -6px;
  cursor: nesw-resize;
}

.markdown-body :deep(.md-img-resize-handle::after) {
  content: "";
  position: absolute;
  inset: 3px;
  border-right: 2px solid #ffffff;
  border-bottom: 2px solid #ffffff;
}

.markdown-body :deep(.md-img-resize-handle.handle-left::after) {
  border-right: none;
  border-left: 2px solid #ffffff;
}

.markdown-body :deep(.md-img-stage:hover .md-img-resize-handle),
.markdown-body :deep(.md-img-stage.is-resizing .md-img-resize-handle) {
  opacity: 1;
}

.markdown-body :deep(.md-img-resize-handle:hover) {
  transform: scale(1.12);
  background: #0369a1;
}

.markdown-body :deep(.md-img-size-badge) {
  position: absolute;
  right: 8px;
  top: 8px;
  padding: 3px 8px;
  border-radius: 999px;
  background: rgba(15, 23, 42, 0.82);
  color: #ffffff;
  font-size: 0.72rem;
  font-weight: 700;
  line-height: 1.2;
  pointer-events: none;
  opacity: 0;
  transition: opacity 0.12s ease;
  z-index: 5;
}

.markdown-body :deep(.md-img-stage.is-resizing .md-img-size-badge) {
  opacity: 1;
}

@media (hover: none) {
  .markdown-body :deep(.md-img-resize-handle) {
    opacity: 0.9;
    width: 20px;
    height: 20px;
  }
}

.markdown-body :deep(.md-hr) {
  border: none;
  border-top: 1px solid #e2e8f0;
  margin: 18px 0;
}

.markdown-body :deep(.md-table-wrap) {
  overflow-x: auto;
  margin: 12px 0;
}

.markdown-body :deep(.md-table) {
  width: 100%;
  border-collapse: collapse;
  font-size: 0.86rem;
}

.markdown-body :deep(.md-table th),
.markdown-body :deep(.md-table td) {
  border: 1px solid #e2e8f0;
  padding: 7px 10px;
  text-align: left;
}

.markdown-body :deep(.md-table th) {
  background: #f8fafc;
  font-weight: 700;
}

/* 空狀態 */
.empty-state {
  text-align: center;
  padding: 36px 16px;
  color: #64748b;
}

.reader-empty {
  padding: 72px 20px;
}

.empty-title {
  margin: 0 0 6px;
  font-size: 0.98rem;
  font-weight: 700;
  color: #334155;
}

.empty-sub {
  margin: 0;
  font-size: 0.85rem;
}

/* ===== 編輯模式 ===== */
.editor-shell {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.editor-top-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  background: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 13px;
  padding: 12px 16px;
}

.editor-top-left,
.editor-top-right {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.editor-heading {
  margin: 0;
  font-size: 1.08rem;
  font-weight: 800;
}

.draft-hint {
  font-size: 0.78rem;
  color: #64748b;
  background: #f1f5f9;
  padding: 2px 8px;
  border-radius: 999px;
}

.editor-card {
  background: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 13px;
  padding: 16px 18px;
}

.editor-meta-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
}

.field {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.field-title,
.field-full {
  grid-column: 1 / -1;
}

.field-label {
  font-size: 0.83rem;
  font-weight: 700;
  color: #334155;
}

.req-star {
  color: #dc2626;
}

.preset-cat-row {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.preset-cat-btn {
  padding: 3px 9px;
  border-radius: 999px;
  border: 1px solid #cbd5e1;
  background: #f8fafc;
  color: #475569;
  font-size: 0.76rem;
  font-weight: 600;
  cursor: pointer;
}

.preset-cat-btn.active {
  background: #0284c7;
  border-color: #0284c7;
  color: #ffffff;
}

.tag-input-row {
  display: flex;
  gap: 8px;
}

.tag-combobox {
  position: relative;
  flex: 1;
  min-width: 0;
}

.tag-combobox .text-input {
  width: 100%;
  box-sizing: border-box;
}

.tag-dropdown {
  position: absolute;
  top: calc(100% + 4px);
  left: 0;
  right: 0;
  z-index: 40;
  background: #ffffff;
  border: 1px solid #cbd5e1;
  border-radius: 10px;
  box-shadow: 0 10px 26px rgba(15, 23, 42, 0.14);
  overflow: hidden;
  max-height: 260px;
  overflow-y: auto;
}

.tag-dd-option {
  width: 100%;
  border: none;
  border-bottom: 1px solid #f1f5f9;
  background: #ffffff;
  padding: 8px 12px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  text-align: left;
  cursor: pointer;
  font-size: 0.84rem;
  color: #0f172a;
}

.tag-dd-option:last-child {
  border-bottom: none;
}

.tag-dd-option:hover,
.tag-dd-option.active {
  background: #f0f9ff;
  color: #0369a1;
}

.tag-dd-name {
  font-weight: 700;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.tag-dd-count {
  font-size: 0.74rem;
  color: #64748b;
  background: #f1f5f9;
  padding: 1px 7px;
  border-radius: 999px;
  flex-shrink: 0;
}

.tag-dd-option.active .tag-dd-count,
.tag-dd-option:hover .tag-dd-count {
  background: #e0f2fe;
  color: #0369a1;
}

.tag-dd-more {
  padding: 6px 12px;
  font-size: 0.75rem;
  color: #64748b;
  background: #f8fafc;
  border-top: 1px solid #e2e8f0;
  text-align: center;
}

.tag-dd-create {
  padding: 8px 12px;
  font-size: 0.82rem;
  color: #0369a1;
  background: #f8fafc;
  border-top: 1px solid #e2e8f0;
  cursor: pointer;
}

.tag-dd-create:hover {
  background: #f0f9ff;
}

.editor-tag-list {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

/* 隱私權限選擇器 */
.card-subhead {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  margin-bottom: 12px;
}

.subhead-title {
  margin: 0;
  font-size: 0.96rem;
  font-weight: 800;
}

.share-count-summary {
  font-size: 0.8rem;
  font-weight: 700;
  color: #6d28d9;
  background: #f5f3ff;
  padding: 3px 10px;
  border-radius: 999px;
}

.vis-picker-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
}

.vis-option-card {
  text-align: left;
  padding: 11px 13px;
  border-radius: 10px;
  border: 1.5px solid #cbd5e1;
  background: #f8fafc;
  cursor: pointer;
  display: flex;
  flex-direction: column;
  gap: 3px;
  transition: border-color 0.15s ease, background-color 0.15s ease;
}

.vis-option-card:hover {
  border-color: #7dd3fc;
  background: #f0f9ff;
}

.vis-option-card.active {
  border-color: #0284c7;
  background: #f0f9ff;
  box-shadow: 0 0 0 3px rgba(2, 132, 199, 0.12);
}

.vis-opt-title {
  font-size: 0.9rem;
  font-weight: 700;
  color: #0f172a;
}

.vis-opt-desc {
  font-size: 0.77rem;
  color: #64748b;
}

.share-picker-panel {
  margin-top: 14px;
  padding-top: 14px;
  border-top: 1px solid #e2e8f0;
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.share-subblock {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.share-subhead {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  font-size: 0.84rem;
  color: #334155;
}

.member-search-input {
  max-width: 240px;
  padding: 5px 10px;
  font-size: 0.82rem;
}

.share-empty-hint {
  font-size: 0.82rem;
  color: #64748b;
  padding: 8px 10px;
  border-radius: 8px;
  background: #f8fafc;
}

.group-check-grid {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.group-check-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 6px 11px;
  border-radius: 999px;
  border: 1px solid #cbd5e1;
  background: #ffffff;
  cursor: pointer;
  font-size: 0.83rem;
}

.group-check-pill.checked {
  background: #f5f3ff;
  border-color: #7c3aed;
  color: #5b21b6;
}

.gc-name {
  font-weight: 700;
}

.gc-cnt {
  font-size: 0.74rem;
  color: #64748b;
}

.selected-members-row {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.modal-selected-box {
  max-height: 140px;
  overflow-y: auto;
  padding: 8px;
  border-radius: 9px;
  border: 1px solid #e2e8f0;
  background: #f8fafc;
}

.chip-user {
  color: #64748b;
  font-weight: 500;
}

.share-empty-inline {
  font-size: 0.79rem;
  color: #64748b;
}

.member-combobox {
  position: relative;
}

.member-combo-input {
  max-width: 420px;
}

.member-dropdown {
  position: absolute;
  top: calc(100% + 4px);
  left: 0;
  width: 100%;
  max-width: 420px;
  max-height: 240px;
  overflow-y: auto;
  background: #ffffff;
  border: 1px solid #cbd5e1;
  border-radius: 10px;
  box-shadow: 0 12px 28px rgba(15, 23, 42, 0.14);
  z-index: 40;
  padding: 4px;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.member-dd-option {
  width: 100%;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 7px 10px;
  border: none;
  border-radius: 7px;
  background: transparent;
  cursor: pointer;
  text-align: left;
  font-size: 0.84rem;
}

.member-dd-option:hover {
  background: #f0f9ff;
}

.member-dd-option.selected {
  background: #e0f2fe;
}

.dd-opt-main {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}

.dd-opt-state {
  font-size: 0.75rem;
  font-weight: 700;
  color: #0284c7;
  flex-shrink: 0;
}

.member-dd-empty,
.member-dd-more {
  padding: 8px 10px;
  font-size: 0.78rem;
  color: #64748b;
  text-align: center;
}

.member-dd-more {
  border-top: 1px solid #f1f5f9;
  margin-top: 2px;
}

.mc-name {
  font-weight: 700;
  color: #0f172a;
}

.mc-user {
  font-size: 0.74rem;
  color: #64748b;
  overflow: hidden;
  text-overflow: ellipsis;
}

/* Markdown 編輯器工具列與分割視窗 */
.editor-body-card {
  padding: 0;
  overflow: visible;
}

.md-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  padding: 10px 14px;
  background: #f8fafc;
  border-bottom: 1px solid #e2e8f0;
  border-radius: 13px 13px 0 0;
}

.md-tool-group {
  display: flex;
  align-items: center;
  gap: 5px;
  flex-wrap: wrap;
}

.md-tool-btn {
  padding: 5px 9px;
  border-radius: 7px;
  border: 1px solid #cbd5e1;
  background: #ffffff;
  color: #334155;
  font-size: 0.78rem;
  font-weight: 600;
  cursor: pointer;
}

.md-tool-btn:hover:not(:disabled),
.md-tool-btn.active {
  background: #f0f9ff;
  border-color: #7dd3fc;
  color: #0369a1;
}

.md-tool-btn:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

.md-tool-sep {
  width: 1px;
  height: 18px;
  background: #cbd5e1;
  margin: 0 2px;
  align-self: center;
}

.md-menu-wrap {
  position: relative;
}

.md-tool-menu {
  position: absolute;
  top: calc(100% + 5px);
  left: 0;
  min-width: 185px;
  background: #ffffff;
  border: 1px solid #cbd5e1;
  border-radius: 10px;
  box-shadow: 0 12px 26px rgba(15, 23, 42, 0.14);
  padding: 4px;
  z-index: 60;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.md-tool-menu-item {
  width: 100%;
  text-align: left;
  padding: 7px 10px;
  border: none;
  border-radius: 7px;
  background: transparent;
  color: #1e293b;
  font-size: 0.81rem;
  font-weight: 600;
  cursor: pointer;
  white-space: nowrap;
}

.md-tool-menu-item:hover {
  background: #f0f9ff;
  color: #0369a1;
}

.md-quote-opt {
  display: flex;
  align-items: center;
  gap: 8px;
}

.quote-swatch {
  width: 11px;
  height: 11px;
  border-radius: 999px;
  flex-shrink: 0;
}

.view-mode-switch {
  display: inline-flex;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  overflow: hidden;
}

.vm-btn {
  padding: 5px 10px;
  border: none;
  background: #ffffff;
  color: #475569;
  font-size: 0.78rem;
  font-weight: 600;
  cursor: pointer;
}

.vm-btn.active {
  background: #0284c7;
  color: #ffffff;
}

.editor-panes {
  display: grid;
  min-height: 480px;
}

.editor-panes.mode-split {
  grid-template-columns: repeat(2, minmax(0, 1fr));
}

.editor-panes.mode-write,
.editor-panes.mode-preview {
  grid-template-columns: minmax(0, 1fr);
}

.editor-panes.is-dragover {
  outline: 2px dashed #0284c7;
  outline-offset: -4px;
  background: #f0f9ff;
}

.editor-write-pane {
  display: flex;
  flex-direction: column;
  border-right: 1px solid #e2e8f0;
}

.editor-panes.mode-write .editor-write-pane {
  border-right: none;
}

.md-textarea {
  flex: 1 1 auto;
  min-height: 440px;
  width: 100%;
  box-sizing: border-box;
  border: none;
  padding: 16px;
  font-size: 0.92rem;
  line-height: 1.65;
  color: #0f172a;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, "Noto Sans TC", sans-serif;
  resize: vertical;
  outline: none;
}

.editor-write-footer {
  display: flex;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
  padding: 7px 14px;
  font-size: 0.75rem;
  color: #64748b;
  background: #f8fafc;
  border-top: 1px solid #e2e8f0;
}

.editor-preview-pane {
  padding: 16px 20px;
  overflow-y: auto;
  max-height: 680px;
  background: #ffffff;
}

.preview-pane-label {
  font-size: 0.75rem;
  font-weight: 700;
  color: #64748b;
  margin-bottom: 10px;
  padding-bottom: 6px;
  border-bottom: 1px dashed #e2e8f0;
}

.preview-empty {
  color: #94a3b8;
  font-size: 0.88rem;
  padding: 24px 0;
}

/* 群組管理彈窗 */
.modal-backdrop {
  position: fixed;
  inset: 0;
  z-index: 2500;
  background: rgba(15, 23, 42, 0.52);
  backdrop-filter: blur(2px);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 16px;
}

.group-modal-card {
  width: 100%;
  max-width: 780px;
  max-height: 88vh;
  background: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 14px;
  box-shadow: 0 20px 50px rgba(15, 23, 42, 0.24);
  display: flex;
  flex-direction: column;
  overflow: hidden;
  padding: 18px 20px;
  gap: 14px;
}

.modal-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
}

.modal-title {
  margin: 0;
  font-size: 1.08rem;
  font-weight: 800;
  color: #0f172a;
}

.modal-sub {
  margin: 4px 0 0;
  font-size: 0.82rem;
  color: #475569;
  line-height: 1.5;
}

.modal-close-btn {
  border: none;
  background: transparent;
  width: 30px;
  height: 30px;
  border-radius: 8px;
  color: #64748b;
  font-size: 1rem;
  cursor: pointer;
}

.modal-close-btn:hover {
  background: #f1f5f9;
  color: #0f172a;
}

.group-modal-grid {
  display: grid;
  grid-template-columns: 270px minmax(0, 1fr);
  gap: 16px;
  overflow-y: auto;
  min-height: 0;
}

.group-list-col,
.group-form-col {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.group-form-col .member-dropdown {
  position: static;
  margin-top: 6px;
  max-width: none;
  box-shadow: 0 6px 18px rgba(15, 23, 42, 0.1);
}

.group-col-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 0.86rem;
  color: #334155;
}

.group-saved-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.group-saved-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 9px 11px;
  border-radius: 10px;
  border: 1px solid #e2e8f0;
  background: #f8fafc;
}

.group-saved-item.editing {
  border-color: #0284c7;
  background: #f0f9ff;
}

.gsi-name {
  font-size: 0.86rem;
  font-weight: 700;
  color: #0f172a;
}

.gsi-sub {
  font-size: 0.74rem;
  color: #64748b;
}

.gsi-actions {
  display: flex;
  gap: 5px;
  flex-shrink: 0;
}

.group-form-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 4px;
}

/* 燈箱 */
.lightbox-backdrop {
  position: fixed;
  inset: 0;
  z-index: 2800;
  background: rgba(15, 23, 42, 0.84);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 20px;
}

.lightbox-close {
  position: fixed;
  top: 18px;
  right: 22px;
  width: 38px;
  height: 38px;
  border-radius: 999px;
  border: 1px solid rgba(255, 255, 255, 0.25);
  background: rgba(15, 23, 42, 0.7);
  color: #ffffff;
  font-size: 1.1rem;
  cursor: pointer;
}

.lightbox-img {
  max-width: 94vw;
  max-height: 90vh;
  border-radius: 10px;
  box-shadow: 0 20px 60px rgba(0, 0, 0, 0.5);
  object-fit: contain;
}

/* 底部深色浮動小提示 */
.notes-toast {
  position: fixed;
  bottom: 24px;
  left: 50%;
  transform: translateX(-50%);
  z-index: 2900;
  background: #0f172a;
  color: #f8fafc;
  padding: 10px 16px;
  border-radius: 10px;
  box-shadow: 0 10px 30px rgba(15, 23, 42, 0.28);
  display: inline-flex;
  align-items: center;
  gap: 12px;
  font-size: 0.88rem;
  font-weight: 600;
}

.notes-toast-close {
  border: none;
  background: transparent;
  color: #94a3b8;
  cursor: pointer;
  font-size: 0.9rem;
}

.notes-toast-close:hover {
  color: #ffffff;
}

.notes-toast-fade-enter-active,
.notes-toast-fade-leave-active {
  transition: opacity 0.2s ease, transform 0.2s ease;
}

.notes-toast-fade-enter-from,
.notes-toast-fade-leave-to {
  opacity: 0;
  transform: translate(-50%, 14px);
}

/* ===== 右側固定垂直置中功能列 ===== */
.floating-toolbar {
  position: fixed;
  right: 18px;
  top: 50%;
  transform: translateY(-50%);
  z-index: 1200;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  padding: 10px 8px;
  background-color: rgba(255, 255, 255, 0.96);
  backdrop-filter: blur(8px);
  border: 1px solid #e2e8f0;
  border-radius: 16px;
  box-shadow: 0 8px 24px rgba(15, 23, 42, 0.12);
}

.toolbar-divider {
  width: 24px;
  height: 1px;
  background-color: #e2e8f0;
  margin: 2px 0;
}

.toolbar-btn {
  position: relative;
  width: 44px;
  height: 44px;
  border-radius: 12px;
  border: 1px solid transparent;
  background-color: #f8fafc;
  color: #334155;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  transition:
    background-color 0.15s ease,
    border-color 0.15s ease,
    color 0.15s ease,
    transform 0.12s ease;
  box-sizing: border-box;
}

.toolbar-btn:hover:not(:disabled) {
  transform: translateY(-1px);
}

.toolbar-btn:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}

.toolbar-primary {
  background-color: #0284c7;
  color: #ffffff;
}

.toolbar-primary:hover:not(:disabled) {
  background-color: #0369a1;
}

.toolbar-group {
  background-color: #f5f3ff;
  color: #6d28d9;
  border-color: #ddd6fe;
}

.toolbar-group:hover:not(:disabled) {
  background-color: #ede9fe;
}

.toolbar-edit {
  background-color: #f0f9ff;
  color: #0369a1;
  border-color: #bae6fd;
}

.toolbar-edit:hover:not(:disabled) {
  background-color: #e0f2fe;
}

.toolbar-export,
.toolbar-back {
  background-color: #f8fafc;
  color: #475569;
  border-color: #cbd5e1;
}

.toolbar-export:hover:not(:disabled),
.toolbar-back:hover:not(:disabled) {
  background-color: #f1f5f9;
  color: #0f172a;
}

.toolbar-danger {
  background-color: #fef2f2;
  color: #dc2626;
  border-color: #fecaca;
}

.toolbar-danger:hover:not(:disabled) {
  background-color: #fee2e2;
  border-color: #f87171;
}

.toolbar-icon {
  width: 20px;
  height: 20px;
  flex-shrink: 0;
}

.toolbar-badge {
  position: absolute;
  top: -4px;
  right: -4px;
  min-width: 18px;
  height: 18px;
  padding: 0 4px;
  border-radius: 999px;
  background-color: #6d28d9;
  color: #ffffff;
  font-size: 0.68rem;
  font-weight: 700;
  line-height: 14px;
  text-align: center;
  border: 2px solid #ffffff;
  box-sizing: border-box;
}

.toolbar-draft-dot {
  position: absolute;
  top: -2px;
  right: -2px;
  width: 11px;
  height: 11px;
  border-radius: 999px;
  background-color: #f59e0b;
  border: 2px solid #ffffff;
  box-sizing: border-box;
}

.mobile-label {
  display: none;
}

.toolbar-tooltip {
  position: absolute;
  right: calc(100% + 12px);
  top: 50%;
  transform: translateY(-50%) translateX(4px);
  background-color: #0f172a;
  color: #ffffff;
  font-size: 0.78rem;
  font-weight: 600;
  white-space: nowrap;
  padding: 5px 10px;
  border-radius: 8px;
  pointer-events: none;
  opacity: 0;
  transition:
    opacity 0.15s ease,
    transform 0.15s ease;
  box-shadow: 0 4px 12px rgba(15, 23, 42, 0.2);
}

.toolbar-btn:hover .toolbar-tooltip,
.toolbar-btn:focus-visible .toolbar-tooltip {
  opacity: 1;
  transform: translateY(-50%) translateX(0);
}

/* RWD */
@media (max-width: 1180px) {
  .notes-workspace,
  .notes-workspace.has-toc {
    grid-template-columns: 270px minmax(0, 1fr);
  }
  .toc-sidebar {
    display: none;
  }
  .mobile-toc-box {
    display: block;
  }
}

@media (max-width: 900px) {
  .notes-workspace,
  .notes-workspace.has-toc {
    grid-template-columns: minmax(0, 1fr);
  }
  .notes-list-panel {
    position: static;
    max-height: 290px;
  }
  .editor-meta-grid,
  .vis-picker-grid,
  .editor-panes.mode-split,
  .group-modal-grid {
    grid-template-columns: minmax(0, 1fr);
  }
  .editor-write-pane {
    border-right: none;
    border-bottom: 1px solid #e2e8f0;
  }
}

@media (max-width: 640px) {
  .notes-page {
    padding: 14px 12px 84px;
  }
  .note-reader-card {
    padding: 16px 14px 24px;
  }
  .category-select {
    width: 100%;
  }
  .filter-controls {
    max-width: none;
    flex-direction: column;
    align-items: stretch;
  }
  .floating-toolbar {
    right: 8px;
    left: 8px;
    bottom: 8px;
    top: auto;
    transform: none;
    flex-direction: row;
    justify-content: center;
    padding: 6px 8px;
    padding-bottom: max(6px, env(safe-area-inset-bottom));
    border-radius: 16px;
    gap: 6px;
  }
  .toolbar-divider {
    width: 1px;
    height: 26px;
    margin: 0 2px;
  }
  .toolbar-btn {
    flex: 1;
    max-width: 80px;
    width: auto;
    height: 44px;
    padding: 4px 2px;
    gap: 2px;
    border-radius: 10px;
  }
  .toolbar-icon {
    width: 16px;
    height: 16px;
  }
  .toolbar-badge {
    top: -3px;
    right: 4px;
    min-width: 16px;
    height: 16px;
    font-size: 0.62rem;
    line-height: 12px;
  }
  .mobile-label {
    display: block;
    font-size: 0.68rem;
    font-weight: 700;
    line-height: 1;
  }
  .toolbar-tooltip {
    display: none;
  }
  .notes-toast {
    bottom: 72px;
  }
}

/* 批次圖片壓縮／上傳進度條 */
.note-upload-progress {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 10px 14px;
  background-color: #f0f9ff;
  border-bottom: 1px solid #bae6fd;
  color: #0369a1;
  font-size: 0.86rem;
  font-weight: 600;
}

.note-upload-progress-row {
  display: flex;
  align-items: center;
  gap: 8px;
}

.note-upload-spinner {
  width: 15px;
  height: 15px;
  border-radius: 999px;
  border: 2.5px solid #bae6fd;
  border-top-color: #0284c7;
  flex-shrink: 0;
  animation: note-upload-spin 0.8s linear infinite;
}

@keyframes note-upload-spin {
  to {
    transform: rotate(360deg);
  }
}

.note-upload-track {
  width: 100%;
  height: 6px;
  background-color: #e0f2fe;
  border-radius: 999px;
  overflow: hidden;
}

.note-upload-fill {
  height: 100%;
  background-color: #0284c7;
  border-radius: 999px;
  transition: width 0.2s ease;
}

/* 批次圖片提醒彈窗 */
.note-photo-tip-backdrop {
  z-index: 2600;
}

.note-photo-tip-card {
  width: 100%;
  max-width: 480px;
  background: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 14px;
  box-shadow: 0 20px 50px rgba(15, 23, 42, 0.24);
  overflow: hidden;
  display: flex;
  flex-direction: column;
}

.note-photo-tip-head {
  padding: 16px 20px 12px;
  border-bottom: 1px solid #e2e8f0;
  align-items: center;
}

.note-photo-tip-body {
  padding: 16px 20px;
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.note-photo-tip-list {
  margin: 0;
  padding-left: 20px;
  display: flex;
  flex-direction: column;
  gap: 10px;
  font-size: 0.9rem;
  line-height: 1.65;
  color: #334155;
}

.note-photo-tip-list strong {
  color: #0f172a;
}

.note-photo-tip-dismiss {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-size: 0.85rem;
  color: #475569;
  cursor: pointer;
  user-select: none;
}

.note-photo-tip-dismiss input {
  width: 15px;
  height: 15px;
  accent-color: #0284c7;
  cursor: pointer;
}

.note-photo-tip-footer {
  display: flex;
  justify-content: flex-end;
  align-items: center;
  gap: 10px;
  padding: 12px 20px;
  border-top: 1px solid #e2e8f0;
  background-color: #f8fafc;
}

.note-photo-tip-pick-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
}
</style>
