<script setup>
import { ref, computed, watch, nextTick, onMounted, onBeforeUnmount } from "vue";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { parseSmartCoords, latLonToTwd97 } from "../utils/coordParser";
import {
  sampleCatchmentAndElevation,
  sampleElevationOnly,
  createCatchmentOverlayLayer,
  buildAccTwDeepLink
} from "../utils/catchmentTiles";
import { calcTaiwanSunTimes } from "../utils/solarCalc";
import { TAIWAN_OUTDOOR_PLACES } from "../data/taiwanOutdoorPlaces";
import FeatureHelpModal from "../components/FeatureHelpModal.vue";
import { useAuth } from "../composables/useAuth";

const { isGuest } = useAuth();

const activeMainTab = ref("point"); // "point"（定點查詢）| "cwa"（全台天氣觀測）
const isPointTab = computed(() => activeMainTab.value === "point");

// ===== 全台警特報與設定狀態 =====
const overviewLoading = ref(false);
const cwaConfigured = ref(true);
const serverTimeTw = ref("");
const alerts = ref([]);
const alertsExpanded = ref(false);

// ===== 分頁三：全台天氣觀測圖資 =====
const MAP_CATEGORIES = [
  { id: "radar", label: "雷達回波" },
  { id: "rainfall", label: "雨量實測" },
  { id: "qpf", label: "降雨預報" },
  { id: "pressure", label: "氣壓／天氣圖" },
  { id: "moisture", label: "水氣動態" },
  { id: "snowline", label: "雪線／0°C線" },
  { id: "satellite", label: "衛星雲圖" },
  { id: "wave", label: "波浪預報" },
  { id: "typhoon", label: "颱風動態" }
];

// 水氣動態大圖（Windy 互動嵌入）狀態
const moistureOverlay = ref("rh"); // "rh" | "clouds" | "rain"
const moistureLevel = ref("850h"); // "surface" | "850h" | "700h"
const moistureProduct = ref("ecmwf"); // "ecmwf" | "gfs" | "icon"

const MOISTURE_OVERLAYS = [
  { id: "rh", label: "相對濕度（水氣）" },
  { id: "clouds", label: "雲量分佈" },
  { id: "rain", label: "降雨與鋒面" }
];

const MOISTURE_LEVELS = [
  { id: "surface", label: "地面" },
  { id: "850h", label: "850hPa（1,500m）" },
  { id: "700h", label: "700hPa（3,000m）" }
];

const MOISTURE_PRODUCTS = [
  { id: "ecmwf", label: "ECMWF 歐洲" },
  { id: "gfs", label: "GFS 美國" },
  { id: "icon", label: "ICON 德國" }
];

const windyMoistureUrl = computed(() => {
  const level = moistureOverlay.value === "rh" ? moistureLevel.value : "surface";
  const params = new URLSearchParams({
    lat: "23.700",
    lon: "121.000",
    detailLat: "23.700",
    detailLon: "121.000",
    width: "900",
    height: "540",
    zoom: "7",
    level,
    overlay: moistureOverlay.value,
    product: moistureProduct.value,
    menu: "",
    message: "true",
    marker: "",
    calendar: "now",
    pressure: "true",
    type: "map",
    location: "coordinates",
    detail: "",
    metricWind: "m/s",
    metricTemp: "°C",
    radarRange: "-1"
  });
  return `https://embed.windy.com/embed2.html?${params.toString()}`;
});

const windyMoistureFullLink = computed(
  () => `https://www.windy.com/?${moistureOverlay.value},23.70,121.00,7`
);

// 全台雪線／0°C 線與高山降雪監測狀態
const snowlineModel = ref("best_match");
const snowlineData = ref(null);
const snowlineLoading = ref(false);
const snowlineError = ref("");
const snowlineCache = ref({});
const selectedSnowPeakId = ref("hehuan");
const snowPeakFilter = ref("active"); // "active"（僅可能下雪／結冰山區）| "all"（全部 7 座指標山區）
const snowWindyOverlay = ref("deg0"); // "deg0" | "temp700" | "temp850" | "snowAccu" | "snowcover" | "ptype"
const snowWindyProduct = ref("ecmwf"); // "ecmwf" | "gfs" | "icon"

const SNOW_WINDY_OVERLAYS = [
  { id: "deg0", label: "0°C 線（雪線高度）", overlay: "deg0", level: "surface" },
  { id: "temp700", label: "700hPa 氣溫（約3,000m）", overlay: "temp", level: "700h" },
  { id: "temp850", label: "850hPa 氣溫（約1,500m）", overlay: "temp", level: "850h" },
  { id: "snowAccu", label: "未來降雪量", overlay: "snowAccu", level: "surface" },
  { id: "snowcover", label: "積雪深度", overlay: "snowcover", level: "surface" },
  { id: "ptype", label: "雨雪型態", overlay: "ptype", level: "surface" }
];

const activeSnowOverlaySpec = computed(
  () => SNOW_WINDY_OVERLAYS.find((o) => o.id === snowWindyOverlay.value) || SNOW_WINDY_OVERLAYS[0]
);

const windySnowUrl = computed(() => {
  const spec = activeSnowOverlaySpec.value;
  const params = new URLSearchParams({
    lat: "23.700",
    lon: "121.000",
    detailLat: "23.700",
    detailLon: "121.000",
    width: "900",
    height: "540",
    zoom: "7",
    level: spec.level,
    overlay: spec.overlay,
    product: snowWindyProduct.value,
    menu: "",
    message: "true",
    marker: "",
    calendar: "now",
    pressure: "true",
    type: "map",
    location: "coordinates",
    detail: "",
    metricWind: "m/s",
    metricTemp: "°C",
    radarRange: "-1"
  });
  return `https://embed.windy.com/embed2.html?${params.toString()}`;
});

const windySnowFullLink = computed(() => {
  const spec = activeSnowOverlaySpec.value;
  const levelPart = spec.level !== "surface" ? `-${spec.level}` : "";
  return `https://www.windy.com/?${spec.overlay}${levelPart},23.70,121.00,7`;
});

const cwaTempMapItem = computed(() => snowlineData.value?.cwa_temp_map || null);

const snowAlertPeaks = computed(() =>
  (snowlineData.value?.peaks || []).filter((p) => p.snow_risk && p.snow_risk !== "none")
);

const visibleSnowPeaks = computed(() => {
  const all = snowlineData.value?.peaks || [];
  if (snowPeakFilter.value === "active") {
    return snowAlertPeaks.value;
  }
  return all;
});

const selectedSnowPeak = computed(() => {
  const list = visibleSnowPeaks.value.length ? visibleSnowPeaks.value : snowlineData.value?.peaks || [];
  if (!list.length) return null;
  return list.find((p) => p.id === selectedSnowPeakId.value) || list[0];
});

// Open-Meteo 數值模式選項（用於定點高空雲霧／風速與預報雨量 mm 切換比對）
const OPEN_METEO_MODEL_OPTIONS = [
  { key: "best_match", short: "綜合", label: "綜合" },
  { key: "ecmwf_ifs025", short: "ECMWF", label: "ECMWF 歐洲" },
  { key: "gfs_seamless", short: "GFS", label: "GFS 美國" },
  { key: "jma_seamless", short: "JMA", label: "JMA 日本" },
  { key: "icon_seamless", short: "ICON", label: "ICON 德國" }
];
const COMPARE_MODEL_KEYS = ["ecmwf_ifs025", "gfs_seamless", "jma_seamless", "icon_seamless"];

const WAVE_LEGEND = [
  { color: "#c8e6a0", label: "< 2 公尺", desc: "小浪～中浪，海面相對平穩" },
  { color: "#fde068", label: "約 2 公尺", desc: "中浪，海岸、獨木舟／SUP 需留意浪況" },
  { color: "#f6a65b", label: "2～3 公尺", desc: "中浪轉大浪，礁岩與出海口易打浪濕滑" },
  { color: "#ec6e5b", label: "3～4 公尺", desc: "大浪，易有瘋狗浪、部分船班晃動或停航" },
  { color: "#df79b5", label: "4～5 公尺+", desc: "巨浪（強季風或颱風外圍），海邊活動危險" }
];

const activeCategory = ref("rainfall");
const categoryCache = ref({});
const categoryLoading = ref(false);
const categoryError = ref("");
const activeItemKey = ref("");
const pressureViewMode = ref("grid"); // "grid" | "hero"
const imgErrorMap = ref({});
const lightboxUrl = ref("");
const lightboxTitle = ref("");

const isSnapshotMode = computed(() => Boolean(activeSnapshot.value));

const snapshotChartsList = computed(() =>
  Array.isArray(activeSnapshot.value?.charts) ? activeSnapshot.value.charts : []
);

const snapshotHasCharts = computed(() => snapshotChartsList.value.length > 0);

const snapshotHasPoint = computed(() => {
  const s = activeSnapshot.value;
  return Boolean(
    s &&
      s.point_data &&
      typeof s.point_data === "object" &&
      Object.keys(s.point_data).length > 0 &&
      s.lat !== null &&
      s.lat !== undefined &&
      s.lon !== null &&
      s.lon !== undefined
  );
});

const snapshotChartsByCat = computed(() => {
  const grouped = {};
  for (const ch of snapshotChartsList.value) {
    const cat = ch.category || SNAPSHOT_CHART_OPTIONS.find((o) => o.id === ch.key)?.cat || "";
    if (!cat) continue;
    if (!grouped[cat]) grouped[cat] = [];
    const opt = SNAPSHOT_CHART_OPTIONS.find((o) => o.id === ch.key);
    const titleStr = ch.title || opt?.label || "氣象圖";
    const shortStr =
      cat === "pressure" && ch.key !== "F-C0035-001" && titleStr.includes("·")
        ? titleStr.split("·")[1]?.trim() || opt?.label || titleStr
        : opt?.label || titleStr;
    grouped[cat].push({
      key: ch.key,
      dataset_id: ch.key,
      title: titleStr,
      short_title: shortStr,
      url: ch.url || "",
      issued_at: ch.issued_at || "",
      category: cat,
      available: true
    });
  }
  return grouped;
});

function isCategoryAvailableInSnapshot(catId) {
  if (!isSnapshotMode.value) return true;
  if (catId === "moisture" || catId === "snowline") return false;
  return (snapshotChartsByCat.value[catId]?.length || 0) > 0;
}

const currentCategoryItems = computed(() => {
  if (isSnapshotMode.value) {
    return snapshotChartsByCat.value[activeCategory.value] || [];
  }
  return categoryCache.value[activeCategory.value] || [];
});

// 快照模式下保留完整子項目按鈕，未封存的項目以 disabled 灰階顯示
const displaySubPillItems = computed(() => {
  if (!isSnapshotMode.value) {
    return currentCategoryItems.value.map((it) => ({ ...it, available: true }));
  }
  const catId = activeCategory.value;
  const savedList = snapshotChartsByCat.value[catId] || [];
  const savedByKey = new Map(savedList.map((it) => [it.key, it]));
  const allOpts = SNAPSHOT_CHART_OPTIONS.filter((o) => o.cat === catId);
  if (!allOpts.length) return savedList;
  return allOpts.map((opt) => {
    const saved = savedByKey.get(opt.id);
    if (saved) return saved;
    return {
      key: opt.id,
      dataset_id: opt.id,
      title: opt.label,
      short_title: opt.label,
      url: "",
      issued_at: "",
      category: catId,
      available: false
    };
  });
});

const activeMapItem = computed(() => {
  const list = currentCategoryItems.value;
  if (!list.length) return null;
  return list.find((it) => it.key === activeItemKey.value) || list[0];
});

const isPressureGallery = computed(() => {
  if (activeCategory.value !== "pressure") return false;
  return isSnapshotMode.value
    ? currentCategoryItems.value.length > 0
    : currentCategoryItems.value.length > 1;
});

const pressureHeroItem = computed(() =>
  isPressureGallery.value
    ? currentCategoryItems.value.find((it) => it.key === "F-C0035-001") || null
    : null
);

const pressureGridItems = computed(() =>
  isPressureGallery.value
    ? currentCategoryItems.value.filter((it) => it.key !== "F-C0035-001")
    : []
);

const snapshotHasPressureHero = computed(() => Boolean(pressureHeroItem.value));
const snapshotHasPressureGrid = computed(() => pressureGridItems.value.length > 0);

function isModelAvailableInSnapshot(modelKey) {
  if (!isSnapshotMode.value) return true;
  if (modelKey === "best_match") {
    return Boolean(pointData.value?.open_meteo);
  }
  return Boolean(omModelsMap.value && omModelsMap.value[modelKey]);
}

const snapshotHasCompareModels = computed(
  () => !isSnapshotMode.value || Object.keys(omModelsMap.value || {}).length > 0
);

function getItemImageSrc(item) {
  if (!item) return "";
  if (imgErrorMap.value[item.key] === "fallback" && item.fallback_url) {
    return item.fallback_url;
  }
  return item.url || "";
}

const activeImageSrc = computed(() => getItemImageSrc(activeMapItem.value));

// ===== 分頁二：定點測站與水文查詢 =====
const searchInput = ref("");
const searchOpen = ref(false);
const remoteSuggestions = ref([]);
const remoteSearching = ref(false);
const searchError = ref("");
let searchDebounceTimer = null;

const QUICK_PICKS = [
  { name: "梅花溪", lat: 24.6778, lon: 121.2063 },
  { name: "黃金峽谷", lat: 24.0933, lon: 121.5844 },
  { name: "玉山主峰", lat: 23.47, lon: 120.9573 },
  { name: "南湖山屋", lat: 24.3672, lon: 121.4384 },
  { name: "帖比倫峽谷", lat: 24.16, lon: 121.213 }
];

const recentQueries = ref([]); // 每個帳號各自保存的最近 5 筆查詢紀錄

const selectedPoint = ref(null); // { lat, lon, label, formatLabel }
const pointLoading = ref(false);
const pointError = ref("");
const pointData = ref(null);

const catchmentLoading = ref(false);
const catchmentData = ref(null);
const catchmentCoordKey = ref("");
const pointElevationM = ref(null);
const townElevationM = ref(null);
let pointQuerySeq = 0;

const forecastMode = ref("3d"); // "3d" | "7d"
const weatherReportTab = ref("forecast"); // "forecast" | "cloud" | "hydrology"
const isHydrologyView = computed(
  () => activeMainTab.value === "point" && weatherReportTab.value === "hydrology"
);
const liveStationsExpanded = ref(false);
const nearestLiveStation = computed(() => {
  const list = pointData.value?.weather_stations || [];
  return list.length ? list[0] : null;
});
const nearestStationEstTemp = computed(() => {
  const st = nearestLiveStation.value;
  const ptEle = effectiveElevationM.value;
  if (!st || st.temp === null || st.temp === undefined || st.altitude_m === null || st.altitude_m === undefined) {
    return null;
  }
  if (ptEle === null || ptEle === undefined) return null;
  const deltaM = ptEle - Number(st.altitude_m);
  if (Math.abs(deltaM) < 300) return null;
  const est = Math.round((Number(st.temp) - (deltaM / 1000) * 6.0) * 10) / 10;
  return { est, deltaM: Math.round(deltaM) };
});
function getStationRain1hVal(st) {
  if (!st) return null;
  if (st.rain_1h !== null && st.rain_1h !== undefined) return Number(st.rain_1h);
  if (st.rain_now !== null && st.rain_now !== undefined) return Number(st.rain_now);
  return null;
}
function getStationLiveBadge(st) {
  if (!st) return { text: "—", tone: "neutral" };
  const wx = String(st.weather || "").trim();
  const r1 = getStationRain1hVal(st);
  const t = st.temp !== null && st.temp !== undefined ? Number(st.temp) : null;
  if (wx.includes("雪") || wx.includes("霰") || wx.includes("冰")) {
    return { text: `❄️ ${wx}`, tone: "snow" };
  }
  if (wx.includes("雨") || (r1 !== null && r1 > 0)) {
    if (t !== null && t <= 1.5) {
      return { text: `🌨️ ${wx && wx !== "不明" ? wx : "降水"}・近冰點`, tone: "snow" };
    }
    return { text: `🌧️ ${wx && wx !== "不明" ? wx : "有雨"}`, tone: "rain" };
  }
  if (t !== null && t <= 1.0) {
    return { text: `🧊 ${wx && wx !== "不明" ? wx : "低溫結冰"}`, tone: "snow" };
  }
  return { text: wx && wx !== "不明" ? wx : "無明顯降雨", tone: "neutral" };
}
const cloudRangeMode = ref("3d"); // "3d" | "7d"
const cloudTimeIdx = ref(0);
const selectedOmModel = ref("best_match");
const omModelsMap = ref({});
const omModelsLoading = ref(false);
const omModelsError = ref("");
const omModelsCoordKey = ref("");
const showModelCompare = ref(false);
const compareMetric = ref("rain"); // "all" | "rain" | "wind" | "rh" | "temp"
const compareRange = ref("3d"); // "3d" | "7d"
const compareDateFilter = ref("all"); // "all" | "YYYY-MM-DD"
const gpsLoading = ref(false);

// ===== 個人天氣快照與事後復盤（僅限正式會員本人存取） =====
const SNAPSHOT_CHART_GROUPS = [
  {
    key: "radar",
    title: "雷達回波",
    items: [
      { id: "O-A0058-003", cat: "radar", label: "台灣鄰近雷達回波", defaultChecked: true },
      { id: "O-A0058-001", cat: "radar", label: "大範圍雷達回波", defaultChecked: false }
    ]
  },
  {
    key: "pressure",
    title: "氣壓／天氣圖（實況＋一週 8 天預測）",
    items: [
      { id: "F-C0035-001", cat: "pressure", label: "最新地面天氣圖（實況大圖）", defaultChecked: false },
      { id: "F-C0035-006", cat: "pressure", label: "氣壓預測 今日（第 0 天）", defaultChecked: true },
      { id: "F-C0035-007", cat: "pressure", label: "氣壓預測 +1 日", defaultChecked: true },
      { id: "F-C0035-008", cat: "pressure", label: "氣壓預測 +2 日", defaultChecked: true },
      { id: "F-C0035-009", cat: "pressure", label: "氣壓預測 +3 日", defaultChecked: true },
      { id: "F-C0035-010", cat: "pressure", label: "氣壓預測 +4 日", defaultChecked: true },
      { id: "F-C0035-011", cat: "pressure", label: "氣壓預測 +5 日", defaultChecked: true },
      { id: "F-C0035-012", cat: "pressure", label: "氣壓預測 +6 日", defaultChecked: true },
      { id: "F-C0035-013", cat: "pressure", label: "氣壓預測 +7 日", defaultChecked: true }
    ]
  },
  {
    key: "qpf",
    title: "定量降雨預報",
    items: [
      { id: "F-C0035-015", cat: "qpf", label: "定量降水 0–12h", defaultChecked: true },
      { id: "F-C0035-017", cat: "qpf", label: "定量降水 12–24h", defaultChecked: true },
      { id: "F-C0035-023", cat: "qpf", label: "定量降水 24–36h", defaultChecked: false },
      { id: "F-C0035-024", cat: "qpf", label: "定量降水 36–48h", defaultChecked: false }
    ]
  },
  {
    key: "rainfall",
    title: "雨量實測",
    items: [
      { id: "rain_today", cat: "rainfall", label: "今日累積雨量", defaultChecked: true },
      { id: "rain_yesterday", cat: "rainfall", label: "昨日累積雨量", defaultChecked: false },
      { id: "rain_day_before", cat: "rainfall", label: "前日累積雨量", defaultChecked: false },
      { id: "rain_qzk8", cat: "rainfall", label: "近 2 日累積雨量", defaultChecked: false },
      { id: "rain_qzl8", cat: "rainfall", label: "近 3 日累積雨量", defaultChecked: false },
      { id: "rain_qzm8", cat: "rainfall", label: "近 4 日累積雨量", defaultChecked: false },
      { id: "rain_qzn8", cat: "rainfall", label: "近 5 日累積雨量", defaultChecked: false }
    ]
  },
  {
    key: "satellite",
    title: "衛星雲圖",
    items: [
      { id: "O-C0042-008", cat: "satellite", label: "色調強化衛星雲圖", defaultChecked: false },
      { id: "O-C0042-006", cat: "satellite", label: "紅外線衛星雲圖", defaultChecked: false }
    ]
  },
  {
    key: "other",
    title: "波浪與颱風",
    items: [
      { id: "F-C0035-020", cat: "wave", label: "波浪分析預報圖", defaultChecked: false },
      { id: "W-C0034-005", cat: "typhoon", label: "颱風路徑潛勢圖", defaultChecked: false }
    ]
  }
];
const SNAPSHOT_CHART_OPTIONS = SNAPSHOT_CHART_GROUPS.flatMap((g) => g.items);
const DEFAULT_SNAPSHOT_CHART_IDS = SNAPSHOT_CHART_OPTIONS.filter(
  (c) => c.defaultChecked
).map((c) => c.id);

const weatherSnapshots = ref([]);
const snapshotsQuota = ref({ used: 0, limit: 10 });
const snapshotsLoading = ref(false);
const snapshotsError = ref("");
const snapshotsSearch = ref("");
const showSnapshotsDrawer = ref(false);

const showSaveSnapshotModal = ref(false);
const snapshotSaving = ref(false);
const snapshotSaveStep = ref("");
const snapshotSaveError = ref("");
const snapFormTitle = ref("");
const snapFormNote = ref("");
const snapSelectedChartIds = ref([...DEFAULT_SNAPSHOT_CHART_IDS]);

const activeSnapshot = ref(null);
const activeSnapshotLoading = ref(false);
const snapshotReviewNote = ref("");
const snapshotNoteSaving = ref(false);
const liveStateBackup = ref(null);

const wxToastMessage = ref("");
let wxToastTimer = null;

function showWxToast(msg, duration = 3500) {
  wxToastMessage.value = msg;
  if (wxToastTimer) clearTimeout(wxToastTimer);
  wxToastTimer = setTimeout(() => {
    wxToastMessage.value = "";
    wxToastTimer = null;
  }, duration);
}

function clearWxToast() {
  if (wxToastTimer) {
    clearTimeout(wxToastTimer);
    wxToastTimer = null;
  }
  wxToastMessage.value = "";
}

const isSnapshotQuotaFull = computed(
  () =>
    snapshotsQuota.value.limit !== null &&
    snapshotsQuota.value.used >= snapshotsQuota.value.limit
);

const filteredSnapshots = computed(() => {
  const kw = snapshotsSearch.value.trim().toLowerCase();
  if (!kw) return weatherSnapshots.value;
  return weatherSnapshots.value.filter((s) =>
    [s.title, s.stage_tag, s.location_label, s.note, s.captured_at]
      .join(" ")
      .toLowerCase()
      .includes(kw)
  );
});

const activeOmModelMeta = computed(
  () =>
    OPEN_METEO_MODEL_OPTIONS.find((m) => m.key === selectedOmModel.value) ||
    OPEN_METEO_MODEL_OPTIONS[0]
);

const activeOmHourlyPrecip = computed(() => {
  if (selectedOmModel.value !== "best_match") {
    const m = omModelsMap.value[selectedOmModel.value];
    if (m?.hourly_precip && Object.keys(m.hourly_precip).length > 0) {
      return m.hourly_precip;
    }
  }
  return pointData.value?.open_meteo_hourly_precip || null;
});

const activeOmHourlySnow = computed(() => {
  if (selectedOmModel.value !== "best_match") {
    const m = omModelsMap.value[selectedOmModel.value];
    if (m?.hourly_snow && Object.keys(m.hourly_snow).length > 0) {
      return m.hourly_snow;
    }
  }
  return pointData.value?.open_meteo_hourly_snow || null;
});

const activeOmCloudProfile = computed(() => {
  if (selectedOmModel.value !== "best_match") {
    const m = omModelsMap.value[selectedOmModel.value];
    if (Array.isArray(m?.cloud_profile) && m.cloud_profile.length > 0) {
      return m.cloud_profile;
    }
  }
  return pointData.value?.cloud_profile || [];
});

function interpolateUpperTempAtEle(levels, eleM) {
  if (!levels || typeof levels !== "object" || eleM === null || eleM === undefined) return null;
  const pts = [];
  const pairs = [
    ["925hPa", 750],
    ["850hPa", 1500],
    ["800hPa", 2000],
    ["700hPa", 3000],
    ["600hPa", 4200]
  ];
  for (const [key, alt] of pairs) {
    const t = levels[key]?.temp;
    if (t !== null && t !== undefined && Number.isFinite(Number(t))) {
      pts.push([alt, Number(t)]);
    }
  }
  if (!pts.length) return null;
  if (eleM <= pts[0][0]) {
    return Math.round((pts[0][1] + (pts[0][0] - eleM) * 0.006) * 10) / 10;
  }
  for (let i = 0; i < pts.length - 1; i++) {
    const [a1, t1] = pts[i];
    const [a2, t2] = pts[i + 1];
    if (eleM >= a1 && eleM <= a2 && a2 > a1) {
      return Math.round((t1 + ((eleM - a1) / (a2 - a1)) * (t2 - t1)) * 10) / 10;
    }
  }
  const [lastA, lastT] = pts[pts.length - 1];
  return Math.round((lastT - (eleM - lastA) * 0.006) * 10) / 10;
}

function computeSlotPrecipMm(sl, defaultHours, hourlyMap) {
  if (hourlyMap && sl?.start_time) {
    const s = String(sl.start_time).trim().replace(" ", "T");
    const e = String(sl.end_time || "").trim().replace(" ", "T");
    const startMs = Date.parse(s.slice(0, 13) + ":00:00Z");
    if (Number.isFinite(startMs)) {
      let spanHours = defaultHours;
      if (e.length >= 13) {
        const endMs = Date.parse(e.slice(0, 13) + ":00:00Z");
        if (Number.isFinite(endMs) && endMs > startMs) {
          spanHours = Math.min(24, Math.max(1, Math.round((endMs - startMs) / 3600000)));
        }
      }
      let total = 0;
      let matched = 0;
      for (let h = 0; h < spanHours; h++) {
        const key = new Date(startMs + h * 3600000).toISOString().slice(0, 13);
        if (hourlyMap[key] !== undefined) {
          total += Number(hourlyMap[key]) || 0;
          matched++;
        }
      }
      if (matched > 0) {
        return Math.round(total * 10) / 10;
      }
    }
  }
  if (sl?.precip_mm !== null && sl?.precip_mm !== undefined && Number.isFinite(Number(sl.precip_mm))) {
    return Math.round(Number(sl.precip_mm) * 10) / 10;
  }
  return null;
}

function computeSlotSnowInfo(sl, defaultHours, hourlySnowMap, precipMm, cloudSlots, ptEle) {
  const empty = {
    status: "none",
    snowCm: null,
    estimated: false,
    freezingM: null,
    upperTemp: null
  };
  if (!sl?.start_time) return empty;
  const s = String(sl.start_time).trim().replace(" ", "T");
  const e = String(sl.end_time || "").trim().replace(" ", "T");
  const startMs = Date.parse(s.slice(0, 13) + ":00:00Z");
  if (!Number.isFinite(startMs)) return empty;

  let spanHours = defaultHours;
  if (e.length >= 13) {
    const endMs = Date.parse(e.slice(0, 13) + ":00:00Z");
    if (Number.isFinite(endMs) && endMs > startMs) {
      spanHours = Math.min(24, Math.max(1, Math.round((endMs - startMs) / 3600000)));
    }
  }
  const endMs = startMs + spanHours * 3600000;

  let directSnow = 0;
  let matchedSnow = false;
  if (hourlySnowMap) {
    for (let h = 0; h < spanHours; h++) {
      const key = new Date(startMs + h * 3600000).toISOString().slice(0, 13);
      if (hourlySnowMap[key] !== undefined) {
        directSnow += Number(hourlySnowMap[key]) || 0;
        matchedSnow = true;
      }
    }
  }

  let minFreeze = null;
  let minUpperTemp = null;
  if (Array.isArray(cloudSlots) && cloudSlots.length) {
    let nearestDist = Infinity;
    let nearestSlot = null;
    let foundInside = false;
    for (const csl of cloudSlots) {
      const cs = String(csl.time || "").trim().replace(" ", "T");
      const cMs = Date.parse(cs.slice(0, 13) + ":00:00Z");
      if (!Number.isFinite(cMs)) continue;
      if (cMs >= startMs && cMs < endMs) {
        foundInside = true;
        if (csl.freezing_m !== null && csl.freezing_m !== undefined) {
          minFreeze = minFreeze === null ? csl.freezing_m : Math.min(minFreeze, csl.freezing_m);
        }
        const ut = interpolateUpperTempAtEle(csl.levels, ptEle);
        if (ut !== null) {
          minUpperTemp = minUpperTemp === null ? ut : Math.min(minUpperTemp, ut);
        }
      } else {
        const dist = Math.min(Math.abs(cMs - startMs), Math.abs(cMs - endMs));
        if (dist < nearestDist) {
          nearestDist = dist;
          nearestSlot = csl;
        }
      }
    }
    if (!foundInside && nearestSlot && nearestDist <= 3 * 3600000) {
      if (nearestSlot.freezing_m !== null && nearestSlot.freezing_m !== undefined) {
        minFreeze = nearestSlot.freezing_m;
      }
      const ut = interpolateUpperTempAtEle(nearestSlot.levels, ptEle);
      if (ut !== null) minUpperTemp = ut;
    }
  }

  const hasEle = ptEle !== null && ptEle !== undefined && Number.isFinite(Number(ptEle));
  const isSnowCold =
    (hasEle && minFreeze !== null && ptEle >= minFreeze - 150) ||
    (minUpperTemp !== null && minUpperTemp <= 1.0);
  const isSleetCold =
    (hasEle && minFreeze !== null && ptEle >= minFreeze - 400) ||
    (minUpperTemp !== null && minUpperTemp <= 2.5);

  const pVal = precipMm !== null && precipMm !== undefined ? Number(precipMm) : 0;

  if (matchedSnow && directSnow >= 0.05) {
    const combined = pVal > directSnow && isSnowCold ? pVal : directSnow;
    return {
      status: "snow",
      snowCm: Math.round(combined * 10) / 10,
      estimated: false,
      freezingM: minFreeze,
      upperTemp: minUpperTemp
    };
  }
  if (pVal >= 0.1 && isSnowCold) {
    return {
      status: "snow",
      snowCm: Math.round(pVal * 10) / 10,
      estimated: true,
      freezingM: minFreeze,
      upperTemp: minUpperTemp
    };
  }
  if (pVal >= 0.1 && isSleetCold) {
    return {
      status: "sleet",
      snowCm: null,
      estimated: true,
      freezingM: minFreeze,
      upperTemp: minUpperTemp
    };
  }
  if (isSnowCold && (hasEle ? ptEle >= 1500 : true)) {
    return {
      status: "freeze",
      snowCm: null,
      estimated: false,
      freezingM: minFreeze,
      upperTemp: minUpperTemp
    };
  }
  return {
    status: "none",
    snowCm: null,
    estimated: false,
    freezingM: minFreeze,
    upperTemp: minUpperTemp
  };
}

async function loadOpenMeteoModels(force = false) {
  if (!selectedPoint.value) return;
  if (activeSnapshot.value) return;
  const cKey = `${selectedPoint.value.lat.toFixed(3)},${selectedPoint.value.lon.toFixed(3)}`;
  if (!force && omModelsCoordKey.value === cKey && Object.keys(omModelsMap.value).length > 0) {
    return;
  }
  omModelsLoading.value = true;
  omModelsError.value = "";
  try {
    const res = await fetch(
      `/api/weather/models?lat=${encodeURIComponent(selectedPoint.value.lat)}&lon=${encodeURIComponent(selectedPoint.value.lon)}`,
      { credentials: "same-origin" }
    );
    const data = await res.json();
    if (!res.ok || !data.ok) {
      throw new Error(data.error || "無法載入多模式預報資料");
    }
    omModelsMap.value = data.models || {};
    omModelsCoordKey.value = cKey;
  } catch (err) {
    omModelsError.value = err.message || "載入多模式預報失敗";
  } finally {
    omModelsLoading.value = false;
  }
}

function selectOpenMeteoModel(modelKey) {
  if (isSnapshotMode.value && !isModelAvailableInSnapshot(modelKey)) return;
  selectedOmModel.value = modelKey;
  cloudTimeIdx.value = 0;
  if (modelKey !== "best_match" && !isSnapshotMode.value) {
    loadOpenMeteoModels(false);
  }
}

function openModelCompareModal(defaultMetric = "rain") {
  if (isSnapshotMode.value && !snapshotHasCompareModels.value) return;
  compareMetric.value = defaultMetric;
  compareDateFilter.value = "all";
  showModelCompare.value = true;
  if (!isSnapshotMode.value) {
    loadOpenMeteoModels(false);
  }
}

function closeModelCompareModal() {
  showModelCompare.value = false;
}

const MOUNTAIN_LEVELS = [
  { key: "600hPa", label: "約 4,200 m", sub: "600 hPa · 玉雪山頂", eleM: 4200 },
  { key: "700hPa", label: "約 3,000 m", sub: "700 hPa · 百岳主稜", eleM: 3000 },
  { key: "800hPa", label: "約 2,000 m", sub: "800 hPa · 雲海／登山口", eleM: 2000 },
  { key: "850hPa", label: "約 1,500 m", sub: "850 hPa · 中級山／溪谷", eleM: 1500 },
  { key: "925hPa", label: "約 800 m", sub: "925 hPa · 郊山／起溯點", eleM: 800 }
];

function msToBeaufort(ms) {
  if (ms === null || ms === undefined || !Number.isFinite(ms)) return null;
  const thresholds = [0.3, 1.6, 3.4, 5.5, 8.0, 10.8, 13.9, 17.2, 20.8, 24.5, 28.5, 32.7];
  for (let i = 0; i < thresholds.length; i++) {
    if (ms < thresholds[i]) return i;
  }
  return 12;
}

const mapContainerRef = ref(null);
const searchBoxRef = ref(null);
let mapInstance = null;
let mapResizeObserver = null;
let catchmentOverlay = null;
let targetMarker = null;
let funnelCircle = null;
let stationsLayerGroup = null;

const localSuggestions = computed(() => {
  const kw = searchInput.value.trim().toLowerCase();
  if (!kw || parseSmartCoords(kw)) return [];
  return TAIWAN_OUTDOOR_PLACES.filter(
    (p) =>
      p.name.toLowerCase().includes(kw) ||
      p.subtitle.toLowerCase().includes(kw) ||
      p.category.toLowerCase().includes(kw)
  )
    .slice(0, 6)
    .map((p) => ({
      name: p.name,
      subtitle: p.subtitle,
      lat: p.lat,
      lon: p.lon,
      source: p.category
    }));
});

const mergedSuggestions = computed(() => {
  const out = [];
  const seen = new Set();
  for (const item of [...localSuggestions.value, ...remoteSuggestions.value]) {
    const key = `${item.name}:${item.lat.toFixed(3)}:${item.lon.toFixed(3)}`;
    if (seen.has(key)) continue;
    seen.add(key);
    out.push(item);
  }
  return out.slice(0, 10);
});

const selectedTwd97 = computed(() => {
  if (!selectedPoint.value) return null;
  return latLonToTwd97(selectedPoint.value.lat, selectedPoint.value.lon);
});

const activeForecast = computed(
  () => pointData.value?.forecast_3d || pointData.value?.forecast_7d || null
);

// 點位 20m DTM 海拔與對應登山高度層（定點天氣僅取海拔不產集水區，定點水文由集水區圖磚一併取得）
const effectiveElevationM = computed(() => {
  if (pointElevationM.value !== null && pointElevationM.value !== undefined) {
    return pointElevationM.value;
  }
  return catchmentData.value?.ok ? catchmentData.value.elevationM : null;
});

const autoMatchedLevel = computed(() => {
  const ptEle = effectiveElevationM.value;
  if (ptEle === null || ptEle === undefined) return MOUNTAIN_LEVELS[2];
  return MOUNTAIN_LEVELS.reduce((best, lv) =>
    Math.abs(lv.eleM - ptEle) < Math.abs(best.eleM - ptEle) ? lv : best
  );
});

// 依「點位 20m DTM 海拔 − 鄉鎮代表點 20m DTM 海拔」計算每上升 1,000m 降溫 6°C 的海拔校正值
const elevationTempAdjust = computed(() => {
  const ptEle = effectiveElevationM.value;
  const twEle = townElevationM.value;
  if (ptEle === null || ptEle === undefined || twEle === null || twEle === undefined) {
    return { applied: false, deltaM: 0, offsetC: 0, pointEle: ptEle, townEle: twEle };
  }
  const deltaM = Math.round(ptEle - twEle);
  if (Math.abs(deltaM) < 250) {
    return { applied: false, deltaM, offsetC: 0, pointEle: ptEle, townEle: twEle };
  }
  const offsetC = Math.round((-deltaM / 1000) * 6.0 * 10) / 10;
  return { applied: true, deltaM, offsetC, pointEle: ptEle, townEle: twEle };
});

function adjustTempVal(rawStr) {
  const n = parseFloat(rawStr);
  if (!Number.isFinite(n)) return null;
  const off = elevationTempAdjust.value.applied ? elevationTempAdjust.value.offsetC : 0;
  return Math.round(n + off);
}

const sunTimes = computed(() => {
  if (!selectedPoint.value) return null;
  let refDate = new Date();
  if (activeSnapshot.value?.captured_at) {
    const parsed = new Date(
      `${String(activeSnapshot.value.captured_at).slice(0, 19).replace(" ", "T")}+08:00`
    );
    if (!Number.isNaN(parsed.getTime())) {
      refDate = parsed;
    }
  }
  return calcTaiwanSunTimes(selectedPoint.value.lat, selectedPoint.value.lon, refDate);
});

