<script setup>
import { ref, onMounted, onBeforeUnmount, watch } from 'vue'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'

const props = defineProps({
  points: {
    type: Array,
    required: true,
  },
  waypoints: {
    type: Array,
    default: () => [],
  },
  annotations: {
    type: Array,
    default: () => [],
  },
  focusedPointIndex: {
    type: Number,
    default: null,
  },
  isEditingTrack: {
    type: Boolean,
    default: false,
  },
  editTool: {
    type: String,
    default: 'trim',
  },
  trimSelection: {
    type: Array,
    default: () => [],
  },
  trimRange: {
    type: Array,
    default: () => [],
  },
  overlayTracks: {
    type: Array,
    default: () => [],
  },
  showMainTrack: {
    type: Boolean,
    default: true,
  },
  mainTrackColor: {
    type: String,
    default: '#ef4444',
  },
  mainTrackName: {
    type: String,
    default: '',
  },
})

const emit = defineEmits([
  'select-point',
  'select-overlay-point',
  'select-trim-point',
  'extend-track',
  'view-annotation',
  'view-waypoint',
  'delete-annotation',
])

const mapContainer = ref(null)
let mapInstance = null
let routeLayerGroup = null
let overlayLayerGroup = null
let waypointLayerGroup = null
let annotationLayerGroup = null
let resizeObserver = null
let trimPreviewLayerGroup = null

