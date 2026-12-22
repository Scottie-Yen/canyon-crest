<script setup>
import { ref, reactive, computed, watch, onMounted, onBeforeUnmount, nextTick } from "vue";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import {
  haversineMeters,
  formatDurationMins,
  parseGpxForSegments,
  buildCleanedCumulativeTrack,
  normalizePreviewSegments
} from "../utils/segmentAnalyzer";
import { exportSegmentPlanToExcel } from "../utils/exportSegmentPlanExcel";
import { parseSmartCoords, latLonToTwd97 } from "../utils/coordParser";
import { sampleElevationOnly } from "../utils/catchmentTiles";
import RouteTagDropdown from "../components/RouteTagDropdown.vue";
import FeatureHelpModal from "../components/FeatureHelpModal.vue";
import { useAuth } from "../composables/useAuth";

const { isGuest } = useAuth();

// ----- 全域狀態與提示 -----
const isLoading = ref(false);
const errorMessage = ref("");
const toastMessage = ref("");
const toastTargetDayId = ref("");
let toastTimer = null;

function showToast(msg, duration = 3500, targetDayId = "") {
  toastMessage.value = msg;
  toastTargetDayId.value = targetDayId;
  if (toastTimer) clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    toastMessage.value = "";
    toastTargetDayId.value = "";
    toastTimer = null;
  }, duration);
}

function clearToast() {
  if (toastTimer) {
    clearTimeout(toastTimer);
    toastTimer = null;
  }
  toastMessage.value = "";
  toastTargetDayId.value = "";
}

function scrollToPlanDayCard(dayId) {
  const el = document.querySelector(`[data-plan-day-id="${dayId}"]`);
  if (el) {
    el.scrollIntoView({ behavior: "smooth", block: "start" });
  } else {
    planSectionRef.value?.scrollIntoView({ behavior: "smooth", block: "start" });
  }
  clearToast();
}

// ----- 軌跡庫資料 -----
const tracks = ref([]);
const mapRouteTagFilter = ref("");

const routeTagStats = computed(() => {
  const counts = new Map();
  for (const t of tracks.value) {
    const tag = (t.route_name || "").trim();
    if (!tag) continue;
    counts.set(tag, (counts.get(tag) || 0) + 1);
  }
  return Array.from(counts.entries())
    .map(([name, count]) => ({ name, count }))
    .sort((a, b) => b.count - a.count || a.name.localeCompare(b.name, "zh-Hant"));
});

const visibleMapTracks = computed(() => {
  if (!mapRouteTagFilter.value) return tracks.value;
  return tracks.value.filter(
    (t) => (t.route_name || "").trim() === mapRouteTagFilter.value
  );
});

// =====================================================================
// 主畫面：左地圖 / 右路段資訊（點地圖自動吸附 GPX 軌跡）
// =====================================================================
const pointA = ref(null); // { lat, lon }
const pointB = ref(null); // { lat, lon }
const jumpTrackId = ref("");
const focusedTrackId = ref("");
const isQuerying = ref(false);
const queryResult = ref(null);
const hoveredMatchTrackId = ref("");

// 自訂座標標記（輸入 WGS84 / TWD97 / 度分秒 在地圖插旗參考，輔助決定 A/B 走法）
const coordPinInput = ref("");
const coordPinLabel = ref("");
const coordPinError = ref("");
const customPins = ref([]); // [{ id, label, lat, lon, twd97, eleM }]

async function addCustomCoordPin() {
  coordPinError.value = "";
  const parsed = parseSmartCoords(coordPinInput.value);
  if (!parsed) {
    coordPinError.value =
      "無法辨識座標，請輸入台灣範圍內的 WGS84（如 24.3672, 121.4384）、TWD97（如 294435, 2695670）或度分秒";
    return;
  }

  const nextNum = customPins.value.length + 1;
  const label = coordPinLabel.value.trim() || `標記 ${nextNum}`;
  const pin = {
    id: `pin-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
    label,
    lat: parsed.lat,
    lon: parsed.lon,
    twd97: latLonToTwd97(parsed.lat, parsed.lon),
    eleM: null
  };

  customPins.value.push(pin);
  coordPinInput.value = "";
  coordPinLabel.value = "";
  renderCustomPinsLayer();

  if (mainMapInstance) {
    mainMapInstance.setView([pin.lat, pin.lon], Math.max(mainMapInstance.getZoom(), 14));
  }
  showToast(`已在地圖標記「${pin.label}」（${parsed.formatLabel}）`);

  const ele = await sampleElevationOnly(pin.lat, pin.lon);
  if (ele !== null) {
    const target = customPins.value.find((p) => p.id === pin.id);
    if (target) {
      target.eleM = ele;
      renderCustomPinsLayer();
    }
  }
}

function focusCustomPin(pin) {
  if (!mainMapInstance || !pin) return;
  mainMapInstance.setView([pin.lat, pin.lon], Math.max(mainMapInstance.getZoom(), 15));
}

function applyCustomPinAsPoint(pin, which) {
  if (!pin) return;
  const snapped = snapGeoToNearestTrack(pin.lat, pin.lon, 250);
  const coord = snapped
    ? { lat: snapped.lat, lon: snapped.lon }
    : { lat: Number(pin.lat.toFixed(6)), lon: Number(pin.lon.toFixed(6)) };

  if (which === "A") {
    pointA.value = coord;
    pointB.value = null;
    queryResult.value = null;
    hoveredMatchTrackId.value = "";
    if (pin.label && !/^標記 \d+$/.test(pin.label)) {
      draftFromName.value = pin.label;
    }
    renderQueryOverlay();
    focusCustomPin(pin);
    showToast(
      snapped
        ? `已將「${pin.label}」吸附至軌跡並設為起點 A`
        : `已將「${pin.label}」設為起點 A（附近 250m 無軌跡，請確認周邊路線）`
    );
  } else {
    if (!pointA.value) {
      showToast("請先決定起點 A，再將標記設為終點 B");
      return;
    }
    pointB.value = coord;
    if (pin.label && !/^標記 \d+$/.test(pin.label)) {
      draftToName.value = pin.label;
    }
    renderQueryOverlay();
    runPointQuery();
    focusCustomPin(pin);
  }
}

function removeCustomPin(pinId) {
  customPins.value = customPins.value.filter((p) => p.id !== pinId);
  renderCustomPinsLayer();
}

function clearAllCustomPins() {
  customPins.value = [];
  renderCustomPinsLayer();
}

// 即時 GPS 定位狀態（方便行進中確認自身位置與剩餘時間）
const myLocation = ref(null); // { lat, lon, accuracy }
const isLocating = ref(false);
const isWatchingLocation = ref(false);
let geoWatchId = null;
let hasCenteredOnMyLocation = false;
let pendingSetStartFromGps = false;

async function runPointQuery() {
  if (!pointA.value || !pointB.value) {
    queryResult.value = null;
    return;
  }
  isQuerying.value = true;
  errorMessage.value = "";
  try {
    const res = await fetch("/api/segments/query", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        from_lat: pointA.value.lat,
        from_lon: pointA.value.lon,
        to_lat: pointB.value.lat,
        to_lon: pointB.value.lon
      })
    });
    const data = await res.json();
    if (!res.ok || !data.ok) {
      throw new Error(data.error || "查詢路段預測資料失敗");
    }
    queryResult.value = data;
    hoveredMatchTrackId.value = "";
    renderQueryOverlay();
  } catch (err) {
    errorMessage.value = err.message;
  } finally {
    isQuerying.value = false;
  }
}

function clearPickedPoints() {
  pointA.value = null;
  pointB.value = null;
  queryResult.value = null;
  hoveredMatchTrackId.value = "";
  renderQueryOverlay();
}

function swapDirection() {
  if (!pointA.value || !pointB.value) return;
  const prevA = pointA.value;
  pointA.value = pointB.value;
  pointB.value = prevA;
  renderQueryOverlay();
  runPointQuery();
}

function jumpToTrackOnMainMap(trackId, highlight = true) {
  const t = tracks.value.find((x) => x.id === trackId);
  if (!t || !mainMapInstance) return;
  if (highlight) focusedTrackId.value = t.id;
  const bounds = L.latLngBounds([t.min_lat, t.min_lon], [t.max_lat, t.max_lon]);
  mainMapInstance.fitBounds(bounds, { padding: [36, 36], maxZoom: 15 });
  renderBaseTracksLayer(false);
}

/**
 * 依地理距離（公尺）將 GPS 定位點吸附至最近的已上傳 GPX 軌跡線段
 */
function snapGeoToNearestTrack(lat, lon, maxGeoM = 250) {
  let bestLat = null;
  let bestLon = null;
  let bestDistM = Infinity;
  const degPad = maxGeoM / 75000 + 0.002;

  for (const t of visibleMapTracks.value) {
    if (
      lat < t.min_lat - degPad ||
      lat > t.max_lat + degPad ||
      lon < t.min_lon - degPad ||
      lon > t.max_lon + degPad
    ) {
      continue;
    }
    const segments = normalizePreviewSegments(t.preview_coords);
    for (const coords of segments) {
      for (let i = 0; i < coords.length - 1; i++) {
        const aLat = coords[i][0];
        const aLon = coords[i][1];
        const bLat = coords[i + 1][0];
        const bLon = coords[i + 1][1];
        const dx = bLon - aLon;
        const dy = bLat - aLat;
        const lenSq = dx * dx + dy * dy;
        const frac =
          lenSq > 0
            ? Math.max(0, Math.min(1, ((lon - aLon) * dx + (lat - aLat) * dy) / lenSq))
            : 0;
        const projLat = aLat + frac * dy;
        const projLon = aLon + frac * dx;
        const d = haversineMeters(lat, lon, projLat, projLon);
        if (d < bestDistM) {
          bestDistM = d;
          bestLat = projLat;
          bestLon = projLon;
        }
      }
    }
  }

  if (bestLat === null || bestDistM > maxGeoM) return null;
  return {
    lat: Number(bestLat.toFixed(6)),
    lon: Number(bestLon.toFixed(6)),
    distM: Math.round(bestDistM)
  };
}

function stopLocationWatch(silent = false) {
  if (geoWatchId !== null && typeof navigator !== "undefined" && navigator.geolocation) {
    navigator.geolocation.clearWatch(geoWatchId);
    geoWatchId = null;
  }
  isLocating.value = false;
  isWatchingLocation.value = false;
  pendingSetStartFromGps = false;
  if (!silent) {
    showToast("已關閉即時定位追蹤（省電模式）");
  }
}

function applyMyLocationAsStart(loc, showFeedback = true) {
  if (!loc) return;
  const snapped = snapGeoToNearestTrack(loc.lat, loc.lon, 250);
  if (snapped) {
    pointA.value = { lat: snapped.lat, lon: snapped.lon };
    renderQueryOverlay();
    if (pointB.value) {
      runPointQuery();
      if (showFeedback) {
        showToast("已更新起點 A 為目前位置，重新試算剩餘時間！");
      }
    } else if (showFeedback) {
      showToast("已將目前位置設為起點 A，點擊目標點 B 即可看剩餘時間！");
    }
  } else {
    pointA.value = {
      lat: Number(loc.lat.toFixed(6)),
      lon: Number(loc.lon.toFixed(6))
    };
    renderQueryOverlay();
    if (pointB.value) runPointQuery();
    if (showFeedback) {
      showToast("已設為起點 A（附近 250m 內尚無已上傳軌跡，可能無法配對）");
    }
  }
}

function centerOnMyLocation() {
  if (!myLocation.value || !mainMapInstance) return;
  mainMapInstance.setView(
    [myLocation.value.lat, myLocation.value.lon],
    Math.max(mainMapInstance.getZoom(), 15)
  );
}

function useMyLocationAsStart() {
  if (myLocation.value) {
    applyMyLocationAsStart(myLocation.value, true);
    centerOnMyLocation();
    return;
  }
  pendingSetStartFromGps = true;
  toggleMyLocation();
}

function toggleMyLocation() {
  if (isWatchingLocation.value || isLocating.value) {
    stopLocationWatch(false);
    return;
  }
  if (typeof navigator === "undefined" || !navigator.geolocation) {
    errorMessage.value = "此瀏覽器不支援 GPS 定位功能";
    return;
  }

  errorMessage.value = "";
  isLocating.value = true;
  hasCenteredOnMyLocation = false;

  geoWatchId = navigator.geolocation.watchPosition(
    (pos) => {
      const lat = pos.coords.latitude;
      const lon = pos.coords.longitude;
      const accuracy = Math.round(pos.coords.accuracy || 0);
      myLocation.value = { lat, lon, accuracy };
      isLocating.value = false;
      isWatchingLocation.value = true;
      renderMyLocationLayer();

      if (!hasCenteredOnMyLocation && mainMapInstance) {
        hasCenteredOnMyLocation = true;
        mainMapInstance.setView([lat, lon], Math.max(mainMapInstance.getZoom(), 14));

        if (pendingSetStartFromGps) {
          pendingSetStartFromGps = false;
          applyMyLocationAsStart(myLocation.value, true);
        } else if (!pointA.value) {
          const snapped = snapGeoToNearestTrack(lat, lon, 250);
          if (snapped) {
            pointA.value = { lat: snapped.lat, lon: snapped.lon };
            renderQueryOverlay();
            showToast("已定位並自動設為起點 A，直接點目標點 B 即可查看剩餘時間！");
          } else {
            showToast(`已定位目前位置（精度 ±${accuracy}m）`);
          }
        } else {
          showToast(`已定位目前位置（精度 ±${accuracy}m）`);
        }
      }
    },
    (geoErr) => {
      stopLocationWatch(true);
      if (geoErr.code === 1) {
        errorMessage.value = "無法取得定位權限，請在瀏覽器設定中允許位置存取";
      } else if (geoErr.code === 2) {
        errorMessage.value = "目前無法取得 GPS 訊號，請確認裝置定位服務已開啟";
      } else if (geoErr.code === 3) {
        errorMessage.value = "定位逾時，請移動至較空曠處後再試一次";
      } else {
        errorMessage.value = "定位失敗，請稍後再試";
      }
    },
    {
      enableHighAccuracy: true,
      maximumAge: 5000,
      timeout: 15000
    }
  );
}

// =====================================================================
// 多日行程時間表規劃（從地圖任意點選 A→B 逐步接龍排程，並匯出含公式 Excel）
// =====================================================================
const PLAN_STORAGE_KEY = "canyon_crest_segment_plan_v1";

const PLAN_CUSTOM_PRESETS = [
  { label: "小休 15m", name: "休息", minutes: 15, kind: "rest" },
  { label: "拍照 30m", name: "拍照", minutes: 30, kind: "rest" },
  { label: "午餐 45m", name: "吃午餐", minutes: 45, kind: "rest" },
  { label: "午餐 60m", name: "吃午餐", minutes: 60, kind: "rest" },
  { label: "車程 60m", name: "接駁車程", minutes: 60, kind: "transit" },
  { label: "車程 120m", name: "接駁車程", minutes: 120, kind: "transit" }
];

function createPlanId(prefix) {
  return `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
}

function createDefaultPlanRatios() {
  return [
    { id: createPlanId("rt"), label: "重裝", value: 1.0 },
    { id: createPlanId("rt"), label: "輕裝", value: 1.0 }
  ];
}

function createPlanDay(dayLabel, sectionLabel = "上山", startTime = "06:00", rows = [], ratios = null) {
  return {
    id: createPlanId("day"),
    dayLabel,
    sectionLabel,
    startTime,
    ratios: ratios || createDefaultPlanRatios(),
    rows
  };
}

function parseClockMinutes(timeStr) {
  if (!timeStr || !/^\d{1,2}:\d{2}$/.test(timeStr)) return null;
  const [h, m] = timeStr.split(":").map(Number);
  if (Number.isNaN(h) || Number.isNaN(m)) return null;
  return h * 60 + m;
}

function formatClockMinutes(totalMins) {
  if (totalMins === null || totalMins === undefined) return "";
  const normalized = ((Math.round(totalMins) % 1440) + 1440) % 1440;
  const h = Math.floor(normalized / 60);
  const m = normalized % 60;
  return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}`;
}

function getPlanRatioTone(idx) {
  const tones = ["tone-orange", "tone-yellow", "tone-blue", "tone-green", "tone-purple"];
  return tones[idx % tones.length];
}

const planTripName = ref("實測行程規劃");
const planStartDate = ref("");
const planDays = ref([createPlanDay("D1", "上山", "06:00", [])]);
const activePlanDayIdx = ref(0);
const showItineraryOnMap = ref(true);

// 查詢結果「加入行程」草稿欄位
const draftFromName = ref("");
const draftToName = ref("");
const draftPaceBasis = ref("median"); // "median" | "p25" | "p75" | "custom"
const draftCustomMins = ref(0);
const draftTimeFactor = ref(1);
const draftRatioId = ref("");

// 新增單日倍率內聯表單
const addingPlanRatioDayId = ref("");
const newPlanRatioForm = reactive({ label: "", value: 0.85 });

// 插入休息／車程表單
const customActivityForm = reactive({
  name: "",
  minutes: 30,
  kind: "rest",
  note: ""
});

const isExportingPlanExcel = ref(false);
const planCopySuccess = ref(false);
const planJsonInputRef = ref(null);
const planSectionRef = ref(null);
const mapPanelRef = ref(null);

// 點位資訊（座標／海拔）即時檢視彈窗狀態（從行程表各列直接點開）
const isWaypointsModalOpen = ref(false);
const activeWaypointId = ref("");
const showAllWaypointsInModal = ref(false);
const copiedWaypointKey = ref("");
const fetchingEleRowIds = reactive({});

function formatTwd97FromCoord(coord) {
  if (!coord || !Number.isFinite(coord.lat) || !Number.isFinite(coord.lon)) {
    return null;
  }
  return latLonToTwd97(coord.lat, coord.lon);
}

const planWaypointsList = computed(() => {
  const list = [];
  let seq = 0;
  computedPlanDays.value.forEach((day, dIdx) => {
    (day.rows || []).forEach((row, rIdx) => {
      if ((row.type === "start" || row.type === "segment") && row.coord) {
        seq += 1;
        list.push({
          seq,
          dayIdx: dIdx,
          rowIdx: rIdx,
          dayLabel: day.dayLabel,
          dateText: day.dateText,
          id: row.id,
          type: row.type,
          name: row.name || `點位 ${seq}`,
          estimatedTime: row.estimatedTime || "",
          eleM: row.eleM ?? null,
          coord: row.coord,
          twd97: formatTwd97FromCoord(row.coord),
          note: row.note || "",
          rawRow: planDays.value[dIdx]?.rows?.[rIdx] || null
        });
      }
    });
  });
  return list;
});

const activeWaypointIndex = computed(() =>
  planWaypointsList.value.findIndex((wp) => wp.id === activeWaypointId.value)
);

const activeWaypoint = computed(() => {
  const idx = activeWaypointIndex.value;
  if (idx >= 0) return planWaypointsList.value[idx];
  return planWaypointsList.value[0] || null;
});

/**
 * 透過內政部 20m DTM 圖磚從單一點位座標直接取得海拔（公尺）
 */
async function fetchElevationForRow(rawRow, force = false) {
  if (!rawRow?.coord) return;
  if (!force && rawRow.eleM !== null && rawRow.eleM !== undefined && rawRow.eleM !== "") {
    return;
  }
  if (fetchingEleRowIds[rawRow.id]) return;
  fetchingEleRowIds[rawRow.id] = true;
  try {
    const ele = await sampleElevationOnly(rawRow.coord.lat, rawRow.coord.lon);
    if (ele !== null) {
      rawRow.eleM = ele;
    }
  } finally {
    delete fetchingEleRowIds[rawRow.id];
  }
}

async function backfillMissingElevations() {
  const targets = [];
  for (const day of planDays.value) {
    for (const row of day.rows || []) {
      if (
        (row.type === "start" || row.type === "segment") &&
        row.coord &&
        (row.eleM === null || row.eleM === undefined || row.eleM === "")
      ) {
        targets.push(row);
      }
    }
  }
  if (!targets.length) return;
  await Promise.all(targets.map((r) => fetchElevationForRow(r, false)));
}

function getRowCoordTooltip(row) {
  if (!row?.coord) return "查看點位座標與海拔";
  const wgsStr = `${row.coord.lat.toFixed(5)}, ${row.coord.lon.toFixed(5)}`;
  const t97 = formatTwd97FromCoord(row.coord);
  const t97Str = t97 ? `TWD97 ${t97.x}, ${t97.y}` : "";
  const hasEle = row.eleM !== null && row.eleM !== undefined && row.eleM !== "";
  const eleStr = hasEle ? `海拔 ${Math.round(Number(row.eleM))}m` : "";
  return [eleStr, wgsStr, t97Str].filter(Boolean).join(" · ") + "（點擊檢視／複製）";
}

function openRowWaypointModal(row) {
  if (!row?.coord) return;
  activeWaypointId.value = row.id;
  showAllWaypointsInModal.value = false;
  isWaypointsModalOpen.value = true;
  const wp = planWaypointsList.value.find((x) => x.id === row.id);
  if (wp?.rawRow) {
    fetchElevationForRow(wp.rawRow, false);
  }
}

function stepActiveWaypoint(delta) {
  const list = planWaypointsList.value;
  if (!list.length) return;
  const cur = activeWaypointIndex.value;
  const next = cur + delta;
  if (next >= 0 && next < list.length) {
    activeWaypointId.value = list[next].id;
    if (list[next].rawRow) {
      fetchElevationForRow(list[next].rawRow, false);
    }
  }
}

async function copySingleWaypointCoord(wp, format = "wgs84") {
  if (!wp?.coord) return;
  let text = "";
  let label = "";
  if (format === "twd97" && wp.twd97) {
    text = `${wp.twd97.x}, ${wp.twd97.y}`;
    label = "TWD97 座標";
  } else {
    text = `${wp.coord.lat.toFixed(5)}, ${wp.coord.lon.toFixed(5)}`;
    label = "WGS84 座標";
  }
  const key = `${wp.id}:${format}`;
  try {
    await navigator.clipboard.writeText(text);
    copiedWaypointKey.value = key;
    showToast(`已複製「${wp.name}」${label}：${text}`);
    setTimeout(() => {
      if (copiedWaypointKey.value === key) copiedWaypointKey.value = "";
    }, 2000);
  } catch {
    errorMessage.value = "瀏覽器不允許寫入剪貼簿";
  }
}

async function copyAllWaypointsText() {
  if (planWaypointsList.value.length === 0) return;
  const lines = [`【${planTripName.value || "實測行程規劃"} — 點位座標與海拔】`];
  for (const wp of planWaypointsList.value) {
    const dayTag = wp.dateText ? `${wp.dayLabel}(${wp.dateText})` : wp.dayLabel;
    const timeTag = wp.estimatedTime ? ` ${wp.estimatedTime}` : "";
    const eleTag =
      wp.eleM !== null && wp.eleM !== "" && wp.eleM !== undefined
        ? `｜海拔 ${Math.round(Number(wp.eleM))}m`
        : "";
    const wgsTag = `${wp.coord.lat.toFixed(5)}, ${wp.coord.lon.toFixed(5)}`;
    const t97Tag = wp.twd97 ? `｜TWD97 ${wp.twd97.x}, ${wp.twd97.y}` : "";
    lines.push(`#${wp.seq} [${dayTag}${timeTag}] ${wp.name}${eleTag}｜WGS84 ${wgsTag}${t97Tag}`);
  }
  try {
    await navigator.clipboard.writeText(lines.join("\n"));
    showToast(`已複製全部 ${planWaypointsList.value.length} 個點位座標（含 TWD97 與海拔）！`);
  } catch {
    errorMessage.value = "瀏覽器不允許寫入剪貼簿";
  }
}

function locateWaypointFromModal(wp) {
  isWaypointsModalOpen.value = false;
  if (!wp?.rawRow) return;
  focusPlanRowOnMap(wp.rawRow);
}

// 雲端共享實測行程紀錄狀態（比照百岳上河行程規劃）
const cloudPlanRecords = ref([]);
const isCloudPlanLoading = ref(false);
const isHistoryOpen = ref(false);
const historySearch = ref("");
const historyFilter = ref("all"); // "all" | "mine"
const currentCloudPlan = ref(null);

const isSaveModalOpen = ref(false);
const saveTitle = ref("");
const saveNote = ref("");
const saveMode = ref("create"); // "create" | "update"
const isSavingCloud = ref(false);

const filteredCloudPlanRecords = computed(() => {
  const kw = historySearch.value.trim().toLowerCase();
  return cloudPlanRecords.value.filter((rec) => {
    if (historyFilter.value === "mine" && !rec.is_mine) return false;
    if (!kw) return true;
    return (
      (rec.title || "").toLowerCase().includes(kw) ||
      (rec.note || "").toLowerCase().includes(kw) ||
      (rec.author_name || "").toLowerCase().includes(kw)
    );
  });
});

async function parseJsonSafe(res) {
  const text = await res.text();
  if (!text) {
    throw new Error(`伺服器無回應（HTTP ${res.status}）`);
  }
  try {
    return JSON.parse(text);
  } catch {
    throw new Error(`伺服器回傳格式錯誤（HTTP ${res.status}）`);
  }
}

function compactPlanDaysForPersist(daysList, maxSlicePts = 60) {
  return (daysList || []).map((d) => ({
    ...d,
    rows: (d.rows || []).map((r) => ({
      ...r,
      sliceCoords:
        Array.isArray(r.sliceCoords) && r.sliceCoords.length > maxSlicePts
          ? r.sliceCoords.filter(
              (_, i, arr) =>
                i === 0 ||
                i === arr.length - 1 ||
                i % Math.ceil(arr.length / maxSlicePts) === 0
            )
          : r.sliceCoords
    }))
  }));
}

