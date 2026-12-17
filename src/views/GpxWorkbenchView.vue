<script setup>
import { ref, computed } from "vue";
import RouteMap from "../components/RouteMap.vue";
import ElevationChart from "../components/ElevationChart.vue";
import {
  parseGpxContent,
  wgs84ToTwd97,
  buildExportGpx,
  recalculateGpxTrack,
  realignItemsToPoints,
  trimTrackBetweenIndices
} from "../utils/gpxParser.js";
import { exportZipPackage, parseZipPackage } from "../utils/zipHandler.js";
import {
  isSupportedImageFile,
  convertImageFileToDataUrl,
  processBatchPhotos
} from "../utils/photoExifHandler.js";

const gpxData = ref(null);
const errorMessage = ref("");
const isDragging = ref(false);
const isProcessing = ref(false);
const batchProgressText = ref("");
const batchNotice = ref("");

// 路徑點位圖文標註清單
const annotations = ref([]);
const focusedPointIndex = ref(null);

// 新增標註彈窗狀態（支援名稱與多張照片）
const isModalOpen = ref(false);
const selectedPoint = ref(null);
const noteName = ref("");
const noteText = ref("");
const noteImages = ref([]);
const isPhotoDragging = ref(false);

// 檢視／編輯／刪除既有航點或自訂標註的視窗狀態
const viewingTarget = ref(null); // { type: "waypoint" | "annotation", item }
const isConfirmingDelete = ref(false);
const isEditing = ref(false);
const editName = ref("");
const editText = ref("");
const editImages = ref([]);
const isEditPhotoDragging = ref(false);

// 全螢幕照片燈箱預覽狀態
const lightboxImages = ref([]);
const lightboxIndex = ref(0);

const selectedTwd97 = computed(() => {
  if (!selectedPoint.value) return null;
  return wgs84ToTwd97(selectedPoint.value.lat, selectedPoint.value.lon);
});

const viewingItem = computed(() => viewingTarget.value?.item || null);

const viewingTwd97 = computed(() => {
  const item = viewingItem.value;
  if (!item) return null;
  return item.twd97 || wgs84ToTwd97(item.lat, item.lon);
});

const editTool = ref("trim"); // "trim" | "extend-end" | "extend-start"
const isEditingTrack = ref(false);
const trackHistory = ref([]);
const trimIndices = ref([]);

/**
 * 將目前的軌跡點深拷貝存進歷史紀錄堆疊
 * 目的：在執行剪除或延長前先留一份快照，供「復原」功能還原
 */
function pushTrackHistory() {
  if (!gpxData.value?.points) return;
  trackHistory.value.push(gpxData.value.points.map((p) => ({ ...p })));
}

/**
 * 套用修改後的軌跡點陣列，並同步更新整份路線資料
 * 1. 重新計算總距離、總爬升／下降、最高低海拔與每個點的里程
 * 2. 將既有的原始航點（藍點）與自訂標註（橘點）重新對齊到新軌跡
 */
function applyUpdatedPoints(nextRawPoints) {
  if (!gpxData.value) return;
  const rebuilt = recalculateGpxTrack(nextRawPoints, gpxData.value.name);
  gpxData.value = {
    ...gpxData.value,
    stats: rebuilt.stats,
    points: rebuilt.points,
    waypoints: realignItemsToPoints(
      gpxData.value.waypoints || [],
      rebuilt.points
    )
  };
  annotations.value = realignItemsToPoints(annotations.value, rebuilt.points);
}

/**
 * 處理「剪除區間」在地圖上點擊軌跡點的流程
 * - 第一次點擊：記錄為剪除起點（編輯列與地圖橘點會即時顯示狀態）
 * - 第二次點擊：將兩點之間的混亂軌跡全部剪除，改用直線連接
 */
function handleSelectTrimPoint(pt) {
  if (!isEditingTrack.value) return;

  // 尚未選取起點時，先暫存第一點的索引位置
  if (trimIndices.value.length === 0) {
    trimIndices.value = [pt.index];
    return;
  }

  const startIdx = trimIndices.value[0];
  const endIdx = pt.index;
  trimIndices.value = [];

  // 若兩點相鄰或點到同一點，中間沒有可剪除的點位則直接結束
  if (Math.abs(endIdx - startIdx) <= 1) {
    return;
  }

  pushTrackHistory();
  const trimmed = trimTrackBetweenIndices(
    gpxData.value.points,
    startIdx,
    endIdx
  );
  applyUpdatedPoints(trimmed);
}

/**
 * 復原上一步軌跡編輯
 * 從歷史堆疊取出最後一次快照並套用，清空尚未完成選取的剪除起點
 */
function undoTrackEdit() {
  const prev = trackHistory.value.pop();
  if (!prev) return;
  trimIndices.value = [];
  applyUpdatedPoints(prev);
}

/**
 * 切換「一般模式」與「軌跡編輯模式」
 * 每次切換時重置回預設的剪刀工具，並清除暫存的選取起點
 */
function toggleTrackEditMode() {
  isEditingTrack.value = !isEditingTrack.value;
  editTool.value = "trim";
  trimIndices.value = [];
}

/**
 * 切換編輯模式下的子工具（剪除區間／從終點延長／從起點延長）
 * 切換工具時順手清空還沒點完的剪除起點，避免殘留橘點標記
 */
function setEditTool(tool) {
  editTool.value = tool;
  trimIndices.value = [];
}

/**
 * 處理「延長路徑」時在地圖上點擊新增軌跡點
 * - 從起點延長（extend-start）：插在軌跡陣列最前面，沿用原起點海拔
 * - 從終點延長（extend-end）：接在軌跡陣列最後面，沿用原終點海拔
 */
function handleExtendTrack({ lat, lon }) {
  if (!isEditingTrack.value || !gpxData.value?.points?.length) return;

  pushTrackHistory();
  const nextPoints = gpxData.value.points.map((p) => ({ ...p }));

  if (editTool.value === "extend-start") {
    const firstPt = nextPoints[0];
    nextPoints.unshift({
      lat,
      lon,
      ele: firstPt.ele,
      time: null
    });
  } else {
    const lastPt = nextPoints[nextPoints.length - 1];
    nextPoints.push({
      lat,
      lon,
      ele: lastPt.ele,
      time: null
    });
  }

  applyUpdatedPoints(nextPoints);
}

function openAnnotationDetail(item) {
  viewingTarget.value = { type: "annotation", item };
  isConfirmingDelete.value = false;
  isEditing.value = false;
  focusedPointIndex.value = item.pointIndex;
}

function openWaypointDetail(item) {
  viewingTarget.value = { type: "waypoint", item };
  isConfirmingDelete.value = false;
  isEditing.value = false;
  focusedPointIndex.value = item.pointIndex;
}

function closeAnnotationDetail() {
  viewingTarget.value = null;
  isConfirmingDelete.value = false;
  isEditing.value = false;
  isEditPhotoDragging.value = false;
}

function startEditing() {
  if (!viewingItem.value) return;
  editName.value = viewingItem.value.name || "";
  editText.value = viewingItem.value.text || "";
  editImages.value = Array.isArray(viewingItem.value.images)
    ? [...viewingItem.value.images]
    : [];
  isConfirmingDelete.value = false;
  isEditing.value = true;
}