function escapeHtml(str) {
  return String(str || '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
}

function createPinIcon(bgColor, label = '') {
  return L.divIcon({
    className: 'custom-map-pin',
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
    iconAnchor: [0, 0],
  })
}

// 找出距離地圖點擊處最近的 GPX 軌跡點（用以對齊下方高度圖位置）
function findNearestPoint(latlng) {
  let closest = props.points[0]
  let minDist = Infinity
  for (const pt of props.points) {
    const d = Math.hypot(pt.lat - latlng.lat, pt.lon - latlng.lng)
    if (d < minDist) {
      minDist = d
      closest = pt
    }
  }
  return closest
}

function projectToSegment(latlng, ptA, ptB) {
  const cosLat = Math.cos((((ptA.lat + ptB.lat) / 2) * Math.PI) / 180)
  const mPerDegLat = 111320
  const mPerDegLon = 111320 * cosLat

  const ax = 0
  const ay = 0
  const bx = (ptB.lon - ptA.lon) * mPerDegLon
  const by = (ptB.lat - ptA.lat) * mPerDegLat
  const px = (latlng.lng - ptA.lon) * mPerDegLon
  const py = (latlng.lat - ptA.lat) * mPerDegLat

  const lenSq = (bx - ax) * (bx - ax) + (by - ay) * (by - ay)
  const t = lenSq === 0 ? 0 : Math.max(0, Math.min(1, ((px - ax) * bx + (py - ay) * by) / lenSq))

  const projLat = ptA.lat + t * (ptB.lat - ptA.lat)
  const projLon = ptA.lon + t * (ptB.lon - ptA.lon)
  const meters = mapInstance
    ? mapInstance.distance([latlng.lat, latlng.lng], [projLat, projLon])
    : 0

  return { meters, t, lat: projLat, lon: projLon }
}

function findSnappedPointInList(points, latlng, maxPixels = 32, minMeters = 60) {
  if (!Array.isArray(points) || points.length === 0) return null

  let best = null
  if (points.length === 1) {
    const only = points[0]
    const meters = mapInstance
      ? mapInstance.distance([latlng.lat, latlng.lng], [only.lat, only.lon])
      : 0
    best = {
      meters,
      index: only.index ?? 0,
      lat: only.lat,
      lon: only.lon,
      ele: only.ele,
      distanceKm: only.distanceKm ?? 0,
    }
  } else {
    for (let i = 0; i < points.length - 1; i++) {
      const ptA = points[i]
      const ptB = points[i + 1]
      const res = projectToSegment(latlng, ptA, ptB)
      if (!best || res.meters < best.meters) {
        const targetIdx = res.t < 0.5 ? (ptA.index ?? i) : (ptB.index ?? i + 1)
        const basePt = points[targetIdx] || ptA
        const interpEle =
          ptA.ele !== undefined && ptB.ele !== undefined
            ? Math.round((ptA.ele + res.t * (ptB.ele - ptA.ele)) * 10) / 10
            : basePt.ele
        const interpDist =
          Math.round((ptA.distanceKm + res.t * (ptB.distanceKm - ptA.distanceKm)) * 1000) / 1000

        best = {
          meters: res.meters,
          index: targetIdx,
          lat: res.lat,
          lon: res.lon,
          ele: interpEle,
          distanceKm: interpDist,
        }
      }
    }
  }

  if (!best) return null
  let pxDist = Infinity
  if (mapInstance) {
    const clickPx = mapInstance.latLngToContainerPoint(latlng)
    const snapPx = mapInstance.latLngToContainerPoint([best.lat, best.lon])
    pxDist = clickPx.distanceTo(snapPx)
  }
  if (pxDist > maxPixels && best.meters > minMeters) return null
  return { ...best, pxDist }
}

function splitPointsToLatLngSegments(points) {
  const segments = []
  let cur = []
  let prevPt = null
  for (const pt of points || []) {
    if (prevPt && cur.length > 0) {
      const segChanged =
        pt.segmentIndex !== undefined &&
        prevPt.segmentIndex !== undefined &&
        pt.segmentIndex !== prevPt.segmentIndex
      if (segChanged) {
        const dist = mapInstance ? mapInstance.distance([prevPt.lat, prevPt.lon], [pt.lat, pt.lon]) : 0
        if (dist > 500) {
          if (cur.length >= 2) segments.push(cur)
          cur = []
        }
      }
    }
    cur.push([pt.lat, pt.lon])
    prevPt = pt
  }
  if (cur.length >= 2) segments.push(cur)
  return segments.length > 0 ? segments : [points.map((p) => [p.lat, p.lon])]
}

function fitAllVisibleTracks() {
  if (!mapInstance || props.isEditingTrack) return
  const allCoords = []
  if (props.showMainTrack) {
    for (const pt of props.points || []) {
      allCoords.push([pt.lat, pt.lon])
    }
  }
  for (const tr of props.overlayTracks || []) {
    if (!tr?.visible || !Array.isArray(tr.points)) continue
    for (const pt of tr.points) {
      allCoords.push([pt.lat, pt.lon])
    }
  }
  if (allCoords.length >= 2) {
    mapInstance.fitBounds(L.latLngBounds(allCoords), { padding: [36, 36] })
  }
}

function focusTrackPoints(points) {
  if (!mapInstance || !Array.isArray(points) || points.length < 2) return
  const coords = points.map((pt) => [pt.lat, pt.lon])
  mapInstance.fitBounds(L.latLngBounds(coords), { padding: [36, 36] })
}

defineExpose({
  focusTrackPoints,
  fitAllVisibleTracks,
})

function renderRoute(shouldFit = true) {
  if (!mapInstance || !routeLayerGroup) return
  routeLayerGroup.clearLayers()

  if (!props.showMainTrack || !props.points || props.points.length === 0) return

  const startPt = props.points[0]
  const endPt = props.points[props.points.length - 1]
  const labelPrefix = props.mainTrackName ? `${escapeHtml(props.mainTrackName)} ` : ''

  if (props.points.length >= 2) {
    const segments = splitPointsToLatLngSegments(props.points)
    const lineColor = props.mainTrackColor || '#ef4444'
    const poly = L.polyline(segments, {
      color: lineColor,
      weight: 4.5,
      opacity: 0.92,
    })
    if (props.mainTrackName) {
      poly.bindTooltip(`<strong>${escapeHtml(props.mainTrackName)}</strong>`, {
        sticky: true,
        opacity: 0.94,
      })
    }
    poly.addTo(routeLayerGroup)
  }

  L.marker([startPt.lat, startPt.lon], { icon: createPinIcon('#16a34a', '起') })
    .bindPopup(`<strong>${labelPrefix}起點</strong><br>海拔：${startPt.ele} m`)
    .addTo(routeLayerGroup)

  if (props.points.length >= 2) {
    L.marker([endPt.lat, endPt.lon], { icon: createPinIcon('#dc2626', '終') })
      .bindPopup(
        `<strong>${labelPrefix}終點</strong><br>里程：${endPt.distanceKm} km｜海拔：${endPt.ele} m`,
      )
      .addTo(routeLayerGroup)
  }

  if (shouldFit) {
    fitAllVisibleTracks()
  }
}

function renderOverlayTracks(shouldFit = false) {
  if (!mapInstance || !overlayLayerGroup) return
  overlayLayerGroup.clearLayers()

  for (const tr of props.overlayTracks || []) {
    if (!tr?.visible || !Array.isArray(tr.points) || tr.points.length < 2) continue
    const segments = splitPointsToLatLngSegments(tr.points)
    const color = tr.color || '#0284c7'
    const distText = tr.stats?.totalDistanceKm ? `${tr.stats.totalDistanceKm} km` : ''
    const ascText = tr.stats?.totalAscent !== undefined ? `+${tr.stats.totalAscent}m` : ''
    const tooltipHtml = `<strong>${escapeHtml(tr.name)}</strong>${
      distText || ascText ? `<br/>${distText} ${ascText}` : ''
    }`

    L.polyline(segments, {
      color,
      weight: 4,
      opacity: 0.84,
    })
      .bindTooltip(tooltipHtml, { sticky: true, opacity: 0.94 })
      .addTo(overlayLayerGroup)

    const first = tr.points[0]
    const last = tr.points[tr.points.length - 1]
    L.circleMarker([first.lat, first.lon], {
      radius: 5.5,
      color: '#ffffff',
      weight: 2,
      fillColor: color,
      fillOpacity: 0.95,
    })
      .bindTooltip(`${escapeHtml(tr.name)}（起點）`)
      .addTo(overlayLayerGroup)

    L.circleMarker([last.lat, last.lon], {
      radius: 5.5,
      color: '#ffffff',
      weight: 2,
      fillColor: color,
      fillOpacity: 0.95,
    })
      .bindTooltip(`${escapeHtml(tr.name)}（終點）`)
      .addTo(overlayLayerGroup)
  }

  if (shouldFit) {
    fitAllVisibleTracks()
  }
}

function renderWaypoints() {
  if (!mapInstance || !waypointLayerGroup) return
  waypointLayerGroup.clearLayers()
  if (!props.showMainTrack) return

  const supportsHover =
    typeof window !== 'undefined' && window.matchMedia('(hover: hover) and (pointer: fine)').matches

  ;(props.waypoints || []).forEach((wpt) => {
    const isFocused = props.focusedPointIndex === wpt.pointIndex
    const imgCount = Array.isArray(wpt.images) ? wpt.images.length : 0
    const pinLabel = imgCount > 0 ? `📍 📷${imgCount}` : '📍'

    const marker = L.marker([wpt.lat, wpt.lon], {
      icon: createPinIcon(isFocused ? '#0284c7' : '#2563eb', pinLabel),
      zIndexOffset: isFocused ? 450 : 50,
    }).addTo(waypointLayerGroup)

    if (supportsHover) {
      const firstImgHtml =
        imgCount > 0
          ? `<div style="position:relative;margin-top:6px;">
               <img src="${wpt.images[0]}" style="width:160px;height:100px;object-fit:cover;border-radius:6px;display:block;" />
               ${
                 imgCount > 1
                   ? `<span style="position:absolute;right:6px;bottom:6px;background:rgba(15,23,42,0.75);color:#fff;font-size:10px;padding:1px 6px;border-radius:999px;">+${imgCount - 1} 張</span>`
                   : ''
               }
             </div>`
          : ''

      const previewText = wpt.text
        ? `<div style="margin-top:4px;max-width:170px;white-space:normal;color:#1e293b;">${escapeHtml(
            wpt.text.slice(0, 40),
          )}${wpt.text.length > 40 ? '...' : ''}</div>`
        : ''

      marker.bindTooltip(
        `<div style="font-size:12px;line-height:1.4;">
           <strong style="color:#2563eb;">📍 ${escapeHtml(wpt.name)}</strong>
           ${
             wpt.ele !== null && wpt.ele !== undefined
               ? `<div style="font-size:11px;color:#475569;">海拔：${wpt.ele} m</div>`
               : ''
           }
           ${previewText}
           ${firstImgHtml}
           <div style="margin-top:4px;font-size:11px;color:#64748b;">點擊檢視、編輯或刪除</div>
         </div>`,
        { direction: 'top', offset: [0, -14], opacity: 0.96 },
      )
    }

    marker.on('click', (e) => {
      L.DomEvent.stopPropagation(e)
      emit('view-waypoint', wpt)
    })
  })
}

function renderAnnotations() {
  if (!mapInstance || !annotationLayerGroup) return
  annotationLayerGroup.clearLayers()
  if (!props.showMainTrack) return

  const supportsHover =
    typeof window !== 'undefined' && window.matchMedia('(hover: hover) and (pointer: fine)').matches

  props.annotations.forEach((note, idx) => {
    const isFocused = props.focusedPointIndex === note.pointIndex
    const imgCount = Array.isArray(note.images) ? note.images.length : 0
    const pinLabel = imgCount > 0 ? `#${idx + 1} 📷${imgCount}` : `#${idx + 1}`

    const marker = L.marker([note.lat, note.lon], {
      icon: createPinIcon(isFocused ? '#0284c7' : '#ea580c', pinLabel),
      zIndexOffset: isFocused ? 500 : 100,
    }).addTo(annotationLayerGroup)

    // 僅在支援滑鼠懸停的裝置顯示預覽小卡，避免 iOS 觸控點擊被 Tooltip 吃掉
    if (supportsHover) {
      const firstImgHtml =
        imgCount > 0
          ? `<div style="position:relative;margin-top:6px;">
               <img src="${note.images[0]}" style="width:160px;height:100px;object-fit:cover;border-radius:6px;display:block;" />
               ${
                 imgCount > 1
                   ? `<span style="position:absolute;right:6px;bottom:6px;background:rgba(15,23,42,0.75);color:#fff;font-size:10px;padding:1px 6px;border-radius:999px;">+${imgCount - 1} 張</span>`
                   : ''
               }
             </div>`
          : ''

      const timeHtml = note.takenAt
        ? `<div style="margin-top:2px;font-size:11px;color:#0369a1;">🕒 ${escapeHtml(
            note.takenAt,
          )}</div>`
        : ''

      const previewText = note.text
        ? `<div style="margin-top:4px;max-width:170px;white-space:normal;color:#1e293b;">${escapeHtml(
            note.text.slice(0, 40),
          )}${note.text.length > 40 ? '...' : ''}</div>`
        : ''

      const noteTitle = note.name ? escapeHtml(note.name) : `自訂標註 #${idx + 1}`

      marker.bindTooltip(
        `<div style="font-size:12px;line-height:1.4;">
           <strong style="color:#ea580c;">${noteTitle}</strong>
           ${timeHtml}
           ${previewText}
           ${firstImgHtml}
           <div style="margin-top:4px;font-size:11px;color:#64748b;">點擊檢視、編輯或刪除</div>
         </div>`,
        { direction: 'top', offset: [0, -14], opacity: 0.96 },
      )
    }

    marker.on('click', (e) => {
      L.DomEvent.stopPropagation(e)
      emit('view-annotation', note)
    })
  })
}

function renderTrimPreview() {
  if (!mapInstance || !trimPreviewLayerGroup) return
  trimPreviewLayerGroup.clearLayers()

  if (!props.isEditingTrack || !Array.isArray(props.trimRange)) return

  const pts = props.points || []
  const [rawA, rawB] = props.trimRange
  if (rawA !== undefined && pts[rawA]) {
    L.circleMarker([pts[rawA].lat, pts[rawA].lon], {
      radius: 8,
      color: '#ffffff',
      weight: 2,
      fillColor: '#f59e0b',
      fillOpacity: 1,
    })
      .bindTooltip(`剪除起點 #${rawA + 1}`)
      .addTo(trimPreviewLayerGroup)
  }

  if (rawA !== undefined && rawB !== undefined && pts[rawB]) {
    const start = Math.max(0, Math.min(rawA, rawB))
    const end = Math.min(pts.length - 1, Math.max(rawA, rawB))
    const sliceLatLngs = pts.slice(start, end + 1).map((p) => [p.lat, p.lon])

    L.polyline(sliceLatLngs, {
      color: '#f59e0b',
      weight: 7,
      opacity: 0.9,
      dashArray: '8 6',
    }).addTo(trimPreviewLayerGroup)

    L.circleMarker([pts[rawB].lat, pts[rawB].lon], {
      radius: 8,
      color: '#ffffff',
      weight: 2,
      fillColor: '#dc2626',
      fillOpacity: 1,
    })
      .bindTooltip(`剪除終點 #${rawB + 1}`)
      .addTo(trimPreviewLayerGroup)
  }
}

onMounted(() => {
  // 魯地圖僅涵蓋台灣本島且低縮放層級（z < 8）為黑框／白底；
  // 疊在 OSM 底圖之上並限定台灣範圍與 minZoom: 8，可避免跨國／大範圍檢視出現黑塊與空白
  const osmUnderlay = L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
    maxZoom: 21,
    maxNativeZoom: 19,
    attribution: '© OpenStreetMap contributors',
  })

  const rudyTopoOverlay = L.tileLayer('https://tile.happyman.idv.tw/map/rudy/{z}/{x}/{y}.png', {
    minZoom: 8,
    maxZoom: 21,
    maxNativeZoom: 18,
    detectRetina: true,
    bounds: [
      [21.5, 118.0],
      [26.5, 123.5],
    ],
    attribution: '圖磚：魯地圖 Taiwan Topo',
  })

  const rudyTopo = L.layerGroup([osmUnderlay, rudyTopoOverlay])

  const openTopo = L.tileLayer('https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png', {
    maxZoom: 21,
    maxNativeZoom: 17,
    attribution: 'Map data: © OpenStreetMap contributors, SRTM | Map style: © OpenTopoMap',
  })

  const osmStandard = L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
    maxZoom: 21,
    maxNativeZoom: 19,
    attribution: '© OpenStreetMap contributors',
  })

  const initialHasPoints = Array.isArray(props.points) && props.points.length > 0
  mapInstance = L.map(mapContainer.value, {
    center: initialHasPoints ? [24.623, 121.294] : [23.973, 120.982],
    zoom: initialHasPoints ? 14 : 9,
    maxZoom: 21,
    layers: [rudyTopo],
  })

  L.control
    .layers(
      {
        '魯地圖（台灣等高線）': rudyTopo,
        'OpenTopoMap（全球地形）': openTopo,
        'OpenStreetMap（標準街道）': osmStandard,
      },
      null,
      { position: 'topright' },
    )
    .addTo(mapInstance)

  L.control.scale({ imperial: false }).addTo(mapInstance)

  overlayLayerGroup = L.layerGroup().addTo(mapInstance)
  routeLayerGroup = L.layerGroup().addTo(mapInstance)
  waypointLayerGroup = L.layerGroup().addTo(mapInstance)
  annotationLayerGroup = L.layerGroup().addTo(mapInstance)
  trimPreviewLayerGroup = L.layerGroup().addTo(mapInstance)

  // 隨處點擊地圖任意位置：依目前模式進行自繪／修剪／新增點位標註
  mapInstance.on('click', (e) => {
    if (props.isEditingTrack) {
      if (props.editTool === 'extend-end' || props.editTool === 'extend-start') {
        emit('extend-track', {
          lat: e.latlng.lat,
          lon: e.latlng.lng,
        })
        return
      }

      if (!props.points || props.points.length === 0) return

      const nearest = findNearestPoint(e.latlng)
      if (nearest) {
        emit('select-trim-point', nearest)
      }
      return
    }

    // 一般模式：在所有可見軌跡（主檢視軌跡 + 疊加軌跡）中自動吸附最近點位
    let bestHit = null
    if (props.showMainTrack && props.points?.length > 0) {
      const hit = findSnappedPointInList(props.points, e.latlng)
      if (hit) {
        bestHit = { kind: 'main', point: hit }
      }
    }

    for (const tr of props.overlayTracks || []) {
      if (!tr?.visible || !Array.isArray(tr.points) || tr.points.length === 0) continue
      const hit = findSnappedPointInList(tr.points, e.latlng)
      if (hit && (!bestHit || hit.meters < bestHit.point.meters)) {
        bestHit = { kind: 'overlay', trackId: tr.id, point: hit }
      }
    }

    if (!bestHit) return
    if (bestHit.kind === 'main') {
      emit('select-point', bestHit.point)
    } else {
      emit('select-overlay-point', { trackId: bestHit.trackId, point: bestHit.point })
    }
  })

  if (typeof ResizeObserver !== 'undefined' && mapContainer.value) {
    resizeObserver = new ResizeObserver(() => {
      if (mapInstance) {
        mapInstance.invalidateSize()
      }
    })
    resizeObserver.observe(mapContainer.value)
  }

  renderOverlayTracks(false)
  renderRoute(true)
  renderWaypoints()
  renderAnnotations()
})