function getTwWeekdayLabel(dateStr) {
  if (!dateStr || dateStr.length < 10) return dateStr || "";
  const [y, m, d] = dateStr.slice(0, 10).split("-").map(Number);
  if (!y || !m || !d) return dateStr.slice(5, 10).replace("-", "/");
  const wd = ["日", "一", "二", "三", "四", "五", "六"][new Date(Date.UTC(y, m - 1, d)).getUTCDay()];
  return `${String(m).padStart(2, "0")}/${String(d).padStart(2, "0")}（${wd}）`;
}

function isFogLikely(slot) {
  const rh = parseFloat(slot.humidity);
  const t = parseFloat(slot.temp);
  const td = parseFloat(slot.dew_point);
  if (Number.isFinite(rh) && rh >= 92) return true;
  if (Number.isFinite(t) && Number.isFinite(td) && t - td <= 1.8) return true;
  return false;
}

function parseBeaufortNum(bfStr) {
  if (!bfStr) return null;
  const m = String(bfStr).match(/\d+/);
  return m ? parseInt(m[0], 10) : null;
}

// 專家行前預報快覽（基於未來 72h 逐 3 小時預報 + 海拔校正 + 高空降雪／雪線判讀 + 日出日落）
const expertBrief = computed(() => {
  const slots = pointData.value?.forecast_3d?.slots || [];
  if (!slots.length) return null;

  const hourlyPrecip = activeOmHourlyPrecip.value;
  const hourlySnow = activeOmHourlySnow.value;
  const cloudSlots = activeOmCloudProfile.value || [];
  const ptEle = effectiveElevationM.value;

  let minAdj = Infinity;
  let maxAdj = -Infinity;
  let minRaw = Infinity;
  let maxRaw = -Infinity;
  let maxPop = -1;
  let maxPopSlot = null;
  let totalPrecip72h = 0;
  let hasPrecipData = false;
  let totalSnow72h = 0;
  let hasSnowSignal = false;
  let hasSleetSignal = false;
  let minFreeze72h = Infinity;
  let minUpperTemp72h = Infinity;
  let maxWindMs = -1;
  let maxBf = -1;
  let maxWindDir = "";
  let fogCount = 0;
  let morningMaxPop = -1;
  let afternoonMaxPop = -1;

  for (const sl of slots) {
    const rawT = parseFloat(sl.temp);
    if (Number.isFinite(rawT)) {
      minRaw = Math.min(minRaw, rawT);
      maxRaw = Math.max(maxRaw, rawT);
      const adj = adjustTempVal(sl.temp);
      if (adj !== null) {
        minAdj = Math.min(minAdj, adj);
        maxAdj = Math.max(maxAdj, adj);
      }
    }
    const pop = parseFloat(sl.pop);
    if (Number.isFinite(pop)) {
      if (pop > maxPop) {
        maxPop = pop;
        maxPopSlot = sl;
      }
      const hr = parseInt(String(sl.start_time || "").slice(11, 13), 10);
      if (Number.isFinite(hr)) {
        if (hr >= 6 && hr < 12) morningMaxPop = Math.max(morningMaxPop, pop);
        if (hr >= 12 && hr < 18) afternoonMaxPop = Math.max(afternoonMaxPop, pop);
      }
    }
    const pm = computeSlotPrecipMm(sl, 3, hourlyPrecip);
    if (pm !== null && pm >= 0) {
      totalPrecip72h += pm;
      hasPrecipData = true;
    }
    const snowInfo = computeSlotSnowInfo(sl, 3, hourlySnow, pm, cloudSlots, ptEle);
    if (snowInfo.freezingM !== null && snowInfo.freezingM < minFreeze72h) {
      minFreeze72h = snowInfo.freezingM;
    }
    if (snowInfo.upperTemp !== null && snowInfo.upperTemp < minUpperTemp72h) {
      minUpperTemp72h = snowInfo.upperTemp;
    }
    if (snowInfo.status === "snow") {
      hasSnowSignal = true;
      totalSnow72h += snowInfo.snowCm || 0;
    } else if (snowInfo.status === "sleet") {
      hasSleetSignal = true;
    }

    const ws = parseFloat(sl.wind);
    const bf = parseBeaufortNum(sl.beaufort);
    if ((Number.isFinite(ws) && ws > maxWindMs) || (bf !== null && bf > maxBf)) {
      if (Number.isFinite(ws)) maxWindMs = Math.max(maxWindMs, ws);
      if (bf !== null) maxBf = Math.max(maxBf, bf);
      if (sl.wind_dir) maxWindDir = sl.wind_dir;
    }
    if (isFogLikely(sl)) fogCount++;
  }

  const totalSnowRounded = Math.round(totalSnow72h * 10) / 10;
  const minFreezeVal = Number.isFinite(minFreeze72h) ? minFreeze72h : null;
  const minUpperVal = Number.isFinite(minUpperTemp72h) ? Math.round(minUpperTemp72h * 10) / 10 : null;
  const effectiveMinCold =
    minUpperVal !== null && ptEle !== null && ptEle >= 1800
      ? Math.min(minAdj, Math.round(minUpperVal))
      : minAdj;

  const tips = [];
  if (hasSnowSignal) {
    const snowDesc = totalSnowRounded > 0 ? `推估累計降雪約 ${totalSnowRounded} cm` : "局部陣雪機率";
    const fzDesc = minFreezeVal !== null ? `，0°C 線最低降至 ${minFreezeVal.toLocaleString()}m` : "";
    const utDesc = minUpperVal !== null ? `（高空推估低溫約 ${minUpperVal}°C）` : "";
    tips.push({
      tone: "snow",
      text: `❄️ 高山降雪提醒：未來 72h 具降雪條件（${snowDesc}${fzDesc}）${utDesc}，路面易結冰濕滑，請備妥冰爪、防寒與防水裝備。`
    });
  } else if (hasSleetSignal) {
    const fzDesc = minFreezeVal !== null ? `（0°C 線最低 ${minFreezeVal.toLocaleString()}m）` : "";
    tips.push({
      tone: "snow",
      text: `🌨️ 雨夾雪／結冰提醒：未來 72h 降水時段氣溫接近冰點${fzDesc}，高海拔步道易有凍雨、雨夾雪或黑冰，請加強防滑保暖。`
    });
  } else if (minFreezeVal !== null && ptEle !== null && ptEle >= minFreezeVal - 200) {
    const utDesc = minUpperVal !== null ? `，高空推估低溫約 ${minUpperVal}°C` : "";
    tips.push({
      tone: "cold",
      text: `🧊 結冰／結霜提醒：未來 72h 0°C 凍結線最低降至 ${minFreezeVal.toLocaleString()}m${utDesc}，夜間與背陰路段易結霜結冰。`
    });
  } else if (effectiveMinCold <= 3) {
    tips.push({
      tone: "cold",
      text: `點位推估夜間低溫約 ${effectiveMinCold}°C，高海拔易有結霜與失溫風險，請備妥保暖羽絨與防風雨層。`
    });
  } else if (effectiveMinCold <= 8) {
    tips.push({
      tone: "info",
      text: `點位推估最低溫約 ${effectiveMinCold}°C，營地停留與休息時請注意核心保暖。`
    });
  }

  if (afternoonMaxPop >= 50 && morningMaxPop >= 0 && morningMaxPop <= 30) {
    tips.push({
      tone: "rain",
      text: `呈「上午穩定（≤${morningMaxPop}%）、午後易雨（${afternoonMaxPop}%）」型態，登山建議早起登、溯溪／溪降建議中午前撤出。`
    });
  } else if (maxPop >= 60 && maxPopSlot) {
    const slotLabel = formatForecastSlotTime(maxPopSlot.start_time, maxPopSlot.end_time, false);
    tips.push({
      tone: "rain",
      text: `未來 72h 降雨機率最高達 ${maxPop}%（${slotLabel}），請密切留意雷達回波與上游雨量。`
    });
  }

  if (maxBf >= 5 || maxWindMs >= 8) {
    tips.push({
      tone: "wind",
      text: `預報風力達 ${maxBf > 0 ? `${maxBf} 級` : `${maxWindMs} m/s`}（${maxWindDir || "陣風"}），裸露稜線風寒明顯，紮營請避開風口。`
    });
  }

  if (fogCount >= Math.ceil(slots.length * 0.45)) {
    tips.push({
      tone: "fog",
      text: "多數時段濕度高且接近露點，山區易起濃霧白牆與路面濕滑，請備妥離線軌跡。"
    });
  }

  return {
    hasTemp: Number.isFinite(minAdj),
    minAdj,
    maxAdj,
    minUpperVal,
    minFreezeVal,
    hasSnowSignal,
    hasSleetSignal,
    totalSnow72h: totalSnowRounded > 0 ? totalSnowRounded : null,
    minRaw: Number.isFinite(minRaw) ? Math.round(minRaw) : null,
    maxRaw: Number.isFinite(maxRaw) ? Math.round(maxRaw) : null,
    maxPop: maxPop >= 0 ? maxPop : null,
    totalPrecip72h: hasPrecipData ? Math.round(totalPrecip72h * 10) / 10 : null,
    maxPopTime: maxPopSlot
      ? formatForecastSlotTime(maxPopSlot.start_time, maxPopSlot.end_time, false)
      : "",
    maxWindMs: maxWindMs >= 0 ? maxWindMs : null,
    maxBf: maxBf >= 0 ? maxBf : null,
    maxWindDir,
    tips: tips.slice(0, 4)
  };
});

function buildWindyDeepLink(lat, lon) {
  const lt = Number(lat).toFixed(4);
  const ln = Number(lon).toFixed(4);
  return `https://www.windy.com/${lt}/${ln}?clouds,${lt},${ln},11`;
}

// 過濾出與「最近 3 個氣象觀測站」不重複、但更靠近或具補充價值的純雨量站
const extraRainStations = computed(() => {
  const weatherNames = new Set(
    (pointData.value?.weather_stations || []).map((s) => String(s.name || "").trim())
  );
  return (pointData.value?.rain_stations || []).filter(
    (rs) => !weatherNames.has(String(rs.name || "").trim())
  );
});

// 0～4,000m 登山高度層雲霧、風速與 0°C 凍結線分析（固定完整 7 天逐 3 小時，支援多模式切換）
const cloudAnalysis = computed(() => {
  const rawSlots = activeOmCloudProfile.value || [];
  if (!rawSlots.length) return null;

  // 完整 7 天逐 3 小時（最多 56 筆 = 168h）
  const activeRaw = rawSlots.slice(0, 56);
  if (!activeRaw.length) return null;

  const ptEle = effectiveElevationM.value;
  const matchedLevel = autoMatchedLevel.value;

  let minFreeze = Infinity;
  let maxMatchedWindMs = -1;
  let whiteoutCount = 0;
  let seaOfCloudsTimes = [];

  const enriched = activeRaw.map((sl) => {
    const fz = sl.freezing_m;
    if (fz !== null && fz < minFreeze) minFreeze = fz;

    const lvMap = sl.levels || {};
    const curLv = lvMap[matchedLevel.key] || {};
    const lv700 = lvMap["700hPa"] || {};
    const lv800 = lvMap["800hPa"] || {};
    const lv850 = lvMap["850hPa"] || {};

    if (curLv.wind_ms !== null && curLv.wind_ms !== undefined && curLv.wind_ms > maxMatchedWindMs) {
      maxMatchedWindMs = curLv.wind_ms;
    }

    const cloudBaseM =
      ptEle !== null && sl.lcl_agl_m !== null ? Math.round(ptEle + sl.lcl_agl_m) : null;

    const isWhiteout = curLv.rh !== null && curLv.rh !== undefined && curLv.rh >= 85;
    const isSeaOfClouds =
      ptEle !== null &&
      ptEle >= 2200 &&
      Math.max(lv800.rh ?? 0, lv850.rh ?? 0) >= 82 &&
      (lv700.rh ?? 100) <= 72;

    const dateShort = String(sl.time || "").slice(5, 10).replace("-", "/");
    const timeShort = String(sl.time || "").slice(11, 16);
    if (isWhiteout) whiteoutCount++;
    if (isSeaOfClouds) seaOfCloudsTimes.push(`${dateShort} ${timeShort}`);

    return {
      ...sl,
      dateShort,
      timeShort,
      label: `${dateShort} ${timeShort}`,
      cloudBaseM,
      matchedRh: curLv.rh ?? null,
      matchedWindMs: curLv.wind_ms ?? null,
      matchedWindBf: msToBeaufort(curLv.wind_ms),
      matchedTemp: curLv.temp ?? null,
      isWhiteout,
      isSeaOfClouds
    };
  });

  const first = enriched[0];
  let cloudBaseStatus = "";
  if (first?.cloudBaseM !== null && ptEle !== null) {
    if (first.lcl_agl_m <= 180) {
      cloudBaseStatus = "雲底貼近點位（易起霧）";
    } else if (first.lcl_agl_m <= 600) {
      cloudBaseStatus = `雲底約高於點位 ${first.lcl_agl_m}m`;
    } else {
      cloudBaseStatus = `高於點位 ${first.lcl_agl_m}m（視野較佳）`;
    }
  }

  const rangeTag = "未來 7 天";
  const freezeRisk =
    ptEle !== null && Number.isFinite(minFreeze) && minFreeze <= ptEle + 300;

  let outlookTone = "neutral";
  let outlookText = `在 ${matchedLevel.label} 高度層，${rangeTag}雲霧與風勢變化平穩。`;
  if (seaOfCloudsTimes.length >= 2) {
    outlookTone = "sea";
    outlookText = `有機會出雲海（下方 1,500–2,000m 雲霧厚、上方 3,000m 偏乾）：留意 ${seaOfCloudsTimes.slice(0, 3).join("、")}。`;
  } else if (whiteoutCount >= Math.ceil(enriched.length * 0.45)) {
    outlookTone = "fog";
    outlookText = `點位所在高度層（${matchedLevel.label}）${rangeTag}多數時段濕度 ≥ 85%，山區易起濃霧白牆。`;
  } else if (enriched.every((s) => (s.matchedRh ?? 0) < 75)) {
    outlookTone = "clear";
    outlookText = `點位所在高度層（${matchedLevel.label}）${rangeTag}濕度偏低，高山展望與能見度佳。`;
  }

  const safeIdx = Math.min(cloudTimeIdx.value, enriched.length - 1);
  const pickedSlot = enriched[safeIdx] || enriched[0];
  const levelRows = MOUNTAIN_LEVELS.map((lv) => {
    const info = pickedSlot?.levels?.[lv.key] || {};
    const rh = info.rh ?? null;
    const windMs = info.wind_ms ?? null;
    const bf = msToBeaufort(windMs);
    let fogLabel = "—";
    let fogTone = "neutral";
    if (rh !== null) {
      if (rh >= 85) {
        fogLabel = "濃霧／白牆";
        fogTone = "fog";
      } else if (rh >= 70) {
        fogLabel = "雲氣偏重";
        fogTone = "mid";
      } else {
        fogLabel = "清晰展望";
        fogTone = "clear";
      }
    }
    return {
      ...lv,
      isCurrentElev: lv.key === matchedLevel.key,
      rh,
      windMs,
      windKmh: info.wind_kmh ?? null,
      bf,
      highWind: (bf !== null && bf >= 5) || (windMs !== null && windMs >= 8),
      temp: info.temp ?? null,
      fogLabel,
      fogTone
    };
  });

  const timeChoices = [
    { idx: 0, text: "現在" },
    { idx: 8, text: "+1日" },
    { idx: 16, text: "+2日" },
    { idx: 24, text: "+3日" },
    { idx: 32, text: "+4日" },
    { idx: 40, text: "+5日" },
    { idx: 48, text: "+6日" }
  ].filter((c) => c.idx < enriched.length);

  return {
    rangeTag,
    safeIdx,
    matchedLevel,
    currentBaseM: first?.cloudBaseM ?? null,
    cloudBaseStatus,
    minFreezeM: Number.isFinite(minFreeze) ? minFreeze : null,
    freezeRisk,
    maxMatchedWindMs: maxMatchedWindMs >= 0 ? maxMatchedWindMs : null,
    maxMatchedWindBf: maxMatchedWindMs >= 0 ? msToBeaufort(maxMatchedWindMs) : null,
    outlookTone,
    outlookText,
    pickedSlot,
    levelRows,
    timeChoices,
    trendSlots: enriched
  };
});

function setCloudRangeMode(mode) {
  cloudRangeMode.value = mode;
  cloudTimeIdx.value = 0;
}

// 4 個國際數值模式（ECMWF / GFS / JMA / ICON）並排比對摘要
const modelCompareRows = computed(() => {
  const map = omModelsMap.value || {};
  const ptEle = effectiveElevationM.value;
  let matchedLevel = MOUNTAIN_LEVELS[2];
  if (ptEle !== null) {
    matchedLevel = MOUNTAIN_LEVELS.reduce((best, lv) =>
      Math.abs(lv.eleM - ptEle) < Math.abs(best.eleM - ptEle) ? lv : best
    );
  }

  return COMPARE_MODEL_KEYS.map((mk) => {
    const meta = OPEN_METEO_MODEL_OPTIONS.find((x) => x.key === mk);
    const entry = map[mk];
    const daily = Array.isArray(entry?.daily_precip) ? entry.daily_precip.slice(0, 4) : [];
    const total3dMm = daily.length
      ? Math.round(daily.slice(0, 3).reduce((acc, d) => acc + (Number(d.mm) || 0), 0) * 10) / 10
      : null;

    const slots72 = Array.isArray(entry?.cloud_profile) ? entry.cloud_profile.slice(0, 24) : [];
    let maxWindMs = -1;
    let maxRh = -1;
    let minFreeze = Infinity;
    for (const sl of slots72) {
      const lv = sl.levels?.[matchedLevel.key] || {};
      if (lv.wind_ms !== null && lv.wind_ms !== undefined && lv.wind_ms > maxWindMs) {
        maxWindMs = lv.wind_ms;
      }
      if (lv.rh !== null && lv.rh !== undefined && lv.rh > maxRh) {
        maxRh = lv.rh;
      }
      if (sl.freezing_m !== null && sl.freezing_m !== undefined && sl.freezing_m < minFreeze) {
        minFreeze = sl.freezing_m;
      }
    }

    return {
      key: mk,
      short: meta?.short || mk,
      label: meta?.label || mk,
      ok: Boolean(entry?.ok),
      error: entry?.error || "",
      matchedLevelLabel: matchedLevel.label,
      total3dMm,
      daily,
      maxWindMs: maxWindMs >= 0 ? maxWindMs : null,
      maxWindBf: maxWindMs >= 0 ? msToBeaufort(maxWindMs) : null,
      maxRh: maxRh >= 0 ? maxRh : null,
      minFreezeM: Number.isFinite(minFreeze) ? minFreeze : null
    };
  });
});

// 4 個國際數值模式（ECMWF / GFS / JMA / ICON）逐 3 小時比對矩陣（固定完整 7 天）
const modelCompare3h = computed(() => {
  const map = omModelsMap.value || {};
  const matchedLevel = autoMatchedLevel.value;
  const ptEle = effectiveElevationM.value;
  const slotLimit = 56;

  // 建立時間軸（優先取涵蓋天數最完整的模式，最多 56 筆 = 7 天逐 3h）
  let baseProfile = [];
  for (const mk of COMPARE_MODEL_KEYS) {
    const arr = map[mk]?.cloud_profile;
    if (Array.isArray(arr) && arr.length > baseProfile.length) {
      baseProfile = arr;
    }
  }
  const timeList = baseProfile.slice(0, slotLimit).map((sl) => String(sl.time || ""));

  // 為每個模式建立 time -> slot 對照表
  const profileLookup = {};
  for (const mk of COMPARE_MODEL_KEYS) {
    const lu = new Map();
    for (const sl of map[mk]?.cloud_profile || []) {
      lu.set(String(sl.time || "").slice(0, 13), sl);
    }
    profileLookup[mk] = lu;
  }

  const datesSeen = [];
  const dateSet = new Set();
  const modelTotals = {};
  for (const mk of COMPARE_MODEL_KEYS) {
    modelTotals[mk] = { mm: 0, hasMm: false, snowCm: 0, hasSnow: false };
  }

  const allSlots = timeList.map((ts, idx) => {
    const dateKey = ts.slice(0, 10);
    if (dateKey && !dateSet.has(dateKey)) {
      dateSet.add(dateKey);
      datesSeen.push({ key: dateKey, label: getTwWeekdayLabel(dateKey) });
    }
    const startH = parseInt(ts.slice(11, 13), 10);
    const endH = Number.isFinite(startH) ? (startH + 3) % 24 : null;
    const rangeLabel =
      Number.isFinite(startH) && endH !== null
        ? `${String(startH).padStart(2, "0")}–${String(endH).padStart(2, "0")}`
        : ts.slice(11, 16);

    const startMs = Date.parse(ts.slice(0, 13) + ":00:00Z");
    const cells = {};

    for (const mk of COMPARE_MODEL_KEYS) {
      const sl = profileLookup[mk]?.get(ts.slice(0, 13)) || null;
      const lv = sl?.levels?.[matchedLevel.key] || {};
      const hourlyMap = map[mk]?.hourly_precip || null;
      const hourlySnowMap = map[mk]?.hourly_snow || null;

      let precipMm = null;
      if (hourlyMap && Number.isFinite(startMs)) {
        let sum = 0;
        let matched = 0;
        for (let h = 0; h < 3; h++) {
          const hk = new Date(startMs + h * 3600000).toISOString().slice(0, 13);
          if (hourlyMap[hk] !== undefined) {
            sum += Number(hourlyMap[hk]) || 0;
            matched++;
          }
        }
        if (matched > 0) {
          precipMm = Math.round(sum * 10) / 10;
          modelTotals[mk].mm += precipMm;
          modelTotals[mk].hasMm = true;
        }
      }

      let directSnow = 0;
      let matchedSnow = false;
      if (hourlySnowMap && Number.isFinite(startMs)) {
        for (let h = 0; h < 3; h++) {
          const hk = new Date(startMs + h * 3600000).toISOString().slice(0, 13);
          if (hourlySnowMap[hk] !== undefined) {
            directSnow += Number(hourlySnowMap[hk]) || 0;
            matchedSnow = true;
          }
        }
      }
      const fz = sl?.freezing_m ?? null;
      const upperT = sl?.levels ? interpolateUpperTempAtEle(sl.levels, ptEle) : null;
      const hasEle = ptEle !== null && ptEle !== undefined && Number.isFinite(Number(ptEle));
      const isSnowCold =
        (hasEle && fz !== null && ptEle >= fz - 150) || (upperT !== null && upperT <= 1.0);

      let snowCm = matchedSnow ? Math.round(directSnow * 10) / 10 : null;
      let snowEstimated = false;
      if (directSnow >= 0.05) {
        const combined = precipMm !== null && precipMm > directSnow && isSnowCold ? precipMm : directSnow;
        snowCm = Math.round(combined * 10) / 10;
      } else if (precipMm !== null && precipMm >= 0.1 && isSnowCold) {
        snowCm = Math.round(precipMm * 10) / 10;
        snowEstimated = true;
      }
      if (snowCm !== null && snowCm > 0) {
        modelTotals[mk].snowCm += snowCm;
        modelTotals[mk].hasSnow = true;
      }

      const windMs = lv.wind_ms ?? null;
      cells[mk] = {
        precipMm,
        snowCm,
        snowEstimated,
        freezingM: fz,
        windMs,
        windBf: msToBeaufort(windMs),
        rh: lv.rh ?? null,
        temp: upperT !== null ? upperT : (lv.temp ?? null)
      };
    }

    return {
      ts,
      dateKey,
      dateLabel: getTwWeekdayLabel(dateKey),
      isNewDay: idx === 0 || dateKey !== timeList[idx - 1]?.slice(0, 10),
      rangeLabel,
      cells
    };
  });

  const filteredSlots =
    compareDateFilter.value === "all"
      ? allSlots
      : allSlots.filter((s) => s.dateKey === compareDateFilter.value);

  const headerTotals = {};
  const headerSnowTotals = {};
  for (const mk of COMPARE_MODEL_KEYS) {
    headerTotals[mk] = modelTotals[mk].hasMm
      ? Math.round(modelTotals[mk].mm * 10) / 10
      : null;
    headerSnowTotals[mk] = modelTotals[mk].hasSnow
      ? Math.round(modelTotals[mk].snowCm * 10) / 10
      : null;
  }

  return {
    matchedLevel,
    dateOptions: datesSeen,
    slots: filteredSlots,
    headerTotals,
    headerSnowTotals
  };
});

// 未來 3 天按日期分組
const grouped3dForecast = computed(() => {
  const slots = pointData.value?.forecast_3d?.slots || [];
  const hourlyMap = activeOmHourlyPrecip.value;
  const hourlySnow = activeOmHourlySnow.value;
  const cloudSlots = activeOmCloudProfile.value || [];
  const ptEle = effectiveElevationM.value;
  const groups = [];
  const map = new Map();
  for (const sl of slots) {
    const dateKey = String(sl.start_time || "").slice(0, 10);
    if (!dateKey) continue;
    if (!map.has(dateKey)) {
      const grp = { dateKey, label: getTwWeekdayLabel(dateKey), slots: [] };
      map.set(dateKey, grp);
      groups.push(grp);
    }
    const startHm = String(sl.start_time || "").replace("T", " ").slice(11, 16);
    const endHm = String(sl.end_time || "").replace("T", " ").slice(11, 16);
    const shortWindDir = String(sl.wind_dir || "").replace("風", "");
    const bfNum = parseBeaufortNum(sl.beaufort);
    const precipMm = computeSlotPrecipMm(sl, 3, hourlyMap);
    const snowInfo = computeSlotSnowInfo(sl, 3, hourlySnow, precipMm, cloudSlots, ptEle);
    map.get(dateKey).slots.push({
      ...sl,
      timeRange: endHm ? `${startHm.slice(0, 2)}–${endHm.slice(0, 2)}` : startHm,
      adjTemp: adjustTempVal(sl.temp),
      popNum: Number.isFinite(parseFloat(sl.pop)) ? parseFloat(sl.pop) : null,
      precipMm,
      snowStatus: snowInfo.status,
      snowCm: snowInfo.snowCm,
      snowEstimated: snowInfo.estimated,
      upperTemp: snowInfo.upperTemp,
      freezingM: snowInfo.freezingM,
      windLabel:
        bfNum !== null
          ? `${shortWindDir ? `${shortWindDir} ` : ""}${bfNum}級`
          : sl.wind
            ? `${sl.wind}m/s`
            : "—",
      highWind: (bfNum !== null && bfNum >= 5) || parseFloat(sl.wind) >= 8,
      foggy: isFogLikely(sl)
    });
  }
  return groups;
});

// 未來一週按日期整理為「白天 / 晚上」雙欄
const grouped7dForecast = computed(() => {
  const slots = pointData.value?.forecast_7d?.slots || [];
  const hourlyMap = activeOmHourlyPrecip.value;
  const hourlySnow = activeOmHourlySnow.value;
  const cloudSlots = activeOmCloudProfile.value || [];
  const ptEle = effectiveElevationM.value;
  const groups = [];
  const map = new Map();
  for (const sl of slots) {
    const dateKey = String(sl.start_time || "").slice(0, 10);
    if (!dateKey) continue;
    if (!map.has(dateKey)) {
      const grp = { dateKey, label: getTwWeekdayLabel(dateKey), day: null, night: null };
      map.set(dateKey, grp);
      groups.push(grp);
    }
    const hr = parseInt(String(sl.start_time || "").slice(11, 13), 10);
    const isDay = Number.isFinite(hr) ? hr >= 6 && hr < 18 : !map.get(dateKey).day;
    const precipMm = computeSlotPrecipMm(sl, 12, hourlyMap);
    const snowInfo = computeSlotSnowInfo(sl, 12, hourlySnow, precipMm, cloudSlots, ptEle);
    const enriched = {
      ...sl,
      adjMin: adjustTempVal(sl.min_temp || sl.temp),
      adjMax: adjustTempVal(sl.max_temp || sl.temp),
      popNum: Number.isFinite(parseFloat(sl.pop)) ? parseFloat(sl.pop) : null,
      precipMm,
      snowStatus: snowInfo.status,
      snowCm: snowInfo.snowCm,
      snowEstimated: snowInfo.estimated,
      upperTemp: snowInfo.upperTemp,
      freezingM: snowInfo.freezingM
    };
    if (isDay && !map.get(dateKey).day) {
      map.get(dateKey).day = enriched;
    } else if (!map.get(dateKey).night) {
      map.get(dateKey).night = enriched;
    }
  }
  return groups;
});

// 第 4～7 天（扣除前 3 天已以逐 3h 呈現的日期，接續顯示氣象署白天／晚上預報）
const remaining7dForecast = computed(() => {
  const coveredDates = new Set(grouped3dForecast.value.map((d) => d.dateKey));
  return grouped7dForecast.value.filter((d) => !coveredDates.has(d.dateKey));
});

function formatNum(val, suffix = "") {
  if (val === null || val === undefined || Number.isNaN(val)) return "不明";
  const rounded = Math.round(Number(val) * 10) / 10;
  return `${rounded}${suffix}`;
}

function formatObsTime(iso) {
  if (!iso) return "不明";
  const s = String(iso);
  if (s.includes("T")) {
    const [d, t] = s.split("T");
    return `${d.slice(5)} ${t.slice(0, 5)}`;
  }
  return s.slice(5, 16);
}

function formatForecastSlotTime(startIso, endIso, isWeekly) {
  if (!startIso) return "";
  const s = String(startIso).replace("T", " ");
  const datePart = s.slice(5, 10).replace("-", "/");
  const startHm = s.slice(11, 16);
  if (isWeekly) {
    const hr = parseInt(s.slice(11, 13), 10);
    const period = Number.isFinite(hr) ? (hr >= 6 && hr < 18 ? "白天" : "晚上") : startHm;
    return `${datePart} ${period}`;
  }
  const endHm = endIso ? String(endIso).replace("T", " ").slice(11, 16) : "";
  return endHm ? `${datePart} ${startHm}–${endHm}` : `${datePart} ${startHm}`;
}

async function loadOverview() {
  overviewLoading.value = true;
  try {
    const res = await fetch("/api/weather/overview", { credentials: "same-origin" });
    const data = await res.json();
    if (res.ok && data.ok) {
      cwaConfigured.value = Boolean(data.cwa_configured);
      serverTimeTw.value = data.server_time_tw || "";
      alerts.value = data.alerts || [];
      if (Array.isArray(data.rainfall_items)) {
        categoryCache.value = {
          ...categoryCache.value,
          rainfall: data.rainfall_items
        };
      }
      // 若 CWA 已設定，預設先開雷達回波；尚未設定時先停在直連雨量實測（免金鑰直接可看）
      const defaultCat = data.cwa_configured ? "radar" : "rainfall";
      activeCategory.value = defaultCat;
      await selectCategory(defaultCat, false);
    }
  } catch {
    // ignore
  } finally {
    overviewLoading.value = false;
  }
}

async function loadSnowlineOverview(force = false) {
  const mk = snowlineModel.value || "best_match";
  if (!force && snowlineCache.value[mk]) {
    snowlineData.value = snowlineCache.value[mk];
    snowlineError.value = "";
    return;
  }
  snowlineLoading.value = true;
  snowlineError.value = "";
  try {
    const res = await fetch(
      `/api/weather/snowline?model=${encodeURIComponent(mk)}`,
      { credentials: "same-origin" }
    );
    const data = await res.json();
    if (!res.ok || !data.ok) {
      throw new Error(data.error || "無法載入全台雪線／0°C 線資訊");
    }
    snowlineCache.value = { ...snowlineCache.value, [mk]: data };
    snowlineData.value = data;
    if (imgErrorMap.value["O-A0038-001"]) {
      const nextErr = { ...imgErrorMap.value };
      delete nextErr["O-A0038-001"];
      imgErrorMap.value = nextErr;
    }
    const peaks = Array.isArray(data.peaks) ? data.peaks : [];
    if (peaks.length && !peaks.some((p) => p.id === selectedSnowPeakId.value)) {
      selectedSnowPeakId.value = peaks[0].id;
    }
  } catch (err) {
    snowlineError.value = err.message || "載入雪線資訊失敗";
  } finally {
    snowlineLoading.value = false;
  }
}

function selectSnowlineModel(mk) {
  snowlineModel.value = mk;
  loadSnowlineOverview(false);
}

async function jumpToSnowPeakForecast(peak) {
  if (!peak) return;
  activeMainTab.value = "point";
  weatherReportTab.value = "forecast";
  await nextTick();
  queryCoordinate(peak.lat, peak.lon, peak.name, "高山雪線指標", true, false);
}

function getSnowRiskMeta(risk) {
  if (risk === "snow") return { label: "❄️ 降雪訊號", cls: "snow-risk-snow" };
  if (risk === "sleet") return { label: "🌨️ 雨夾雪機率", cls: "snow-risk-sleet" };
  if (risk === "frost") return { label: "🧊 結霜／結冰", cls: "snow-risk-frost" };
  return { label: "暫無雪訊", cls: "snow-risk-none" };
}

function formatSnowTimeShort(iso) {
  if (!iso) return "";
  const s = String(iso).replace("T", " ");
  return `${s.slice(5, 10).replace("-", "/")} ${s.slice(11, 16)}`;
}

function getSnowlineHeightPct(meters) {
  if (meters === null || meters === undefined || !Number.isFinite(Number(meters))) return 0;
  // 圖表垂直刻度：1,500m（0%）～ 5,000m（100%）
  const clamped = Math.max(1500, Math.min(5000, Number(meters)));
  return Math.round(((clamped - 1500) / 3500) * 100);
}

async function selectCategory(catId, force = false) {
  if (isSnapshotMode.value) {
    if (!isCategoryAvailableInSnapshot(catId)) return;
    activeCategory.value = catId;
    categoryError.value = "";
    categoryLoading.value = false;
    const snapItems = snapshotChartsByCat.value[catId] || [];
    activeItemKey.value = snapItems[0]?.key || "";
    if (catId === "pressure") {
      const hasGrid = snapItems.some((it) => it.key !== "F-C0035-001");
      pressureViewMode.value = hasGrid ? "grid" : "hero";
    }
    return;
  }

  activeCategory.value = catId;
  categoryError.value = "";
  if (catId === "moisture") {
    categoryLoading.value = false;
    return;
  }
  if (catId === "snowline") {
    categoryLoading.value = false;
    await loadSnowlineOverview(force);
    return;
  }
  if (!force && categoryCache.value[catId]?.length) {
    activeItemKey.value = categoryCache.value[catId][0].key;
    return;
  }

  categoryLoading.value = true;
  try {
    const res = await fetch(
      `/api/weather/category?cat=${encodeURIComponent(catId)}`,
      { credentials: "same-origin" }
    );
    const data = await res.json();
    if (!res.ok || !data.ok) {
      throw new Error(data.error || "無法載入此氣象圖資");
    }
    cwaConfigured.value = Boolean(data.cwa_configured);
    const items = data.items || [];
    categoryCache.value = { ...categoryCache.value, [catId]: items };
    activeItemKey.value = items[0]?.key || "";
    if (!items.length && data.message) {
      categoryError.value = data.message;
    }
  } catch (err) {
    categoryError.value = err.message || "載入失敗";
  } finally {
    categoryLoading.value = false;
  }
}

function handleMapImageError(item) {
  if (!item) return;
  const cur = imgErrorMap.value[item.key];
  if (!cur && item.fallback_url) {
    imgErrorMap.value = { ...imgErrorMap.value, [item.key]: "fallback" };
  } else {
    imgErrorMap.value = { ...imgErrorMap.value, [item.key]: "failed" };
  }
}

function openLightbox(item) {
  const src = getItemImageSrc(item);
  if (!item || !src) return;
  lightboxUrl.value = src;
  lightboxTitle.value = item.title || item.short_title || "";
}

function closeLightbox() {
  lightboxUrl.value = "";
  lightboxTitle.value = "";
}

// ===== Leaflet 互動地圖初始化 =====
function initPointMap() {
  if (!mapContainerRef.value || mapInstance) return;

  mapInstance = L.map(mapContainerRef.value, {
    center: [23.85, 121.0],
    zoom: 8,
    keyboard: false,
    zoomControl: true
  });
  mapInstance.getContainer().removeAttribute("tabindex");

  // 使用 detectRetina: true，在手機高解析螢幕會以 2x 密度繪製，完整保留步道／三角點標註且字體縮小一半更銳利不遮擋
  const moiOsmLayer = L.tileLayer(
    "https://tile.happyman.idv.tw/map/moi_osm/{z}/{x}/{y}.png",
    {
      maxZoom: 20,
      maxNativeZoom: 17,
      detectRetina: true,
      attribution: "魯地圖 MOI_OSM"
    }
  );
  const rudyLayer = L.tileLayer(
    "https://tile.happyman.idv.tw/map/rudy/{z}/{x}/{y}.png",
    {
      maxZoom: 20,
      maxNativeZoom: 17,
      detectRetina: true,
      attribution: "魯地圖 Taiwan Topo"
    }
  );
  const openTopoLayer = L.tileLayer(
    "https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png",
    {
      maxZoom: 20,
      maxNativeZoom: 16,
      detectRetina: true,
      attribution: "&copy; OpenTopoMap"
    }
  );
  const osmLayer = L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 20,
    maxNativeZoom: 18,
    detectRetina: true,
    attribution: "&copy; OpenStreetMap"
  });
  moiOsmLayer.addTo(mapInstance);

  catchmentOverlay = createCatchmentOverlayLayer(L);

  L.control
    .layers(
      {
        "魯地圖（含完整步道標註）": moiOsmLayer,
        "魯地圖（清爽地形）": rudyLayer,
        "OpenTopoMap 地形圖": openTopoLayer,
        OpenStreetMap: osmLayer
      },
      null,
      { position: "topright" }
    )
    .addTo(mapInstance);

  stationsLayerGroup = L.layerGroup().addTo(mapInstance);

  mapInstance.on("click", (e) => {
    if (activeSnapshot.value) return;
    const lat = Number(e.latlng.lat.toFixed(5));
    const lon = Number(e.latlng.lng.toFixed(5));
    queryCoordinate(lat, lon, "地圖點選位置", "地圖點選", false);
  });

  if (typeof ResizeObserver !== "undefined") {
    mapResizeObserver = new ResizeObserver(() => {
      mapInstance?.invalidateSize(false);
    });
    mapResizeObserver.observe(mapContainerRef.value);
  }

  // 若切換分頁前已選過座標，重新畫到地圖上
  if (selectedPoint.value) {
    renderPointOnMap(selectedPoint.value.lat, selectedPoint.value.lon, true);
  }
  syncMapModeVisuals();
}