function cancelEditing() {
  isEditing.value = false;
  isEditPhotoDragging.value = false;
}

async function appendEditImageFiles(fileList) {
  const files = Array.from(fileList || []).filter(isSupportedImageFile);
  if (files.length === 0) return;

  isProcessing.value = true;
  try {
    for (const file of files) {
      const dataUrl = await convertImageFileToDataUrl(file);
      if (dataUrl) {
        editImages.value.push(dataUrl);
      }
    }
  } catch (err) {
    errorMessage.value = "讀取照片失敗：" + (err.message || "不支援的圖片格式");
  } finally {
    isProcessing.value = false;
  }
}

function handleEditImagesChange(event) {
  appendEditImageFiles(event.target.files);
  event.target.value = "";
}

function handleEditPhotoDrop(event) {
  isEditPhotoDragging.value = false;
  appendEditImageFiles(event.dataTransfer?.files);
}

function removeEditImage(index) {
  editImages.value.splice(index, 1);
}

function saveEdit() {
  if (!viewingTarget.value) return;
  const { type, item } = viewingTarget.value;
  const trimmedName = editName.value.trim();
  const trimmedText = editText.value.trim();

  if (type === "waypoint") {
    if (!gpxData.value) return;
    const idx = gpxData.value.waypoints.findIndex((w) => w.id === item.id);
    if (idx !== -1) {
      const updated = {
        ...gpxData.value.waypoints[idx],
        name: trimmedName || item.name || `航點 #${idx + 1}`,
        text: trimmedText,
        images: [...editImages.value]
      };
      gpxData.value.waypoints.splice(idx, 1, updated);
      viewingTarget.value = { type: "waypoint", item: updated };
    }
  } else {
    if (!trimmedName && !trimmedText && editImages.value.length === 0) {
      alert("請至少填寫名稱、文字說明或保留一張照片！");
      return;
    }
    const idx = annotations.value.findIndex((a) => a.id === item.id);
    if (idx !== -1) {
      const updated = {
        ...annotations.value[idx],
        name: trimmedName,
        text: trimmedText,
        images: [...editImages.value]
      };
      annotations.value.splice(idx, 1, updated);
      viewingTarget.value = { type: "annotation", item: updated };
    }
  }

  isEditing.value = false;
}

function removeViewingPoint() {
  if (!viewingTarget.value) return;
  const { type, item } = viewingTarget.value;
  if (type === "waypoint") {
    if (gpxData.value) {
      gpxData.value.waypoints = gpxData.value.waypoints.filter(
        (w) => w.id !== item.id
      );
    }
    focusedPointIndex.value = null;
    closeAnnotationDetail();
  } else {
    removeAnnotation(item.id);
  }
}

function openLightbox(images, index = 0) {
  if (!images || images.length === 0) return;
  lightboxImages.value = images;
  lightboxIndex.value = index;
}

function closeLightbox() {
  lightboxImages.value = [];
  lightboxIndex.value = 0;
}

function prevLightboxImage() {
  if (lightboxImages.value.length <= 1) return;
  lightboxIndex.value =
    (lightboxIndex.value - 1 + lightboxImages.value.length) %
    lightboxImages.value.length;
}

function nextLightboxImage() {
  if (lightboxImages.value.length <= 1) return;
  lightboxIndex.value = (lightboxIndex.value + 1) % lightboxImages.value.length;
}

async function processFile(file) {
  if (!file) return;
  errorMessage.value = "";
  batchNotice.value = "";
  isEditingTrack.value = false;
  editTool.value = "trim";
  trackHistory.value = [];
  trimIndices.value = [];
  isProcessing.value = true;

  const lowerName = file.name.toLowerCase();

  try {
    if (lowerName.endsWith(".zip")) {
      const { gpxData: parsedGpx, annotations: restoredNotes } =
        await parseZipPackage(file);
      gpxData.value = parsedGpx;
      annotations.value = restoredNotes;
      focusedPointIndex.value = null;
      closeAnnotationDetail();
    } else if (lowerName.endsWith(".gpx")) {
      const xmlText = await file.text();
      const parsed = parseGpxContent(xmlText, file.name.replace(/\.gpx$/i, ""));
      gpxData.value = parsed;
      annotations.value = [];
      focusedPointIndex.value = null;
      closeAnnotationDetail();
    } else {
      errorMessage.value =
        "請上傳副檔名為 .gpx 的軌跡檔，或本工具匯出的 .zip 圖文壓縮包。";
    }
  } catch (err) {
    errorMessage.value =
      err.message || "讀取檔案時發生錯誤，請確認檔案格式是否正確。";
  } finally {
    isProcessing.value = false;
  }
}

function handleFileInput(event) {
  const file = event.target.files?.[0];
  processFile(file);
  event.target.value = "";
}

function handleDrop(event) {
  isDragging.value = false;
  const file = event.dataTransfer?.files?.[0];
  processFile(file);
}

// 點擊地圖或高度圖任意位置開啟新增視窗
function handleSelectPoint(point) {
  selectedPoint.value = point;
  noteName.value = "";
  noteText.value = "";
  noteImages.value = [];
  isPhotoDragging.value = false;
  isModalOpen.value = true;
}

async function appendImageFiles(fileList) {
  const files = Array.from(fileList || []).filter(isSupportedImageFile);
  if (files.length === 0) return;

  isProcessing.value = true;
  try {
    for (const file of files) {
      const dataUrl = await convertImageFileToDataUrl(file);
      if (dataUrl) {
        noteImages.value.push(dataUrl);
      }
    }
  } catch (err) {
    errorMessage.value = "讀取照片失敗：" + (err.message || "不支援的圖片格式");
  } finally {
    isProcessing.value = false;
  }
}

async function handleBatchPhotoInput(event) {
  const files = event.target.files;
  if (!files || files.length === 0 || !gpxData.value) return;

  errorMessage.value = "";
  batchNotice.value = "";
  isProcessing.value = true;
  batchProgressText.value = "準備解析照片定位資訊...";

  const maxTrackDistanceMeters = 200;

  try {
    const { annotations: nextAnnotations, stats } = await processBatchPhotos(
      files,
      gpxData.value.points,
      annotations.value,
      { mergeRadiusMeters: 20, maxTrackDistanceMeters },
      (msg) => {
        batchProgressText.value = msg;
      }
    );

    annotations.value = nextAnnotations;

    const parts = [
      `共處理 ${stats.totalFiles} 張照片`,
      `新增 ${stats.createdPoints} 個點位`,
      `自動合併 ${stats.mergedPhotos} 張相近照片（20m 內）`
    ];
    if (stats.matchedByTime > 0) {
      parts.push(`其中 ${stats.matchedByTime} 張透過拍攝時間反推落點`);
    }
    if (stats.outOfRangeFiles?.length > 0) {
      parts.push(
        `排除 ${stats.outOfRangeFiles.length} 張不在軌跡上（超過 ${maxTrackDistanceMeters}m）的照片`
      );
    }
    if (stats.convertFailedFiles?.length > 0) {
      parts.push(`圖片轉檔失敗 ${stats.convertFailedFiles.length} 張`);
    }
    if (stats.skippedFiles?.length > 0) {
      parts.push(`略過 ${stats.skippedFiles.length} 張無座標／無吻合時間照片`);
    }
    batchNotice.value = parts.join("｜");
  } catch (err) {
    errorMessage.value =
      "批次匯入照片時發生錯誤：" + (err.message || "未知錯誤");
  } finally {
    isProcessing.value = false;
    batchProgressText.value = "";
    event.target.value = "";
  }
}

