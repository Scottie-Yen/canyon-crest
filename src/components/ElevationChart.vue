<script setup>
import { ref, computed, watch } from "vue";

const props = defineProps({
  points: {
    type: Array,
    required: true
  },
  waypoints: {
    type: Array,
    default: () => []
  },
  annotations: {
    type: Array,
    default: () => []
  },
  focusedPointIndex: {
    type: Number,
    default: null
  },
  trackName: {
    type: String,
    default: ""
  },
  trackColor: {
    type: String,
    default: "#0284c7"
  },
  trackStats: {
    type: String,
    default: ""
  }
});

const emit = defineEmits(["select-point", "view-annotation", "view-waypoint"]);

const chartUid = Math.random().toString(36).slice(2, 9);
const gradId = `eleGrad-${chartUid}`;
const clipId = `plotClip-${chartUid}`;
const strokeColor = computed(() => props.trackColor || "#0284c7");

const width = 920;
const height = 300;
const pad = { top: 40, right: 28, bottom: 38, left: 56 };
const plotW = width - pad.left - pad.right;
const plotH = height - pad.top - pad.bottom;

const hoverIndex = ref(null);

// 縮放與平移狀態（以整條路線總距離的 0 ~ 1 比例表示目前可視範圍）
const zoomStart = ref(0);
const zoomEnd = ref(1);
const isDragging = ref(false);
const dragStartClientX = ref(0);
const dragInitialStart = ref(0);
const dragInitialEnd = ref(1);
const hasDragged = ref(false);

// 當載入新的 GPX 檔案時，自動重置為 100% 全段視角
watch(
  () => props.points,
  () => {
    zoomStart.value = 0;
    zoomEnd.value = 1;
    hoverIndex.value = null;
  }
);

const isZoomed = computed(
  () => zoomStart.value > 0.001 || zoomEnd.value < 0.999
);

const zoomMultiplier = computed(() => {
  const span = Math.max(zoomEnd.value - zoomStart.value, 0.01);
  return (1 / span).toFixed(1);
});

const totalDistance = computed(() =>
  Math.max(props.points[props.points.length - 1]?.distanceKm || 0.1, 0.01)
);

// 計算目前縮放視窗內的距離與海拔上下限
const bounds = computed(() => {
  const totalDist = totalDistance.value;
  const minDist = zoomStart.value * totalDist;
  const maxDist = Math.max(zoomEnd.value * totalDist, minDist + 0.005);

  // 找出落在目前可視距離範圍內的點位（前後各多留 1 點確保斜率邊界完整）
  const pts = props.points || [];
  let startIdx = pts.findIndex((p) => p.distanceKm >= minDist);
  if (startIdx === -1) startIdx = 0;
  if (startIdx > 0) startIdx -= 1;

  let endIdx = pts.length - 1;
  for (let i = startIdx; i < pts.length; i++) {
    if (pts[i].distanceKm > maxDist) {
      endIdx = i;
      break;
    }
  }

  const visibleSlice = pts.slice(startIdx, endIdx + 1);
  const eles =
    visibleSlice.length > 0
      ? visibleSlice.map((p) => p.ele)
      : pts.map((p) => p.ele);

  if (eles.length === 0) {
    return { minEle: 0, maxEle: 100, minDist: 0, maxDist: 1 };
  }

  const rawMin = Math.min(...eles);
  const rawMax = Math.max(...eles);
  const span = Math.max(rawMax - rawMin, 15);
  const minEle = Math.floor(rawMin - span * 0.1);
  const maxEle = Math.ceil(rawMax + span * 0.16);

  return { minEle, maxEle, minDist, maxDist };
});

// 依據目前縮放範圍，將所有點位換算為 SVG 像素座標
const plottedPoints = computed(() => {
  const { minEle, maxEle, minDist, maxDist } = bounds.value;
  const distSpan = Math.max(maxDist - minDist, 0.001);

  return (props.points || []).map((pt) => {
    const x = pad.left + ((pt.distanceKm - minDist) / distSpan) * plotW;
    const y = pad.top + plotH - ((pt.ele - minEle) / (maxEle - minEle)) * plotH;
    return { ...pt, x, y };
  });
});