function normalizeImportedPlanDays(rawDays) {
  return rawDays.map((d, idx) => ({
    id: d.id || createPlanId("day"),
    dayLabel: d.dayLabel || `D${idx + 1}`,
    sectionLabel: d.sectionLabel || "上山",
    startTime: d.startTime || "06:00",
    ratios:
      Array.isArray(d.ratios) && d.ratios.length > 0
        ? d.ratios
        : createDefaultPlanRatios(),
    rows: Array.isArray(d.rows)
      ? d.rows.map((r) => ({ ...r, id: r.id || createPlanId("row") }))
      : []
  }));
}

/**
 * 載入既有行程後，自動把最後一站設為起點 A，讓使用者可直接點 B 接續排程
 */
function syncPointAFromPlanTail(fitMap = true) {
  let targetDayIdx = planDays.value.length - 1;
  let tailStop = null;
  for (let i = planDays.value.length - 1; i >= 0; i--) {
    const last = getLastStopRowInDay(planDays.value[i]);
    if (last) {
      targetDayIdx = i;
      tailStop = last;
      break;
    }
  }
  activePlanDayIdx.value = Math.max(0, targetDayIdx);

  if (tailStop?.name) {
    draftFromName.value = tailStop.name;
    draftToName.value = "";
  }
  if (tailStop?.coord) {
    pointA.value = { lat: tailStop.coord.lat, lon: tailStop.coord.lon };
    pointB.value = null;
    queryResult.value = null;
    hoveredMatchTrackId.value = "";
  }
  renderItineraryOverlay();
  renderQueryOverlay();

  if (fitMap && mainMapInstance) {
    const pts = [];
    for (const d of planDays.value) {
      for (const r of d.rows || []) {
        if (Array.isArray(r.sliceCoords)) {
          for (const pt of r.sliceCoords) pts.push(pt);
        } else if (r.coord) {
          pts.push([r.coord.lat, r.coord.lon]);
        }
      }
    }
    if (pts.length >= 2) {
      mainMapInstance.fitBounds(L.latLngBounds(pts), { padding: [40, 40], maxZoom: 14 });
    } else if (pts.length === 1) {
      mainMapInstance.setView(pts[0], 14);
    }
  }
}

async function fetchCloudPlanRecords() {
  isCloudPlanLoading.value = true;
  try {
    const res = await fetch("/api/segments/plans", {
      credentials: "same-origin"
    });
    const data = await parseJsonSafe(res);
    if (!res.ok || !data.ok) {
      throw new Error(data.error || "無法載入雲端行程紀錄");
    }
    cloudPlanRecords.value = data.records || [];
  } catch (err) {
    errorMessage.value = err.message || "載入雲端行程紀錄失敗";
  } finally {
    isCloudPlanLoading.value = false;
  }
}

function openHistoryDrawer() {
  isHistoryOpen.value = true;
  fetchCloudPlanRecords();
}

async function loadCloudPlanRecord(recordId) {
  errorMessage.value = "";
  isCloudPlanLoading.value = true;
  try {
    const res = await fetch(
      `/api/segments/plans/${encodeURIComponent(recordId)}`,
      { credentials: "same-origin" }
    );
    const data = await parseJsonSafe(res);
    if (!res.ok || !data.ok || !data.record) {
      throw new Error(data.error || "載入雲端行程失敗");
    }
    const rec = data.record;
    planTripName.value = rec.title || "實測行程規劃";
    planStartDate.value = rec.start_date || "";
    planDays.value =
      Array.isArray(rec.days) && rec.days.length > 0
        ? normalizeImportedPlanDays(rec.days)
        : [createPlanDay("D1", "上山", "06:00", [])];

    currentCloudPlan.value = {
      id: rec.id,
      user_id: rec.user_id,
      title: rec.title,
      note: rec.note || "",
      start_date: rec.start_date || "",
      author_name: rec.author_name,
      can_edit: Boolean(rec.can_edit),
      is_mine: Boolean(rec.is_mine),
      updated_at: rec.updated_at || rec.created_at || ""
    };

    isHistoryOpen.value = false;
    syncPointAFromPlanTail(true);
    backfillMissingElevations();
    showToast(`已載入「${rec.title}」，可直接點選下一個目標點 B 繼續排程！`);
  } catch (err) {
    errorMessage.value = err.message || "載入雲端行程失敗";
  } finally {
    isCloudPlanLoading.value = false;
  }
}

async function deleteCloudPlanRecord(rec) {
  if (!window.confirm(`確定要永久刪除雲端行程「${rec.title}」嗎？（無法復原）`)) {
    return;
  }
  errorMessage.value = "";
  try {
    const res = await fetch(
      `/api/segments/plans/${encodeURIComponent(rec.id)}`,
      { method: "DELETE", credentials: "same-origin" }
    );
    const data = await parseJsonSafe(res);
    if (!res.ok || !data.ok) {
      throw new Error(data.error || "刪除失敗");
    }
    if (currentCloudPlan.value?.id === rec.id) {
      currentCloudPlan.value = null;
    }
    await fetchCloudPlanRecords();
    showToast(`已刪除雲端行程「${rec.title}」`);
  } catch (err) {
    errorMessage.value = err.message || "刪除失敗";
  }
}

function openSaveCloudModal() {
  saveTitle.value =
    planTripName.value.trim() || currentCloudPlan.value?.title || "";
  saveNote.value = currentCloudPlan.value?.note || "";
  saveMode.value = currentCloudPlan.value?.can_edit ? "update" : "create";
  isSaveModalOpen.value = true;
}

async function submitCloudPlanSave() {
  const trimmedTitle = saveTitle.value.trim();
  const trimmedNote = saveNote.value.trim();
  if (!trimmedTitle) {
    window.alert("請輸入行程名稱");
    return;
  }

  const isUpdate =
    saveMode.value === "update" && Boolean(currentCloudPlan.value?.can_edit);

  errorMessage.value = "";
  isSavingCloud.value = true;
  try {
    const endpoint = isUpdate
      ? `/api/segments/plans/${encodeURIComponent(currentCloudPlan.value.id)}`
      : "/api/segments/plans";
    const method = isUpdate ? "PUT" : "POST";

    const res = await fetch(endpoint, {
      method,
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin",
      body: JSON.stringify({
        title: trimmedTitle,
        note: trimmedNote,
        start_date: planStartDate.value || "",
        days: compactPlanDaysForPersist(planDays.value, 60)
      })
    });
    const data = await parseJsonSafe(res);
    if (!res.ok || !data.ok) {
      throw new Error(data.error || "雲端儲存失敗");
    }

    planTripName.value = trimmedTitle;
    currentCloudPlan.value = data.record;
    isSaveModalOpen.value = false;
    await fetchCloudPlanRecords();
    showToast(
      isUpdate
        ? `已覆蓋更新雲端行程「${trimmedTitle}」`
        : `已上傳新雲端行程「${trimmedTitle}」`
    );
  } catch (err) {
    errorMessage.value = err.message || "儲存到雲端時發生錯誤";
  } finally {
    isSavingCloud.value = false;
  }
}

function startNewPlan() {
  const confirmText = currentCloudPlan.value
    ? `確定要關閉「${currentCloudPlan.value.title}」並開啟一份全新空白行程嗎？（未存檔修改將清除）`
    : "確定要清空目前行程並開啟一份全新空白行程嗎？";
  if (!window.confirm(confirmText)) return;

  errorMessage.value = "";
  currentCloudPlan.value = null;
  isHistoryOpen.value = false;
  planTripName.value = "實測行程規劃";
  planStartDate.value = "";
  planDays.value = [createPlanDay("D1", "上山", "06:00", [])];
  activePlanDayIdx.value = 0;
  draftFromName.value = "";
  draftToName.value = "";
  clearPickedPoints();
  renderItineraryOverlay();
  try {
    localStorage.removeItem(PLAN_STORAGE_KEY);
  } catch {
    // ignore
  }
  showToast("已開啟全新空白行程，請在地圖點選起點 A");
}

const hasPlanDayZero = computed(() => planDays.value.some((d) => d.dayLabel === "D0"));

const activePlanDay = computed(
  () => planDays.value[activePlanDayIdx.value] || planDays.value[0]
);

const activePlanDayRatios = computed(() => activePlanDay.value?.ratios || []);

const activeDraftRatioId = computed(() => {
  const list = activePlanDayRatios.value;
  if (!list.length) return "";
  if (list.some((r) => r.id === draftRatioId.value)) return draftRatioId.value;
  return list[0].id;
});

function getPlanDayDateText(dayIdx) {
  if (!planStartDate.value) return "";
  const base = new Date(`${planStartDate.value}T00:00:00`);
  if (Number.isNaN(base.getTime())) return "";
  const d1Idx = planDays.value.findIndex((d) => d.dayLabel === "D1");
  const offset = d1Idx >= 0 ? dayIdx - d1Idx : dayIdx;
  const target = new Date(base);
  target.setDate(base.getDate() + offset);
  return `${target.getMonth() + 1}/${target.getDate()}`;
}

function getLastStopRowInDay(day) {
  const rows = day?.rows || [];
  for (let i = rows.length - 1; i >= 0; i--) {
    if (rows[i].type === "segment" || rows[i].type === "start") {
      return rows[i];
    }
  }
  return null;
}

const activePlanLastStop = computed(() => getLastStopRowInDay(activePlanDay.value));

/**
 * 判斷目前加入卡片是否需要手動輸入「起點名稱（A）」：
 * 只有第一天還沒任何起點（或使用者手動將起點 A 移到遠離上一站的全新位置）才需要輸入；
 * 正常接龍與跨日（D2、D3... 已自動帶入前一日最後一站）都不需再填起點。
 */
const needsFromNameInput = computed(() => {
  const lastStop = activePlanLastStop.value;
  if (!lastStop || !lastStop.name) return true;
  if (lastStop.coord && pointA.value) {
    const dist = haversineMeters(
      lastStop.coord.lat,
      lastStop.coord.lon,
      pointA.value.lat,
      pointA.value.lon
    );
    if (dist > 30) return true;
  }
  return false;
});

function createAutoStartRow(stop, ratioId) {
  return {
    id: createPlanId("row"),
    type: "start",
    name: stop.name || "",
    note: "",
    ratioId: ratioId || "",
    baseMins: null,
    customMinutes: 0,
    distanceKm: 0,
    ascentM: 0,
    descentM: 0,
    eleM: stop.eleM ?? null,
    sampleCount: 0,
    p25Mins: null,
    p75Mins: null,
    coord: stop.coord ? { lat: stop.coord.lat, lon: stop.coord.lon } : null,
    autoSyncedFromPrev: true
  };
}

/**
 * 自動同步隔日（D2、D3...）的第 1 列起點：固定自動帶入前一天的最後一個節點
 * 若前一天最後一站改名或新增路段，尚未改動起點的隔日也會即時同步
 */
function syncPlanAutoStartRows() {
  for (let i = 1; i < planDays.value.length; i++) {
    const day = planDays.value[i];
    if (!day || day.dayLabel === "D0" || day.skipAutoStart) continue;
    const prevDay = planDays.value[i - 1];
    if (!prevDay || prevDay.dayLabel === "D0") continue;

    const prevStop = getLastStopRowInDay(prevDay);
    if (!prevStop || !prevStop.name) continue;

    const fallbackRatioId = day.ratios?.[0]?.id || "";
    if (!day.rows || day.rows.length === 0) {
      day.rows = [createAutoStartRow(prevStop, fallbackRatioId)];
    } else if (
      day.rows[0].type === "start" &&
      day.rows[0].autoSyncedFromPrev
    ) {
      const cur0 = day.rows[0];
      const coordChanged =
        (cur0.coord?.lat ?? null) !== (prevStop.coord?.lat ?? null) ||
        (cur0.coord?.lon ?? null) !== (prevStop.coord?.lon ?? null);
      const eleChanged = (cur0.eleM ?? null) !== (prevStop.eleM ?? null);
      if (cur0.name !== prevStop.name || coordChanged || eleChanged) {
        cur0.name = prevStop.name;
        cur0.eleM = prevStop.eleM ?? null;
        cur0.coord = prevStop.coord
          ? { lat: prevStop.coord.lat, lon: prevStop.coord.lon }
          : null;
      }
    }
  }
}

const planDaysEndSignature = computed(() =>
  planDays.value
    .map((d) => {
      const last = getLastStopRowInDay(d);
      return `${d.id}:${d.dayLabel}:${d.rows?.length || 0}:${last?.name || ""}:${last?.coord?.lat ?? ""},${last?.coord?.lon ?? ""}:${d.skipAutoStart ? 1 : 0}`;
    })
    .join("|")
);

const draftRawBasisMins = computed(() => {
  if (draftPaceBasis.value === "custom") {
    return Math.max(0, Math.round(Number(draftCustomMins.value) || 0));
  }
  const s = queryResult.value?.summary;
  if (!s) return 0;
  if (draftPaceBasis.value === "p25" && queryResult.value?.sample_count >= 2) {
    return Math.round(Number(s.p25_moving_mins) || 0);
  }
  if (draftPaceBasis.value === "p75" && queryResult.value?.sample_count >= 2) {
    return Math.round(Number(s.p75_moving_mins) || 0);
  }
  return Math.round(Number(s.median_moving_mins) || 0);
});

const draftSelectedBaseMins = computed(() => {
  if (draftPaceBasis.value === "custom") {
    return draftRawBasisMins.value;
  }
  const factor = Number(draftTimeFactor.value) > 0 ? Number(draftTimeFactor.value) : 1;
  return Math.max(0, Math.round(draftRawBasisMins.value * factor));
});

const computedPlanDays = computed(() => {
  return planDays.value.map((day, dIdx) => {
    const ratioLookup = {};
    (day.ratios || []).forEach((r) => {
      ratioLookup[r.id] = Number(r.value) > 0 ? Number(r.value) : 1;
    });
    const fallbackRatio = day.ratios?.[0]?.value > 0 ? Number(day.ratios[0].value) : 1;

    let clockMins = null;
    let baseMinsSum = 0;
    let walkingMinsSum = 0;
    let otherMinsSum = 0;
    let distanceKmSum = 0;
    let ascentMSum = 0;
    let descentMSum = 0;

    const computedRows = (day.rows || []).map((row, rIdx) => {
      let effectiveMinutes = 0;
      if (row.type === "segment") {
        const base = Math.max(0, Math.round(Number(row.baseMins) || 0));
        const mult = ratioLookup[row.ratioId] ?? fallbackRatio;
        effectiveMinutes = Math.round(base * mult);
        baseMinsSum += base;
        walkingMinsSum += effectiveMinutes;
        distanceKmSum += Math.max(0, Number(row.distanceKm) || 0);
        ascentMSum += Math.max(0, Math.round(Number(row.ascentM) || 0));
        descentMSum += Math.max(0, Math.round(Number(row.descentM) || 0));
      } else {
        effectiveMinutes = Math.max(0, Math.round(Number(row.customMinutes) || 0));
        otherMinsSum += effectiveMinutes;
      }

      let estimatedTime = "";
      if (rIdx === 0 && day.startTime) {
        clockMins = parseClockMinutes(day.startTime);
        estimatedTime = formatClockMinutes(clockMins);
      } else if (clockMins !== null) {
        clockMins += effectiveMinutes;
        estimatedTime = formatClockMinutes(clockMins);
      }

      return {
        ...row,
        effectiveMinutes,
        estimatedTime
      };
    });

    return {
      ...day,
      dateText: getPlanDayDateText(dIdx),
      rows: computedRows,
      summary: {
        baseMins: baseMinsSum,
        walkingMins: walkingMinsSum,
        otherMins: otherMinsSum,
        totalMins: walkingMinsSum + otherMinsSum,
        distanceKm: Number(distanceKmSum.toFixed(2)),
        ascentM: ascentMSum,
        descentM: descentMSum
      }
    };
  });
});

const planTripStats = computed(() => {
  let totalBaseMins = 0;
  let totalWalkingMins = 0;
  let totalOtherMins = 0;
  let totalDistanceKm = 0;
  let totalAscentM = 0;
  let totalDescentM = 0;
  let segmentCount = 0;

  computedPlanDays.value.forEach((day) => {
    totalBaseMins += day.summary.baseMins;
    totalWalkingMins += day.summary.walkingMins;
    totalOtherMins += day.summary.otherMins;
    totalDistanceKm += day.summary.distanceKm;
    totalAscentM += day.summary.ascentM;
    totalDescentM += day.summary.descentM;
    day.rows.forEach((r) => {
      if (r.type === "segment") segmentCount += 1;
    });
  });

  return {
    dayCount: planDays.value.length,
    segmentCount,
    totalBaseMins,
    totalWalkingMins,
    totalOtherMins,
    totalDistanceKm: Number(totalDistanceKm.toFixed(2)),
    totalAscentM,
    totalDescentM
  };
});

function countAllPlanSegments() {
  return planDays.value.reduce(
    (acc, d) => acc + (d.rows || []).filter((r) => r.type === "segment").length,
    0
  );
}

/**
 * 將目前地圖查出的 A → B 實測路段加入目前編輯天數，
 * 支援「接續下一段」模式（自動把 B 設為新起點 A，方便一路接龍排完）
 */
function addCurrentSegmentToPlan(continueChain = true) {
  if (!queryResult.value?.found || !pointA.value || !pointB.value) return;
  const day = activePlanDay.value;
  if (!day) return;

  const summary = queryResult.value.summary;
  const segIndex = countAllPlanSegments() + 1;
  const lastStop = getLastStopRowInDay(day);
  const fromLabel = needsFromNameInput.value
    ? draftFromName.value.trim() || (segIndex === 1 ? "起點" : `點位 ${segIndex}`)
    : lastStop.name;
  const toLabel = draftToName.value.trim() || `目標點 ${segIndex + 1}`;
  const ratioId = activeDraftRatioId.value || day.ratios?.[0]?.id || "";

  // 若本日還沒有起點，或最後一站與這段起點名稱不同，先補上一筆「起點」列
  if (!lastStop || lastStop.name !== fromLabel) {
    day.skipAutoStart = false;
    day.rows.push({
      id: createPlanId("row"),
      type: "start",
      name: fromLabel,
      note: "",
      ratioId,
      baseMins: null,
      customMinutes: 0,
      distanceKm: 0,
      ascentM: 0,
      descentM: 0,
      eleM: summary.from_ele_m ?? null,
      sampleCount: 0,
      p25Mins: null,
      p75Mins: null,
      coord: { lat: pointA.value.lat, lon: pointA.value.lon }
    });
  } else if (lastStop.eleM == null && summary.from_ele_m != null) {
    lastStop.eleM = summary.from_ele_m;
  }

  const repCoords = Array.isArray(queryResult.value.representative_coords)
    ? queryResult.value.representative_coords
    : [
        [pointA.value.lat, pointA.value.lon],
        [pointB.value.lat, pointB.value.lon]
      ];

  day.rows.push({
    id: createPlanId("row"),
    type: "segment",
    name: toLabel,
    fromName: fromLabel,
    note: "",
    ratioId,
    baseMins: draftSelectedBaseMins.value,
    customMinutes: 0,
    distanceKm: Number(summary.median_distance_km) || 0,
    ascentM: Math.round(Number(summary.median_ascent_m) || 0),
    descentM: Math.round(Number(summary.median_descent_m) || 0),
    eleM: summary.to_ele_m ?? null,
    sampleCount: queryResult.value.sample_count || 0,
    p25Mins: Math.round(Number(summary.p25_moving_mins) || 0),
    p75Mins: Math.round(Number(summary.p75_moving_mins) || 0),
    fromCoord: { lat: pointA.value.lat, lon: pointA.value.lon },
    toCoord: { lat: pointB.value.lat, lon: pointB.value.lon },
    coord: { lat: pointB.value.lat, lon: pointB.value.lon },
    sliceCoords: repCoords
  });

  renderItineraryOverlay();
  backfillMissingElevations();
  if (draftPaceBasis.value === "custom") {
    draftPaceBasis.value = "median";
  }

  if (continueChain) {
    const nextStart = { lat: pointB.value.lat, lon: pointB.value.lon };
    pointA.value = nextStart;
    pointB.value = null;
    queryResult.value = null;
    hoveredMatchTrackId.value = "";
    draftFromName.value = toLabel;
    draftToName.value = "";
    renderQueryOverlay();
    showToast(`「${toLabel}」已加入下方 ${day.dayLabel} 時間表`, 3000, day.id);
  } else {
    showToast(`「${toLabel}」已加入下方 ${day.dayLabel} 時間表`, 3000, day.id);
  }
}

function getNextPlanDayLabel() {
  const nums = planDays.value
    .map((d) => {
      const m = /^D(\d+)$/.exec(d.dayLabel);
      return m ? Number(m[1]) : 0;
    })
    .filter((n) => n >= 0);
  const maxNum = nums.length > 0 ? Math.max(...nums) : 0;
  return `D${maxNum + 1}`;
}

function addPlanDayZero() {
  if (hasPlanDayZero.value) return;
  planDays.value.unshift(createPlanDay("D0", "車程", "18:30", []));
  activePlanDayIdx.value = 0;
}

function addBlankPlanDay() {
  const nextLabel = getNextPlanDayLabel();
  const prevDay = planDays.value[planDays.value.length - 1];
  const prevStop = prevDay && prevDay.dayLabel !== "D0" ? getLastStopRowInDay(prevDay) : null;
  const nextRatios = createDefaultPlanRatios();
  const initRows = prevStop?.name ? [createAutoStartRow(prevStop, nextRatios[0].id)] : [];

  planDays.value.push(createPlanDay(nextLabel, "上山", "05:30", initRows, nextRatios));
  activePlanDayIdx.value = planDays.value.length - 1;

  if (prevStop?.name) {
    draftFromName.value = prevStop.name;
    draftToName.value = "";
    if (prevStop.coord) {
      pointA.value = { lat: prevStop.coord.lat, lon: prevStop.coord.lon };
      pointB.value = null;
      queryResult.value = null;
      hoveredMatchTrackId.value = "";
      renderQueryOverlay();
    }
    showToast(`已新增 ${nextLabel}，自動帶入「${prevStop.name}」為起點，可直接點下一個目標 B！`);
  }
}

function removePlanDay(dIdx) {
  const targetDay = planDays.value[dIdx];
  if (!targetDay) return;

  if (planDays.value.length <= 1) {
    if (!targetDay.rows || targetDay.rows.length === 0) return;
    if (!window.confirm(`確定要清空 ${targetDay.dayLabel} 的所有行程嗎？`)) return;
    targetDay.rows = [];
    draftFromName.value = "";
    draftToName.value = "";
    clearPickedPoints();
    renderItineraryOverlay();
    showToast(`已清空 ${targetDay.dayLabel} 行程`);
    return;
  }

  planDays.value.splice(dIdx, 1);
  let num = 1;
  planDays.value.forEach((d) => {
    if (d.dayLabel !== "D0") {
      d.dayLabel = `D${num}`;
      num += 1;
    }
  });
  if (activePlanDayIdx.value >= planDays.value.length) {
    activePlanDayIdx.value = planDays.value.length - 1;
  }
  syncPointAFromPlanTail(false);
}

function startAddPlanRatio(dayId) {
  addingPlanRatioDayId.value = dayId;
  newPlanRatioForm.label = "";
  newPlanRatioForm.value = 0.85;
}

function confirmAddPlanRatio(dIdx) {
  const label = newPlanRatioForm.label.trim();
  const val = Number(newPlanRatioForm.value);
  if (!label || !(val > 0)) return;
  const newRatio = { id: createPlanId("rt"), label, value: val };
  planDays.value[dIdx].ratios.push(newRatio);
  if (dIdx === activePlanDayIdx.value) {
    draftRatioId.value = newRatio.id;
  }
  addingPlanRatioDayId.value = "";
  newPlanRatioForm.label = "";
  newPlanRatioForm.value = 0.85;
}

function removePlanRatio(dIdx, rIdx) {
  const day = planDays.value[dIdx];
  if (!day || day.ratios.length <= 1) return;
  const [removed] = day.ratios.splice(rIdx, 1);
  const fallbackId = day.ratios[0].id;
  day.rows.forEach((row) => {
    if (row.type === "segment" && row.ratioId === removed.id) {
      row.ratioId = fallbackId;
    }
  });
  if (draftRatioId.value === removed.id) {
    draftRatioId.value = fallbackId;
  }
}

function appendPlanCustomActivity(name, minutes, kind = "rest", note = "") {
  const day = activePlanDay.value;
  if (!day || !name.trim()) return;
  day.rows.push({
    id: createPlanId("row"),
    type: "custom",
    kind,
    name: name.trim(),
    note: note.trim(),
    ratioId: "",
    baseMins: null,
    customMinutes: Math.max(0, Math.round(Number(minutes) || 0)),
    distanceKm: 0,
    ascentM: 0,
    descentM: 0,
    sampleCount: 0,
    p25Mins: null,
    p75Mins: null,
    coord: null
  });
  showToast(`「${name.trim()}」已加入下方 ${day.dayLabel} 時間表`, 2800, day.id);
}

function submitCustomActivityForm() {
  if (!customActivityForm.name.trim()) return;
  appendPlanCustomActivity(
    customActivityForm.name,
    customActivityForm.minutes,
    customActivityForm.kind,
    customActivityForm.note
  );
  customActivityForm.name = "";
  customActivityForm.note = "";
}

function movePlanRow(dIdx, rIdx, delta) {
  const rows = planDays.value[dIdx]?.rows;
  if (!rows) return;
  const targetIdx = rIdx + delta;
  if (targetIdx < 0 || targetIdx >= rows.length) return;
  const [moved] = rows.splice(rIdx, 1);
  rows.splice(targetIdx, 0, moved);
  renderItineraryOverlay();
}

