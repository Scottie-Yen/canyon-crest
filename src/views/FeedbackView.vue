<script setup>
import { ref, reactive, computed, onMounted, onBeforeUnmount } from "vue";
import FeatureHelpModal from "../components/FeatureHelpModal.vue";

const PAGE_OPTIONS = [
  "首頁",
  "GPX 軌跡工作台",
  "TOPO 剖面圖",
  "百岳上河行程規劃",
  "路段時間預測資料庫",
  "氣象與水文查詢",
  "個人技術筆記",
  "登入／註冊／個人資訊",
  "其他頁面"
];

const STATUS_META = {
  pending: { label: "待處理", className: "status-pending" },
  resolved: { label: "已處理完成", className: "status-resolved" },
  closed: { label: "已結案", className: "status-closed" }
};

const MAX_IMAGES = 5;

const form = reactive({
  category: "bug", // "bug" | "feature"
  subject: "",
  page_select: "",
  custom_page: "",
  feature_name: "",
  content: ""
});

const isFeatureWish = computed(() => form.category === "feature");

const pendingPhotos = ref([]); // [{ id, file, previewUrl, name }]
const fileInputRef = ref(null);
const isDragOver = ref(false);

const submitting = ref(false);
const submitStepText = ref("");
const formError = ref("");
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

const reports = ref([]);
const listLoading = ref(false);
const listError = ref("");
const filterStatus = ref("all");
const replyDrafts = reactive({});
const replySendingId = ref("");
const resolvingId = ref("");
const actionErrorMap = reactive({});

const lightboxUrl = ref("");

const effectivePageName = computed(() => {
  if (form.page_select === "其他頁面") {
    return form.custom_page.trim();
  }
  if (isFeatureWish.value && !form.page_select.trim()) {
    return "許願功能";
  }
  return form.page_select.trim();
});

function selectCategory(nextCat) {
  if (form.category === nextCat) return;
  form.category = nextCat;
  formError.value = "";
  if (nextCat === "feature") {
    form.feature_name = "";
  }
}

const statusCounts = computed(() => {
  const counts = {
    all: reports.value.length,
    pending: 0,
    resolved: 0,
    closed: 0
  };
  for (const r of reports.value) {
    if (counts[r.status] !== undefined) {
      counts[r.status] += 1;
    }
  }
  return counts;
});

const filteredReports = computed(() => {
  if (filterStatus.value === "all") return reports.value;
  return reports.value.filter((r) => r.status === filterStatus.value);
});

function getStatusInfo(status) {
  return STATUS_META[status] || { label: status || "未知", className: "status-closed" };
}

function triggerFilePicker() {
  fileInputRef.value?.click();
}