const polylinePoints = computed(() =>
  plottedPoints.value
    .map((p) => `${p.x.toFixed(1)},${p.y.toFixed(1)}`)
    .join(" ")
);

const areaPolygonPoints = computed(() => {
  if (plottedPoints.value.length === 0) return "";
  const first = plottedPoints.value[0];
  const last = plottedPoints.value[plottedPoints.value.length - 1];
  const baseLineY = pad.top + plotH;
  return `${first.x.toFixed(1)},${baseLineY} ${polylinePoints.value} ${last.x.toFixed(1)},${baseLineY}`;
});

const yTicks = computed(() => {
  const { minEle, maxEle } = bounds.value;
  const steps = 4;
  const result = [];
  for (let i = 0; i <= steps; i++) {
    const val = minEle + ((maxEle - minEle) / steps) * i;
    const y = pad.top + plotH - (i / steps) * plotH;
    result.push({ label: `${Math.round(val)}m`, y });
  }
  return result;
});

const xTicks = computed(() => {
  const { minDist, maxDist } = bounds.value;
  const span = maxDist - minDist;
  const decimals = span < 1.5 ? 2 : 1;
  const steps = 5;
  const result = [];
  for (let i = 0; i <= steps; i++) {
    const val = minDist + (span / steps) * i;
    const x = pad.left + (i / steps) * plotW;
    result.push({ label: `${val.toFixed(decimals)}km`, x });
  }
  return result;
});

// 執行縮放計算（anchorRatio 為 0~1，代表游標在繪圖區內的相對水平位置）
function applyZoom(scaleFactor, anchorRatio = 0.5) {
  const currentSpan = zoomEnd.value - zoomStart.value;
  const minSpan = 0.02; // 最高支援放大 50 倍
  const newSpan = Math.min(Math.max(currentSpan * scaleFactor, minSpan), 1);

  const anchorRouteRatio = zoomStart.value + anchorRatio * currentSpan;
  let nextStart = anchorRouteRatio - anchorRatio * newSpan;
  let nextEnd = nextStart + newSpan;

  if (nextStart < 0) {
    nextStart = 0;
    nextEnd = newSpan;
  }
  if (nextEnd > 1) {
    nextEnd = 1;
    nextStart = Math.max(0, 1 - newSpan);
  }

  zoomStart.value = nextStart;
  zoomEnd.value = nextEnd;
}

function zoomIn() {
  applyZoom(0.7, 0.5);
}

function zoomOut() {
  applyZoom(1.4, 0.5);
}

function resetZoom() {
  zoomStart.value = 0;
  zoomEnd.value = 1;
}

// 滑鼠滾輪縮放（以游標所在位置為中心）
function handleWheel(event) {
  const svgEl = event.currentTarget.ownerSVGElement;
  const rect = svgEl.getBoundingClientRect();
  const scaleX = width / rect.width;
  const svgX = (event.clientX - rect.left) * scaleX;
  const ratio = Math.min(Math.max((svgX - pad.left) / plotW, 0), 1);

  const factor = event.deltaY < 0 ? 0.8 : 1.25;
  applyZoom(factor, ratio);
}

// 按下左鍵準備平移拖曳
function handleMouseDown(event) {
  if (event.button !== 0) return;
  isDragging.value = true;
  hasDragged.value = false;
  dragStartClientX.value = event.clientX;
  dragInitialStart.value = zoomStart.value;
  dragInitialEnd.value = zoomEnd.value;
}

function findNearestIndex(clientX, svgEl) {
  const rect = svgEl.getBoundingClientRect();
  const scaleX = width / rect.width;
  const svgX = (clientX - rect.left) * scaleX;

  let closestIdx = 0;
  let minDiff = Infinity;
  plottedPoints.value.forEach((pt, idx) => {
    // 優先比對落在可視範圍內的點位
    if (pt.x < pad.left - 30 || pt.x > pad.left + plotW + 30) return;
    const diff = Math.abs(pt.x - svgX);
    if (diff < minDiff) {
      minDiff = diff;
      closestIdx = idx;
    }
  });
  return closestIdx;
}