function handleNoteImagesChange(event) {
  appendImageFiles(event.target.files);
  event.target.value = "";
}

function handlePhotoDrop(event) {
  isPhotoDragging.value = false;
  appendImageFiles(event.dataTransfer?.files);
}

function removeDraftImage(index) {
  noteImages.value.splice(index, 1);
}

function saveAnnotation() {
  if (!selectedPoint.value) return;
  if (
    !noteName.value.trim() &&
    !noteText.value.trim() &&
    noteImages.value.length === 0
  ) {
    alert("請至少輸入名稱、文字說明或選擇一張照片！");
    return;
  }

  annotations.value.push({
    id: Date.now(),
    pointIndex: selectedPoint.value.index,
    distanceKm: selectedPoint.value.distanceKm,
    ele: selectedPoint.value.ele,
    lat: selectedPoint.value.lat,
    lon: selectedPoint.value.lon,
    twd97: wgs84ToTwd97(selectedPoint.value.lat, selectedPoint.value.lon),
    name: noteName.value.trim(),
    takenAt: "",
    text: noteText.value.trim(),
    images: [...noteImages.value]
  });

  annotations.value.sort((a, b) => a.pointIndex - b.pointIndex);
  focusedPointIndex.value = selectedPoint.value.index;
  isModalOpen.value = false;
}

function removeAnnotation(id) {
  annotations.value = annotations.value.filter((item) => item.id !== id);
  focusedPointIndex.value = null;
  closeAnnotationDetail();
}

function triggerDownload(blob, filename) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  URL.revokeObjectURL(url);
}