function getCoordKey(lat, lon) {
  return `${Number(lat).toFixed(5)},${Number(lon).toFixed(5)}`;
}

function syncMapModeVisuals() {
  if (!mapInstance) return;
  const isHydro = isHydrologyView.value;

  // 1. 集水區水系圖層：僅「水文／集水區」子分頁顯示，天氣預報／雲霧與風隱藏
  if (catchmentOverlay) {
    if (isHydro) {
      if (!mapInstance.hasLayer(catchmentOverlay)) {
        catchmentOverlay.addTo(mapInstance);
      }
    } else if (mapInstance.hasLayer(catchmentOverlay)) {
      mapInstance.removeLayer(catchmentOverlay);
    }
  }

  // 2. 測站標記（氣象／雨量／水位站）：預設僅「水文／集水區」顯示
  if (isHydro) {
    renderStationsOnMap();
  } else if (stationsLayerGroup) {
    stationsLayerGroup.clearLayers();
    stationMarkerMap = new Map();
  }

  // 3. 點位集水區面積標籤與等值集水圓：僅「水文／集水區」顯示
  if (isHydro && selectedPoint.value && catchmentData.value?.ok) {
    updateTargetCatchmentTooltip(catchmentData.value);
    renderFunnelCircle(
      selectedPoint.value.lat,
      selectedPoint.value.lon,
      catchmentData.value.funnelRadiusM || 0
    );
  } else {
    if (targetMarker) {
      targetMarker.unbindTooltip();
    }
    renderFunnelCircle(0, 0, 0);
  }
}

async function fetchCatchmentForCurrentPoint(seq = pointQuerySeq) {
  if (!selectedPoint.value || activeSnapshot.value) return;
  const { lat, lon } = selectedPoint.value;
  const key = getCoordKey(lat, lon);
  if (catchmentCoordKey.value === key && catchmentData.value) {
    syncMapModeVisuals();
    return;
  }
  catchmentLoading.value = true;
  try {
    const res = await sampleCatchmentAndElevation(lat, lon);
    if (seq !== pointQuerySeq) return;
    catchmentData.value = res;
    catchmentCoordKey.value = key;
    if (res?.ok && res.elevationM !== null && res.elevationM !== undefined) {
      pointElevationM.value = res.elevationM;
    }
    syncMapModeVisuals();
  } finally {
    if (seq === pointQuerySeq) {
      catchmentLoading.value = false;
    }
  }
}

function createTargetPinIcon() {
  return L.divIcon({
    className: "cc-target-pin-wrap",
    html: `<svg class="cc-target-pin-svg" viewBox="0 0 32 42" width="32" height="42" aria-hidden="true">
      <ellipse cx="16" cy="39.5" rx="6.5" ry="2.2" fill="rgba(15,23,42,0.26)" />
      <path d="M16 2.5C9.65 2.5 4.5 7.65 4.5 14c0 8.2 10.1 22.8 11.1 24.2a.5.5 0 0 0 .8 0C17.4 36.8 27.5 22.2 27.5 14 27.5 7.65 22.35 2.5 16 2.5z" fill="#e11d48" stroke="#ffffff" stroke-width="2.4" stroke-linejoin="round" />
      <circle cx="16" cy="14" r="4.6" fill="#ffffff" />
    </svg>`,
    iconSize: [32, 42],
    iconAnchor: [16, 39],
    tooltipAnchor: [14, -24]
  });
}

function renderPointOnMap(lat, lon, shouldPan = true) {
  if (!mapInstance) return;
  if (!targetMarker) {
    targetMarker = L.marker([lat, lon], {
      icon: createTargetPinIcon(),
      draggable: !activeSnapshot.value
    }).addTo(mapInstance);
    targetMarker.on("dragend", (ev) => {
      if (activeSnapshot.value) return;
      const pos = ev.target.getLatLng();
      queryCoordinate(
        Number(pos.lat.toFixed(5)),
        Number(pos.lng.toFixed(5)),
        "拖曳標記位置",
        "地圖拖曳",
        false
      );
    });
  } else {
    targetMarker.setLatLng([lat, lon]);
    if (targetMarker.dragging) {
      if (activeSnapshot.value) {
        targetMarker.dragging.disable();
      } else {
        targetMarker.dragging.enable();
      }
    }
  }

  if (shouldPan) {
    const targetZoom = Math.max(mapInstance.getZoom(), 12);
    mapInstance.setView([lat, lon], targetZoom, { animate: true });
  }
}

function updateTargetCatchmentTooltip(res) {
  if (!targetMarker) return;
  if (!res?.ok) {
    targetMarker.unbindTooltip();
    return;
  }
  const km2 = res.effectiveKm2;
  const km2Str = km2 >= 10 ? Math.round(km2).toString() : km2.toFixed(1);
  const eleStr = res.elevationM !== null ? `${res.elevationM}` : "—";
  const html = `
    <div class="cc-acc-tip">
      <div><span class="cc-acc-ico">💧</span><strong>${km2Str}</strong><small>km²</small></div>
      <div><span class="cc-acc-ico">↕️</span><strong>${eleStr}</strong><small>m</small></div>
    </div>
  `;
  targetMarker.unbindTooltip();
  targetMarker
    .bindTooltip(html, {
      permanent: true,
      direction: "right",
      offset: L.point(14, -14),
      className: "cc-acc-leaflet-tip",
      opacity: 0.96
    })
    .openTooltip();
}

function renderFunnelCircle(lat, lon, radiusM) {
  if (!mapInstance) return;
  if (funnelCircle) {
    mapInstance.removeLayer(funnelCircle);
    funnelCircle = null;
  }
  if (!radiusM || radiusM < 50) return;
  funnelCircle = L.circle([lat, lon], {
    radius: radiusM,
    color: "#2563eb",
    weight: 2.2,
    dashArray: "5, 6",
    fillColor: "#3b82f6",
    fillOpacity: 0.08,
    interactive: false
  }).addTo(mapInstance);
}

function createStationPinIcon(badge, name, kind) {
  return L.divIcon({
    className: "cc-st-icon-wrap",
    html: `<div class="cc-st-pin cc-st-${kind}"><span class="cc-st-badge">${badge}</span><span class="cc-st-name">${name}</span></div>`,
    iconSize: null,
    iconAnchor: [14, 14]
  });
}

let stationMarkerMap = new Map();

function escapePopupHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function buildWeatherStationPopup(st, idx) {
  const loc = [st.county, st.town].filter(Boolean).join("") || "氣象站";
  const rain1h =
    st.rain_1h !== null && st.rain_1h !== undefined
      ? formatNum(st.rain_1h, " mm")
      : formatNum(st.rain_now, " mm");
  const tempRange = `${formatNum(st.temp_low, "°")}～${formatNum(st.temp_high, "°")}`;
  return `
    <div class="st-pop">
      <div class="st-pop-head">
        <span class="st-pop-badge is-weather">氣${idx + 1}</span>
        <strong class="st-pop-name">${escapePopupHtml(st.name)}</strong>
        <span class="st-pop-time">${escapePopupHtml(formatObsTime(st.obs_time))}</span>
      </div>
      <div class="st-pop-sub">
        ${escapePopupHtml(loc)} · 距 ${st.distance_km} km · 海拔 ${escapePopupHtml(formatNum(st.altitude_m, " m"))}
      </div>
      <div class="st-pop-metrics">
        <div><span>天氣</span><strong>${escapePopupHtml(st.weather || "不明")}</strong></div>
        <div><span>溫度</span><strong>${escapePopupHtml(formatNum(st.temp, "°C"))}</strong> <small>(${escapePopupHtml(tempRange)})</small></div>
        <div><span>濕度</span><strong>${escapePopupHtml(formatNum(st.humidity, "%"))}</strong></div>
        <div><span>風速</span><strong>${escapePopupHtml(formatNum(st.wind_speed, " m/s"))}</strong></div>
      </div>
      <div class="st-pop-rain">
        <div><span>近 1h/當日</span><strong>${escapePopupHtml(rain1h)}</strong></div>
        <div><span>近 24h</span><strong>${escapePopupHtml(formatNum(st.rain_24h, " mm"))}</strong></div>
        <div><span>近 2 日</span><strong>${escapePopupHtml(formatNum(st.rain_2d, " mm"))}</strong></div>
        <div><span>近 3 日</span><strong>${escapePopupHtml(formatNum(st.rain_3d, " mm"))}</strong></div>
      </div>
      <div class="st-pop-coord">座標：${Number(st.lat).toFixed(4)}, ${Number(st.lon).toFixed(4)}</div>
    </div>
  `;
}

function buildRainStationPopup(rs, idx) {
  const loc = [rs.county, rs.town].filter(Boolean).join("") || "純雨量站";
  return `
    <div class="st-pop">
      <div class="st-pop-head">
        <span class="st-pop-badge is-rain">雨${idx + 1}</span>
        <strong class="st-pop-name">${escapePopupHtml(rs.name)}</strong>
        <span class="st-pop-time">${escapePopupHtml(formatObsTime(rs.obs_time))}</span>
      </div>
      <div class="st-pop-sub">
        ${escapePopupHtml(loc)} · 距 ${rs.distance_km} km · 海拔 ${escapePopupHtml(formatNum(rs.altitude_m, " m"))}
      </div>
      <div class="st-pop-rain">
        <div><span>近 10 分</span><strong>${escapePopupHtml(formatNum(rs.rain_10m, " mm"))}</strong></div>
        <div><span>近 1h</span><strong>${escapePopupHtml(formatNum(rs.rain_1h, " mm"))}</strong></div>
        <div><span>近 3h</span><strong>${escapePopupHtml(formatNum(rs.rain_3h, " mm"))}</strong></div>
        <div><span>近 6h</span><strong>${escapePopupHtml(formatNum(rs.rain_6h, " mm"))}</strong></div>
        <div><span>近 12h</span><strong>${escapePopupHtml(formatNum(rs.rain_12h, " mm"))}</strong></div>
        <div><span>近 24h</span><strong>${escapePopupHtml(formatNum(rs.rain_24h, " mm"))}</strong></div>
        <div><span>近 2 日</span><strong>${escapePopupHtml(formatNum(rs.rain_2d, " mm"))}</strong></div>
        <div><span>近 3 日</span><strong>${escapePopupHtml(formatNum(rs.rain_3d, " mm"))}</strong></div>
      </div>
      <div class="st-pop-coord">座標：${Number(rs.lat).toFixed(4)}, ${Number(rs.lon).toFixed(4)}</div>
    </div>
  `;
}

function buildWaterStationPopup(wl, idx) {
  const levelText = wl.water_level_m !== null && wl.water_level_m !== undefined ? `${wl.water_level_m} m` : "無即時值";
  return `
    <div class="st-pop">
      <div class="st-pop-head">
        <span class="st-pop-badge is-wra">水${idx + 1}</span>
        <strong class="st-pop-name">${escapePopupHtml(wl.name)}</strong>
        <span class="st-pop-time">${escapePopupHtml(wl.obs_time ? formatObsTime(wl.obs_time) : "")}</span>
      </div>
      <div class="st-pop-sub">
        河川：${escapePopupHtml(wl.river || "河川水位站")} · 距 ${wl.distance_km} km
      </div>
      <div class="st-pop-wra-val">
        <span>水利署即時水位</span>
        <strong>${escapePopupHtml(levelText)}</strong>
      </div>
      <div class="st-pop-coord">
        站號：${escapePopupHtml(wl.station_id || "—")} · 座標：${Number(wl.lat).toFixed(4)}, ${Number(wl.lon).toFixed(4)}
      </div>
    </div>
  `;
}

function renderStationsOnMap() {
  if (!mapInstance || !stationsLayerGroup) return;
  stationsLayerGroup.clearLayers();
  stationMarkerMap = new Map();
  if (!pointData.value || !selectedPoint.value) return;

  const tLat = selectedPoint.value.lat;
  const tLon = selectedPoint.value.lon;
  const supportsHover =
    typeof window !== "undefined" && window.matchMedia("(hover: hover) and (pointer: fine)").matches;

  // 1. 最近 3 個氣象觀測站（藍標＋虛線連至查詢點，點擊開完整詳情）
  (pointData.value.weather_stations || []).forEach((st, idx) => {
    L.polyline(
      [
        [tLat, tLon],
        [st.lat, st.lon]
      ],
      { color: "#0284c7", weight: 1.5, dashArray: "4, 6", opacity: 0.45, interactive: false }
    ).addTo(stationsLayerGroup);

    const marker = L.marker([st.lat, st.lon], {
      icon: createStationPinIcon(`氣${idx + 1}`, st.name, "weather")
    })
      .bindPopup(buildWeatherStationPopup(st, idx), {
        maxWidth: 320,
        minWidth: 268,
        autoPanPadding: L.point(20, 20),
        className: "cc-st-detail-popup"
      })
      .addTo(stationsLayerGroup);

    if (supportsHover) {
      marker.bindTooltip(
        `<strong>氣${idx + 1} ${escapePopupHtml(st.name)}</strong>（距 ${st.distance_km} km）<br/>溫度 ${formatNum(st.temp, "°C")} · 24h 雨量 ${formatNum(st.rain_24h, " mm")}<br/><span style="color:#64748b;font-size:11px;">點擊查看完整測站資料</span>`,
        { direction: "top", offset: L.point(0, -10) }
      );
    }
    stationMarkerMap.set(`w:${st.name}`, marker);
  });

  // 2. 額外不重複純雨量站（琥珀標，點擊開完整詳情）
  extraRainStations.value.forEach((rs, idx) => {
    L.polyline(
      [
        [tLat, tLon],
        [rs.lat, rs.lon]
      ],
      { color: "#d97706", weight: 1.3, dashArray: "3, 6", opacity: 0.4, interactive: false }
    ).addTo(stationsLayerGroup);

    const marker = L.marker([rs.lat, rs.lon], {
      icon: createStationPinIcon(`雨${idx + 1}`, rs.name, "rain")
    })
      .bindPopup(buildRainStationPopup(rs, idx), {
        maxWidth: 320,
        minWidth: 268,
        autoPanPadding: L.point(20, 20),
        className: "cc-st-detail-popup"
      })
      .addTo(stationsLayerGroup);

    if (supportsHover) {
      marker.bindTooltip(
        `<strong>雨${idx + 1} ${escapePopupHtml(rs.name)}</strong>（距 ${rs.distance_km} km）<br/>1h ${formatNum(rs.rain_1h, " mm")} · 24h ${formatNum(rs.rain_24h, " mm")}<br/><span style="color:#64748b;font-size:11px;">點擊查看完整雨量資料</span>`,
        { direction: "top", offset: L.point(0, -10) }
      );
    }
    stationMarkerMap.set(`r:${rs.name}`, marker);
  });

  // 3. 最近 3 個水利署水位站（青綠標＋虛線連至查詢點，點擊開完整詳情）
  (pointData.value.water_levels || []).forEach((wl, idx) => {
    L.polyline(
      [
        [tLat, tLon],
        [wl.lat, wl.lon]
      ],
      { color: "#0f766e", weight: 1.5, dashArray: "4, 6", opacity: 0.45, interactive: false }
    ).addTo(stationsLayerGroup);

    const marker = L.marker([wl.lat, wl.lon], {
      icon: createStationPinIcon(`水${idx + 1}`, wl.name, "wra")
    })
      .bindPopup(buildWaterStationPopup(wl, idx), {
        maxWidth: 300,
        minWidth: 250,
        autoPanPadding: L.point(20, 20),
        className: "cc-st-detail-popup"
      })
      .addTo(stationsLayerGroup);

    if (supportsHover) {
      marker.bindTooltip(
        `<strong>水${idx + 1} ${escapePopupHtml(wl.name)}</strong>（${escapePopupHtml(wl.river || "河川")} · 距 ${wl.distance_km} km）<br/>即時水位：${wl.water_level_m !== null ? `${wl.water_level_m} m` : "無即時值"}<br/><span style="color:#64748b;font-size:11px;">點擊查看水位站詳情</span>`,
        { direction: "top", offset: L.point(0, -10) }
      );
    }
    stationMarkerMap.set(`wl:${wl.station_id || wl.name}`, marker);
  });
}

function fitAllStationsOnMap() {
  if (!mapInstance || !selectedPoint.value) return;
  const pts = [[selectedPoint.value.lat, selectedPoint.value.lon]];
  for (const s of pointData.value?.weather_stations || []) pts.push([s.lat, s.lon]);
  for (const s of extraRainStations.value) pts.push([s.lat, s.lon]);
  for (const s of pointData.value?.water_levels || []) pts.push([s.lat, s.lon]);
  if (pts.length > 1) {
    mapInstance.fitBounds(L.latLngBounds(pts), { padding: [46, 46], maxZoom: 13 });
  }
}

function focusStationOnMap(station, kind = "") {
  if (!mapInstance || !selectedPoint.value || !station?.lat || !station?.lon) return;
  if (stationMarkerMap.size === 0 && pointData.value) {
    renderStationsOnMap();
  }
  const bounds = L.latLngBounds([
    [selectedPoint.value.lat, selectedPoint.value.lon],
    [station.lat, station.lon]
  ]);
  mapInstance.fitBounds(bounds, { padding: [64, 64], maxZoom: 13 });
  const key =
    kind === "wra"
      ? `wl:${station.station_id || station.name}`
      : kind === "rain"
        ? `r:${station.name}`
        : `w:${station.name}`;
  const marker =
    stationMarkerMap.get(key) ||
    stationMarkerMap.get(`w:${station.name}`) ||
    stationMarkerMap.get(`r:${station.name}`) ||
    stationMarkerMap.get(`wl:${station.station_id || station.name}`);
  if (marker) {
    marker.openPopup();
  }
}

function focusTargetPoint() {
  if (!mapInstance || !selectedPoint.value) return;
  mapInstance.setView([selectedPoint.value.lat, selectedPoint.value.lon], 13, { animate: true });
}

async function loadWeatherHistory() {
  if (isGuest.value) {
    recentQueries.value = [];
    return;
  }
  try {
    const res = await fetch("/api/weather/history", { credentials: "same-origin" });
    const data = await res.json();
    if (res.ok && data.ok && Array.isArray(data.history)) {
      recentQueries.value = data.history;
    }
  } catch {
    // ignore
  }
}

async function saveWeatherHistory(label, lat, lon) {
  if (isGuest.value) {
    const cleanedLabel = String(label || "").trim() || `${Number(lat).toFixed(4)}, ${Number(lon).toFixed(4)}`;
    const filtered = recentQueries.value.filter(
      (item) =>
        item.label !== cleanedLabel &&
        !(Math.abs(item.lat - lat) < 0.0015 && Math.abs(item.lon - lon) < 0.0015)
    );
    recentQueries.value = [
      { id: `local-${Date.now()}`, label: cleanedLabel, lat: Number(lat), lon: Number(lon) },
      ...filtered
    ].slice(0, 5);
    return;
  }
  try {
    const res = await fetch("/api/weather/history", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin",
      body: JSON.stringify({ label, lat, lon })
    });
    const data = await res.json();
    if (res.ok && data.ok && Array.isArray(data.history)) {
      recentQueries.value = data.history;
    }
  } catch {
    // ignore
  }
}

async function removeWeatherHistory(item) {
  if (!item?.id) return;
  if (isGuest.value) {
    recentQueries.value = recentQueries.value.filter((x) => x.id !== item.id);
    return;
  }
  try {
    const res = await fetch(`/api/weather/history/${encodeURIComponent(item.id)}`, {
      method: "DELETE",
      credentials: "same-origin"
    });
    const data = await res.json();
    if (res.ok && data.ok && Array.isArray(data.history)) {
      recentQueries.value = data.history;
    }
  } catch {
    // ignore
  }
}

async function queryCoordinate(
  lat,
  lon,
  label = "",
  formatLabel = "WGS84 經緯度",
  shouldPan = true,
  saveToHistory = false
) {
  const seq = ++pointQuerySeq;
  if (activeSnapshot.value) {
    activeSnapshot.value = null;
    liveStateBackup.value = null;
  }
  selectedPoint.value = {
    lat: Number(lat),
    lon: Number(lon),
    label: label || `${Number(lat).toFixed(4)}, ${Number(lon).toFixed(4)}`,
    formatLabel
  };
  searchOpen.value = false;
  searchError.value = "";
  pointError.value = "";
  cloudTimeIdx.value = 0;
  omModelsMap.value = {};
  omModelsError.value = "";
  omModelsCoordKey.value = "";
  catchmentData.value = null;
  catchmentCoordKey.value = "";
  catchmentLoading.value = false;
  pointElevationM.value = null;
  liveStationsExpanded.value = false;

  renderPointOnMap(lat, lon, shouldPan);
  syncMapModeVisuals();

  const modelsPromise =
    selectedOmModel.value !== "best_match" || showModelCompare.value
      ? loadOpenMeteoModels(true)
      : Promise.resolve();

  // 水文／集水區分頁：讀取集水區觀察員 RGB 圖磚（含集水面積＋20m DTM 海拔）
  // 天氣預報／雲霧與風分頁：不產生集水區，僅快速取 20m DTM 海拔供氣溫校正與登山高度層對應
  pointLoading.value = true;

  const terrainPromise =
    isHydrologyView.value
      ? fetchCatchmentForCurrentPoint(seq)
      : sampleElevationOnly(lat, lon)
          .then((ele) => {
            if (seq !== pointQuerySeq) return;
            pointElevationM.value = ele;
          })
          .catch(() => {
            if (seq !== pointQuerySeq) return;
            pointElevationM.value = null;
          });

  const apiPromise = fetch(
    `/api/weather/point?lat=${encodeURIComponent(lat)}&lon=${encodeURIComponent(lon)}`,
    { credentials: "same-origin" }
  )
    .then(async (res) => {
      const data = await res.json();
      if (seq !== pointQuerySeq) return;
      if (!res.ok || !data.ok) {
        throw new Error(data.error || "查詢點位氣象失敗");
      }
      cwaConfigured.value = Boolean(data.cwa_configured);
      pointData.value = data;
      syncMapModeVisuals();

      // 僅記錄使用者透過搜尋欄查詢／點選的地點，直接點地圖、拖曳或 GPS 定位不加入快捷紀錄
      if (saveToHistory) {
        const historyLabel =
          (label || "").trim() || `${Number(lat).toFixed(4)}, ${Number(lon).toFixed(4)}`;
        saveWeatherHistory(historyLabel, Number(lat), Number(lon));
      }

      // 同步讀取鄉鎮預報代表點的 20m DTM 海拔，讓海拔氣溫校正不重複扣除
      const refFc = data.forecast_3d || data.forecast_7d;
      if (refFc?.town_lat && refFc?.town_lon) {
        const twEle = await sampleElevationOnly(refFc.town_lat, refFc.town_lon);
        if (seq === pointQuerySeq) {
          townElevationM.value = twEle;
        }
      } else {
        townElevationM.value = null;
      }
    })
    .catch((err) => {
      if (seq !== pointQuerySeq) return;
      pointError.value = err.message || "查詢失敗，請稍後再試";
    })
    .finally(() => {
      if (seq === pointQuerySeq) {
        pointLoading.value = false;
      }
    });

  await Promise.allSettled([terrainPromise, apiPromise, modelsPromise]);
}

function handleSearchInput() {
  searchError.value = "";
  const text = searchInput.value.trim();
  if (!text) {
    remoteSuggestions.value = [];
    searchOpen.value = false;
    return;
  }

  // 若輸入看起來像座標，先不打地名搜尋 API
  if (parseSmartCoords(text)) {
    remoteSuggestions.value = [];
    searchOpen.value = false;
    return;
  }

  searchOpen.value = true;
  if (searchDebounceTimer) clearTimeout(searchDebounceTimer);
  if (text.length < 2) {
    remoteSuggestions.value = [];
    return;
  }
  searchDebounceTimer = setTimeout(async () => {
    remoteSearching.value = true;
    try {
      const res = await fetch(
        `/api/weather/search?q=${encodeURIComponent(text)}`,
        { credentials: "same-origin" }
      );
      const data = await res.json();
      if (res.ok && data.ok) {
        remoteSuggestions.value = data.results || [];
      }
    } catch {
      remoteSuggestions.value = [];
    } finally {
      remoteSearching.value = false;
    }
  }, 320);
}

async function handleSearchSubmit() {
  const text = searchInput.value.trim();
  if (!text) {
    searchError.value = "請輸入座標（十進位／度分秒／TWD97）或台灣山岳／溪流地名";
    return;
  }

  // 1. 優先嘗試智慧座標解析
  const parsed = parseSmartCoords(text);
  if (parsed) {
    await queryCoordinate(parsed.lat, parsed.lon, `${parsed.lat}, ${parsed.lon}`, parsed.formatLabel, true, true);
    return;
  }

  // 2. 檢查已有建議清單第一筆
  if (mergedSuggestions.value.length > 0) {
    const top = mergedSuggestions.value[0];
    pickSuggestion(top);
    return;
  }

  // 3. 立即向後端搜尋一次
  remoteSearching.value = true;
  try {
    const res = await fetch(
      `/api/weather/search?q=${encodeURIComponent(text)}`,
      { credentials: "same-origin" }
    );
    const data = await res.json();
    const list = res.ok && data.ok ? data.results || [] : [];
    if (list.length > 0) {
      pickSuggestion(list[0]);
    } else {
      searchError.value = "找不到符合的座標或台灣地名，請改用其他關鍵字或直接點擊地圖。";
    }
  } catch {
    searchError.value = "搜尋連線失敗，請稍後再試或直接點擊地圖。";
  } finally {
    remoteSearching.value = false;
  }
}

function pickSuggestion(item) {
  searchInput.value = item.name;
  searchOpen.value = false;
  queryCoordinate(item.lat, item.lon, item.name, item.source || "地名搜尋", true, true);
}

function locateMe() {
  if (!navigator.geolocation) {
    searchError.value = "您的瀏覽器不支援 GPS 定位功能";
    return;
  }
  gpsLoading.value = true;
  searchError.value = "";
  navigator.geolocation.getCurrentPosition(
    (pos) => {
      gpsLoading.value = false;
      const lat = Number(pos.coords.latitude.toFixed(5));
      const lon = Number(pos.coords.longitude.toFixed(5));
      searchInput.value = `${lat}, ${lon}`;
      queryCoordinate(lat, lon, "目前 GPS 位置", "手機／裝置 GPS", true);
    },
    () => {
      gpsLoading.value = false;
      searchError.value = "無法取得 GPS 定位，請確認瀏覽器已允許位置權限。";
    },
    { enableHighAccuracy: true, timeout: 10000 }
  );
}

function handleDocumentClick(e) {
  if (searchBoxRef.value && !searchBoxRef.value.contains(e.target)) {
    searchOpen.value = false;
  }
}

function handleWeatherKeydown(e) {
  if (e.key !== "Escape") return;
  if (lightboxUrl.value) {
    closeLightbox();
  } else if (showModelCompare.value) {
    closeModelCompareModal();
  } else if (showSaveSnapshotModal.value && !snapshotSaving.value) {
    showSaveSnapshotModal.value = false;
  } else if (showSnapshotsDrawer.value) {
    showSnapshotsDrawer.value = false;
  }
}

// ===== 天氣快照 CRUD、CWA 圖資壓縮與歷史還原 =====
async function loadWeatherSnapshots() {
  if (isGuest.value) return;
  snapshotsLoading.value = true;
  snapshotsError.value = "";
  try {
    const res = await fetch("/api/weather/snapshots", {
      credentials: "same-origin"
    });
    const data = await res.json();
    if (!res.ok || !data.ok) {
      throw new Error(data.error || "無法載入歷史天氣快照");
    }
    weatherSnapshots.value = data.snapshots || [];
    if (data.quota) {
      snapshotsQuota.value = {
        used: Number(data.quota.used || 0),
        limit: data.quota.limit === null ? null : Number(data.quota.limit || 10)
      };
    }
  } catch (err) {
    snapshotsError.value = err.message || "載入快照失敗";
  } finally {
    snapshotsLoading.value = false;
  }
}

function openSnapshotsDrawer() {
  if (isGuest.value) return;
  showSnapshotsDrawer.value = true;
  loadWeatherSnapshots();
}

function openSaveSnapshotModal() {
  if (isGuest.value) return;
  snapshotSaveError.value = "";
  const now = new Date();
  const dateTag = `${String(now.getMonth() + 1).padStart(2, "0")}/${String(now.getDate()).padStart(2, "0")}`;
  const loc = selectedPoint.value?.label || "全台氣象圖資";
  snapFormTitle.value = `${loc}・${dateTag} 快照`;
  snapFormNote.value = "";
  showSaveSnapshotModal.value = true;
  loadWeatherSnapshots();
}

function toggleSnapshotChartOption(chartId) {
  snapshotSaveError.value = "";
  const idx = snapSelectedChartIds.value.indexOf(chartId);
  if (idx !== -1) {
    snapSelectedChartIds.value.splice(idx, 1);
  } else {
    snapSelectedChartIds.value.push(chartId);
  }
}

function isChartGroupAllSelected(group) {
  return group.items.every((it) => snapSelectedChartIds.value.includes(it.id));
}

function toggleSnapshotChartGroup(group) {
  snapshotSaveError.value = "";
  const ids = group.items.map((it) => it.id);
  if (isChartGroupAllSelected(group)) {
    snapSelectedChartIds.value = snapSelectedChartIds.value.filter(
      (id) => !ids.includes(id)
    );
  } else {
    const next = new Set(snapSelectedChartIds.value);
    ids.forEach((id) => next.add(id));
    snapSelectedChartIds.value = [...next];
  }
}

function resetDefaultSnapshotCharts() {
  snapshotSaveError.value = "";
  snapSelectedChartIds.value = [...DEFAULT_SNAPSHOT_CHART_IDS];
}

function clearAllSnapshotCharts() {
  snapshotSaveError.value = "";
  snapSelectedChartIds.value = [];
}

async function fetchCategoryItemsForSnapshot(cat) {
  if (Array.isArray(categoryCache.value[cat]) && categoryCache.value[cat].length > 0) {
    return categoryCache.value[cat];
  }
  try {
    const res = await fetch(`/api/weather/category?cat=${encodeURIComponent(cat)}`, {
      credentials: "same-origin"
    });
    const data = await res.json();
    if (res.ok && data.ok && Array.isArray(data.items)) {
      categoryCache.value = { ...categoryCache.value, [cat]: data.items };
      return data.items;
    }
  } catch {
    // ignore
  }
  return [];
}

function loadImageFromBlob(blob) {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(blob);
    const img = new Image();
    img.onload = () => {
      URL.revokeObjectURL(url);
      resolve(img);
    };
    img.onerror = () => {
      URL.revokeObjectURL(url);
      reject(new Error("圖片解碼失敗"));
    };
    img.src = url;
  });
}

function canvasToBlobAsync(canvas, type, quality) {
  return new Promise((resolve) => {
    canvas.toBlob((blob) => resolve(blob), type, quality);
  });
}

async function compressChartBlobToWebp(sourceBlob) {
  const img = await loadImageFromBlob(sourceBlob);
  const srcW = img.naturalWidth || img.width;
  const srcH = img.naturalHeight || img.height;
  if (!srcW || !srcH) throw new Error("圖片尺寸無效");

  const maxWidth = 1100;
  const scale = Math.min(1, maxWidth / Math.max(srcW, srcH));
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

  let mime = "image/webp";
  let out = await canvasToBlobAsync(canvas, mime, 0.78);
  if (!out || out.type !== "image/webp") {
    mime = "image/jpeg";
    out = await canvasToBlobAsync(canvas, mime, 0.8);
  }
  if (!out || out.size <= 0) throw new Error("壓縮氣象圖失敗");
  return out;
}

async function fetchAndUploadSingleChart(itemMeta, catName) {
  const urlsToTry = [itemMeta.url, itemMeta.fallback_url].filter(Boolean);
  let rawBlob = null;
  for (const u of urlsToTry) {
    try {
      const proxyRes = await fetch(
        `/api/weather/proxy-image?url=${encodeURIComponent(u)}`,
        { credentials: "same-origin" }
      );
      if (proxyRes.ok) {
        const b = await proxyRes.blob();
        if (b && b.size > 0) {
          rawBlob = b;
          break;
        }
      }
    } catch {
      // try fallback
    }
  }
  if (!rawBlob) return null;

  const compressed = await compressChartBlobToWebp(rawBlob);
  const upRes = await fetch("/api/weather/snapshots/upload-image", {
    method: "POST",
    headers: { "Content-Type": compressed.type },
    credentials: "same-origin",
    body: compressed
  });
  const upData = await upRes.json();
  if (!upRes.ok || !upData.ok || !upData.key) {
    return null;
  }
  return {
    key: itemMeta.key || "",
    title: itemMeta.title || itemMeta.short_title || "氣象圖",
    category: catName,
    issued_at: itemMeta.issued_at || "",
    r2_key: upData.key
  };
}

async function submitSaveSnapshot() {
  if (isGuest.value) return;
  snapshotSaveError.value = "";
  const title = snapFormTitle.value.trim();
  if (!title) {
    snapshotSaveError.value = "請填寫快照名稱";
    return;
  }
  if (isSnapshotQuotaFull.value) {
    snapshotSaveError.value = `已達個人快照上限（${snapshotsQuota.value.limit} 筆），請先刪除舊快照再儲存。`;
    return;
  }

  snapshotSaving.value = true;
  snapshotSaveStep.value = "準備定點與 4 模型資料中...";

  try {
    // 若目前有查詢定點且尚未載入 4 模型，先自動補抓讓快照包含完整 4 模型預報
    if (selectedPoint.value && Object.keys(omModelsMap.value || {}).length === 0) {
      await loadOpenMeteoModels(false);
    }

    // 整理勾選要附帶儲存的 CWA 氣象圖
    const chosenOpts = SNAPSHOT_CHART_OPTIONS.filter((opt) =>
      snapSelectedChartIds.value.includes(opt.id)
    );
    const neededCats = [...new Set(chosenOpts.map((o) => o.cat))];
    if (neededCats.length > 0) {
      snapshotSaveStep.value = "取得中央氣象署圖資清單...";
      await Promise.all(neededCats.map((c) => fetchCategoryItemsForSnapshot(c)));
    }

    const matchedPairs = [];
    for (const opt of chosenOpts) {
      const catList = categoryCache.value[opt.cat] || [];
      const matchedItem =
        catList.find((it) => it.key === opt.id || it.dataset_id === opt.id) || null;
      if (matchedItem && (matchedItem.url || matchedItem.fallback_url)) {
        matchedPairs.push({ opt, item: matchedItem });
      }
    }

    const uploadedCharts = [];
    const BATCH_SIZE = 4;
    let doneCount = 0;
    for (let i = 0; i < matchedPairs.length; i += BATCH_SIZE) {
      const batch = matchedPairs.slice(i, i + BATCH_SIZE);
      snapshotSaveStep.value = `壓縮上傳氣象圖（${Math.min(i + batch.length, matchedPairs.length)} / ${matchedPairs.length}）...`;
      const results = await Promise.all(
        batch.map(({ opt, item }) => fetchAndUploadSingleChart(item, opt.cat))
      );
      for (const r of results) {
        if (r) uploadedCharts.push(r);
      }
      doneCount += batch.length;
      snapshotSaveStep.value = `已完成 ${doneCount} / ${matchedPairs.length} 張氣象圖...`;
    }

    snapshotSaveStep.value = "儲存天氣快照中...";
    const res = await fetch("/api/weather/snapshots", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin",
      body: JSON.stringify({
        title,
        stage_tag: "",
        location_label: selectedPoint.value?.label || "",
        lat: selectedPoint.value?.lat ?? null,
        lon: selectedPoint.value?.lon ?? null,
        elevation_m: effectiveElevationM.value ?? null,
        note: snapFormNote.value.trim(),
        point_data: pointData.value || {},
        catchment_data: catchmentData.value || {},
        models_data: omModelsMap.value || {},
        charts: uploadedCharts
      })
    });
    const data = await res.json();
    if (!res.ok || !data.ok) {
      throw new Error(data.error || "儲存天氣快照失敗");
    }

    showSaveSnapshotModal.value = false;
    await loadWeatherSnapshots();
    showWxToast(
      uploadedCharts.length > 0
        ? `已儲存天氣快照（含 ${uploadedCharts.length} 張壓縮氣象圖）`
        : "已儲存天氣快照"
    );
  } catch (err) {
    snapshotSaveError.value = err.message || "儲存快照失敗，請稍後再試";
  } finally {
    snapshotSaving.value = false;
    snapshotSaveStep.value = "";
  }
}