function handleMouseMove(event) {
  const svgEl = event.currentTarget.ownerSVGElement;

  // 若正在按住左鍵拖曳，則平移可視視窗
  if (isDragging.value) {
    const deltaPx = event.clientX - dragStartClientX.value;
    if (Math.abs(deltaPx) > 4) {
      hasDragged.value = true;
    }

    if (hasDragged.value && isZoomed.value) {
      const rect = svgEl.getBoundingClientRect();
      const plotScreenWidth = (plotW / width) * rect.width;
      const span = dragInitialEnd.value - dragInitialStart.value;
      const deltaRatio = (deltaPx / plotScreenWidth) * span;

      let nextStart = dragInitialStart.value - deltaRatio;
      let nextEnd = dragInitialEnd.value - deltaRatio;

      if (nextStart < 0) {
        nextStart = 0;
        nextEnd = span;
      }
      if (nextEnd > 1) {
        nextEnd = 1;
        nextStart = 1 - span;
      }

      zoomStart.value = nextStart;
      zoomEnd.value = nextEnd;
      return;
    }
  }

  hoverIndex.value = findNearestIndex(event.clientX, svgEl);
}

function handleMouseUp(event) {
  const wasDragging = hasDragged.value;
  isDragging.value = false;
  hasDragged.value = false;

  // 若剛才是在拖曳平移畫面，則不觸發點擊新增／檢視視窗
  if (wasDragging) return;

  const svgEl = event.currentTarget.ownerSVGElement;
  const idx = findNearestIndex(event.clientX, svgEl);

  const existingNote = (props.annotations || []).find(
    (note) => Math.abs(note.pointIndex - idx) <= 1
  );
  if (existingNote) {
    emit("view-annotation", existingNote);
    return;
  }

  const existingWpt = (props.waypoints || []).find(
    (wpt) => Math.abs(wpt.pointIndex - idx) <= 1
  );
  if (existingWpt) {
    emit("view-waypoint", existingWpt);
    return;
  }

  const targetPoint = plottedPoints.value[idx];
  if (targetPoint) {
    emit("select-point", targetPoint);
  }
}

function handleMouseLeave() {
  isDragging.value = false;
  hasDragged.value = false;
  hoverIndex.value = null;
}

const activeHoverPoint = computed(() =>
  hoverIndex.value !== null ? plottedPoints.value[hoverIndex.value] : null
);

const nearbyWaypoints = computed(() => {
  if (hoverIndex.value === null) return [];
  return (props.waypoints || []).filter(
    (wpt) => Math.abs(wpt.pointIndex - hoverIndex.value) <= 1
  );
});

function getTooltipBoxX(x, boxW = 260) {
  const half = boxW / 2;
  if (x - half < pad.left) return pad.left;
  if (x + half > width - pad.right) return width - pad.right - boxW;
  return x - half;
}
</script>