function exportNewGpx() {
  if (!gpxData.value) return;
  const xmlContent = buildExportGpx(gpxData.value, annotations.value);
  const blob = new Blob([xmlContent], {
    type: "application/gpx+xml;charset=utf-8"
  });
  const safeName = (gpxData.value.name || "route").replace(
    /[\\/:*?"<>|]/g,
    "_"
  );
  triggerDownload(blob, `${safeName}_已標註.gpx`);
}

async function exportNewZip() {
  if (!gpxData.value) return;
  try {
    isProcessing.value = true;
    const zipBlob = await exportZipPackage(gpxData.value, annotations.value);
    const safeName = (gpxData.value.name || "route").replace(
      /[\\/:*?"<>|]/g,
      "_"
    );
    triggerDownload(zipBlob, `${safeName}_圖文包.zip`);
  } catch (err) {
    errorMessage.value = "打包壓縮檔失敗：" + (err.message || "未知錯誤");
  } finally {
    isProcessing.value = false;
  }
}
</script>

<template>
  <div class="page-container">
    <!-- 頁面頂部標題 -->
    <div class="page-header">
      <div>
        <h1 class="page-title">GPX 軌跡工作台</h1>
      </div>
    </div>

    <!-- 右側固定垂直置中功能列（手機版自動改為底部橫排） -->
    <aside class="floating-toolbar" aria-label="功能列">
      <!-- 1. 上傳 .gpx / .zip -->
      <label class="toolbar-btn toolbar-upload">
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
        <span class="mobile-label">上傳</span>
        <span class="toolbar-tooltip">上傳 .gpx / .zip</span>
        <input
          key="gpx-zip-input"
          type="file"
          accept=".gpx,.zip"
          hidden
          @change="handleFileInput"
        />
      </label>

      <template v-if="gpxData">
        <div class="toolbar-divider"></div>

        <!-- 2. 批次匯入照片（自動定位） -->
        <label
          :class="['toolbar-btn', 'toolbar-photo', { disabled: isProcessing }]"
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
            <path
              d="M23 19a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4l2-3h6l2 3h4a2 2 0 0 1 2 2z"
            />
            <circle cx="12" cy="13" r="4" />
          </svg>
          <span class="mobile-label">照片</span>
          <span class="toolbar-tooltip">批次匯入照片（自動定位）</span>
          <input
            key="batch-photo-input"
            type="file"
            accept="image/*,.heic,.heif"
            multiple
            hidden
            :disabled="isProcessing"
            @change="handleBatchPhotoInput"
          />
        </label>

        <!-- 3. 匯出純 .gpx -->
        <button
          type="button"
          class="toolbar-btn toolbar-gpx"
          :disabled="isProcessing"
          @click="exportNewGpx"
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
            <path
              d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"
            />
            <polyline points="14 2 14 8 20 8" />
            <line x1="12" y1="18" x2="12" y2="12" />
            <polyline points="9 15 12 18 15 15" />
          </svg>
          <span class="mobile-label">GPX</span>
          <span class="toolbar-tooltip">匯出純 .gpx</span>
        </button>

        <!-- 4. 匯出圖文包 .zip -->
        <button
          type="button"
          class="toolbar-btn toolbar-zip"
          :disabled="isProcessing"
          @click="exportNewZip"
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
            <polyline points="21 8 21 21 3 21 3 8" />
            <rect x="1" y="3" width="22" height="5" />
            <line x1="10" y1="12" x2="14" y2="12" />
          </svg>
          <span class="mobile-label">ZIP</span>
          <span class="toolbar-tooltip">匯出圖文包 .zip</span>
        </button>
      </template>
    </aside>

    <div v-if="errorMessage" class="error-banner">
      {{ errorMessage }}
    </div>

    <div v-if="batchProgressText" class="progress-banner">
      ⏳ {{ batchProgressText }}
    </div>

    <div v-if="batchNotice" class="info-banner">
      <span>✅ {{ batchNotice }}</span>
      <button type="button" class="banner-close" @click="batchNotice = ''">
        ✕
      </button>
    </div>

    <!-- 尚未上傳檔案時的拖曳上傳區塊 -->
    <div
      v-if="!gpxData"
      :class="['dropzone', { dragging: isDragging }]"
      @dragover.prevent="isDragging = true"
      @dragleave.prevent="isDragging = false"
      @drop.prevent="handleDrop"
    >
      <div class="dropzone-icon">🗺️</div>
      <h3>將 .gpx 或 .zip 圖文包拖曳至此處</h3>
      <p>
        支援單純 .gpx 軌跡檔，或本工具匯出的 .zip
        含照片壓縮包（自動還原所有圖文標註）
      </p>
      <div class="dropzone-btns">
        <label class="btn-primary">
          從電腦選取 .gpx 或 .zip 檔案
          <input
            key="dropzone-gpx-input"
            type="file"
            accept=".gpx,.zip"
            hidden
            @change="handleFileInput"
          />
        </label>
      </div>
    </div>

    <!-- 已載入 GPX 後的完整分析與編輯畫面 -->
    <template v-else>
      <!-- 1. 路線資訊摘要卡片 -->
      <section class="route-summary-card">
        <div class="route-title-row">
          <h2 class="route-name">{{ gpxData.name }}</h2>
        </div>

        <div class="stats-grid">
          <div class="stat-item">
            <span class="stat-label">總距離</span>
            <span class="stat-value">
              {{ gpxData.stats.totalDistanceKm }} <small>km</small>
            </span>
          </div>
          <div class="stat-item">
            <span class="stat-label">總爬升</span>
            <span class="stat-value ascent">
              +{{ gpxData.stats.totalAscent }} <small>m</small>
            </span>
          </div>
          <div class="stat-item">
            <span class="stat-label">總下降</span>
            <span class="stat-value descent">
              -{{ gpxData.stats.totalDescent }} <small>m</small>
            </span>
          </div>
          <div class="stat-item">
            <span class="stat-label">最高 / 最低海拔</span>
            <span class="stat-value">
              {{ gpxData.stats.maxEle }} / {{ gpxData.stats.minEle }}
              <small>m</small>
            </span>
          </div>
          <div class="stat-item">
            <span class="stat-label">最大海拔落差</span>
            <span class="stat-value">
              {{ gpxData.stats.eleDrop }} <small>m</small>
            </span>
          </div>
          <div class="stat-item">
            <span class="stat-label">GPX 紀錄點數</span>
            <span class="stat-value">
              {{ gpxData.stats.pointCount }} <small>點</small>
            </span>
          </div>
        </div>
      </section>

      <!-- 軌跡編輯模式控制列 -->
      <section class="track-edit-bar">
        <div class="track-edit-top">
          <div class="track-edit-left">
            <button
              type="button"
              :class="['btn-edit-mode', { active: isEditingTrack }]"
              @click="toggleTrackEditMode"
            >
              {{ isEditingTrack ? "結束軌跡編輯" : "編輯／清理軌跡" }}
            </button>

            <div v-if="isEditingTrack" class="edit-tool-tabs">
              <button
                type="button"
                :class="['btn-sub-tool', { active: editTool === 'trim' }]"
                @click="setEditTool('trim')"
              >
                ✂️ 剪除區間
              </button>
              <button
                type="button"
                :class="['btn-sub-tool', { active: editTool === 'extend-end' }]"
                @click="setEditTool('extend-end')"
              >
                ➕ 從終點延長
              </button>
              <button
                type="button"
                :class="[
                  'btn-sub-tool',
                  { active: editTool === 'extend-start' }
                ]"
                @click="setEditTool('extend-start')"
              >
                ➕ 從起點延長
              </button>
            </div>
          </div>

          <div
            v-if="isEditingTrack && gpxData?.points?.length"
            class="track-edit-actions"
          >
            <button
              type="button"
              class="btn-tool-action"
              :disabled="trackHistory.length === 0"
              @click="undoTrackEdit"
            >
              ↩ 復原（{{ trackHistory.length }}）
            </button>
          </div>
        </div>

        <p v-if="isEditingTrack" class="track-edit-note">
          <template v-if="editTool === 'trim'">
            💡 修剪GPX：
            {{
              trimIndices.length === 0
                ? "依序點擊地圖上要剪除的「起點」與「終點」。重疊或來回打結處因時間交錯可能留有殘線，建議放大地圖分次修剪。"
                : `已選取起點（第 ${trimIndices[0] + 1} 點），請再點擊地圖上的「終點」。`
            }}
          </template>
          <template v-else-if="editTool === 'extend-end'">
            💡
            從終點延長：點擊地圖任意位置即可從紅點持續延伸路線；新點會暫時沿用終點海拔，點錯可隨時按「復原」。
          </template>
          <template v-else>
            💡
            從起點延長：點擊地圖任意位置即可從綠點往前延伸路線；新點會暫時沿用起點海拔，點錯可隨時按「復原」。
          </template>
        </p>
      </section>

      <!-- 2. 平面等高線路線圖 -->
      <RouteMap
        :points="gpxData.points"
        :waypoints="gpxData.waypoints"
        :annotations="annotations"
        :focused-point-index="focusedPointIndex"
        :is-editing-track="isEditingTrack"
        :edit-tool="editTool"
        :trim-range="trimIndices"
        @select-point="handleSelectPoint"
        @select-trim-point="handleSelectTrimPoint"
        @extend-track="handleExtendTrack"
        @view-annotation="openAnnotationDetail"
        @view-waypoint="openWaypointDetail"
        @delete-annotation="removeAnnotation"
      />

      <!-- 3. 高度落差剖面圖 -->
      <ElevationChart
        :points="gpxData.points"
        :waypoints="gpxData.waypoints"
        :annotations="annotations"
        :focused-point-index="focusedPointIndex"
        @select-point="handleSelectPoint"
        @view-annotation="openAnnotationDetail"
        @view-waypoint="openWaypointDetail"
      />
    </template>

    <!-- 點擊後跳出的「新增文字與多張照片資訊」彈窗 -->
    <div
      v-if="isModalOpen && selectedPoint"
      class="modal-backdrop"
      @click.self="isModalOpen = false"
    >
      <div class="modal-card">
        <div class="modal-header">
          <h3>新增點位資訊</h3>
          <button class="btn-close" @click="isModalOpen = false">✕</button>
        </div>

        <div class="coord-panel">
          <div class="coord-row">
            <span class="coord-label">WGS84 經緯度</span>
            <code class="coord-value">
              {{ selectedPoint.lat.toFixed(6) }},
              {{ selectedPoint.lon.toFixed(6) }}
            </code>
          </div>
          <div v-if="selectedTwd97" class="coord-row">
            <span class="coord-label">TWD97 二度分帶</span>
            <code class="coord-value">
              X: {{ selectedTwd97.x }} , Y: {{ selectedTwd97.y }}
            </code>
          </div>
          <div class="coord-sub-row">
            <span
              >參考里程：<strong
                >{{ selectedPoint.distanceKm }} km</strong
              ></span
            >
            <span
              >參考海拔：<strong>{{ selectedPoint.ele }} m</strong></span
            >
          </div>
        </div>

        <div class="form-group">
          <label>點位名稱（選填）</label>
          <input
            v-model="noteName"
            type="text"
            class="text-input"
            placeholder="例如：第一垂降點、拉繩橫渡處、水源營地..."
          />
        </div>

        <div class="form-group">
          <label>文字紀錄（地形描述、繩長需求、撤退路線等）</label>
          <textarea
            v-model="noteText"
            rows="3"
            placeholder="例如：15米瀑布垂降，左岸有樹幹可做自然固定點..."
          ></textarea>
        </div>

        <div class="form-group">
          <div class="upload-label-row">
            <label>現場照片（選填，可上傳多張）</label>
            <span v-if="noteImages.length > 0" class="photo-count-badge">
              已選 {{ noteImages.length }} 張
            </span>
          </div>

          <label
            :class="['photo-dropzone', { dragging: isPhotoDragging }]"
            @dragover.prevent="isPhotoDragging = true"
            @dragleave.prevent="isPhotoDragging = false"
            @drop.prevent="handlePhotoDrop"
          >
            <input
              key="modal-photo-input"
              type="file"
              accept="image/*,.heic,.heif"
              multiple
              hidden
              @change="handleNoteImagesChange"
            />
            <svg
              class="upload-svg-icon"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              stroke-width="1.8"
              stroke-linecap="round"
              stroke-linejoin="round"
            >
              <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
              <polyline points="17 8 12 3 7 8" />
              <line x1="12" y1="3" x2="12" y2="15" />
            </svg>
            <span class="photo-dropzone-title"
              >點擊選擇照片，或將多張圖片拖曳至此</span
            >
            <span class="photo-dropzone-sub">
              支援 JPG、PNG、WEBP、iPhone HEIC，可分次持續加入
            </span>
          </label>

          <div v-if="noteImages.length > 0" class="thumb-grid">
            <div
              v-for="(imgUrl, idx) in noteImages"
              :key="idx"
              class="thumb-item"
            >
              <img
                :src="imgUrl"
                :alt="`預覽照片 ${idx + 1}`"
                @click="openLightbox(noteImages, idx)"
              />
              <button
                type="button"
                class="thumb-remove-btn"
                title="移除此照片"
                @click.stop="removeDraftImage(idx)"
              >
                ✕
              </button>
            </div>
          </div>
        </div>

        <div class="modal-footer">
          <button class="btn-secondary" @click="isModalOpen = false">
            取消
          </button>
          <button class="btn-primary" @click="saveAnnotation">儲存資訊</button>
        </div>
      </div>
    </div>

    <!-- 點擊既有航點或標註後跳出的「點位詳情 / 編輯 / 刪除」彈窗 -->
    <div
      v-if="viewingItem"
      class="modal-backdrop"
      @click.self="closeAnnotationDetail"
    >
      <div class="modal-card detail-modal-card">
        <div class="modal-header">
          <div class="modal-title-group">
            <span
              :class="[
                'type-badge',
                viewingTarget.type === 'waypoint' ? 'waypoint' : 'annotation'
              ]"
            >
              {{
                viewingTarget.type === "waypoint" ? "GPX 原始航點" : "自訂標註"
              }}
            </span>
            <h3>{{ isEditing ? "編輯點位資訊" : "點位資訊詳情" }}</h3>
          </div>
          <button class="btn-close" @click="closeAnnotationDetail">✕</button>
        </div>

        <div class="coord-panel">
          <div class="coord-row">
            <span class="coord-label">WGS84 經緯度</span>
            <code class="coord-value">
              {{ viewingItem.lat.toFixed(6) }}, {{ viewingItem.lon.toFixed(6) }}
            </code>
          </div>
          <div v-if="viewingTwd97" class="coord-row">
            <span class="coord-label">TWD97 二度分帶</span>
            <code class="coord-value">
              X: {{ viewingTwd97.x }} , Y: {{ viewingTwd97.y }}
            </code>
          </div>
          <div v-if="viewingItem.takenAt" class="coord-row">
            <span class="coord-label">時間資訊</span>
            <code class="coord-value">{{ viewingItem.takenAt }}</code>
          </div>
          <div class="coord-sub-row">
            <span
              >參考里程：<strong>{{ viewingItem.distanceKm }} km</strong></span
            >
            <span
              >參考海拔：<strong>{{ viewingItem.ele }} m</strong></span
            >
          </div>
        </div>

        <!-- 檢視模式 -->
        <template v-if="!isEditing">
          <div v-if="viewingItem.name" class="detail-point-name">
            {{ viewingItem.name }}
          </div>

          <p v-if="viewingItem.text" class="detail-note-text">
            {{ viewingItem.text }}
          </p>
          <p
            v-else-if="!viewingItem.images || viewingItem.images.length === 0"
            class="detail-empty-tip"
          >
            此點位尚無文字說明或照片，點擊下方「編輯資訊／照片」即可補充。
          </p>

          <div
            v-if="viewingItem.images && viewingItem.images.length > 0"
            class="detail-gallery-block"
          >
            <div class="gallery-header">
              <span>現場照片（共 {{ viewingItem.images.length }} 張）</span>
              <span class="gallery-tip">點擊照片可放大檢視</span>
            </div>
            <div
              :class="[
                'detail-gallery-grid',
                { single: viewingItem.images.length === 1 }
              ]"
            >
              <div
                v-for="(imgUrl, idx) in viewingItem.images"
                :key="idx"
                class="detail-gallery-item"
                @click="openLightbox(viewingItem.images, idx)"
              >
                <img :src="imgUrl" :alt="`點位現場照片 ${idx + 1}`" />
              </div>
            </div>
          </div>

          <div class="modal-footer delete-footer">
            <template v-if="!isConfirmingDelete">
              <button
                class="btn-danger-outline"
                @click="isConfirmingDelete = true"
              >
                刪除點位
              </button>
              <button class="btn-edit-outline" @click="startEditing">
                ✏️ 編輯資訊 / 照片
              </button>
              <button class="btn-secondary" @click="closeAnnotationDetail">
                關閉
              </button>
            </template>
            <template v-else>
              <span class="confirm-warn">確定要刪除此點位嗎？</span>
              <button class="btn-secondary" @click="isConfirmingDelete = false">
                取消
              </button>
              <button class="btn-danger" @click="removeViewingPoint">
                確認刪除
              </button>
            </template>
          </div>
        </template>

        <!-- 編輯模式 -->
        <template v-else>
          <div class="form-group">
            <label>點位名稱</label>
            <input
              v-model="editName"
              type="text"
              class="text-input"
              placeholder="輸入航點或標註名稱..."
            />
          </div>

          <div class="form-group">
            <label>文字紀錄（地形描述、繩長需求、撤退路線等）</label>
            <textarea
              v-model="editText"
              rows="3"
              placeholder="輸入詳細地形說明或注意事項..."
            ></textarea>
          </div>

          <div class="form-group">
            <div class="upload-label-row">
              <label>現場照片（可新增或移除）</label>
              <span v-if="editImages.length > 0" class="photo-count-badge">
                共 {{ editImages.length }} 張
              </span>
            </div>

            <label
              :class="['photo-dropzone', { dragging: isEditPhotoDragging }]"
              @dragover.prevent="isEditPhotoDragging = true"
              @dragleave.prevent="isEditPhotoDragging = false"
              @drop.prevent="handleEditPhotoDrop"
            >
              <input
                key="edit-modal-photo-input"
                type="file"
                accept="image/*,.heic,.heif"
                multiple
                hidden
                :disabled="isProcessing"
                @change="handleEditImagesChange"
              />
              <span class="photo-dropzone-title">
                {{
                  isProcessing
                    ? "⏳ 正在處理與轉換照片..."
                    : "點擊新增照片，或將圖片拖曳至此"
                }}
              </span>
              <span class="photo-dropzone-sub">
                支援 JPG、PNG、WEBP、iPhone HEIC，可分次補加
              </span>
            </label>

            <div v-if="editImages.length > 0" class="thumb-grid">
              <div
                v-for="(imgUrl, idx) in editImages"
                :key="idx"
                class="thumb-item"
              >
                <img
                  :src="imgUrl"
                  :alt="`編輯照片 ${idx + 1}`"
                  @click="openLightbox(editImages, idx)"
                />
                <button
                  type="button"
                  class="thumb-remove-btn"
                  title="移除此照片"
                  @click.stop="removeEditImage(idx)"
                >
                  ✕
                </button>
              </div>
            </div>
          </div>

          <div class="modal-footer">
            <button
              class="btn-secondary"
              :disabled="isProcessing"
              @click="cancelEditing"
            >
              取消編輯
            </button>
            <button
              class="btn-primary"
              :disabled="isProcessing"
              @click="saveEdit"
            >
              儲存變更
            </button>
          </div>
        </template>
      </div>
    </div>

    <!-- 全螢幕照片放大檢視燈箱 -->
    <div
      v-if="lightboxImages.length > 0"
      class="lightbox-backdrop"
      @click.self="closeLightbox"
    >
      <button
        type="button"
        class="lightbox-close"
        title="關閉預覽"
        @click="closeLightbox"
      >
        ✕
      </button>

      <button
        v-if="lightboxImages.length > 1"
        type="button"
        class="lightbox-nav prev"
        title="上一張"
        @click.stop="prevLightboxImage"
      >
        ‹
      </button>

      <div class="lightbox-content">
        <img
          :src="lightboxImages[lightboxIndex]"
          alt="照片放大檢視"
          class="lightbox-img"
        />
        <div class="lightbox-counter">
          {{ lightboxIndex + 1 }} / {{ lightboxImages.length }}
        </div>
      </div>

      <button
        v-if="lightboxImages.length > 1"
        type="button"
        class="lightbox-nav next"
        title="下一張"
        @click.stop="nextLightboxImage"
      >
        ›
      </button>
    </div>
  </div>