async function openSnapshotReplay(snapSummary) {
  if (isGuest.value || !snapSummary?.id) return;
  activeSnapshotLoading.value = true;
  snapshotsError.value = "";
  try {
    const res = await fetch(
      `/api/weather/snapshots/${encodeURIComponent(snapSummary.id)}`,
      { credentials: "same-origin" }
    );
    const data = await res.json();
    if (!res.ok || !data.ok || !data.snapshot) {
      throw new Error(data.error || "無法載入此筆天氣快照");
    }
    const snap = data.snapshot;

    // 首次進入快照模式時先暫存目前即時查詢狀態，方便一鍵返回
    if (!activeSnapshot.value) {
      liveStateBackup.value = {
        activeMainTab: activeMainTab.value,
        activeCategory: activeCategory.value,
        activeItemKey: activeItemKey.value,
        pressureViewMode: pressureViewMode.value,
        selectedOmModel: selectedOmModel.value,
        selectedPoint: selectedPoint.value ? { ...selectedPoint.value } : null,
        pointData: pointData.value,
        catchmentData: catchmentData.value,
        catchmentCoordKey: catchmentCoordKey.value,
        pointElevationM: pointElevationM.value,
        omModelsMap: omModelsMap.value,
        omModelsCoordKey: omModelsCoordKey.value
      };
    }

    activeSnapshot.value = snap;
    snapshotReviewNote.value = snap.note || "";
    showSnapshotsDrawer.value = false;
    categoryError.value = "";
    categoryLoading.value = false;
    imgErrorMap.value = {};

    const hasPoint =
      snap.point_data &&
      typeof snap.point_data === "object" &&
      Object.keys(snap.point_data).length > 0 &&
      snap.lat !== null &&
      snap.lat !== undefined &&
      snap.lon !== null &&
      snap.lon !== undefined;

    const hasCharts = Array.isArray(snap.charts) && snap.charts.length > 0;

    // 預選第一個快照有封存的圖資分類（優先保留當前分類若有封存）
    if (hasCharts) {
      const firstAvailCat =
        (isCategoryAvailableInSnapshot(activeCategory.value)
          ? activeCategory.value
          : MAP_CATEGORIES.find((c) => isCategoryAvailableInSnapshot(c.id))?.id) || "";
      if (firstAvailCat) {
        activeCategory.value = firstAvailCat;
        const catItems = snapshotChartsByCat.value[firstAvailCat] || [];
        activeItemKey.value = catItems[0]?.key || "";
        if (firstAvailCat === "pressure") {
          pressureViewMode.value = catItems.some((it) => it.key !== "F-C0035-001")
            ? "grid"
            : "hero";
        }
      }
    }

    // 盡量留在原本所在的頁籤，僅當目前頁籤在此快照無資料時才切到有資料的頁籤
    if (activeMainTab.value === "cwa" && !hasCharts && hasPoint) {
      activeMainTab.value = "point";
    } else if (isPointTab.value && !hasPoint && hasCharts) {
      activeMainTab.value = "cwa";
    }

    if (hasPoint) {
      selectedPoint.value = {
        lat: Number(snap.lat),
        lon: Number(snap.lon),
        label: snap.location_label || `${Number(snap.lat).toFixed(4)}, ${Number(snap.lon).toFixed(4)}`,
        formatLabel: `歷史快照（${snap.captured_at}）`
      };
      pointData.value = snap.point_data;
      catchmentData.value =
        snap.catchment_data && Object.keys(snap.catchment_data).length > 0
          ? snap.catchment_data
          : null;
      catchmentCoordKey.value = catchmentData.value ? getCoordKey(snap.lat, snap.lon) : "";
      pointElevationM.value =
        snap.elevation_m !== null && snap.elevation_m !== undefined
          ? snap.elevation_m
          : catchmentData.value?.ok
            ? catchmentData.value.elevationM
            : null;
      omModelsMap.value =
        snap.models_data && typeof snap.models_data === "object" ? snap.models_data : {};
      omModelsCoordKey.value = `${Number(snap.lat).toFixed(3)},${Number(snap.lon).toFixed(3)}`;
      selectedOmModel.value = pointData.value?.open_meteo
        ? "best_match"
        : Object.keys(omModelsMap.value)[0] || "best_match";
      cloudTimeIdx.value = 0;

      if (isPointTab.value) {
        await nextTick();
        if (!mapInstance) initPointMap();
        renderPointOnMap(snap.lat, snap.lon, true);
        syncMapModeVisuals();
      }
    } else {
      selectedPoint.value = null;
      pointData.value = null;
      catchmentData.value = null;
      catchmentCoordKey.value = "";
      pointElevationM.value = null;
      omModelsMap.value = {};
    }

    window.scrollTo({ top: 0, behavior: "smooth" });
    showWxToast(`已還原歷史快照「${snap.title}」`);
  } catch (err) {
    snapshotsError.value = err.message || "載入快照失敗";
  } finally {
    activeSnapshotLoading.value = false;
  }
}

function exitSnapshotReplay() {
  const backup = liveStateBackup.value;
  activeSnapshot.value = null;
  liveStateBackup.value = null;
  imgErrorMap.value = {};
  if (backup) {
    activeCategory.value = backup.activeCategory || (cwaConfigured.value ? "radar" : "rainfall");
    activeItemKey.value = backup.activeItemKey || "";
    pressureViewMode.value = backup.pressureViewMode || "grid";
    selectedOmModel.value = backup.selectedOmModel || "best_match";
    selectedPoint.value = backup.selectedPoint;
    pointData.value = backup.pointData;
    catchmentData.value = backup.catchmentData;
    catchmentCoordKey.value = backup.catchmentCoordKey || "";
    pointElevationM.value = backup.pointElevationM ?? null;
    omModelsMap.value = backup.omModelsMap || {};
    omModelsCoordKey.value = backup.omModelsCoordKey || "";
    if (backup.selectedPoint && mapInstance) {
      renderPointOnMap(backup.selectedPoint.lat, backup.selectedPoint.lon, true);
      syncMapModeVisuals();
    } else if (targetMarker?.dragging) {
      targetMarker.dragging.enable();
      syncMapModeVisuals();
    }
    if (
      activeMainTab.value === "cwa" &&
      activeCategory.value !== "moisture" &&
      activeCategory.value !== "snowline" &&
      !categoryCache.value[activeCategory.value]?.length
    ) {
      selectCategory(activeCategory.value, false);
    } else if (activeMainTab.value === "cwa" && activeCategory.value === "snowline") {
      loadSnowlineOverview(false);
    }
  } else if (targetMarker?.dragging) {
    targetMarker.dragging.enable();
    syncMapModeVisuals();
  }
  showWxToast("已回到即時氣象查詢");
}

async function saveSnapshotReviewNote() {
  if (!activeSnapshot.value) return;
  snapshotNoteSaving.value = true;
  try {
    const res = await fetch(
      `/api/weather/snapshots/${encodeURIComponent(activeSnapshot.value.id)}`,
      {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        credentials: "same-origin",
        body: JSON.stringify({
          title: activeSnapshot.value.title,
          stage_tag: activeSnapshot.value.stage_tag,
          note: snapshotReviewNote.value.trim()
        })
      }
    );
    const data = await res.json();
    if (!res.ok || !data.ok) {
      throw new Error(data.error || "儲存復盤筆記失敗");
    }
    activeSnapshot.value = {
      ...activeSnapshot.value,
      note: snapshotReviewNote.value.trim(),
      updated_at: data.snapshot?.updated_at || activeSnapshot.value.updated_at
    };
    await loadWeatherSnapshots();
    showWxToast("已更新事後復盤筆記");
  } catch (err) {
    showWxToast(err.message || "儲存失敗");
  } finally {
    snapshotNoteSaving.value = false;
  }
}

async function deleteWeatherSnapshot(snap) {
  if (!snap?.id) return;
  if (!confirm(`確定要永久刪除天氣快照「${snap.title}」嗎？（含已保存的氣象圖，無法復原）`)) {
    return;
  }
  try {
    const res = await fetch(`/api/weather/snapshots/${encodeURIComponent(snap.id)}`, {
      method: "DELETE",
      credentials: "same-origin"
    });
    const data = await res.json();
    if (!res.ok || !data.ok) {
      throw new Error(data.error || "刪除失敗");
    }
    if (activeSnapshot.value?.id === snap.id) {
      exitSnapshotReplay();
    }
    await loadWeatherSnapshots();
    showWxToast("已刪除天氣快照");
  } catch (err) {
    snapshotsError.value = err.message || "刪除快照失敗";
  }
}

watch(activeMainTab, async (tab) => {
  if (tab === "point") {
    await nextTick();
    if (!mapInstance) {
      initPointMap();
    } else {
      mapInstance.invalidateSize(false);
      if (selectedPoint.value) {
        renderPointOnMap(selectedPoint.value.lat, selectedPoint.value.lon, false);
      }
      syncMapModeVisuals();
    }
    if (isHydrologyView.value && selectedPoint.value && !activeSnapshot.value) {
      fetchCatchmentForCurrentPoint();
    }
  }
});

watch(weatherReportTab, (subTab) => {
  syncMapModeVisuals();
  if (subTab === "hydrology" && selectedPoint.value && !activeSnapshot.value) {
    fetchCatchmentForCurrentPoint();
  }
});

onMounted(async () => {
  loadOverview();
  loadWeatherHistory();
  if (!isGuest.value) {
    loadWeatherSnapshots();
  }
  document.addEventListener("click", handleDocumentClick);
  document.addEventListener("keydown", handleWeatherKeydown);
  if (isPointTab.value) {
    await nextTick();
    initPointMap();
  }
});

onBeforeUnmount(() => {
  clearWxToast();
  document.removeEventListener("click", handleDocumentClick);
  document.removeEventListener("keydown", handleWeatherKeydown);
  if (searchDebounceTimer) clearTimeout(searchDebounceTimer);
  if (mapResizeObserver) {
    mapResizeObserver.disconnect();
    mapResizeObserver = null;
  }
  if (mapInstance) {
    mapInstance.remove();
    mapInstance = null;
  }
});
</script>