function removePlanRow(dIdx, rIdx) {
  const day = planDays.value[dIdx];
  if (!day || !day.rows) return;
  day.rows.splice(rIdx, 1);
  if (dIdx > 0 && day.rows.length === 0) {
    day.skipAutoStart = true;
  }

  if (dIdx === activePlanDayIdx.value) {
    const lastStop = getLastStopRowInDay(day);
    if (lastStop) {
      draftFromName.value = lastStop.name || "";
      if (lastStop.coord) {
        pointA.value = { lat: lastStop.coord.lat, lon: lastStop.coord.lon };
        pointB.value = null;
        queryResult.value = null;
        renderQueryOverlay();
      }
    } else {
      draftFromName.value = "";
      clearPickedPoints();
    }
  }
  renderItineraryOverlay();
}

function focusPlanRowOnMap(row) {
  if (!mainMapInstance) return;

  // 先平滑捲動回上方地圖區塊，讓使用者立刻看到定位結果
  mapPanelRef.value?.scrollIntoView({ behavior: "smooth", block: "start" });

  const applyMapFocus = () => {
    if (!mainMapInstance) return;
    if (Array.isArray(row.sliceCoords) && row.sliceCoords.length >= 2) {
      mainMapInstance.fitBounds(L.latLngBounds(row.sliceCoords), {
        padding: [40, 40],
        maxZoom: 15
      });
      if (row.fromCoord && row.toCoord) {
        pointA.value = { ...row.fromCoord };
        pointB.value = { ...row.toCoord };
        draftFromName.value = row.fromName || "";
        draftToName.value = row.name || "";
        renderQueryOverlay();
        runPointQuery();
      }
      return;
    }
    if (row.coord) {
      mainMapInstance.setView(
        [row.coord.lat, row.coord.lon],
        Math.max(mainMapInstance.getZoom(), 15)
      );
    }
  };

  nextTick(applyMapFocus);
}

function resetPlanSchedule() {
  if (!window.confirm("確定要清空目前的行程時間表並重新開始嗎？")) return;
  planTripName.value = "實測行程規劃";
  planStartDate.value = "";
  planDays.value = [createPlanDay("D1", "上山", "06:00", [])];
  activePlanDayIdx.value = 0;
  draftFromName.value = "";
  draftToName.value = "";
  renderItineraryOverlay();
  showToast("已清空行程時間表");
}

function scrollToPlanSection() {
  planSectionRef.value?.scrollIntoView({ behavior: "smooth", block: "start" });
}

async function handleExportPlanExcel() {
  if (isExportingPlanExcel.value) return;
  isExportingPlanExcel.value = true;
  try {
    await exportSegmentPlanToExcel({
      tripName: planTripName.value,
      days: computedPlanDays.value
    });
    showToast("已匯出含動態公式的行程 Excel (.xlsx)！");
  } catch (err) {
    errorMessage.value = err.message || "匯出 Excel 失敗";
  } finally {
    isExportingPlanExcel.value = false;
  }
}

async function copyPlanScheduleText() {
  const lines = [];
  lines.push(`【${planTripName.value || "實測行程規劃"}】`);
  lines.push(
    `總計：${planTripStats.value.dayCount} 天 · 步程 ${formatDurationMins(planTripStats.value.totalWalkingMins)} · ${planTripStats.value.totalDistanceKm} km · +${planTripStats.value.totalAscentM}m / -${planTripStats.value.totalDescentM}m`
  );
  lines.push("");

  computedPlanDays.value.forEach((day) => {
    const datePart = day.dateText ? ` (${day.dateText})` : "";
    const ratioSummary = (day.ratios || []).map((r) => `${r.label}${r.value}×`).join(" / ");
    lines.push(`■ ${day.dayLabel}${datePart} ${day.sectionLabel}（${ratioSummary}）`);
    day.rows.forEach((row) => {
      const timePart = row.estimatedTime || "--:--";
      const minPart = row.effectiveMinutes > 0 ? ` (${row.effectiveMinutes}分)` : "";
      const metricPart =
        row.type === "segment"
          ? ` [${Number(row.distanceKm || 0).toFixed(1)}km +${Math.round(row.ascentM || 0)}m/-${Math.round(row.descentM || 0)}m]`
          : "";
      const notePart = row.note ? ` - ${row.note}` : "";
      lines.push(`  ${timePart} ${row.name}${minPart}${metricPart}${notePart}`);
    });
    lines.push(
      `  小計：步程 ${formatDurationMins(day.summary.walkingMins)}` +
        (day.summary.otherMins > 0 ? ` ＋ 其他 ${formatDurationMins(day.summary.otherMins)}` : "") +
        ` · ${day.summary.distanceKm} km · +${day.summary.ascentM}m / -${day.summary.descentM}m`
    );
    lines.push("");
  });

  try {
    await navigator.clipboard.writeText(lines.join("\n"));
    planCopySuccess.value = true;
    showToast("已複製行程時間表文字！");
    setTimeout(() => {
      planCopySuccess.value = false;
    }, 2200);
  } catch {
    errorMessage.value = "瀏覽器不允許寫入剪貼簿";
  }
}

function exportPlanJson() {
  const payload = {
    version: 1,
    kind: "segment-plan",
    tripName: planTripName.value,
    startDate: planStartDate.value,
    days: planDays.value
  };
  const blob = new Blob([JSON.stringify(payload, null, 2)], {
    type: "application/json;charset=utf-8"
  });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  const safeName = (planTripName.value || "segment-plan")
    .trim()
    .replace(/[\\/:*?"<>|]/g, "_");
  link.download = `${safeName}-plan.json`;
  link.href = url;
  link.click();
  URL.revokeObjectURL(url);
}

function handleImportPlanJson(event) {
  const file = event.target?.files?.[0];
  if (!file) return;
  const reader = new FileReader();
  reader.onload = () => {
    try {
      const parsed = JSON.parse(String(reader.result));
      if (!Array.isArray(parsed.days) || parsed.days.length === 0) {
        throw new Error("檔案內缺少有效的行程天數資料");
      }
      planTripName.value = parsed.tripName || "實測行程規劃";
      planStartDate.value = parsed.startDate || "";
      currentCloudPlan.value = null;
      planDays.value = normalizeImportedPlanDays(parsed.days);
      syncPointAFromPlanTail(true);
      backfillMissingElevations();
      showToast(`已載入行程專案檔「${file.name}」，可直接點 B 繼續排程`);
    } catch (err) {
      errorMessage.value = err.message || "讀取 .json 失敗，請確認檔案格式";
    } finally {
      event.target.value = "";
    }
  };
  reader.readAsText(file);
}

function savePlanDraftToStorage() {
  try {
    localStorage.setItem(
      PLAN_STORAGE_KEY,
      JSON.stringify({
        tripName: planTripName.value,
        startDate: planStartDate.value,
        days: compactPlanDaysForPersist(planDays.value, 40),
        currentCloudPlan: currentCloudPlan.value
      })
    );
  } catch {
    // 忽略儲存空間滿或無痕模式限制
  }
}

function restorePlanDraftFromStorage() {
  try {
    const raw = localStorage.getItem(PLAN_STORAGE_KEY);
    if (!raw) return;
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed.days) || parsed.days.length === 0) return;
    planTripName.value = parsed.tripName || "實測行程規劃";
    planStartDate.value = parsed.startDate || "";
    planDays.value = parsed.days;
    currentCloudPlan.value =
      parsed.currentCloudPlan && parsed.currentCloudPlan.id
        ? parsed.currentCloudPlan
        : null;
    const lastStop = getLastStopRowInDay(planDays.value[0]);
    if (lastStop?.name) {
      draftFromName.value = lastStop.name;
    }
  } catch {
    // ignore corrupt draft
  }
}

// =====================================================================
// 整合彈窗：管理／新增 GPX 軌跡（同一視窗可切換搜尋移除與新增上傳，共用右側地圖預覽）
// =====================================================================
const isGpxModalOpen = ref(false);
const gpxModalMode = ref("manage"); // "manage" | "upload"
const gpxModalError = ref("");
const modalPreviewMapRef = ref(null);

// 新增上傳狀態
const uploadFileInputRef = ref(null);
const pendingUploads = ref([]); // [{ id, fileName, title, route_name, note, recordedAt, rawPoints, cleaned }]
const activePendingId = ref("");
const isUploadingTracks = ref(false);

const showWorkbenchList = ref(false);
const workbenchRecords = ref([]);
const isLoadingWorkbench = ref(false);
const loadingWorkbenchId = ref("");
const downloadingTrackId = ref("");

// 已收錄軌跡搜尋管理狀態
const manageSearchKeyword = ref("");
const manageMineOnly = ref(false);
const manageRouteTagFilter = ref("");
const selectedManageTrackId = ref("");

// 軌跡標籤／資訊編輯狀態（僅原上傳者與管理者可修改）
const editingTrackId = ref("");
const editTrackForm = reactive({
  title: "",
  route_name: "",
  note: ""
});
const isSavingTrackEdit = ref(false);

const activePendingItem = computed(
  () => pendingUploads.value.find((x) => x.id === activePendingId.value) || pendingUploads.value[0] || null
);

const validPendingUploads = computed(() =>
  pendingUploads.value.filter(
    (item) => item.cleaned.summary.hasTimestamps && item.cleaned.summary.total_moving_seconds >= 10
  )
);

const filteredManageTracks = computed(() => {
  const kw = manageSearchKeyword.value.trim().toLowerCase();
  const tagFilter = manageRouteTagFilter.value;
  return tracks.value.filter((t) => {
    if (manageMineOnly.value && !t.is_mine) return false;
    if (tagFilter && (t.route_name || "").trim() !== tagFilter) return false;
    if (!kw) return true;
    return (
      t.title.toLowerCase().includes(kw) ||
      (t.route_name || "").toLowerCase().includes(kw) ||
      t.author_name.toLowerCase().includes(kw) ||
      (t.note || "").toLowerCase().includes(kw) ||
      (t.source_filename || "").toLowerCase().includes(kw)
    );
  });
});

function toggleManageRouteTag(tagName) {
  manageRouteTagFilter.value = manageRouteTagFilter.value === tagName ? "" : tagName;
}

function startEditTrack(track) {
  gpxModalError.value = "";
  editingTrackId.value = track.id;
  editTrackForm.title = track.title || "";
  editTrackForm.route_name = track.route_name || "";
  editTrackForm.note = track.note || "";
}

function cancelEditTrack() {
  editingTrackId.value = "";
}

async function saveTrackEdit(track) {
  if (!track?.id || isSavingTrackEdit.value) return;
  const trimmedTitle = editTrackForm.title.trim();
  if (!trimmedTitle) {
    gpxModalError.value = "軌跡名稱不可空白";
    return;
  }

  isSavingTrackEdit.value = true;
  gpxModalError.value = "";
  try {
    const res = await fetch(`/api/segments/tracks/${encodeURIComponent(track.id)}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin",
      body: JSON.stringify({
        title: trimmedTitle,
        route_name: editTrackForm.route_name.trim(),
        note: editTrackForm.note.trim()
      })
    });
    const data = await res.json();
    if (!res.ok || !data.ok || !data.track) {
      throw new Error(data.error || "更新軌跡資訊失敗");
    }
    const target = tracks.value.find((x) => x.id === track.id);
    if (target) {
      target.title = data.track.title;
      target.route_name = data.track.route_name;
      target.note = data.track.note;
    }
    editingTrackId.value = "";
    renderBaseTracksLayer(false);
    showToast(`已更新「${data.track.title}」的路線／山域標籤`);
  } catch (err) {
    gpxModalError.value = err.message || "更新軌跡資訊失敗";
  } finally {
    isSavingTrackEdit.value = false;
  }
}

const selectedManageTrack = computed(
  () =>
    filteredManageTracks.value.find((t) => t.id === selectedManageTrackId.value) ||
    filteredManageTracks.value[0] ||
    null
);

function openGpxModal(preferredMode = "") {
  gpxModalError.value = "";
  gpxModalMode.value = isGuest.value
    ? "manage"
    : preferredMode || (tracks.value.length === 0 ? "upload" : "manage");
  if (!selectedManageTrackId.value && tracks.value.length > 0) {
    selectedManageTrackId.value = tracks.value[0].id;
  }
  isGpxModalOpen.value = true;
  nextTick(() => {
    initModalPreviewMap();
    renderModalPreviewMap();
  });
}

function closeGpxModal() {
  if (isUploadingTracks.value) return;
  editingTrackId.value = "";
  isGpxModalOpen.value = false;
  destroyModalPreviewMap();
}

function switchGpxModalMode(mode) {
  gpxModalError.value = "";
  editingTrackId.value = "";
  gpxModalMode.value = isGuest.value ? "manage" : mode;
  nextTick(() => renderModalPreviewMap());
}

function handleUploadFilesSelected(event) {
  const files = Array.from(event.target?.files || []);
  if (files.length) parseIncomingFiles(files);
  event.target.value = "";
}

function handleUploadFilesDrop(event) {
  event.preventDefault();
  const files = Array.from(event.dataTransfer?.files || []).filter((f) =>
    f.name.toLowerCase().endsWith(".gpx")
  );
  if (files.length) parseIncomingFiles(files);
}

async function parseIncomingFiles(files) {
  gpxModalError.value = "";
  let lastAddedId = "";
  for (const file of files) {
    try {
      const text = await file.text();
      const fallbackTitle = file.name.replace(/\.gpx$/i, "");
      const parsed = parseGpxForSegments(text, fallbackTitle);
      const cleaned = buildCleanedCumulativeTrack(parsed.points);
      const newId = `${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
      pendingUploads.value.push({
        id: newId,
        fileName: file.name,
        title: parsed.routeName || fallbackTitle,
        route_name: "",
        note: "",
        recordedAt: cleaned.summary.recorded_at || parsed.recordedAt || "",
        rawPoints: parsed.points,
        cleaned
      });
      lastAddedId = newId;
    } catch (err) {
      gpxModalError.value = `${file.name} 解析失敗：${err.message}`;
    }
  }
  if (lastAddedId) {
    activePendingId.value = lastAddedId;
    nextTick(() => {
      initModalPreviewMap();
      renderModalPreviewMap();
    });
  }
}

async function toggleWorkbenchList() {
  showWorkbenchList.value = !showWorkbenchList.value;
  if (showWorkbenchList.value && workbenchRecords.value.length === 0) {
    isLoadingWorkbench.value = true;
    try {
      const res = await fetch("/api/gpx/records");
      const data = await res.json();
      if (res.ok && data.ok && Array.isArray(data.records)) {
        workbenchRecords.value = data.records;
      }
    } catch (err) {
      gpxModalError.value = err.message || "無法讀取 GPX 軌跡工作台紀錄";
    } finally {
      isLoadingWorkbench.value = false;
    }
  }
}

async function previewWorkbenchRecord(rec) {
  loadingWorkbenchId.value = rec.id;
  gpxModalError.value = "";
  try {
    const res = await fetch(`/api/gpx/records/${rec.id}`);
    const data = await res.json();
    if (!res.ok || !data.ok || !data.record?.gpx_xml) {
      throw new Error(data.error || "無法讀取此筆 GPX 檔案");
    }
    const parsed = parseGpxForSegments(data.record.gpx_xml, rec.title);
    const cleaned = buildCleanedCumulativeTrack(parsed.points);
    const newId = `wb_${rec.id}_${Date.now()}`;
    pendingUploads.value.push({
      id: newId,
      fileName: `gpx-workbench:${rec.id}`,
      title: rec.title,
      route_name: "",
      note: rec.description || "",
      recordedAt: cleaned.summary.recorded_at || parsed.recordedAt || "",
      rawPoints: parsed.points,
      cleaned
    });
    activePendingId.value = newId;
    showWorkbenchList.value = false;
    nextTick(() => {
      initModalPreviewMap();
      renderModalPreviewMap();
    });
  } catch (err) {
    gpxModalError.value = err.message;
  } finally {
    loadingWorkbenchId.value = "";
  }
}

function removePendingUpload(id) {
  pendingUploads.value = pendingUploads.value.filter((x) => x.id !== id);
  if (activePendingId.value === id) {
    activePendingId.value = pendingUploads.value[0]?.id || "";
  }
  nextTick(() => renderModalPreviewMap());
}

async function submitPendingUploads() {
  const targets = validPendingUploads.value;
  if (!targets.length) {
    gpxModalError.value = "沒有包含有效時間戳記的 GPX 可上傳";
    return;
  }
  isUploadingTracks.value = true;
  gpxModalError.value = "";
  let uploadedCount = 0;
  let lastTrack = null;

  try {
    for (const item of targets) {
      const res = await fetch("/api/segments/tracks", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          title: item.title.trim() || item.fileName.replace(/\.gpx$/i, ""),
          route_name: item.route_name.trim(),
          source_filename: item.fileName,
          recorded_at: item.recordedAt,
          note: item.note.trim(),
          points: item.cleaned.packedPoints
        })
      });
      const data = await res.json();
      if (!res.ok || !data.ok) {
        throw new Error(`${item.title} 上傳失敗：${data.error || "未知錯誤"}`);
      }
      tracks.value.unshift(data.track);
      lastTrack = data.track;
      uploadedCount++;
      pendingUploads.value = pendingUploads.value.filter((x) => x.id !== item.id);
    }

    activePendingId.value = pendingUploads.value[0]?.id || "";
    renderBaseTracksLayer(false);
    if (lastTrack) {
      selectedManageTrackId.value = lastTrack.id;
      jumpToTrackOnMainMap(lastTrack.id, true);
    }
    if (pointA.value && pointB.value) {
      runPointQuery();
    }
    gpxModalMode.value = "manage";
    nextTick(() => renderModalPreviewMap());
    showToast(`已成功新增 ${uploadedCount} 筆 GPX 軌跡！`);
  } catch (err) {
    gpxModalError.value = err.message;
  } finally {
    isUploadingTracks.value = false;
  }
}

function selectManageTrack(track) {
  selectedManageTrackId.value = track.id;
  renderModalPreviewMap();
}

function inspectTrackOnMainMap(track) {
  closeGpxModal();
  if (
    mapRouteTagFilter.value &&
    (track.route_name || "").trim() !== mapRouteTagFilter.value
  ) {
    mapRouteTagFilter.value = "";
  }
  jumpTrackId.value = track.id;
  clearPickedPoints();
  nextTick(() => {
    jumpToTrackOnMainMap(track.id, true);
    showToast(`已定位至「${track.title}」，點擊軌跡兩點即可查詢預估時間`);
  });
}

async function downloadSegmentTrack(track) {
  if (!track?.id || downloadingTrackId.value) return;
  downloadingTrackId.value = track.id;
  gpxModalError.value = "";
  try {
    const res = await fetch(`/api/segments/tracks/${encodeURIComponent(track.id)}/download`, {
      credentials: "same-origin"
    });
    const data = await res.json();
    if (!res.ok || !data.ok || !data.gpx_xml) {
      throw new Error(data.error || "下載 GPX 失敗");
    }
    const blob = new Blob([data.gpx_xml], { type: "application/gpx+xml;charset=utf-8" });
    const safeName = (track.title || "track").replace(/[\\/:*?"<>|]/g, "_");
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = safeName.toLowerCase().endsWith(".gpx") ? safeName : `${safeName}.gpx`;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    URL.revokeObjectURL(url);
  } catch (err) {
    gpxModalError.value = err.message || "下載 GPX 失敗";
  } finally {
    downloadingTrackId.value = "";
  }
}

async function deleteTrack(track) {
  if (!window.confirm(`確定要移除 GPX 軌跡「${track.title}」嗎？`)) return;
  gpxModalError.value = "";
  try {
    const res = await fetch(`/api/segments/tracks/${track.id}`, { method: "DELETE" });
    const data = await res.json();
    if (!res.ok || !data.ok) throw new Error(data.error || "刪除失敗");
    tracks.value = tracks.value.filter((x) => x.id !== track.id);
    if (focusedTrackId.value === track.id) focusedTrackId.value = "";
    if (selectedManageTrackId.value === track.id) {
      selectedManageTrackId.value = filteredManageTracks.value[0]?.id || "";
    }
    renderModalPreviewMap();
    renderBaseTracksLayer(false);
    if (pointA.value && pointB.value) {
      runPointQuery();
    }
    showToast(`已移除「${track.title}」`);
  } catch (err) {
    gpxModalError.value = err.message;
  }
}

// ----- API 初始讀取 -----
async function fetchTracks() {
  isLoading.value = true;
  errorMessage.value = "";
  try {
    const res = await fetch("/api/segments/tracks");
    const data = await res.json();
    if (!res.ok || !data.ok) throw new Error(data.error || "無法載入軌跡資料");
    tracks.value = Array.isArray(data.tracks) ? data.tracks : [];
  } catch (err) {
    errorMessage.value = err.message;
  } finally {
    isLoading.value = false;
  }
}

// =====================================================================
// Leaflet 地圖工具（主地圖 + 上傳預覽地圖 + 管理檢視地圖）
// =====================================================================
const mainMapRef = ref(null);
let mainMapInstance = null;
let baseTracksLayer = null;
let itineraryOverlayLayer = null;
let customPinsLayer = null;
let queryOverlayLayer = null;
let hoverHighlightLayer = null;
let snapCursorLayer = null;
let myLocationLayer = null;
let mainMapResizeObserver = null;
let isDraggingPin = false;
let justDraggedUntil = 0;

let modalPreviewMap = null;
let modalPreviewLayer = null;

function createBaseLeafletMap(el, center = [23.85, 121.02], zoom = 8) {
  const rudyTopo = L.tileLayer("https://tile.happyman.idv.tw/map/rudy/{z}/{x}/{y}.png", {
    maxZoom: 20,
    maxNativeZoom: 18,
    attribution: "圖磚：魯地圖 Taiwan Topo"
  });
  const openTopo = L.tileLayer("https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png", {
    maxZoom: 20,
    maxNativeZoom: 17,
    attribution: "© OpenStreetMap contributors, SRTM | OpenTopoMap"
  });
  const osm = L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 20,
    maxNativeZoom: 19,
    attribution: "© OpenStreetMap contributors"
  });

  const map = L.map(el, {
    center,
    zoom,
    maxZoom: 20,
    keyboard: false,
    layers: [rudyTopo]
  });

  // 移除 Leaflet 預設 tabindex="0"，避免第一次點擊地圖時瀏覽器自動 focus 捲動畫面造成跑位
  map.getContainer().removeAttribute("tabindex");

  L.control
    .layers(
      {
        "魯地圖（台灣等高線）": rudyTopo,
        "OpenTopoMap（全球地形）": openTopo,
        "OpenStreetMap（標準街道）": osm
      },
      null,
      { position: "topright" }
    )
    .addTo(map);
  L.control.scale({ imperial: false }).addTo(map);
  return map;
}

function createPinMarkerIcon(letter, bgColor, draggable = false) {
  return L.divIcon({
    className: draggable ? "seg-ab-pin seg-ab-pin-draggable" : "seg-ab-pin",
    html: `<div style="
      width: 30px;
      height: 30px;
      border-radius: 999px;
      background: ${bgColor};
      color: #ffffff;
      border: 2.5px solid #ffffff;
      display: flex;
      align-items: center;
      justify-content: center;
      font-size: 13px;
      font-weight: 800;
      box-shadow: 0 3px 8px rgba(15, 23, 42, 0.35);
      cursor: ${draggable ? "grab" : "default"};
      user-select: none;
    ">${letter}</div>`,
    iconSize: [30, 30],
    iconAnchor: [15, 30]
  });
}

/**
 * 螢幕像素感知的自動吸附演算法：
 * 無論地圖縮放多遠或多近，只要點擊／游標在 GPX 軌跡線附近（36px 內），
 * 自動吸附到最近的 GPX 線段座標，不需要手動調整半徑！
 */
function findSnappedPointOnTracks(latlng, maxSnapPx = 36) {
  if (!mainMapInstance || tracks.value.length === 0) return null;

  const clickPt = mainMapInstance.latLngToContainerPoint(latlng);
  const mapBounds = mainMapInstance.getBounds().pad(0.08);

  let bestLat = null;
  let bestLon = null;
  let bestPxDist = Infinity;

  for (const t of visibleMapTracks.value) {
    if (
      t.max_lat < mapBounds.getSouth() ||
      t.min_lat > mapBounds.getNorth() ||
      t.max_lon < mapBounds.getWest() ||
      t.min_lon > mapBounds.getEast()
    ) {
      continue;
    }
    const segments = normalizePreviewSegments(t.preview_coords);
    if (segments.length === 0) continue;

    for (const coords of segments) {
      for (let i = 0; i < coords.length - 1; i++) {
        const aLat = coords[i][0];
        const aLon = coords[i][1];
        const bLat = coords[i + 1][0];
        const bLon = coords[i + 1][1];

        const pA = mainMapInstance.latLngToContainerPoint([aLat, aLon]);
        const pB = mainMapInstance.latLngToContainerPoint([bLat, bLon]);

        const dx = pB.x - pA.x;
        const dy = pB.y - pA.y;
        const lenSq = dx * dx + dy * dy;
        const frac =
          lenSq > 0
            ? Math.max(0, Math.min(1, ((clickPt.x - pA.x) * dx + (clickPt.y - pA.y) * dy) / lenSq))
            : 0;
        const projX = pA.x + frac * dx;
        const projY = pA.y + frac * dy;
        const pxDist = Math.hypot(clickPt.x - projX, clickPt.y - projY);

        if (pxDist < bestPxDist) {
          bestPxDist = pxDist;
          bestLat = aLat + frac * (bLat - aLat);
          bestLon = aLon + frac * (bLon - aLon);
        }
      }
    }
  }

  if (bestLat === null || bestPxDist > maxSnapPx) {
    // 備援：若放大極細但仍在地理 120m 內也吸附
    let geoBestLat = null;
    let geoBestLon = null;
    let geoBestM = Infinity;
    for (const t of visibleMapTracks.value) {
      const segments = normalizePreviewSegments(t.preview_coords);
      for (const coords of segments) {
        for (const c of coords) {
          if (Math.abs(c[0] - latlng.lat) > 0.002 || Math.abs(c[1] - latlng.lng) > 0.002) continue;
          const d = haversineMeters(latlng.lat, latlng.lng, c[0], c[1]);
          if (d < geoBestM) {
            geoBestM = d;
            geoBestLat = c[0];
            geoBestLon = c[1];
          }
        }
      }
    }
    if (geoBestLat !== null && geoBestM <= 120) {
      return {
        lat: Number(geoBestLat.toFixed(6)),
        lon: Number(geoBestLon.toFixed(6))
      };
    }
    return null;
  }

  return {
    lat: Number(bestLat.toFixed(6)),
    lon: Number(bestLon.toFixed(6))
  };
}