</template>

<style scoped>
.page-container {
  max-width: 1120px;
  margin: 0 auto;
  padding: 24px;
  display: flex;
  flex-direction: column;
  gap: 20px;
}

.page-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 16px;
}

.page-title {
  font-size: 1.4rem;
  font-weight: 700;
  color: #0f172a;
}

.page-desc {
  font-size: 0.9rem;
  color: #64748b;
  margin-top: 4px;
}

/* 右側固定垂直置中功能列 */
.floating-toolbar {
  position: fixed;
  right: 20px;
  top: 50%;
  transform: translateY(-50%);
  z-index: 1100;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
  padding: 10px 8px;
  background-color: rgba(255, 255, 255, 0.94);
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
  border: none;
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  transition: all 0.18s ease;
  box-sizing: border-box;
}

.toolbar-icon {
  width: 20px;
  height: 20px;
}

.mobile-label {
  display: none;
}

.toolbar-upload {
  background-color: #0284c7;
  color: #ffffff;
}

.toolbar-upload:hover {
  background-color: #0369a1;
  transform: scale(1.06);
}

.toolbar-photo {
  background-color: #ea580c;
  color: #ffffff;
}

.toolbar-photo:hover:not(.disabled) {
  background-color: #c2410c;
  transform: scale(1.06);
}