<template>
  <div class="weather-page">
    <!-- 頂部標題列 -->
    <header class="weather-header">
      <div>
        <div class="page-title-row">
          <h1 class="page-title">氣象與水文整合查詢</h1>
          <FeatureHelpModal guide-key="weather" />
        </div>
        <p class="page-sub">
          整合中央氣象署大範圍圖資、警特報、定點測站雨量、水利署水位站與集水區觀察員水文評估。
        </p>
      </div>
      <div v-if="isSnapshotMode" class="header-time header-time-snap">
        快照時間 {{ activeSnapshot.captured_at }}
      </div>
      <div v-else-if="serverTimeTw" class="header-time">
        台灣時間 {{ serverTimeTw }}
      </div>
    </header>

    <!-- 正在檢視個人歷史天氣快照（僅顯示快照封存資料，隱藏即時警特報與未封存項目） -->
    <section v-if="activeSnapshot" class="snap-replay-shell">
      <div class="snap-replay-banner">
        <div class="snap-replay-info">
          <span class="snap-replay-pill">📸 歷史天氣快照</span>
          <strong class="snap-replay-title">{{ activeSnapshot.title }}</strong>
          <span class="snap-replay-time">
            拍攝時間：{{ activeSnapshot.captured_at }}
            <template v-if="activeSnapshot.location_label">
              · {{ activeSnapshot.location_label }}
            </template>
            <template v-if="activeSnapshot.elevation_m !== null && activeSnapshot.elevation_m !== undefined">
              （{{ Math.round(activeSnapshot.elevation_m) }} m）
            </template>
            <template v-if="snapshotHasCharts">
              · 已封存 {{ snapshotChartsList.length }} 張氣象圖
            </template>
          </span>
        </div>
        <button type="button" class="snap-exit-btn" @click="exitSnapshotReplay">
          ↩ 回到即時查詢
        </button>
      </div>

      <!-- 事後實際天氣復盤筆記 -->
      <div class="snap-review-card">
        <div class="snap-card-head">
          <strong>📝 事後實際天氣復盤筆記（記錄現場實況與各模型準確度）</strong>
          <button
            type="button"
            class="snap-save-note-btn"
            :disabled="snapshotNoteSaving"
            @click="saveSnapshotReviewNote"
          >
            {{ snapshotNoteSaving ? "儲存中..." : "儲存復盤筆記" }}
          </button>
        </div>
        <textarea
          v-model="snapshotReviewNote"
          rows="2"
          maxlength="2000"
          class="snap-review-textarea"
          placeholder="例如：實際上午晴朗無風，14:30 起白牆、16:00 下小雨約 3mm，這次 ECMWF 預報最準、GFS 偏樂觀..."
        ></textarea>
      </div>
    </section>

    <!-- 置頂：CWA API 金鑰尚未設定提醒（僅於即時模式且未設定時顯示） -->
    <div v-if="!isSnapshotMode && !cwaConfigured" class="config-notice">
      <strong>尚未設定中央氣象署 API 金鑰（<code>CWA_API_KEY</code>）</strong>
      <span>
        目前「雨量實測直連圖」、「集水區觀察員（accTW）」、「水利署即時水位站」與「地名搜尋」均可直接使用；
        如需開啟雷達、衛星、氣壓、警特報、氣象站與鄉鎮預報，請於本機 <code>.dev.vars</code> 或 Cloudflare Secret 設定 <code>CWA_API_KEY</code>。
      </span>
    </div>

    <!-- 置頂：天氣警特報橫幅（即時資訊，快照模式不顯示以免混淆） -->
    <section
      v-if="!isSnapshotMode && cwaConfigured"
      :class="['alert-banner', alerts.length > 0 ? 'has-alerts' : 'no-alerts']"
    >
      <div class="alert-top">
        <div class="alert-summary">
          <span :class="['alert-dot', alerts.length > 0 ? 'warn' : 'ok']"></span>
          <template v-if="alerts.length > 0">
            <strong>全台現有 {{ alerts.length }} 項天氣警特報：</strong>
            <span class="alert-titles">
              {{ alerts.map((a) => `${a.title}（${a.counties.slice(0, 4).join("、")}${a.counties.length > 4 ? "等" : ""}）`).join(" ｜ ") }}
            </span>
          </template>
          <template v-else>
            <span>目前全台無發布天氣警特報（來源：中央氣象署 W-C0033-001）</span>
          </template>
        </div>
        <button
          v-if="alerts.length > 0"
          type="button"
          class="alert-toggle-btn"
          @click="alertsExpanded = !alertsExpanded"
        >
          {{ alertsExpanded ? "收合明細" : "展開明細" }}
        </button>
      </div>

      <div v-if="alertsExpanded && alerts.length > 0" class="alert-detail-list">
        <div v-for="(al, idx) in alerts" :key="idx" class="alert-detail-item">
          <div class="alert-detail-title">{{ al.title }}</div>
          <div class="alert-detail-counties">
            影響縣市：{{ al.counties.join("、") || "全台" }}
          </div>
          <div v-if="al.start_time || al.end_time" class="alert-detail-time">
            有效時間：{{ formatObsTime(al.start_time) }} ～ {{ formatObsTime(al.end_time) }}
          </div>
        </div>
      </div>
    </section>

    <!-- 兩大主頁籤（快照模式下僅開放該快照有封存的分頁） -->
    <div class="main-tab-bar" role="tablist" aria-label="氣象與水文功能分類">
      <button
        type="button"
        role="tab"
        :aria-selected="activeMainTab === 'point'"
        :disabled="isSnapshotMode && !snapshotHasPoint"
        :title="isSnapshotMode && !snapshotHasPoint ? '此快照未封存定點查詢資料' : ''"
        :class="['main-tab-btn', { active: activeMainTab === 'point' }]"
        @click="(!isSnapshotMode || snapshotHasPoint) && (activeMainTab = 'point')"
      >
        定點查詢
        <template v-if="isSnapshotMode && !snapshotHasPoint">（無快照）</template>
      </button>
      <button
        type="button"
        role="tab"
        :aria-selected="activeMainTab === 'cwa'"
        :disabled="isSnapshotMode && !snapshotHasCharts"
        :title="isSnapshotMode && !snapshotHasCharts ? '此快照未封存全台天氣觀測圖資' : ''"
        :class="['main-tab-btn', { active: activeMainTab === 'cwa' }]"
        @click="(!isSnapshotMode || snapshotHasCharts) && (activeMainTab = 'cwa')"
      >
        全台天氣觀測
        <template v-if="isSnapshotMode">
          （{{ snapshotHasCharts ? `${snapshotChartsList.length} 張` : "無快照" }}）
        </template>
      </button>
    </div>

    <!-- =================================================== -->
    <!-- 分頁二：全台天氣觀測（雷達／雨量／預報／氣壓／水氣／雪線／衛星／波浪／颱風） -->
    <!-- =================================================== -->
    <section v-show="activeMainTab === 'cwa'" class="overview-panel">
      <div class="cat-strip">
        <button
          v-for="cat in MAP_CATEGORIES"
          :key="cat.id"
          type="button"
          :disabled="isSnapshotMode && !isCategoryAvailableInSnapshot(cat.id)"
          :title="
            isSnapshotMode && !isCategoryAvailableInSnapshot(cat.id)
              ? cat.id === 'moisture' || cat.id === 'snowline'
                ? '此項為即時互動圖資，無快照資料'
                : '此快照未封存此分類圖資'
              : ''
          "
          :class="['cat-pill', { active: activeCategory === cat.id }]"
          @click="selectCategory(cat.id)"
        >
          {{ cat.label }}
        </button>
      </div>

      <div class="map-viewer-card">
        <!-- 水氣動態（僅即時模式顯示；快照模式已停用按鈕） -->
        <template v-if="!isSnapshotMode && activeCategory === 'moisture'">
          <div class="moisture-toolbar">
            <div class="moisture-ctrl-group">
              <span class="moisture-ctrl-label">圖層</span>
              <div class="sub-item-pills">
                <button
                  v-for="ov in MOISTURE_OVERLAYS"
                  :key="ov.id"
                  type="button"
                  :class="['sub-pill', { active: moistureOverlay === ov.id }]"
                  @click="moistureOverlay = ov.id"
                >
                  {{ ov.label }}
                </button>
              </div>
            </div>

            <div v-if="moistureOverlay === 'rh'" class="moisture-ctrl-group">
              <span class="moisture-ctrl-label">高度層</span>
              <div class="sub-item-pills">
                <button
                  v-for="lv in MOISTURE_LEVELS"
                  :key="lv.id"
                  type="button"
                  :class="['sub-pill', { active: moistureLevel === lv.id }]"
                  @click="moistureLevel = lv.id"
                >
                  {{ lv.label }}
                </button>
              </div>
            </div>

            <div class="moisture-ctrl-group">
              <span class="moisture-ctrl-label">模式</span>
              <div class="sub-item-pills">
                <button
                  v-for="pr in MOISTURE_PRODUCTS"
                  :key="pr.id"
                  type="button"
                  :class="['sub-pill', { active: moistureProduct === pr.id }]"
                  @click="moistureProduct = pr.id"
                >
                  {{ pr.label }}
                </button>
              </div>
            </div>

            <div class="moisture-ctrl-group moisture-ctrl-right">
              <a
                :href="windyMoistureFullLink"
                target="_blank"
                rel="noopener noreferrer"
                class="ext-link-btn"
              >
                開 Windy ↗
              </a>
            </div>
          </div>

          <div class="windy-moisture-wrap">
            <iframe
              :key="windyMoistureUrl"
              :src="windyMoistureUrl"
              class="windy-moisture-frame"
              title="Windy 互動水氣與雲雨動態大圖"
              loading="lazy"
              allowfullscreen
            ></iframe>
          </div>

          <p class="moisture-tip">
            判讀提示：<strong>850 hPa（約 1,500m）</strong>看東北季風／西南風與中低海拔水氣，<strong>700 hPa（約 3,000m）</strong>看百岳高山與華南雲雨帶；拖動畫面下方時間軸或按播放即可觀察未來幾天水氣靠近過程。
          </p>
        </template>

        <!-- 雪線／0°C 線（上：Windy 0°C 雪線圖；中：中央氣象署即時溫度分布圖；下：可能降雪／結冰山區監測） -->
        <template v-else-if="!isSnapshotMode && activeCategory === 'snowline'">
          <!-- 上方：Windy 全台灣 0°C 線（雪線）互動地圖 -->
          <div class="moisture-toolbar">
            <div class="moisture-ctrl-group">
              <span class="moisture-ctrl-label">圖層</span>
              <div class="sub-item-pills">
                <button
                  v-for="ov in SNOW_WINDY_OVERLAYS"
                  :key="ov.id"
                  type="button"
                  :class="['sub-pill', { active: snowWindyOverlay === ov.id }]"
                  @click="snowWindyOverlay = ov.id"
                >
                  {{ ov.label }}
                </button>
              </div>
            </div>

            <div class="moisture-ctrl-group">
              <span class="moisture-ctrl-label">模式</span>
              <div class="sub-item-pills">
                <button
                  v-for="pr in MOISTURE_PRODUCTS"
                  :key="`sw-${pr.id}`"
                  type="button"
                  :class="['sub-pill', { active: snowWindyProduct === pr.id }]"
                  @click="snowWindyProduct = pr.id"
                >
                  {{ pr.label }}
                </button>
              </div>
            </div>

            <div class="moisture-ctrl-group moisture-ctrl-right">
              <a
                :href="windySnowFullLink"
                target="_blank"
                rel="noopener noreferrer"
                class="ext-link-btn"
              >
                開 Windy ↗
              </a>
            </div>
          </div>

          <div class="windy-moisture-wrap">
            <iframe
              :key="windySnowUrl"
              :src="windySnowUrl"
              class="windy-moisture-frame"
              title="Windy 全台灣 0°C 雪線與降雪互動地圖"
              loading="lazy"
              allowfullscreen
            ></iframe>
          </div>

          <p class="moisture-tip">
            判讀提示：<strong>0°C 線（結冰高度）</strong>色條最左端白色代表平地 0m 達 0°C；看百岳 3,000m 0°C 線請切「<strong>700hPa 氣溫（約3,000m）</strong>」、看中級山／太平山・陽明山級寒流請切「<strong>850hPa 氣溫（約1,500m）</strong>」（藍紫色＝已 ≤ 0°C）。
          </p>

          <!-- 中間：中央氣象署・全台灣即時溫度分布圖（O-A0038-001） -->
          <div class="snowline-cwa-section">
            <div class="viewer-toolbar">
              <div class="viewer-single-head">
                <strong class="viewer-single-title">
                  {{ cwaTempMapItem?.title || "中央氣象署・全台灣即時溫度分布圖" }}
                </strong>
                <span v-if="cwaTempMapItem?.issued_at" class="viewer-time">
                  發布：{{ formatObsTime(cwaTempMapItem.issued_at) }}
                </span>
              </div>
              <button
                type="button"
                class="btn btn-outline btn-sm"
                :disabled="snowlineLoading"
                @click="loadSnowlineOverview(true)"
              >
                {{ snowlineLoading ? "更新中..." : "重新整理" }}
              </button>
            </div>

            <div v-if="snowlineLoading && !cwaTempMapItem" class="viewer-state">
              正在向中央氣象署讀取最新全台溫度分布圖...
            </div>
            <div v-else-if="cwaTempMapItem && getItemImageSrc(cwaTempMapItem) && imgErrorMap[cwaTempMapItem.key] !== 'failed'" class="viewer-stage">
              <div class="viewer-img-wrap" @click="openLightbox(cwaTempMapItem)">
                <img
                  :key="getItemImageSrc(cwaTempMapItem)"
                  :src="getItemImageSrc(cwaTempMapItem)"
                  :alt="cwaTempMapItem.title"
                  class="viewer-img"
                  loading="lazy"
                  @error="handleMapImageError(cwaTempMapItem)"
                />
                <span class="zoom-hint">點擊圖片放大檢視</span>
              </div>
            </div>
            <div v-else class="viewer-state viewer-state-warn">
              {{ cwaTempMapItem?.error || snowlineError || "目前暫無中央氣象署即時溫度分布圖。" }}
            </div>

            <p class="moisture-tip">
              判讀提示：本圖取自<strong>中央氣象署即時溫度分布圖（O-A0038-001，每小時更新）</strong>，貼合台灣高山地形呈現全島實測氣溫；中央山脈與雪山山脈呈現深藍／藍紫色即代表接近或低於 0°C 的低溫結冰帶。
            </p>
          </div>

          <!-- 地圖下方：可能下雪／結冰山區監測（預設僅顯示未來 72h 有雪訊或結冰風險的山區） -->
          <div class="snowline-peaks-section">
            <div class="snowline-head-bar">
              <div>
                <strong class="snowline-sec-title">可能降雪／結冰山區監測（未來 72h）</strong>
                <span class="snowline-sec-sub">
                  監測全台 7 座指標百岳；預設僅列出有降雪、雨夾雪或結冰訊號的山區
                </span>
              </div>
              <div class="snowline-head-actions">
                <div class="sub-item-pills">
                  <button
                    type="button"
                    :class="['sub-pill', { active: snowPeakFilter === 'active' }]"
                    @click="snowPeakFilter = 'active'"
                  >
                    有雪／結冰（{{ snowAlertPeaks.length }}）
                  </button>
                  <button
                    type="button"
                    :class="['sub-pill', { active: snowPeakFilter === 'all' }]"
                    @click="snowPeakFilter = 'all'"
                  >
                    全部 {{ snowlineData?.peaks?.length || 7 }} 區
                  </button>
                </div>
                <button
                  type="button"
                  class="btn btn-outline btn-sm"
                  :disabled="snowlineLoading"
                  @click="loadSnowlineOverview(true)"
                >
                  {{ snowlineLoading ? "更新中..." : "重新整理" }}
                </button>
              </div>
            </div>

            <div class="snowline-model-row">
              <span class="moisture-ctrl-label">山區預報模式</span>
              <div class="sub-item-pills">
                <button
                  v-for="m in OPEN_METEO_MODEL_OPTIONS"
                  :key="`sl-${m.key}`"
                  type="button"
                  :class="['sub-pill', { active: snowlineModel === m.key }]"
                  :disabled="snowlineLoading && snowlineModel === m.key"
                  @click="selectSnowlineModel(m.key)"
                >
                  {{ m.short }}
                </button>
              </div>
            </div>

            <div v-if="snowlineLoading && !snowlineData" class="viewer-state">
              正在抓取全台指標高山 0°C 雪線與降雪訊號...
            </div>
            <div v-else-if="snowlineError && !snowlineData" class="viewer-state viewer-state-warn">
              {{ snowlineError }}
            </div>
            <template v-else-if="snowlineData">
              <!-- 全台 0°C 雪線總覽指標 -->
              <div class="snowline-summary-grid">
                <div class="snowline-stat-card">
                  <span class="snowline-stat-label">目前全台最低 0°C 線</span>
                  <strong
                    :class="[
                      'snowline-stat-val',
                      (snowlineData.summary?.lowest_now_m ?? 9999) <= 3500 ? 'val-ice' : ''
                    ]"
                  >
                    {{
                      snowlineData.summary?.lowest_now_m != null
                        ? `${snowlineData.summary.lowest_now_m.toLocaleString()} m`
                        : "—"
                    }}
                  </strong>
                  <span class="snowline-stat-sub">
                    {{ snowlineData.summary?.lowest_now_peak || "指標高山" }}
                  </span>
                </div>
                <div class="snowline-stat-card">
                  <span class="snowline-stat-label">未來 72h 最低 0°C 線</span>
                  <strong
                    :class="[
                      'snowline-stat-val',
                      (snowlineData.summary?.lowest_72h_m ?? 9999) <= 3500 ? 'val-ice' : ''
                    ]"
                  >
                    {{
                      snowlineData.summary?.lowest_72h_m != null
                        ? `${snowlineData.summary.lowest_72h_m.toLocaleString()} m`
                        : "—"
                    }}
                  </strong>
                  <span class="snowline-stat-sub">
                    <template v-if="snowlineData.summary?.lowest_72h_peak">
                      {{ snowlineData.summary.lowest_72h_peak }}
                      <template v-if="snowlineData.summary?.lowest_72h_time">
                        · {{ formatSnowTimeShort(snowlineData.summary.lowest_72h_time) }}
                      </template>
                    </template>
                    <template v-else>—</template>
                  </span>
                </div>
                <div class="snowline-stat-card">
                  <span class="snowline-stat-label">72h 降雪／雨夾雪山區</span>
                  <strong
                    :class="[
                      'snowline-stat-val',
                      (snowlineData.summary?.snow_peak_count ?? 0) > 0 ? 'val-ice' : ''
                    ]"
                  >
                    {{ snowlineData.summary?.snow_peak_count ?? 0 }} / {{ snowlineData.peaks?.length || 7 }} 區
                  </strong>
                  <span class="snowline-stat-sub">
                    模式：{{ snowlineData.model_label || "綜合預設" }}
                  </span>
                </div>
              </div>

              <!-- 篩選後無雪訊提示 -->
              <div v-if="!visibleSnowPeaks.length" class="snowline-empty-box">
                <span>目前未來 72 小時全台 7 座指標高山暫無降雪或結冰訊號。</span>
                <button
                  type="button"
                  class="snow-jump-btn"
                  @click="snowPeakFilter = 'all'"
                >
                  檢視全部 7 區 0°C 線高度
                </button>
              </div>

              <!-- 指標山區 0°C 雪線卡片（點擊切換下方 72h 趨勢圖，或一鍵查定點） -->
              <div v-else class="snowline-peaks-grid">
                <div
                  v-for="pk in visibleSnowPeaks"
                  :key="pk.id"
                  :class="[
                    'snow-peak-card',
                    { active: selectedSnowPeak?.id === pk.id, 'is-snow': pk.snow_risk === 'snow' }
                  ]"
                  @click="selectedSnowPeakId = pk.id"
                >
                  <div class="snow-peak-top">
                    <div>
                      <strong class="snow-peak-name">{{ pk.name }}</strong>
                      <span class="snow-peak-ele">{{ pk.ele_m.toLocaleString() }}m</span>
                    </div>
                    <span :class="['snow-risk-badge', getSnowRiskMeta(pk.snow_risk).cls]">
                      <template v-if="pk.snow_risk === 'snow' && pk.est_snow_cm_72h > 0">
                        ❄️ 約 {{ pk.est_snow_cm_72h }}cm
                      </template>
                      <template v-else>{{ getSnowRiskMeta(pk.snow_risk).label }}</template>
                    </span>
                  </div>
                  <div class="snow-peak-region">{{ pk.region }}</div>

                  <div class="snow-peak-metrics">
                    <div class="snow-metric-cell">
                      <span>目前 0°C 線</span>
                      <strong>
                        {{ pk.current_freezing_m != null ? `${pk.current_freezing_m.toLocaleString()}m` : "—" }}
                      </strong>
                    </div>
                    <div class="snow-metric-cell">
                      <span>72h 最低雪線</span>
                      <strong
                        :class="
                          pk.min_freezing_72h_m != null && pk.min_freezing_72h_m <= pk.ele_m + 150
                            ? 'val-ice'
                            : ''
                        "
                      >
                        {{ pk.min_freezing_72h_m != null ? `${pk.min_freezing_72h_m.toLocaleString()}m` : "—" }}
                      </strong>
                    </div>
                    <div class="snow-metric-cell">
                      <span>72h 峰頂低溫</span>
                      <strong
                        :class="
                          pk.min_peak_temp_72h != null && pk.min_peak_temp_72h <= 1 ? 'val-ice' : ''
                        "
                      >
                        {{ pk.min_peak_temp_72h != null ? `${pk.min_peak_temp_72h}°C` : "—" }}
                      </strong>
                    </div>
                  </div>

                  <div class="snow-peak-foot">
                    <span class="snow-peak-time">
                      <template v-if="pk.min_freezing_72h_time">
                        最低點：{{ formatSnowTimeShort(pk.min_freezing_72h_time) }}
                      </template>
                      <template v-else>—</template>
                    </span>
                    <button
                      type="button"
                      class="snow-jump-btn"
                      @click.stop="jumpToSnowPeakForecast(pk)"
                    >
                      定點詳情 →
                    </button>
                  </div>
                </div>
              </div>

              <!-- 選定高山 72h 0°C 凍結線趨勢圖 -->
              <div v-if="visibleSnowPeaks.length && selectedSnowPeak?.timeline_72h?.length" class="snow-trend-card">
                <div class="snow-trend-head">
                  <div>
                    <strong>
                      {{ selectedSnowPeak.name }}（{{ selectedSnowPeak.ele_m.toLocaleString() }}m）未來 72 小時 0°C 雪線走勢
                    </strong>
                    <span class="snow-trend-sub">
                      藍線為該山峰海拔；柱狀低於或貼近藍線代表峰頂已達 0°C 結冰／降雪條件
                    </span>
                  </div>
                  <button
                    type="button"
                    class="btn btn-outline btn-sm"
                    @click="jumpToSnowPeakForecast(selectedSnowPeak)"
                  >
                    前往 {{ selectedSnowPeak.name }} 7 天預報 →
                  </button>
                </div>

                <div class="snow-chart-shell">
                  <div class="snow-chart-yaxis">
                    <span>5,000m</span>
                    <span>3,800m</span>
                    <span>2,600m</span>
                    <span>1,500m</span>
                  </div>
                  <div class="snow-chart-stage">
                    <!-- 山峰海拔參考線（與 134px 柱狀軌道完全對齊） -->
                    <div class="snow-ref-overlay">
                      <div
                        class="snow-peak-ref-line"
                        :style="{ bottom: `${getSnowlineHeightPct(selectedSnowPeak.ele_m)}%` }"
                      >
                        <span>峰頂 {{ selectedSnowPeak.ele_m.toLocaleString() }}m</span>
                      </div>
                    </div>
                    <div class="snow-bars-row">
                      <div
                        v-for="(pt, idx) in selectedSnowPeak.timeline_72h"
                        :key="pt.time || idx"
                        class="snow-bar-col"
                        :title="`${formatSnowTimeShort(pt.time)}｜0°C 線 ${pt.freezing_m ?? '—'}m｜峰頂約 ${pt.peak_temp ?? '—'}°C｜降水 ${pt.precip_mm ?? 0}mm${pt.snow_cm > 0 ? `｜降雪約 ${pt.snow_cm}cm` : ''}`"
                      >
                        <span v-if="pt.snow_cm > 0" class="snow-bar-flake">❄️</span>
                        <div class="snow-bar-track">
                          <div
                            :class="[
                              'snow-bar-fill',
                              pt.snow_cm > 0
                                ? 'is-snowing'
                                : pt.freezing_m != null && pt.freezing_m <= selectedSnowPeak.ele_m + 150
                                  ? 'is-freezing'
                                  : ''
                            ]"
                            :style="{ height: `${getSnowlineHeightPct(pt.freezing_m)}%` }"
                          ></div>
                        </div>
                        <span class="snow-bar-fz">
                          {{ pt.freezing_m != null ? `${(pt.freezing_m / 1000).toFixed(1)}k` : "—" }}
                        </span>
                        <span class="snow-bar-time">
                          {{ idx % 2 === 0 ? String(pt.time || "").slice(11, 13) : "" }}
                        </span>
                        <span v-if="idx === 0 || String(pt.time || '').slice(11, 13) === '00'" class="snow-bar-day">
                          {{ String(pt.time || "").slice(5, 10).replace("-", "/") }}
                        </span>
                      </div>
                    </div>
                  </div>
                </div>
              </div>
            </template>
          </div>
        </template>

        <template v-else>
        <div class="viewer-toolbar">
          <div v-if="isPressureGallery" class="sub-item-pills">
            <button
              type="button"
              :disabled="isSnapshotMode && !snapshotHasPressureGrid"
              :title="isSnapshotMode && !snapshotHasPressureGrid ? '此快照未封存一週氣壓預測圖' : ''"
              :class="['sub-pill', { active: pressureViewMode === 'grid' }]"
              @click="(!isSnapshotMode || snapshotHasPressureGrid) && (pressureViewMode = 'grid')"
            >
              一週氣壓預測（{{ isSnapshotMode ? `${pressureGridItems.length} 日` : "8 日並排" }}）
            </button>
            <button
              type="button"
              :disabled="isSnapshotMode && !snapshotHasPressureHero"
              :title="isSnapshotMode && !snapshotHasPressureHero ? '此快照未封存最新地面天氣圖' : ''"
              :class="['sub-pill', { active: pressureViewMode === 'hero' }]"
              @click="(!isSnapshotMode || snapshotHasPressureHero) && (pressureViewMode = 'hero')"
            >
              最新地面天氣圖（大圖）
            </button>
          </div>
          <div v-else-if="displaySubPillItems.length > 1" class="sub-item-pills">
            <button
              v-for="it in displaySubPillItems"
              :key="it.key"
              type="button"
              :disabled="isSnapshotMode && !it.available"
              :title="isSnapshotMode && !it.available ? '此快照未封存此張圖資' : ''"
              :class="['sub-pill', { active: activeMapItem?.key === it.key }]"
              @click="it.available && (activeItemKey = it.key)"
            >
              {{ it.short_title || it.title }}
            </button>
          </div>
          <div v-else class="viewer-single-head">
            <strong class="viewer-single-title">
              {{ activeMapItem?.title || MAP_CATEGORIES.find((c) => c.id === activeCategory)?.label }}
            </strong>
            <span v-if="activeMapItem?.issued_at" class="viewer-time">
              發布：{{ formatObsTime(activeMapItem.issued_at) }}
            </span>
          </div>

          <button
            v-if="!isSnapshotMode"
            type="button"
            class="btn btn-outline btn-sm"
            :disabled="categoryLoading || overviewLoading"
            @click="selectCategory(activeCategory, true)"
          >
            {{ categoryLoading ? "更新中..." : "重新整理" }}
          </button>
          <span v-else class="snap-viewer-tag">
            📸 快照封存圖資
          </span>
        </div>

        <div v-if="categoryLoading" class="viewer-state">
          正在向中央氣象署讀取最新圖資...
        </div>

        <div v-else-if="categoryError" class="viewer-state viewer-state-warn">
          {{ categoryError }}
        </div>

        <!-- 氣壓／天氣圖：切換「最新地面天氣圖（大圖）」或「一週 8 日並排」 -->
        <div v-else-if="isPressureGallery" class="pressure-layout">
          <div v-if="pressureViewMode === 'hero' && pressureHeroItem" class="viewer-stage">
            <div class="viewer-meta-row">
              <strong>{{ pressureHeroItem.title }}</strong>
              <span v-if="pressureHeroItem.issued_at" class="viewer-time">
                發布：{{ formatObsTime(pressureHeroItem.issued_at) }}
              </span>
            </div>
            <div
              v-if="getItemImageSrc(pressureHeroItem) && imgErrorMap[pressureHeroItem.key] !== 'failed'"
              class="viewer-img-wrap"
              @click="openLightbox(pressureHeroItem)"
            >
              <img
                :key="getItemImageSrc(pressureHeroItem)"
                :src="getItemImageSrc(pressureHeroItem)"
                :alt="pressureHeroItem.title"
                class="viewer-img"
                loading="lazy"
                @error="handleMapImageError(pressureHeroItem)"
              />
              <span class="zoom-hint">點擊圖片放大檢視</span>
            </div>
            <div v-else class="viewer-state">
              {{ pressureHeroItem.error || "目前暫無最新地面天氣大圖。" }}
            </div>
          </div>

          <div v-else class="pressure-grid-section">
            <div class="pressure-grid-head">
              <strong>
                {{
                  isSnapshotMode
                    ? `一週氣壓預測圖（快照封存 ${pressureGridItems.length} 日）`
                    : "一週氣壓預測圖（第 0～7 天並排）"
                }}
              </strong>
              <span class="viewer-time">點擊任一張小圖可放大檢視</span>
            </div>
            <div class="pressure-grid">
              <div
                v-for="item in pressureGridItems"
                :key="item.key"
                class="pressure-card"
                @click="openLightbox(item)"
              >
                <div class="pressure-card-head">
                  <strong>{{ item.short_title }}</strong>
                  <span class="pressure-card-sub">{{ item.title.split("·")[0]?.trim() }}</span>
                </div>
                <div class="pressure-card-img-wrap">
                  <img
                    v-if="getItemImageSrc(item) && imgErrorMap[item.key] !== 'failed'"
                    :src="getItemImageSrc(item)"
                    :alt="item.title"
                    class="pressure-card-img"
                    loading="lazy"
                    @error="handleMapImageError(item)"
                  />
                  <div v-else class="pressure-card-empty">暫無圖資</div>
                </div>
              </div>
            </div>
          </div>
        </div>

        <div v-else-if="activeMapItem" class="viewer-stage">
          <div v-if="currentCategoryItems.length > 1" class="viewer-meta-row">
            <strong>{{ activeMapItem.title }}</strong>
            <span v-if="activeMapItem.issued_at" class="viewer-time">
              時間：{{ formatObsTime(activeMapItem.issued_at) }}
            </span>
          </div>

          <div :class="activeCategory === 'wave' ? 'wave-stage-grid' : ''">
            <div
              v-if="activeImageSrc && imgErrorMap[activeMapItem.key] !== 'failed'"
              class="viewer-img-wrap"
              @click="openLightbox(activeMapItem)"
            >
              <img
                :key="activeImageSrc"
                :src="activeImageSrc"
                :alt="activeMapItem.title"
                class="viewer-img"
                loading="lazy"
                @error="handleMapImageError(activeMapItem)"
              />
              <span class="zoom-hint">點擊圖片放大檢視</span>
            </div>

            <div v-else class="viewer-state">
              {{ activeMapItem.error || "目前暫無此圖資（例如目前無颱風發布或該時段尚在產圖中）。" }}
            </div>

            <!-- 波浪預報專屬：右側顏色與符號判讀備註 -->
            <aside v-if="activeCategory === 'wave'" class="wave-legend-card">
              <div class="wl-title">浪高顏色與海況判讀</div>
              <p class="wl-intro">
                底色與紫線數字代表<strong>有效波高（公尺）</strong>，顏色越暖／越偏紫紅代表風浪越大：
              </p>
              <ul class="wl-list">
                <li v-for="item in WAVE_LEGEND" :key="item.label" class="wl-item">
                  <span class="wl-swatch" :style="{ backgroundColor: item.color }"></span>
                  <div class="wl-text">
                    <strong>{{ item.label }}</strong>
                    <span>{{ item.desc }}</span>
                  </div>
                </li>
              </ul>
              <div class="wl-notes">
                <div><strong>黑色箭頭：</strong>波浪前進方向（反映海面風向與季風強度）。</div>
                <div><strong>左上時間：</strong>UTC + 8 小時為台灣時間；<code>24H</code> 表示未來 24 小時預報。</div>
              </div>
            </aside>
          </div>
        </div>

        <div v-else class="viewer-state">
          目前無可顯示的圖資。
        </div>
        </template>
      </div>
    </section>

    <!-- =================================================== -->
    <!-- 分頁一／二共用定點查詢區（定點天氣查詢／定點水文查詢） -->
    <!-- =================================================== -->
    <section v-show="isPointTab" class="point-panel">
      <!-- 四合一搜尋列（僅即時模式顯示；快照模式鎖定為該快照點位） -->
      <div v-if="!isSnapshotMode" class="search-card">
        <div ref="searchBoxRef" class="search-input-wrap">
          <form class="search-form" @submit.prevent="handleSearchSubmit">
            <input
              v-model="searchInput"
              type="text"
              class="search-input"
              placeholder="輸入座標（23.47, 120.95 / 度分秒 / TWD97）或地名（如：梅花溪、排雲山莊）"
              @input="handleSearchInput"
              @focus="searchOpen = mergedSuggestions.length > 0"
            />
            <button type="submit" class="btn btn-primary" :disabled="pointLoading">
              查詢
            </button>
            <button
              type="button"
              class="btn btn-outline"
              :disabled="gpsLoading"
              @click="locateMe"
            >
              {{ gpsLoading ? "定位中..." : "GPS 定位" }}
            </button>
          </form>

          <!-- 地名即時建議下拉 -->
          <div v-if="searchOpen && (mergedSuggestions.length > 0 || remoteSearching)" class="suggest-dropdown">
            <button
              v-for="(item, idx) in mergedSuggestions"
              :key="`${item.name}-${idx}`"
              type="button"
              class="suggest-item"
              @click="pickSuggestion(item)"
            >
              <div class="suggest-main">
                <span class="suggest-name">{{ item.name }}</span>
                <span class="suggest-sub">{{ item.subtitle }}</span>
              </div>
              <span class="suggest-tag">{{ item.source }}</span>
            </button>
            <div v-if="remoteSearching" class="suggest-loading">
              正在搜尋更多台灣地名...
            </div>
          </div>
        </div>

        <div class="quick-picks-row">
          <template v-if="recentQueries.length > 0">
            <span class="quick-label">最近查詢：</span>
            <span
              v-for="rq in recentQueries"
              :key="rq.id"
              class="history-chip-wrap"
            >
              <button
                type="button"
                class="quick-chip quick-chip-history"
                :title="`${rq.lat.toFixed(4)}, ${rq.lon.toFixed(4)}`"
                @click="pickSuggestion({ name: rq.label, lat: rq.lat, lon: rq.lon, source: '最近查詢' })"
              >
                {{ rq.label }}
              </button>
              <button
                type="button"
                class="history-del-btn"
                title="移除此筆紀錄"
                aria-label="移除此筆紀錄"
                @click.stop="removeWeatherHistory(rq)"
              >
                ×
              </button>
            </span>
          </template>
          <template v-else>
            <span class="quick-label">快速試查：</span>
            <button
              v-for="qp in QUICK_PICKS"
              :key="qp.name"
              type="button"
              class="quick-chip"
              @click="pickSuggestion({ ...qp, source: '常用地點' })"
            >
              {{ qp.name }}
            </button>
          </template>
        </div>
        <p v-if="searchError" class="inline-err">{{ searchError }}</p>
      </div>

      <!-- 桌機左右分欄／手機上下堆疊 -->
      <div class="point-split">
        <!-- 左／上：互動魯地圖 -->
        <div class="map-panel-card">
          <div class="map-panel-bar">
            <div class="map-coord-info">
              <template v-if="selectedPoint">
                <strong>{{ selectedPoint.label }}</strong>
                <span class="coord-mono">
                  {{ selectedPoint.lat.toFixed(4) }}, {{ selectedPoint.lon.toFixed(4) }}
                  <template v-if="effectiveElevationM !== null && effectiveElevationM !== undefined">
                    · 海拔 {{ effectiveElevationM }} m
                  </template>
                  <template v-if="selectedTwd97">
                    · TWD97 ({{ selectedTwd97.x }}, {{ selectedTwd97.y }})
                  </template>
                </span>
              </template>
              <span v-else class="coord-placeholder">
                {{
                  isHydrologyView
                    ? "直接點擊地圖任意位置，即可查詢測站雨量、水位與集水區面積"
                    : "直接點擊地圖任意位置，即可查詢即時觀測站、7 天天氣預報與高空雲霧風速"
                }}
              </span>
            </div>
            <div class="map-bar-btns">
              <button
                v-if="isHydrologyView && selectedPoint && pointData"
                type="button"
                class="btn btn-sm btn-outline"
                title="縮放地圖同時檢視查詢點與所有鄰近測站"
                @click="fitAllStationsOnMap"
              >
                總覽全部測站
              </button>
              <button
                v-if="selectedPoint"
                type="button"
                class="btn btn-sm btn-outline"
                @click="focusTargetPoint"
              >
                回查詢點
              </button>
            </div>
          </div>

          <div ref="mapContainerRef" class="leaflet-box"></div>

          <div v-if="isHydrologyView" class="map-legend-bar">
            <span><i class="lg-dot lg-weather"></i> 氣 氣象站</span>
            <span><i class="lg-dot lg-rain"></i> 雨 純雨量站</span>
            <span><i class="lg-dot lg-wra"></i> 水 水利署水位站</span>
            <span class="lg-divider">水系(km²)：</span>
            <span><i class="lg-dot lg-s1"></i> &lt;2</span>
            <span><i class="lg-dot lg-s2"></i> 2–15</span>
            <span><i class="lg-dot lg-s3"></i> 15–100</span>
            <span><i class="lg-dot lg-s4"></i> 100+</span>
          </div>
        </div>

        <!-- 右／下：完整定點報告 -->
        <div class="report-panel">
          <div v-if="!selectedPoint" class="report-empty">
            <div class="empty-title">尚未選擇查詢點位</div>
            <p>
              可在上方輸入經緯度／度分秒／TWD97 座標、搜尋百岳與溪谷名稱、點選「GPS 定位」，或直接點擊左側魯地圖任一處。
            </p>
          </div>

          <template v-else>
            <p v-if="pointError" class="error-banner">{{ pointError }}</p>

            <!-- 頂部精簡「即時觀測站」實況卡（於天氣預報／雲霧與風常駐，一查點位先看當下幾度與是否下雨） -->
            <div v-if="weatherReportTab !== 'hydrology'" class="live-obs-card">
              <div class="live-obs-head">
                <div class="live-obs-title-wrap">
                  <span class="live-obs-pill">即時觀測站</span>
                  <template v-if="nearestLiveStation">
                    <button
                      type="button"
                      class="live-obs-name-btn"
                      title="於地圖上定位此觀測站"
                      @click="focusStationOnMap(nearestLiveStation)"
                    >
                      {{ nearestLiveStation.name }}
                    </button>
                    <span class="live-obs-loc">
                      距 {{ nearestLiveStation.distance_km }} km · 海拔 {{ formatNum(nearestLiveStation.altitude_m, "m") }}
                    </span>
                  </template>
                </div>
                <div class="live-obs-actions">
                  <span v-if="nearestLiveStation?.obs_time" class="live-obs-time">
                    {{ formatObsTime(nearestLiveStation.obs_time) }}
                  </span>
                  <button
                    v-if="(pointData?.weather_stations?.length || 0) > 1"
                    type="button"
                    class="live-obs-toggle-btn"
                    @click="liveStationsExpanded = !liveStationsExpanded"
                  >
                    {{ liveStationsExpanded ? "收合" : `展開 ${pointData.weather_stations.length} 站` }}
                  </button>
                </div>
              </div>

              <div v-if="pointLoading && !pointData" class="live-obs-empty">
                載入鄰近即時觀測站中...
              </div>
              <div v-else-if="!cwaConfigured" class="live-obs-empty">
                設定 <code>CWA_API_KEY</code> 後即顯示鄰近即時觀測站當下氣溫與降雨實況。
              </div>
              <div v-else-if="!nearestLiveStation" class="live-obs-empty">
                查無鄰近氣象觀測站資料。
              </div>
              <template v-else>
                <div class="live-obs-metrics">
                  <div class="live-obs-metric">
                    <span class="live-obs-label">當下實測氣溫</span>
                    <strong
                      :class="[
                        'live-obs-val',
                        nearestLiveStation.temp !== null && nearestLiveStation.temp <= 3 ? 'val-cold' : ''
                      ]"
                    >
                      {{ formatNum(nearestLiveStation.temp, "°C") }}
                    </strong>
                    <span class="live-obs-sub">
                      <template v-if="nearestStationEstTemp">
                        點位推估約 {{ nearestStationEstTemp.est }}°C
                      </template>
                      <template v-else>
                        今日 {{ formatNum(nearestLiveStation.temp_low, "°") }}～{{ formatNum(nearestLiveStation.temp_high, "°") }}
                      </template>
                    </span>
                  </div>
                  <div class="live-obs-metric">
                    <span class="live-obs-label">現場天氣／降雨</span>
                    <strong
                      :class="[
                        'live-obs-val',
                        getStationLiveBadge(nearestLiveStation).tone === 'snow'
                          ? 'val-ice'
                          : getStationLiveBadge(nearestLiveStation).tone === 'rain'
                            ? 'val-rain'
                            : ''
                      ]"
                    >
                      {{ getStationLiveBadge(nearestLiveStation).text }}
                    </strong>
                    <span class="live-obs-sub">
                      近 1h：{{ formatNum(getStationRain1hVal(nearestLiveStation), " mm") }}
                    </span>
                  </div>
                  <div class="live-obs-metric">
                    <span class="live-obs-label">濕度／風速</span>
                    <strong class="live-obs-val">
                      {{ formatNum(nearestLiveStation.humidity, "%") }}
                    </strong>
                    <span class="live-obs-sub">
                      風速 {{ formatNum(nearestLiveStation.wind_speed, " m/s") }}
                    </span>
                  </div>
                </div>

                <!-- 展開其餘鄰近觀測站（第 2～3 站） -->
                <div v-if="liveStationsExpanded && pointData.weather_stations.length > 1" class="live-obs-more">
                  <div
                    v-for="(st, idx) in pointData.weather_stations.slice(1)"
                    :key="st.name"
                    class="live-obs-more-row"
                    @click="focusStationOnMap(st)"
                  >
                    <div class="live-obs-more-left">
                      <span class="rank-num">氣{{ idx + 2 }}</span>
                      <strong>{{ st.name }}</strong>
                      <span class="live-obs-more-sub">
                        {{ st.distance_km }}km · {{ formatNum(st.altitude_m, "m") }}
                      </span>
                    </div>
                    <div class="live-obs-more-right">
                      <strong :class="st.temp !== null && st.temp <= 3 ? 'val-cold' : ''">
                        {{ formatNum(st.temp, "°C") }}
                      </strong>
                      <span class="live-obs-more-wx">{{ getStationLiveBadge(st).text }}</span>
                      <span class="live-obs-more-rain">
                        1h {{ formatNum(getStationRain1hVal(st), "mm") }}
                      </span>
                    </div>
                  </div>
                </div>
              </template>
            </div>

            <!-- 定點查詢三大子分頁：天氣預報／雲霧與風／水文與集水區 -->
            <div class="report-tab-bar" role="tablist" aria-label="定點資訊分類">
              <button
                type="button"
                role="tab"
                :aria-selected="weatherReportTab === 'forecast'"
                :class="['report-tab-btn', { active: weatherReportTab === 'forecast' }]"
                @click="weatherReportTab = 'forecast'"
              >
                天氣預報
              </button>
              <button
                type="button"
                role="tab"
                :aria-selected="weatherReportTab === 'cloud'"
                :class="['report-tab-btn', { active: weatherReportTab === 'cloud' }]"
                @click="weatherReportTab = 'cloud'"
              >
                雲霧與風
              </button>
              <button
                type="button"
                role="tab"
                :aria-selected="weatherReportTab === 'hydrology'"
                :class="['report-tab-btn', { active: weatherReportTab === 'hydrology' }]"
                @click="weatherReportTab = 'hydrology'"
              >
                水文／集水區
              </button>
            </div>

            <!-- 子分頁 3：水文／集水區（風險燈號＋集水區＋氣象／純雨量站完整累積雨量＋水利署水位站） -->
            <template v-if="weatherReportTab === 'hydrology'">
            <!-- 1. 溪降／溯溪雨量風險燈號卡 -->
            <div
              v-if="pointData?.risk && cwaConfigured"
              :class="['report-card risk-card', `risk-${pointData.risk.level}`]"
            >
              <div class="risk-head">
                <span class="risk-badge">{{ pointData.risk.label }}</span>
                <span v-if="pointData.location_hint?.county" class="loc-pill">
                  {{ pointData.location_hint.county }}{{ pointData.location_hint.town }}
                </span>
              </div>
              <p class="risk-summary">{{ pointData.risk.summary }}</p>
              <div class="risk-metrics">
                <span>近 1h 最高 <strong>{{ pointData.risk.max_1h }} mm</strong></span>
                <span>近 24h 最高 <strong>{{ pointData.risk.max_24h }} mm</strong></span>
                <span>近 3日 最高 <strong>{{ pointData.risk.max_3d }} mm</strong></span>
              </div>
            </div>

            <!-- 2. 集水區觀察員分析卡（wiwari/accTW） -->
            <div class="report-card">
              <div class="card-head-row">
                <h2 class="card-title">集水區觀察員分析</h2>
                <a
                  v-if="!isSnapshotMode"
                  :href="catchmentData?.sourceUrl || buildAccTwDeepLink(selectedPoint.lat, selectedPoint.lon)"
                  target="_blank"
                  rel="noopener noreferrer"
                  class="ext-link-btn"
                >
                  帶座標開啟原站 ↗
                </a>
              </div>

              <div v-if="catchmentLoading" class="card-muted">
                正在讀取 20m DTM 集水區圖磚...
              </div>
              <template v-else-if="catchmentData?.ok">
                <div class="catchment-stats">
                  <div class="cstat-box">
                    <span class="cstat-label">鄰近溪道集水面積</span>
                    <strong class="cstat-val">
                      {{ catchmentData.effectiveKm2 }} <small>km²</small>
                    </strong>
                  </div>
                  <div class="cstat-box">
                    <span class="cstat-label">20m DTM 海拔</span>
                    <strong class="cstat-val">
                      {{ catchmentData.elevationM !== null ? `${catchmentData.elevationM}` : "—" }}
                      <small v-if="catchmentData.elevationM !== null">m</small>
                    </strong>
                  </div>
                  <div class="cstat-box">
                    <span class="cstat-label">點位原始值</span>
                    <strong class="cstat-val">
                      {{ catchmentData.pointKm2 }} <small>km²</small>
                    </strong>
                  </div>
                </div>
                <div class="scale-row">
                  <span :class="['scale-chip', `scale-${catchmentData.scaleTone}`]">
                    {{ catchmentData.scaleLabel }}
                  </span>
                  <span v-if="catchmentData.funnelRadiusM > 0" class="scale-sub">
                    等效集水圓半徑約 {{ (catchmentData.funnelRadiusM / 1000).toFixed(2) }} km（已繪於地圖）
                  </span>
                </div>
                <p class="card-hint">{{ catchmentData.scaleHint }}</p>
                <p class="credit-line">
                  資料來源：開源專案「集水區觀察員」（wiwari/accTW，內政部 20m DTM）。
                </p>
              </template>
              <div v-else class="card-muted">
                {{ catchmentData?.unavailableReason || "尚無集水區圖磚資料，請點擊右上按鈕前往原站檢視。" }}
              </div>
            </div>

            <!-- 3. 最近 3 個氣象觀測站（合併顯示不重複之深山純雨量站，點擊可於地圖定位） -->
            <div class="report-card">
              <div class="card-head-row">
                <h2 class="card-title">最近 3 個氣象觀測站</h2>
                <span class="card-tag">點擊測站可於地圖定位</span>
              </div>

              <div v-if="pointLoading && !pointData" class="card-muted">
                載入氣象觀測站中...
              </div>
              <div v-else-if="!cwaConfigured" class="card-muted">
                設定 <code>CWA_API_KEY</code> 後即顯示最近 3 個氣象站即時溫濕風雨資料。
              </div>
              <div v-else-if="!pointData?.weather_stations?.length" class="card-muted">
                查無鄰近氣象站資料。
              </div>
              <div v-else class="station-list">
                <div
                  v-for="(st, idx) in pointData.weather_stations"
                  :key="st.name"
                  class="station-item station-clickable"
                  @click="focusStationOnMap(st)"
                >
                  <div class="station-top">
                    <div class="station-name-row">
                      <span class="rank-num">氣{{ idx + 1 }}</span>
                      <strong>{{ st.name }}</strong>
                      <span class="station-loc">
                        {{ st.county }} · 距 {{ st.distance_km }} km
                      </span>
                    </div>
                    <span class="station-time">{{ formatObsTime(st.obs_time) }}</span>
                  </div>

                  <div class="station-meta">
                    <span>海拔 {{ formatNum(st.altitude_m, " m") }}</span>
                    <span>天氣 {{ st.weather }}</span>
                    <span>溫度 <strong>{{ formatNum(st.temp, "°C") }}</strong>（{{ formatNum(st.temp_low, "°") }}～{{ formatNum(st.temp_high, "°") }}）</span>
                    <span>濕度 {{ formatNum(st.humidity, "%") }}</span>
                    <span>風速 {{ formatNum(st.wind_speed, " m/s") }}</span>
                  </div>

                  <div class="station-rain-grid">
                    <div class="rain-cell">
                      <span>近 1h / 當日</span>
                      <strong>{{ st.rain_1h !== null && st.rain_1h !== undefined ? formatNum(st.rain_1h, " mm") : formatNum(st.rain_now, " mm") }}</strong>
                    </div>
                    <div class="rain-cell">
                      <span>近 24h</span>
                      <strong>{{ formatNum(st.rain_24h, " mm") }}</strong>
                    </div>
                    <div class="rain-cell">
                      <span>近 2 日</span>
                      <strong>{{ formatNum(st.rain_2d, " mm") }}</strong>
                    </div>
                    <div class="rain-cell">
                      <span>近 3 日</span>
                      <strong>{{ formatNum(st.rain_3d, " mm") }}</strong>
                    </div>
                  </div>
                </div>
              </div>

              <!-- 僅補充「不重複且更近山谷」的純雨量站（避免與上方氣象站重複羅列） -->
              <div v-if="extraRainStations.length" class="extra-rain-box">
                <div class="extra-rain-head">
                  <strong>鄰近純雨量站補充（不含上方重複站）</strong>
                  <span>僅測雨量，常設於更近山谷處</span>
                </div>
                <div class="mini-table-wrap">
                  <table class="mini-table">
                    <thead>
                      <tr>
                        <th>雨量站（點擊定位）</th>
                        <th>1h</th>
                        <th>3h</th>
                        <th>24h</th>
                        <th>2日</th>
                        <th>3日</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr
                        v-for="(rs, rIdx) in extraRainStations"
                        :key="rs.name"
                        class="row-clickable"
                        @click="focusStationOnMap(rs)"
                      >
                        <td>
                          <span class="rank-mini-rain">雨{{ rIdx + 1 }}</span>
                          <strong>{{ rs.name }}</strong>
                          <span class="tbl-sub">{{ rs.distance_km }} km</span>
                        </td>
                        <td>{{ formatNum(rs.rain_1h) }}</td>
                        <td>{{ formatNum(rs.rain_3h) }}</td>
                        <td><strong>{{ formatNum(rs.rain_24h) }}</strong></td>
                        <td>{{ formatNum(rs.rain_2d) }}</td>
                        <td>{{ formatNum(rs.rain_3d) }}</td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </div>
            </div>

            <!-- 4. 最近 3 個經濟部水利署即時水位站（點擊可於地圖定位） -->
            <div class="report-card">
              <div class="card-head-row">
                <h2 class="card-title">最近 3 個水利署即時水位站</h2>
                <span class="card-tag">點擊可於地圖定位</span>
              </div>

              <div v-if="pointLoading && !pointData" class="card-muted">
                載入即時水位站中...
              </div>
              <div v-else-if="!pointData?.water_levels?.length" class="card-muted">
                查無鄰近河川水位站資料。
              </div>
              <div v-else class="wra-list">
                <div
                  v-for="(wl, wIdx) in pointData.water_levels"
                  :key="wl.station_id"
                  class="wra-item station-clickable"
                  @click="focusStationOnMap(wl)"
                >
                  <div class="wra-left">
                    <div class="wra-name">
                      <span class="rank-num rank-wra">水{{ wIdx + 1 }}</span>
                      <strong>{{ wl.name }}</strong>
                      <span v-if="wl.river" class="river-tag">{{ wl.river }}</span>
                    </div>
                    <div class="wra-sub">
                      距 {{ wl.distance_km }} km
                      <template v-if="wl.obs_time">
                        · 更新 {{ formatObsTime(wl.obs_time) }}
                      </template>
                    </div>
                  </div>
                  <div class="wra-level">
                    <template v-if="wl.water_level_m !== null">
                      <strong>{{ wl.water_level_m }}</strong>
                      <span>m</span>
                    </template>
                    <span v-else class="wra-na">無即時值</span>
                  </div>
                </div>
              </div>
            </div>
            </template>

            <!-- 子分頁 1：天氣預報（固定 7 天：前 3 天逐 3h ＋ 第 4～7 天早晚） -->
            <div v-else-if="weatherReportTab === 'forecast'" class="report-card">
              <div class="card-head-row">
                <div>
                  <h2 class="card-title">
                    天氣預報（未來 7 天）
                    <span v-if="activeForecast?.town" class="forecast-loc">
                      （基準：{{ activeForecast.county }}{{ activeForecast.town }}）
                    </span>
                  </h2>
                </div>
                <div v-if="!isSnapshotMode" class="cloud-head-actions">
                  <a
                    :href="buildWindyDeepLink(selectedPoint.lat, selectedPoint.lon)"
                    target="_blank"
                    rel="noopener noreferrer"
                    class="ext-link-btn"
                  >
                    開 Windy ↗
                  </a>
                </div>
              </div>

              <!-- 數值模式切換列（控制表格中的預估降雨量 mm 來源，可開彈窗進行 4 模式 7 天逐 3 小時比對） -->
              <div class="om-model-bar">
                <span class="om-model-label">雨量 mm 模式：</span>
                <div class="om-model-pills">
                  <button
                    v-for="m in OPEN_METEO_MODEL_OPTIONS"
                    :key="`fc-${m.key}`"
                    type="button"
                    :class="['om-pill', { active: selectedOmModel === m.key }]"
                    :disabled="(omModelsLoading && selectedOmModel === m.key) || (isSnapshotMode && !isModelAvailableInSnapshot(m.key))"
                    :title="isSnapshotMode && !isModelAvailableInSnapshot(m.key) ? '此快照未封存此模式資料' : ''"
                    @click="selectOpenMeteoModel(m.key)"
                  >
                    {{ m.short }}
                  </button>
                </div>
                <button
                  type="button"
                  class="om-compare-btn"
                  :disabled="isSnapshotMode && !snapshotHasCompareModels"
                  :title="isSnapshotMode && !snapshotHasCompareModels ? '此快照未封存 4 模型比對資料' : ''"
                  @click="openModelCompareModal('rain')"
                >
                  4模型比對
                </button>
                <span v-if="omModelsLoading" class="om-loading-tag">讀取模式中...</span>
              </div>

              <!-- 專家 4 格快覽摘要（含海拔溫差校正 + 高空雪線／降雪推估 + 日出日落天黑） -->
              <div v-if="expertBrief || sunTimes" class="brief-grid">
                <div v-if="expertBrief?.hasTemp" class="brief-box">
                  <span class="brief-label">
                    {{ elevationTempAdjust.applied ? "點位推估氣溫（72h）" : "鄉鎮預報氣溫（72h）" }}
                  </span>
                  <strong
                    :class="[
                      'brief-val',
                      expertBrief.minAdj <= 3 || (expertBrief.minUpperVal !== null && expertBrief.minUpperVal <= 1)
                        ? 'val-cold'
                        : ''
                    ]"
                  >
                    {{ expertBrief.minAdj }}～{{ expertBrief.maxAdj }}°C
                  </strong>
                  <span class="brief-sub">
                    <template
                      v-if="
                        effectiveElevationM !== null &&
                          effectiveElevationM >= 1800 &&
                          expertBrief.minUpperVal !== null &&
                          expertBrief.minUpperVal <= expertBrief.minAdj - 2
                      "
                    >
                      高空推估低溫約 <strong>{{ expertBrief.minUpperVal }}°C</strong>
                      <template v-if="expertBrief.minFreezeVal !== null">
                        · 0°C 線最低 {{ expertBrief.minFreezeVal.toLocaleString() }}m
                      </template>
                    </template>
                    <template v-else-if="elevationTempAdjust.applied">
                      鄉鎮 {{ expertBrief.minRaw }}～{{ expertBrief.maxRaw }}°C（海拔差 {{ elevationTempAdjust.deltaM > 0 ? `+${elevationTempAdjust.deltaM}` : elevationTempAdjust.deltaM }}m，{{ elevationTempAdjust.offsetC > 0 ? `+${elevationTempAdjust.offsetC}` : elevationTempAdjust.offsetC }}°C）
                    </template>
                    <template v-else>與鄉鎮代表點海拔接近</template>
                  </span>
                </div>

                <div v-if="expertBrief" class="brief-box">
                  <span class="brief-label">未來 72h 降雨機率／累積雨雪</span>
                  <strong
                    :class="[
                      'brief-val',
                      expertBrief.hasSnowSignal
                        ? 'val-ice'
                        : (expertBrief.maxPop ?? 0) >= 50 || (expertBrief.totalPrecip72h ?? 0) >= 15
                          ? 'val-rain'
                          : ''
                    ]"
                  >
                    {{ expertBrief.maxPop !== null ? `${expertBrief.maxPop}%` : "—" }}
                    <span v-if="expertBrief.totalPrecip72h !== null" class="brief-mm-inline">
                      · {{ expertBrief.totalPrecip72h }} mm
                    </span>
                    <span v-if="expertBrief.totalSnow72h" class="brief-snow-inline">
                      · ❄️ ~{{ expertBrief.totalSnow72h }} cm
                    </span>
                  </strong>
                  <span class="brief-sub">
                    {{ expertBrief.maxPopTime ? `高峰：${expertBrief.maxPopTime}` : "尚無降雨機率資料" }}
                  </span>
                </div>

                <div v-if="expertBrief" class="brief-box">
                  <span class="brief-label">最大風力與風向</span>
                  <strong :class="['brief-val', (expertBrief.maxBf ?? 0) >= 5 ? 'val-wind' : '']">
                    <template v-if="expertBrief.maxBf !== null">
                      {{ expertBrief.maxBf }} 級
                    </template>
                    <template v-else-if="expertBrief.maxWindMs !== null">
                      {{ expertBrief.maxWindMs }} m/s
                    </template>
                    <template v-else>—</template>
                  </strong>
                  <span class="brief-sub">
                    {{ expertBrief.maxWindDir || "風向不定" }}
                    <template v-if="expertBrief.maxWindMs !== null">
                      · 約 {{ expertBrief.maxWindMs }} m/s
                    </template>
                  </span>
                </div>

                <div v-if="sunTimes" class="brief-box">
                  <span class="brief-label">{{ isSnapshotMode ? "當日日出／日落" : "今日日出／日落" }}</span>
                  <strong class="brief-val">
                    {{ sunTimes.sunrise }} – {{ sunTimes.sunset }}
                  </strong>
                  <span class="brief-sub">
                    天亮 {{ sunTimes.dawn }} · 天黑 {{ sunTimes.dusk }}
                  </span>
                </div>
              </div>

              <!-- 自動實戰重點提醒 -->
              <ul v-if="expertBrief?.tips?.length" class="expert-tips">
                <li
                  v-for="(tip, idx) in expertBrief.tips"
                  :key="idx"
                  :class="['expert-tip', `tip-${tip.tone}`]"
                >
                  {{ tip.text }}
                </li>
              </ul>

              <div v-if="pointLoading && !pointData" class="card-muted">
                載入鄉鎮預報中...
              </div>
              <div v-else-if="!cwaConfigured" class="card-muted">
                設定 <code>CWA_API_KEY</code> 後即顯示該點位未來 3 天與一週預報。
              </div>

              <!-- 完整 7 天預報：前 3 天逐 3 小時 ＋ 第 4～7 天白天／晚上 -->
              <template v-else>
                <div v-if="!grouped3dForecast.length && !grouped7dForecast.length" class="card-muted">
                  目前查無此區域 7 天預報資料。
                </div>

                <div v-if="grouped3dForecast.length" class="fc-day-list">
                  <div
                    v-for="day in grouped3dForecast"
                    :key="day.dateKey"
                    class="fc-day-block"
                  >
                    <div class="fc-day-title">{{ day.label }}</div>
                    <div class="fc-rows">
                      <div
                        v-for="(sl, idx) in day.slots"
                        :key="idx"
                        :class="['fc-row', sl.snowStatus === 'snow' ? 'fc-row-snow' : '']"
                      >
                        <span class="fcr-time">{{ sl.timeRange }}</span>
                        <span class="fcr-wx">
                          {{ sl.weather || "—" }}
                          <em v-if="sl.snowStatus === 'snow'" class="snow-chip">❄️ 降雪</em>
                          <em v-else-if="sl.snowStatus === 'sleet'" class="sleet-chip">🌨️ 雨夾雪</em>
                          <em v-else-if="sl.snowStatus === 'freeze'" class="freeze-chip">🧊 結冰</em>
                          <em v-if="sl.foggy" class="fog-chip">易霧</em>
                        </span>
                        <span
                          :class="[
                            'fcr-temp',
                            (sl.adjTemp !== null && sl.adjTemp <= 3) ||
                            (sl.upperTemp !== null && sl.upperTemp <= 1)
                              ? 'val-cold'
                              : ''
                          ]"
                        >
                          <template v-if="sl.adjTemp !== null">
                            <span class="fcr-temp-main">
                              {{ sl.adjTemp }}°<small v-if="elevationTempAdjust.applied" class="raw-t">({{ sl.temp }}°)</small>
                            </span>
                            <small
                              v-if="
                                effectiveElevationM !== null &&
                                  effectiveElevationM >= 1800 &&
                                  sl.upperTemp !== null &&
                                  sl.upperTemp <= sl.adjTemp - 2
                              "
                              class="upper-t-chip"
                              :title="`高空溫度層內插此海拔氣溫約 ${sl.upperTemp}°C`"
                            >
                              高空{{ Math.round(sl.upperTemp) }}°
                            </small>
                          </template>
                          <template v-else>—</template>
                        </span>
                        <span class="fcr-pop-wrap">
                          <span class="fcr-pop-top">
                            <span :class="['fcr-pop', (sl.popNum ?? 0) >= 50 ? 'pop-high' : '']">
                              {{ sl.popNum !== null ? `${sl.popNum}%` : "—" }}
                            </span>
                            <span
                              v-if="sl.precipMm !== null"
                              :class="[
                                'fcr-mm',
                                sl.precipMm >= 10
                                  ? 'mm-heavy'
                                  : sl.precipMm >= 2
                                    ? 'mm-mod'
                                    : sl.precipMm > 0
                                      ? 'mm-light'
                                      : ''
                              ]"
                            >
                              {{ sl.precipMm.toFixed(1) }}mm
                            </span>
                            <span v-if="sl.snowCm !== null && sl.snowCm > 0" class="fcr-snow">
                              ❄️{{ sl.snowEstimated ? "~" : "" }}{{ sl.snowCm.toFixed(1) }}cm
                            </span>
                          </span>
                          <span v-if="sl.popNum !== null" class="pop-bar-track">
                            <span
                              class="pop-bar-fill"
                              :class="{
                                high: sl.popNum >= 50 || (sl.precipMm ?? 0) >= 5,
                                snow: sl.snowStatus === 'snow'
                              }"
                              :style="{ width: `${Math.min(100, Math.max(0, sl.popNum))}%` }"
                            ></span>
                          </span>
                        </span>
                        <span :class="['fcr-wind', sl.highWind ? 'val-wind' : '']">
                          {{ sl.windLabel }}
                        </span>
                      </div>
                    </div>
                  </div>
                </div>

                <!-- 接續第 4～7 天：中央氣象署白天／晚上預報 -->
                <div v-if="remaining7dForecast.length" class="fc-week-list">
                  <div
                    v-for="day in remaining7dForecast"
                    :key="day.dateKey"
                    class="fc-week-row"
                  >
                    <div class="fcw-date">{{ day.label }}</div>
                    <div class="fcw-periods">
                      <div v-if="day.day" class="fcw-cell">
                        <span class="fcw-tag">白天</span>
                        <span class="fcw-wx">
                          {{ day.day.weather || "—" }}
                          <em v-if="day.day.snowStatus === 'snow'" class="snow-chip">❄️ 降雪</em>
                          <em v-else-if="day.day.snowStatus === 'sleet'" class="sleet-chip">🌨️ 雨夾雪</em>
                          <em v-else-if="day.day.snowStatus === 'freeze'" class="freeze-chip">🧊 結冰</em>
                        </span>
                        <span class="fcw-meta">
                          <strong>
                            {{ day.day.adjMin !== null && day.day.adjMax !== null ? `${day.day.adjMin}–${day.day.adjMax}°` : "—" }}
                          </strong>
                          <span
                            v-if="day.day.popNum !== null || day.day.precipMm !== null"
                            :class="[
                              'fc-pop',
                              (day.day.popNum ?? 0) >= 50 || (day.day.precipMm ?? 0) >= 10
                                ? 'pop-high'
                                : ''
                            ]"
                          >
                            <template v-if="day.day.popNum !== null">雨 {{ day.day.popNum }}%</template>
                            <template v-if="day.day.precipMm !== null">
                              {{ day.day.popNum !== null ? " · " : "" }}{{ day.day.precipMm.toFixed(1) }}mm
                            </template>
                            <template v-if="day.day.snowCm !== null && day.day.snowCm > 0">
                              · <span class="fcr-snow">❄️{{ day.day.snowEstimated ? "~" : "" }}{{ day.day.snowCm.toFixed(1) }}cm</span>
                            </template>
                          </span>
                        </span>
                      </div>
                      <div v-if="day.night" class="fcw-cell">
                        <span class="fcw-tag night">晚上</span>
                        <span class="fcw-wx">
                          {{ day.night.weather || "—" }}
                          <em v-if="day.night.snowStatus === 'snow'" class="snow-chip">❄️ 降雪</em>
                          <em v-else-if="day.night.snowStatus === 'sleet'" class="sleet-chip">🌨️ 雨夾雪</em>
                          <em v-else-if="day.night.snowStatus === 'freeze'" class="freeze-chip">🧊 結冰</em>
                        </span>
                        <span class="fcw-meta">
                          <strong>
                            {{ day.night.adjMin !== null && day.night.adjMax !== null ? `${day.night.adjMin}–${day.night.adjMax}°` : "—" }}
                          </strong>
                          <span
                            v-if="day.night.popNum !== null || day.night.precipMm !== null"
                            :class="[
                              'fc-pop',
                              (day.night.popNum ?? 0) >= 50 || (day.night.precipMm ?? 0) >= 10
                                ? 'pop-high'
                                : ''
                            ]"
                          >
                            <template v-if="day.night.popNum !== null">雨 {{ day.night.popNum }}%</template>
                            <template v-if="day.night.precipMm !== null">
                              {{ day.night.popNum !== null ? " · " : "" }}{{ day.night.precipMm.toFixed(1) }}mm
                            </template>
                            <template v-if="day.night.snowCm !== null && day.night.snowCm > 0">
                              · <span class="fcr-snow">❄️{{ day.night.snowEstimated ? "~" : "" }}{{ day.night.snowCm.toFixed(1) }}cm</span>
                            </template>
                          </span>
                        </span>
                      </div>
                    </div>
                  </div>
                </div>
              </template>

              <p class="credit-line">
                資料來源：天氣現象／氣溫／降雨機率／風力取自<strong>中央氣象署鄉鎮天氣預報（F-D0047）</strong>；各時段定量降雨量（mm）、降雪量（cm）與 0°C 雪線取自 <strong>Open-Meteo（目前套用：{{ activeOmModelMeta.label }}）</strong>，並結合點位 20m DTM 海拔與高空溫度層自動偵測降雪／雨夾雪／結冰。
                <template v-if="elevationTempAdjust.applied">
                  氣溫校正依標準直減率（-6°C / 1,000m），以點位 20m DTM（{{ elevationTempAdjust.pointEle }}m）與鄉鎮代表點（{{ elevationTempAdjust.townEle }}m）推算；寒流過境時高空實測低溫將同步標示。
                </template>
              </p>
            </div>

            <!-- 分頁 3：0～4,000m 登山高度層雲霧、風速與 0°C 凍結線（固定完整 7 天逐 3h） -->
            <div v-else class="report-card">
              <div class="card-head-row">
                <div>
                  <h2 class="card-title">0～4,000m 登山高度層雲霧與風速（未來 7 天）</h2>
                </div>
                <div v-if="!isSnapshotMode" class="cloud-head-actions">
                  <a
                    :href="buildWindyDeepLink(selectedPoint.lat, selectedPoint.lon)"
                    target="_blank"
                    rel="noopener noreferrer"
                    class="ext-link-btn"
                  >
                    開 Windy ↗
                  </a>
                </div>
              </div>

              <!-- 數值模式切換與 7 天逐 3 小時比對列（Open-Meteo） -->
              <div class="om-model-bar">
                <span class="om-model-label">數值模式：</span>
                <div class="om-model-pills">
                  <button
                    v-for="m in OPEN_METEO_MODEL_OPTIONS"
                    :key="`cl-${m.key}`"
                    type="button"
                    :class="['om-pill', { active: selectedOmModel === m.key }]"
                    :disabled="isSnapshotMode && !isModelAvailableInSnapshot(m.key)"
                    :title="isSnapshotMode && !isModelAvailableInSnapshot(m.key) ? '此快照未封存此模式資料' : ''"
                    @click="selectOpenMeteoModel(m.key)"
                  >
                    {{ m.label }}
                  </button>
                </div>
                <button
                  type="button"
                  class="om-compare-btn"
                  :disabled="isSnapshotMode && !snapshotHasCompareModels"
                  :title="isSnapshotMode && !snapshotHasCompareModels ? '此快照未封存 4 模型比對資料' : ''"
                  @click="openModelCompareModal('all')"
                >
                  4模型比對
                </button>
                <span v-if="omModelsLoading" class="om-loading-tag">讀取模式中...</span>
              </div>

              <div v-if="(pointLoading || omModelsLoading) && !cloudAnalysis" class="card-muted">
                載入 0～4,000m 高空雲霧與風速資料中...
              </div>
              <div v-else-if="!cloudAnalysis" class="card-muted">
                暫時無法取得 Open-Meteo 高度層資料，可點擊右上按鈕直接開啟 Windy 檢視。
              </div>
              <template v-else>
                <div class="cloud-summary-grid">
                  <div class="cstat-box">
                    <span class="cstat-label">
                      所在高度層最大風（{{ cloudAnalysis.rangeTag }}）
                    </span>
                    <strong :class="['cstat-val', (cloudAnalysis.maxMatchedWindBf ?? 0) >= 5 ? 'val-wind' : '']">
                      {{ cloudAnalysis.maxMatchedWindMs !== null ? `${cloudAnalysis.maxMatchedWindMs}` : "—" }}
                      <small v-if="cloudAnalysis.maxMatchedWindMs !== null">m/s</small>
                    </strong>
                    <span class="cloud-sub">
                      {{ cloudAnalysis.matchedLevel.label }}
                      <template v-if="cloudAnalysis.maxMatchedWindBf !== null">
                        · {{ cloudAnalysis.maxMatchedWindBf }} 級風
                      </template>
                    </span>
                  </div>

                  <div class="cstat-box">
                    <span class="cstat-label">推估雲底高度（目前）</span>
                    <strong class="cstat-val">
                      {{ cloudAnalysis.currentBaseM !== null ? `${cloudAnalysis.currentBaseM}` : "—" }}
                      <small v-if="cloudAnalysis.currentBaseM !== null">m</small>
                    </strong>
                    <span v-if="cloudAnalysis.cloudBaseStatus" class="cloud-sub">
                      {{ cloudAnalysis.cloudBaseStatus }}
                    </span>
                  </div>

                  <div class="cstat-box">
                    <span class="cstat-label">
                      0°C 凍結線（{{ cloudAnalysis.rangeTag }}最低）
                    </span>
                    <strong :class="['cstat-val', cloudAnalysis.freezeRisk ? 'val-cold' : '']">
                      {{ cloudAnalysis.minFreezeM !== null ? `${cloudAnalysis.minFreezeM}` : "—" }}
                      <small v-if="cloudAnalysis.minFreezeM !== null">m</small>
                    </strong>
                    <span class="cloud-sub">
                      {{ cloudAnalysis.freezeRisk ? "接近點位，留意結冰／霜雪" : "高於點位，無結冰疑慮" }}
                    </span>
                  </div>
                </div>

                <div :class="['cloud-outlook', `outlook-${cloudAnalysis.outlookTone}`]">
                  {{ cloudAnalysis.outlookText }}
                </div>

                <!-- 0～4,200m 五個海拔層垂直剖面（可切換時段） -->
                <div class="alt-slice-head">
                  <span class="alt-slice-title">
                    垂直高度剖面（{{ cloudAnalysis.pickedSlot?.label }}）
                  </span>
                  <div class="alt-time-pills">
                    <button
                      v-for="tc in cloudAnalysis.timeChoices"
                      :key="tc.idx"
                      type="button"
                      :class="['alt-time-btn', { active: cloudAnalysis.safeIdx === tc.idx }]"
                      @click="cloudTimeIdx = tc.idx"
                    >
                      {{ tc.text }}
                    </button>
                  </div>
                </div>

                <div class="alt-profile-table">
                  <div
                    v-for="lv in cloudAnalysis.levelRows"
                    :key="lv.key"
                    :class="['alt-row', { 'alt-row-current': lv.isCurrentElev }]"
                  >
                    <div class="alt-elev">
                      <strong>{{ lv.label }}</strong>
                      <span v-if="lv.isCurrentElev" class="my-elev-tag">你的海拔</span>
                      <span v-else class="alt-sub">{{ lv.sub.split("·")[1]?.trim() }}</span>
                    </div>
                    <div class="alt-fog">
                      <div class="alt-fog-top">
                        <span :class="['fog-state', `fs-${lv.fogTone}`]">{{ lv.fogLabel }}</span>
                        <span class="alt-rh">{{ lv.rh !== null ? `${lv.rh}%` : "—" }}</span>
                      </div>
                      <div class="rh-track">
                        <span
                          :class="['rh-fill', `fs-bar-${lv.fogTone}`]"
                          :style="{ width: `${Math.min(100, Math.max(0, lv.rh ?? 0))}%` }"
                        ></span>
                      </div>
                    </div>
                    <div :class="['alt-wind', lv.highWind ? 'val-wind' : '']">
                      <strong>{{ lv.windMs !== null ? `${lv.windMs} m/s` : "—" }}</strong>
                      <span v-if="lv.bf !== null">{{ lv.bf }} 級</span>
                    </div>
                    <div :class="['alt-temp', lv.temp !== null && lv.temp <= 3 ? 'val-cold' : '']">
                      {{ lv.temp !== null ? `${lv.temp}°C` : "—" }}
                    </div>
                  </div>
                </div>

                <!-- 所在高度層未來 7 天逐 3h 雲霧＋風速趨勢（可左右捲動並點擊切換） -->
                <div class="cloud-profile-head">
                  <span>
                    {{ cloudAnalysis.matchedLevel.label }} 未來 7 天濕度與風速趨勢（逐 3h）
                  </span>
                  <span class="cloud-legend-inline">
                    <span>上：濕度 %（≥85% 易白牆）</span>
                    <span>下：風速 m/s</span>
                  </span>
                </div>

                <div class="cloud-bars-scroll">
                  <div
                    class="cloud-bars-grid"
                    :style="{
                      gridTemplateColumns: `repeat(${cloudAnalysis.trendSlots.length}, minmax(34px, 1fr))`,
                      minWidth: `${cloudAnalysis.trendSlots.length * 38}px`
                    }"
                  >
                    <div
                      v-for="(sl, idx) in cloudAnalysis.trendSlots"
                      :key="idx"
                      :class="['cloud-col', { 'cloud-col-active': cloudAnalysis.safeIdx === idx }]"
                      :title="`${sl.label}｜濕度 ${sl.matchedRh ?? '—'}%｜風速 ${sl.matchedWindMs ?? '—'} m/s（${sl.matchedWindBf ?? '—'}級）｜氣溫 ${sl.matchedTemp ?? '—'}°C`"
                      @click="cloudTimeIdx = idx"
                    >
                      <div class="cloud-stack">
                        <div class="cs-band">
                          <span
                            :class="['cs-fill', (sl.matchedRh ?? 0) >= 85 ? 'cl-fog' : (sl.matchedRh ?? 0) >= 70 ? 'cl-mid' : 'cl-clear']"
                          >
                            {{ sl.matchedRh ?? "—" }}
                          </span>
                        </div>
                        <div class="cs-band">
                          <span
                            :class="['cs-fill cs-wind', (sl.matchedWindBf ?? 0) >= 5 ? 'cl-wind-high' : '']"
                          >
                            {{ sl.matchedWindMs ?? "—" }}
                          </span>
                        </div>
                      </div>
                      <span class="cc-time">{{ sl.timeShort.slice(0, 2) }}h</span>
                      <span class="cc-date">
                        {{ idx === 0 || sl.dateShort !== cloudAnalysis.trendSlots[idx - 1].dateShort ? sl.dateShort : "" }}
                      </span>
                    </div>
                  </div>
                </div>

                <p class="credit-line">
                  資料來源：<strong>Open-Meteo（目前套用：{{ activeOmModelMeta.label }}</strong>，925–600 hPa 涵蓋 800～4,200m，非中央氣象署資料）；建議搭配上方「4 模式並排比對」交叉確認 ECMWF／GFS／JMA／ICON 共識。
                </p>
              </template>
            </div>
          </template>
        </div>
      </div>
    </section>

    <!-- 4 模式逐 3 小時比對彈跳視窗 -->
    <Teleport to="body">
      <div
        v-if="showModelCompare"
        class="om-modal-backdrop"
        role="dialog"
        aria-modal="true"
        aria-label="國際 4 模式逐 3 小時預報比對"
        @mousedown.self="closeModelCompareModal"
      >
        <div class="om-modal-card">
          <div class="om-modal-header">
            <div>
              <h3 class="om-modal-title">
                國際 4 模式 7 天逐 3 小時比對（ECMWF / GFS / JMA / ICON）
              </h3>
              <p class="om-modal-sub">
                查詢點：<strong>{{ selectedPoint?.label || "目前座標" }}</strong>
                · 所在高度層：<strong>{{ modelCompare3h.matchedLevel.label }}</strong>（{{ modelCompare3h.matchedLevel.key }}）
                · 資料來源：Open-Meteo
              </p>
            </div>
            <button
              type="button"
              class="close-x-btn"
              aria-label="關閉比對視窗"
              @click="closeModelCompareModal"
            >
              ✕
            </button>
          </div>

          <div v-if="omModelsLoading && !Object.keys(omModelsMap).length" class="om-modal-loading">
            正在並行抓取 ECMWF / GFS / JMA / ICON 逐 3 小時預報，請稍候...
          </div>
          <div v-else-if="omModelsError" class="om-modal-loading om-compare-err">
            {{ omModelsError }}
          </div>
          <template v-else>
            <!-- 控制列：指標切換 + 海拔高度層切換 + 日期快篩 -->
            <div class="om-modal-controls-stack">
              <div class="om-modal-controls">
                <div class="om-metric-tabs">
                  <button
                    type="button"
                    :class="['om-pill', { active: compareMetric === 'rain' }]"
                    @click="compareMetric = 'rain'"
                  >
                    逐 3h 雨量 (mm)
                  </button>
                  <button
                    type="button"
                    :class="['om-pill', { active: compareMetric === 'snow' }]"
                    @click="compareMetric = 'snow'"
                  >
                    ❄️ 逐 3h 降雪 (cm)
                  </button>
                  <button
                    type="button"
                    :class="['om-pill', { active: compareMetric === 'wind' }]"
                    @click="compareMetric = 'wind'"
                  >
                    逐 3h 風速 (m/s)
                  </button>
                  <button
                    type="button"
                    :class="['om-pill', { active: compareMetric === 'rh' }]"
                    @click="compareMetric = 'rh'"
                  >
                    逐 3h 濕度 (%)
                  </button>
                  <button
                    type="button"
                    :class="['om-pill', { active: compareMetric === 'temp' }]"
                    @click="compareMetric = 'temp'"
                  >
                    逐 3h 氣溫 (°C)
                  </button>
                  <button
                    type="button"
                    :class="['om-pill', { active: compareMetric === 'all' }]"
                    @click="compareMetric = 'all'"
                  >
                    綜合全部
                  </button>
                </div>
              </div>

              <div class="om-date-pills">
                <button
                  type="button"
                  :class="['om-date-btn', { active: compareDateFilter === 'all' }]"
                  @click="compareDateFilter = 'all'"
                >
                  全部 7 天
                </button>
                <button
                  v-for="d in modelCompare3h.dateOptions"
                  :key="d.key"
                  type="button"
                  :class="['om-date-btn', { active: compareDateFilter === d.key }]"
                  @click="compareDateFilter = d.key"
                >
                  {{ d.label }}
                </button>
              </div>
            </div>

            <!-- 逐 3 小時 4 模式對照表（滑鼠移過整列反藍，方便橫向比對） -->
            <div class="om-modal-table-wrap">
              <table class="om-3h-table">
                <thead>
                  <tr>
                    <th class="col-time">時段（逐 3h）</th>
                    <th
                      v-for="row in modelCompareRows"
                      :key="`th-${row.key}`"
                      class="col-model-static"
                    >
                      <div class="th-model-name">{{ row.label }}</div>
                      <div
                        v-if="modelCompare3h.headerTotals[row.key] !== null"
                        class="th-model-total"
                      >
                        7 日累計 {{ modelCompare3h.headerTotals[row.key] }} mm
                        <template v-if="modelCompare3h.headerSnowTotals[row.key]">
                          · ❄️{{ modelCompare3h.headerSnowTotals[row.key] }}cm
                        </template>
                      </div>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  <template v-for="slot in modelCompare3h.slots" :key="slot.ts">
                    <tr v-if="slot.isNewDay" class="om-day-divider">
                      <td colspan="5">{{ slot.dateLabel }}</td>
                    </tr>
                    <tr class="om-data-row">
                      <td class="col-time-cell">{{ slot.rangeLabel }}</td>
                      <td
                        v-for="mk in COMPARE_MODEL_KEYS"
                        :key="`${slot.ts}-${mk}`"
                        :class="[
                          'om-3h-cell',
                          compareMetric === 'rain' && (slot.cells[mk]?.precipMm ?? 0) >= 10
                            ? 'cell-heavy'
                            : compareMetric === 'rain' && (slot.cells[mk]?.precipMm ?? 0) >= 2
                              ? 'cell-mod'
                              : compareMetric === 'rain' && (slot.cells[mk]?.precipMm ?? 0) > 0
                                ? 'cell-light'
                                : '',
                          compareMetric === 'snow' && (slot.cells[mk]?.snowCm ?? 0) >= 1
                            ? 'cell-snow-heavy'
                            : compareMetric === 'snow' && (slot.cells[mk]?.snowCm ?? 0) > 0
                              ? 'cell-snow'
                              : '',
                          compareMetric === 'wind' && (slot.cells[mk]?.windBf ?? 0) >= 5
                            ? 'cell-wind'
                            : '',
                          compareMetric === 'rh' && (slot.cells[mk]?.rh ?? 0) >= 85
                            ? 'cell-fog'
                            : compareMetric === 'rh' && (slot.cells[mk]?.rh ?? 0) >= 70
                              ? 'cell-light'
                              : '',
                          compareMetric === 'temp' &&
                          slot.cells[mk]?.temp !== null &&
                          slot.cells[mk]?.temp <= 3
                            ? 'cell-cold'
                            : ''
                        ]"
                      >
                        <template v-if="compareMetric === 'rain'">
                          <strong :class="(slot.cells[mk]?.precipMm ?? 0) === 0 ? 'val-zero' : ''">
                            {{
                              slot.cells[mk]?.precipMm !== null
                                ? `${slot.cells[mk].precipMm.toFixed(1)} mm`
                                : "—"
                            }}
                          </strong>
                          <span v-if="(slot.cells[mk]?.snowCm ?? 0) > 0" class="cell-snow-tag">
                            ❄️{{ slot.cells[mk].snowEstimated ? "~" : "" }}{{ slot.cells[mk].snowCm.toFixed(1) }}cm
                          </span>
                        </template>

                        <template v-else-if="compareMetric === 'snow'">
                          <template v-if="(slot.cells[mk]?.snowCm ?? 0) > 0">
                            <strong class="val-ice">
                              ❄️ {{ slot.cells[mk].snowEstimated ? "~" : "" }}{{ slot.cells[mk].snowCm.toFixed(1) }} cm
                            </strong>
                            <span v-if="slot.cells[mk]?.freezingM != null" class="cell-sub">
                              0°C {{ slot.cells[mk].freezingM }}m
                            </span>
                          </template>
                          <template v-else>
                            <span class="val-zero">0 cm</span>
                            <span v-if="slot.cells[mk]?.freezingM != null" class="cell-sub">
                              0°C {{ slot.cells[mk].freezingM }}m
                            </span>
                          </template>
                        </template>

                        <template v-else-if="compareMetric === 'wind'">
                          <template v-if="slot.cells[mk]?.windMs !== null">
                            <strong>{{ slot.cells[mk].windMs }} m/s</strong>
                            <span class="cell-sub">{{ slot.cells[mk].windBf }} 級</span>
                          </template>
                          <span v-else class="val-zero">—</span>
                        </template>

                        <template v-else-if="compareMetric === 'rh'">
                          <template v-if="slot.cells[mk]?.rh !== null">
                            <strong>{{ slot.cells[mk].rh }}%</strong>
                            <span v-if="slot.cells[mk].rh >= 85" class="cell-tag-fog">易白牆</span>
                          </template>
                          <span v-else class="val-zero">—</span>
                        </template>

                        <template v-else-if="compareMetric === 'temp'">
                          <strong v-if="slot.cells[mk]?.temp !== null">
                            {{ slot.cells[mk].temp }}°C
                          </strong>
                          <span v-else class="val-zero">—</span>
                        </template>

                        <template v-else>
                          <div class="om-all-stack">
                            <span
                              :class="[
                                'all-mm',
                                (slot.cells[mk]?.precipMm ?? 0) >= 2
                                  ? 'val-rain'
                                  : (slot.cells[mk]?.precipMm ?? 0) === 0
                                    ? 'val-zero'
                                    : ''
                              ]"
                            >
                              雨 {{ slot.cells[mk]?.precipMm !== null ? `${slot.cells[mk].precipMm.toFixed(1)}mm` : "—" }}
                              <template v-if="(slot.cells[mk]?.snowCm ?? 0) > 0">
                                · ❄️{{ slot.cells[mk].snowCm.toFixed(1) }}cm
                              </template>
                            </span>
                            <span :class="(slot.cells[mk]?.windBf ?? 0) >= 5 ? 'val-wind' : ''">
                              風 {{ slot.cells[mk]?.windMs !== null ? `${slot.cells[mk].windMs}m/s` : "—" }}
                            </span>
                            <span :class="(slot.cells[mk]?.rh ?? 0) >= 85 ? 'val-rain' : ''">
                              濕 {{ slot.cells[mk]?.rh !== null ? `${slot.cells[mk].rh}%` : "—" }}
                            </span>
                          </div>
                        </template>
                      </td>
                    </tr>
                  </template>
                </tbody>
              </table>
            </div>
          </template>
        </div>
      </div>
    </Teleport>

    <!-- 右側固定垂直置中功能列（個人天氣快照，僅正式會員顯示；手機版轉為底部橫排） -->
    <aside v-if="!isGuest" class="floating-toolbar" aria-label="天氣快照功能列">
      <button
        v-if="!isSnapshotMode"
        type="button"
        class="toolbar-btn toolbar-primary"
        :disabled="snapshotSaving"
        @click="openSaveSnapshotModal"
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
          <path d="M23 19a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4l2-3h6l2 3h4a2 2 0 0 1 2 2z" />
          <circle cx="12" cy="13" r="4" />
        </svg>
        <span class="mobile-label">存快照</span>
        <span class="toolbar-tooltip">儲存此刻天氣快照（含氣象圖）</span>
      </button>

      <button
        type="button"
        class="toolbar-btn toolbar-history"
        @click="openSnapshotsDrawer"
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
        <span v-if="weatherSnapshots.length > 0" class="toolbar-badge">
          {{ weatherSnapshots.length }}
        </span>
        <span class="mobile-label">快照</span>
        <span class="toolbar-tooltip">
          我的歷史快照（{{ weatherSnapshots.length }}{{ snapshotsQuota.limit !== null ? ` / ${snapshotsQuota.limit}` : "" }}）
        </span>
      </button>

      <template v-if="activeSnapshot">
        <div class="toolbar-divider"></div>
        <button
          type="button"
          class="toolbar-btn toolbar-back"
          @click="exitSnapshotReplay"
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
          <span class="mobile-label">即時</span>
          <span class="toolbar-tooltip">離開快照，回到即時查詢</span>
        </button>
      </template>
    </aside>

    <!-- 儲存此刻天氣快照彈窗 -->
    <Teleport to="body">
      <div
        v-if="showSaveSnapshotModal"
        class="snap-modal-backdrop"
        role="dialog"
        aria-modal="true"
        aria-labelledby="save-snap-title"
        @mousedown.self="!snapshotSaving && (showSaveSnapshotModal = false)"
      >
        <div class="snap-modal-card">
          <div class="snap-modal-head">
            <div>
              <h3 id="save-snap-title" class="snap-modal-title">📸 儲存此刻天氣快照</h3>
              <p class="snap-modal-sub">
                個人專屬復盤資料庫（僅自己可見）；系統會自動壓縮所選氣象署圖資為輕量 WebP 一併封存。
              </p>
            </div>
            <button
              type="button"
              class="close-x-btn"
              :disabled="snapshotSaving"
              @click="showSaveSnapshotModal = false"
            >
              ✕
            </button>
          </div>

          <div class="snap-quota-bar">
            <span class="snap-quota-text">
              <template v-if="snapshotsQuota.limit !== null">
                目前額度：已存 <strong>{{ snapshotsQuota.used }}</strong> / {{ snapshotsQuota.limit }} 筆
              </template>
              <template v-else>
                目前已存 <strong>{{ snapshotsQuota.used }}</strong> 筆
              </template>
            </span>
            <button
              v-if="isSnapshotQuotaFull"
              type="button"
              class="snap-link-btn"
              @click="showSaveSnapshotModal = false; openSnapshotsDrawer()"
            >
              前往刪除舊快照 →
            </button>
          </div>

          <div v-if="selectedPoint" class="snap-point-summary">
            📍 將同步封存定點「<strong>{{ selectedPoint.label }}</strong>」之最近 3 氣象站實測、水利署水位、集水區面積、7 天預報與 <strong>4 大國際模型（ECMWF／GFS／JMA／ICON）逐 3h 資料</strong>。
          </div>
          <div v-else class="snap-point-summary muted">
            ℹ️ 目前尚未查詢定點座標，這次將只保存下方勾選的中央氣象署圖資；若想同時記錄山頭／溪谷數值，可先到「定點天氣查詢」或「定點水文查詢」點選地點再儲存。
          </div>

          <p v-if="snapshotSaveError" class="snap-error-banner">{{ snapshotSaveError }}</p>

          <div class="snap-form-body">
            <div class="snap-field">
              <label class="snap-label" for="snap-title-input">快照名稱 *</label>
              <input
                id="snap-title-input"
                v-model="snapFormTitle"
                type="text"
                maxlength="100"
                class="snap-input"
                :disabled="snapshotSaving"
                placeholder="例如：干卓萬群峰・D-3 行前預報"
              />
            </div>

            <div class="snap-field">
              <div class="snap-label-row">
                <label class="snap-label">
                  附帶保存中央氣象署圖資（已選 {{ snapSelectedChartIds.length }} / {{ SNAPSHOT_CHART_OPTIONS.length }} 張）
                </label>
                <div class="snap-chart-quick-actions">
                  <button
                    type="button"
                    class="snap-mini-btn"
                    :disabled="snapshotSaving"
                    @click="resetDefaultSnapshotCharts"
                  >
                    預設組合
                  </button>
                  <button
                    type="button"
                    class="snap-mini-btn"
                    :disabled="snapshotSaving"
                    @click="clearAllSnapshotCharts"
                  >
                    全部取消
                  </button>
                </div>
              </div>
              <div class="snap-chart-groups">
                <div
                  v-for="group in SNAPSHOT_CHART_GROUPS"
                  :key="group.key"
                  class="snap-chart-group"
                >
                  <div class="snap-chart-group-head">
                    <span class="snap-chart-group-title">{{ group.title }}</span>
                    <button
                      type="button"
                      class="snap-group-toggle-btn"
                      :disabled="snapshotSaving"
                      @click="toggleSnapshotChartGroup(group)"
                    >
                      {{ isChartGroupAllSelected(group) ? "取消本組" : "全選本組" }}
                    </button>
                  </div>
                  <div class="snap-chart-picker">
                    <label
                      v-for="opt in group.items"
                      :key="opt.id"
                      :class="[
                        'snap-chart-check',
                        { checked: snapSelectedChartIds.includes(opt.id) }
                      ]"
                    >
                      <input
                        type="checkbox"
                        :checked="snapSelectedChartIds.includes(opt.id)"
                        :disabled="snapshotSaving"
                        @change="toggleSnapshotChartOption(opt.id)"
                      />
                      <span>{{ opt.label }}</span>
                    </label>
                  </div>
                </div>
              </div>
              <p class="snap-chart-note">
                註：「水氣動態」為 Windy 即時互動地圖，受限跨網域安全機制無法轉存靜態圖；若已查詢定點，該處 7 天逐 3 小時雲量／濕度（水氣）與 4 模型數值皆會完整封存於快照中。
              </p>
            </div>

            <div class="snap-field">
              <label class="snap-label" for="snap-note-input">備註／當時判斷（選填，下山後也可隨時補寫復盤）</label>
              <textarea
                id="snap-note-input"
                v-model="snapFormNote"
                rows="2"
                maxlength="2000"
                class="snap-textarea"
                :disabled="snapshotSaving"
                placeholder="例如：ECMWF 報午後雷陣雨，GFS 報晴天，等下山來驗證哪個準..."
              ></textarea>
            </div>
          </div>

          <div class="snap-modal-foot">
            <span v-if="snapshotSaving" class="snap-progress-text">{{ snapshotSaveStep }}</span>
            <div class="snap-foot-btns">
              <button
                type="button"
                class="snap-btn-outline"
                :disabled="snapshotSaving"
                @click="showSaveSnapshotModal = false"
              >
                取消
              </button>
              <button
                type="button"
                class="snap-btn-primary"
                :disabled="snapshotSaving || isSnapshotQuotaFull"
                @click="submitSaveSnapshot"
              >
                {{ snapshotSaving ? "壓縮儲存中..." : "確認儲存快照" }}
              </button>
            </div>
          </div>
        </div>
      </div>
    </Teleport>

    <!-- 我的歷史天氣快照紀錄彈窗 -->
    <Teleport to="body">
      <div
        v-if="showSnapshotsDrawer"
        class="snap-modal-backdrop"
        role="dialog"
        aria-modal="true"
        aria-labelledby="list-snap-title"
        @mousedown.self="showSnapshotsDrawer = false"
      >
        <div class="snap-modal-card snap-list-modal">
          <div class="snap-modal-head">
            <div>
              <h3 id="list-snap-title" class="snap-modal-title">
                🗂️ 我的歷史天氣快照（{{ weatherSnapshots.length }}{{ snapshotsQuota.limit !== null ? ` / ${snapshotsQuota.limit}` : "" }}）
              </h3>
              <p class="snap-modal-sub">
                僅限本人可見；點「檢視還原」可完整重現當時的測站、7 天預報、4 模型對照與氣象圖，並補寫事後復盤。
              </p>
            </div>
            <button
              type="button"
              class="close-x-btn"
              @click="showSnapshotsDrawer = false"
            >
              ✕
            </button>
          </div>

          <div class="snap-list-toolbar">
            <input
              v-model="snapshotsSearch"
              type="text"
              class="snap-input"
              placeholder="搜尋快照名稱、地點、階段或復盤筆記..."
            />
            <button
              type="button"
              class="snap-btn-primary snap-btn-sm"
              @click="showSnapshotsDrawer = false; openSaveSnapshotModal()"
            >
              ＋ 儲存此刻
            </button>
          </div>

          <p v-if="snapshotsError" class="snap-error-banner">{{ snapshotsError }}</p>

          <div class="snap-list-body">
            <div v-if="snapshotsLoading && weatherSnapshots.length === 0" class="snap-empty">
              載入快照紀錄中...
            </div>
            <div v-else-if="filteredSnapshots.length === 0" class="snap-empty">
              {{ weatherSnapshots.length === 0 ? "尚未儲存過任何天氣快照，點擊右側相機按鈕即可封存此刻預報與氣象圖。" : "找不到符合關鍵字的快照。" }}
            </div>
            <div v-else class="snap-items-list">
              <div
                v-for="snap in filteredSnapshots"
                :key="snap.id"
                :class="['snap-item-card', { active: activeSnapshot?.id === snap.id }]"
              >
                <div class="snap-item-main">
                  <div class="snap-item-top">
                    <strong class="snap-item-title">{{ snap.title }}</strong>
                  </div>
                  <div class="snap-item-meta">
                    <span>🕒 {{ snap.captured_at }}</span>
                    <span v-if="snap.location_label">📍 {{ snap.location_label }}</span>
                    <span v-if="snap.chart_count > 0">🖼️ {{ snap.chart_count }} 張氣象圖</span>
                  </div>
                  <div v-if="snap.note" class="snap-item-note">
                    📝 {{ snap.note }}
                  </div>
                </div>
                <div class="snap-item-actions">
                  <button
                    type="button"
                    class="snap-btn-primary snap-btn-xs"
                    :disabled="activeSnapshotLoading"
                    @click="openSnapshotReplay(snap)"
                  >
                    檢視還原
                  </button>
                  <button
                    type="button"
                    class="snap-btn-danger snap-btn-xs"
                    @click="deleteWeatherSnapshot(snap)"
                  >
                    刪除
                  </button>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    </Teleport>

    <!-- 底部深色浮動小提示（Toast） -->
    <Transition name="wx-toast-fade">
      <div v-if="wxToastMessage" class="wx-toast" role="status">
        <span>{{ wxToastMessage }}</span>
        <button type="button" class="wx-toast-close" @click="clearWxToast">✕</button>
      </div>
    </Transition>

    <!-- 圖片放大 Lightbox（z-index 高於 topbar 1300） -->
    <Teleport to="body">
      <div v-if="lightboxUrl" class="wx-lightbox" @mousedown.self="closeLightbox">
        <div class="wx-lightbox-card">
          <div class="wx-lightbox-head">
            <strong>{{ lightboxTitle }}</strong>
            <button type="button" class="close-x-btn" @click="closeLightbox">✕</button>
          </div>
          <div class="wx-lightbox-body">
            <img :src="lightboxUrl" :alt="lightboxTitle" class="wx-lightbox-img" />
          </div>
        </div>
      </div>
    </Teleport>
  </div>