function initMainMap() {
  if (!mainMapRef.value || mainMapInstance) return;
  mainMapInstance = createBaseLeafletMap(mainMapRef.value, [23.85, 121.02], 8);
  baseTracksLayer = L.layerGroup().addTo(mainMapInstance);
  itineraryOverlayLayer = L.layerGroup().addTo(mainMapInstance);
  customPinsLayer = L.layerGroup().addTo(mainMapInstance);
  queryOverlayLayer = L.layerGroup().addTo(mainMapInstance);
  hoverHighlightLayer = L.layerGroup().addTo(mainMapInstance);
  snapCursorLayer = L.layerGroup().addTo(mainMapInstance);
  myLocationLayer = L.layerGroup().addTo(mainMapInstance);

  // 滑鼠移動時自動顯示吸附預覽小圓點（讓使用者直覺看到會吸到 GPX 線上）
  mainMapInstance.on("mousemove", (e) => {
    if (!snapCursorLayer) return;
    snapCursorLayer.clearLayers();
    if (isDraggingPin || tracks.value.length === 0) return;
    const snapped = findSnappedPointOnTracks(e.latlng, 32);
    if (!snapped) return;
    // 只有還沒選起點 A 時顯示綠色預覽；一旦已有 A，後續點擊一律更新終點 B（紅色）
    const nextColor = !pointA.value ? "#059669" : "#dc2626";
    L.circleMarker([snapped.lat, snapped.lon], {
      radius: 6,
      color: "#ffffff",
      weight: 2,
      fillColor: nextColor,
      fillOpacity: 0.9,
      interactive: false
    }).addTo(snapCursorLayer);
  });

  mainMapInstance.on("mouseout", () => {
    if (snapCursorLayer) snapCursorLayer.clearLayers();
  });

  mainMapInstance.on("click", (e) => {
    if (isDraggingPin || Date.now() < justDraggedUntil) return;
    if (tracks.value.length === 0) {
      showToast("請先點擊右側功能列「管理／新增 GPX」匯入至少一條軌跡");
      return;
    }
    const snapped = findSnappedPointOnTracks(e.latlng, 40);
    if (!snapped) {
      showToast("請點擊藍色 GPX 軌跡線附近，系統會自動吸附到路線上");
      return;
    }

    // 只有一開始尚未設定起點 A 時才設為 A；之後每次點擊一律設定／更新終點 B 並立即查詢
    if (!pointA.value) {
      pointA.value = snapped;
      pointB.value = null;
      queryResult.value = null;
      hoveredMatchTrackId.value = "";
      renderQueryOverlay();
    } else {
      pointB.value = snapped;
      renderQueryOverlay();
      runPointQuery();
    }
  });

  if (typeof ResizeObserver !== "undefined" && mainMapRef.value) {
    mainMapResizeObserver = new ResizeObserver(() => {
      mainMapInstance?.invalidateSize({ pan: false });
    });
    mainMapResizeObserver.observe(mainMapRef.value);
  }

  renderBaseTracksLayer(true);
  renderItineraryOverlay();
  renderCustomPinsLayer();
  renderQueryOverlay();
  renderMyLocationLayer();
}

