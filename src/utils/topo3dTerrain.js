/**
 * TOPO 3D 真實台灣峽谷地形網格建構工具
 * 使用站內既有「集水區觀察員」（wiwari/accTW）內政部 20m DTM RGB 圖磚，
 * 搭配 ESRI 空拍衛星圖磚（或離線自動降級為高程分層暈渲圖）即時建立 3D 地形。
 */

const ACCTW_COMMIT = '6ca5d0d4fdec59bea246aaa1b7cfab9dbfa1c161'
const DEM_TILE_BASE = `https://raw.githubusercontent.com/wiwari/accTW/${ACCTW_COMMIT}/dist/dem`
const SAT_TILE_BASE =
  'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile'

const METERS_PER_DEG_LAT = 111320

function decodeAccTwRgb(r, g, b, a) {
  if (a === 0) return NaN
  const raw = (r << 16) + (g << 8) + b
  if (raw === 0x800000) return NaN
  const signed = raw > 0x800000 ? raw - 0x1000000 : raw
  return signed * 0.1 - 10000.0
}

function latLonToTileFloat(lat, lon, zoom) {
  const n = Math.pow(2, zoom)
  const latRad = (lat * Math.PI) / 180
  const x = ((lon + 180) / 360) * n
  const y = ((1 - Math.log(Math.tan(latRad) + 1 / Math.cos(latRad)) / Math.PI) / 2) * n
  return { x, y }
}

function loadCorsImage(url) {
  return new Promise((resolve, reject) => {
    const img = new Image()
    img.crossOrigin = 'anonymous'
    img.onload = () => resolve(img)
    img.onerror = () => reject(new Error(`圖磚載入失敗：${url}`))
    img.src = url
  })
}

/**
 * 依據地理範圍選擇合適的圖磚縮放層級（控制下載圖磚數量在手機順暢範圍內）
 */
function pickOptimalZoom(minLat, maxLat, minLon, maxLon, maxZoom = 14, maxTiles = 25) {
  for (let z = maxZoom; z >= 10; z -= 1) {
    const tl = latLonToTileFloat(maxLat, minLon, z)
    const br = latLonToTileFloat(minLat, maxLon, z)
    const cols = Math.floor(br.x) - Math.floor(tl.x) + 1
    const rows = Math.floor(br.y) - Math.floor(tl.y) + 1
    if (cols * rows <= maxTiles) {
      return z
    }
  }
  return 10
}

/**
 * 載入指定地理範圍之 20m DTM 高程矩陣與空拍衛星貼圖（Canvas）
 */