<template>
  <div class="chart-wrapper">
    <div class="chart-header">
      <div class="chart-title-block">
        <div class="chart-title-row">
          <h3 class="chart-title">海拔落差剖面圖</h3>
          <span v-if="trackName" class="chart-track-pill">
            <i class="chart-track-dot" :style="{ backgroundColor: strokeColor }"></i>
            <span class="chart-track-name">{{ trackName }}</span>
            <span v-if="trackStats" class="chart-track-stats">{{ trackStats }}</span>
          </span>
        </div>
        <p class="chart-sub">
          支援<strong>滾輪縮放、按住拖曳平移</strong>；點擊曲線上任意位置可新增文字與照片
        </p>
      </div>

      <div class="header-right">
        <!-- 縮放控制按鈕列 -->
        <div class="zoom-controls">
          <button type="button" class="zoom-btn" title="放大" @click="zoomIn">
            ＋
          </button>
          <span class="zoom-badge">{{ zoomMultiplier }}x</span>
          <button
            type="button"
            class="zoom-btn"
            title="縮小"
            :disabled="!isZoomed"
            @click="zoomOut"
          >
            －
          </button>
          <button
            v-if="isZoomed"
            type="button"
            class="zoom-reset-btn"
            title="恢復全段視角"
            @click="resetZoom"
          >
            重置
          </button>
        </div>

        <div v-if="activeHoverPoint" class="live-readout">
          <span
            >里程 <strong>{{ activeHoverPoint.distanceKm }} km</strong></span
          >
          <span
            >海拔 <strong>{{ activeHoverPoint.ele }} m</strong></span
          >
          <span>
            累積爬升 +{{ activeHoverPoint.cumAscent }}m / 下降 -{{
              activeHoverPoint.cumDescent
            }}m
          </span>
        </div>
      </div>
    </div>

    <div v-if="!points || points.length < 2" class="chart-empty-hint">
      在地圖上依序點擊至少 2 個點位，這裡就會即時繪製海拔落差剖面圖。
    </div>

    <div v-else class="svg-box">
      <svg :viewBox="`0 0 ${width} ${height}`" class="elevation-svg">
        <defs>
          <linearGradient :id="gradId" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" :stop-color="strokeColor" stop-opacity="0.28" />
            <stop offset="100%" :stop-color="strokeColor" stop-opacity="0.02" />
          </linearGradient>

          <!-- 裁切遮罩：確保放大後的曲線與標記不會超出左右座標軸邊界 -->
          <clipPath :id="clipId">
            <rect
              :x="pad.left"
              :y="0"
              :width="plotW"
              :height="pad.top + plotH"
            />
          </clipPath>
        </defs>

        <!-- 背景水平網格與海拔刻度 -->
        <g v-for="(tick, i) in yTicks" :key="'y-' + i">
          <line
            :x1="pad.left"
            :y1="tick.y"
            :x2="width - pad.right"
            :y2="tick.y"
            stroke="#e2e8f0"
            stroke-dasharray="4 4"
          />
          <text
            :x="pad.left - 8"
            :y="tick.y + 4"
            text-anchor="end"
            fill="#64748b"
            font-size="11"
          >
            {{ tick.label }}
          </text>
        </g>

        <!-- 垂直網格與距離刻度 -->
        <g v-for="(tick, i) in xTicks" :key="'x-' + i">
          <line
            :x1="tick.x"
            :y1="pad.top"
            :x2="tick.x"
            :y2="pad.top + plotH"
            stroke="#f1f5f9"
          />
          <text
            :x="tick.x"
            :y="pad.top + plotH + 20"
            text-anchor="middle"
            fill="#64748b"
            font-size="11"
          >
            {{ tick.label }}
          </text>
        </g>

        <!-- 受裁切遮罩保護的主圖層（放大時不溢出邊框） -->
        <g :clip-path="`url(#${clipId})`">
          <!-- 海拔面積填滿與主折線 -->
          <polygon :points="areaPolygonPoints" :fill="`url(#${gradId})`" />
          <polyline
            :points="polylinePoints"
            fill="none"
            :stroke="strokeColor"
            stroke-width="2.5"
            stroke-linejoin="round"
          />

          <!-- GPX 檔案內建的原始航點（藍色標記） -->
          <g v-for="wpt in waypoints || []" :key="wpt.id">
            <template v-if="plottedPoints[wpt.pointIndex]">
              <line
                :x1="plottedPoints[wpt.pointIndex].x"
                :y1="plottedPoints[wpt.pointIndex].y"
                :x2="plottedPoints[wpt.pointIndex].x"
                :y2="plottedPoints[wpt.pointIndex].y - 12"
                stroke="#2563eb"
                stroke-width="1.8"
              />
              <circle
                :cx="plottedPoints[wpt.pointIndex].x"
                :cy="plottedPoints[wpt.pointIndex].y"
                r="5"
                fill="#2563eb"
                stroke="#ffffff"
                stroke-width="2"
              />
            </template>
          </g>

          <!-- 使用者自訂的圖文標註點位（橘色編號標記） -->
          <g v-for="(note, idx) in annotations || []" :key="note.id">
            <template v-if="plottedPoints[note.pointIndex]">
              <line
                :x1="plottedPoints[note.pointIndex].x"
                :y1="plottedPoints[note.pointIndex].y"
                :x2="plottedPoints[note.pointIndex].x"
                :y2="plottedPoints[note.pointIndex].y - 18"
                stroke="#ea580c"
                stroke-width="2"
              />
              <circle
                :cx="plottedPoints[note.pointIndex].x"
                :cy="plottedPoints[note.pointIndex].y"
                r="5"
                fill="#ea580c"
                stroke="#ffffff"
                stroke-width="2"
              />
              <rect
                :x="
                  plottedPoints[note.pointIndex].x -
                  (note.images?.length ? 24 : 16)
                "
                :y="plottedPoints[note.pointIndex].y - 36"
                :width="note.images?.length ? 48 : 32"
                height="18"
                rx="4"
                fill="#ea580c"
              />
              <text
                :x="plottedPoints[note.pointIndex].x"
                :y="plottedPoints[note.pointIndex].y - 24"
                text-anchor="middle"
                fill="#ffffff"
                font-size="10"
                font-weight="700"
              >
                #{{ idx + 1 }}{{ note.images?.length ? " 📷" : "" }}
              </text>
            </template>
          </g>

          <!-- 點選聚焦時的強調光圈 -->
          <circle
            v-if="
              focusedPointIndex !== null && plottedPoints[focusedPointIndex]
            "
            :cx="plottedPoints[focusedPointIndex].x"
            :cy="plottedPoints[focusedPointIndex].y"
            r="9"
            fill="none"
            stroke="#ea580c"
            stroke-width="2.5"
          />

          <!-- 滑鼠懸停十字準星 -->
          <g v-if="activeHoverPoint">
            <line
              :x1="activeHoverPoint.x"
              :y1="pad.top"
              :x2="activeHoverPoint.x"
              :y2="pad.top + plotH"
              stroke="#0f172a"
              stroke-width="1"
              stroke-dasharray="3 3"
            />
            <circle
              :cx="activeHoverPoint.x"
              :cy="activeHoverPoint.y"
              r="5.5"
              :fill="strokeColor"
              stroke="#ffffff"
              stroke-width="2"
            />
          </g>
        </g>

        <!-- 航點名稱浮動氣泡（放在裁切遮罩外，避免文字被邊緣截斷） -->
        <g v-if="activeHoverPoint && nearbyWaypoints.length > 0">
          <rect
            :x="getTooltipBoxX(activeHoverPoint.x, 260)"
            :y="6"
            width="260"
            height="22"
            rx="6"
            fill="#1e40af"
          />
          <text
            :x="getTooltipBoxX(activeHoverPoint.x, 260) + 130"
            :y="21"
            text-anchor="middle"
            fill="#ffffff"
            font-size="11"
            font-weight="600"
          >
            📍 {{ nearbyWaypoints[0].name }}（{{ nearbyWaypoints[0].ele }}m）{{
              nearbyWaypoints[0].images?.length
                ? ` 📷${nearbyWaypoints[0].images.length}`
                : ""
            }}
          </text>
        </g>

        <!-- 透明互動感應層（支援滾輪縮放、按住拖曳平移與點擊） -->
        <rect
          :x="pad.left"
          :y="pad.top"
          :width="plotW"
          :height="plotH"
          fill="transparent"
          :style="{ cursor: isDragging && isZoomed ? 'grabbing' : 'crosshair' }"
          @wheel.prevent="handleWheel"
          @mousedown="handleMouseDown"
          @mousemove="handleMouseMove"
          @mouseup="handleMouseUp"
          @mouseleave="handleMouseLeave"
        />
      </svg>
    </div>

    <!-- 懸停點位詳細座標列 -->
    <div class="point-detail-bar">
      <template v-if="activeHoverPoint">
        <span v-if="nearbyWaypoints.length > 0" class="wpt-highlight">
          📍 航點：{{ nearbyWaypoints.map((w) => w.name).join(" / ") }}
        </span>
        <span>
          <strong>WGS84：</strong>{{ activeHoverPoint.lat.toFixed(6) }},
          {{ activeHoverPoint.lon.toFixed(6) }}
        </span>
        <span>
          <strong>與前點高差：</strong
          >{{ activeHoverPoint.eleDiffFromPrev > 0 ? "+" : ""
          }}{{ activeHoverPoint.eleDiffFromPrev }} m
        </span>
        <span class="click-tip">
          {{
            nearbyWaypoints.length > 0
              ? "點擊檢視／編輯此航點"
              : "點擊此位置新增文字／照片"
          }}
        </span>
      </template>
      <template v-else>
        <span class="muted">
          目前路線共包含 {{ waypoints?.length || 0 }} 個 GPX
          原始航點（藍點），使用滾輪可縮放檢視細節
        </span>
      </template>
    </div>
  </div>