function escapeHtmlText(str) {
  return String(str || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function renderCustomPinsLayer() {
  if (!mainMapInstance || !customPinsLayer) return;
  customPinsLayer.clearLayers();

  for (const pin of customPins.value) {
    const marker = L.marker([pin.lat, pin.lon], {
      icon: L.divIcon({
        className: "seg-custom-pin",
        html: `<div style="
          display: inline-flex;
          align-items: center;
          gap: 4px;
          padding: 3px 8px;
          border-radius: 999px;
          background: #7c3aed;
          color: #ffffff;
          border: 2px solid #ffffff;
          font-size: 11.5px;
          font-weight: 800;
          white-space: nowrap;
          box-shadow: 0 3px 10px rgba(124, 58, 237, 0.42);
          transform: translate(-50%, -100%);
        ">📌 ${escapeHtmlText(pin.label)}</div>`,
        iconSize: [0, 0],
        iconAnchor: [0, 0]
      }),
      zIndexOffset: 700
    });

    const eleLine = pin.eleM !== null ? `<div>海拔：約 <strong>${pin.eleM} m</strong></div>` : "";
    const t97Line = pin.twd97
      ? `<div>TWD97：<code>${pin.twd97.x}, ${pin.twd97.y}</code></div>`
      : "";
    marker.bindPopup(
      `<div style="font-size:12.5px;line-height:1.55;">
        <div style="font-weight:800;color:#5b21b6;margin-bottom:3px;">📌 ${escapeHtmlText(pin.label)}</div>
        ${eleLine}
        <div>WGS84：<code>${pin.lat.toFixed(5)}, ${pin.lon.toFixed(5)}</code></div>
        ${t97Line}
      </div>`
    );
    marker.addTo(customPinsLayer);
  }
}

function renderItineraryOverlay() {
  if (!mainMapInstance || !itineraryOverlayLayer) return;
  itineraryOverlayLayer.clearLayers();
  if (!showItineraryOnMap.value) return;

  let stopNum = 0;
  for (const day of planDays.value) {
    for (const row of day.rows || []) {
      if (row.type === "segment" && Array.isArray(row.sliceCoords) && row.sliceCoords.length >= 2) {
        L.polyline(row.sliceCoords, {
          color: "#ea580c",
          weight: 4.5,
          opacity: 0.85,
          dashArray: "8 6",
          interactive: false
        }).addTo(itineraryOverlayLayer);
      }
      if ((row.type === "start" || row.type === "segment") && row.coord) {
        stopNum += 1;
        const marker = L.marker([row.coord.lat, row.coord.lon], {
          icon: L.divIcon({
            className: "seg-plan-pin",
            html: `<div style="
              width: 22px;
              height: 22px;
              border-radius: 999px;
              background: #ea580c;
              color: #ffffff;
              border: 2px solid #ffffff;
              display: flex;
              align-items: center;
              justify-content: center;
              font-size: 11px;
              font-weight: 800;
              box-shadow: 0 2px 6px rgba(15,23,42,0.3);
            ">${stopNum}</div>`,
            iconSize: [22, 22],
            iconAnchor: [11, 11]
          }),
          interactive: true,
          zIndexOffset: 500
        });
        marker.bindTooltip(`${day.dayLabel} #${stopNum} ${row.name}`, {
          direction: "top",
          offset: [0, -12]
        });
        marker.addTo(itineraryOverlayLayer);
      }
    }
  }
}

function renderMyLocationLayer() {
  if (!mainMapInstance || !myLocationLayer) return;
  myLocationLayer.clearLayers();
  if (!myLocation.value) return;

  const { lat, lon, accuracy } = myLocation.value;
  if (accuracy > 0 && accuracy <= 2000) {
    L.circle([lat, lon], {
      radius: accuracy,
      color: "#2563eb",
      weight: 1,
      opacity: 0.45,
      fillColor: "#3b82f6",
      fillOpacity: 0.14,
      interactive: false
    }).addTo(myLocationLayer);
  }

  L.circleMarker([lat, lon], {
    radius: 7.5,
    color: "#ffffff",
    weight: 3,
    fillColor: "#2563eb",
    fillOpacity: 1,
    interactive: false
  }).addTo(myLocationLayer);
}

function renderBaseTracksLayer(autoFit = false) {
  if (!mainMapInstance || !baseTracksLayer) return;
  baseTracksLayer.clearLayers();

  const allBoundsPts = [];
  for (const t of visibleMapTracks.value) {
    const segments = normalizePreviewSegments(t.preview_coords);
    if (segments.length === 0) continue;
    const isFocused = focusedTrackId.value === t.id;
    L.polyline(segments, {
      color: isFocused ? "#0284c7" : "#2563eb",
      weight: isFocused ? 4.5 : 3.5,
      opacity: isFocused ? 0.85 : 0.45
    }).addTo(baseTracksLayer);
    for (const seg of segments) {
      for (const pt of seg) {
        allBoundsPts.push(pt);
      }
    }
  }

  if (autoFit && allBoundsPts.length >= 2) {
    mainMapInstance.fitBounds(L.latLngBounds(allBoundsPts), { padding: [36, 36], maxZoom: 14 });
  }
}

function renderQueryOverlay() {
  if (!mainMapInstance || !queryOverlayLayer) return;
  queryOverlayLayer.clearLayers();
  if (hoverHighlightLayer) hoverHighlightLayer.clearLayers();

  if (queryResult.value?.found) {
    for (const m of queryResult.value.matches || []) {
      if (Array.isArray(m.slice_coords) && m.slice_coords.length >= 2) {
        L.polyline(m.slice_coords, {
          color: "#0ea5e9",
          weight: 3.5,
          opacity: 0.45,
          interactive: false
        }).addTo(queryOverlayLayer);
      }
    }
    const rep = queryResult.value.representative_coords;
    if (Array.isArray(rep) && rep.length >= 2) {
      L.polyline(rep, {
        color: "#059669",
        weight: 5.5,
        opacity: 0.94,
        interactive: false
      }).addTo(queryOverlayLayer);
    }
  }

  const attachDraggablePin = (which, pt, letter, color, tip) => {
    const marker = L.marker([pt.lat, pt.lon], {
      icon: createPinMarkerIcon(letter, color, true),
      draggable: true,
      autoPan: true,
      zIndexOffset: 800
    });
    marker.bindTooltip(tip, { direction: "top", offset: [0, -32] });

    marker.on("click", (ev) => {
      L.DomEvent.stopPropagation(ev);
    });

    marker.on("dragstart", () => {
      isDraggingPin = true;
      if (snapCursorLayer) snapCursorLayer.clearLayers();
    });

    marker.on("drag", () => {
      const cur = marker.getLatLng();
      const snapped = findSnappedPointOnTracks(cur, 48);
      if (snapped) {
        marker.setLatLng([snapped.lat, snapped.lon]);
      }
    });

    marker.on("dragend", () => {
      isDraggingPin = false;
      justDraggedUntil = Date.now() + 260;
      const cur = marker.getLatLng();
      const snapped =
        findSnappedPointOnTracks(cur, 55) ||
        snapGeoToNearestTrack(cur.lat, cur.lng, 250);

      if (!snapped) {
        renderQueryOverlay();
        showToast("請將點位拖曳至藍色 GPX 軌跡線附近");
        return;
      }

      const nextPt = { lat: snapped.lat, lon: snapped.lon };
      if (which === "A") {
        pointA.value = nextPt;
      } else {
        pointB.value = nextPt;
      }
      renderQueryOverlay();
      if (pointA.value && pointB.value) {
        runPointQuery();
      }
    });

    marker.addTo(queryOverlayLayer);
  };

  if (pointA.value) {
    attachDraggablePin("A", pointA.value, "A", "#059669", "按住拖曳調整起點 A");
  }

  if (pointB.value) {
    attachDraggablePin("B", pointB.value, "B", "#dc2626", "按住拖曳調整終點 B");
  }
}

function renderHoverMatch() {
  if (!hoverHighlightLayer) return;
  hoverHighlightLayer.clearLayers();
  if (!hoveredMatchTrackId.value || !queryResult.value?.matches) return;
  const match = queryResult.value.matches.find((m) => m.track_id === hoveredMatchTrackId.value);
  if (!match || !Array.isArray(match.slice_coords) || match.slice_coords.length < 2) return;
  L.polyline(match.slice_coords, {
    color: "#f59e0b",
    weight: 6.5,
    opacity: 0.95,
    interactive: false
  }).addTo(hoverHighlightLayer);
}

// --- 整合彈窗共用路線預覽地圖 ---
function initModalPreviewMap() {
  if (!modalPreviewMapRef.value || modalPreviewMap) return;
  modalPreviewMap = createBaseLeafletMap(modalPreviewMapRef.value, [23.85, 121.02], 8);
  modalPreviewLayer = L.layerGroup().addTo(modalPreviewMap);
}

function destroyModalPreviewMap() {
  if (modalPreviewMap) {
    modalPreviewMap.remove();
    modalPreviewMap = null;
    modalPreviewLayer = null;
  }
}

function renderModalPreviewMap() {
  if (!modalPreviewMap || !modalPreviewLayer) return;
  modalPreviewMap.invalidateSize();
  modalPreviewLayer.clearLayers();

  const rawCoords =
    gpxModalMode.value === "upload"
      ? activePendingItem.value?.cleaned?.previewCoords
      : selectedManageTrack.value?.preview_coords;

  const segments = normalizePreviewSegments(rawCoords);
  if (segments.length === 0) return;

  L.polyline(segments, {
    color: "#0284c7",
    weight: 4,
    opacity: 0.92
  }).addTo(modalPreviewLayer);

  const firstPt = segments[0][0];
  const lastSeg = segments[segments.length - 1];
  const lastPt = lastSeg[lastSeg.length - 1];

  L.marker(firstPt, {
    icon: createPinMarkerIcon("起", "#059669"),
    interactive: false
  }).addTo(modalPreviewLayer);

  L.marker(lastPt, {
    icon: createPinMarkerIcon("終", "#dc2626"),
    interactive: false
  }).addTo(modalPreviewLayer);

  const flatPts = segments.flat();
  if (flatPts.length >= 2) {
    modalPreviewMap.fitBounds(L.latLngBounds(flatPts), { padding: [30, 30], maxZoom: 15 });
  }
}

// ----- Watchers -----
watch(jumpTrackId, (id) => {
  if (id) jumpToTrackOnMainMap(id, true);
});

watch(mapRouteTagFilter, () => {
  jumpTrackId.value = "";
  focusedTrackId.value = "";
  renderBaseTracksLayer(true);
});

watch(routeTagStats, (stats) => {
  const validNames = new Set(stats.map((s) => s.name));
  if (mapRouteTagFilter.value && !validNames.has(mapRouteTagFilter.value)) {
    mapRouteTagFilter.value = "";
  }
  if (manageRouteTagFilter.value && !validNames.has(manageRouteTagFilter.value)) {
    manageRouteTagFilter.value = "";
  }
});

watch(hoveredMatchTrackId, () => {
  renderHoverMatch();
});

watch(activePendingId, () => {
  if (isGpxModalOpen.value && gpxModalMode.value === "upload") renderModalPreviewMap();
});

watch(selectedManageTrack, () => {
  if (isGpxModalOpen.value && gpxModalMode.value === "manage") renderModalPreviewMap();
});

watch(showItineraryOnMap, () => {
  renderItineraryOverlay();
});

watch(
  activePlanDayRatios,
  (list) => {
    if (!list.length) {
      draftRatioId.value = "";
    } else if (!list.some((r) => r.id === draftRatioId.value)) {
      draftRatioId.value = list[0].id;
    }
  },
  { immediate: true }
);

watch(queryResult, (res) => {
  if (res?.found && res.summary) {
    draftCustomMins.value = Math.round(Number(res.summary.median_moving_mins) || 0);
    if (draftPaceBasis.value === "custom") {
      draftPaceBasis.value = "median";
    } else if (res.sample_count < 2 && draftPaceBasis.value !== "median") {
      draftPaceBasis.value = "median";
    }
  }
});

watch(draftPaceBasis, (mode) => {
  if (mode === "custom" && !(Number(draftCustomMins.value) > 0) && queryResult.value?.summary) {
    draftCustomMins.value = Math.round(Number(queryResult.value.summary.median_moving_mins) || 0);
  }
});

watch(planDaysEndSignature, () => {
  syncPlanAutoStartRows();
});

watch(activePlanDayIdx, () => {
  const firstRatio = activePlanDay.value?.ratios?.[0];
  draftRatioId.value = firstRatio ? firstRatio.id : "";
  const lastStop = getLastStopRowInDay(activePlanDay.value);
  if (lastStop?.name) {
    draftFromName.value = lastStop.name;
    if (lastStop.coord) {
      pointA.value = { lat: lastStop.coord.lat, lon: lastStop.coord.lon };
      pointB.value = null;
      queryResult.value = null;
      hoveredMatchTrackId.value = "";
      renderQueryOverlay();
    }
  }
});

watch(
  [planTripName, planStartDate, planDays, currentCloudPlan],
  () => {
    savePlanDraftToStorage();
  },
  { deep: true }
);

onMounted(async () => {
  restorePlanDraftFromStorage();
  syncPlanAutoStartRows();
  backfillMissingElevations();
  await Promise.all([fetchTracks(), fetchCloudPlanRecords()]);
  await nextTick();
  initMainMap();
  if (planTripStats.value.segmentCount > 0) {
    syncPointAFromPlanTail(false);
  }
});

onBeforeUnmount(() => {
  if (toastTimer) clearTimeout(toastTimer);
  stopLocationWatch(true);
  if (mainMapResizeObserver) {
    mainMapResizeObserver.disconnect();
    mainMapResizeObserver = null;
  }
  if (mainMapInstance) {
    mainMapInstance.remove();
    mainMapInstance = null;
  }
  destroyModalPreviewMap();
});
</script>

<template>
  <div class="seg-page">
    <!-- 頁首（主要操作已統一收整至右側固定垂直置中功能列） -->
    <header class="seg-header">
      <div class="seg-header-copy">
        <div class="seg-header-top">
          <h1 class="seg-title">路段時間預測資料庫</h1>
          <FeatureHelpModal guide-key="segments" />
          <span v-if="currentCloudPlan" class="cloud-active-badge">
            ☁️ 雲端紀錄・{{ currentCloudPlan.author_name }}（{{ currentCloudPlan.updated_at }}）
          </span>
          <button
            v-if="currentCloudPlan"
            type="button"
            class="btn-header-new"
            @click="startNewPlan"
          >
            ＋ 開新行程
          </button>
        </div>
        <p class="seg-subtitle">
          一開始先點選起點 A 與終點 B，之後只要一直點選下一個目標點 B 即可連續接龍排程，支援雲端共享持續編輯與匯出含公式 Excel。
        </p>
      </div>
    </header>

    <!-- 錯誤提示 -->
    <div v-if="errorMessage" class="seg-alert error">
      <span>{{ errorMessage }}</span>
      <button type="button" class="alert-close" @click="errorMessage = ''">✕</button>
    </div>

    <!-- 主工作區：桌機左右並排（左地圖、右路段資訊），手機自動改上下 -->
    <div class="seg-workspace">
      <!-- 左側：互動地圖 -->
      <section ref="mapPanelRef" class="seg-card map-panel">
        <div class="map-toolbar">
          <div class="map-toolbar-actions">
            <RouteTagDropdown
              v-if="routeTagStats.length > 0"
              v-model="mapRouteTagFilter"
              :tags="routeTagStats"
              :total-count="tracks.length"
              placeholder="全部山域／路線"
            />
            <select v-model="jumpTrackId" class="seg-input jump-select" aria-label="定位到已上傳軌跡">
              <option value="">定位到軌跡...</option>
              <option v-for="t in visibleMapTracks" :key="t.id" :value="t.id">
                {{ t.title }}（{{ t.total_distance_km }}km）
              </option>
            </select>
            <button
              type="button"
              class="btn-secondary btn-compact"
              :class="{ 'btn-gps-active': isWatchingLocation || isLocating }"
              :title="isWatchingLocation ? '點擊停止即時定位' : '開啟 GPS 定位目前位置'"
              @click="toggleMyLocation"
            >
              {{ isLocating ? "定位中..." : isWatchingLocation ? "📍 追蹤中" : "📍 定位" }}
            </button>
            <button
              type="button"
              class="btn-secondary btn-compact"
              :disabled="!pointA || !pointB || isQuerying"
              @click="swapDirection"
            >
              ⇅ 互換方向
            </button>
            <button
              type="button"
              class="btn-secondary btn-compact"
              :disabled="!pointA"
              @click="clearPickedPoints"
            >
              重選起點 A
            </button>
          </div>

          <!-- 輸入座標在地圖插旗標記（支援 WGS84 / TWD97 / 度分秒） -->
          <form class="coord-pin-bar" @submit.prevent="addCustomCoordPin">
            <input
              v-model="coordPinInput"
              type="text"
              class="seg-input coord-pin-input"
              placeholder="輸入座標標記（WGS84 / TWD97 / 度分秒，如 24.367, 121.438）"
              aria-label="輸入座標在地圖上產生標記"
              @input="coordPinError = ''"
            />
            <input
              v-model="coordPinLabel"
              type="text"
              class="seg-input coord-pin-label-input"
              maxlength="24"
              placeholder="標記名稱（選填）"
              aria-label="座標標記名稱"
            />
            <button
              type="submit"
              class="btn-pin-add"
              :disabled="!coordPinInput.trim()"
            >
              📌 標記座標
            </button>
          </form>
          <div v-if="coordPinError" class="coord-pin-error">{{ coordPinError }}</div>
        </div>

        <div ref="mainMapRef" class="leaflet-main"></div>

        <!-- 已標記的參考座標清單（可定位、直接設為 A/B 或移除） -->
        <div v-if="customPins.length > 0" class="custom-pins-strip">
          <div
            v-for="pin in customPins"
            :key="pin.id"
            class="custom-pin-chip"
          >
            <button
              type="button"
              class="cp-focus-btn"
              :title="`${pin.lat.toFixed(5)}, ${pin.lon.toFixed(5)}`"
              @click="focusCustomPin(pin)"
            >
              📌 {{ pin.label }}<span v-if="pin.eleM !== null" class="cp-ele"> ({{ pin.eleM }}m)</span>
            </button>
            <button
              type="button"
              class="cp-op-btn"
              title="吸附至附近軌跡並設為起點 A"
              @click="applyCustomPinAsPoint(pin, 'A')"
            >
              設A
            </button>
            <button
              v-if="pointA"
              type="button"
              class="cp-op-btn"
              title="吸附至附近軌跡並設為終點 B"
              @click="applyCustomPinAsPoint(pin, 'B')"
            >
              設B
            </button>
            <button
              type="button"
              class="cp-del-btn"
              title="移除標記"
              @click="removeCustomPin(pin.id)"
            >
              ✕
            </button>
          </div>
          <button
            v-if="customPins.length >= 2"
            type="button"
            class="cp-clear-all"
            @click="clearAllCustomPins"
          >
            清除全部標記
          </button>
        </div>

        <div class="map-legend-row">
          <span class="legend-chip"><i class="sw sw-blue"></i>眾包實測軌跡（點附近自動吸附）</span>
          <span class="legend-chip"><i class="sw sw-green"></i>本次查詢路段（A → B）</span>
          <label v-if="planTripStats.segmentCount > 0" class="legend-chip legend-toggle">
            <input v-model="showItineraryOnMap" type="checkbox" />
            <i class="sw sw-orange"></i>顯示已排行程路線（{{ planTripStats.segmentCount }} 段）
          </label>
          <span v-if="customPins.length > 0" class="legend-chip"><i class="sw-dot-pin"></i>自訂座標標記</span>
          <span v-if="myLocation" class="legend-chip"><i class="sw-dot-gps"></i>目前 GPS 位置</span>
        </div>
      </section>

      <!-- 右側：路段預測資訊 -->
      <aside class="seg-card info-panel">
        <div class="info-panel-head">
          <h2>路段預測資訊</h2>
          <span v-if="queryResult?.found" class="sample-count-badge">
            命中 {{ queryResult.sample_count }} 筆樣本
          </span>
        </div>

        <!-- GPS 快捷操作列：行進中一鍵將目前位置設為起點 A，立即看走到目標 B 剩餘時間 -->
        <div v-if="tracks.length > 0" class="gps-quick-bar">
          <div class="gps-quick-info">
            <span class="gps-status-dot" :class="{ on: Boolean(myLocation) }"></span>
            <span v-if="myLocation">
              已定位（精度 ±{{ myLocation.accuracy }}m）
            </span>
            <span v-else class="cell-muted">開啟 GPS 可直接算「目前位置 → 目標」剩餘時間</span>
          </div>
          <div class="gps-quick-btns">
            <button
              v-if="myLocation"
              type="button"
              class="btn-ghost-sm"
              @click="centerOnMyLocation"
            >
              回到我
            </button>
            <button
              type="button"
              class="btn-secondary btn-xs"
              :disabled="isLocating"
              @click="useMyLocationAsStart"
            >
              {{ myLocation ? "以目前位置為起點 A" : "📍 定位並設為起點 A" }}
            </button>
          </div>
        </div>

        <!-- 狀態 0：載入中 -->
        <div v-if="isLoading" class="info-placeholder">
          載入軌跡資料庫中...
        </div>

        <!-- 狀態 1：資料庫為空 -->
        <div v-else-if="tracks.length === 0" class="info-placeholder">
          <p class="ph-title">目前尚無任何 GPX 軌跡</p>
          <p class="ph-desc">
            {{
              isGuest
                ? "目前尚未收錄任何實測 GPX 軌跡，待會員上傳後即可查詢。"
                : "點擊「新增 GPX 資料」匯入第一份完整爬山或溪降軌跡，即可在地圖上點選任意兩點預測行走時間。"
            }}
          </p>
          <button
            v-if="!isGuest"
            type="button"
            class="btn-primary"
            @click="openGpxModal('upload')"
          >
            ＋ 新增第一份 GPX 資料
          </button>
        </div>

        <!-- 狀態 2：尚未選滿兩點 -->
        <div v-else-if="!pointA || !pointB" class="info-guide-box">
          <div class="pick-status-list">
            <div class="pick-status-item" :class="{ done: Boolean(pointA) }">
              <span class="pick-dot dot-a">A</span>
              <div class="pick-copy">
                <strong>起點 A</strong>
                <span v-if="pointA" class="mono-coord">
                  {{ pointA.lat.toFixed(5) }}, {{ pointA.lon.toFixed(5) }}
                </span>
                <span v-else class="cell-muted">請在左側藍色軌跡附近點擊</span>
              </div>
            </div>
            <div class="pick-status-item" :class="{ done: Boolean(pointB) }">
              <span class="pick-dot dot-b">B</span>
              <div class="pick-copy">
                <strong>終點 B</strong>
                <span v-if="pointB" class="mono-coord">
                  {{ pointB.lat.toFixed(5) }}, {{ pointB.lon.toFixed(5) }}
                </span>
                <span v-else class="cell-muted">
                  {{ pointA ? "請再點擊終點位置，將立刻試算" : "選完起點後再點終點" }}
                </span>
              </div>
            </div>
          </div>

          <div class="guide-tip">
            操作流程：只有一開始需要點選起點 A，之後每次點擊地圖都會直接設定／更新終點 B 並即時試算；加入行程後原本的 B 會自動成為新起點 A，只要持續點下一個 B 就能一路排完（若要換全新起點，可按上方「重選起點 A」或直接拖曳 A 圓點）。
          </div>
        </div>

        <!-- 狀態 3：查詢中 -->
        <div v-else-if="isQuerying" class="info-placeholder">
          正在比對經過 A → B 的實測軌跡...
        </div>

        <!-- 狀態 4：命中預測結果 -->
        <div v-else-if="queryResult && queryResult.found" class="info-result">
          <div class="hero-time-card">
            <span class="ht-label">預估時間（中位數）</span>
            <strong class="ht-value">
              {{ formatDurationMins(queryResult.summary.median_moving_mins) }}
            </strong>
            <span
              v-if="queryResult.sample_count >= 2"
              class="ht-range"
              title="排除最極端快慢兩端後，中間 50% 山友的實際耗時範圍"
            >
              常見時間區間：{{ formatDurationMins(queryResult.summary.p25_moving_mins) }} ～
              {{ formatDurationMins(queryResult.summary.p75_moving_mins) }}
            </span>
            <span v-if="queryResult.sample_count >= 2" class="ht-minmax">
              最快 {{ formatDurationMins(queryResult.summary.min_moving_mins) }} ／ 最慢
              {{ formatDurationMins(queryResult.summary.max_moving_mins) }}
            </span>
            <span v-if="queryResult.sample_count < 3" class="ht-low-sample">
              目前僅有 {{ queryResult.sample_count }} 筆樣本，較受單一山友腳程影響；累積越多筆預測越準確。
            </span>
          </div>

          <div class="metric-tri-grid">
            <div class="metric-tile">
              <span class="mt-label">實測距離</span>
              <strong class="mt-val">{{ queryResult.summary.median_distance_km }} km</strong>
            </div>
            <div class="metric-tile">
              <span class="mt-label">累積爬升</span>
              <strong class="mt-val">+{{ queryResult.summary.median_ascent_m }} m</strong>
            </div>
            <div class="metric-tile">
              <span class="mt-label">累積下降</span>
              <strong class="mt-val">-{{ queryResult.summary.median_descent_m }} m</strong>
            </div>
          </div>

          <div
            v-if="queryResult.summary.from_ele_m != null && queryResult.summary.to_ele_m != null"
            class="ele-ref-strip"
          >
            <span>
              ⛰️ 海拔參考：A <strong>{{ queryResult.summary.from_ele_m }} m</strong> → B
              <strong>{{ queryResult.summary.to_ele_m }} m</strong>
              （淨高差
              {{
                queryResult.summary.to_ele_m - queryResult.summary.from_ele_m >= 0 ? "+" : ""
              }}{{ queryResult.summary.to_ele_m - queryResult.summary.from_ele_m }} m）
            </span>
          </div>

          <!-- 加入行程時間表快捷卡 -->
          <div class="add-to-plan-card">
            <div class="atp-head">
              <strong>＋ 加入行程時間表</strong>
              <span class="atp-day-pill">→ {{ activePlanDay.dayLabel }}</span>
            </div>

            <div v-if="!needsFromNameInput && activePlanLastStop" class="atp-auto-from">
              起點 A：<strong>{{ activePlanLastStop.name }}</strong>（自動延續，無需再填）
            </div>

            <div class="atp-grid">
              <label v-if="needsFromNameInput" class="atp-field">
                <span>起點名稱（A）</span>
                <input
                  v-model="draftFromName"
                  type="text"
                  class="seg-input atp-input"
                  placeholder="例如：登山口"
                />
              </label>
              <label :class="['atp-field', { 'atp-field-full': !needsFromNameInput }]">
                <span>終點地標（B）</span>
                <input
                  v-model="draftToName"
                  type="text"
                  class="seg-input atp-input"
                  placeholder="例如：排雲山莊、三叉營地"
                  @keyup.enter="addCurrentSegmentToPlan(true)"
                />
              </label>
              <label class="atp-field">
                <span>時間基準</span>
                <select v-model="draftPaceBasis" class="seg-input atp-input">
                  <option value="median">
                    中位數（{{ Math.round(queryResult.summary.median_moving_mins) }} 分）
                  </option>
                  <option
                    v-if="queryResult.sample_count >= 2"
                    value="p25"
                  >
                    偏快 P25（{{ Math.round(queryResult.summary.p25_moving_mins) }} 分）
                  </option>
                  <option
                    v-if="queryResult.sample_count >= 2"
                    value="p75"
                  >
                    偏慢 P75（{{ Math.round(queryResult.summary.p75_moving_mins) }} 分）
                  </option>
                  <option value="custom">手動輸入時間</option>
                </select>
              </label>
              <label class="atp-field">
                <span>套用倍率（本日）</span>
                <select v-model="draftRatioId" class="seg-input atp-input">
                  <option
                    v-for="rt in activePlanDayRatios"
                    :key="rt.id"
                    :value="rt.id"
                  >
                    {{ rt.label }}（{{ rt.value }}×）
                  </option>
                </select>
              </label>
              <label v-if="draftPaceBasis === 'custom'" class="atp-field">
                <span>手動時間（分）</span>
                <input
                  v-model.number="draftCustomMins"
                  type="number"
                  min="0"
                  step="1"
                  class="seg-input atp-input"
                  placeholder="例如：30"
                  @keyup.enter="addCurrentSegmentToPlan(true)"
                />
              </label>
              <label v-if="draftPaceBasis !== 'custom'" class="atp-field atp-field-full">
                <span>全域時間倍率（持續套用於之後每一段）</span>
                <div class="atp-factor-row">
                  <input
                    v-model.number="draftTimeFactor"
                    type="number"
                    min="0.1"
                    max="10"
                    step="0.1"
                    class="seg-input atp-input atp-factor-input"
                    @keyup.enter="addCurrentSegmentToPlan(true)"
                  />
                  <span class="atp-factor-preview">
                    × {{ draftRawBasisMins }} 分 ＝ <strong>{{ draftSelectedBaseMins }} 分</strong>
                  </span>
                </div>
              </label>
            </div>

            <div class="atp-actions">
              <button
                type="button"
                class="btn-primary btn-compact atp-btn-main"
                @click="addCurrentSegmentToPlan(true)"
              >
                ＋ 加入 {{ activePlanDay.dayLabel }} 行程（{{ draftSelectedBaseMins }} 分）
              </button>
            </div>
          </div>
        </div>

        <!-- 狀態 5：未命中 -->
        <div v-else-if="queryResult && !queryResult.found" class="info-placeholder">
          <p class="ph-title">這兩點之間尚無 A → B 方向的實測軌跡</p>
          <p class="ph-desc">
            可能是這兩點屬於不同軌跡，或現有紀錄是反方向行走。
          </p>
          <div class="empty-result-btns">
            <button
              v-if="queryResult.reverse_count > 0"
              type="button"
              class="btn-primary"
              @click="swapDirection"
            >
              反方向有 {{ queryResult.reverse_count }} 筆！點此互換方向
            </button>
            <button type="button" class="btn-secondary" @click="clearPickedPoints">
              重新選點
            </button>
          </div>
        </div>
      </aside>
    </div>

    <!-- ===============================================================
         多日實測行程時間表規劃區（類似百岳上河行程規劃與 Excel 試算）
         =============================================================== -->
    <section ref="planSectionRef" class="seg-card plan-section">
      <div class="plan-header">
        <div>
          <h2 class="plan-title">多日行程時間表規劃</h2>
          <p class="plan-sub">
            透過右側功能列可隨時儲存／更新至雲端、載入共享行程持續編輯、匯入／下載 .json、複製文字或匯出含動態公式 Excel。
          </p>
        </div>
      </div>

      <!-- 行程總覽統計四格 -->
      <div class="plan-stats-grid">
        <div class="plan-stat-pill">
          <span class="ps-label">天數 / 路段數</span>
          <strong>{{ planTripStats.dayCount }} 天 · {{ planTripStats.segmentCount }} 段</strong>
        </div>
        <div class="plan-stat-pill highlight">
          <span class="ps-label">總換算步程（不含休息）</span>
          <strong>{{ formatDurationMins(planTripStats.totalWalkingMins) }}</strong>
          <span v-if="planTripStats.totalBaseMins > 0" class="ps-sub">
            原始實測 {{ formatDurationMins(planTripStats.totalBaseMins) }}
          </span>
        </div>
        <div class="plan-stat-pill">
          <span class="ps-label">總實測距離</span>
          <strong>{{ planTripStats.totalDistanceKm }} km</strong>
        </div>
        <div class="plan-stat-pill">
          <span class="ps-label">總累積爬升 / 下降</span>
          <strong>+{{ planTripStats.totalAscentM }}m / -{{ planTripStats.totalDescentM }}m</strong>
        </div>
      </div>

      <!-- 行程名稱、出發日期與天數操作列 -->
      <div class="plan-meta-bar">
        <label class="plan-meta-field plan-name-field">
          <span>行程名稱</span>
          <input
            v-model="planTripName"
            type="text"
            class="seg-input"
            placeholder="例如：能高安東軍實測五日行程"
          />
        </label>
        <label class="plan-meta-field plan-date-field">
          <span>D1 出發日期（選填）</span>
          <input
            v-model="planStartDate"
            type="date"
            class="seg-input"
          />
        </label>
      </div>

      <!-- 天數切換列 -->
      <div class="plan-day-bar">
        <div class="plan-day-tabs">
          <button
            v-for="(day, dIdx) in planDays"
            :key="day.id"
            type="button"
            class="plan-day-tab"
            :class="{ active: dIdx === activePlanDayIdx }"
            @click="activePlanDayIdx = dIdx"
          >
            <span v-if="dIdx === activePlanDayIdx" class="plan-day-dot"></span>
            <span>{{ day.dayLabel }}</span>
            <span v-if="getPlanDayDateText(dIdx)" class="plan-tab-date">
              {{ getPlanDayDateText(dIdx) }}
            </span>
          </button>

          <button
            v-if="!hasPlanDayZero"
            type="button"
            class="btn-secondary btn-xs"
            @click="addPlanDayZero"
          >
            ＋ D0 交通
          </button>
          <button
            type="button"
            class="btn-secondary btn-xs"
            @click="addBlankPlanDay"
          >
            ＋ 新增一天
          </button>
        </div>
      </div>

      <!-- 快捷插入其他活動／休息／車程（加入目前編輯天數，不中斷地圖接龍） -->
      <div class="plan-custom-strip">
        <div class="pcs-presets">
          <span class="pcs-label">插入活動至 {{ activePlanDay.dayLabel }}：</span>
          <button
            v-for="preset in PLAN_CUSTOM_PRESETS"
            :key="preset.label"
            type="button"
            class="pcs-chip"
            :class="preset.kind === 'transit' ? 'pcs-transit' : 'pcs-rest'"
            @click="appendPlanCustomActivity(preset.name, preset.minutes, preset.kind)"
          >
            ＋{{ preset.label }}
          </button>
        </div>

        <form class="pcs-form" @submit.prevent="submitCustomActivityForm">
          <input
            v-model="customActivityForm.name"
            type="text"
            class="seg-input pcs-name"
            placeholder="自訂活動（如：水源取水、接駁車）"
          />
          <input
            v-model.number="customActivityForm.minutes"
            type="number"
            min="0"
            step="5"
            class="seg-input pcs-mins"
            placeholder="分鐘"
          />
          <select v-model="customActivityForm.kind" class="seg-input pcs-kind">
            <option value="rest">休息／活動</option>
            <option value="transit">車程／交通</option>
          </select>
          <input
            v-model="customActivityForm.note"
            type="text"
            class="seg-input pcs-note"
            placeholder="備註（選填）"
          />
          <button
            type="submit"
            class="btn-secondary btn-compact"
            :disabled="!customActivityForm.name.trim()"
          >
            加入
          </button>
        </form>
      </div>

      <!-- 每日行程明細卡片清單 -->
      <div class="plan-days-stack">
        <div
          v-for="(day, dIdx) in computedPlanDays"
          :key="day.id"
          :data-plan-day-id="day.id"
          class="plan-day-card"
          :class="{ 'is-active': dIdx === activePlanDayIdx }"
        >
          <!-- 每日卡片標題列 -->
          <div class="pdc-header" @click="activePlanDayIdx = dIdx">
            <div class="pdc-title-left">
              <span class="pdc-day-badge">
                {{ day.dayLabel }}
                <template v-if="day.dateText"> {{ day.dateText }}</template>
              </span>
              <input
                v-model="planDays[dIdx].sectionLabel"
                type="text"
                class="seg-input pdc-section-input"
                placeholder="上山 / 縱走 / 下山"
                @click.stop
              />
              <label class="pdc-time-field" @click.stop>
                <span>出發時間</span>
                <input
                  v-model="planDays[dIdx].startTime"
                  type="time"
                  class="seg-input pdc-time-input"
                />
              </label>
            </div>

            <button
              type="button"
              class="btn-ghost-sm"
              :title="planDays.length <= 1 ? '清空本日行程' : '刪除此天'"
              :disabled="planDays.length <= 1 && day.rows.length === 0"
              @click.stop="removePlanDay(dIdx)"
            >
              ✕
            </button>
          </div>

          <!-- 每日獨立倍率管理列 -->
          <div class="pdc-ratios-strip" @click="activePlanDayIdx = dIdx">
            <span class="pdc-ratios-label">本日倍率：</span>
            <div
              v-for="(ratio, rIdx) in planDays[dIdx].ratios"
              :key="ratio.id"
              class="pdc-ratio-box"
              :class="getPlanRatioTone(rIdx)"
            >
              <input
                v-model="ratio.label"
                type="text"
                class="pdc-ratio-name"
                placeholder="名稱"
                @click.stop
              />
              <input
                v-model.number="ratio.value"
                type="number"
                step="0.05"
                min="0.1"
                max="3"
                class="pdc-ratio-val"
                @click.stop
              />
              <span class="pdc-ratio-unit">×</span>
              <button
                v-if="planDays[dIdx].ratios.length > 1"
                type="button"
                class="pdc-ratio-del"
                title="刪除此倍率"
                @click.stop="removePlanRatio(dIdx, rIdx)"
              >
                ✕
              </button>
            </div>

            <div
              v-if="addingPlanRatioDayId === day.id"
              class="pdc-add-ratio-form"
              @click.stop
            >
              <input
                v-model="newPlanRatioForm.label"
                type="text"
                class="seg-input pdc-add-name"
                placeholder="如：慢行"
                @keyup.enter="confirmAddPlanRatio(dIdx)"
              />
              <input
                v-model.number="newPlanRatioForm.value"
                type="number"
                step="0.05"
                min="0.1"
                max="3"
                class="seg-input pdc-add-val"
                @keyup.enter="confirmAddPlanRatio(dIdx)"
              />
              <button
                type="button"
                class="btn-primary btn-xs"
                :disabled="!newPlanRatioForm.label.trim() || !(newPlanRatioForm.value > 0)"
                @click="confirmAddPlanRatio(dIdx)"
              >
                確定
              </button>
              <button
                type="button"
                class="btn-ghost-sm"
                @click="addingPlanRatioDayId = ''"
              >
                取消
              </button>
            </div>

            <button
              v-else
              type="button"
              class="btn-ghost-sm"
              @click.stop="startAddPlanRatio(day.id)"
            >
              ＋ 新增倍率
            </button>
          </div>

          <!-- 每日明細表 -->
          <div class="pdc-table-wrap">
            <table class="pdc-table">
              <thead>
                <tr>
                  <th class="col-note">備註</th>
                  <th class="col-name">地標／活動</th>
                  <th class="col-mode">類型／倍率</th>
                  <th class="col-num">實測(分)</th>
                  <th class="col-num">換算(分)</th>
                  <th class="col-num">距離(km)</th>
                  <th class="col-elev">爬升 / 下降(m)</th>
                  <th class="col-time">預計時間</th>
                  <th class="col-ops">操作</th>
                </tr>
              </thead>
              <tbody>
                <tr v-if="day.rows.length === 0">
                  <td colspan="9" class="pdc-empty-cell">
                    此日尚無行程：請在上方地圖點選 A、B 兩點後按「加入行程時間表」，或點上方快捷按鈕插入車程／休息。
                  </td>
                </tr>
                <tr
                  v-for="(row, rIdx) in day.rows"
                  :key="row.id"
                  :class="{
                    'pdc-row-start': row.type === 'start',
                    'pdc-row-custom': row.type === 'custom'
                  }"
                >
                  <td>
                    <input
                      v-model="planDays[dIdx].rows[rIdx].note"
                      type="text"
                      class="pdc-cell-input"
                      placeholder="備註"
                    />
                  </td>
                  <td>
                    <input
                      v-model="planDays[dIdx].rows[rIdx].name"
                      type="text"
                      class="pdc-cell-input pdc-name-input"
                      placeholder="地標或活動名稱"
                    />
                  </td>
                  <td class="pdc-center">
                    <select
                      v-if="row.type === 'segment'"
                      v-model="planDays[dIdx].rows[rIdx].ratioId"
                      class="pdc-ratio-select"
                    >
                      <option
                        v-for="rt in planDays[dIdx].ratios"
                        :key="rt.id"
                        :value="rt.id"
                      >
                        {{ rt.label }} ({{ rt.value }}×)
                      </option>
                    </select>
                    <span v-else-if="row.type === 'start'" class="pdc-mode-tag start">
                      起點
                    </span>
                    <span v-else class="pdc-mode-tag custom">
                      {{ row.kind === "transit" ? "車程" : "其他" }}
                    </span>
                  </td>
                  <td class="pdc-num">
                    <input
                      v-if="row.type === 'segment'"
                      v-model.number="planDays[dIdx].rows[rIdx].baseMins"
                      type="number"
                      min="0"
                      class="pdc-num-input"
                      :title="
                        row.sampleCount >= 2
                          ? `P25～P75：${row.p25Mins}～${row.p75Mins} 分（${row.sampleCount} 筆實測）`
                          : ''
                      "
                    />
                    <span v-else class="cell-muted">—</span>
                  </td>
                  <td class="pdc-num">
                    <strong v-if="row.type === 'segment'" class="pdc-calc-mins">
                      {{ row.effectiveMinutes }}
                    </strong>
                    <input
                      v-else
                      v-model.number="planDays[dIdx].rows[rIdx].customMinutes"
                      type="number"
                      min="0"
                      class="pdc-num-input"
                    />
                  </td>
                  <td class="pdc-num">
                    <input
                      v-if="row.type === 'segment'"
                      v-model.number="planDays[dIdx].rows[rIdx].distanceKm"
                      type="number"
                      min="0"
                      step="0.01"
                      class="pdc-num-input"
                    />
                    <span v-else class="cell-muted">—</span>
                  </td>
                  <td class="pdc-elev">
                    <div v-if="row.type === 'segment'" class="pdc-elev-pair">
                      <span class="elev-plus">+</span>
                      <input
                        v-model.number="planDays[dIdx].rows[rIdx].ascentM"
                        type="number"
                        min="0"
                        class="pdc-elev-input"
                      />
                      <span class="elev-minus">/ -</span>
                      <input
                        v-model.number="planDays[dIdx].rows[rIdx].descentM"
                        type="number"
                        min="0"
                        class="pdc-elev-input"
                      />
                    </div>
                    <span v-else class="cell-muted">—</span>
                  </td>
                  <td class="pdc-time">
                    <span
                      class="pdc-time-badge"
                      :class="{ 'is-start': rIdx === 0 && day.startTime }"
                    >
                      {{ row.estimatedTime || "—" }}
                    </span>
                  </td>
                  <td class="pdc-center">
                    <div class="pdc-row-ops">
                      <button
                        v-if="row.coord"
                        type="button"
                        class="pdc-op-btn pdc-op-coord"
                        :title="getRowCoordTooltip(row)"
                        @click="openRowWaypointModal(row)"
                      >
                        座標
                      </button>
                      <button
                        v-if="row.coord || (row.sliceCoords && row.sliceCoords.length >= 2)"
                        type="button"
                        class="pdc-op-btn"
                        title="上滾到地圖檢視此段"
                        @click="focusPlanRowOnMap(row)"
                      >
                        📍
                      </button>
                      <button
                        type="button"
                        class="pdc-op-btn"
                        title="上移"
                        :disabled="rIdx === 0"
                        @click="movePlanRow(dIdx, rIdx, -1)"
                      >
                        ↑
                      </button>
                      <button
                        type="button"
                        class="pdc-op-btn"
                        title="下移"
                        :disabled="rIdx === day.rows.length - 1"
                        @click="movePlanRow(dIdx, rIdx, 1)"
                      >
                        ↓
                      </button>
                      <button
                        type="button"
                        class="pdc-op-btn pdc-op-del"
                        title="刪除"
                        @click="removePlanRow(dIdx, rIdx)"
                      >
                        ✕
                      </button>
                    </div>
                  </td>
                </tr>
              </tbody>
              <tfoot v-if="day.rows.length > 0">
                <tr class="pdc-foot-row">
                  <td colspan="3" class="pdc-foot-label">{{ day.dayLabel }} 統計</td>
                  <td class="pdc-num">
                    <strong>{{ day.summary.baseMins }} 分</strong>
                  </td>
                  <td class="pdc-num">
                    <strong class="pdc-calc-mins">{{ day.summary.totalMins }} 分</strong>
                  </td>
                  <td class="pdc-num">
                    <strong>{{ day.summary.distanceKm }} km</strong>
                  </td>
                  <td class="pdc-elev">
                    <strong>+{{ day.summary.ascentM }} / -{{ day.summary.descentM }}m</strong>
                  </td>
                  <td colspan="2" class="pdc-foot-duration">
                    步程 {{ formatDurationMins(day.summary.walkingMins) }}
                    <span v-if="day.summary.otherMins > 0">
                      ＋ 其他 {{ formatDurationMins(day.summary.otherMins) }}
                    </span>
                  </td>
                </tr>
              </tfoot>
            </table>
          </div>
        </div>
      </div>
    </section>

    <!-- ===============================================================
         整合彈窗：管理／新增 GPX 軌跡（同一視窗搜尋、移除、上傳並即時地圖預覽）
         =============================================================== -->
    <div
      v-if="isGpxModalOpen"
      class="seg-modal-backdrop"
      @mousedown.self="closeGpxModal"
    >
      <div class="seg-modal-card seg-modal-wide">
        <div class="seg-modal-header">
          <div>
            <h3>{{ isGuest ? "GPX 軌跡瀏覽與下載" : "GPX 軌跡管理與新增" }}</h3>
            <p class="modal-sub">
              {{
                isGuest
                  ? "可搜尋、預覽並下載既有實測軌跡，或在主地圖定位查詢兩點預估時間。"
                  : "可在同一視窗搜尋、檢視、移除既有軌跡，或直接切換新增上傳並於右側預覽路線。"
              }}
            </p>
          </div>
          <button
            type="button"
            class="modal-close-btn"
            :disabled="isUploadingTracks"
            @click="closeGpxModal"
          >
            ✕
          </button>
        </div>

        <div v-if="gpxModalError" class="seg-alert error">
          <span>{{ gpxModalError }}</span>
          <button type="button" class="alert-close" @click="gpxModalError = ''">✕</button>
        </div>

        <div class="modal-split-body">
          <!-- 左：分頁切換（已收錄軌跡 ／ ＋ 新增上傳） -->
          <div class="modal-col-left">
            <div v-if="!isGuest" class="modal-mode-tabs">
              <button
                type="button"
                class="modal-mode-btn"
                :class="{ active: gpxModalMode === 'manage' }"
                @click="switchGpxModalMode('manage')"
              >
                已收錄軌跡（{{ tracks.length }}）
              </button>
              <button
                type="button"
                class="modal-mode-btn"
                :class="{ active: gpxModalMode === 'upload' }"
                @click="switchGpxModalMode('upload')"
              >
                ＋ 新增上傳{{ pendingUploads.length > 0 ? `（${pendingUploads.length}）` : "" }}
              </button>
            </div>

            <!-- 模式 A：已收錄軌跡清單 -->
            <template v-if="gpxModalMode === 'manage'">
              <div class="manage-filter-bar">
                <input
                  v-model="manageSearchKeyword"
                  type="text"
                  class="seg-input"
                  placeholder="搜尋軌跡名稱、檔名、山域標籤、上傳者或備註..."
                />
                <div class="manage-filter-row">
                  <RouteTagDropdown
                    v-if="routeTagStats.length > 0"
                    v-model="manageRouteTagFilter"
                    :tags="routeTagStats"
                    :total-count="tracks.length"
                    placeholder="依路線／山域篩選"
                    full-width
                  />
                  <label v-if="!isGuest" class="mine-toggle">
                    <input v-model="manageMineOnly" type="checkbox" />
                    只看我上傳的
                  </label>
                </div>
              </div>

              <div v-if="filteredManageTracks.length === 0" class="info-placeholder compact">
                <p class="ph-desc">找不到符合條件的 GPX 軌跡。</p>
                <button
                  v-if="!isGuest"
                  type="button"
                  class="btn-primary btn-compact"
                  @click="switchGpxModalMode('upload')"
                >
                  ＋ 立即新增上傳 GPX
                </button>
              </div>

              <div v-else class="manage-list-scroll">
                <div
                  v-for="t in filteredManageTracks"
                  :key="t.id"
                  class="manage-item"
                  :class="{ active: selectedManageTrack?.id === t.id }"
                  @click="selectManageTrack(t)"
                >
                  <div class="mi-top">
                    <strong class="mi-title">{{ t.title }}</strong>
                    <div class="mi-actions">
                      <button
                        v-if="t.can_edit && editingTrackId !== t.id"
                        type="button"
                        class="btn-edit-sm"
                        @click.stop="startEditTrack(t)"
                      >
                        編輯
                      </button>
                      <button
                        type="button"
                        class="btn-download-sm"
                        :disabled="downloadingTrackId === t.id"
                        @click.stop="downloadSegmentTrack(t)"
                      >
                        {{ downloadingTrackId === t.id ? "下載中..." : "下載" }}
                      </button>
                      <button
                        v-if="t.can_edit"
                        type="button"
                        class="btn-danger-sm"
                        @click.stop="deleteTrack(t)"
                      >
                        移除
                      </button>
                    </div>
                  </div>

                  <!-- 上傳者／管理者行內編輯表單（修改路線／山域標籤、名稱與備註） -->
                  <form
                    v-if="editingTrackId === t.id"
                    class="mi-edit-form"
                    @click.stop
                    @submit.prevent="saveTrackEdit(t)"
                  >
                    <input
                      v-model="editTrackForm.title"
                      type="text"
                      maxlength="120"
                      class="seg-input mi-edit-input"
                      placeholder="軌跡名稱 *"
                      :disabled="isSavingTrackEdit"
                    />
                    <div class="mi-edit-row">
                      <input
                        v-model="editTrackForm.route_name"
                        type="text"
                        maxlength="80"
                        list="seg-route-tag-list"
                        class="seg-input mi-edit-input"
                        placeholder="路線／山域標籤（如：南湖群峰）"
                        :disabled="isSavingTrackEdit"
                      />
                      <input
                        v-model="editTrackForm.note"
                        type="text"
                        maxlength="300"
                        class="seg-input mi-edit-input"
                        placeholder="路況備註（選填）"
                        :disabled="isSavingTrackEdit"
                      />
                    </div>
                    <div class="mi-edit-actions">
                      <button
                        type="button"
                        class="btn-ghost-sm"
                        :disabled="isSavingTrackEdit"
                        @click="cancelEditTrack"
                      >
                        取消
                      </button>
                      <button
                        type="submit"
                        class="btn-primary btn-xs"
                        :disabled="isSavingTrackEdit || !editTrackForm.title.trim()"
                      >
                        {{ isSavingTrackEdit ? "儲存中..." : "儲存修改" }}
                      </button>
                    </div>
                  </form>

                  <div class="mi-metrics">
                    <span>{{ t.total_distance_km }} km</span>
                    <span>+{{ t.total_ascent_m }}m / -{{ t.total_descent_m }}m</span>
                    <button
                      v-if="t.route_name"
                      type="button"
                      class="mi-route-pill"
                      title="點擊篩選同一個路線／山域的 GPX"
                      @click.stop="toggleManageRouteTag(t.route_name)"
                    >
                      🏷️ {{ t.route_name }}
                    </button>
                  </div>
                  <div class="mi-sub">
                    <span>{{ t.author_name }}</span>
                    <span v-if="t.recorded_at">· {{ t.recorded_at }}</span>
                    <span v-if="t.source_filename && t.source_filename !== t.title">
                      · {{ t.source_filename }}
                    </span>
                  </div>
                  <div v-if="t.note" class="mi-note">{{ t.note }}</div>
                </div>
              </div>
            </template>

            <!-- 模式 B：新增上傳 GPX -->
            <template v-else>
              <div class="upload-top-tools">
                <button type="button" class="btn-secondary btn-compact" @click="toggleWorkbenchList">
                  {{ showWorkbenchList ? "收合工作台清單" : "從 GPX 軌跡工作台匯入" }}
                </button>
              </div>

              <div v-if="showWorkbenchList" class="workbench-picker">
                <div v-if="isLoadingWorkbench" class="cell-muted">讀取雲端 GPX 中...</div>
                <div v-else-if="workbenchRecords.length === 0" class="cell-muted">
                  GPX 軌跡工作台目前沒有已儲存的紀錄。
                </div>
                <div v-else class="wb-list">
                  <div v-for="rec in workbenchRecords" :key="rec.id" class="wb-item">
                    <div class="wb-info">
                      <strong>{{ rec.title }}</strong>
                      <span class="cell-muted">{{ rec.distance_km }}km · +{{ Math.round(rec.ascent_m) }}m</span>
                    </div>
                    <button
                      type="button"
                      class="btn-secondary btn-compact"
                      :disabled="loadingWorkbenchId === rec.id"
                      @click="previewWorkbenchRecord(rec)"
                    >
                      {{ loadingWorkbenchId === rec.id ? "載入中..." : "帶入預覽" }}
                    </button>
                  </div>
                </div>
              </div>

              <div
                class="upload-dropzone"
                @dragover.prevent
                @drop="handleUploadFilesDrop"
                @click="uploadFileInputRef?.click()"
              >
                <input
                  ref="uploadFileInputRef"
                  type="file"
                  multiple
                  accept=".gpx,application/gpx+xml,application/xml,text/xml"
                  class="hidden-input"
                  @change="handleUploadFilesSelected"
                />
                <div class="drop-title">點擊選擇或拖放 .gpx 檔案（支援多檔）</div>
                <div class="drop-sub">支援從頭錄到尾的原始 GPX，不需手動分段</div>
              </div>

              <div v-if="pendingUploads.length > 0" class="pending-scroll">
                <div
                  v-for="item in pendingUploads"
                  :key="item.id"
                  class="pending-item"
                  :class="{ active: activePendingItem?.id === item.id }"
                  @click="activePendingId = item.id"
                >
                  <div class="pi-head">
                    <input
                      v-model="item.title"
                      type="text"
                      class="seg-input pi-title-input"
                      placeholder="軌跡名稱"
                      @click.stop
                    />
                    <button
                      type="button"
                      class="btn-ghost-sm"
                      title="移除"
                      @click.stop="removePendingUpload(item.id)"
                    >
                      ✕
                    </button>
                  </div>
                  <div class="pi-extra-inputs" @click.stop>
                    <input
                      v-model="item.route_name"
                      type="text"
                      list="seg-route-tag-list"
                      class="seg-input"
                      placeholder="路線／山域（選填）"
                    />
                    <input
                      v-model="item.note"
                      type="text"
                      class="seg-input"
                      placeholder="路況備註（選填）"
                    />
                  </div>
                  <div class="pi-metrics">
                    <span>{{ (item.cleaned.summary.total_distance_m / 1000).toFixed(2) }} km</span>
                    <span>+{{ item.cleaned.summary.total_ascent_m }}m / -{{ item.cleaned.summary.total_descent_m }}m</span>
                  </div>
                  <div class="pi-status">
                    <span v-if="!item.cleaned.summary.hasTimestamps" class="warn-pill">
                      無時間戳記，無法加入預測庫
                    </span>
                    <span v-else-if="item.cleaned.summary.warnings.includes('too_fast')" class="warn-pill">
                      均速 {{ item.cleaned.summary.avg_speed_kmh }} km/h（請確認未含車程）
                    </span>
                    <span v-else class="ok-pill">
                      已清洗就緒{{
                        item.cleaned.summary.removed_spike_count > 0
                          ? ` · 修正 ${item.cleaned.summary.removed_spike_count} 個漂移點`
                          : ""
                      }}
                    </span>
                  </div>
                </div>
              </div>
            </template>

            <datalist id="seg-route-tag-list">
              <option v-for="tag in routeTagStats" :key="'dl-' + tag.name" :value="tag.name" />
            </datalist>
          </div>

          <!-- 右：共用 GPX 路線預覽地圖 -->
          <div class="modal-col-right">
            <div class="preview-map-head">
              <strong v-if="gpxModalMode === 'upload'">
                {{ activePendingItem ? `上傳預覽：${activePendingItem.title}` : "GPX 地圖預覽" }}
              </strong>
              <strong v-else>
                {{ selectedManageTrack ? `路線檢視：${selectedManageTrack.title}` : "點擊左側軌跡檢視路線" }}
              </strong>

              <button
                v-if="gpxModalMode === 'manage' && selectedManageTrack"
                type="button"
                class="btn-primary btn-compact"
                @click="inspectTrackOnMainMap(selectedManageTrack)"
              >
                在主地圖定位並查兩點
              </button>
              <span v-else-if="gpxModalMode === 'upload'" class="cell-muted">
                確認軌跡無誤後按下方確認上傳
              </span>
            </div>
            <div ref="modalPreviewMapRef" class="leaflet-modal-map"></div>
          </div>
        </div>

        <div v-if="gpxModalMode === 'upload'" class="seg-modal-footer">
          <span class="cell-muted">
            已就緒 {{ validPendingUploads.length }} / {{ pendingUploads.length }} 份 GPX
          </span>
          <div class="footer-btns">
            <button
              type="button"
              class="btn-secondary"
              :disabled="isUploadingTracks"
              @click="switchGpxModalMode('manage')"
            >
              返回列表
            </button>
            <button
              type="button"
              class="btn-primary"
              :disabled="isUploadingTracks || validPendingUploads.length === 0"
              @click="submitPendingUploads"
            >
              {{
                isUploadingTracks
                  ? "上傳寫入中..."
                  : `確認上傳 ${validPendingUploads.length} 份 GPX`
              }}
            </button>
          </div>
        </div>
      </div>
    </div>

    <!-- 右側固定垂直置中功能列（與百岳上河／GPX 工作台一致，統一收整雲端、GPX 管理與匯出） -->
    <aside class="floating-toolbar" aria-label="功能列">
      <!-- 1. 開啟新空白行程 -->
      <button type="button" class="toolbar-btn toolbar-new" @click="startNewPlan">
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
        <span class="toolbar-tooltip">開啟新空白行程</span>
      </button>

      <!-- 2. 雲端共享歷史行程 -->
      <button
        type="button"
        class="toolbar-btn toolbar-history"
        @click="openHistoryDrawer"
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
          <path d="M3 12a9 9 0 1 0 3-6.7L3 8" />
          <path d="M3 3v5h5" />
          <path d="M12 7v5l4 2" />
        </svg>
        <span v-if="cloudPlanRecords.length > 0" class="toolbar-badge">
          {{ cloudPlanRecords.length }}
        </span>
        <span class="mobile-label">紀錄</span>
        <span class="toolbar-tooltip">
          雲端行程紀錄（{{ cloudPlanRecords.length }}）
        </span>
      </button>

      <!-- 3. 儲存／更新到雲端（遊客隱藏） -->
      <button
        v-if="!isGuest"
        type="button"
        class="toolbar-btn toolbar-cloud"
        :disabled="isSavingCloud || isCloudPlanLoading"
        @click="openSaveCloudModal"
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
          <path d="M18 10h-1.26A8 8 0 1 0 9 20h9a5 5 0 0 0 0-10z" />
          <polyline points="12 13 12 17" />
          <polyline points="9.5 15.5 12 13 14.5 15.5" />
        </svg>
        <span class="mobile-label">雲端</span>
        <span class="toolbar-tooltip">
          {{ currentCloudPlan?.can_edit ? "更新 / 另存雲端" : "上傳到雲端共享" }}
        </span>
      </button>

      <div class="toolbar-divider"></div>

      <!-- 4. 管理／新增 GPX 軌跡 -->
      <button
        type="button"
        class="toolbar-btn toolbar-gpx"
        @click="openGpxModal()"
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
          <polygon points="1 6 1 22 8 18 16 22 23 18 23 2 16 6 8 2 1 6" />
          <line x1="8" y1="2" x2="8" y2="18" />
          <line x1="16" y1="6" x2="16" y2="22" />
        </svg>
        <span v-if="tracks.length > 0" class="toolbar-badge">
          {{ tracks.length }}
        </span>
        <span class="mobile-label">GPX</span>
        <span class="toolbar-tooltip">
          {{ isGuest ? `檢視／下載 GPX（${tracks.length}）` : `管理／新增 GPX（${tracks.length}）` }}
        </span>
      </button>

      <div class="toolbar-divider"></div>

      <!-- 6. 讀取本機 .json -->
      <label class="toolbar-btn toolbar-import">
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
        <span class="mobile-label">讀取</span>
        <span class="toolbar-tooltip">讀取本機 .json</span>
        <input
          ref="planJsonInputRef"
          type="file"
          accept=".json,application/json"
          hidden
          @change="handleImportPlanJson"
        />
      </label>

      <!-- 7. 下載本機 .json -->
      <button
        type="button"
        class="toolbar-btn toolbar-save"
        @click="exportPlanJson"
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
        <span class="mobile-label">下載</span>
        <span class="toolbar-tooltip">下載本機 .json</span>
      </button>

      <div class="toolbar-divider"></div>

      <!-- 8. 複製行程文字 -->
      <button
        type="button"
        :class="['toolbar-btn', 'toolbar-copy', { copied: planCopySuccess }]"
        @click="copyPlanScheduleText"
      >
        <svg
          v-if="planCopySuccess"
          class="toolbar-icon"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="2.2"
          stroke-linecap="round"
          stroke-linejoin="round"
        >
          <polyline points="20 6 9 17 4 12" />
        </svg>
        <svg
          v-else
          class="toolbar-icon"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="2"
          stroke-linecap="round"
          stroke-linejoin="round"
        >
          <rect x="9" y="9" width="13" height="13" rx="2" ry="2" />
          <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1" />
        </svg>
        <span class="mobile-label">{{ planCopySuccess ? "已複製" : "複製" }}</span>
        <span class="toolbar-tooltip">
          {{ planCopySuccess ? "已複製行程文字" : "複製行程文字" }}
        </span>
      </button>

      <!-- 9. 匯出 Excel (.xlsx) -->
      <button
        type="button"
        :class="['toolbar-btn', 'toolbar-excel', { disabled: isExportingPlanExcel }]"
        :disabled="isExportingPlanExcel"
        @click="handleExportPlanExcel"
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
          <line x1="8" y1="13" x2="16" y2="13" />
          <line x1="8" y1="17" x2="16" y2="17" />
        </svg>
        <span class="mobile-label">Excel</span>
        <span class="toolbar-tooltip">
          {{ isExportingPlanExcel ? "產生 Excel 中..." : "匯出 Excel (.xlsx)" }}
        </span>
      </button>
    </aside>

    <!-- 側滑抽屜：雲端共享實測行程清單 -->
    <div
      v-if="isHistoryOpen"
      class="drawer-backdrop"
      @mousedown.self="isHistoryOpen = false"
    >
      <div class="history-drawer">
        <div class="drawer-header">
          <div>
            <h3>雲端實測行程紀錄</h3>
            <p class="drawer-sub">
              載入後會自動接續最後一站為起點 A，可直接點 B 繼續編輯與覆蓋更新
            </p>
          </div>
          <button
            type="button"
            class="btn-close-panel"
            @click="isHistoryOpen = false"
          >
            ✕
          </button>
        </div>

        <div class="drawer-controls">
          <input
            v-model="historySearch"
            type="text"
            class="seg-input"
            placeholder="搜尋行程名稱、備註或上傳者..."
          />
          <div class="drawer-tabs">
            <button
              type="button"
              :class="['drawer-tab', { active: historyFilter === 'all' }]"
              @click="historyFilter = 'all'"
            >
              全部共享（{{ cloudPlanRecords.length }}）
            </button>
            <button
              v-if="!isGuest"
              type="button"
              :class="['drawer-tab', { active: historyFilter === 'mine' }]"
              @click="historyFilter = 'mine'"
            >
              我上傳的
            </button>
          </div>
        </div>

        <div class="drawer-body">
          <div
            v-if="isCloudPlanLoading && cloudPlanRecords.length === 0"
            class="history-empty"
          >
            讀取雲端行程紀錄中...
          </div>
          <div
            v-else-if="filteredCloudPlanRecords.length === 0"
            class="history-empty"
          >
            找不到符合條件的行程紀錄
          </div>

          <div
            v-for="rec in filteredCloudPlanRecords"
            :key="rec.id"
            :class="[
              'history-card',
              { active: currentCloudPlan?.id === rec.id }
            ]"
            @click="loadCloudPlanRecord(rec.id)"
          >
            <div class="history-card-top">
              <div class="history-title-wrap">
                <strong class="history-card-title">{{ rec.title }}</strong>
                <span
                  v-if="currentCloudPlan?.id === rec.id"
                  class="active-pill"
                >
                  編輯中
                </span>
              </div>
              <span class="author-tag">👤 {{ rec.author_name }}</span>
            </div>

            <p v-if="rec.note" class="history-card-desc">
              {{ rec.note }}
            </p>

            <div class="history-card-meta">
              <span>📅 {{ rec.day_count }} 天 · {{ rec.segment_count }} 段</span>
              <span>🥾 {{ formatDurationMins(rec.total_walking_mins) }}</span>
              <span>📏 {{ rec.total_distance_km }} km</span>
              <span>⛰️ +{{ rec.total_ascent_m }}m / -{{ rec.total_descent_m }}m</span>
            </div>

            <div class="history-card-footer">
              <span class="history-time">{{ rec.updated_at || rec.created_at }}</span>
              <div class="history-card-btns">
                <button
                  type="button"
                  class="history-load-btn"
                  @click.stop="loadCloudPlanRecord(rec.id)"
                >
                  載入編輯
                </button>
                <button
                  v-if="rec.can_edit"
                  type="button"
                  class="history-del-btn"
                  @click.stop="deleteCloudPlanRecord(rec)"
                >
                  刪除
                </button>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>

    <!-- 儲存／更新至雲端彈窗 -->
    <div
      v-if="!isGuest && isSaveModalOpen"
      class="cloud-modal-backdrop"
      @mousedown.self="!isSavingCloud && (isSaveModalOpen = false)"
    >
      <div class="cloud-modal-card">
        <div class="cloud-modal-header">
          <h3>☁️ 儲存行程到雲端共享庫</h3>
          <button
            type="button"
            class="btn-close-panel"
            :disabled="isSavingCloud"
            @click="isSaveModalOpen = false"
          >
            ✕
          </button>
        </div>

        <div class="cloud-summary-box">
          <span>📅 共 {{ planTripStats.dayCount }} 天（{{ planTripStats.segmentCount }} 段）</span>
          <span>🥾 步程 {{ formatDurationMins(planTripStats.totalWalkingMins) }}</span>
          <span>📏 {{ planTripStats.totalDistanceKm }} km</span>
          <span>⛰️ +{{ planTripStats.totalAscentM }}m / -{{ planTripStats.totalDescentM }}m</span>
        </div>

        <div v-if="currentCloudPlan?.can_edit" class="cloud-form-group">
          <label>儲存方式</label>
          <div class="save-mode-group">
            <label class="radio-option">
              <input
                v-model="saveMode"
                type="radio"
                value="update"
                :disabled="isSavingCloud"
              />
              <span>覆蓋更新「{{ currentCloudPlan.title }}」</span>
            </label>
            <label class="radio-option">
              <input
                v-model="saveMode"
                type="radio"
                value="create"
                :disabled="isSavingCloud"
              />
              <span>另存為一筆新紀錄</span>
            </label>
          </div>
        </div>

        <div class="cloud-form-group">
          <label>行程名稱 *</label>
          <input
            v-model="saveTitle"
            type="text"
            class="seg-input"
            maxlength="100"
            :disabled="isSavingCloud"
            placeholder="例如：能高安東軍實測五日行程"
          />
        </div>

        <div class="cloud-form-group">
          <label>行程備註（交通／水源／營地說明，選填）</label>
          <textarea
            v-model="saveNote"
            rows="3"
            maxlength="500"
            class="cloud-textarea"
            :disabled="isSavingCloud"
            placeholder="例如：屯原登山口起登、天池山莊有水..."
          ></textarea>
        </div>

        <div class="cloud-modal-footer">
          <button
            type="button"
            class="btn-secondary"
            :disabled="isSavingCloud"
            @click="isSaveModalOpen = false"
          >
            取消
          </button>
          <button
            type="button"
            class="btn-primary"
            :disabled="isSavingCloud"
            @click="submitCloudPlanSave"
          >
            {{
              isSavingCloud
                ? "儲存中..."
                : saveMode === "update" && currentCloudPlan?.can_edit
                  ? "確認覆蓋更新"
                  : "確認上傳共享"
            }}
          </button>
        </div>
      </div>
    </div>

    <!-- 點位資訊彈窗（從行程列直接點開該點座標／海拔，亦可切換總表） -->
    <div
      v-if="isWaypointsModalOpen"
      class="cloud-modal-backdrop"
      @mousedown.self="isWaypointsModalOpen = false"
    >
      <div
        class="wp-modal-card"
        :class="{ 'wp-modal-compact': !showAllWaypointsInModal }"
      >
        <div class="wp-modal-header">
          <div>
            <h3 v-if="!showAllWaypointsInModal && activeWaypoint">
              <span class="wp-seq-badge">{{ activeWaypoint.seq }}</span>
              {{ activeWaypoint.name }}
            </h3>
            <h3 v-else>
              📍 全部行程點位（{{ planWaypointsList.length }} 點）
            </h3>
            <p v-if="!showAllWaypointsInModal && activeWaypoint" class="modal-sub">
              {{ activeWaypoint.dayLabel
              }}{{ activeWaypoint.dateText ? ` (${activeWaypoint.dateText})` : ""
              }}{{ activeWaypoint.estimatedTime ? ` · 預計 ${activeWaypoint.estimatedTime}` : "" }}
            </p>
            <p v-else class="modal-sub">
              對應地圖橘色編號標點，可單點複製、一鍵複製全表或點擊定位。
            </p>
          </div>
          <div class="wp-header-ops">
            <button
              v-if="showAllWaypointsInModal && planWaypointsList.length > 0"
              type="button"
              class="btn-secondary btn-compact"
              @click="copyAllWaypointsText"
            >
              📋 複製全部
            </button>
            <button
              type="button"
              class="modal-close-btn"
              aria-label="關閉"
              @click="isWaypointsModalOpen = false"
            >
              ✕
            </button>
          </div>
        </div>

        <!-- 單一點位聚焦檢視（預設） -->
        <template v-if="!showAllWaypointsInModal && activeWaypoint">
          <div class="wp-single-stack">
            <div class="wp-single-box">
              <div class="wp-box-head">
                <span class="wp-single-label">WGS84 經緯度</span>
                <button
                  type="button"
                  class="btn-ghost-sm"
                  @click="copySingleWaypointCoord(activeWaypoint, 'wgs84')"
                >
                  {{ copiedWaypointKey === `${activeWaypoint.id}:wgs84` ? "✅ 已複製" : "複製 WGS84" }}
                </button>
              </div>
              <code class="wp-single-coord">
                {{ activeWaypoint.coord.lat.toFixed(5) }},
                {{ activeWaypoint.coord.lon.toFixed(5) }}
              </code>
            </div>

            <div v-if="activeWaypoint.twd97" class="wp-single-box">
              <div class="wp-box-head">
                <span class="wp-single-label">TWD97 二度分帶 (X, Y)</span>
                <button
                  type="button"
                  class="btn-ghost-sm"
                  @click="copySingleWaypointCoord(activeWaypoint, 'twd97')"
                >
                  {{ copiedWaypointKey === `${activeWaypoint.id}:twd97` ? "✅ 已複製" : "複製 TWD97" }}
                </button>
              </div>
              <code class="wp-single-coord">
                {{ activeWaypoint.twd97.x }}, {{ activeWaypoint.twd97.y }}
              </code>
            </div>

            <div class="wp-single-box">
              <span class="wp-single-label">海拔高度（建議值，可自行修改）</span>
              <div class="wp-ele-edit">
                <input
                  v-if="activeWaypoint.rawRow"
                  v-model.number="activeWaypoint.rawRow.eleM"
                  type="number"
                  class="wp-ele-input wp-ele-lg"
                  :placeholder="fetchingEleRowIds[activeWaypoint.id] ? '讀取中...' : '請輸入海拔'"
                />
                <span class="wp-ele-unit">m</span>
              </div>
            </div>
          </div>

          <div v-if="activeWaypoint.note" class="wp-single-note">
            備註：{{ activeWaypoint.note }}
          </div>

          <div class="wp-single-actions">
            <a
              :href="`https://www.google.com/maps?q=${activeWaypoint.coord.lat.toFixed(6)},${activeWaypoint.coord.lon.toFixed(6)}`"
              target="_blank"
              rel="noopener noreferrer"
              class="wp-gmap-btn"
            >
              在 Google 地圖開啟 ↗
            </a>
            <button
              type="button"
              class="btn-primary btn-compact"
              @click="locateWaypointFromModal(activeWaypoint)"
            >
              📍 上滾到地圖定位
            </button>
          </div>

          <div class="wp-single-footer">
            <div class="wp-stepper">
              <button
                type="button"
                class="btn-ghost-sm"
                :disabled="activeWaypointIndex <= 0"
                @click="stepActiveWaypoint(-1)"
              >
                ← 上一點
              </button>
              <span class="cell-muted">
                {{ activeWaypointIndex + 1 }} / {{ planWaypointsList.length }}
              </span>
              <button
                type="button"
                class="btn-ghost-sm"
                :disabled="activeWaypointIndex >= planWaypointsList.length - 1"
                @click="stepActiveWaypoint(1)"
              >
                下一點 →
              </button>
            </div>

            <button
              type="button"
              class="btn-ghost-sm"
              @click="showAllWaypointsInModal = true; backfillMissingElevations()"
            >
              查看全部點位（{{ planWaypointsList.length }}）
            </button>
          </div>
        </template>

        <!-- 全部點位總表檢視 -->
        <template v-else>
          <div v-if="planWaypointsList.length === 0" class="wp-empty">
            目前行程尚未加入任何具座標的點位。
          </div>

          <div v-else class="wp-table-wrap">
            <table class="wp-table">
              <thead>
                <tr>
                  <th>#</th>
                  <th>天數 / 時間</th>
                  <th>點位名稱</th>
                  <th>海拔 (m)</th>
                  <th>WGS84 / TWD97 座標</th>
                  <th>操作</th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="wp in planWaypointsList"
                  :key="wp.id"
                  :class="{ 'wp-row-active': wp.id === activeWaypointId }"
                >
                  <td>
                    <span class="wp-seq-badge">{{ wp.seq }}</span>
                  </td>
                  <td class="wp-day-cell">
                    <strong>{{ wp.dayLabel }}</strong>
                    <span v-if="wp.dateText" class="cell-muted"> {{ wp.dateText }}</span>
                    <div v-if="wp.estimatedTime" class="wp-time-sub">{{ wp.estimatedTime }}</div>
                  </td>
                  <td class="wp-name-cell">
                    <strong>{{ wp.name }}</strong>
                    <div v-if="wp.note" class="wp-note-sub">{{ wp.note }}</div>
                  </td>
                  <td class="wp-ele-cell">
                    <div class="wp-ele-edit">
                      <input
                        v-if="wp.rawRow"
                        v-model.number="wp.rawRow.eleM"
                        type="number"
                        class="wp-ele-input"
                        :placeholder="fetchingEleRowIds[wp.id] ? '...' : '—'"
                      />
                      <span class="cell-muted">m</span>
                    </div>
                  </td>
                  <td class="wp-coord-cell">
                    <div class="wp-coord-stack">
                      <code class="wp-coord-code">
                        {{ wp.coord.lat.toFixed(5) }}, {{ wp.coord.lon.toFixed(5) }}
                      </code>
                      <code v-if="wp.twd97" class="wp-coord-code wp-coord-t97">
                        T97: {{ wp.twd97.x }}, {{ wp.twd97.y }}
                      </code>
                    </div>
                  </td>
                  <td>
                    <div class="wp-ops">
                      <button
                        type="button"
                        class="btn-ghost-sm"
                        @click="copySingleWaypointCoord(wp, 'wgs84')"
                      >
                        {{ copiedWaypointKey === `${wp.id}:wgs84` ? "已複製" : "WGS84" }}
                      </button>
                      <button
                        v-if="wp.twd97"
                        type="button"
                        class="btn-ghost-sm"
                        @click="copySingleWaypointCoord(wp, 'twd97')"
                      >
                        {{ copiedWaypointKey === `${wp.id}:twd97` ? "已複製" : "T97" }}
                      </button>
                      <a
                        :href="`https://www.google.com/maps?q=${wp.coord.lat.toFixed(6)},${wp.coord.lon.toFixed(6)}`"
                        target="_blank"
                        rel="noopener noreferrer"
                        class="wp-gmap-link"
                      >
                        地圖 ↗
                      </a>
                      <button
                        type="button"
                        class="btn-primary btn-xs"
                        @click="locateWaypointFromModal(wp)"
                      >
                        定位
                      </button>
                    </div>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </template>
      </div>
    </div>

    <!-- 底部浮動通知（Toast，比照百岳上河行程規劃附帶查看 ↓ 按鈕） -->
    <transition name="seg-toast-fade">
      <div
        v-if="toastMessage"
        class="seg-toast"
        role="status"
        aria-live="polite"
      >
        <span class="seg-toast-text">✅ {{ toastMessage }}</span>
        <button
          v-if="toastTargetDayId"
          type="button"
          class="seg-toast-jump"
          @click="scrollToPlanDayCard(toastTargetDayId)"
        >
          查看 ↓
        </button>
        <button
          type="button"
          class="seg-toast-close"
          aria-label="關閉通知"
          @click="clearToast"
        >
          ✕
        </button>
      </div>
    </transition>
  </div>