</template>

<style scoped>
.weather-page {
  width: 100%;
  max-width: 1240px;
  margin: 0 auto;
  padding: 24px 84px 48px 24px;
  box-sizing: border-box;
  display: flex;
  flex-direction: column;
  gap: 16px;
  color: #0f172a;
}

.weather-header {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: flex-end;
  gap: 10px;
}

.page-title {
  margin: 0;
  font-size: 1.4rem;
  font-weight: 800;
  color: #0f172a;
}

.page-sub {
  margin: 5px 0 0;
  font-size: 0.87rem;
  color: #64748b;
  line-height: 1.5;
}

.header-time {
  font-size: 0.8rem;
  font-weight: 600;
  color: #64748b;
  background-color: #ffffff;
  border: 1px solid #e2e8f0;
  padding: 5px 10px;
  border-radius: 999px;
}

.config-notice {
  background-color: #fffbeb;
  border: 1px solid #fde68a;
  color: #92400e;
  border-radius: 12px;
  padding: 12px 15px;
  font-size: 0.84rem;
  line-height: 1.55;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.config-notice code {
  background-color: #fef3c7;
  padding: 1px 5px;
  border-radius: 4px;
  font-size: 0.8rem;
}

/* 天氣警特報橫幅 */
.alert-banner {
  border-radius: 12px;
  padding: 11px 14px;
  font-size: 0.85rem;
  border: 1px solid #e2e8f0;
}

.alert-banner.no-alerts {
  background-color: #ffffff;
  color: #475569;
}

.alert-banner.has-alerts {
  background-color: #fff7ed;
  border-color: #fed7aa;
  color: #9a3412;
}

.alert-top {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.alert-summary {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  min-width: 0;
  line-height: 1.45;
}

.alert-dot {
  width: 9px;
  height: 9px;
  border-radius: 999px;
  flex-shrink: 0;
}

.alert-dot.ok {
  background-color: #16a34a;
}

.alert-dot.warn {
  background-color: #ea580c;
}

.alert-toggle-btn {
  border: 1px solid #fdba74;
  background-color: #ffffff;
  color: #9a3412;
  border-radius: 7px;
  padding: 4px 10px;
  font-size: 0.78rem;
  font-weight: 700;
  cursor: pointer;
}

.alert-detail-list {
  margin-top: 10px;
  padding-top: 10px;
  border-top: 1px solid #fed7aa;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.alert-detail-item {
  background-color: #ffffff;
  border: 1px solid #ffedd5;
  border-radius: 8px;
  padding: 8px 11px;
}

.alert-detail-title {
  font-weight: 800;
  color: #9a3412;
}

.alert-detail-counties,
.alert-detail-time {
  font-size: 0.8rem;
  color: #7c2d12;
  margin-top: 2px;
}

/* 三大主頁籤 */
.main-tab-bar {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 6px;
  background-color: #e2e8f0;
  padding: 4px;
  border-radius: 12px;
  max-width: 560px;
}

.main-tab-btn {
  padding: 9px 14px;
  border-radius: 9px;
  border: none;
  background: transparent;
  color: #475569;
  font-size: 0.9rem;
  font-weight: 700;
  cursor: pointer;
  transition: background-color 0.15s, color 0.15s, box-shadow 0.15s;
}

.main-tab-btn.active {
  background-color: #ffffff;
  color: #0f172a;
  box-shadow: 0 2px 6px rgba(15, 23, 42, 0.08);
}

.main-tab-btn:disabled {
  opacity: 0.42;
  color: #94a3b8;
  cursor: not-allowed;
}

/* 分頁一：全台氣象圖資 */
.overview-panel {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.cat-strip {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.cat-pill {
  padding: 8px 14px;
  border-radius: 999px;
  border: 1px solid #cbd5e1;
  background-color: #ffffff;
  color: #475569;
  font-size: 0.86rem;
  font-weight: 700;
  cursor: pointer;
  transition: all 0.15s;
}

.cat-pill:hover:not(:disabled) {
  border-color: #0284c7;
  color: #0284c7;
}

.cat-pill.active {
  background-color: #0f172a;
  border-color: #0f172a;
  color: #ffffff;
}

.cat-pill:disabled {
  opacity: 0.4;
  background-color: #f1f5f9;
  border-color: #e2e8f0;
  color: #94a3b8;
  cursor: not-allowed;
}

.map-viewer-card {
  background-color: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 14px;
  padding: 16px 18px 20px;
  box-shadow: 0 2px 8px rgba(15, 23, 42, 0.03);
}

.viewer-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding-bottom: 12px;
  border-bottom: 1px solid #f1f5f9;
  margin-bottom: 14px;
}

.sub-item-pills {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.sub-pill {
  padding: 6px 11px;
  border-radius: 8px;
  border: 1px solid #cbd5e1;
  background-color: #f8fafc;
  color: #334155;
  font-size: 0.8rem;
  font-weight: 600;
  cursor: pointer;
}

.sub-pill.active {
  background-color: #e0f2fe;
  border-color: #0284c7;
  color: #0369a1;
  font-weight: 700;
}

.sub-pill:disabled {
  opacity: 0.4;
  background-color: #f1f5f9;
  border-color: #e2e8f0;
  color: #94a3b8;
  cursor: not-allowed;
}

.header-time-snap {
  background-color: #eff6ff;
  border-color: #bae6fd;
  color: #0369a1;
  font-weight: 700;
}

.snap-viewer-tag {
  font-size: 0.78rem;
  font-weight: 700;
  color: #0369a1;
  background: #f0f9ff;
  border: 1px solid #bae6fd;
  padding: 4px 10px;
  border-radius: 999px;
  white-space: nowrap;
}

.viewer-single-head {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 8px 12px;
}

.viewer-single-title {
  font-size: 0.95rem;
  font-weight: 800;
  color: #0f172a;
}

.viewer-stage {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.viewer-meta-row {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  font-size: 0.9rem;
}

.viewer-time {
  font-size: 0.8rem;
  color: #64748b;
}

.viewer-img-wrap {
  position: relative;
  display: flex;
  justify-content: center;
  background-color: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  padding: 10px;
  cursor: zoom-in;
}

.viewer-img {
  max-width: 100%;
  max-height: 640px;
  width: auto;
  height: auto;
  border-radius: 6px;
  display: block;
}

.zoom-hint {
  position: absolute;
  bottom: 16px;
  right: 16px;
  background-color: rgba(15, 23, 42, 0.72);
  color: #ffffff;
  font-size: 0.74rem;
  font-weight: 600;
  padding: 4px 9px;
  border-radius: 999px;
  pointer-events: none;
}

.viewer-state {
  padding: 42px 16px;
  text-align: center;
  color: #64748b;
  font-size: 0.9rem;
  background-color: #f8fafc;
  border-radius: 10px;
}

.viewer-state-warn {
  color: #9a3412;
  background-color: #fffbeb;
}

/* 波浪圖右側判讀備註 */
.wave-stage-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 280px;
  gap: 16px;
  align-items: start;
}

.wave-legend-card {
  background-color: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  padding: 14px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.wl-title {
  font-size: 0.9rem;
  font-weight: 800;
  color: #0f172a;
}

.wl-intro {
  margin: 0;
  font-size: 0.78rem;
  color: #475569;
  line-height: 1.5;
}

.wl-list {
  margin: 0;
  padding: 0;
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.wl-item {
  display: flex;
  align-items: flex-start;
  gap: 8px;
}

.wl-swatch {
  width: 16px;
  height: 16px;
  border-radius: 4px;
  border: 1px solid rgba(15, 23, 42, 0.14);
  flex-shrink: 0;
  margin-top: 2px;
}

.wl-text {
  display: flex;
  flex-direction: column;
  gap: 1px;
  font-size: 0.77rem;
  line-height: 1.4;
}

.wl-text strong {
  color: #0f172a;
}

.wl-text span {
  color: #475569;
}

.wl-notes {
  border-top: 1px solid #e2e8f0;
  padding-top: 9px;
  display: flex;
  flex-direction: column;
  gap: 5px;
  font-size: 0.75rem;
  color: #475569;
  line-height: 1.5;
}

.wl-notes code {
  background-color: #e2e8f0;
  padding: 0 4px;
  border-radius: 3px;
  font-size: 0.72rem;
}

/* 氣壓／天氣圖專屬並排版面 */
.pressure-layout {
  display: flex;
  flex-direction: column;
  gap: 20px;
}

.pressure-grid-section {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.pressure-grid-head {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 6px;
  font-size: 0.92rem;
}

.pressure-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
}

.pressure-card {
  background-color: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  overflow: hidden;
  cursor: zoom-in;
  display: flex;
  flex-direction: column;
  transition: border-color 0.15s, box-shadow 0.15s;
}

.pressure-card:hover {
  border-color: #0284c7;
  box-shadow: 0 4px 12px rgba(2, 132, 199, 0.1);
}

.pressure-card-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 6px;
  padding: 7px 10px;
  background-color: #ffffff;
  border-bottom: 1px solid #e2e8f0;
  font-size: 0.8rem;
}

.pressure-card-sub {
  font-size: 0.72rem;
  color: #64748b;
  font-weight: 600;
}

.pressure-card-img-wrap {
  padding: 6px;
  display: flex;
  align-items: center;
  justify-content: center;
  flex: 1;
}

.pressure-card-img {
  width: 100%;
  height: auto;
  border-radius: 5px;
  display: block;
}

.pressure-card-empty {
  padding: 28px 8px;
  font-size: 0.78rem;
  color: #94a3b8;
  text-align: center;
}

/* 分頁二：定點查詢 */
.point-panel {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.search-card {
  background-color: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 14px;
  padding: 14px 16px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.search-input-wrap {
  position: relative;
}

.search-form {
  display: flex;
  gap: 8px;
}

.search-input {
  flex: 1;
  min-width: 0;
  padding: 9px 12px;
  border-radius: 9px;
  border: 1px solid #cbd5e1;
  font-size: 0.9rem;
  color: #0f172a;
}

.search-input:focus {
  outline: none;
  border-color: #0284c7;
  box-shadow: 0 0 0 3px rgba(2, 132, 199, 0.12);
}

.suggest-dropdown {
  position: absolute;
  top: calc(100% + 6px);
  left: 0;
  right: 0;
  background-color: #ffffff;
  border: 1px solid #cbd5e1;
  border-radius: 10px;
  box-shadow: 0 12px 26px rgba(15, 23, 42, 0.14);
  z-index: 1200;
  max-height: 300px;
  overflow-y: auto;
  padding: 4px;
}

.suggest-item {
  width: 100%;
  border: none;
  background: transparent;
  padding: 8px 10px;
  border-radius: 7px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  cursor: pointer;
  text-align: left;
}

.suggest-item:hover {
  background-color: #f1f5f9;
}

.suggest-main {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.suggest-name {
  font-size: 0.88rem;
  font-weight: 700;
  color: #0f172a;
}

.suggest-sub {
  font-size: 0.76rem;
  color: #64748b;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.suggest-tag {
  font-size: 0.72rem;
  font-weight: 700;
  color: #0369a1;
  background-color: #e0f2fe;
  padding: 2px 7px;
  border-radius: 999px;
  flex-shrink: 0;
}

.suggest-loading {
  padding: 8px 10px;
  font-size: 0.8rem;
  color: #64748b;
  text-align: center;
}

.quick-picks-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.quick-label {
  font-size: 0.78rem;
  font-weight: 700;
  color: #64748b;
}

.quick-chip {
  padding: 4px 10px;
  border-radius: 999px;
  border: 1px solid #e2e8f0;
  background-color: #f8fafc;
  color: #334155;
  font-size: 0.78rem;
  font-weight: 600;
  cursor: pointer;
}

.quick-chip:hover {
  border-color: #0284c7;
  color: #0284c7;
  background-color: #f0f9ff;
}

.history-chip-wrap {
  display: inline-flex;
  align-items: center;
  border-radius: 999px;
  border: 1px solid #bae6fd;
  background-color: #f0f9ff;
  overflow: hidden;
}

.quick-chip-history {
  border: none;
  background: transparent;
  color: #0369a1;
  padding: 4px 8px 4px 10px;
}

.quick-chip-history:hover {
  background-color: #e0f2fe;
}

.history-del-btn {
  border: none;
  background: transparent;
  color: #64748b;
  font-size: 0.85rem;
  line-height: 1;
  padding: 4px 8px 4px 2px;
  cursor: pointer;
}

.history-del-btn:hover {
  color: #be123c;
}

.inline-err {
  margin: 0;
  font-size: 0.82rem;
  font-weight: 600;
  color: #b91c1c;
}

.point-split {
  display: grid;
  grid-template-columns: minmax(0, 1.05fr) minmax(0, 1fr);
  gap: 16px;
  align-items: start;
}

.map-panel-card {
  background-color: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 14px;
  overflow: hidden;
  position: sticky;
  top: 12px;
}

.map-panel-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 10px 14px;
  border-bottom: 1px solid #e2e8f0;
  background-color: #f8fafc;
}

.map-coord-info {
  display: flex;
  flex-direction: column;
  gap: 2px;
  font-size: 0.84rem;
  min-width: 0;
}

.coord-mono {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 0.75rem;
  color: #475569;
}

.coord-placeholder {
  font-size: 0.82rem;
  color: #64748b;
}

.leaflet-box {
  width: 100%;
  height: 520px;
  z-index: 1;
}

.map-legend-bar {
  display: flex;
  flex-wrap: wrap;
  gap: 14px;
  padding: 8px 14px;
  background-color: #f8fafc;
  border-top: 1px solid #e2e8f0;
  font-size: 0.76rem;
  color: #475569;
}

.map-legend-bar span {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}

.lg-dot {
  width: 9px;
  height: 9px;
  border-radius: 999px;
  display: inline-block;
}

.map-bar-btns {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.lg-weather {
  background-color: #0284c7;
}

.lg-rain {
  background-color: #d97706;
}

.lg-wra {
  background-color: #0f766e;
}

/* 地圖上的測站編號與名稱標籤 */
:deep(.cc-target-pin-wrap) {
  background: transparent;
  border: none;
}

:deep(.cc-target-pin-svg) {
  display: block;
  filter: drop-shadow(0 2px 4px rgba(15, 23, 42, 0.28));
}

:deep(.cc-st-icon-wrap) {
  background: transparent;
  border: none;
}

:deep(.cc-st-pin) {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 7px 2px 3px;
  border-radius: 999px;
  background-color: #ffffff;
  border: 1.5px solid #0284c7;
  box-shadow: 0 2px 8px rgba(15, 23, 42, 0.22);
  white-space: nowrap;
  font-size: 11px;
  font-weight: 700;
  color: #0f172a;
}

:deep(.cc-st-pin.cc-st-wra) {
  border-color: #0f766e;
}

:deep(.cc-st-pin.cc-st-rain) {
  border-color: #d97706;
}

:deep(.cc-st-badge) {
  padding: 1px 5px;
  border-radius: 999px;
  background-color: #0284c7;
  color: #ffffff;
  font-size: 10px;
  font-weight: 800;
}

:deep(.cc-st-wra .cc-st-badge) {
  background-color: #0f766e;
}

:deep(.cc-st-rain .cc-st-badge) {
  background-color: #d97706;
}

.station-clickable {
  cursor: pointer;
  transition: border-color 0.15s, background-color 0.15s;
}

.station-clickable:hover {
  border-color: #0284c7;
  background-color: #f0f9ff;
}

.rank-num {
  padding: 1px 7px;
  border-radius: 999px;
  background-color: #0284c7;
  color: #ffffff;
  font-size: 0.72rem;
  font-weight: 800;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}

.rank-num.rank-wra {
  background-color: #0f766e;
}

.rank-mini-rain {
  display: inline-block;
  padding: 1px 5px;
  margin-right: 5px;
  border-radius: 999px;
  background-color: #d97706;
  color: #ffffff;
  font-size: 0.68rem;
  font-weight: 800;
}

.extra-rain-box {
  margin-top: 6px;
  padding-top: 10px;
  border-top: 1px dashed #cbd5e1;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.extra-rain-head {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 6px;
  font-size: 0.8rem;
  color: #334155;
}

.extra-rain-head span {
  font-size: 0.73rem;
  color: #64748b;
}

.row-clickable {
  cursor: pointer;
}

.row-clickable:hover td {
  background-color: #fffbeb;
}

/* 0～4,000m 垂直高度層剖面 */
.alt-slice-head {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
}

.alt-slice-title {
  font-size: 0.8rem;
  font-weight: 800;
  color: #334155;
}

.alt-time-pills {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}

.alt-time-btn {
  padding: 3px 8px;
  border-radius: 6px;
  border: 1px solid #cbd5e1;
  background-color: #ffffff;
  color: #475569;
  font-size: 0.72rem;
  font-weight: 700;
  cursor: pointer;
}

.alt-time-btn.active {
  background-color: #0f172a;
  border-color: #0f172a;
  color: #ffffff;
}

.alt-profile-table {
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  overflow: hidden;
  display: flex;
  flex-direction: column;
}

.alt-row {
  display: grid;
  grid-template-columns: 112px minmax(0, 1fr) 82px 54px;
  align-items: center;
  gap: 8px;
  padding: 8px 11px;
  border-bottom: 1px solid #f1f5f9;
  font-size: 0.79rem;
  background-color: #ffffff;
}

.alt-row:last-child {
  border-bottom: none;
}

.alt-row-current {
  background-color: #f0f9ff;
}

.alt-elev {
  display: flex;
  flex-direction: column;
  gap: 1px;
}

.alt-elev strong {
  color: #0f172a;
  font-size: 0.82rem;
}

.alt-sub {
  font-size: 0.69rem;
  color: #64748b;
}

.my-elev-tag {
  display: inline-block;
  align-self: flex-start;
  font-size: 0.67rem;
  font-weight: 800;
  color: #0369a1;
  background-color: #bae6fd;
  padding: 0 5px;
  border-radius: 4px;
}

.alt-fog {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
}

.alt-fog-top {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 4px;
  font-size: 0.74rem;
}

.fog-state {
  font-weight: 700;
}

.fs-clear {
  color: #15803d;
}

.fs-mid {
  color: #0369a1;
}

.fs-fog {
  color: #475569;
}

.alt-rh {
  font-weight: 700;
  color: #475569;
}

.rh-track {
  width: 100%;
  height: 5px;
  background-color: #e2e8f0;
  border-radius: 999px;
  overflow: hidden;
}

.rh-fill {
  display: block;
  height: 100%;
  border-radius: 999px;
}

.fs-bar-clear {
  background-color: #22c55e;
}

.fs-bar-mid {
  background-color: #38bdf8;
}

.fs-bar-fog {
  background-color: #64748b;
}

.alt-wind {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  line-height: 1.25;
  font-size: 0.77rem;
  color: #334155;
}

.alt-wind span {
  font-size: 0.69rem;
  color: #64748b;
}

.alt-temp {
  font-weight: 800;
  text-align: right;
  color: #0f172a;
}

.cloud-col {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 3px;
  cursor: pointer;
  padding: 2px;
  border-radius: 6px;
}

.cloud-col-active {
  background-color: #e0f2fe;
}

.cl-fog {
  background-color: #cbd5e1;
  color: #0f172a;
}

.cl-clear {
  background-color: #dcfce7;
  color: #166534;
}

.cs-wind {
  background-color: #f8fafc;
  color: #334155;
}

.cl-wind-high {
  background-color: #fef3c7;
  color: #92400e;
}

.lg-divider {
  color: #64748b;
  font-weight: 700;
  margin-left: 4px;
}

.lg-s1 {
  background-color: #10b981;
}

.lg-s2 {
  background-color: #06b6d4;
}

.lg-s3 {
  background-color: #1d4ed8;
}

.lg-s4 {
  background-color: #9333ea;
}

/* 地圖上仿集水區觀察員懸浮面積與海拔標籤 */
:deep(.cc-acc-leaflet-tip) {
  background-color: #ffffff;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  box-shadow: 0 4px 12px rgba(15, 23, 42, 0.16);
  padding: 6px 9px;
  color: #0f172a;
}

:deep(.cc-acc-tip) {
  display: flex;
  flex-direction: column;
  gap: 2px;
  font-size: 0.84rem;
  line-height: 1.3;
}

:deep(.cc-acc-tip strong) {
  font-size: 0.94rem;
  font-weight: 800;
  color: #0f172a;
  margin-left: 3px;
}

:deep(.cc-acc-tip small) {
  font-size: 0.72rem;
  color: #64748b;
  margin-left: 2px;
}

/* 雲層高度與凍結線分析卡 */
.cloud-head-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.cloud-summary-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px;
}

.cloud-sub {
  font-size: 0.71rem;
  color: #64748b;
  line-height: 1.35;
}

.cloud-outlook {
  font-size: 0.81rem;
  font-weight: 600;
  padding: 8px 11px;
  border-radius: 8px;
  border-left: 3px solid #cbd5e1;
  background-color: #f8fafc;
  color: #334155;
  line-height: 1.5;
}

.cloud-outlook.outlook-sea {
  border-left-color: #0284c7;
  background-color: #f0f9ff;
  color: #0369a1;
}

.cloud-outlook.outlook-clear {
  border-left-color: #16a34a;
  background-color: #f0fdf4;
  color: #15803d;
}

.cloud-outlook.outlook-fog {
  border-left-color: #64748b;
  background-color: #f1f5f9;
  color: #334155;
}

.cloud-profile-head {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 6px;
  font-size: 0.78rem;
  font-weight: 700;
  color: #475569;
}

.cloud-legend-inline {
  display: inline-flex;
  flex-wrap: wrap;
  gap: 10px;
  font-size: 0.72rem;
  font-weight: 600;
  color: #64748b;
}

.cloud-legend-inline span {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.cl-dot {
  width: 9px;
  height: 9px;
  border-radius: 2px;
  display: inline-block;
}

.cl-high {
  background-color: #94a3b8;
}

.cl-mid {
  background-color: #38bdf8;
}

.cl-low {
  background-color: #1d4ed8;
}

.cloud-bars-scroll {
  overflow-x: auto;
  padding-bottom: 4px;
}

.cloud-bars-grid {
  display: grid;
  grid-template-columns: repeat(16, minmax(30px, 1fr));
  gap: 4px;
  min-width: 500px;
}

.cloud-col {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 3px;
}

.cloud-stack {
  width: 100%;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.cs-band {
  width: 100%;
  height: 22px;
  border-radius: 4px;
  background-color: #f1f5f9;
  overflow: hidden;
  display: flex;
}

.cs-fill {
  width: 100%;
  height: 100%;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 0.65rem;
  font-weight: 700;
  color: #0f172a;
}

.cc-time {
  font-size: 0.68rem;
  font-weight: 700;
  color: #475569;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
}

.cc-date {
  font-size: 0.65rem;
  color: #94a3b8;
  min-height: 13px;
}

/* 右側定點報告區 */
.report-panel {
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-width: 0;
}

.report-tab-bar {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 6px;
  background-color: #e2e8f0;
  padding: 4px;
  border-radius: 11px;
}

.report-tab-btn {
  padding: 8px 10px;
  border-radius: 8px;
  border: none;
  background: transparent;
  color: #475569;
  font-size: 0.85rem;
  font-weight: 700;
  cursor: pointer;
  white-space: nowrap;
  transition: background-color 0.15s, color 0.15s, box-shadow 0.15s;
}

.report-tab-btn.active {
  background-color: #ffffff;
  color: #0f172a;
  box-shadow: 0 2px 5px rgba(15, 23, 42, 0.08);
}

.report-empty {
  background-color: #ffffff;
  border: 1px dashed #cbd5e1;
  border-radius: 14px;
  padding: 44px 20px;
  text-align: center;
  color: #64748b;
}

.empty-title {
  font-size: 1rem;
  font-weight: 800;
  color: #334155;
  margin-bottom: 6px;
}

.report-empty p {
  margin: 0;
  font-size: 0.86rem;
  line-height: 1.6;
}

.error-banner {
  margin: 0;
  padding: 10px 14px;
  border-radius: 10px;
  background-color: #fef2f2;
  border: 1px solid #fecaca;
  color: #b91c1c;
  font-size: 0.86rem;
  font-weight: 600;
}

.report-card {
  background-color: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 14px;
  padding: 15px 16px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

/* 風險燈號卡 */
.risk-card.risk-low {
  background-color: #f0fdf4;
  border-color: #bbf7d0;
}

.risk-card.risk-medium {
  background-color: #fffbeb;
  border-color: #fde68a;
}

.risk-card.risk-high {
  background-color: #fef2f2;
  border-color: #fecaca;
}

.risk-head {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
}

.risk-badge {
  font-size: 0.92rem;
  font-weight: 800;
}

.risk-low .risk-badge {
  color: #15803d;
}

.risk-medium .risk-badge {
  color: #b45309;
}

.risk-high .risk-badge {
  color: #b91c1c;
}

.loc-pill {
  font-size: 0.76rem;
  font-weight: 700;
  color: #334155;
  background-color: rgba(255, 255, 255, 0.85);
  border: 1px solid #cbd5e1;
  padding: 2px 9px;
  border-radius: 999px;
}

.risk-summary {
  margin: 0;
  font-size: 0.84rem;
  color: #334155;
  line-height: 1.5;
}

.risk-metrics {
  display: flex;
  flex-wrap: wrap;
  gap: 10px 16px;
  font-size: 0.8rem;
  color: #475569;
}

.card-head-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.card-title {
  margin: 0;
  font-size: 0.98rem;
  font-weight: 800;
  color: #0f172a;
}

.card-tag {
  font-size: 0.72rem;
  font-weight: 700;
  color: #475569;
  background-color: #f1f5f9;
  padding: 2px 8px;
  border-radius: 999px;
}

.ext-link-btn {
  font-size: 0.78rem;
  font-weight: 700;
  color: #0369a1;
  background-color: #f0f9ff;
  border: 1px solid #bae6fd;
  padding: 4px 10px;
  border-radius: 7px;
  text-decoration: none;
}

.ext-link-btn:hover {
  background-color: #e0f2fe;
}

.card-muted {
  font-size: 0.84rem;
  color: #64748b;
  line-height: 1.5;
}

/* 集水區卡片 */
.catchment-stats {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px;
}

.cstat-box {
  background-color: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  padding: 9px 10px;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.cstat-label {
  font-size: 0.73rem;
  color: #64748b;
  font-weight: 600;
}

.cstat-val {
  font-size: 1.05rem;
  font-weight: 800;
  color: #0f172a;
}

.cstat-val small {
  font-size: 0.75rem;
  font-weight: 600;
  color: #64748b;
}

.scale-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.scale-chip {
  font-size: 0.78rem;
  font-weight: 700;
  padding: 3px 9px;
  border-radius: 999px;
}

.scale-neutral {
  background-color: #f1f5f9;
  color: #475569;
}

.scale-low {
  background-color: #e0f2fe;
  color: #0369a1;
}

.scale-medium {
  background-color: #fef3c7;
  color: #b45309;
}

.scale-high {
  background-color: #fee2e2;
  color: #b91c1c;
}

.scale-sub {
  font-size: 0.76rem;
  color: #64748b;
}

.card-hint {
  margin: 0;
  font-size: 0.82rem;
  color: #334155;
  line-height: 1.5;
}

.credit-line {
  margin: 0;
  font-size: 0.73rem;
  color: #94a3b8;
}

/* 氣象站卡片 */
.station-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.station-item {
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  padding: 11px 12px;
  background-color: #f8fafc;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.station-top {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 6px;
}

.station-name-row {
  display: flex;
  align-items: center;
  gap: 7px;
  flex-wrap: wrap;
}

.station-loc,
.station-time {
  font-size: 0.78rem;
  color: #64748b;
}

.station-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 5px 12px;
  font-size: 0.8rem;
  color: #334155;
}

.station-rain-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 6px;
}

.rain-cell {
  background-color: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 7px;
  padding: 5px 7px;
  display: flex;
  flex-direction: column;
  gap: 1px;
}

.rain-cell span {
  font-size: 0.7rem;
  color: #64748b;
}

.rain-cell strong {
  font-size: 0.8rem;
  color: #0f172a;
}

/* 專屬雨量站表格 */
.mini-table-wrap {
  overflow-x: auto;
}

.mini-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 0.8rem;
}

.mini-table th,
.mini-table td {
  padding: 7px 8px;
  border-bottom: 1px solid #f1f5f9;
  text-align: left;
  white-space: nowrap;
}

.mini-table th {
  color: #64748b;
  font-weight: 700;
  background-color: #f8fafc;
}

.tbl-sub {
  margin-left: 5px;
  font-size: 0.73rem;
  color: #64748b;
}

/* 水利署水位站 */
.wra-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.wra-item {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 10px;
  padding: 9px 12px;
  background-color: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
}

.wra-name {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  font-size: 0.88rem;
}

.river-tag {
  font-size: 0.72rem;
  font-weight: 700;
  color: #0f766e;
  background-color: #ccfbf1;
  padding: 1px 7px;
  border-radius: 999px;
}

.wra-sub {
  margin-top: 2px;
  font-size: 0.76rem;
  color: #64748b;
}

.wra-level {
  flex-shrink: 0;
  text-align: right;
}

.wra-level strong {
  font-size: 1.15rem;
  font-weight: 800;
  color: #0f766e;
}

.wra-level span {
  margin-left: 2px;
  font-size: 0.78rem;
  color: #64748b;
}

.wra-na {
  font-size: 0.78rem;
  color: #94a3b8;
}

/* 戶外專家預報 */
.forecast-loc {
  font-size: 0.8rem;
  font-weight: 600;
  color: #64748b;
}

.fc-switch {
  display: inline-flex;
  gap: 4px;
  background-color: #f1f5f9;
  padding: 3px;
  border-radius: 8px;
}

.fc-btn {
  border: none;
  background: transparent;
  padding: 4px 10px;
  border-radius: 6px;
  font-size: 0.78rem;
  font-weight: 700;
  color: #475569;
  cursor: pointer;
}

.fc-btn.active {
  background-color: #ffffff;
  color: #0f172a;
  box-shadow: 0 1px 3px rgba(15, 23, 42, 0.1);
}

.brief-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}

.brief-box {
  background-color: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  padding: 9px 11px;
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
}

.brief-label {
  font-size: 0.72rem;
  font-weight: 700;
  color: #64748b;
}

.brief-val {
  font-size: 1rem;
  font-weight: 800;
  color: #0f172a;
}

.brief-sub {
  font-size: 0.72rem;
  color: #64748b;
  line-height: 1.4;
}

.val-cold {
  color: #0369a1 !important;
}

.val-rain {
  color: #b91c1c !important;
}

.val-wind {
  color: #b45309 !important;
}

.expert-tips {
  margin: 0;
  padding: 0;
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.expert-tip {
  font-size: 0.8rem;
  line-height: 1.5;
  padding: 7px 10px;
  border-radius: 8px;
  border-left: 3px solid #cbd5e1;
  background-color: #f8fafc;
  color: #334155;
}

.expert-tip.tip-cold {
  border-left-color: #0284c7;
  background-color: #f0f9ff;
  color: #0c4a6e;
}

.expert-tip.tip-rain {
  border-left-color: #dc2626;
  background-color: #fef2f2;
  color: #991b1b;
}

.expert-tip.tip-wind {
  border-left-color: #d97706;
  background-color: #fffbeb;
  color: #92400e;
}

.expert-tip.tip-fog {
  border-left-color: #64748b;
  background-color: #f1f5f9;
  color: #334155;
}

.fc-day-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.fc-day-block {
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  overflow: hidden;
}

.fc-day-title {
  background-color: #f8fafc;
  border-bottom: 1px solid #e2e8f0;
  padding: 6px 11px;
  font-size: 0.8rem;
  font-weight: 800;
  color: #334155;
}

.fc-rows {
  display: flex;
  flex-direction: column;
}

.fc-row {
  display: grid;
  grid-template-columns: 48px minmax(0, 1.1fr) 70px 110px 66px;
  align-items: center;
  gap: 6px;
  padding: 7px 11px;
  border-bottom: 1px solid #f1f5f9;
  font-size: 0.79rem;
}

.fc-row:last-child {
  border-bottom: none;
}

.fcr-time {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-weight: 700;
  color: #64748b;
  font-size: 0.75rem;
}

.fcr-wx {
  color: #0f172a;
  font-weight: 600;
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 4px;
  min-width: 0;
}

.fog-chip {
  font-style: normal;
  font-size: 0.68rem;
  font-weight: 700;
  color: #475569;
  background-color: #e2e8f0;
  padding: 0 5px;
  border-radius: 4px;
}

.fcr-temp {
  font-weight: 800;
  color: #0f172a;
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 2px;
  line-height: 1.2;
  min-width: 0;
}

.fcr-temp-main {
  white-space: nowrap;
}

.raw-t {
  font-size: 0.69rem;
  font-weight: 500;
  color: #94a3b8;
  margin-left: 2px;
}

.fcr-pop-wrap {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.fcr-pop-top {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 3px 4px;
}

.fcr-pop {
  font-size: 0.75rem;
  font-weight: 700;
  color: #0369a1;
}

.fcr-mm {
  font-size: 0.72rem;
  font-weight: 600;
  color: #94a3b8;
  white-space: nowrap;
}

.fcr-mm.mm-light {
  color: #0284c7;
}

.fcr-mm.mm-mod {
  color: #d97706;
  font-weight: 700;
}

.fcr-mm.mm-heavy {
  color: #b91c1c;
  font-weight: 800;
}

.brief-mm-inline {
  font-size: 0.84rem;
  font-weight: 700;
}

.pop-bar-track {
  width: 100%;
  height: 4px;
  background-color: #e2e8f0;
  border-radius: 999px;
  overflow: hidden;
}

.pop-bar-fill {
  display: block;
  height: 100%;
  background-color: #38bdf8;
  border-radius: 999px;
}

.pop-bar-fill.high {
  background-color: #ef4444;
}

.fcr-wind {
  font-size: 0.75rem;
  font-weight: 600;
  color: #475569;
  text-align: right;
  white-space: nowrap;
}

.fc-week-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.fc-week-row {
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  padding: 9px 11px;
  background-color: #f8fafc;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.fcw-date {
  font-size: 0.8rem;
  font-weight: 800;
  color: #334155;
}

.fcw-periods {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}

.fcw-cell {
  background-color: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  padding: 7px 9px;
  display: flex;
  flex-direction: column;
  gap: 3px;
}

.fcw-tag {
  font-size: 0.69rem;
  font-weight: 700;
  color: #0369a1;
}

.fcw-tag.night {
  color: #475569;
}

.fcw-wx {
  font-size: 0.8rem;
  font-weight: 700;
  color: #0f172a;
}

.fcw-meta {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 6px;
  font-size: 0.76rem;
  color: #334155;
}

.fc-pop {
  color: #0369a1;
  font-weight: 600;
}

.fc-pop.pop-high,
.fcr-pop.pop-high {
  color: #b91c1c;
  font-weight: 800;
}

/* 通用按鈕 */
.btn {
  padding: 8px 14px;
  border-radius: 8px;
  font-size: 0.85rem;
  font-weight: 700;
  cursor: pointer;
  white-space: nowrap;
  border: 1px solid transparent;
}

.btn:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.btn-sm {
  padding: 5px 10px;
  font-size: 0.78rem;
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
}

.btn-outline:hover:not(:disabled) {
  background-color: #f1f5f9;
}

.btn-sky-active {
  background-color: #e0f2fe;
  color: #0369a1;
  border-color: #7dd3fc;
}

/* Lightbox（高於 topbar 1300） */
.wx-lightbox {
  position: fixed;
  inset: 0;
  background-color: rgba(15, 23, 42, 0.78);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 16px;
  z-index: 2500;
}

.wx-lightbox-card {
  width: min(1160px, calc(100vw - 32px));
  height: calc(100vh - 36px);
  height: calc(100dvh - 36px);
  background-color: #ffffff;
  border-radius: 14px;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  box-shadow: 0 24px 56px rgba(15, 23, 42, 0.35);
}

.wx-lightbox-head {
  flex: 0 0 auto;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 12px 16px;
  border-bottom: 1px solid #e2e8f0;
  font-size: 0.94rem;
}

.close-x-btn {
  border: 1px solid #cbd5e1;
  background-color: #ffffff;
  color: #475569;
  width: 30px;
  height: 30px;
  border-radius: 8px;
  cursor: pointer;
}

.wx-lightbox-body {
  flex: 1 1 auto;
  min-height: 0;
  padding: 16px;
  display: flex;
  align-items: center;
  justify-content: center;
  background-color: #f8fafc;
  overflow: hidden;
}

.wx-lightbox-img {
  width: 100%;
  height: 100%;
  object-fit: contain;
  display: block;
}

@media (max-width: 960px) {
  .wave-stage-grid {
    grid-template-columns: minmax(0, 1fr);
  }
  .pressure-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .point-split {
    grid-template-columns: minmax(0, 1fr);
  }
  .map-panel-card {
    position: static;
  }
  .leaflet-box {
    height: 380px;
  }
}

@media (max-width: 640px) {
  .weather-page {
    padding: 16px 14px 36px;
    gap: 12px;
  }
  .page-title {
    font-size: 1.22rem;
  }
  .main-tab-bar {
    max-width: none;
    gap: 4px;
  }
  .main-tab-btn {
    padding: 8px 6px;
    font-size: 0.82rem;
  }
  .report-tab-btn {
    padding: 7px 6px;
    font-size: 0.8rem;
  }
  .search-form {
    flex-wrap: wrap;
  }
  .search-input {
    flex: 1 1 100%;
  }
  .search-form .btn {
    flex: 1;
  }
  .leaflet-box {
    height: 320px;
  }
  .catchment-stats,
  .cloud-summary-grid {
    grid-template-columns: minmax(0, 1fr);
  }
  .station-rain-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .brief-grid {
    grid-template-columns: minmax(0, 1fr);
  }
  .fc-row {
    grid-template-columns: 42px minmax(0, 1fr) 62px 92px;
    gap: 5px;
    padding: 7px 9px;
  }
  .fcr-wind {
    display: none;
  }
  .fcw-periods {
    grid-template-columns: minmax(0, 1fr);
  }
  .alt-row {
    grid-template-columns: 84px minmax(0, 1fr) 64px 44px;
    gap: 5px;
    padding: 7px 8px;
    font-size: 0.75rem;
  }
  :deep(.cc-st-pin) {
    font-size: 10px;
    padding: 1px 5px 1px 2px;
    gap: 3px;
  }
  :deep(.cc-st-badge) {
    font-size: 9px;
    padding: 0 4px;
  }
  :deep(.cc-acc-leaflet-tip) {
    padding: 4px 7px;
  }
  :deep(.cc-acc-tip) {
    font-size: 0.76rem;
  }
  :deep(.cc-acc-tip strong) {
    font-size: 0.84rem;
  }
}

:deep(.cc-st-detail-popup .leaflet-popup-content-wrapper) {
  border-radius: 12px;
  padding: 14px 16px;
  background: rgba(255, 255, 255, 0.72) !important;
  backdrop-filter: blur(5px);
  -webkit-backdrop-filter: blur(5px);
  border: 1px solid rgba(148, 163, 184, 0.45);
  box-shadow: 0 8px 24px rgba(15, 23, 42, 0.16);
}

:deep(.cc-st-detail-popup .leaflet-popup-tip) {
  background: rgba(255, 255, 255, 0.72) !important;
}

:deep(.cc-st-detail-popup .leaflet-popup-close-button) {
  top: 8px;
  right: 8px;
  color: #334155;
}

:deep(.cc-st-detail-popup .leaflet-popup-content) {
  margin: 0 !important;
  line-height: 1.45;
  color: #0f172a;
}

:deep(.st-pop) {
  width: 264px;
  max-width: calc(100vw - 88px);
  box-sizing: border-box;
  display: flex;
  flex-direction: column;
  gap: 8px;
  font-size: 0.77rem;
}

:deep(.st-pop-head) {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  padding-right: 22px;
}

:deep(.st-pop-badge) {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  color: #ffffff;
  font-size: 0.7rem;
  font-weight: 800;
  padding: 2px 7px;
  border-radius: 999px;
  flex-shrink: 0;
}

:deep(.st-pop-badge.is-weather) {
  background-color: #0284c7;
}

:deep(.st-pop-badge.is-rain) {
  background-color: #d97706;
}

:deep(.st-pop-badge.is-wra) {
  background-color: #0f766e;
}

:deep(.st-pop-name) {
  font-size: 0.88rem;
  color: #0f172a;
}

:deep(.st-pop-time) {
  margin-left: auto;
  font-size: 0.7rem;
  color: #334155;
  white-space: nowrap;
}

:deep(.st-pop-sub) {
  font-size: 0.73rem;
  color: #1e293b;
  border-bottom: 1px solid rgba(148, 163, 184, 0.45);
  padding-bottom: 6px;
}

:deep(.st-pop-metrics) {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 5px 10px;
}

:deep(.st-pop-metrics div) {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 4px;
  min-width: 0;
}

:deep(.st-pop-metrics span) {
  font-size: 0.71rem;
  color: #334155;
}

:deep(.st-pop-metrics strong) {
  font-size: 0.79rem;
  color: #0f172a;
}

:deep(.st-pop-metrics small) {
  font-size: 0.68rem;
  color: #334155;
}

:deep(.st-pop-rain) {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 6px;
}

:deep(.st-pop-rain div) {
  background-color: rgba(255, 255, 255, 0.56);
  border: 1px solid rgba(148, 163, 184, 0.4);
  border-radius: 7px;
  padding: 5px 8px;
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 4px;
  min-width: 0;
}

:deep(.st-pop-rain span) {
  font-size: 0.69rem;
  color: #334155;
  white-space: nowrap;
}

:deep(.st-pop-rain strong) {
  font-size: 0.76rem;
  color: #0369a1;
  white-space: nowrap;
}

:deep(.st-pop-wra-val) {
  background-color: rgba(240, 253, 250, 0.68);
  border: 1px solid rgba(45, 212, 191, 0.5);
  border-radius: 8px;
  padding: 8px 10px;
  display: flex;
  justify-content: space-between;
  align-items: center;
}

:deep(.st-pop-wra-val span) {
  font-size: 0.74rem;
  color: #0f766e;
  font-weight: 700;
}

:deep(.st-pop-wra-val strong) {
  font-size: 1.05rem;
  color: #0f766e;
}

:deep(.st-pop-coord) {
  font-size: 0.69rem;
  color: #475569;
  padding-top: 2px;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
}

/* 水氣動態互動大圖（Windy Embed） */
.moisture-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px 14px;
  padding-bottom: 10px;
  border-bottom: 1px solid #f1f5f9;
}

.moisture-ctrl-group {
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}

.moisture-ctrl-right {
  margin-left: auto;
}

.moisture-ctrl-label {
  font-size: 0.76rem;
  font-weight: 700;
  color: #64748b;
  white-space: nowrap;
}

.moisture-pressure-toggle {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 0.8rem;
  font-weight: 600;
  color: #334155;
  cursor: pointer;
  user-select: none;
  padding: 4px 8px;
  border-radius: 7px;
  border: 1px solid #e2e8f0;
  background-color: #f8fafc;
}

.windy-moisture-wrap {
  width: 100%;
  border-radius: 10px;
  overflow: hidden;
  border: 1px solid #cbd5e1;
  background-color: #0f172a;
}

.windy-moisture-frame {
  display: block;
  width: 100%;
  height: 540px;
  border: 0;
}

.moisture-tip {
  margin: 0;
  font-size: 0.8rem;
  color: #475569;
  line-height: 1.5;
}

/* Open-Meteo 多模式切換與並排比對 */
.om-model-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 8px;
  padding: 8px 10px;
  border-radius: 9px;
  background-color: #f8fafc;
  border: 1px solid #e2e8f0;
}

.om-model-label {
  font-size: 0.76rem;
  font-weight: 700;
  color: #475569;
  white-space: nowrap;
}

.om-model-pills {
  display: inline-flex;
  flex-wrap: wrap;
  gap: 4px;
}

.om-pill {
  padding: 4px 9px;
  border-radius: 999px;
  border: 1px solid #cbd5e1;
  background-color: #ffffff;
  color: #334155;
  font-size: 0.76rem;
  font-weight: 700;
  cursor: pointer;
  transition: all 0.14s ease;
}

.om-pill:hover:not(:disabled) {
  background-color: #f1f5f9;
}

.om-pill.active {
  background-color: #0284c7;
  border-color: #0284c7;
  color: #ffffff;
}

.om-pill:disabled {
  opacity: 0.4;
  background-color: #f1f5f9;
  border-color: #e2e8f0;
  color: #94a3b8;
  cursor: not-allowed;
}

.om-compare-btn {
  margin-left: auto;
  padding: 4px 10px;
  border-radius: 7px;
  border: 1px solid #7dd3fc;
  background-color: #f0f9ff;
  color: #0369a1;
  font-size: 0.76rem;
  font-weight: 700;
  cursor: pointer;
  white-space: nowrap;
}

.om-compare-btn:hover:not(:disabled),
.om-compare-btn.active {
  background-color: #0284c7;
  border-color: #0284c7;
  color: #ffffff;
}

.om-compare-btn:disabled {
  opacity: 0.4;
  background-color: #f1f5f9;
  border-color: #e2e8f0;
  color: #94a3b8;
  cursor: not-allowed;
}

.om-loading-tag {
  font-size: 0.74rem;
  color: #0369a1;
  font-weight: 600;
}

.om-compare-card {
  border: 1px solid #bae6fd;
  background-color: #f8fafc;
  border-radius: 10px;
  padding: 10px 12px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.om-compare-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  font-size: 0.82rem;
  color: #0f172a;
}

.om-compare-sub {
  font-size: 0.74rem;
  color: #64748b;
}

.om-compare-err {
  font-size: 0.8rem;
  color: #b91c1c;
}

.om-compare-table-wrap {
  width: 100%;
  overflow-x: auto;
}

.om-compare-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 0.78rem;
  background-color: #ffffff;
  border-radius: 8px;
  overflow: hidden;
}

.om-compare-table th,
.om-compare-table td {
  padding: 7px 9px;
  border-bottom: 1px solid #e2e8f0;
  text-align: left;
  white-space: nowrap;
}

.om-compare-table th {
  background-color: #f1f5f9;
  color: #475569;
  font-weight: 700;
}

.om-compare-table tbody tr {
  cursor: pointer;
  transition: background-color 0.12s ease;
}

.om-compare-table tbody tr:hover {
  background-color: #f0f9ff;
}

.om-compare-table tbody tr.active {
  background-color: #e0f2fe;
}

.om-cur-tag {
  margin-left: 5px;
  padding: 1px 6px;
  border-radius: 999px;
  background-color: #0284c7;
  color: #ffffff;
  font-size: 0.68rem;
  font-weight: 700;
}

.om-daily-cell {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
}

.om-daily-chip {
  padding: 1px 6px;
  border-radius: 5px;
  background-color: #f1f5f9;
  color: #334155;
  font-size: 0.72rem;
}

/* 4 模式逐 3 小時比對彈跳視窗 */
.om-modal-backdrop {
  position: fixed;
  inset: 0;
  z-index: 2500;
  background-color: rgba(15, 23, 42, 0.56);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 18px;
  box-sizing: border-box;
}

.om-modal-card {
  width: 100%;
  max-width: 980px;
  max-height: 88vh;
  background-color: #ffffff;
  border-radius: 14px;
  border: 1px solid #cbd5e1;
  box-shadow: 0 24px 48px rgba(15, 23, 42, 0.25);
  padding: 18px 20px;
  display: flex;
  flex-direction: column;
  gap: 12px;
  overflow: hidden;
  box-sizing: border-box;
}

.om-modal-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
  padding-bottom: 10px;
  border-bottom: 1px solid #e2e8f0;
}

.om-modal-title {
  margin: 0 0 3px;
  font-size: 1.08rem;
  font-weight: 800;
  color: #0f172a;
}

.om-modal-sub {
  margin: 0;
  font-size: 0.8rem;
  color: #64748b;
  line-height: 1.45;
}

.om-modal-loading {
  padding: 32px 16px;
  text-align: center;
  font-size: 0.9rem;
  color: #475569;
}

.om-summary-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 8px;
}

.om-sum-card {
  text-align: left;
  padding: 10px 11px;
  border-radius: 10px;
  border: 1px solid #e2e8f0;
  background-color: #f8fafc;
  cursor: pointer;
  display: flex;
  flex-direction: column;
  gap: 6px;
  transition: border-color 0.14s ease, background-color 0.14s ease;
}

.om-sum-card:hover {
  border-color: #7dd3fc;
  background-color: #f0f9ff;
}

.om-sum-card.active {
  border-color: #0284c7;
  background-color: #e0f2fe;
}

.om-sum-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  font-size: 0.84rem;
  color: #0f172a;
}

.om-sum-metrics {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 4px 8px;
  font-size: 0.74rem;
}

.om-sum-metrics > div {
  display: flex;
  flex-direction: column;
}

.om-sum-metrics span {
  color: #64748b;
  font-size: 0.69rem;
}

.om-sum-metrics strong {
  color: #0f172a;
  font-size: 0.78rem;
}

.om-modal-controls {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.om-metric-tabs,
.om-date-pills {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
}

.om-date-btn {
  padding: 4px 9px;
  border-radius: 7px;
  border: 1px solid #e2e8f0;
  background-color: #f8fafc;
  color: #475569;
  font-size: 0.75rem;
  font-weight: 600;
  cursor: pointer;
}

.om-date-btn.active {
  background-color: #0f172a;
  border-color: #0f172a;
  color: #ffffff;
}

.om-modal-table-wrap {
  flex: 1 1 auto;
  min-height: 0;
  overflow: auto;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
}

.om-3h-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 0.82rem;
}

.om-3h-table thead th {
  position: sticky;
  top: 0;
  z-index: 2;
  background-color: #f1f5f9;
  color: #334155;
  font-weight: 800;
  padding: 9px 10px;
  border-bottom: 1px solid #cbd5e1;
  text-align: center;
  white-space: nowrap;
}

.om-3h-table thead th.col-time {
  text-align: left;
  width: 100px;
}

.om-3h-table thead th.col-model {
  cursor: pointer;
}

.om-3h-table thead th.col-model:hover {
  background-color: #e0f2fe;
}

.om-3h-table thead th.col-model.active {
  background-color: #e0f2fe;
  color: #0369a1;
}

.om-day-divider td {
  background-color: #f8fafc;
  color: #0369a1;
  font-weight: 800;
  font-size: 0.78rem;
  padding: 6px 10px;
  border-top: 1px solid #cbd5e1;
  border-bottom: 1px solid #e2e8f0;
}

.col-time-cell {
  font-weight: 700;
  color: #334155;
  padding: 8px 10px;
  border-bottom: 1px solid #f1f5f9;
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
}

.om-3h-cell {
  text-align: center;
  padding: 8px 10px;
  border-bottom: 1px solid #f1f5f9;
  border-left: 1px solid #f1f5f9;
  color: #0f172a;
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
}

.om-3h-cell.col-active {
  background-color: #f8fcff;
}

.om-3h-cell.cell-light {
  background-color: #f0f9ff;
  color: #0369a1;
}

.om-3h-cell.cell-mod {
  background-color: #dbeafe;
  color: #1d4ed8;
}

.om-3h-cell.cell-heavy {
  background-color: #ffedd5;
  color: #c2410c;
}

.om-3h-cell.cell-wind {
  background-color: #fef3c7;
  color: #b45309;
}

.om-3h-cell.cell-fog {
  background-color: #e0f2fe;
  color: #0369a1;
}

.om-3h-cell.cell-cold {
  background-color: #eff6ff;
  color: #1d4ed8;
}

.val-zero {
  color: #94a3b8;
  font-weight: 500;
}

.cell-sub {
  margin-left: 4px;
  font-size: 0.73rem;
  color: #64748b;
}

.cell-tag-fog {
  margin-left: 4px;
  padding: 1px 5px;
  border-radius: 4px;
  background-color: #0284c7;
  color: #ffffff;
  font-size: 0.66rem;
  font-weight: 700;
}

.om-all-stack {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-size: 0.74rem;
  font-weight: 600;
}

.all-mm {
  font-weight: 700;
}

/* 戶外行前預報：推估海拔微調列 */
.ele-adjust-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 8px;
  padding: 7px 10px;
  border-radius: 9px;
  background-color: #f8fafc;
  border: 1px solid #e2e8f0;
}

.ele-input-wrap {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.ele-num-input {
  width: 78px;
  height: 28px;
  padding: 0 7px;
  border-radius: 7px;
  border: 1px solid #cbd5e1;
  background-color: #ffffff;
  color: #0f172a;
  font-size: 0.8rem;
  font-weight: 700;
  box-sizing: border-box;
}

.ele-num-input:focus {
  outline: none;
  border-color: #0284c7;
  box-shadow: 0 0 0 2px rgba(2, 132, 199, 0.14);
}

.ele-unit {
  font-size: 0.78rem;
  font-weight: 700;
  color: #64748b;
}

.ele-quick-pills {
  display: inline-flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px;
}

.ele-quick-btn {
  padding: 3px 8px;
  border-radius: 999px;
  border: 1px solid #cbd5e1;
  background-color: #ffffff;
  color: #475569;
  font-size: 0.73rem;
  font-weight: 600;
  cursor: pointer;
}

.ele-quick-btn:hover {
  background-color: #f1f5f9;
}

.ele-quick-btn.active {
  background-color: #0f766e;
  border-color: #0f766e;
  color: #ffffff;
}

.ele-reset-btn {
  padding: 3px 8px;
  border-radius: 999px;
  border: 1px solid #bae6fd;
  background-color: #f0f9ff;
  color: #0369a1;
  font-size: 0.73rem;
  font-weight: 700;
  cursor: pointer;
}

.ele-reset-btn:hover {
  background-color: #e0f2fe;
}

/* 彈窗標題右側與海拔層切換列 */
.om-modal-head-right {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-shrink: 0;
}

.om-modal-controls-stack {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.om-level-bar {
  display: inline-flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px;
}

.om-level-btn {
  padding: 4px 8px;
  border-radius: 7px;
  border: 1px solid #cbd5e1;
  background-color: #ffffff;
  color: #334155;
  font-size: 0.74rem;
  font-weight: 700;
  cursor: pointer;
}

.om-level-btn:hover {
  background-color: #f1f5f9;
}

.om-level-btn.active {
  background-color: #0f766e;
  border-color: #0f766e;
  color: #ffffff;
}

.col-model-static {
  text-align: center;
}

.th-model-name {
  font-size: 0.84rem;
  font-weight: 800;
  color: #0f172a;
}

.th-model-total {
  margin-top: 2px;
  font-size: 0.71rem;
  font-weight: 600;
  color: #0369a1;
}

/* 滑鼠移過去整列反藍高亮，方便橫向對照 4 個模式 */
.om-3h-table tbody tr.om-data-row:hover td {
  background-color: #dbeafe !important;
}

.om-3h-table tbody tr.om-data-row:hover td.col-time-cell {
  color: #1d4ed8;
}

.fc-week-section-label {
  margin-top: 6px;
  padding: 6px 10px;
  border-radius: 7px;
  background-color: #f1f5f9;
  color: #475569;
  font-size: 0.76rem;
  font-weight: 700;
}

@media (max-width: 760px) {
  .om-summary-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .om-modal-card {
    padding: 14px 12px;
    max-height: 92vh;
  }
  .om-all-stack {
    flex-direction: column;
    gap: 2px;
  }
}

@media (max-width: 640px) {
  .windy-moisture-frame {
    height: 430px;
  }
  .moisture-ctrl-right {
    margin-left: 0;
  }
  .om-compare-btn {
    margin-left: 0;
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

/* ===== 個人天氣快照：右側固定垂直功能列 ===== */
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
  transition: background-color 0.15s ease, border-color 0.15s ease, color 0.15s ease,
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

.toolbar-history {
  background-color: #f1f5f9;
  color: #0f172a;
  border-color: #cbd5e1;
}

.toolbar-history:hover:not(:disabled) {
  background-color: #e2e8f0;
}

.toolbar-back {
  background-color: #fffbeb;
  color: #92400e;
  border-color: #fde68a;
}

.toolbar-back:hover:not(:disabled) {
  background-color: #fef3c7;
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
  background-color: #0284c7;
  color: #ffffff;
  font-size: 0.68rem;
  font-weight: 700;
  line-height: 14px;
  text-align: center;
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
  transition: opacity 0.15s ease, transform 0.15s ease;
  box-shadow: 0 4px 12px rgba(15, 23, 42, 0.2);
}

.toolbar-btn:hover .toolbar-tooltip,
.toolbar-btn:focus-visible .toolbar-tooltip {
  opacity: 1;
  transform: translateY(-50%) translateX(0);
}

/* ===== 歷史快照還原橫幅、圖庫與復盤筆記 ===== */
.snap-replay-shell {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.snap-replay-banner {
  background: #eff6ff;
  border: 1.5px solid #93c5fd;
  border-radius: 12px;
  padding: 12px 16px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.snap-replay-info {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  font-size: 0.86rem;
}

.snap-replay-pill {
  background: #0284c7;
  color: #ffffff;
  padding: 2px 9px;
  border-radius: 999px;
  font-size: 0.76rem;
  font-weight: 700;
}

.snap-stage-chip {
  background: #f5f3ff;
  color: #6d28d9;
  border: 1px solid #ddd6fe;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 0.74rem;
  font-weight: 700;
}

.snap-replay-title {
  color: #0f172a;
  font-size: 0.94rem;
}

.snap-replay-time {
  color: #475569;
  font-size: 0.8rem;
}

.snap-exit-btn {
  padding: 6px 12px;
  border-radius: 8px;
  border: 1px solid #0284c7;
  background: #ffffff;
  color: #0369a1;
  font-size: 0.82rem;
  font-weight: 700;
  cursor: pointer;
}

.snap-exit-btn:hover {
  background: #f0f9ff;
}

.snap-charts-card,
.snap-review-card {
  background: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  padding: 14px 16px;
}

.snap-card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  margin-bottom: 10px;
  font-size: 0.86rem;
  color: #334155;
}

.snap-charts-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(175px, 1fr));
  gap: 10px;
}

.snap-chart-item {
  padding: 6px;
  border-radius: 10px;
  border: 1px solid #e2e8f0;
  background: #f8fafc;
  cursor: pointer;
  text-align: left;
  display: flex;
  flex-direction: column;
  gap: 6px;
  transition: border-color 0.15s ease, transform 0.12s ease;
}

.snap-chart-item:hover {
  border-color: #0284c7;
  transform: translateY(-1px);
}

.snap-chart-thumb {
  width: 100%;
  height: 115px;
  object-fit: cover;
  border-radius: 7px;
  background: #ffffff;
  border: 1px solid #e2e8f0;
}

.snap-chart-meta {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.snap-chart-title {
  font-size: 0.78rem;
  font-weight: 700;
  color: #0f172a;
}

.snap-chart-issued {
  font-size: 0.7rem;
  color: #64748b;
}

.snap-review-textarea {
  width: 100%;
  box-sizing: border-box;
  padding: 9px 11px;
  border-radius: 9px;
  border: 1px solid #cbd5e1;
  font-size: 0.86rem;
  line-height: 1.5;
  color: #0f172a;
  resize: vertical;
  outline: none;
}

.snap-review-textarea:focus {
  border-color: #0284c7;
  box-shadow: 0 0 0 3px rgba(2, 132, 199, 0.12);
}

.snap-save-note-btn {
  padding: 5px 12px;
  border-radius: 8px;
  border: none;
  background: #0284c7;
  color: #ffffff;
  font-size: 0.8rem;
  font-weight: 700;
  cursor: pointer;
}

.snap-save-note-btn:hover:not(:disabled) {
  background: #0369a1;
}

.snap-save-note-btn:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}

/* ===== 快照儲存 & 歷史列表彈窗 ===== */
.snap-modal-backdrop {
  position: fixed;
  inset: 0;
  z-index: 2550;
  background: rgba(15, 23, 42, 0.52);
  backdrop-filter: blur(2px);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 16px;
}

.snap-modal-card {
  width: 100%;
  max-width: 760px;
  max-height: 90vh;
  background: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 14px;
  box-shadow: 0 20px 50px rgba(15, 23, 42, 0.24);
  padding: 18px 20px;
  display: flex;
  flex-direction: column;
  gap: 12px;
  overflow: hidden;
  color: #0f172a;
}

.snap-list-modal {
  max-width: 740px;
}

.snap-modal-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
}

.snap-modal-title {
  margin: 0;
  font-size: 1.06rem;
  font-weight: 800;
}

.snap-modal-sub {
  margin: 4px 0 0;
  font-size: 0.8rem;
  color: #64748b;
  line-height: 1.45;
}

.snap-quota-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 8px 12px;
  border-radius: 9px;
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  font-size: 0.82rem;
  color: #334155;
}

.snap-link-btn {
  border: none;
  background: transparent;
  color: #dc2626;
  font-size: 0.8rem;
  font-weight: 700;
  cursor: pointer;
}

.snap-point-summary {
  padding: 9px 12px;
  border-radius: 9px;
  background: #f0f9ff;
  border: 1px solid #bae6fd;
  color: #0c4a6e;
  font-size: 0.81rem;
  line-height: 1.5;
}

.snap-point-summary.muted {
  background: #f8fafc;
  border-color: #e2e8f0;
  color: #475569;
}

.snap-error-banner {
  margin: 0;
  padding: 8px 12px;
  border-radius: 8px;
  background: #fef2f2;
  border: 1px solid #fecaca;
  color: #b91c1c;
  font-size: 0.82rem;
}

.snap-form-body,
.snap-list-body {
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding-right: 2px;
}

.snap-field {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.snap-label-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.snap-label {
  font-size: 0.82rem;
  font-weight: 700;
  color: #334155;
}

.snap-label-hint {
  font-size: 0.74rem;
  color: #64748b;
}

.snap-input,
.snap-textarea {
  width: 100%;
  box-sizing: border-box;
  padding: 8px 11px;
  border-radius: 9px;
  border: 1px solid #cbd5e1;
  font-size: 0.86rem;
  color: #0f172a;
  outline: none;
}

.snap-input:focus,
.snap-textarea:focus {
  border-color: #0284c7;
  box-shadow: 0 0 0 3px rgba(2, 132, 199, 0.12);
}

.snap-chart-quick-actions {
  display: flex;
  align-items: center;
  gap: 6px;
}

.snap-mini-btn {
  padding: 3px 9px;
  border-radius: 6px;
  border: 1px solid #cbd5e1;
  background: #ffffff;
  color: #475569;
  font-size: 0.74rem;
  font-weight: 600;
  cursor: pointer;
}

.snap-mini-btn:hover:not(:disabled) {
  border-color: #0284c7;
  color: #0369a1;
  background: #f0f9ff;
}

.snap-chart-groups {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.snap-chart-group {
  padding: 10px 11px;
  border-radius: 10px;
  border: 1px solid #e2e8f0;
  background: #f8fafc;
}

.snap-chart-group-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 7px;
}

.snap-chart-group-title {
  font-size: 0.78rem;
  font-weight: 700;
  color: #334155;
}

.snap-group-toggle-btn {
  padding: 2px 8px;
  border-radius: 6px;
  border: 1px solid #cbd5e1;
  background: #ffffff;
  color: #0369a1;
  font-size: 0.72rem;
  font-weight: 600;
  cursor: pointer;
}

.snap-group-toggle-btn:hover:not(:disabled) {
  border-color: #0284c7;
  background: #f0f9ff;
}

.snap-chart-picker {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(175px, 1fr));
  gap: 6px;
}

.snap-chart-check {
  display: flex;
  align-items: center;
  gap: 7px;
  padding: 6px 9px;
  border-radius: 8px;
  border: 1px solid #e2e8f0;
  background: #ffffff;
  font-size: 0.8rem;
  color: #334155;
  cursor: pointer;
}

.snap-chart-check.checked {
  background: #f0f9ff;
  border-color: #0284c7;
  color: #0369a1;
  font-weight: 700;
}

.snap-chart-note {
  margin: 4px 0 0;
  font-size: 0.75rem;
  color: #64748b;
  line-height: 1.5;
}

.snap-modal-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding-top: 8px;
  border-top: 1px solid #e2e8f0;
}

.snap-progress-text {
  font-size: 0.78rem;
  color: #0369a1;
  font-weight: 600;
}

.snap-foot-btns {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-left: auto;
}

.snap-btn-primary,
.snap-btn-outline,
.snap-btn-danger {
  padding: 7px 14px;
  border-radius: 8px;
  font-size: 0.84rem;
  font-weight: 700;
  cursor: pointer;
  border: 1px solid transparent;
}

.snap-btn-sm {
  padding: 6px 12px;
  font-size: 0.8rem;
  white-space: nowrap;
}

.snap-btn-xs {
  padding: 5px 10px;
  font-size: 0.76rem;
}

.snap-btn-primary {
  background: #0284c7;
  color: #ffffff;
}

.snap-btn-primary:hover:not(:disabled) {
  background: #0369a1;
}

.snap-btn-primary:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}

.snap-btn-outline {
  background: #ffffff;
  color: #334155;
  border-color: #cbd5e1;
}

.snap-btn-danger {
  background: #ffffff;
  color: #dc2626;
  border-color: #fecaca;
}

.snap-btn-danger:hover {
  background: #fef2f2;
}

.snap-list-toolbar {
  display: flex;
  gap: 8px;
  align-items: center;
}

.snap-empty {
  text-align: center;
  padding: 28px 16px;
  color: #64748b;
  font-size: 0.86rem;
}

.snap-items-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.snap-item-card {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 11px 13px;
  border-radius: 10px;
  border: 1px solid #e2e8f0;
  background: #f8fafc;
}

.snap-item-card.active {
  background: #f0f9ff;
  border-color: #0284c7;
}

.snap-item-main {
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.snap-item-top {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

.snap-item-title {
  font-size: 0.9rem;
  color: #0f172a;
}

.snap-item-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  font-size: 0.76rem;
  color: #64748b;
}

.snap-item-note {
  font-size: 0.79rem;
  color: #334155;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  max-width: 480px;
}

.snap-item-actions {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
}

/* 底部深色浮動小提示 */
.wx-toast {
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
  font-size: 0.86rem;
  font-weight: 600;
}

.wx-toast-close {
  border: none;
  background: transparent;
  color: #94a3b8;
  cursor: pointer;
}

.wx-toast-fade-enter-active,
.wx-toast-fade-leave-active {
  transition: opacity 0.2s ease, transform 0.2s ease;
}

.wx-toast-fade-enter-from,
.wx-toast-fade-leave-to {
  opacity: 0;
  transform: translate(-50%, 14px);
}

@media (max-width: 640px) {
  .weather-page {
    padding: 16px 12px 84px;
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
    max-width: 96px;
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
  .wx-toast {
    bottom: 72px;
  }
  .snap-item-card {
    flex-direction: column;
    align-items: flex-start;
  }
}

/* ===== 降雪／雨夾雪／高空低溫與全台雪線（0°C 線）樣式 ===== */
.val-ice {
  color: #0369a1;
}

.brief-snow-inline {
  font-size: 0.86rem;
  font-weight: 700;
  color: #0284c7;
  margin-left: 2px;
}

.expert-tip.tip-snow {
  background: #e0f2fe;
  border-left-color: #0284c7;
  color: #0c4a6e;
}

.fc-row-snow {
  background: linear-gradient(90deg, rgba(224, 242, 254, 0.55), rgba(240, 249, 255, 0.25));
}

.snow-chip,
.sleet-chip,
.freeze-chip {
  display: inline-block;
  font-style: normal;
  font-size: 0.68rem;
  font-weight: 700;
  padding: 1px 6px;
  border-radius: 999px;
  margin-left: 4px;
  vertical-align: middle;
  white-space: nowrap;
}

.snow-chip {
  background: #e0f2fe;
  color: #0369a1;
  border: 1px solid #bae6fd;
}

.sleet-chip {
  background: #eff6ff;
  color: #1d4ed8;
  border: 1px solid #bfdbfe;
}

.freeze-chip {
  background: #f0f9ff;
  color: #0e7490;
  border: 1px solid #a5f3fc;
}

.upper-t-chip {
  display: inline-block;
  font-size: 0.65rem;
  font-weight: 700;
  color: #0369a1;
  background: #e0f2fe;
  padding: 1px 5px;
  border-radius: 4px;
  line-height: 1.25;
  white-space: nowrap;
}

.fcr-snow {
  font-size: 0.72rem;
  font-weight: 700;
  color: #0369a1;
  background: #e0f2fe;
  padding: 1px 5px;
  border-radius: 999px;
  white-space: nowrap;
}

.pop-bar-fill.snow {
  background: linear-gradient(90deg, #38bdf8, #0284c7);
}

.cell-snow {
  background: #f0f9ff;
}

.cell-snow-heavy {
  background: #e0f2fe;
}

.cell-snow-tag {
  display: inline-block;
  font-size: 0.68rem;
  font-weight: 700;
  color: #0369a1;
  margin-left: 4px;
}

/* 全台雪線／0°C 線面板（中央氣象署溫度圖與可能降雪／結冰山區區塊） */
.snowline-cwa-section,
.snowline-peaks-section {
  border-top: 1px solid #e2e8f0;
  margin-top: 16px;
  padding-top: 16px;
}

.snowline-head-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 10px;
}

.snowline-sec-title {
  display: block;
  font-size: 0.96rem;
  color: #0f172a;
}

.snowline-sec-sub {
  display: block;
  font-size: 0.76rem;
  color: #64748b;
  margin-top: 2px;
}

.snowline-head-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.snowline-model-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-bottom: 12px;
}

.snowline-empty-box {
  background: #f8fafc;
  border: 1px dashed #cbd5e1;
  border-radius: 10px;
  padding: 14px;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  font-size: 0.84rem;
  color: #475569;
  margin-bottom: 12px;
}

.snowline-summary-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
  margin-bottom: 14px;
}

.snowline-stat-card {
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  padding: 12px 14px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.snowline-stat-label {
  font-size: 0.76rem;
  font-weight: 600;
  color: #64748b;
}

.snowline-stat-val {
  font-size: 1.24rem;
  font-weight: 800;
  color: #0f172a;
  line-height: 1.2;
}

.snowline-stat-sub {
  font-size: 0.76rem;
  color: #475569;
}

.snowline-peaks-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(235px, 1fr));
  gap: 10px;
  margin-bottom: 16px;
}