</template>

<style scoped>
.chart-wrapper {
  background-color: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  padding: 20px;
  box-shadow: 0 1px 3px rgba(15, 23, 42, 0.04);
  user-select: none;
}

.chart-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  flex-wrap: wrap;
  gap: 12px;
  margin-bottom: 12px;
}

.chart-title-block {
  min-width: 0;
  flex: 1 1 320px;
}

.chart-title-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.chart-title {
  font-size: 1.05rem;
  font-weight: 700;
  color: #0f172a;
  margin: 0;
}

.chart-track-pill {
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  background-color: #f8fafc;
  border: 1px solid #cbd5e1;
  border-radius: 999px;
  padding: 2px 10px;
  font-size: 0.8rem;
  color: #0f172a;
  max-width: 100%;
}

.chart-track-dot {
  width: 9px;
  height: 9px;
  border-radius: 999px;
  flex-shrink: 0;
}

.chart-track-name {
  font-weight: 700;
  word-break: break-word;
}

.chart-track-stats {
  color: #64748b;
  font-weight: 500;
}

.chart-empty-hint {
  padding: 28px 16px;
  text-align: center;
  font-size: 0.88rem;
  color: #64748b;
  background-color: #f8fafc;
  border: 1px dashed #cbd5e1;
  border-radius: 10px;
}