</template>

<style scoped>
.seg-page {
  width: 100%;
  max-width: 1400px;
  margin: 0 auto;
  padding: 16px 84px 56px 16px;
  display: flex;
  flex-direction: column;
  gap: 14px;
  min-width: 0;
  color: #0f172a;
  box-sizing: border-box;
}

.seg-header-top {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
  margin-bottom: 4px;
}

.cloud-active-badge {
  background-color: #eef2ff;
  color: #4338ca;
  font-size: 0.76rem;
  font-weight: 700;
  padding: 3px 10px;
  border-radius: 999px;
}

.btn-header-new {
  background-color: #f0fdf4;
  color: #15803d;
  border: 1px solid #86efac;
  font-size: 0.78rem;
  font-weight: 700;
  padding: 3px 10px;
  border-radius: 999px;
  cursor: pointer;
}

.btn-header-new:hover {
  background-color: #dcfce7;
}

.seg-header {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 14px;
  background: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 14px;
  padding: 16px 20px;
}

.seg-header-copy {
  min-width: 0;
  flex: 1 1 360px;
}

.seg-title {
  margin: 0 0 4px;
  font-size: 21px;
  font-weight: 800;
  color: #0f172a;
}

.seg-subtitle {
  margin: 0;
  font-size: 13px;
  color: #475569;
  line-height: 1.5;
}