.toolbar-gpx {
  background-color: #ffffff;
  color: #047857;
  border: 1.5px solid #10b981;
}

.toolbar-gpx:hover:not(:disabled) {
  background-color: #ecfdf5;
  transform: scale(1.06);
}

.toolbar-zip {
  background-color: #059669;
  color: #ffffff;
}

.toolbar-zip:hover:not(:disabled) {
  background-color: #047857;
  transform: scale(1.06);
}

.toolbar-btn:disabled,
.toolbar-btn.disabled {
  opacity: 0.55;
  cursor: not-allowed;
}

/* 滑鼠移入時往左側彈出的文字標籤 */
.toolbar-tooltip {
  position: absolute;
  right: calc(100% + 14px);
  top: 50%;
  transform: translateY(-50%) translateX(6px);
  background-color: #0f172a;
  color: #ffffff;
  font-size: 0.82rem;
  font-weight: 600;
  padding: 6px 12px;
  border-radius: 8px;
  white-space: nowrap;
  pointer-events: none;
  opacity: 0;
  visibility: hidden;
  box-shadow: 0 4px 12px rgba(15, 23, 42, 0.2);
  transition:
    opacity 0.16s ease,
    transform 0.16s ease,
    visibility 0.16s ease;
}

.toolbar-tooltip::after {
  content: "";
  position: absolute;
  left: 100%;
  top: 50%;
  transform: translateY(-50%);
  border: 6px solid transparent;
  border-left-color: #0f172a;
}

.toolbar-btn:hover .toolbar-tooltip {
  opacity: 1;
  visibility: visible;
  transform: translateY(-50%) translateX(0);
}

.btn-primary {
  background-color: #0284c7;
  color: #ffffff;
  border: none;
  padding: 9px 16px;
  border-radius: 8px;
  font-size: 0.9rem;
  font-weight: 600;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  transition: background-color 0.15s;
}

.btn-primary:hover:not(:disabled) {
  background-color: #0369a1;
}

.btn-primary:disabled,
.btn-secondary:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.btn-secondary {
  background-color: #ffffff;
  color: #334155;
  border: 1px solid #cbd5e1;
  padding: 9px 16px;
  border-radius: 8px;
  font-size: 0.9rem;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.15s;
}

.btn-secondary:hover:not(:disabled) {
  background-color: #f1f5f9;
  border-color: #94a3b8;
}

.error-banner {
  background-color: #fef2f2;
  border: 1px solid #fecaca;
  color: #b91c1c;
  padding: 12px 16px;
  border-radius: 8px;
  font-size: 0.9rem;
}

.progress-banner {
  background-color: #f0f9ff;
  border: 1px solid #bae6fd;
  color: #0369a1;
  padding: 12px 16px;
  border-radius: 8px;
  font-size: 0.9rem;
  font-weight: 500;
}

.info-banner {
  background-color: #ecfdf5;
  border: 1px solid #a7f3d0;
  color: #065f46;
  padding: 12px 16px;
  border-radius: 8px;
  font-size: 0.9rem;
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
}

.banner-close {
  background: none;
  border: none;
  color: #065f46;
  font-size: 1rem;
  cursor: pointer;
  padding: 2px 6px;
}

.dropzone {
  background-color: #ffffff;
  border: 2px dashed #cbd5e1;
  border-radius: 14px;
  padding: 64px 24px;
  text-align: center;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
  transition: all 0.2s;
}

.dropzone.dragging {
  border-color: #0284c7;
  background-color: #f0f9ff;
}

.dropzone-icon {
  font-size: 2.5rem;
}

.dropzone h3 {
  font-size: 1.15rem;
  color: #0f172a;
}

.dropzone p {
  font-size: 0.9rem;
  color: #64748b;
}

.dropzone-btns {
  margin-top: 12px;
  display: flex;
  gap: 12px;
}