.snow-peak-card {
  background: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  padding: 12px;
  cursor: pointer;
  transition: border-color 0.15s ease, box-shadow 0.15s ease, transform 0.12s ease;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.snow-peak-card:hover {
  border-color: #7dd3fc;
  box-shadow: 0 4px 12px rgba(2, 132, 199, 0.08);
}

.snow-peak-card.active {
  border-color: #0284c7;
  box-shadow: 0 0 0 2px rgba(2, 132, 199, 0.18);
  background: #f8fcff;
}

.snow-peak-card.is-snow {
  border-color: #38bdf8;
}

.snow-peak-top {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 6px;
}

.snow-peak-name {
  font-size: 0.94rem;
  font-weight: 700;
  color: #0f172a;
  margin-right: 5px;
}

.snow-peak-ele {
  font-size: 0.76rem;
  font-weight: 600;
  color: #64748b;
}

.snow-peak-region {
  font-size: 0.74rem;
  color: #64748b;
  margin-top: -4px;
}

.snow-risk-badge {
  font-size: 0.7rem;
  font-weight: 700;
  padding: 2px 7px;
  border-radius: 999px;
  white-space: nowrap;
}

.snow-risk-snow {
  background: #e0f2fe;
  color: #0369a1;
  border: 1px solid #7dd3fc;
}

.snow-risk-sleet {
  background: #eff6ff;
  color: #1d4ed8;
  border: 1px solid #bfdbfe;
}

.snow-risk-frost {
  background: #ecfeff;
  color: #0e7490;
  border: 1px solid #a5f3fc;
}

.snow-risk-none {
  background: #f1f5f9;
  color: #64748b;
}

.snow-peak-metrics {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 6px;
  background: #f8fafc;
  border-radius: 8px;
  padding: 7px 8px;
}

.snow-metric-cell {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.snow-metric-cell span {
  font-size: 0.68rem;
  color: #64748b;
}

.snow-metric-cell strong {
  font-size: 0.84rem;
  font-weight: 700;
  color: #0f172a;
}

.snow-peak-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding-top: 2px;
}

.snow-peak-time {
  font-size: 0.72rem;
  color: #64748b;
}

.snow-jump-btn {
  border: 1px solid #bae6fd;
  background: #f0f9ff;
  color: #0369a1;
  border-radius: 7px;
  padding: 3px 8px;
  font-size: 0.74rem;
  font-weight: 700;
  cursor: pointer;
}

.snow-jump-btn:hover {
  background: #e0f2fe;
}

/* 72h 0°C 雪線趨勢圖 */
.snow-trend-card {
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  padding: 14px;
  margin-bottom: 16px;
}

.snow-trend-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 12px;
}