.seg-header-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}

.seg-alert {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  padding: 11px 15px;
  border-radius: 10px;
  font-size: 13.5px;
}

.seg-alert.error {
  background: #fef2f2;
  border: 1px solid #fecaca;
  color: #991b1b;
}

.alert-close {
  border: none;
  background: transparent;
  color: inherit;
  cursor: pointer;
  font-size: 15px;
}

/* 桌機左右並排：左地圖、右路段資訊 */
.seg-workspace {
  display: grid;
  grid-template-columns: minmax(0, 1.45fr) minmax(0, 1fr);
  gap: 16px;
  align-items: stretch;
  min-width: 0;
}

.seg-card {
  background: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 14px;
  padding: 16px 18px;
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-width: 0;
}

.map-toolbar {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.map-toolbar-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  width: 100%;
}

.tag-filter-select {
  flex: 0 1 180px;
  min-width: 145px;
  height: 34px;
}

.jump-select {
  flex: 1 1 160px;
  min-width: 140px;
  height: 34px;
}

.seg-input {
  width: 100%;
  min-width: 0;
  max-width: 100%;
  height: 36px;
  padding: 0 10px;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  background: #ffffff;
  color: #0f172a;
  font-size: 13px;
  box-sizing: border-box;
}

.seg-input:focus {
  outline: none;
  border-color: #0284c7;
  box-shadow: 0 0 0 3px rgba(2, 132, 199, 0.12);
}

.leaflet-main {
  width: 100%;
  flex: 1 1 560px;
  min-height: 560px;
  border-radius: 10px;
  border: 1px solid #cbd5e1;
  overflow: hidden;
  z-index: 1;
}

.map-legend-row {
  display: flex;
  flex-wrap: wrap;
  gap: 14px;
  font-size: 12px;
  color: #64748b;
}

.legend-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.sw {
  display: inline-block;
  width: 16px;
  height: 4px;
  border-radius: 2px;
}

.sw-blue {
  background: #2563eb;
  opacity: 0.7;
}

.sw-green {
  background: #059669;
}

.sw-orange {
  background: #ea580c;
}

.legend-toggle {
  cursor: pointer;
  user-select: none;
  color: #c2410c;
  font-weight: 600;
}

/* 加入行程時間表快捷卡 */
.add-to-plan-card {
  background: #fff7ed;
  border: 1px solid #fed7aa;
  border-radius: 12px;
  padding: 12px 14px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.atp-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  font-size: 13.5px;
  color: #9a3412;
}

.atp-day-pill {
  padding: 2px 9px;
  border-radius: 999px;
  background: #ea580c;
  color: #ffffff;
  font-size: 11.5px;
  font-weight: 700;
}

.atp-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}

.atp-field {
  display: flex;
  flex-direction: column;
  gap: 3px;
  font-size: 11.5px;
  font-weight: 700;
  color: #7c2d12;
}

.atp-field-full {
  grid-column: 1 / -1;
}

.atp-auto-from {
  font-size: 12px;
  color: #9a3412;
  background: #ffedd5;
  border: 1px solid #fdba74;
  border-radius: 7px;
  padding: 5px 9px;
}

.atp-factor-row {
  display: flex;
  align-items: center;
  gap: 8px;
}

.atp-factor-input {
  width: 78px;
  flex-shrink: 0;
  text-align: center;
  font-weight: 700;
}

.atp-factor-preview {
  font-size: 12px;
  font-weight: 600;
  color: #9a3412;
  white-space: nowrap;
}

.atp-input {
  height: 32px;
  font-size: 12.5px;
}

.atp-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.atp-btn-main {
  flex: 1 1 200px;
  background: #ea580c;
}

.atp-btn-main:hover:not(:disabled) {
  background: #c2410c;
}

/* ===== 多日實測行程時間表區 ===== */
.plan-section {
  gap: 14px;
}

.plan-header {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
}

.plan-title {
  margin: 0 0 3px;
  font-size: 18px;
  font-weight: 800;
  color: #0f172a;
}

.plan-sub {
  margin: 0;
  font-size: 12.5px;
  color: #64748b;
  line-height: 1.5;
}

.plan-toolbar-btns {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.plan-stats-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
  gap: 10px;
}

.plan-stat-pill {
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  padding: 10px 14px;
  display: flex;
  flex-direction: column;
  gap: 3px;
}

.plan-stat-pill.highlight {
  background: #f0f9ff;
  border-color: #7dd3fc;
}

.ps-label {
  font-size: 11.5px;
  color: #64748b;
  font-weight: 600;
}

.plan-stat-pill strong {
  font-size: 16px;
  font-weight: 800;
  color: #0f172a;
}

.plan-stat-pill.highlight strong {
  color: #0369a1;
}

.ps-sub {
  font-size: 11.5px;
  color: #0369a1;
}

.plan-meta-bar {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
}

.plan-meta-field {
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: 12px;
  font-weight: 700;
  color: #475569;
}

.plan-name-field {
  flex: 1 1 280px;
  max-width: 440px;
}

.plan-date-field {
  flex: 0 1 200px;
}

.plan-day-bar {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  padding: 10px 12px;
  border-radius: 10px;
  background: #f8fafc;
  border: 1px solid #e2e8f0;
}