/* 路線摘要卡片 */
.route-summary-card {
  background-color: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  padding: 20px;
  box-shadow: 0 1px 3px rgba(15, 23, 42, 0.04);
}

.route-title-row {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 16px;
}

.route-badge {
  background-color: #e0f2fe;
  color: #0369a1;
  font-size: 0.75rem;
  font-weight: 700;
  padding: 3px 8px;
  border-radius: 6px;
}

.route-name {
  font-size: 1.15rem;
  font-weight: 700;
  color: #0f172a;
}

.stats-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  gap: 14px;
}

.stat-item {
  background-color: #f8fafc;
  border: 1px solid #f1f5f9;
  border-radius: 8px;
  padding: 12px 14px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.stat-label {
  font-size: 0.8rem;
  color: #64748b;
}

.stat-value {
  font-size: 1.25rem;
  font-weight: 700;
  color: #0f172a;
}

.stat-value small {
  font-size: 0.8rem;
  font-weight: 500;
  color: #64748b;
}

.stat-value.ascent {
  color: #059669;
}

.stat-value.descent {
  color: #ea580c;
}

/* 彈窗樣式 */
.modal-backdrop {
  position: fixed;
  inset: 0;
  background-color: rgba(15, 23, 42, 0.45);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 16px;
  z-index: 1500;
}

.modal-card {
  background-color: #ffffff;
  width: 100%;
  max-width: 520px;
  max-height: 90vh;
  overflow-y: auto;
  border-radius: 14px;
  padding: 22px;
  box-shadow: 0 20px 25px -5px rgba(15, 23, 42, 0.15);
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.detail-modal-card {
  max-width: 560px;
}

.modal-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.modal-title-group {
  display: flex;
  align-items: center;
  gap: 8px;
}

.type-badge {
  font-size: 0.72rem;
  font-weight: 700;
  padding: 2px 8px;
  border-radius: 999px;
  white-space: nowrap;
}

.type-badge.waypoint {
  background-color: #dbeafe;
  color: #1d4ed8;
}

.type-badge.annotation {
  background-color: #ffedd5;
  color: #c2410c;
}

.modal-header h3 {
  font-size: 1.1rem;
  color: #0f172a;
}

.btn-close {
  background: none;
  border: none;
  font-size: 1.1rem;
  color: #64748b;
  cursor: pointer;
}

/* 雙座標顯示面板 */
.coord-panel {
  background-color: #f0f9ff;
  border: 1px solid #bae6fd;
  border-radius: 10px;
  padding: 12px 14px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.coord-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
}

.coord-label {
  font-size: 0.82rem;
  font-weight: 600;
  color: #0369a1;
}

.coord-value {
  font-size: 0.88rem;
  font-weight: 700;
  color: #0f172a;
  background-color: #ffffff;
  padding: 3px 8px;
  border-radius: 6px;
  border: 1px solid #e0f2fe;
}

.coord-sub-row {
  display: flex;
  gap: 16px;
  padding-top: 6px;
  border-top: 1px dashed #bae6fd;
  font-size: 0.82rem;
  color: #0369a1;
}

.form-group {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.form-group label {
  font-size: 0.85rem;
  font-weight: 600;
  color: #334155;
}

.text-input {
  width: 100%;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  padding: 9px 10px;
  font-size: 0.9rem;
  font-family: inherit;
  color: #0f172a;
  box-sizing: border-box;
}

.text-input:focus {
  outline: none;
  border-color: #0284c7;
}

textarea {
  width: 100%;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  padding: 10px;
  font-size: 0.9rem;
  font-family: inherit;
  resize: vertical;
  box-sizing: border-box;
}

textarea:focus {
  outline: none;
  border-color: #0284c7;
}

/* 美化版多圖拖曳上傳區 */
.upload-label-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.photo-count-badge {
  background-color: #e0f2fe;
  color: #0369a1;
  font-size: 0.78rem;
  font-weight: 700;
  padding: 2px 9px;
  border-radius: 999px;
}

.photo-dropzone {
  border: 1.8px dashed #cbd5e1;
  border-radius: 10px;
  background-color: #f8fafc;
  padding: 18px 16px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 4px;
  cursor: pointer;
  transition: all 0.18s ease;
  text-align: center;
}

.photo-dropzone:hover,
.photo-dropzone.dragging {
  border-color: #0284c7;
  background-color: #f0f9ff;
}

.upload-svg-icon {
  width: 26px;
  height: 26px;
  color: #0284c7;
  margin-bottom: 4px;
}

.photo-dropzone-title {
  font-size: 0.88rem;
  font-weight: 600;
  color: #0f172a;
}

.photo-dropzone-sub {
  font-size: 0.78rem;
  color: #64748b;
}

/* 新增與編輯彈窗的多圖縮圖格線 */
.thumb-grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 10px;
  margin-top: 6px;
}

.thumb-item {
  position: relative;
  aspect-ratio: 4 / 3;
  border-radius: 8px;
  overflow: hidden;
  border: 1px solid #e2e8f0;
  background-color: #f1f5f9;
}

.thumb-item img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
  cursor: zoom-in;
}

.thumb-remove-btn {
  position: absolute;
  top: 5px;
  right: 5px;
  width: 22px;
  height: 22px;
  border-radius: 50%;
  border: none;
  background-color: rgba(15, 23, 42, 0.72);
  color: #ffffff;
  font-size: 11px;
  cursor: pointer;
  display: flex;
  align-items: center;
  justify-content: center;
  transition: background-color 0.15s;
}

.thumb-remove-btn:hover {
  background-color: #dc2626;
}

/* 詳情彈窗文字與多圖畫廊 */
.detail-point-name {
  font-size: 1.05rem;
  font-weight: 700;
  color: #0f172a;
}

.detail-note-text {
  font-size: 0.94rem;
  color: #1e293b;
  line-height: 1.6;
  white-space: pre-wrap;
  background-color: #f8fafc;
  padding: 12px 14px;
  border-radius: 8px;
  border: 1px solid #e2e8f0;
}

.detail-empty-tip {
  font-size: 0.85rem;
  color: #94a3b8;
  background-color: #f8fafc;
  padding: 12px 14px;
  border-radius: 8px;
  border: 1px dashed #cbd5e1;
}

.detail-gallery-block {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.gallery-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  font-size: 0.84rem;
  font-weight: 600;
  color: #334155;
}

.gallery-tip {
  font-size: 0.78rem;
  font-weight: 400;
  color: #64748b;
}

.detail-gallery-grid {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 10px;
}

.detail-gallery-grid.single {
  grid-template-columns: 1fr;
}

.detail-gallery-item {
  border-radius: 10px;
  overflow: hidden;
  border: 1px solid #e2e8f0;
  cursor: zoom-in;
  background-color: #f1f5f9;
  aspect-ratio: 4 / 3;
}

.detail-gallery-grid.single .detail-gallery-item {
  aspect-ratio: auto;
  max-height: 280px;
}

.detail-gallery-item img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
  transition: transform 0.2s ease;
}

.detail-gallery-item:hover img {
  transform: scale(1.03);
}

.modal-footer {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  margin-top: 4px;
  flex-wrap: wrap;
}