.snow-trend-head strong {
  display: block;
  font-size: 0.94rem;
  color: #0f172a;
}

.snow-trend-sub {
  display: block;
  font-size: 0.76rem;
  color: #64748b;
  margin-top: 2px;
}

.snow-chart-shell {
  display: flex;
  align-items: stretch;
  gap: 8px;
  overflow-x: auto;
  padding-bottom: 4px;
}

.snow-chart-yaxis {
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  font-size: 0.68rem;
  color: #64748b;
  height: 150px;
  padding-top: 16px;
  flex-shrink: 0;
  text-align: right;
}

.snow-chart-stage {
  position: relative;
  flex: 1;
  min-width: 560px;
  padding-top: 16px;
}

.snow-ref-overlay {
  position: absolute;
  top: 16px;
  left: 0;
  right: 0;
  height: 134px;
  pointer-events: none;
  z-index: 2;
}

.snow-peak-ref-line {
  position: absolute;
  left: 0;
  right: 0;
  border-top: 2px dashed #0284c7;
  pointer-events: none;
}

.snow-peak-ref-line span {
  position: absolute;
  right: 4px;
  top: -18px;
  font-size: 0.68rem;
  font-weight: 700;
  color: #0369a1;
  background: rgba(240, 249, 255, 0.92);
  padding: 1px 6px;
  border-radius: 4px;
}

.snow-bars-row {
  display: grid;
  grid-template-columns: repeat(24, minmax(18px, 1fr));
  gap: 4px;
  align-items: end;
}

.snow-bar-col {
  display: flex;
  flex-direction: column;
  align-items: center;
  position: relative;
}

.snow-bar-flake {
  position: absolute;
  top: -16px;
  font-size: 0.72rem;
  line-height: 1;
}

.snow-bar-track {
  width: 100%;
  height: 134px;
  background: #e2e8f0;
  border-radius: 4px 4px 2px 2px;
  display: flex;
  align-items: flex-end;
  overflow: hidden;
}

.snow-bar-fill {
  width: 100%;
  background: #94a3b8;
  border-radius: 4px 4px 0 0;
  transition: height 0.2s ease;
}

.snow-bar-fill.is-freezing {
  background: #38bdf8;
}

.snow-bar-fill.is-snowing {
  background: linear-gradient(180deg, #0284c7, #38bdf8);
}

.snow-bar-fz {
  font-size: 0.62rem;
  color: #475569;
  margin-top: 3px;
  line-height: 1;
}

.snow-bar-time {
  font-size: 0.64rem;
  color: #64748b;
  height: 12px;
  line-height: 12px;
  margin-top: 2px;
}

.snow-bar-day {
  font-size: 0.62rem;
  font-weight: 700;
  color: #0369a1;
  white-space: nowrap;
  margin-top: 1px;
}

@media (max-width: 640px) {
  .snowline-summary-grid {
    grid-template-columns: 1fr;
  }
  .snowline-peaks-grid {
    grid-template-columns: 1fr;
  }
  .snow-peak-metrics {
    padding: 6px;
  }
}

/* ===== 頂部精簡「即時觀測站」實況卡 ===== */
.live-obs-card {
  background: #ffffff;
  border: 1px solid #cbd5e1;
  border-left: 4px solid #0284c7;
  border-radius: 12px;
  padding: 12px 14px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.live-obs-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 6px 10px;
}

.live-obs-title-wrap {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  min-width: 0;
}

.live-obs-pill {
  font-size: 0.7rem;
  font-weight: 800;
  color: #0369a1;
  background: #e0f2fe;
  padding: 2px 7px;
  border-radius: 999px;
  white-space: nowrap;
}

.live-obs-name-btn {
  border: none;
  background: transparent;
  padding: 0;
  font-size: 0.92rem;
  font-weight: 800;
  color: #0f172a;
  cursor: pointer;
  text-decoration: underline;
  text-decoration-color: #cbd5e1;
  text-underline-offset: 2px;
}

.live-obs-name-btn:hover {
  color: #0284c7;
  text-decoration-color: #0284c7;
}

.live-obs-loc {
  font-size: 0.74rem;
  color: #64748b;
}

.live-obs-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.live-obs-time {
  font-size: 0.72rem;
  color: #64748b;
  white-space: nowrap;
}

.live-obs-toggle-btn {
  border: 1px solid #cbd5e1;
  background: #f8fafc;
  color: #334155;
  border-radius: 7px;
  padding: 2px 8px;
  font-size: 0.73rem;
  font-weight: 700;
  cursor: pointer;
  white-space: nowrap;
}

.live-obs-toggle-btn:hover {
  border-color: #0284c7;
  color: #0369a1;
  background: #f0f9ff;
}

.live-obs-empty {
  font-size: 0.82rem;
  color: #64748b;
}

.live-obs-metrics {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px;
}

.live-obs-metric {
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 9px;
  padding: 8px 10px;
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.live-obs-label {
  font-size: 0.7rem;
  font-weight: 600;
  color: #64748b;
}

.live-obs-val {
  font-size: 1rem;
  font-weight: 800;
  color: #0f172a;
  line-height: 1.25;
  word-break: break-word;
}

.live-obs-sub {
  font-size: 0.71rem;
  color: #475569;
}

.live-obs-more {
  border-top: 1px dashed #e2e8f0;
  padding-top: 8px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.live-obs-more-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 6px 10px;
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  padding: 6px 10px;
  font-size: 0.8rem;
  cursor: pointer;
}

.live-obs-more-row:hover {
  border-color: #7dd3fc;
  background: #f0f9ff;
}

.live-obs-more-left,
.live-obs-more-right {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

.live-obs-more-sub {
  font-size: 0.72rem;
  color: #64748b;
}

.live-obs-more-wx {
  font-size: 0.75rem;
  color: #334155;
}

.live-obs-more-rain {
  font-size: 0.74rem;
  font-weight: 700;
  color: #0369a1;
}

@media (max-width: 640px) {
  .live-obs-card {
    padding: 10px 12px;
  }
  .live-obs-metrics {
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 6px;
  }
  .live-obs-metric {
    padding: 7px 7px;
  }
  .live-obs-val {
    font-size: 0.9rem;
  }
}
</style>