export async function buildDtmTerrainForGpx(gpxPoints, options = {}) {
  const validPts = (gpxPoints || []).filter(
    (p) => Number.isFinite(Number(p?.lat)) && Number.isFinite(Number(p?.lon)),
  )
  if (validPts.length < 2) {
    throw new Error('GPX 軌跡點數不足，無法建立 3D 地形。')
  }

  let minLat = Infinity
  let maxLat = -Infinity
  let minLon = Infinity
  let maxLon = -Infinity
  for (const pt of validPts) {
    const lat = Number(pt.lat)
    const lon = Number(pt.lon)
    if (lat < minLat) minLat = lat
    if (lat > maxLat) maxLat = lat
    if (lon < minLon) minLon = lon
    if (lon > maxLon) maxLon = lon
  }

  const centerLat = (minLat + maxLat) / 2
  const metersPerDegLon = METERS_PER_DEG_LAT * Math.cos((centerLat * Math.PI) / 180)

  const rawWidthM = Math.max(250, (maxLon - minLon) * metersPerDegLon)
  const rawDepthM = Math.max(250, (maxLat - minLat) * METERS_PER_DEG_LAT)
  const padM = Math.min(900, Math.max(260, Math.max(rawWidthM, rawDepthM) * 0.32))

  const padLat = padM / METERS_PER_DEG_LAT
  const padLon = padM / metersPerDegLon
  const bMinLat = minLat - padLat
  const bMaxLat = maxLat + padLat
  const bMinLon = minLon - padLon
  const bMaxLon = maxLon + padLon

  const widthM = (bMaxLon - bMinLon) * metersPerDegLon
  const depthM = (bMaxLat - bMinLat) * METERS_PER_DEG_LAT

  // 網格解析度（手機與桌機皆可 60fps 順跑）
  const segsX = options.gridSize || 112
  const segsZ = options.gridSize || 112

  const inTaiwanDtm = bMaxLat >= 21.89 && bMinLat <= 25.31 && bMaxLon >= 118.14 && bMinLon <= 122.01
  const demZoom = pickOptimalZoom(bMinLat, bMaxLat, bMinLon, bMaxLon, 14, 25)
  const tlDem = latLonToTileFloat(bMaxLat, bMinLon, demZoom)
  const brDem = latLonToTileFloat(bMinLat, bMaxLon, demZoom)
  const demMinX = Math.floor(tlDem.x)
  const demMaxX = Math.floor(brDem.x)
  const demMinY = Math.floor(tlDem.y)
  const demMaxY = Math.floor(brDem.y)

  const demCols = demMaxX - demMinX + 1
  const demRows = demMaxY - demMinY + 1

  const demCanvas = document.createElement('canvas')
  demCanvas.width = demCols * 256
  demCanvas.height = demRows * 256
  const demCtx = demCanvas.getContext('2d', { willReadFrequently: true })
  let demLoadedCount = 0

  if (inTaiwanDtm) {
    const demTasks = []
    for (let ty = demMinY; ty <= demMaxY; ty += 1) {
      for (let tx = demMinX; tx <= demMaxX; tx += 1) {
        const url = `${DEM_TILE_BASE}/${demZoom}/${tx}/${ty}.png`
        demTasks.push(
          loadCorsImage(url)
            .then((img) => {
              demCtx.drawImage(img, (tx - demMinX) * 256, (ty - demMinY) * 256)
              demLoadedCount += 1
            })
            .catch(() => null),
        )
      }
    }
    await Promise.all(demTasks)
  }

  const demPixels = demLoadedCount > 0 ? demCtx.getImageData(0, 0, demCanvas.width, demCanvas.height).data : null

  function sampleDtm(lat, lon) {
    if (!demPixels) return null
    const tf = latLonToTileFloat(lat, lon, demZoom)
    const px = Math.min(demCanvas.width - 1, Math.max(0, Math.floor((tf.x - demMinX) * 256)))
    const py = Math.min(demCanvas.height - 1, Math.max(0, Math.floor((tf.y - demMinY) * 256)))
    const off = (py * demCanvas.width + px) * 4
    const v = decodeAccTwRgb(
      demPixels[off],
      demPixels[off + 1],
      demPixels[off + 2],
      demPixels[off + 3],
    )
    if (Number.isFinite(v) && v > -100 && v < 4500) return v
    return null
  }

  // 建立高程陣列（若缺少 DTM 圖磚則以 GPX 點位反距離權重插值降級）
  const heights = new Float32Array((segsX + 1) * (segsZ + 1))
  let minEle = Infinity
  let maxEle = -Infinity

  const gpxFallbackSamples = []
  const step = Math.max(1, Math.floor(validPts.length / 80))
  for (let i = 0; i < validPts.length; i += step) {
    gpxFallbackSamples.push({
      lat: Number(validPts[i].lat),
      lon: Number(validPts[i].lon),
      ele: Number.isFinite(Number(validPts[i].ele)) ? Number(validPts[i].ele) : 500,
    })
  }

  function fallbackEle(lat, lon) {
    let wSum = 0
    let vSum = 0
    for (const s of gpxFallbackSamples) {
      const dx = (lon - s.lon) * metersPerDegLon
      const dy = (lat - s.lat) * METERS_PER_DEG_LAT
      const d2 = dx * dx + dy * dy + 100
      const w = 1 / d2
      wSum += w
      vSum += w * s.ele
    }
    return wSum > 0 ? vSum / wSum : 500
  }

  for (let iz = 0; iz <= segsZ; iz += 1) {
    // iz = 0 對應北側 (bMaxLat)，iz = segsZ 對應南側 (bMinLat)
    const vz = iz / segsZ
    const lat = bMaxLat - vz * (bMaxLat - bMinLat)
    for (let ix = 0; ix <= segsX; ix += 1) {
      const ux = ix / segsX
      const lon = bMinLon + ux * (bMaxLon - bMinLon)
      let ele = sampleDtm(lat, lon)
      if (ele === null) {
        ele = fallbackEle(lat, lon)
      }
      heights[iz * (segsX + 1) + ix] = ele
      if (ele < minEle) minEle = ele
      if (ele > maxEle) maxEle = ele
    }
  }

  if (!Number.isFinite(minEle) || !Number.isFinite(maxEle)) {
    minEle = 0
    maxEle = 100
  }

  // 2. 載入空拍衛星貼圖（並裁切至完全貼合網格 UV），若失敗則以 DTM 高程暈渲繪製
  const texCanvas = document.createElement('canvas')
  texCanvas.width = 1024
  texCanvas.height = 1024
  const texCtx = texCanvas.getContext('2d')

  let hasSatellite = false
  try {
    const satZoom = pickOptimalZoom(bMinLat, bMaxLat, bMinLon, bMaxLon, 16, 25)
    const tlSat = latLonToTileFloat(bMaxLat, bMinLon, satZoom)
    const brSat = latLonToTileFloat(bMinLat, bMaxLon, satZoom)
    const satMinX = Math.floor(tlSat.x)
    const satMaxX = Math.floor(brSat.x)
    const satMinY = Math.floor(tlSat.y)
    const satMaxY = Math.floor(brSat.y)

    const satCols = satMaxX - satMinX + 1
    const satRows = satMaxY - satMinY + 1
    const fullSatCanvas = document.createElement('canvas')
    fullSatCanvas.width = satCols * 256
    fullSatCanvas.height = satRows * 256
    const fullSatCtx = fullSatCanvas.getContext('2d')

    let loadedSat = 0
    const satTasks = []
    for (let ty = satMinY; ty <= satMaxY; ty += 1) {
      for (let tx = satMinX; tx <= satMaxX; tx += 1) {
        const url = `${SAT_TILE_BASE}/${satZoom}/${ty}/${tx}`
        satTasks.push(
          loadCorsImage(url)
            .then((img) => {
              fullSatCtx.drawImage(img, (tx - satMinX) * 256, (ty - satMinY) * 256)
              loadedSat += 1
            })
            .catch(() => null),
        )
      }
    }
    await Promise.all(satTasks)

    if (loadedSat > 0) {
      const sx = (tlSat.x - satMinX) * 256
      const sy = (tlSat.y - satMinY) * 256
      const sw = (brSat.x - tlSat.x) * 256
      const sh = (brSat.y - tlSat.y) * 256
      texCtx.drawImage(fullSatCanvas, sx, sy, sw, sh, 0, 0, texCanvas.width, texCanvas.height)
      hasSatellite = true
    }
  } catch {
    hasSatellite = false
  }

  if (!hasSatellite) {
    // 離線或衛星圖磚無法讀取時，用 20m DTM 繪製清新等高線＋山體陰影貼圖
    const imgData = texCtx.createImageData(texCanvas.width, texCanvas.height)
    const data = imgData.data
    const span = Math.max(1, maxEle - minEle)
    for (let y = 0; y < texCanvas.height; y += 1) {
      const fz = (y / (texCanvas.height - 1)) * segsZ
      const iz = Math.min(segsZ - 1, Math.floor(fz))
      for (let x = 0; x < texCanvas.width; x += 1) {
        const fx = (x / (texCanvas.width - 1)) * segsX
        const ix = Math.min(segsX - 1, Math.floor(fx))
        const h = heights[iz * (segsX + 1) + ix]
        const hR = heights[iz * (segsX + 1) + Math.min(segsX, ix + 1)]
        const hD = heights[Math.min(segsZ, iz + 1) * (segsX + 1) + ix]
        const t = (h - minEle) / span
        const shade = Math.max(0.62, Math.min(1.18, 0.92 + ((hR - h) - (hD - h)) * 0.015))
        // 低海拔青綠 → 中海拔深綠 → 高海拔岩灰暖褐
        let r = 74 + t * 88
        let g = 132 + (t < 0.5 ? t * 40 : (1 - t) * 40)
        let b = 88 + t * 52
        // 每 25m 畫一條細緻等高線
        const contourMod = Math.abs(((h % 25) + 25) % 25)
        if (contourMod < 1.1) {
          r *= 0.8
          g *= 0.8
          b *= 0.8
        }
        const off = (y * texCanvas.width + x) * 4
        data[off] = Math.min(255, Math.max(0, Math.round(r * shade)))
        data[off + 1] = Math.min(255, Math.max(0, Math.round(g * shade)))
        data[off + 2] = Math.min(255, Math.max(0, Math.round(b * shade)))
        data[off + 3] = 255
      }
    }
    texCtx.putImageData(imgData, 0, 0)
  }

  // 將世界縮放正規化到 3D 場景易於操控的尺寸（最大邊約 140 單位）
  const maxHorizM = Math.max(widthM, depthM)
  const worldScale = 140 / maxHorizM
  const sceneWidth = widthM * worldScale
  const sceneDepth = depthM * worldScale
  // 垂直高度略作 1.15x 強調，讓台灣深切峽谷在手機螢幕上更有立體感
  const verticalExaggeration = 1.15
  const eleScale = worldScale * verticalExaggeration

  function projectLatLon(lat, lon, explicitEle = null) {
    const ux = (lon - bMinLon) / (bMaxLon - bMinLon)
    const vz = (bMaxLat - lat) / (bMaxLat - bMinLat)
    const x = (ux - 0.5) * sceneWidth
    const z = (vz - 0.5) * sceneDepth

    // 雙線性內插地形網格高度，確保軌跡與標註緊貼 3D 地形表面
    const gx = Math.max(0, Math.min(segsX - 0.001, ux * segsX))
    const gz = Math.max(0, Math.min(segsZ - 0.001, vz * segsZ))
    const ix = Math.floor(gx)
    const iz = Math.floor(gz)
    const fx = gx - ix
    const fz = gz - iz
    const h00 = heights[iz * (segsX + 1) + ix]
    const h10 = heights[iz * (segsX + 1) + ix + 1]
    const h01 = heights[(iz + 1) * (segsX + 1) + ix]
    const h11 = heights[(iz + 1) * (segsX + 1) + ix + 1]
    const terrainEle =
      h00 * (1 - fx) * (1 - fz) +
      h10 * fx * (1 - fz) +
      h01 * (1 - fx) * fz +
      h11 * fx * fz

    const rawEle = Number.isFinite(terrainEle)
      ? terrainEle
      : Number.isFinite(explicitEle)
        ? explicitEle
        : minEle
    const y = (rawEle - minEle) * eleScale
    return { x, y, z, ele: Math.round(rawEle) }
  }

  return {
    segsX,
    segsZ,
    heights,
    minEle,
    maxEle,
    sceneWidth,
    sceneDepth,
    worldScale,
    eleScale,
    hasDtm: demLoadedCount > 0,
    hasSatellite,
    textureCanvas: texCanvas,
    projectLatLon,
  }
}