.chart-sub {
  font-size: 0.85rem;
  color: #64748b;
  margin-top: 2px;
}

.header-right {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}

.zoom-controls {
  display: inline-flex;
  align-items: center;
  background-color: #f8fafc;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  padding: 2px;
  gap: 2px;
}

.zoom-btn {
  background-color: #ffffff;
  border: 1px solid transparent;
  color: #334155;
  width: 28px;
  height: 26px;
  border-radius: 6px;
  font-size: 0.9rem;
  font-weight: 700;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}

.zoom-btn:hover:not(:disabled) {
  background-color: #e2e8f0;
}

.zoom-btn:disabled {
  color: #cbd5e1;
  cursor: not-allowed;
}

.zoom-badge {
  font-size: 0.78rem;
  font-weight: 600;
  color: #475569;
  padding: 0 6px;
  min-width: 38px;
  text-align: center;
}

.zoom-reset-btn {
  background-color: #0284c7;
  color: #ffffff;
  border: none;
  padding: 4px 10px;
  border-radius: 6px;
  font-size: 0.78rem;
  font-weight: 600;
  cursor: pointer;
  margin-left: 2px;
}

.zoom-reset-btn:hover {
  background-color: #0369a1;
}

.live-readout {
  display: flex;
  gap: 14px;
  background-color: #f0f9ff;
  border: 1px solid #bae6fd;
  color: #0369a1;
  padding: 6px 12px;
  border-radius: 8px;
  font-size: 0.85rem;
}

.svg-box {
  width: 100%;
  overflow: hidden;
}

.elevation-svg {
  width: 100%;
  height: auto;
  display: block;
}

.point-detail-bar {
  margin-top: 10px;
  padding-top: 10px;
  border-top: 1px solid #f1f5f9;
  display: flex;
  flex-wrap: wrap;
  gap: 16px;
  font-size: 0.85rem;
  color: #334155;
  min-height: 32px;
  align-items: center;
}

.wpt-highlight {
  background-color: #dbeafe;
  color: #1e40af;
  font-weight: 700;
  padding: 2px 10px;
  border-radius: 6px;
}

.point-detail-bar .muted {
  color: #94a3b8;
}

.click-tip {
  margin-left: auto;
  color: #ea580c;
  font-weight: 600;
}

@media (max-width: 768px) {
  .chart-wrapper {
    padding: 12px 10px;
  }

  .chart-sub {
    font-size: 0.78rem;
  }

  .svg-box {
    overflow-x: auto;
    -webkit-overflow-scrolling: touch;
  }

  .elevation-svg {
    min-width: 560px;
  }

  .live-readout {
    width: 100%;
    flex-wrap: wrap;
    gap: 8px;
    font-size: 0.78rem;
    padding: 6px 10px;
  }

  .point-detail-bar {
    gap: 8px;
    font-size: 0.78rem;
  }
}
</style>
