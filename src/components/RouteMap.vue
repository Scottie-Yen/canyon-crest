<script setup>
import { ref, onMounted, onBeforeUnmount, watch } from "vue";
import L from "leaflet";
import "leaflet/dist/leaflet.css";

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
  isEditingTrack: {
    type: Boolean,
    default: false
  },
  editTool: {
    type: String,
    default: "trim"
  },
  trimSelection: {
    type: Array,
    default: () => []
  },
  trimRange: {
    type: Array,
    default: () => []
  }
});

const emit = defineEmits([
  "select-point",
  "select-trim-point",
  "extend-track",
  "view-annotation",
  "view-waypoint",
  "delete-annotation"
]);

const mapContainer = ref(null);
let mapInstance = null;
let routeLayerGroup = null;
let waypointLayerGroup = null;
let annotationLayerGroup = null;
let resizeObserver = null;
let trimPreviewLayerGroup = null;

function escapeHtml(str) {
  return String(str || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function createPinIcon(bgColor, label = "") {
  return L.divIcon({
    className: "custom-map-pin",
    html: `<div style="
      transform: translate(-50%, -50%);
      width: max-content;
      background-color: ${bgColor};
      color: #ffffff;
      border: 2px solid #ffffff;
      border-radius: 999px;
      min-width: 24px;
      height: 24px;
      padding: 0 7px;
      font-size: 11px;
      font-weight: 700;
      display: flex;
      align-items: center;
      justify-content: center;
      box-shadow: 0 2px 6px rgba(0,0,0,0.35);
      white-space: nowrap;
    ">${label}</div>`,
    iconSize: [0, 0],
    iconAnchor: [0, 0]
  });
}

// 找出距離地圖點擊處最近的 GPX 軌跡點（用以對齊下方高度圖位置）
function findNearestPoint(latlng) {
  let closest = props.points[0];
  let minDist = Infinity;
  for (const pt of props.points) {
    const d = Math.hypot(pt.lat - latlng.lat, pt.lon - latlng.lng);
    if (d < minDist) {
      minDist = d;
      closest = pt;
    }
  }
  return closest;
}

function projectToSegment(latlng, ptA, ptB) {
  const cosLat = Math.cos((((ptA.lat + ptB.lat) / 2) * Math.PI) / 180);
  const mPerDegLat = 111320;
  const mPerDegLon = 111320 * cosLat;

  const ax = 0;
  const ay = 0;
  const bx = (ptB.lon - ptA.lon) * mPerDegLon;
  const by = (ptB.lat - ptA.lat) * mPerDegLat;
  const px = (latlng.lng - ptA.lon) * mPerDegLon;
  const py = (latlng.lat - ptA.lat) * mPerDegLat;

  const lenSq = (bx - ax) * (bx - ax) + (by - ay) * (by - ay);
  const t =
    lenSq === 0
      ? 0
      : Math.max(0, Math.min(1, ((px - ax) * bx + (py - ay) * by) / lenSq));

  const projLat = ptA.lat + t * (ptB.lat - ptA.lat);
  const projLon = ptA.lon + t * (ptB.lon - ptA.lon);
  const meters = mapInstance
    ? mapInstance.distance([latlng.lat, latlng.lng], [projLat, projLon])
    : 0;

  return { meters, t, lat: projLat, lon: projLon };
}

function findSnappedTrackPoint(latlng, maxSnapMeters = 50) {
  if (!props.points || props.points.length === 0) return null;

  if (props.points.length === 1) {
    const only = props.points[0];
    const meters = mapInstance
      ? mapInstance.distance([latlng.lat, latlng.lng], [only.lat, only.lon])
      : 0;
    if (meters > maxSnapMeters) return null;
    return {
      index: only.index,
      lat: only.lat,
      lon: only.lon,
      ele: only.ele,
      distanceKm: only.distanceKm
    };
  }

  let best = null;
  for (let i = 0; i < props.points.length - 1; i++) {
    const ptA = props.points[i];
    const ptB = props.points[i + 1];
    const res = projectToSegment(latlng, ptA, ptB);
    if (!best || res.meters < best.meters) {
      const targetIdx = res.t < 0.5 ? ptA.index : ptB.index;
      const basePt = props.points[targetIdx] || ptA;
      const interpEle =
        ptA.ele !== undefined && ptB.ele !== undefined
          ? Math.round((ptA.ele + res.t * (ptB.ele - ptA.ele)) * 10) / 10
          : basePt.ele;
      const interpDist =
        Math.round(
          (ptA.distanceKm + res.t * (ptB.distanceKm - ptA.distanceKm)) * 1000
        ) / 1000;

      best = {
        meters: res.meters,
        index: targetIdx,
        lat: res.lat,
        lon: res.lon,
        ele: interpEle,
        distanceKm: interpDist
      };
    }
  }

  if (!best || best.meters > maxSnapMeters) return null;
  return best;
}

function renderRoute() {
  if (!mapInstance || !routeLayerGroup) return;
  routeLayerGroup.clearLayers();

  if (!props.points || props.points.length === 0) return;

  const latLngs = props.points.map((p) => [p.lat, p.lon]);

  const polyline = L.polyline(latLngs, {
    color: "#ef4444",
    weight: 4.5,
    opacity: 0.9
  }).addTo(routeLayerGroup);

  const startPt = props.points[0];
  const endPt = props.points[props.points.length - 1];

  L.marker([startPt.lat, startPt.lon], { icon: createPinIcon("#16a34a", "起") })
    .bindPopup(`<strong>起點</strong><br>海拔：${startPt.ele} m`)
    .addTo(routeLayerGroup);

  L.marker([endPt.lat, endPt.lon], { icon: createPinIcon("#dc2626", "終") })
    .bindPopup(
      `<strong>終點</strong><br>里程：${endPt.distanceKm} km｜海拔：${endPt.ele} m`
    )
    .addTo(routeLayerGroup);

  if (!props.isEditingTrack) {
    mapInstance.fitBounds(polyline.getBounds(), { padding: [36, 36] });
  }
}

function renderWaypoints() {
  if (!mapInstance || !waypointLayerGroup) return;
  waypointLayerGroup.clearLayers();

  (props.waypoints || []).forEach((wpt) => {
    const isFocused = props.focusedPointIndex === wpt.pointIndex;
    const imgCount = Array.isArray(wpt.images) ? wpt.images.length : 0;
    const pinLabel = imgCount > 0 ? `📍 📷${imgCount}` : "📍";

    const marker = L.marker([wpt.lat, wpt.lon], {
      icon: createPinIcon(isFocused ? "#0284c7" : "#2563eb", pinLabel),
      zIndexOffset: isFocused ? 450 : 50
    }).addTo(waypointLayerGroup);

    const firstImgHtml =
      imgCount > 0
        ? `<div style="position:relative;margin-top:6px;">
             <img src="${wpt.images[0]}" style="width:160px;height:100px;object-fit:cover;border-radius:6px;display:block;" />
             ${
               imgCount > 1
                 ? `<span style="position:absolute;right:6px;bottom:6px;background:rgba(15,23,42,0.75);color:#fff;font-size:10px;padding:1px 6px;border-radius:999px;">+${imgCount - 1} 張</span>`
                 : ""
             }
           </div>`
        : "";

    const previewText = wpt.text
      ? `<div style="margin-top:4px;max-width:170px;white-space:normal;color:#1e293b;">${escapeHtml(
          wpt.text.slice(0, 40)
        )}${wpt.text.length > 40 ? "..." : ""}</div>`
      : "";

    marker.bindTooltip(
      `<div style="font-size:12px;line-height:1.4;">
         <strong style="color:#2563eb;">📍 ${escapeHtml(wpt.name)}</strong>
         ${
           wpt.ele !== null && wpt.ele !== undefined
             ? `<div style="font-size:11px;color:#475569;">海拔：${wpt.ele} m</div>`
             : ""
         }
         ${previewText}
         ${firstImgHtml}
         <div style="margin-top:4px;font-size:11px;color:#64748b;">點擊檢視、編輯或刪除</div>
       </div>`,
      { direction: "top", offset: [0, -14], opacity: 0.96 }
    );

    marker.on("click", (e) => {
      L.DomEvent.stopPropagation(e);
      emit("view-waypoint", wpt);
    });
  });
}

function renderAnnotations() {
  if (!mapInstance || !annotationLayerGroup) return;
  annotationLayerGroup.clearLayers();

  props.annotations.forEach((note, idx) => {
    const isFocused = props.focusedPointIndex === note.pointIndex;
    const imgCount = Array.isArray(note.images) ? note.images.length : 0;
    const pinLabel = imgCount > 0 ? `#${idx + 1} 📷${imgCount}` : `#${idx + 1}`;

    const marker = L.marker([note.lat, note.lon], {
      icon: createPinIcon(isFocused ? "#0284c7" : "#ea580c", pinLabel),
      zIndexOffset: isFocused ? 500 : 100
    }).addTo(annotationLayerGroup);

    // 滑鼠懸停時直接預覽第一張照片縮圖與文字摘要
    const firstImgHtml =
      imgCount > 0
        ? `<div style="position:relative;margin-top:6px;">
             <img src="${note.images[0]}" style="width:160px;height:100px;object-fit:cover;border-radius:6px;display:block;" />
             ${
               imgCount > 1
                 ? `<span style="position:absolute;right:6px;bottom:6px;background:rgba(15,23,42,0.75);color:#fff;font-size:10px;padding:1px 6px;border-radius:999px;">+${imgCount - 1} 張</span>`
                 : ""
             }
           </div>`
        : "";

    const timeHtml = note.takenAt
      ? `<div style="margin-top:2px;font-size:11px;color:#0369a1;">🕒 ${escapeHtml(
          note.takenAt
        )}</div>`
      : "";

    const previewText = note.text
      ? `<div style="margin-top:4px;max-width:170px;white-space:normal;color:#1e293b;">${escapeHtml(
          note.text.slice(0, 40)
        )}${note.text.length > 40 ? "..." : ""}</div>`
      : "";

    const noteTitle = note.name
      ? escapeHtml(note.name)
      : `自訂標註 #${idx + 1}`;

    marker.bindTooltip(
      `<div style="font-size:12px;line-height:1.4;">
         <strong style="color:#ea580c;">${noteTitle}</strong>
         ${timeHtml}
         ${previewText}
         ${firstImgHtml}
         <div style="margin-top:4px;font-size:11px;color:#64748b;">點擊檢視、編輯或刪除</div>
       </div>`,
      { direction: "top", offset: [0, -14], opacity: 0.96 }
    );

    marker.on("click", (e) => {
      L.DomEvent.stopPropagation(e);
      emit("view-annotation", note);
    });
  });
}

function renderTrimPreview() {
  if (!mapInstance || !trimPreviewLayerGroup) return;
  trimPreviewLayerGroup.clearLayers();

  if (!props.isEditingTrack || !Array.isArray(props.trimRange)) return;

  const [rawA, rawB] = props.trimRange;
  const pts = props.points || [];
  if (rawA !== undefined && pts[rawA]) {
    L.circleMarker([pts[rawA].lat, pts[rawA].lon], {
      radius: 8,
      color: "#ffffff",
      weight: 2,
      fillColor: "#f59e0b",
      fillOpacity: 1
    })
      .bindTooltip(`剪除起點 #${rawA + 1}`)
      .addTo(trimPreviewLayerGroup);
  }

  if (rawA !== undefined && rawB !== undefined && pts[rawB]) {
    const start = Math.max(0, Math.min(rawA, rawB));
    const end = Math.min(pts.length - 1, Math.max(rawA, rawB));
    const sliceLatLngs = pts.slice(start, end + 1).map((p) => [p.lat, p.lon]);

    L.polyline(sliceLatLngs, {
      color: "#f59e0b",
      weight: 7,
      opacity: 0.9,
      dashArray: "8 6"
    }).addTo(trimPreviewLayerGroup);

    L.circleMarker([pts[rawB].lat, pts[rawB].lon], {
      radius: 8,
      color: "#ffffff",
      weight: 2,
      fillColor: "#dc2626",
      fillOpacity: 1
    })
      .bindTooltip(`剪除終點 #${rawB + 1}`)
      .addTo(trimPreviewLayerGroup);
  }
}

onMounted(() => {
  const rudyTopo = L.tileLayer(
    "https://tile.happyman.idv.tw/map/rudy/{z}/{x}/{y}.png",
    {
      maxZoom: 21,
      maxNativeZoom: 18,
      attribution: "圖磚：魯地圖 Taiwan Topo"
    }
  );

  const openTopo = L.tileLayer(
    "https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png",
    {
      maxZoom: 21,
      maxNativeZoom: 17,
      attribution:
        "Map data: © OpenStreetMap contributors, SRTM | Map style: © OpenTopoMap"
    }
  );

  const osmStandard = L.tileLayer(
    "https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png",
    {
      maxZoom: 21,
      maxNativeZoom: 19,
      attribution: "© OpenStreetMap contributors"
    }
  );

  mapInstance = L.map(mapContainer.value, {
    center: [24.623, 121.294],
    zoom: 14,
    maxZoom: 21,
    layers: [rudyTopo]
  });

  L.control
    .layers(
      {
        "魯地圖（台灣等高線）": rudyTopo,
        "OpenTopoMap（全球地形）": openTopo,
        "OpenStreetMap（標準街道）": osmStandard
      },
      null,
      { position: "topright" }
    )
    .addTo(mapInstance);

  L.control.scale({ imperial: false }).addTo(mapInstance);

  routeLayerGroup = L.layerGroup().addTo(mapInstance);
  waypointLayerGroup = L.layerGroup().addTo(mapInstance);
  annotationLayerGroup = L.layerGroup().addTo(mapInstance);
  trimPreviewLayerGroup = L.layerGroup().addTo(mapInstance);

  // 隨處點擊地圖任意位置，立即抓取該點實際經緯度並觸發新增視窗
  mapInstance.on("click", (e) => {
    if (!props.points || props.points.length === 0) return;

    if (props.isEditingTrack) {
      if (
        props.editTool === "extend-end" ||
        props.editTool === "extend-start"
      ) {
        emit("extend-track", {
          lat: e.latlng.lat,
          lon: e.latlng.lng
        });
        return;
      }

      const nearest = findNearestPoint(e.latlng);
      if (nearest) {
        emit("select-trim-point", nearest);
      }
      return;
    }

    // 一般模式：50 公尺內自動吸附到軌跡紅線上，超過則視為誤觸不開窗
    const snapped = findSnappedTrackPoint(e.latlng, 50);
    if (!snapped) return;

    emit("select-point", snapped);
  });

  if (typeof ResizeObserver !== "undefined" && mapContainer.value) {
    resizeObserver = new ResizeObserver(() => {
      if (mapInstance) {
        mapInstance.invalidateSize();
      }
    });
    resizeObserver.observe(mapContainer.value);
  }

  renderRoute();
  renderWaypoints();
  renderAnnotations();
});

onBeforeUnmount(() => {
  if (resizeObserver) {
    resizeObserver.disconnect();
    resizeObserver = null;
  }
  if (mapInstance) {
    mapInstance.remove();
  }
});

watch(() => props.points, renderRoute, { deep: true });
watch(() => [props.waypoints, props.focusedPointIndex], renderWaypoints, {
  deep: true
});
watch(() => [props.annotations, props.focusedPointIndex], renderAnnotations, {
  deep: true
});
watch(
  () => [props.isEditingTrack, props.trimRange, props.points],
  renderTrimPreview,
  { deep: true }
);
</script>

<template>
  <div class="map-card">
    <div class="map-card-header">
      <div>
        <h3 class="map-title">平面路線與等高線地形圖</h3>
        <p class="map-sub">
          支援滾輪縮放、右上角切換圖層；<strong>點擊地圖任意位置</strong>即可新增點位資訊
        </p>
      </div>
      <div class="legend">
        <span class="legend-item"><i class="dot green"></i>起點</span>
        <span class="legend-item"><i class="dot red"></i>終點</span>
        <span class="legend-item"><i class="dot blue"></i>GPX 航點</span>
        <span class="legend-item"><i class="dot orange"></i>自訂標註</span>
      </div>
    </div>

    <div ref="mapContainer" class="leaflet-canvas"></div>
  </div>
</template>

<style scoped>
.map-card {
  background-color: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  padding: 20px;
  box-shadow: 0 1px 3px rgba(15, 23, 42, 0.04);
}

.map-card-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  flex-wrap: wrap;
  gap: 12px;
  margin-bottom: 12px;
}

.map-title {
  font-size: 1.05rem;
  font-weight: 700;
  color: #0f172a;
}

.map-sub {
  font-size: 0.85rem;
  color: #64748b;
  margin-top: 2px;
}

.legend {
  display: flex;
  gap: 12px;
  font-size: 0.82rem;
  color: #475569;
  background-color: #f8fafc;
  padding: 6px 12px;
  border-radius: 8px;
  border: 1px solid #e2e8f0;
}

.legend-item {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}

.dot {
  width: 10px;
  height: 10px;
  border-radius: 50%;
  display: inline-block;
}

.dot.green {
  background-color: #16a34a;
}
.dot.red {
  background-color: #dc2626;
}
.dot.blue {
  background-color: #2563eb;
}
.dot.orange {
  background-color: #ea580c;
}

.leaflet-canvas {
  width: 100%;
  height: 420px;
  border-radius: 10px;
  border: 1px solid #cbd5e1;
  z-index: 1;
  cursor: crosshair;
}

@media (max-width: 768px) {
  .map-card {
    padding: 10px 8px;
  }

  .legend {
    width: 100%;
    justify-content: space-between;
    gap: 6px;
    padding: 5px 8px;
    font-size: 0.74rem;
  }

  .legend-item {
    white-space: nowrap;
  }

  .leaflet-canvas {
    height: 62vh;
    min-height: 440px;
  }
}
</style>