.plan-day-tabs {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.plan-day-tab {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 5px 12px;
  border-radius: 999px;
  border: 1px solid #cbd5e1;
  background: #ffffff;
  color: #334155;
  font-size: 12.5px;
  font-weight: 700;
  cursor: pointer;
}

.plan-day-tab.active {
  background: #0284c7;
  border-color: #0284c7;
  color: #ffffff;
}

.plan-day-dot {
  width: 6px;
  height: 6px;
  border-radius: 999px;
  background: #ffffff;
}

.plan-tab-date {
  font-size: 11.5px;
  opacity: 0.85;
}

.btn-camp-day {
  padding: 6px 12px;
  border-radius: 8px;
  border: 1px solid #86efac;
  background: #f0fdf4;
  color: #15803d;
  font-size: 12.5px;
  font-weight: 700;
  cursor: pointer;
}

.btn-camp-day:hover {
  background: #dcfce7;
}

.plan-custom-strip {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 10px 12px;
  border-radius: 10px;
  background: #f8fafc;
  border: 1px solid #e2e8f0;
}

.pcs-presets {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.pcs-label {
  font-size: 12px;
  font-weight: 700;
  color: #475569;
}

.pcs-chip {
  padding: 4px 10px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  border: 1px solid transparent;
}

.pcs-rest {
  background: #fef3c7;
  color: #92400e;
  border-color: #fde68a;
}

.pcs-rest:hover {
  background: #fde68a;
}

.pcs-transit {
  background: #e0f2fe;
  color: #0369a1;
  border-color: #bae6fd;
}

.pcs-transit:hover {
  background: #bae6fd;
}

.pcs-form {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.pcs-name {
  flex: 1 1 180px;
  height: 34px;
}

.pcs-mins {
  width: 82px;
  height: 34px;
}

.pcs-kind {
  width: 118px;
  height: 34px;
}

.pcs-note {
  flex: 1 1 140px;
  height: 34px;
}

.plan-days-stack {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.plan-day-card {
  border: 1.5px solid #e2e8f0;
  border-radius: 12px;
  background: #ffffff;
  overflow: hidden;
}

.plan-day-card.is-active {
  border-color: #0284c7;
  box-shadow: 0 4px 14px rgba(2, 132, 199, 0.08);
}

.pdc-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  padding: 10px 14px;
  background: #f8fafc;
  border-bottom: 1px solid #e2e8f0;
  cursor: pointer;
}

.pdc-title-left {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.pdc-day-badge {
  padding: 3px 10px;
  border-radius: 6px;
  background: #fef08a;
  color: #0f172a;
  font-size: 13px;
  font-weight: 800;
}

.pdc-section-input {
  width: 120px;
  height: 30px;
  font-size: 12.5px;
  font-weight: 700;
}

.pdc-time-field {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  font-weight: 700;
  color: #475569;
}

.pdc-time-input {
  width: 112px;
  height: 30px;
  font-size: 12.5px;
}

.pdc-ratios-strip {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 7px;
  padding: 8px 14px;
  background: #ffffff;
  border-bottom: 1px solid #f1f5f9;
}

.pdc-ratios-label {
  font-size: 12px;
  font-weight: 700;
  color: #64748b;
}

.pdc-ratio-box {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  padding: 3px 7px;
  border-radius: 8px;
  border: 1px solid #cbd5e1;
  font-size: 12px;
}

.pdc-ratio-box.tone-orange {
  background: #fff7ed;
  border-color: #fdba74;
}

.pdc-ratio-box.tone-yellow {
  background: #fefce8;
  border-color: #fde047;
}

.pdc-ratio-box.tone-blue {
  background: #f0f9ff;
  border-color: #7dd3fc;
}

.pdc-ratio-box.tone-green {
  background: #f0fdf4;
  border-color: #86efac;
}

.pdc-ratio-box.tone-purple {
  background: #faf5ff;
  border-color: #d8b4fe;
}

.pdc-ratio-name {
  width: 48px;
  border: none;
  background: transparent;
  font-size: 12px;
  font-weight: 700;
  color: #0f172a;
}

.pdc-ratio-val {
  width: 48px;
  border: 1px solid rgba(15, 23, 42, 0.14);
  border-radius: 5px;
  background: #ffffff;
  padding: 2px 4px;
  font-size: 12px;
  font-weight: 700;
  text-align: center;
}

.pdc-ratio-unit {
  font-size: 11.5px;
  font-weight: 700;
  color: #475569;
}

.pdc-ratio-del {
  border: none;
  background: transparent;
  color: #64748b;
  cursor: pointer;
  font-size: 11px;
  padding: 0 2px;
}

.pdc-ratio-del:hover {
  color: #dc2626;
}

.pdc-add-ratio-form {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}

.pdc-add-name {
  width: 76px;
  height: 28px;
  font-size: 12px;
}

.pdc-add-val {
  width: 64px;
  height: 28px;
  font-size: 12px;
}

.pdc-table-wrap {
  overflow-x: auto;
}

.pdc-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 12.5px;
}

.pdc-table th {
  background: #f8fafc;
  border-bottom: 1px solid #e2e8f0;
  color: #475569;
  font-weight: 700;
  padding: 8px 10px;
  text-align: left;
  white-space: nowrap;
}

.pdc-table td {
  border-bottom: 1px solid #f1f5f9;
  padding: 7px 8px;
  vertical-align: middle;
}

.pdc-row-start {
  background: #f8fafc;
}

.pdc-row-custom {
  background: #fffdf5;
}

.pdc-empty-cell {
  text-align: center;
  color: #64748b;
  padding: 22px 14px !important;
}

.pdc-cell-input {
  width: 100%;
  min-width: 90px;
  box-sizing: border-box;
  border: 1px solid #e2e8f0;
  border-radius: 6px;
  padding: 5px 7px;
  font-size: 12.5px;
  color: #0f172a;
  background: #ffffff;
}

.pdc-cell-input:focus {
  outline: none;
  border-color: #0284c7;
}

.pdc-name-input {
  min-width: 140px;
  font-weight: 600;
}

.pdc-center {
  text-align: center;
}

.pdc-num {
  text-align: right;
  white-space: nowrap;
}

.pdc-num-input {
  width: 64px;
  box-sizing: border-box;
  border: 1px solid #e2e8f0;
  border-radius: 6px;
  padding: 4px 6px;
  font-size: 12.5px;
  text-align: right;
  background: #ffffff;
}

.pdc-ratio-select {
  border: 1px solid #cbd5e1;
  border-radius: 6px;
  padding: 4px 6px;
  font-size: 12px;
  background: #ffffff;
}

.pdc-mode-tag {
  display: inline-block;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 11.5px;
  font-weight: 700;
}

.pdc-mode-tag.start {
  background: #dcfce7;
  color: #15803d;
}

.pdc-mode-tag.custom {
  background: #fef3c7;
  color: #92400e;
}

.pdc-calc-mins {
  color: #0369a1;
  font-weight: 800;
}

.pdc-elev {
  white-space: nowrap;
  text-align: center;
}

.pdc-elev-pair {
  display: inline-flex;
  align-items: center;
  gap: 2px;
}

.elev-plus {
  color: #15803d;
  font-weight: 700;
}

.elev-minus {
  color: #b91c1c;
  font-weight: 700;
}

.pdc-elev-input {
  width: 52px;
  border: 1px solid #e2e8f0;
  border-radius: 5px;
  padding: 3px 4px;
  font-size: 12px;
  text-align: right;
}

.pdc-time {
  text-align: center;
  white-space: nowrap;
}

.pdc-time-badge {
  display: inline-block;
  padding: 3px 8px;
  border-radius: 6px;
  background: #f1f5f9;
  color: #0f172a;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 12.5px;
  font-weight: 700;
}

.pdc-time-badge.is-start {
  background: #ffedd5;
  color: #c2410c;
  border: 1px solid #fdba74;
}

.pdc-row-ops {
  display: inline-flex;
  align-items: center;
  gap: 3px;
}

.pdc-op-btn {
  border: 1px solid #cbd5e1;
  background: #ffffff;
  color: #334155;
  border-radius: 5px;
  width: 24px;
  height: 24px;
  padding: 0;
  font-size: 11.5px;
  cursor: pointer;
}

.pdc-op-btn:hover:not(:disabled) {
  background: #f1f5f9;
}

.pdc-op-btn:disabled {
  opacity: 0.35;
  cursor: not-allowed;
}

.pdc-op-del:hover {
  background: #fee2e2;
  border-color: #fecaca;
  color: #b91c1c;
}

.pdc-op-coord {
  width: auto;
  padding: 0 7px;
  font-size: 11px;
  font-weight: 700;
  background: #ecfdf5;
  border-color: #a7f3d0;
  color: #047857;
}

.pdc-op-coord:hover {
  background: #d1fae5 !important;
  border-color: #6ee7b7;
}

.pdc-foot-row {
  background: #f8fafc;
}

.pdc-foot-label {
  font-weight: 800;
  color: #334155;
  text-align: right;
}

.pdc-foot-duration {
  font-size: 12px;
  font-weight: 700;
  color: #0f172a;
  white-space: nowrap;
}

.sw-dot-gps {
  display: inline-block;
  width: 10px;
  height: 10px;
  border-radius: 999px;
  background: #2563eb;
  border: 2px solid #bfdbfe;
}

.sw-dot-pin {
  display: inline-block;
  width: 10px;
  height: 10px;
  border-radius: 999px;
  background: #7c3aed;
  border: 2px solid #ddd6fe;
}

/* 輸入座標標記列 */
.coord-pin-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  width: 100%;
}

.coord-pin-input {
  flex: 1 1 230px;
  height: 34px;
  font-size: 12.5px;
}

.coord-pin-label-input {
  flex: 0 1 130px;
  height: 34px;
  font-size: 12.5px;
}

.btn-pin-add {
  height: 34px;
  padding: 0 12px;
  border-radius: 8px;
  border: 1px solid #c4b5fd;
  background: #f5f3ff;
  color: #6d28d9;
  font-size: 12.5px;
  font-weight: 700;
  cursor: pointer;
  white-space: nowrap;
}

.btn-pin-add:hover:not(:disabled) {
  background: #ede9fe;
}

.btn-pin-add:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.coord-pin-error {
  width: 100%;
  font-size: 12px;
  color: #b91c1c;
  background: #fef2f2;
  border: 1px solid #fecaca;
  border-radius: 6px;
  padding: 5px 9px;
}

.custom-pins-strip {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.custom-pin-chip {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 3px 6px 3px 8px;
  border-radius: 999px;
  background: #f5f3ff;
  border: 1px solid #c4b5fd;
  font-size: 12px;
}

.cp-focus-btn {
  border: none;
  background: transparent;
  color: #5b21b6;
  font-size: 12px;
  font-weight: 700;
  cursor: pointer;
  padding: 0 2px;
}

.cp-focus-btn:hover {
  text-decoration: underline;
}

.cp-ele {
  font-weight: 600;
  color: #7c3aed;
}

.cp-op-btn {
  border: 1px solid #c4b5fd;
  background: #ffffff;
  color: #6d28d9;
  border-radius: 5px;
  padding: 1px 5px;
  font-size: 11px;
  font-weight: 700;
  cursor: pointer;
}

.cp-op-btn:hover {
  background: #7c3aed;
  color: #ffffff;
}

.cp-del-btn {
  border: none;
  background: transparent;
  color: #7c3aed;
  font-size: 11.5px;
  cursor: pointer;
  padding: 0 3px;
}

.cp-del-btn:hover {
  color: #dc2626;
}

.cp-clear-all {
  border: none;
  background: transparent;
  color: #64748b;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  text-decoration: underline;
}

.cp-clear-all:hover {
  color: #b91c1c;
}

.btn-gps-active {
  background: #eff6ff;
  border-color: #3b82f6;
  color: #1d4ed8;
}

.gps-quick-bar {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  padding: 9px 12px;
  border-radius: 10px;
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  font-size: 12.5px;
  color: #334155;
}

.gps-quick-info {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  min-width: 0;
}

.gps-status-dot {
  width: 8px;
  height: 8px;
  border-radius: 999px;
  background: #cbd5e1;
  flex-shrink: 0;
}

.gps-status-dot.on {
  background: #2563eb;
  box-shadow: 0 0 0 3px rgba(59, 130, 246, 0.2);
}

.gps-quick-btns {
  display: flex;
  align-items: center;
  gap: 6px;
}

.btn-xs {
  padding: 4px 10px;
  font-size: 12px;
  border-radius: 6px;
}

/* 右側資訊欄 */
.info-panel {
  min-height: 0;
}

.info-panel-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  padding-bottom: 10px;
  border-bottom: 1px solid #f1f5f9;
}

.info-panel-head h2 {
  margin: 0;
  font-size: 16px;
  font-weight: 800;
  color: #0f172a;
}

.sample-count-badge {
  padding: 3px 10px;
  border-radius: 999px;
  background: #f0f9ff;
  border: 1px solid #bae6fd;
  color: #0369a1;
  font-size: 12px;
  font-weight: 700;
}

.info-placeholder {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  text-align: center;
  gap: 10px;
  padding: 28px 16px;
  color: #64748b;
  font-size: 13.5px;
}

.info-placeholder.compact {
  padding: 20px 12px;
}

.ph-title {
  margin: 0;
  font-size: 15px;
  font-weight: 700;
  color: #0f172a;
}

.ph-desc {
  margin: 0;
  line-height: 1.55;
  color: #64748b;
}

.info-guide-box {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.pick-status-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.pick-status-item {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px 14px;
  border-radius: 10px;
  background: #f8fafc;
  border: 1px solid #e2e8f0;
}

.pick-status-item.done {
  background: #ffffff;
  border-color: #cbd5e1;
}

.pick-dot {
  width: 28px;
  height: 28px;
  border-radius: 999px;
  color: #ffffff;
  font-size: 13px;
  font-weight: 800;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.dot-a {
  background: #059669;
}

.dot-b {
  background: #dc2626;
}

.pick-copy {
  display: flex;
  flex-direction: column;
  gap: 2px;
  font-size: 13px;
  min-width: 0;
}

.mono-coord {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 12.5px;
  color: #334155;
}

.guide-tip {
  padding: 12px 14px;
  border-radius: 10px;
  background: #f8fafc;
  border: 1px dashed #cbd5e1;
  font-size: 12.5px;
  color: #475569;
  line-height: 1.6;
}

/* 預測結果區 */
.info-result {
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-width: 0;
}

.hero-time-card {
  background: #f0f9ff;
  border: 1px solid #bae6fd;
  border-radius: 12px;
  padding: 14px 16px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.ht-label {
  font-size: 12px;
  font-weight: 700;
  color: #475569;
}

.ht-value {
  font-size: 28px;
  font-weight: 800;
  color: #0369a1;
  line-height: 1.2;
}

.ht-range {
  font-size: 13px;
  font-weight: 600;
  color: #0f172a;
}

.ht-minmax {
  font-size: 12px;
  color: #64748b;
}

.ht-low-sample {
  margin-top: 4px;
  padding: 5px 8px;
  border-radius: 6px;
  background: #fffbeb;
  border: 1px solid #fde68a;
  color: #92400e;
  font-size: 11.5px;
  font-weight: 600;
}

.metric-tri-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px;
}

.metric-tile {
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  padding: 10px 12px;
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.mt-label {
  font-size: 11.5px;
  color: #64748b;
}

.mt-val {
  font-size: 16px;
  font-weight: 800;
  color: #0f172a;
}

.empty-result-btns {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.matches-section {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.matches-title {
  font-size: 12.5px;
  font-weight: 700;
  color: #475569;
}

.matches-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  max-height: 300px;
  overflow-y: auto;
  padding-right: 2px;
}

.match-card {
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  padding: 10px 12px;
  background: #ffffff;
  cursor: pointer;
  display: flex;
  flex-direction: column;
  gap: 4px;
  transition: border-color 0.14s ease, background 0.14s ease;
}

.match-card:hover,
.match-card.active {
  border-color: #f59e0b;
  background: #fffbeb;
}

.mc-top {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  gap: 8px;
}

.mc-title {
  font-size: 13.5px;
  color: #0f172a;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.mc-time {
  font-size: 14px;
  color: #0369a1;
  flex-shrink: 0;
}

.mc-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  font-size: 12.5px;
  color: #334155;
  font-weight: 600;
}

.mc-sub {
  font-size: 12px;
  color: #64748b;
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}

/* Modals（高於頂部導覽列 z-index: 1300，居中且保留上下留白） */
.seg-modal-backdrop {
  position: fixed;
  inset: 0;
  background: rgba(15, 23, 42, 0.55);
  z-index: 2500;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 24px 16px;
}

.seg-modal-card {
  background: #ffffff;
  border-radius: 16px;
  width: 100%;
  max-width: 1040px;
  max-height: calc(100vh - 48px);
  display: flex;
  flex-direction: column;
  gap: 14px;
  padding: 18px 20px;
  box-shadow: 0 24px 48px rgba(15, 23, 42, 0.25);
  overflow: hidden;
}

.seg-modal-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
  padding-bottom: 10px;
  border-bottom: 1px solid #e2e8f0;
}

.seg-modal-header h3 {
  margin: 0 0 3px;
  font-size: 17px;
  font-weight: 800;
  color: #0f172a;
}

.modal-sub {
  margin: 0;
  font-size: 12.5px;
  color: #64748b;
}

.modal-close-btn {
  border: 1px solid #cbd5e1;
  background: #ffffff;
  color: #475569;
  width: 32px;
  height: 32px;
  border-radius: 8px;
  font-size: 15px;
  cursor: pointer;
  flex-shrink: 0;
}

.modal-close-btn:hover {
  background: #f1f5f9;
}

.modal-split-body {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1.15fr);
  gap: 16px;
  min-height: 0;
  flex: 1;
  overflow-y: auto;
}

.modal-col-left,
.modal-col-right {
  display: flex;
  flex-direction: column;
  gap: 10px;
  min-width: 0;
  min-height: 0;
}

.modal-mode-tabs {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 6px;
  background: #f1f5f9;
  padding: 4px;
  border-radius: 10px;
  border: 1px solid #e2e8f0;
}

.modal-mode-btn {
  border: 1px solid transparent;
  background: transparent;
  color: #475569;
  font-size: 13px;
  font-weight: 700;
  padding: 7px 10px;
  border-radius: 7px;
  cursor: pointer;
}

.modal-mode-btn:hover {
  color: #0f172a;
}

.modal-mode-btn.active {
  background: #ffffff;
  color: #0369a1;
  border-color: #cbd5e1;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.08);
}

.preview-map-head {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  font-size: 13px;
  color: #0f172a;
}

.leaflet-modal-map {
  width: 100%;
  height: 430px;
  border-radius: 10px;
  border: 1px solid #cbd5e1;
  overflow: hidden;
  z-index: 1;
}

.upload-top-tools {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.workbench-picker {
  background: #f8fafc;
  border: 1px solid #cbd5e1;
  border-radius: 10px;
  padding: 10px;
  font-size: 12.5px;
}

.wb-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  max-height: 150px;
  overflow-y: auto;
}

.wb-item {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  background: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  padding: 7px 10px;
}

.wb-info {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.upload-dropzone {
  border: 2px dashed #94a3b8;
  border-radius: 10px;
  background: #f8fafc;
  padding: 18px 14px;
  text-align: center;
  cursor: pointer;
  transition: all 0.15s ease;
}

.upload-dropzone:hover {
  border-color: #0284c7;
  background: #f0f9ff;
}

.hidden-input {
  display: none;
}

.drop-title {
  font-size: 14px;
  font-weight: 700;
  color: #0f172a;
}

.drop-sub {
  margin-top: 3px;
  font-size: 12px;
  color: #64748b;
}

.pending-scroll,
.manage-list-scroll {
  display: flex;
  flex-direction: column;
  gap: 8px;
  max-height: 310px;
  overflow-y: auto;
  padding-right: 2px;
}

.manage-list-scroll {
  max-height: 410px;
}

.pending-item,
.manage-item {
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  padding: 10px 12px;
  background: #f8fafc;
  display: flex;
  flex-direction: column;
  gap: 7px;
  cursor: pointer;
}

.pending-item.active,
.manage-item.active {
  background: #f0f9ff;
  border-color: #0284c7;
}

.pi-head,
.mi-top {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
}

.pi-title-input {
  height: 32px;
  font-weight: 700;
}

.pi-extra-inputs {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 6px;
}

.pi-extra-inputs .seg-input {
  height: 30px;
  font-size: 12px;
}

.pi-metrics,
.mi-metrics {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  font-size: 12px;
  color: #334155;
}

.mi-title {
  font-size: 13.5px;
  color: #0f172a;
}

.mi-sub {
  font-size: 12px;
  color: #64748b;
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}

.mi-note {
  font-size: 12px;
  color: #475569;
}

.manage-filter-bar {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.manage-filter-row {
  display: flex;
  align-items: center;
  gap: 10px;
}

.manage-filter-row > :first-child {
  flex: 1 1 auto;
  min-width: 0;
}

.mi-route-pill {
  padding: 1px 7px;
  border-radius: 999px;
  border: 1px solid #bae6fd;
  background: #e0f2fe;
  color: #0369a1;
  font-size: 11.5px;
  font-weight: 700;
  cursor: pointer;
}

.mi-route-pill:hover {
  background: #bae6fd;
}

.btn-edit-sm {
  padding: 3px 9px;
  border-radius: 6px;
  border: 1px solid #cbd5e1;
  background-color: #ffffff;
  color: #334155;
  font-size: 0.76rem;
  font-weight: 700;
  cursor: pointer;
  white-space: nowrap;
}

.btn-edit-sm:hover {
  background-color: #f1f5f9;
}

.mi-edit-form {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 8px;
  border-radius: 8px;
  background: #ffffff;
  border: 1px solid #bae6fd;
}

.mi-edit-row {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 6px;
}

.mi-edit-input {
  height: 30px;
  font-size: 12px;
}

.mi-edit-actions {
  display: flex;
  justify-content: flex-end;
  gap: 6px;
}

.mine-toggle {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12.5px;
  color: #334155;
  cursor: pointer;
  white-space: nowrap;
  flex-shrink: 0;
}

.seg-modal-footer {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 10px;
  padding-top: 10px;
  border-top: 1px solid #e2e8f0;
}

.footer-btns {
  display: flex;
  gap: 8px;
}

.cell-accent {
  font-weight: 800;
  color: #0369a1;
}

.cell-muted {
  color: #64748b;
}

.warn-pill {
  display: inline-block;
  padding: 2px 7px;
  border-radius: 6px;
  background: #fef2f2;
  border: 1px solid #fecaca;
  color: #b91c1c;
  font-size: 11.5px;
  font-weight: 600;
}

.ok-pill {
  display: inline-block;
  padding: 2px 7px;
  border-radius: 6px;
  background: #ecfdf5;
  border: 1px solid #a7f3d0;
  color: #047857;
  font-size: 11.5px;
  font-weight: 600;
}

/* Buttons */
.btn-primary {
  padding: 9px 15px;
  border: none;
  border-radius: 8px;
  background: #0284c7;
  color: #ffffff;
  font-size: 13.5px;
  font-weight: 700;
  cursor: pointer;
  white-space: nowrap;
}

.btn-primary:hover:not(:disabled) {
  background: #0369a1;
}

.btn-primary:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.btn-secondary {
  padding: 8px 13px;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  background: #ffffff;
  color: #334155;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
  white-space: nowrap;
}

.btn-secondary:hover:not(:disabled) {
  background: #f8fafc;
}

.btn-secondary:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.btn-compact {
  padding: 6px 10px;
  font-size: 12.5px;
  height: 34px;
}

.btn-ghost-sm {
  padding: 4px 9px;
  border: 1px solid #cbd5e1;
  border-radius: 6px;
  background: #ffffff;
  color: #334155;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
}

.btn-ghost-sm:hover:not(:disabled) {
  background: #f1f5f9;
}

.btn-ghost-sm:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

.mi-actions {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
}

.btn-download-sm {
  padding: 3px 9px;
  border-radius: 6px;
  border: 1px solid #bae6fd;
  background-color: #f0f9ff;
  color: #0369a1;
  font-size: 0.76rem;
  font-weight: 700;
  cursor: pointer;
  white-space: nowrap;
}

.btn-download-sm:hover:not(:disabled) {
  background-color: #e0f2fe;
}

.btn-download-sm:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.btn-danger-sm {
  padding: 4px 9px;
  border: 1px solid #fecaca;
  border-radius: 6px;
  background: #fef2f2;
  color: #b91c1c;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  flex-shrink: 0;
}

.btn-danger-sm:hover {
  background: #fee2e2;
}

/* Toast（與百岳上河行程規劃一致，附帶跳轉查看按鈕） */
.seg-toast {
  position: fixed;
  bottom: 24px;
  left: 50%;
  transform: translateX(-50%);
  background: #0f172a;
  color: #f8fafc;
  padding: 10px 15px;
  border-radius: 12px;
  font-size: 13.5px;
  font-weight: 600;
  box-shadow: 0 12px 28px rgba(15, 23, 42, 0.28);
  z-index: 2600;
  max-width: min(620px, calc(100vw - 28px));
  display: flex;
  align-items: center;
  gap: 10px;
}

.seg-toast-text {
  word-break: break-word;
}

.seg-toast-jump {
  padding: 3px 9px;
  border-radius: 999px;
  border: 1px solid rgba(125, 211, 252, 0.55);
  background: rgba(2, 132, 199, 0.25);
  color: #7dd3fc;
  font-size: 12px;
  font-weight: 700;
  cursor: pointer;
  white-space: nowrap;
  flex-shrink: 0;
}

.seg-toast-jump:hover {
  background: #0284c7;
  color: #ffffff;
}

.seg-toast-close {
  background: none;
  border: none;
  color: #94a3b8;
  font-size: 14px;
  cursor: pointer;
  padding: 2px 4px;
  flex-shrink: 0;
}

.seg-toast-close:hover {
  color: #ffffff;
}

.seg-toast-fade-enter-active,
.seg-toast-fade-leave-active {
  transition: opacity 0.2s ease, transform 0.2s ease;
}

.seg-toast-fade-enter-from,
.seg-toast-fade-leave-to {
  opacity: 0;
  transform: translate(-50%, 8px);
}

/* ===== 右側固定垂直置中功能列（與百岳上河／GPX 工作台一致） ===== */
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
}

.toolbar-btn:hover:not(.disabled):not(:disabled) {
  transform: translateY(-1px);
}

.toolbar-btn.disabled,
.toolbar-btn:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.toolbar-new {
  background-color: #f0fdf4;
  color: #15803d;
  border-color: #86efac;
}

.toolbar-new:hover {
  background-color: #dcfce7;
}

.toolbar-history {
  background-color: #f1f5f9;
  color: #0f172a;
  border-color: #cbd5e1;
}

.toolbar-history:hover {
  background-color: #e2e8f0;
}

.toolbar-cloud {
  background-color: #4f46e5;
  color: #ffffff;
}

.toolbar-cloud:hover:not(:disabled) {
  background-color: #4338ca;
}

.toolbar-gpx {
  background-color: #f0f9ff;
  color: #0369a1;
  border-color: #bae6fd;
}

.toolbar-gpx:hover {
  background-color: #e0f2fe;
}

.ele-ref-strip {
  padding: 7px 11px;
  border-radius: 8px;
  background: #f0fdf4;
  border: 1px solid #bbf7d0;
  color: #166534;
  font-size: 12.5px;
}

/* 點位座標與海拔檢視彈窗 */
.wp-modal-card {
  background: #ffffff;
  width: 100%;
  max-width: 860px;
  max-height: calc(100vh - 48px);
  border-radius: 16px;
  padding: 18px 20px;
  box-shadow: 0 24px 48px rgba(15, 23, 42, 0.24);
  display: flex;
  flex-direction: column;
  gap: 14px;
  overflow: hidden;
}

.wp-modal-compact {
  max-width: 480px;
}

.wp-single-stack {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.wp-box-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
}

.wp-coord-stack {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.wp-coord-t97 {
  background: #ecfdf5;
  color: #065f46;
}

.wp-single-box {
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  padding: 11px 13px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.wp-single-label {
  font-size: 11.5px;
  font-weight: 700;
  color: #64748b;
}

.wp-single-coord {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 14px;
  font-weight: 700;
  color: #0f172a;
  word-break: break-all;
}

.wp-ele-lg {
  width: 96px !important;
  font-size: 14px !important;
  padding: 5px 8px !important;
}

.wp-ele-unit {
  font-size: 13px;
  font-weight: 700;
  color: #475569;
}

.wp-single-note {
  font-size: 12.5px;
  color: #475569;
  background: #fffbeb;
  border: 1px solid #fde68a;
  border-radius: 8px;
  padding: 8px 11px;
}

.wp-single-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.wp-gmap-btn {
  padding: 6px 11px;
  height: 34px;
  box-sizing: border-box;
  display: inline-flex;
  align-items: center;
  border: 1px solid #bae6fd;
  border-radius: 8px;
  background: #f0f9ff;
  color: #0369a1;
  font-size: 12.5px;
  font-weight: 700;
  text-decoration: none;
}

.wp-gmap-btn:hover {
  background: #e0f2fe;
}

.wp-single-footer {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  padding-top: 10px;
  border-top: 1px solid #f1f5f9;
}

.wp-stepper {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-size: 12.5px;
}

.wp-row-active {
  background: #f0f9ff;
}

.wp-modal-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  flex-wrap: wrap;
  gap: 10px;
  padding-bottom: 10px;
  border-bottom: 1px solid #e2e8f0;
}

.wp-modal-header h3 {
  margin: 0 0 3px;
  font-size: 16.5px;
  font-weight: 800;
  color: #0f172a;
}

.wp-header-ops {
  display: flex;
  align-items: center;
  gap: 8px;
}

.wp-empty {
  padding: 32px 16px;
  text-align: center;
  color: #64748b;
  font-size: 13.5px;
  background: #f8fafc;
  border: 1px dashed #cbd5e1;
  border-radius: 10px;
}

.wp-table-wrap {
  overflow: auto;
  flex: 1;
  min-height: 0;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
}

.wp-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 13px;
}

.wp-table th {
  position: sticky;
  top: 0;
  background: #f8fafc;
  border-bottom: 1px solid #e2e8f0;
  padding: 9px 10px;
  text-align: left;
  font-weight: 700;
  color: #475569;
  white-space: nowrap;
}

.wp-table td {
  padding: 9px 10px;
  border-bottom: 1px solid #f1f5f9;
  vertical-align: middle;
}

.wp-seq-badge {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  border-radius: 999px;
  background: #ea580c;
  color: #ffffff;
  font-size: 12px;
  font-weight: 800;
}

.wp-day-cell {
  white-space: nowrap;
}

.wp-time-sub,
.wp-note-sub {
  font-size: 11.5px;
  color: #64748b;
  margin-top: 2px;
}

.wp-name-cell {
  min-width: 130px;
}

.wp-ele-edit {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.wp-ele-input {
  width: 68px;
  border: 1px solid #cbd5e1;
  border-radius: 6px;
  padding: 4px 6px;
  font-size: 12.5px;
  text-align: right;
  font-weight: 700;
  color: #0f172a;
}

.wp-coord-code {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 12px;
  background: #f1f5f9;
  color: #0f172a;
  padding: 3px 7px;
  border-radius: 5px;
  white-space: nowrap;
}

.wp-ops {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  white-space: nowrap;
}

.wp-gmap-link {
  padding: 4px 8px;
  border: 1px solid #bae6fd;
  border-radius: 6px;
  background: #f0f9ff;
  color: #0369a1;
  font-size: 12px;
  font-weight: 600;
  text-decoration: none;
}

.wp-gmap-link:hover {
  background: #e0f2fe;
}

.toolbar-import {
  color: #475569;
  background-color: #f8fafc;
  border-color: #cbd5e1;
}

.toolbar-import:hover {
  background-color: #f1f5f9;
  color: #0f172a;
}

.toolbar-save {
  color: #7c3aed;
  background-color: #f5f3ff;
  border-color: #ddd6fe;
}

.toolbar-save:hover {
  background-color: #ede9fe;
}

.toolbar-copy {
  color: #ffffff;
  background-color: #0284c7;
  border-color: #0284c7;
}

.toolbar-copy:hover {
  background-color: #0369a1;
}

.toolbar-copy.copied {
  background-color: #0f766e;
  border-color: #0f766e;
}

.toolbar-excel {
  color: #ffffff;
  background-color: #15803d;
  border-color: #15803d;
}

.toolbar-excel:hover:not(:disabled) {
  background-color: #166534;
}

.toolbar-badge {
  position: absolute;
  top: -4px;
  right: -4px;
  min-width: 18px;
  height: 18px;
  padding: 0 4px;
  border-radius: 999px;
  background-color: #0284c7;
  color: #ffffff;
  font-size: 0.68rem;
  font-weight: 700;
  line-height: 14px;
  text-align: center;
  border: 2px solid #ffffff;
  box-sizing: border-box;
}

.toolbar-icon {
  width: 20px;
  height: 20px;
  flex-shrink: 0;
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

/* ===== 側滑抽屜：雲端共享實測行程 ===== */
.drawer-backdrop {
  position: fixed;
  inset: 0;
  background-color: rgba(15, 23, 42, 0.45);
  display: flex;
  justify-content: flex-end;
  z-index: 2500;
}

.history-drawer {
  width: 100%;
  max-width: 440px;
  height: 100%;
  background-color: #ffffff;
  display: flex;
  flex-direction: column;
  box-shadow: -8px 0 28px rgba(15, 23, 42, 0.16);
}

.drawer-header {
  padding: 18px 20px;
  border-bottom: 1px solid #e2e8f0;
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
}

.drawer-header h3 {
  margin: 0;
  font-size: 1.08rem;
  color: #0f172a;
}

.drawer-sub {
  margin: 4px 0 0;
  font-size: 0.78rem;
  color: #64748b;
}

.btn-close-panel {
  background: none;
  border: none;
  font-size: 1.1rem;
  color: #64748b;
  cursor: pointer;
}

.drawer-controls {
  padding: 14px 20px;
  border-bottom: 1px solid #f1f5f9;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.drawer-tabs {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

.drawer-tab {
  padding: 5px 12px;
  border-radius: 999px;
  border: 1px solid #cbd5e1;
  background-color: #ffffff;
  color: #475569;
  font-size: 0.8rem;
  font-weight: 600;
  cursor: pointer;
}

.drawer-tab.active {
  background-color: #0284c7;
  border-color: #0284c7;
  color: #ffffff;
}

.drawer-body {
  flex: 1;
  overflow-y: auto;
  padding: 16px 20px;
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.history-empty {
  text-align: center;
  padding: 28px 16px;
  font-size: 0.88rem;
  color: #94a3b8;
}

.history-card {
  background-color: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  padding: 13px 14px;
  display: flex;
  flex-direction: column;
  gap: 8px;
  cursor: pointer;
  transition: all 0.15s;
}

.history-card:hover {
  border-color: #0284c7;
  background-color: #f0f9ff;
}

.history-card.active {
  border-color: #0284c7;
  background-color: #e0f2fe;
}

.history-card-top {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 8px;
}

.history-title-wrap {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}

.history-card-title {
  font-size: 0.95rem;
  color: #0f172a;
  word-break: break-word;
}

.active-pill {
  font-size: 0.72rem;
  font-weight: 700;
  background-color: #0284c7;
  color: #ffffff;
  padding: 1px 7px;
  border-radius: 999px;
}

.author-tag {
  font-size: 0.76rem;
  font-weight: 600;
  color: #0369a1;
  background-color: #e0f2fe;
  padding: 2px 8px;
  border-radius: 999px;
  white-space: nowrap;
  flex-shrink: 0;
}

.history-card-desc {
  margin: 0;
  font-size: 0.82rem;
  color: #475569;
  line-height: 1.45;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.history-card-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  font-size: 0.8rem;
  font-weight: 600;
  color: #334155;
}

.history-card-footer {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  padding-top: 6px;
  border-top: 1px dashed #cbd5e1;
}

.history-time {
  font-size: 0.75rem;
  color: #64748b;
}

.history-card-btns {
  display: flex;
  gap: 6px;
}

.history-load-btn {
  background-color: #0284c7;
  color: #ffffff;
  border: none;
  padding: 4px 10px;
  border-radius: 6px;
  font-size: 0.76rem;
  font-weight: 600;
  cursor: pointer;
}

.history-load-btn:hover {
  background-color: #0369a1;
}

.history-del-btn {
  background-color: #fff1f2;
  color: #be123c;
  border: 1px solid #fecdd3;
  padding: 4px 10px;
  border-radius: 6px;
  font-size: 0.76rem;
  font-weight: 600;
  cursor: pointer;
}

.history-del-btn:hover {
  background-color: #ffe4e6;
}

/* ===== 儲存至雲端彈窗 ===== */
.cloud-modal-backdrop {
  position: fixed;
  inset: 0;
  background-color: rgba(15, 23, 42, 0.45);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 16px;
  z-index: 2550;
}

.cloud-modal-card {
  background-color: #ffffff;
  width: 100%;
  max-width: 500px;
  max-height: 90vh;
  overflow-y: auto;
  border-radius: 14px;
  padding: 22px;
  box-shadow: 0 20px 25px -5px rgba(15, 23, 42, 0.15);
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.cloud-modal-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.cloud-modal-header h3 {
  margin: 0;
  font-size: 1.08rem;
  color: #0f172a;
}

.cloud-summary-box {
  background-color: #eef2ff;
  border: 1px solid #c7d2fe;
  color: #3730a3;
  border-radius: 8px;
  padding: 10px 12px;
  font-size: 0.83rem;
  font-weight: 600;
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
}

.cloud-form-group {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.cloud-form-group label {
  font-size: 0.85rem;
  font-weight: 600;
  color: #334155;
}

.save-mode-group {
  display: flex;
  flex-direction: column;
  gap: 8px;
  background-color: #f8fafc;
  padding: 10px 12px;
  border-radius: 8px;
  border: 1px solid #e2e8f0;
}

.radio-option {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.88rem;
  font-weight: 500 !important;
  color: #1e293b !important;
  cursor: pointer;
}

.cloud-textarea {
  width: 100%;
  box-sizing: border-box;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  padding: 9px 11px;
  font-size: 0.88rem;
  font-family: inherit;
  resize: vertical;
}

.cloud-textarea:focus {
  outline: none;
  border-color: #0284c7;
}

.cloud-modal-footer {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}

@media (max-width: 960px) {
  .seg-workspace {
    grid-template-columns: minmax(0, 1fr);
  }
  .info-panel {
    min-height: auto;
  }
  .leaflet-main {
    flex: none;
    height: 400px;
    min-height: 400px;
  }
  .modal-split-body {
    grid-template-columns: minmax(0, 1fr);
  }
  .leaflet-modal-map {
    height: 280px;
  }
}

@media (max-width: 640px) {
  .seg-page {
    padding: 12px 10px 76px;
  }
  .seg-header,
  .seg-card {
    padding: 14px;
  }
  .floating-toolbar {
    right: 6px;
    left: 6px;
    bottom: 6px;
    top: auto;
    transform: none;
    flex-direction: row;
    justify-content: space-between;
    overflow-x: auto;
    scrollbar-width: none;
    padding: 5px 5px;
    padding-bottom: max(5px, env(safe-area-inset-bottom));
    border-radius: 14px;
    gap: 3px;
  }
  .floating-toolbar::-webkit-scrollbar {
    display: none;
  }
  .toolbar-divider {
    display: none;
  }
  .toolbar-btn {
    flex: 1 1 0;
    min-width: 38px;
    width: auto;
    height: auto;
    padding: 5px 2px;
    gap: 2px;
    border-radius: 9px;
  }
  .toolbar-badge {
    top: -3px;
    right: 0;
    min-width: 15px;
    height: 15px;
    font-size: 0.6rem;
    line-height: 11px;
  }
  .toolbar-icon {
    width: 16px;
    height: 16px;
  }
  .mobile-label {
    display: block;
    font-size: 0.62rem;
    font-weight: 700;
    line-height: 1;
    white-space: nowrap;
  }
  .toolbar-tooltip {
    display: none;
  }
  .seg-toast {
    bottom: 68px;
  }
  .seg-header-actions {
    width: 100%;
  }
  .seg-header-actions button {
    flex: 1 1 auto;
  }
  .jump-select {
    width: 100%;
    flex: 1 1 100%;
  }
  .map-toolbar-actions {
    width: 100%;
    flex-wrap: wrap;
  }
  .leaflet-main {
    flex: none;
    height: 340px;
    min-height: 340px;
  }
  .pi-extra-inputs {
    grid-template-columns: minmax(0, 1fr);
  }
  .atp-grid {
    grid-template-columns: minmax(0, 1fr);
  }
  .seg-modal-card {
    padding: 14px;
    max-height: 94vh;
  }
}
</style>