/**
 * 依 GPX 軌跡高程落差自動將 TOPO 瀑布節點配對到軌跡上的 0..1 進度比例
 */
export function computeAutoWaterfallProgressOnGpx(gpxPoints, visibleNodes) {
  const wfIndices = []
  visibleNodes.forEach((node, idx) => {
    if (node.type === 'waterfall') {
      wfIndices.push({ idx, height: Number(node.height) || 10 })
    }
  })
  const progressMap = {}
  if (wfIndices.length === 0) return progressMap

  // 先算出各瀑布在 TOPO 內的相對累積位置（含路段權重）
  const weights = visibleNodes.map((n) =>
    n.type === 'waterfall' ? Math.max(10, Number(n.height) || 12) * 0.7 : (Number(n.lengthLevel) || 2) * 18,
  )
  const totalWeight = weights.reduce((a, b) => a + b, 0) || 1
  let acc = 0
  const topoFractions = visibleNodes.map((n, i) => {
    const mid = (acc + weights[i] * 0.5) / totalWeight
    acc += weights[i]
    return mid
  })

  // 若 GPX 有明顯下降段，優先在各瀑布期望區間內尋找最陡下降處微調對齊
  const pts = gpxPoints || []
  if (pts.length < 10) {
    wfIndices.forEach(({ idx }) => {
      progressMap[idx] = Math.min(0.95, Math.max(0.05, topoFractions[idx]))
    })
    return progressMap
  }

  const totalDist = Math.max(0.01, Number(pts[pts.length - 1]?.distanceKm) || 1)
  const firstEle = Number(pts[0]?.ele) || 0
  const lastEle = Number(pts[pts.length - 1]?.ele) || 0
  const descending = firstEle >= lastEle

  wfIndices.forEach(({ idx }, order) => {
    const baseT = Math.min(0.92, Math.max(0.08, topoFractions[idx]))
    const prevT = order > 0 ? progressMap[wfIndices[order - 1].idx] + 0.04 : 0.04
    const searchMin = Math.max(prevT, baseT - 0.1)
    const searchMax = Math.min(0.96, baseT + 0.1)

    let bestT = Math.max(prevT, baseT)
    let bestSteepness = -Infinity
    const windowPts = Math.max(2, Math.floor(pts.length * 0.015))
    for (let i = windowPts; i < pts.length - windowPts; i += 1) {
      const t = (Number(pts[i]?.distanceKm) || i / pts.length) / totalDist
      if (t < searchMin || t > searchMax) continue
      const ePrev = Number(pts[i - windowPts]?.ele) || 0
      const eNext = Number(pts[i + windowPts]?.ele) || 0
      const drop = descending ? ePrev - eNext : eNext - ePrev
      if (drop > bestSteepness) {
        bestSteepness = drop
        bestT = t
      }
    }
    progressMap[idx] = Number(bestT.toFixed(4))
  })

  return progressMap
}