.delete-footer {
  align-items: center;
}

.confirm-warn {
  margin-right: auto;
  font-size: 0.85rem;
  font-weight: 600;
  color: #dc2626;
}

.btn-danger-outline {
  margin-right: auto;
  background-color: #fef2f2;
  color: #dc2626;
  border: 1px solid #fecaca;
  padding: 8px 14px;
  border-radius: 8px;
  font-size: 0.88rem;
  font-weight: 600;
  cursor: pointer;
}

.btn-danger-outline:hover {
  background-color: #fee2e2;
}

.btn-edit-outline {
  background-color: #f0f9ff;
  color: #0369a1;
  border: 1px solid #bae6fd;
  padding: 8px 14px;
  border-radius: 8px;
  font-size: 0.88rem;
  font-weight: 600;
  cursor: pointer;
}

.btn-edit-outline:hover {
  background-color: #e0f2fe;
}

.btn-danger {
  background-color: #dc2626;
  color: #ffffff;
  border: none;
  padding: 9px 16px;
  border-radius: 8px;
  font-size: 0.88rem;
  font-weight: 600;
  cursor: pointer;
}

.btn-danger:hover {
  background-color: #b91c1c;
}

/* 全螢幕照片燈箱 */
.lightbox-backdrop {
  position: fixed;
  inset: 0;
  background-color: rgba(15, 23, 42, 0.88);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 2000;
  padding: 24px;
}

.lightbox-content {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 12px;
  max-width: 88vw;
}

.lightbox-img {
  max-width: 88vw;
  max-height: 82vh;
  object-fit: contain;
  border-radius: 8px;
  box-shadow: 0 20px 40px rgba(0, 0, 0, 0.45);
}

.lightbox-counter {
  color: #e2e8f0;
  font-size: 0.88rem;
  font-weight: 600;
  background-color: rgba(15, 23, 42, 0.65);
  padding: 4px 12px;
  border-radius: 999px;
}

.lightbox-close {
  position: fixed;
  top: 20px;
  right: 24px;
  width: 40px;
  height: 40px;
  border-radius: 50%;
  border: none;
  background-color: rgba(255, 255, 255, 0.16);
  color: #ffffff;
  font-size: 1.2rem;
  cursor: pointer;
}

.lightbox-close:hover {
  background-color: rgba(255, 255, 255, 0.28);
}

.lightbox-nav {
  position: fixed;
  top: 50%;
  transform: translateY(-50%);
  width: 44px;
  height: 44px;
  border-radius: 50%;
  border: none;
  background-color: rgba(255, 255, 255, 0.16);
  color: #ffffff;
  font-size: 1.8rem;
  line-height: 1;
  cursor: pointer;
  display: flex;
  align-items: center;
  justify-content: center;
}

.lightbox-nav:hover {
  background-color: rgba(255, 255, 255, 0.3);
}

.lightbox-nav.prev {
  left: 20px;
}

.lightbox-nav.next {
  right: 20px;
}

/* 中等螢幕（筆電／平板橫向）右側留空間，避免右側功能列擋到地圖圖層按鈕 */
@media (max-width: 1320px) and (min-width: 769px) {
  .page-container {
    padding-right: 84px;
  }
}

/* 手機版響應式：功能列改到底部橫排、縮減左右留白放大主畫面 */
@media (max-width: 768px) {
  .page-container {
    padding: 12px 8px 84px 8px;
    gap: 12px;
  }

  .page-title {
    font-size: 1.15rem;
  }

  .page-desc {
    font-size: 0.8rem;
  }

  .route-summary-card {
    padding: 12px;
  }

  .route-title-row {
    margin-bottom: 10px;
  }

  .route-name {
    font-size: 1rem;
  }

  .stats-grid {
    grid-template-columns: repeat(3, 1fr);
    gap: 8px;
  }

  .stat-item {
    padding: 8px;
  }

  .stat-label {
    font-size: 0.72rem;
  }

  .stat-value {
    font-size: 0.98rem;
  }

  .floating-toolbar {
    top: auto;
    right: 10px;
    left: 10px;
    bottom: 10px;
    transform: none;
    flex-direction: row;
    justify-content: center;
    gap: 8px;
    padding: 8px 10px;
    padding-bottom: max(8px, env(safe-area-inset-bottom));
    border-radius: 16px;
  }

  .toolbar-divider {
    width: 1px;
    height: 24px;
    margin: 0 2px;
  }

  .toolbar-btn {
    flex: 1;
    max-width: 110px;
    width: auto;
    height: 40px;
    padding: 0 8px;
    gap: 5px;
    border-radius: 10px;
  }

  .toolbar-icon {
    width: 17px;
    height: 17px;
    flex-shrink: 0;
  }

  .mobile-label {
    display: inline;
    font-size: 0.78rem;
    font-weight: 600;
    white-space: nowrap;
  }

  .toolbar-tooltip {
    display: none;
  }

  .modal-card {
    padding: 16px;
    max-height: 88vh;
  }

  .coord-row {
    flex-direction: column;
    align-items: flex-start;
    gap: 4px;
  }

  .thumb-grid {
    grid-template-columns: repeat(2, 1fr);
  }
}

.track-edit-bar {
  background-color: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  padding: 12px 16px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.track-edit-top {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}

.track-edit-note {
  margin: 0;
  font-size: 0.78rem;
  color: #64748b;
  background-color: #f8fafc;
  border-left: 3px solid #cbd5e1;
  padding: 6px 10px;
  border-radius: 4px;
  line-height: 1.5;
}

.track-edit-left {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}

.track-edit-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.btn-edit-mode {
  background-color: #f8fafc;
  color: #0f172a;
  border: 1px solid #cbd5e1;
  padding: 7px 14px;
  border-radius: 8px;
  font-size: 0.86rem;
  font-weight: 600;
  cursor: pointer;
}

.btn-edit-mode:hover {
  background-color: #f1f5f9;
}

.btn-edit-mode.active {
  background-color: #0284c7;
  color: #ffffff;
  border-color: #0284c7;
}

.btn-tool-action {
  background-color: #ffffff;
  color: #334155;
  border: 1px solid #cbd5e1;
  padding: 7px 12px;
  border-radius: 8px;
  font-size: 0.84rem;
  font-weight: 600;
  cursor: pointer;
}

.btn-tool-action:hover:not(:disabled) {
  background-color: #f1f5f9;
}

.btn-tool-action:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.track-edit-hint {
  font-size: 0.82rem;
  color: #64748b;
}

.track-edit-hint.editing {
  color: #ea580c;
  font-weight: 600;
}

.edit-tool-tabs {
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}

.btn-sub-tool {
  background-color: #f8fafc;
  color: #334155;
  border: 1px solid #cbd5e1;
  padding: 6px 11px;
  border-radius: 8px;
  font-size: 0.82rem;
  font-weight: 600;
  cursor: pointer;
}

.btn-sub-tool:hover {
  background-color: #f1f5f9;
}

.btn-sub-tool.active {
  background-color: #fff7ed;
  color: #c2410c;
  border-color: #fdba74;
}
</style>