onBeforeUnmount(() => {
  if (resizeObserver) {
    resizeObserver.disconnect()
    resizeObserver = null
  }
  if (mapInstance) {
    mapInstance.remove()
  }
})

watch(() => props.points, () => renderRoute(true), { deep: true })
watch(
  () => [props.showMainTrack, props.mainTrackColor, props.mainTrackName],
  () => {
    renderRoute(false)
    renderWaypoints()
    renderAnnotations()
  },
)
watch(
  () => props.overlayTracks,
  (nextList, prevList) => {
    const countChanged = (nextList?.length || 0) !== (prevList?.length || 0)
    renderOverlayTracks(countChanged)
  },
  { deep: true },
)
watch(() => [props.waypoints, props.focusedPointIndex], renderWaypoints, {
  deep: true,
})
watch(() => [props.annotations, props.focusedPointIndex], renderAnnotations, {
  deep: true,
})
watch(() => [props.isEditingTrack, props.trimRange, props.points], renderTrimPreview, {
  deep: true,
})
</script>

<template>
  <div class="map-card">
    <div class="map-card-header">
      <div>
        <h3 class="map-title">平面路線與等高線地形圖</h3>
        <p class="map-sub">
          <template v-if="isEditingTrack">
            目前為<strong>軌跡編輯／手繪模式</strong>：請先完成軌跡繪製並按「結束軌跡編輯」，再點擊軌跡新增點位資訊
          </template>
          <template v-else>
            支援滾輪縮放、右上角切換圖層；<strong>點擊軌跡任意位置</strong>即可新增點位資訊
          </template>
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