function addFiles(fileList) {
  formError.value = "";
  const files = Array.from(fileList || []);
  if (!files.length) return;

  for (const file of files) {
    if (pendingPhotos.value.length >= MAX_IMAGES) {
      formError.value = `最多只能夾帶 ${MAX_IMAGES} 張照片`;
      break;
    }
    if (!file.type.startsWith("image/")) {
      formError.value = `「${file.name}」不是圖片檔案，請選擇 JPG、PNG 或 WebP`;
      continue;
    }
    if (file.size > 20 * 1024 * 1024) {
      formError.value = `「${file.name}」檔案過大（單張原始檔上限 20 MB）`;
      continue;
    }
    const previewUrl = URL.createObjectURL(file);
    pendingPhotos.value.push({
      id: `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
      file,
      previewUrl,
      name: file.name
    });
  }
}

function handleFileChange(event) {
  addFiles(event.target?.files);
  if (event.target) {
    event.target.value = "";
  }
}

function handleDrop(event) {
  isDragOver.value = false;
  addFiles(event.dataTransfer?.files);
}

function removePendingPhoto(photoId) {
  const idx = pendingPhotos.value.findIndex((p) => p.id === photoId);
  if (idx === -1) return;
  const [removed] = pendingPhotos.value.splice(idx, 1);
  if (removed?.previewUrl) {
    URL.revokeObjectURL(removed.previewUrl);
  }
}

function clearPendingPhotos() {
  for (const p of pendingPhotos.value) {
    if (p.previewUrl) URL.revokeObjectURL(p.previewUrl);
  }
  pendingPhotos.value = [];
}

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
      reject(new Error(`無法讀取圖片「${file.name}」`));
    };
    img.src = url;
  });
}

function canvasToBlob(canvas, type, quality) {
  return new Promise((resolve) => {
    canvas.toBlob((blob) => resolve(blob), type, quality);
  });
}

async function compressFeedbackImage(file) {
  const img = await loadImageFromFile(file);
  const srcW = img.naturalWidth || img.width;
  const srcH = img.naturalHeight || img.height;
  if (!srcW || !srcH) {
    throw new Error(`圖片「${file.name}」尺寸無效`);
  }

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

  if (!blob || blob.size <= 0) {
    throw new Error(`圖片「${file.name}」壓縮失敗`);
  }
  return blob;
}

async function uploadSinglePhoto(file) {
  const compressed = await compressFeedbackImage(file);
  const res = await fetch("/api/feedback/upload-image", {
    method: "POST",
    headers: { "Content-Type": compressed.type },
    credentials: "same-origin",
    body: compressed
  });
  const data = await res.json();
  if (!res.ok || !data.ok || !data.key) {
    throw new Error(data.error || `照片「${file.name}」上傳失敗`);
  }
  return data.key;
}

async function loadMyReports() {
  listLoading.value = true;
  listError.value = "";
  try {
    const res = await fetch("/api/feedback/mine", {
      credentials: "same-origin"
    });
    const data = await res.json();
    if (!res.ok || !data.ok) {
      throw new Error(data.error || "無法載入意見回報紀錄");
    }
    reports.value = data.reports || [];
  } catch (err) {
    listError.value = err.message || "載入失敗";
  } finally {
    listLoading.value = false;
  }
}

async function submitFeedback() {
  formError.value = "";

  const category = form.category === "feature" ? "feature" : "bug";
  const subject = form.subject.trim();
  const pageName = effectivePageName.value;
  const featureName = category === "feature" ? "" : form.feature_name.trim();
  const content = form.content.trim();

  if (!subject) {
    formError.value = category === "feature" ? "請填寫許願主題" : "請填寫回報主題";
    return;
  }
  if (category === "bug" && !pageName) {
    formError.value = "請選擇或填寫發生問題的頁面";
    return;
  }
  if (category === "bug" && !featureName) {
    formError.value = "請填寫發生問題的功能";
    return;
  }
  if (!content) {
    formError.value =
      category === "feature" ? "請填寫你想要的功能說明" : "請填寫詳細問題內容";
    return;
  }

  submitting.value = true;
  submitStepText.value = "";

  try {
    const uploadedKeys = [];
    for (let i = 0; i < pendingPhotos.value.length; i += 1) {
      submitStepText.value = `上傳照片中（${i + 1} / ${pendingPhotos.value.length}）...`;
      const key = await uploadSinglePhoto(pendingPhotos.value[i].file);
      uploadedKeys.push(key);
    }

    submitStepText.value = category === "feature" ? "送出許願中..." : "送出回報中...";
    const res = await fetch("/api/feedback", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin",
      body: JSON.stringify({
        category,
        subject,
        page_name: pageName,
        feature_name: featureName,
        content,
        image_keys: uploadedKeys
      })
    });
    const data = await res.json();
    if (!res.ok || !data.ok) {
      throw new Error(data.error || "送出意見回報失敗");
    }

    form.subject = "";
    form.page_select = "";
    form.custom_page = "";
    form.feature_name = "";
    form.content = "";
    clearPendingPhotos();

    if (data.report) {
      reports.value = [data.report, ...reports.value];
    } else {
      await loadMyReports();
    }
    filterStatus.value = "all";
    showToast(
      category === "feature"
        ? "已送出功能許願，已加入下方紀錄"
        : "已送出意見回報，已加入下方紀錄"
    );
  } catch (err) {
    formError.value = err.message || "送出失敗，請稍後再試";
  } finally {
    submitting.value = false;
    submitStepText.value = "";
  }
}

function openLightbox(url) {
  lightboxUrl.value = url;
}

function replaceReportInList(updatedReport) {
  if (!updatedReport?.id) return;
  const idx = reports.value.findIndex((r) => r.id === updatedReport.id);
  if (idx !== -1) {
    reports.value.splice(idx, 1, updatedReport);
  }
}

async function sendUserReply(rep) {
  const text = String(replyDrafts[rep.id] || "").trim();
  actionErrorMap[rep.id] = "";
  if (!text) {
    actionErrorMap[rep.id] = "請輸入回覆內容";
    return;
  }

  replySendingId.value = rep.id;
  try {
    const res = await fetch(`/api/feedback/${encodeURIComponent(rep.id)}/reply`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin",
      body: JSON.stringify({ message: text })
    });
    const data = await res.json();
    if (!res.ok || !data.ok) {
      throw new Error(data.error || "送出回覆失敗");
    }
    replyDrafts[rep.id] = "";
    replaceReportInList(data.report);
    showToast("已送出補充回覆");
  } catch (err) {
    actionErrorMap[rep.id] = err.message || "送出回覆失敗，請稍後再試";
  } finally {
    replySendingId.value = "";
  }
}

async function confirmReportResolved(rep) {
  actionErrorMap[rep.id] = "";
  if (
    !confirm(
      `確定「${rep.subject}」的問題已經解決並將此案件設為「已結案」嗎？`
    )
  ) {
    return;
  }

  const optionalNote = String(replyDrafts[rep.id] || "").trim();
  resolvingId.value = rep.id;
  try {
    const res = await fetch(
      `/api/feedback/${encodeURIComponent(rep.id)}/resolve`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "same-origin",
        body: JSON.stringify({ message: optionalNote })
      }
    );
    const data = await res.json();
    if (!res.ok || !data.ok) {
      throw new Error(data.error || "結案失敗");
    }
    replyDrafts[rep.id] = "";
    replaceReportInList(data.report);
    showToast("已確認解決並結案");
  } catch (err) {
    actionErrorMap[rep.id] = err.message || "結案失敗，請稍後再試";
  } finally {
    resolvingId.value = "";
  }
}

function closeLightbox() {
  lightboxUrl.value = "";
}

function handleKeydown(event) {
  if (event.key === "Escape" && lightboxUrl.value) {
    closeLightbox();
  }
}

onMounted(() => {
  loadMyReports();
  document.addEventListener("keydown", handleKeydown);
});

onBeforeUnmount(() => {
  clearToast();
  clearPendingPhotos();
  document.removeEventListener("keydown", handleKeydown);
});
</script>

<template>
  <div class="feedback-page">
    <header class="page-header">
      <div>
        <div class="page-title-row">
          <h1 class="page-title">意見回報與問題追蹤</h1>
          <FeatureHelpModal guide-key="feedback" />
        </div>
        <p class="page-sub">
          遇到操作異常、資料錯誤或有功能建議時歡迎回報；管理員更新狀態與回覆後，你可以在下方即時查看進度。
        </p>
      </div>
    </header>

    <!-- 回報表單卡片 -->
    <section class="card form-card" aria-labelledby="feedback-form-heading">
      <div class="card-head">
        <h2 id="feedback-form-heading" class="section-title">提交新回報</h2>
        <span class="required-hint"><span class="req-star">*</span> 為必填欄位</span>
      </div>

      <p v-if="formError" class="banner banner-error" role="alert">
        {{ formError }}
      </p>

      <form class="feedback-form" @submit.prevent="submitFeedback">
        <div class="form-grid">
          <div class="field field-full">
            <span class="field-label">
              分類 <span class="req-star">*</span>
            </span>
            <div class="category-switch" role="radiogroup" aria-label="回報分類">
              <button
                type="button"
                role="radio"
                :aria-checked="!isFeatureWish"
                :class="['cat-switch-btn', { active: !isFeatureWish }]"
                :disabled="submitting"
                @click="selectCategory('bug')"
              >
                <span class="cat-switch-title">🛠️ 問題回報</span>
                <span class="cat-switch-desc">操作異常、錯誤訊息或資料有誤</span>
              </button>
              <button
                type="button"
                role="radio"
                :aria-checked="isFeatureWish"
                :class="['cat-switch-btn is-wish', { active: isFeatureWish }]"
                :disabled="submitting"
                @click="selectCategory('feature')"
              >
                <span class="cat-switch-title">💡 許願功能</span>
                <span class="cat-switch-desc">想要新增的功能或改善點子</span>
              </button>
            </div>
          </div>

          <div class="field field-full">
            <label class="field-label" for="fb-subject">
              主題 <span class="req-star">*</span>
            </label>
            <input
              id="fb-subject"
              v-model="form.subject"
              type="text"
              required
              maxlength="100"
              class="text-input"
              :disabled="submitting"
              :placeholder="
                isFeatureWish
                  ? '簡述你想要的新功能（例如：新增登山裝備重量清單、行程支援匯出 PDF）'
                  : '簡述遇到的問題（例如：百岳上河匯出 Excel 缺少 D0 日期）'
              "
            />
          </div>

          <div :class="['field', { 'field-full': isFeatureWish }]">
            <label class="field-label" for="fb-page">
              <template v-if="isFeatureWish">相關頁面（選填）</template>
              <template v-else>哪一個頁面 <span class="req-star">*</span></template>
            </label>
            <select
              id="fb-page"
              v-model="form.page_select"
              :required="!isFeatureWish"
              class="text-input"
              :disabled="submitting"
            >
              <option v-if="isFeatureWish" value="">全新功能／不限特定頁面</option>
              <option v-else value="" disabled>請選擇頁面</option>
              <option v-for="opt in PAGE_OPTIONS" :key="opt" :value="opt">
                {{ opt }}
              </option>
            </select>
          </div>

          <div v-if="!isFeatureWish" class="field">
            <label class="field-label" for="fb-feature">
              哪一個功能有問題 <span class="req-star">*</span>
            </label>
            <input
              id="fb-feature"
              v-model="form.feature_name"
              type="text"
              required
              maxlength="100"
              class="text-input"
              :disabled="submitting"
              placeholder="例如：GPX 上傳、雲端儲存、地圖圖層、氣象查詢..."
            />
          </div>

          <div v-if="form.page_select === '其他頁面'" class="field field-full">
            <label class="field-label" for="fb-custom-page">
              請填寫頁面名稱 <span class="req-star">*</span>
            </label>
            <input
              id="fb-custom-page"
              v-model="form.custom_page"
              type="text"
              required
              maxlength="80"
              class="text-input"
              :disabled="submitting"
              placeholder="請輸入您操作的頁面或網址"
            />
          </div>

          <div class="field field-full">
            <div class="label-row">
              <label class="field-label" for="fb-content">
                {{ isFeatureWish ? "許願功能說明" : "問題內容說明" }}
                <span class="req-star">*</span>
              </label>
              <span class="char-counter">{{ form.content.length }} / 3000</span>
            </div>
            <textarea
              id="fb-content"
              v-model="form.content"
              required
              rows="5"
              maxlength="3000"
              class="textarea-input"
              :disabled="submitting"
              :placeholder="
                isFeatureWish
                  ? '請描述你想要什麼功能、平常在什麼情境會用到，以及期待的操作方式...'
                  : '請描述操作步驟、原本預期結果與實際發生的錯誤訊息，方便管理員快速排查...'
              "
            ></textarea>
          </div>

          <div class="field field-full">
            <div class="label-row">
              <span class="field-label">
                夾帶照片（選填，最多 {{ MAX_IMAGES }} 張）
              </span>
              <span class="photo-count">
                已選擇 {{ pendingPhotos.length }} / {{ MAX_IMAGES }} 張
              </span>
            </div>

            <div
              :class="['upload-dropzone', { 'is-dragover': isDragOver, disabled: submitting }]"
              @dragover.prevent="isDragOver = true"
              @dragleave.prevent="isDragOver = false"
              @drop.prevent="handleDrop"
              @click="!submitting && triggerFilePicker()"
            >
              <input
                ref="fileInputRef"
                type="file"
                accept="image/*"
                multiple
                hidden
                @change="handleFileChange"
              />
              <div class="upload-title">📷 點擊選擇截圖或照片，或將圖片拖曳到此處</div>
              <div class="upload-hint">
                支援 JPG、PNG、WebP；上傳時會自動壓縮，方便快速檢視
              </div>
            </div>

            <div v-if="pendingPhotos.length > 0" class="photo-preview-grid">
              <div
                v-for="photo in pendingPhotos"
                :key="photo.id"
                class="photo-preview-item"
              >
                <img
                  :src="photo.previewUrl"
                  :alt="photo.name"
                  class="photo-preview-img"
                  @click="openLightbox(photo.previewUrl)"
                />
                <button
                  type="button"
                  class="photo-remove-btn"
                  title="移除照片"
                  aria-label="移除照片"
                  :disabled="submitting"
                  @click.stop="removePendingPhoto(photo.id)"
                >
                  ✕
                </button>
              </div>
            </div>
          </div>
        </div>

        <div class="form-actions">
          <button
            type="submit"
            class="btn btn-primary"
            :disabled="submitting"
          >
            {{
              submitting
                ? submitStepText || "送出中..."
                : isFeatureWish
                  ? "送出功能許願"
                  : "送出意見回報"
            }}
          </button>
        </div>
      </form>
    </section>

    <!-- 我的回報紀錄與管理員回覆 -->
    <section class="card list-card" aria-labelledby="my-reports-heading">
      <div class="list-header">
        <div>
          <h2 id="my-reports-heading" class="section-title">
            我的回報紀錄（{{ reports.length }}）
          </h2>
          <p class="list-sub">這裡會顯示你提交的所有案件狀態與管理員回覆</p>
        </div>
        <button
          type="button"
          class="btn btn-outline"
          :disabled="listLoading"
          @click="loadMyReports"
        >
          {{ listLoading ? "載入中..." : "重新整理" }}
        </button>
      </div>

      <div class="filter-bar">
        <button
          type="button"
          :class="['filter-btn', { active: filterStatus === 'all' }]"
          @click="filterStatus = 'all'"
        >
          全部（{{ statusCounts.all }}）
        </button>
        <button
          type="button"
          :class="['filter-btn', { active: filterStatus === 'pending' }]"
          @click="filterStatus = 'pending'"
        >
          待處理（{{ statusCounts.pending }}）
        </button>
        <button
          type="button"
          :class="['filter-btn', { active: filterStatus === 'resolved' }]"
          @click="filterStatus = 'resolved'"
        >
          已處理完成（{{ statusCounts.resolved }}）
        </button>
        <button
          type="button"
          :class="['filter-btn', { active: filterStatus === 'closed' }]"
          @click="filterStatus = 'closed'"
        >
          已結案（{{ statusCounts.closed }}）
        </button>
      </div>

      <p v-if="listError" class="banner banner-error" role="alert">
        {{ listError }}
      </p>

      <div v-if="listLoading && reports.length === 0" class="empty-box">
        讀取回報紀錄中...
      </div>
      <div v-else-if="filteredReports.length === 0" class="empty-box">
        {{ reports.length === 0 ? "你目前還沒有提交過意見回報。" : "此狀態下尚無回報紀錄。" }}
      </div>

      <div v-else class="report-list">
        <article
          v-for="rep in filteredReports"
          :key="rep.id"
          class="report-card"
        >
          <div class="report-top">
            <div class="report-title-group">
              <span :class="['status-tag', getStatusInfo(rep.status).className]">
                {{ getStatusInfo(rep.status).label }}
              </span>
              <span
                :class="[
                  'cat-tag',
                  rep.category === 'feature' ? 'cat-tag-feature' : 'cat-tag-bug'
                ]"
              >
                {{ rep.category === "feature" ? "💡 許願功能" : "🛠️ 問題回報" }}
              </span>
              <h3 class="report-subject">{{ rep.subject }}</h3>
            </div>
            <time class="report-time">{{ rep.created_at }}</time>
          </div>

          <div
            v-if="
              (rep.page_name && !(rep.category === 'feature' && rep.page_name === '許願功能')) ||
              rep.feature_name
            "
            class="report-meta-tags"
          >
            <span
              v-if="rep.page_name && !(rep.category === 'feature' && rep.page_name === '許願功能')"
              class="meta-chip"
            >
              📄 {{ rep.category === "feature" ? "相關頁面" : "頁面" }}：{{ rep.page_name }}
            </span>
            <span v-if="rep.feature_name" class="meta-chip">
              ⚙️ 功能：{{ rep.feature_name }}
            </span>
          </div>

          <p class="report-content">{{ rep.content }}</p>

          <div v-if="rep.image_urls && rep.image_urls.length > 0" class="report-photos">
            <button
              v-for="(imgUrl, idx) in rep.image_urls"
              :key="imgUrl"
              type="button"
              class="report-photo-thumb-btn"
              :title="`點擊檢視第 ${idx + 1} 張附圖`"
              @click="openLightbox(imgUrl)"
            >
              <img
                :src="imgUrl"
                :alt="`${rep.subject} 附圖 ${idx + 1}`"
                class="report-photo-thumb"
                loading="lazy"
              />
            </button>
          </div>

          <!-- 累積處理對話紀錄串 -->
          <div v-if="rep.messages && rep.messages.length > 0" class="thread-list">
            <div
              v-for="msg in rep.messages"
              :key="msg.id"
              :class="[
                'thread-msg',
                msg.action === 'user_confirm_resolved'
                  ? 'thread-msg-resolved'
                  : msg.sender_role === 'admin'
                    ? 'thread-msg-admin'
                    : 'thread-msg-user'
              ]"
            >
              <div class="thread-msg-head">
                <span class="thread-msg-badge">
                  {{
                    msg.action === "user_confirm_resolved"
                      ? "✅ 提案人確認已解決"
                      : msg.sender_role === "admin"
                        ? "🛡️ 管理員回覆"
                        : "👤 我的補充回覆"
                  }}
                </span>
                <span class="thread-msg-meta">
                  {{ msg.sender_name }}{{ msg.created_at ? ` · ${msg.created_at}` : "" }}
                </span>
              </div>
              <p class="thread-msg-text">{{ msg.content }}</p>
            </div>
          </div>
          <div v-else-if="rep.status === 'pending'" class="status-note-box status-note-pending">
            已收到回報，管理員將儘快檢視並回覆。
          </div>

          <!-- 待提案人確認結案提示列（管理員改為「已處理完成」後顯示） -->
          <div v-if="rep.status === 'resolved'" class="resolve-confirm-bar">
            <div class="resolve-confirm-text">
              <strong>管理員已標記為「已處理完成」</strong>
              <span>請測試功能是否正常；若已沒問題請點右側「已解決」，案件才會正式結案。</span>
            </div>
            <button
              type="button"
              class="btn-resolve-confirm"
              :disabled="resolvingId === rep.id || replySendingId === rep.id"
              @click="confirmReportResolved(rep)"
            >
              {{ resolvingId === rep.id ? "處理中..." : "✓ 已解決（結案）" }}
            </button>
          </div>

          <!-- 未結案時可持續疊加補充回覆 -->
          <form
            v-if="rep.status !== 'closed'"
            class="user-reply-form"
            @submit.prevent="sendUserReply(rep)"
          >
            <p v-if="actionErrorMap[rep.id]" class="reply-inline-error">
              {{ actionErrorMap[rep.id] }}
            </p>
            <div class="user-reply-row">
              <input
                v-model="replyDrafts[rep.id]"
                type="text"
                maxlength="2000"
                class="text-input user-reply-input"
                :disabled="replySendingId === rep.id || resolvingId === rep.id"
                :placeholder="
                  rep.status === 'resolved'
                    ? '測試後還有問題？輸入補充說明送出後會重新通知管理員...'
                    : '輸入補充說明或後續測試結果...'
                "
              />
              <button
                type="submit"
                class="btn btn-outline user-reply-btn"
                :disabled="
                  replySendingId === rep.id ||
                  resolvingId === rep.id ||
                  !(replyDrafts[rep.id] || '').trim()
                "
              >
                {{
                  replySendingId === rep.id
                    ? "送出中..."
                    : rep.status === "resolved"
                      ? "補充回報"
                      : "送出回覆"
                }}
              </button>
              <button
                v-if="rep.status === 'pending'"
                type="button"
                class="btn-resolve-ghost"
                :disabled="resolvingId === rep.id || replySendingId === rep.id"
                @click="confirmReportResolved(rep)"
              >
                已解決
              </button>
            </div>
          </form>

          <div v-else class="status-note-box status-note-closed">
            此案件已確認解決並結案。
          </div>
        </article>
      </div>
    </section>

    <!-- 附圖放大檢視視窗 -->
    <Teleport to="body">
      <div
        v-if="lightboxUrl"
        class="lightbox-backdrop"
        role="dialog"
        aria-modal="true"
        aria-label="照片放大預覽"
        @click.self="closeLightbox"
      >
        <div class="lightbox-inner">
          <button
            type="button"
            class="lightbox-close"
            aria-label="關閉預覽"
            @click="closeLightbox"
          >
            ✕
          </button>
          <img :src="lightboxUrl" alt="回報附圖原圖" class="lightbox-img" />
        </div>
      </div>
    </Teleport>

    <!-- 底部浮動小提示 -->
    <Transition name="fb-toast-fade">
      <div
        v-if="toastMessage"
        class="fb-toast"
        role="status"
        aria-live="polite"
      >
        <span class="fb-toast-text">✅ {{ toastMessage }}</span>
        <button
          type="button"
          class="fb-toast-close"
          aria-label="關閉提示"
          @click="clearToast"
        >
          ✕
        </button>
      </div>
    </Transition>
  </div>
</template>

<style scoped>
.feedback-page {
  max-width: 980px;
  margin: 0 auto;
  padding: 24px 20px 48px;
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.page-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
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
  line-height: 1.5;
}

.card {
  background-color: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  padding: 20px 22px;
  box-shadow: 0 4px 12px rgba(15, 23, 42, 0.04);
}

.card-head,
.list-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  flex-wrap: wrap;
  gap: 10px;
  margin-bottom: 14px;
}

.section-title {
  margin: 0;
  font-size: 1.05rem;
  font-weight: 800;
  color: #0f172a;
}

.list-sub {
  margin: 3px 0 0;
  font-size: 0.82rem;
  color: #64748b;
}

.required-hint {
  font-size: 0.8rem;
  color: #64748b;
}

.req-star {
  color: #dc2626;
  font-weight: 700;
}

.banner {
  margin: 0 0 14px;
  padding: 10px 14px;
  border-radius: 8px;
  font-size: 0.88rem;
  line-height: 1.5;
}

.banner-error {
  background-color: #fef2f2;
  border: 1px solid #fecaca;
  color: #b91c1c;
}

.banner-success {
  background-color: #f0fdf4;
  border: 1px solid #bbf7d0;
  color: #15803d;
}

.feedback-form {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.form-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px 16px;
}

.field {
  display: flex;
  flex-direction: column;
  gap: 6px;
  min-width: 0;
}

.field-full {
  grid-column: 1 / -1;
}

.label-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
}

.field-label {
  font-size: 0.84rem;
  font-weight: 700;
  color: #334155;
}

.char-counter,
.photo-count {
  font-size: 0.76rem;
  color: #64748b;
}

.text-input,
.textarea-input {
  width: 100%;
  box-sizing: border-box;
  padding: 9px 12px;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  font-size: 0.9rem;
  color: #0f172a;
  background-color: #ffffff;
  font-family: inherit;
  transition: border-color 0.15s, box-shadow 0.15s;
}

.text-input:focus,
.textarea-input:focus {
  outline: none;
  border-color: #0284c7;
  box-shadow: 0 0 0 3px rgba(2, 132, 199, 0.14);
}

.textarea-input {
  resize: vertical;
  min-height: 112px;
  line-height: 1.55;
}

.upload-dropzone {
  border: 1.5px dashed #cbd5e1;
  border-radius: 10px;
  background-color: #f8fafc;
  padding: 18px 14px;
  text-align: center;
  cursor: pointer;
  transition: border-color 0.15s, background-color 0.15s;
}

.upload-dropzone:hover,
.upload-dropzone.is-dragover {
  border-color: #0284c7;
  background-color: #f0f9ff;
}

.upload-dropzone.disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.upload-title {
  font-size: 0.88rem;
  font-weight: 700;
  color: #334155;
}

.upload-hint {
  margin-top: 4px;
  font-size: 0.78rem;
  color: #64748b;
}

.photo-preview-grid {
  margin-top: 10px;
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
}

.photo-preview-item {
  position: relative;
  width: 96px;
  height: 96px;
  border-radius: 8px;
  overflow: hidden;
  border: 1px solid #cbd5e1;
  background-color: #f1f5f9;
}

.photo-preview-img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
  cursor: zoom-in;
}

.photo-remove-btn {
  position: absolute;
  top: 4px;
  right: 4px;
  width: 22px;
  height: 22px;
  border: none;
  border-radius: 999px;
  background-color: rgba(15, 23, 42, 0.75);
  color: #ffffff;
  font-size: 0.72rem;
  line-height: 1;
  cursor: pointer;
  display: flex;
  align-items: center;
  justify-content: center;
}

.photo-remove-btn:hover {
  background-color: #dc2626;
}

.form-actions {
  display: flex;
  justify-content: flex-end;
}

.btn {
  padding: 9px 18px;
  border-radius: 8px;
  font-size: 0.88rem;
  font-weight: 700;
  cursor: pointer;
  border: 1px solid transparent;
  transition: background-color 0.15s, border-color 0.15s;
}

.btn:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.btn-primary {
  background-color: #0284c7;
  color: #ffffff;
}

.btn-primary:hover:not(:disabled) {
  background-color: #0369a1;
}

.btn-outline {
  background-color: #ffffff;
  color: #334155;
  border-color: #cbd5e1;
  padding: 7px 13px;
  font-size: 0.82rem;
}

.btn-outline:hover:not(:disabled) {
  background-color: #f1f5f9;
}

.filter-bar {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 14px;
}

.filter-btn {
  padding: 6px 13px;
  border-radius: 999px;
  border: 1px solid #cbd5e1;
  background-color: #ffffff;
  color: #475569;
  font-size: 0.82rem;
  font-weight: 600;
  cursor: pointer;
}

.filter-btn.active {
  background-color: #0284c7;
  border-color: #0284c7;
  color: #ffffff;
}

.empty-box {
  background-color: #f8fafc;
  border: 1px dashed #cbd5e1;
  border-radius: 10px;
  padding: 28px 16px;
  text-align: center;
  color: #64748b;
  font-size: 0.88rem;
}

.report-list {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.report-card {
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  padding: 15px 16px;
  background-color: #ffffff;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.report-top {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  flex-wrap: wrap;
  gap: 8px;
}

.report-title-group {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  min-width: 0;
}

.report-subject {
  margin: 0;
  font-size: 1rem;
  font-weight: 800;
  color: #0f172a;
  word-break: break-word;
}

.report-time {
  font-size: 0.78rem;
  color: #64748b;
  white-space: nowrap;
}

.status-tag {
  display: inline-block;
  padding: 3px 9px;
  border-radius: 999px;
  font-size: 0.76rem;
  font-weight: 700;
  white-space: nowrap;
}

.status-pending {
  background-color: #fef3c7;
  color: #b45309;
}

.status-in-progress {
  background-color: #e0f2fe;
  color: #0369a1;
}

.status-resolved {
  background-color: #dcfce7;
  color: #15803d;
}

.status-closed {
  background-color: #f1f5f9;
  color: #475569;
}

.report-meta-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.meta-chip {
  font-size: 0.78rem;
  font-weight: 600;
  color: #334155;
  background-color: #f1f5f9;
  padding: 3px 9px;
  border-radius: 6px;
}

.report-content {
  margin: 0;
  font-size: 0.9rem;
  color: #1e293b;
  white-space: pre-wrap;
  word-break: break-word;
  line-height: 1.6;
}

.report-photos {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.report-photo-thumb-btn {
  padding: 0;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  overflow: hidden;
  width: 84px;
  height: 84px;
  background-color: #f8fafc;
  cursor: zoom-in;
}

.report-photo-thumb {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}

.admin-reply-box {
  background-color: #f0f9ff;
  border: 1px solid #bae6fd;
  border-left: 4px solid #0284c7;
  border-radius: 8px;
  padding: 11px 14px;
}

.admin-reply-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  margin-bottom: 6px;
}

.admin-reply-badge {
  font-size: 0.78rem;
  font-weight: 800;
  color: #0369a1;
}

.admin-reply-meta {
  font-size: 0.75rem;
  color: #64748b;
}

.admin-reply-text {
  margin: 0;
  font-size: 0.88rem;
  color: #0f172a;
  white-space: pre-wrap;
  word-break: break-word;
  line-height: 1.55;
}

.status-note-box {
  font-size: 0.8rem;
  color: #475569;
  background-color: #f8fafc;
  border-radius: 6px;
  padding: 7px 11px;
}

.status-note-pending {
  color: #92400e;
  background-color: #fffbeb;
}

.status-note-closed {
  color: #475569;
  background-color: #f1f5f9;
}

.thread-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.thread-msg {
  border-radius: 8px;
  padding: 10px 13px;
  border: 1px solid #e2e8f0;
}

.thread-msg-admin {
  background-color: #f0f9ff;
  border-color: #bae6fd;
  border-left: 4px solid #0284c7;
}

.thread-msg-user {
  background-color: #f8fafc;
  border-color: #cbd5e1;
  border-left: 4px solid #64748b;
}

.thread-msg-resolved {
  background-color: #f0fdf4;
  border-color: #bbf7d0;
  border-left: 4px solid #16a34a;
}

.thread-msg-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  margin-bottom: 5px;
}

.thread-msg-badge {
  font-size: 0.78rem;
  font-weight: 800;
  color: #0369a1;
}

.thread-msg-user .thread-msg-badge {
  color: #334155;
}

.thread-msg-resolved .thread-msg-badge {
  color: #15803d;
}

.thread-msg-meta {
  font-size: 0.75rem;
  color: #64748b;
}

.thread-msg-text {
  margin: 0;
  font-size: 0.88rem;
  color: #0f172a;
  white-space: pre-wrap;
  word-break: break-word;
  line-height: 1.55;
}

.resolve-confirm-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px;
  padding: 11px 14px;
  border-radius: 9px;
  background-color: #f0fdf4;
  border: 1px solid #86efac;
}

.resolve-confirm-text {
  display: flex;
  flex-direction: column;
  gap: 2px;
  font-size: 0.84rem;
  color: #166534;
}

.btn-resolve-confirm {
  padding: 8px 15px;
  border: none;
  border-radius: 8px;
  background-color: #16a34a;
  color: #ffffff;
  font-size: 0.86rem;
  font-weight: 700;
  cursor: pointer;
  white-space: nowrap;
}

.btn-resolve-confirm:hover:not(:disabled) {
  background-color: #15803d;
}

.btn-resolve-confirm:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}

.user-reply-form {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.reply-inline-error {
  margin: 0;
  font-size: 0.8rem;
  color: #b91c1c;
}

.user-reply-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.user-reply-input {
  flex: 1 1 240px;
  height: 36px;
  font-size: 0.86rem;
}

.user-reply-btn {
  height: 36px;
  padding: 0 13px;
  white-space: nowrap;
}

.btn-resolve-ghost {
  height: 36px;
  padding: 0 12px;
  border-radius: 8px;
  border: 1px solid #86efac;
  background-color: #f0fdf4;
  color: #15803d;
  font-size: 0.83rem;
  font-weight: 700;
  cursor: pointer;
  white-space: nowrap;
}

.btn-resolve-ghost:hover:not(:disabled) {
  background-color: #dcfce7;
}

.lightbox-backdrop {
  position: fixed;
  inset: 0;
  background-color: rgba(15, 23, 42, 0.78);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 20px;
  z-index: 3000;
}

.lightbox-inner {
  position: relative;
  max-width: 92vw;
  max-height: 90vh;
}

.lightbox-img {
  max-width: 92vw;
  max-height: 86vh;
  border-radius: 10px;
  display: block;
  box-shadow: 0 20px 50px rgba(0, 0, 0, 0.45);
}

.lightbox-close {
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

.fb-toast {
  position: fixed;
  left: 50%;
  bottom: 24px;
  transform: translateX(-50%);
  z-index: 2600;
  max-width: min(560px, calc(100vw - 32px));
  background-color: #0f172a;
  color: #f8fafc;
  padding: 11px 16px;
  border-radius: 12px;
  box-shadow: 0 12px 28px rgba(15, 23, 42, 0.24);
  display: flex;
  align-items: center;
  gap: 12px;
  font-size: 0.88rem;
  line-height: 1.45;
}

.fb-toast-text {
  word-break: break-word;
}

.fb-toast-close {
  background: none;
  border: none;
  color: #94a3b8;
  font-size: 0.95rem;
  cursor: pointer;
  padding: 2px 4px;
  flex-shrink: 0;
}

.fb-toast-close:hover {
  color: #ffffff;
}

.fb-toast-fade-enter-active,
.fb-toast-fade-leave-active {
  transition: opacity 0.2s ease, transform 0.2s ease;
}

.fb-toast-fade-enter-from,
.fb-toast-fade-leave-to {
  opacity: 0;
  transform: translate(-50%, 14px);
}

@media (max-width: 640px) {
  .feedback-page {
    padding: 16px 12px 36px;
  }

  .card {
    padding: 16px 14px;
  }

  .form-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}

.page-title-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 4px;
}

.page-title-row .page-title {
  margin: 0;
}

.category-switch {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}

.cat-switch-btn {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 3px;
  padding: 11px 14px;
  border-radius: 10px;
  border: 1.5px solid #cbd5e1;
  background: #f8fafc;
  color: #334155;
  text-align: left;
  cursor: pointer;
  transition: border-color 0.15s ease, background-color 0.15s ease, box-shadow 0.15s ease;
}

.cat-switch-btn:hover:not(:disabled) {
  border-color: #7dd3fc;
  background: #f0f9ff;
}

.cat-switch-btn.active {
  border-color: #0284c7;
  background: #f0f9ff;
  box-shadow: 0 0 0 3px rgba(2, 132, 199, 0.12);
}

.cat-switch-btn.is-wish.active {
  border-color: #7c3aed;
  background: #f5f3ff;
  box-shadow: 0 0 0 3px rgba(124, 58, 237, 0.12);
}

.cat-switch-title {
  font-size: 14px;
  font-weight: 700;
  color: #0f172a;
}

.cat-switch-desc {
  font-size: 12px;
  color: #64748b;
}

.cat-tag {
  display: inline-flex;
  align-items: center;
  padding: 2px 9px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 700;
  white-space: nowrap;
}

.cat-tag-bug {
  background: #f1f5f9;
  color: #475569;
  border: 1px solid #cbd5e1;
}

.cat-tag-feature {
  background: #f5f3ff;
  color: #6d28d9;
  border: 1px solid #ddd6fe;
}

@media (max-width: 520px) {
  .category-switch {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
