/**
 * 路段實測分析引擎
 * - 滑動視窗淨位移法：自動過濾忘記按暫停的原地休息與 GPS 蜘蛛網飄移
 * - 4 公尺高程遲滯濾波：抑制氣壓計 / GPS 高度抖動
 * - 地標地理圍欄切段：將一整條未分段 GPX 自動切為多段有向 A → B 實測樣本
 * - Dijkstra 最短路徑試算：串接多段實測數據計算任兩點距離、爬升、下降與中位數時間
 */

export const DEFAULT_ANALYZER_OPTIONS = {
  windowSec: 120,          // 2 分鐘滑動視窗：平衡山屋靜止偵測與重裝陡上
  minNetDispM: 22,         // 2 分鐘起訖 3D 淨位移門檻（約 0.66 km/h 或純爬升 +450m/hr）
  eleNoiseFloorM: 6.0,     // 忽略 6m 內氣壓／GPS 靜止高度雜訊
  eleEffortWeight: 2.5,    // 超過雜訊門檻的爬升／下降權重（相容陡坡與之字坡）
  minPauseSec: 150,        // 連續靜止達 2.5 分鐘以上才視為大休扣除（保留正常喘氣）
  maxGapSec: 600,
  eleThresholdM: 4.0,
  maxRealisticSpeedKmh: 12.0,
  maxStepSpeedMps: 8.0,
  bounceMergeSec: 45,
}

export function haversineMeters(lat1, lon1, lat2, lon2) {
  const R = 6371000
  const toRad = (deg) => (deg * Math.PI) / 180
  const dLat = toRad(lat2 - lat1)
  const dLon = toRad(lon2 - lon1)
  const a =
    Math.sin(dLat / 2) * Math.sin(dLat / 2) +
    Math.cos(toRad(lat1)) * Math.cos(toRad(lat2)) * Math.sin(dLon / 2) * Math.sin(dLon / 2)
  const c = 2 * Math.atan2(Math.sqrt(a), Math.sqrt(Math.max(0, 1 - a)))
  return R * c
}

export function formatDurationMins(mins) {
  const rounded = Math.round(Number(mins) || 0)
  if (rounded <= 0) return '0 分'
  const h = Math.floor(rounded / 60)
  const m = rounded % 60
  if (h === 0) return `${m} 分`
  if (m === 0) return `${h} 時`
  return `${h} 時 ${m} 分`
}

export function downsampleCoords(points, startIdx, endIdx, maxCount = 120) {
  const count = endIdx - startIdx + 1
  if (count <= 0) return []
  if (count <= maxCount) {
    const out = []
    for (let i = startIdx; i <= endIdx; i++) {
      out.push([points[i].lat, points[i].lon])
    }
    return out
  }
  const step = (count - 1) / (maxCount - 1)
  const out = []
  for (let k = 0; k < maxCount; k++) {
    const idx = startIdx + Math.round(k * step)
    out.push([points[idx].lat, points[idx].lon])
  }
  return out
}

/**
 * 解析 GPX XML（瀏覽器環境使用 DOMParser）
 */
export function parseGpxForSegments(xmlText, fallbackName = '未命名軌跡') {
  if (typeof DOMParser === 'undefined') {
    throw new Error('目前環境不支援 DOMParser，請直接傳入已解析的軌跡點陣列')
  }
  const parser = new DOMParser()
  const doc = parser.parseFromString(xmlText, 'application/xml')
  if (doc.querySelector('parsererror')) {
    throw new Error('GPX 檔案格式錯誤，無法解析 XML 內容。')
  }

  const nameNode = doc.querySelector('trk > name') || doc.querySelector('metadata > name')
  const routeName = nameNode ? nameNode.textContent.trim() : fallbackName

  const parseNodesToSeg = (nodeList) => {
    const segPts = []
    let localPrevEle = null
    for (const pt of nodeList) {
      const lat = parseFloat(pt.getAttribute('lat'))
      const lon = parseFloat(pt.getAttribute('lon'))
      if (!Number.isFinite(lat) || !Number.isFinite(lon)) continue

      const eleNode = pt.querySelector('ele')
      const rawEle = eleNode ? parseFloat(eleNode.textContent) : NaN
      const hasEle = Number.isFinite(rawEle)
      const ele = hasEle ? rawEle : localPrevEle !== null ? localPrevEle : 0
      if (hasEle) localPrevEle = rawEle

      const timeNode = pt.querySelector('time')
      const timeIso = timeNode ? timeNode.textContent.trim() : null
      const parsedTime = timeIso ? Date.parse(timeIso) : NaN
      const timeMs = Number.isFinite(parsedTime) ? parsedTime : null

      segPts.push({ lat, lon, ele, hasEle, timeIso, timeMs })
    }
    return segPts
  }

  const points = []
  const trksegs = Array.from(doc.querySelectorAll('trkseg'))

  if (trksegs.length > 0) {
    // 多日合併 GPX 常會將每天的 <trkseg> 以非時間順序排列（例如 Day3 → Day2 → Day1 → Day4），
    // 自動依各段起始時間戳由早到晚重排，確保多日行程自然接續且不產生跨山谷直線
    const parsedSegs = trksegs
      .map((seg, origIdx) => {
        const segPts = parseNodesToSeg(Array.from(seg.querySelectorAll('trkpt')))
        const firstTimed = segPts.find((p) => p.timeMs !== null)
        return {
          origIdx,
          firstTimeMs: firstTimed ? firstTimed.timeMs : Infinity,
          pts: segPts,
        }
      })
      .filter((s) => s.pts.length > 0)

    const timedSegCount = parsedSegs.filter((s) => Number.isFinite(s.firstTimeMs)).length
    if (timedSegCount >= 2) {
      parsedSegs.sort((a, b) => a.firstTimeMs - b.firstTimeMs || a.origIdx - b.origIdx)
    }

    parsedSegs.forEach((seg, segIdx) => {
      for (const p of seg.pts) {
        points.push({
          index: points.length,
          segIdx,
          ...p,
        })
      }
    })
  } else {
    const fallbackPts = parseNodesToSeg(Array.from(doc.querySelectorAll('trkpt, rtept')))
    for (const p of fallbackPts) {
      points.push({
        index: points.length,
        segIdx: 0,
        ...p,
      })
    }
  }

  if (points.length < 2) {
    throw new Error('此 GPX 檔案中軌跡點不足（需至少 2 個軌跡點）。')
  }

  const waypoints = Array.from(doc.querySelectorAll('wpt'))
    .map((wpt, idx) => {
      const lat = parseFloat(wpt.getAttribute('lat'))
      const lon = parseFloat(wpt.getAttribute('lon'))
      if (!Number.isFinite(lat) || !Number.isFinite(lon)) return null
      const nameEl = wpt.querySelector('name')
      const eleEl = wpt.querySelector('ele')
      const descEl = wpt.querySelector('desc') || wpt.querySelector('cmt')
      const rawEle = eleEl ? parseFloat(eleEl.textContent) : NaN
      return {
        index: idx,
        name: nameEl ? nameEl.textContent.trim() : `航點 ${idx + 1}`,
        lat: Number(lat.toFixed(6)),
        lon: Number(lon.toFixed(6)),
        ele: Number.isFinite(rawEle) ? Number(rawEle.toFixed(1)) : 0,
        desc: descEl ? descEl.textContent.trim() : '',
      }
    })
    .filter(Boolean)

  const timestampedCount = points.filter((p) => p.timeMs !== null).length
  const firstTimed = points.find((p) => p.timeMs !== null)

  return {
    routeName,
    points,
    waypoints,
    hasTimestamps: timestampedCount >= 2,
    recordedAt: firstTimed?.timeIso ? firstTimed.timeIso.slice(0, 10) : '',
  }
}

/**
 * 計算軌跡切片 [startIdx .. endIdx] 的距離、爬升、下降與去休純行走時間
 */
export function computeSliceMetrics(points, startIdx, endIdx, options = {}) {
  const cfg = { ...DEFAULT_ANALYZER_OPTIONS, ...options }
  const start = Math.max(0, startIdx)
  const end = Math.min(points.length - 1, endIdx)

  if (end <= start) {
    return {
      distance_m: 0,
      ascent_m: 0,
      descent_m: 0,
      moving_seconds: 0,
      elapsed_seconds: 0,
      paused_seconds: 0,
      avg_speed_kmh: 0,
      hasTimestamps: false,
      recorded_at: '',
      warnings: ['too_short'],
    }
  }

  let timedPoints = 0
  let firstIso = ''
  for (let i = start; i <= end; i++) {
    if (Number.isFinite(points[i].timeMs)) {
      timedPoints++
      if (!firstIso && points[i].timeIso) {
        firstIso = points[i].timeIso.slice(0, 10)
      }
    }
  }
  const hasTimestamps = timedPoints >= 2

  // 若沒有時間戳，仍計算距離與爬升下降，但標記無時間戳不可直接作為時間樣本
  if (!hasTimestamps) {
    let dist = 0
    let asc = 0
    let desc = 0
    let refEle = points[start].hasEle ? points[start].ele : null

    for (let i = start + 1; i <= end; i++) {
      const prev = points[i - 1]
      const curr = points[i]
      if (curr.segIdx !== prev.segIdx) {
        refEle = curr.hasEle ? curr.ele : null
        continue
      }
      dist += haversineMeters(prev.lat, prev.lon, curr.lat, curr.lon)
      if (curr.hasEle) {
        if (refEle === null) {
          refEle = curr.ele
        } else {
          const diff = curr.ele - refEle
          if (diff >= cfg.eleThresholdM) {
            asc += diff
            refEle = curr.ele
          } else if (diff <= -cfg.eleThresholdM) {
            desc += -diff
            refEle = curr.ele
          }
        }
      }
    }
    return {
      distance_m: Number(dist.toFixed(1)),
      ascent_m: Number(asc.toFixed(1)),
      descent_m: Number(desc.toFixed(1)),
      moving_seconds: 0,
      elapsed_seconds: 0,
      paused_seconds: 0,
      avg_speed_kmh: 0,
      hasTimestamps: false,
      recorded_at: firstIso,
      warnings: ['no_timestamps'],
    }
  }

  // Step 1: 找出每個連續子段（同 segIdx 且無超過 maxGapSec 的中斷），避免滑動視窗跨越休息斷點
  const runs = []
  let runStart = start
  for (let i = start + 1; i <= end; i++) {
    const prev = points[i - 1]
    const curr = points[i]
    const dt =
      Number.isFinite(curr.timeMs) && Number.isFinite(prev.timeMs)
        ? (curr.timeMs - prev.timeMs) / 1000
        : 0
    if (curr.segIdx !== prev.segIdx || dt > cfg.maxGapSec || dt < 0) {
      runs.push([runStart, i - 1])
      runStart = i
    }
  }
  runs.push([runStart, end])

  // Step 2: 滑動視窗淨位移法判斷每一點是否處於移動狀態
  const len = end - start + 1
  const isMoving = new Uint8Array(len)
  const halfWinMs = (cfg.windowSec * 1000) / 2
  const fullWinMs = cfg.windowSec * 1000

  for (const [rStart, rEnd] of runs) {
    if (rEnd <= rStart) continue
    let left = rStart
    let right = rStart

    for (let i = rStart; i <= rEnd; i++) {
      const ti = points[i].timeMs
      if (!Number.isFinite(ti)) continue

      // 先以 i 為中心向左右各擴張 halfWinMs
      while (left < i && Number.isFinite(points[left].timeMs) && ti - points[left].timeMs > halfWinMs) {
        left++
      }
      if (right < i) right = i
      while (
        right < rEnd &&
        Number.isFinite(points[right + 1].timeMs) &&
        points[right + 1].timeMs - ti <= halfWinMs
      ) {
        right++
      }

      // 若靠近起終點導致單側不足，向另一側補足至最多 fullWinMs
      let wLeft = left
      let wRight = right
      while (
        wRight < rEnd &&
        Number.isFinite(points[wLeft].timeMs) &&
        Number.isFinite(points[wRight + 1].timeMs) &&
        points[wRight + 1].timeMs - points[wLeft].timeMs < fullWinMs
      ) {
        wRight++
      }
      while (
        wLeft > rStart &&
        Number.isFinite(points[wLeft - 1].timeMs) &&
        Number.isFinite(points[wRight].timeMs) &&
        points[wRight].timeMs - points[wLeft - 1].timeMs < fullWinMs
      ) {
        wLeft--
      }

      const spanSec =
        Number.isFinite(points[wRight].timeMs) && Number.isFinite(points[wLeft].timeMs)
          ? (points[wRight].timeMs - points[wLeft].timeMs) / 1000
          : 0

      // 計算視窗內三點最大跨距（同時兼容折返之字坡與過濾原地蜘蛛網飄移）
      const dLR = haversineMeters(
        points[wLeft].lat,
        points[wLeft].lon,
        points[wRight].lat,
        points[wRight].lon,
      )
      const dLI = haversineMeters(
        points[wLeft].lat,
        points[wLeft].lon,
        points[i].lat,
        points[i].lon,
      )
      const dIR = haversineMeters(
        points[i].lat,
        points[i].lon,
        points[wRight].lat,
        points[wRight].lon,
      )
      const maxSpanDist = Math.max(dLR, dLI, dIR)

      const effectiveMinDisp =
        spanSec >= cfg.windowSec * 0.85
          ? cfg.minNetDispM
          : Math.max(5, cfg.minNetDispM * (spanSec / Math.max(1, cfg.windowSec)))

      if (maxSpanDist >= effectiveMinDisp) {
        isMoving[i - start] = 1
      }
    }
  }

  // Step 3: 累計距離、爬升、下降、純移動時間與濾除休息時間
  let distanceMeters = 0
  let ascentMeters = 0
  let descentMeters = 0
  let movingSeconds = 0
  let pausedSeconds = 0
  let elapsedSeconds = 0
  let refEle = points[start].hasEle ? points[start].ele : null

  for (let i = start + 1; i <= end; i++) {
    const prev = points[i - 1]
    const curr = points[i]
    const dt =
      Number.isFinite(curr.timeMs) && Number.isFinite(prev.timeMs)
        ? (curr.timeMs - prev.timeMs) / 1000
        : 0

    if (dt < 0) continue

    const sameSeg = curr.segIdx === prev.segIdx
    if (!sameSeg || dt > cfg.maxGapSec) {
      pausedSeconds += dt
      elapsedSeconds += dt
      refEle = curr.hasEle ? curr.ele : null
      continue
    }

    const stepDist = haversineMeters(prev.lat, prev.lon, curr.lat, curr.lon)
    // 過濾異常瞬移漂點（單步 > 60m 且速度 > 28.8 km/h）
    const isGpsSpike = dt > 0 && stepDist > 60 && stepDist / dt > cfg.maxStepSpeedMps

    if (isGpsSpike) {
      pausedSeconds += dt
      elapsedSeconds += dt
      continue
    }

    const stepMoving = isMoving[i - 1 - start] === 1 || isMoving[i - start] === 1
    if (stepMoving) {
      movingSeconds += dt
      distanceMeters += stepDist
      if (curr.hasEle) {
        if (refEle === null) {
          refEle = curr.ele
        } else {
          const diff = curr.ele - refEle
          if (diff >= cfg.eleThresholdM) {
            ascentMeters += diff
            refEle = curr.ele
          } else if (diff <= -cfg.eleThresholdM) {
            descentMeters += -diff
            refEle = curr.ele
          }
        }
      }
    } else {
      pausedSeconds += dt
    }
    elapsedSeconds += dt
  }

  const avgSpeedKmh = movingSeconds > 0 ? (distanceMeters / 1000) / (movingSeconds / 3600) : 0
  const warnings = []
  if (movingSeconds < 30 || distanceMeters < 30) {
    warnings.push('too_short')
  }
  if (avgSpeedKmh > cfg.maxRealisticSpeedKmh) {
    warnings.push('too_fast')
  }
  if (elapsedSeconds > 300 && movingSeconds / elapsedSeconds < 0.2) {
    warnings.push('mostly_paused')
  }

  return {
    distance_m: Number(distanceMeters.toFixed(1)),
    ascent_m: Number(ascentMeters.toFixed(1)),
    descent_m: Number(descentMeters.toFixed(1)),
    moving_seconds: Math.round(movingSeconds),
    elapsed_seconds: Math.round(elapsedSeconds),
    paused_seconds: Math.round(pausedSeconds),
    avg_speed_kmh: Number(avgSpeedKmh.toFixed(2)),
    hasTimestamps: true,
    recorded_at: firstIso,
    warnings,
  }
}

/**
 * 依據地標地理圍欄自動偵測經過點位，並切出所有有向相鄰路段 A → B
 */
export function matchLandmarksAndSplit(points, landmarks, options = {}) {
  const cfg = { ...DEFAULT_ANALYZER_OPTIONS, ...options }

  if (!Array.isArray(points) || points.length < 2) {
    return {
      visits: [],
      segments: [],
      overall: computeSliceMetrics(points || [], 0, (points?.length || 1) - 1, cfg),
    }
  }

  // 1. 軌跡外框預過濾地標（減少距離計算量）
  let minLat = Infinity
  let maxLat = -Infinity
  let minLon = Infinity
  let maxLon = -Infinity
  for (const p of points) {
    if (p.lat < minLat) minLat = p.lat
    if (p.lat > maxLat) maxLat = p.lat
    if (p.lon < minLon) minLon = p.lon
    if (p.lon > maxLon) maxLon = p.lon
  }
  const padDeg = 0.006 // 約 660 公尺安全緩衝
  const candidates = (landmarks || []).filter(
    (lm) =>
      lm &&
      Number.isFinite(Number(lm.lat)) &&
      Number.isFinite(Number(lm.lon)) &&
      Number(lm.lat) >= minLat - padDeg &&
      Number(lm.lat) <= maxLat + padDeg &&
      Number(lm.lon) >= minLon - padDeg &&
      Number(lm.lon) <= maxLon + padDeg,
  )

  // 2. 掃描軌跡，偵測進入地標圍欄的序列
  const rawVisits = []
  let activeVisit = null

  for (let i = 0; i < points.length; i++) {
    const pt = points[i]
    let matchedLm = null
    let matchedDist = Infinity

    for (const lm of candidates) {
      const radius = Math.max(15, Number(lm.radius_m) || 45)
      // 快速經緯度初篩（1度緯度約 111km）
      if (Math.abs(pt.lat - lm.lat) > radius / 80000) continue
      if (Math.abs(pt.lon - lm.lon) > radius / 70000) continue
      const d = haversineMeters(pt.lat, pt.lon, lm.lat, lm.lon)
      if (d <= radius && d < matchedDist) {
        matchedDist = d
        matchedLm = lm
      }
    }

    if (matchedLm) {
      if (activeVisit && activeVisit.landmark.id === matchedLm.id) {
        activeVisit.exitIdx = i
        if (matchedDist < activeVisit.minDistM) {
          activeVisit.minDistM = matchedDist
          activeVisit.closestIdx = i
        }
      } else {
        if (activeVisit) rawVisits.push(activeVisit)
        activeVisit = {
          landmark: matchedLm,
          enterIdx: i,
          exitIdx: i,
          closestIdx: i,
          minDistM: matchedDist,
        }
      }
    } else if (activeVisit) {
      rawVisits.push(activeVisit)
      activeVisit = null
    }
  }
  if (activeVisit) rawVisits.push(activeVisit)

  // 3. 合併同一地標短時間內的邊界進出抖動（避免在營地或山頂走動造成假切段）
  const visits = []
  for (const v of rawVisits) {
    const prev = visits[visits.length - 1]
    if (prev && prev.landmark.id === v.landmark.id) {
      const prevTime = points[prev.exitIdx]?.timeMs
      const currTime = points[v.enterIdx]?.timeMs
      const gapSec =
        Number.isFinite(prevTime) && Number.isFinite(currTime)
          ? (currTime - prevTime) / 1000
          : null
      const idxGap = v.enterIdx - prev.exitIdx
      const shouldMerge =
        gapSec !== null ? gapSec <= cfg.bounceMergeSec : idxGap <= 10
      if (shouldMerge) {
        prev.exitIdx = v.exitIdx
        if (v.minDistM < prev.minDistM) {
          prev.minDistM = v.minDistM
          prev.closestIdx = v.closestIdx
        }
        continue
      }
    }
    visits.push(v)
  }

  // 4. 切出每一對連續且不同地標的有向路段 A → B
  const segments = []
  for (let k = 0; k < visits.length - 1; k++) {
    const fromV = visits[k]
    const toV = visits[k + 1]
    if (fromV.landmark.id === toV.landmark.id) continue

    let sliceStart = fromV.exitIdx
    let sliceEnd = toV.enterIdx
    if (sliceStart >= sliceEnd) {
      sliceStart = fromV.closestIdx
      sliceEnd = toV.closestIdx
    }
    if (sliceStart >= sliceEnd) continue

    const metrics = computeSliceMetrics(points, sliceStart, sliceEnd, cfg)
    const hasBlockingWarning =
      metrics.warnings.includes('no_timestamps') ||
      metrics.warnings.includes('too_short') ||
      metrics.warnings.includes('too_fast')

    segments.push({
      key: `${k}_${fromV.landmark.id}_${toV.landmark.id}`,
      fromLandmark: fromV.landmark,
      toLandmark: toV.landmark,
      from_landmark_id: fromV.landmark.id,
      to_landmark_id: toV.landmark.id,
      sliceStart,
      sliceEnd,
      ...metrics,
      selected: !hasBlockingWarning,
      trackPreview: downsampleCoords(points, sliceStart, sliceEnd, 120),
    })
  }

  const overall = computeSliceMetrics(points, 0, points.length - 1, cfg)
  return { visits, segments, overall }
}

/**
 * 查詢任兩地標之間的最短實測路徑（Dijkstra，以中位數純行走時間為權重）
 */
export function findShortestSegmentPath(fromLandmarkId, toLandmarkId, edges) {
  if (!fromLandmarkId || !toLandmarkId || fromLandmarkId === toLandmarkId) {
    return { found: false, legs: [] }
  }

  const adj = new Map()
  for (const edge of edges || []) {
    if (!edge || !edge.from_landmark_id || !edge.to_landmark_id) continue
    if (!adj.has(edge.from_landmark_id)) {
      adj.set(edge.from_landmark_id, [])
    }
    adj.get(edge.from_landmark_id).push(edge)
  }

  const dist = new Map()
  const prevEdge = new Map()
  const visited = new Set()

  dist.set(fromLandmarkId, 0)

  while (true) {
    let currId = null
    let bestCost = Infinity
    for (const [nodeId, cost] of dist.entries()) {
      if (!visited.has(nodeId) && cost < bestCost) {
        bestCost = cost
        currId = nodeId
      }
    }
    if (currId === null || currId === toLandmarkId) break
    visited.add(currId)

    const outEdges = adj.get(currId) || []
    for (const edge of outEdges) {
      const weight = Math.max(0.1, Number(edge.median_moving_mins) || 0.1)
      const nextCost = bestCost + weight
      if (nextCost < (dist.get(edge.to_landmark_id) ?? Infinity)) {
        dist.set(edge.to_landmark_id, nextCost)
        prevEdge.set(edge.to_landmark_id, edge)
      }
    }
  }

  if (!prevEdge.has(toLandmarkId)) {
    return { found: false, legs: [] }
  }

  const legs = []
  let cursor = toLandmarkId
  let guard = 0
  while (cursor !== fromLandmarkId && guard < 500) {
    const edge = prevEdge.get(cursor)
    if (!edge) break
    legs.push(edge)
    cursor = edge.from_landmark_id
    guard++
  }
  legs.reverse()

  let totalMedianMins = 0
  let totalP25Mins = 0
  let totalP75Mins = 0
  let totalDistanceKm = 0
  let totalAscentM = 0
  let totalDescentM = 0
  let minSampleCount = Infinity

  for (const leg of legs) {
    totalMedianMins += Number(leg.median_moving_mins) || 0
    totalP25Mins += Number(leg.p25_moving_mins) || 0
    totalP75Mins += Number(leg.p75_moving_mins) || 0
    totalDistanceKm += Number(leg.median_distance_km) || 0
    totalAscentM += Number(leg.median_ascent_m) || 0
    totalDescentM += Number(leg.median_descent_m) || 0
    minSampleCount = Math.min(minSampleCount, Number(leg.sample_count) || 0)
  }

  return {
    found: true,
    legs,
    totalMedianMins: Number(totalMedianMins.toFixed(1)),
    totalP25Mins: Number(totalP25Mins.toFixed(1)),
    totalP75Mins: Number(totalP75Mins.toFixed(1)),
    totalDistanceKm: Number(totalDistanceKm.toFixed(2)),
    totalAscentM: Math.round(totalAscentM),
    totalDescentM: Math.round(totalDescentM),
    minSampleCount: minSampleCount === Infinity ? 0 : minSampleCount,
  }
}

/**
 * GPS 軌跡漂移與瞬移飛點自動清洗器
 * 1. 移除單點與多點群聚瞬移（例如室內山屋／深谷失去訊號跳回基地台座標再跳回來）
 * 2. 移除急折 V 型側跳飛點（單點側飄 >50m 後立刻彈回原路線）
 * 3. 在真實訊號中斷／跨日斷點處切割 subSegId，避免地圖畫出橫跨山谷的直線與產生假速度
 * 4. 清除開頭冷啟動與結尾孤立漂移碎片
 */
export function sanitizeGpxTrackPoints(rawPoints, options = {}) {
  const cfg = {
    maxSpeedMps: 6.5, // ~23.4 km/h（涵蓋越野跑下坡，過濾瞬移與基地台飛點）
    gpsJitterM: 45,
    maxGapSec: DEFAULT_ANALYZER_OPTIONS.maxGapSec,
    gapBreakDistM: 220,
    lookaheadPts: 250,
    lookaheadSec: 3600,
    ...options,
  }

  if (!Array.isArray(rawPoints) || rawPoints.length === 0) {
    return { points: [], removedSpikeCount: 0, subSegmentCount: 0 }
  }

  const n = rawPoints.length
  const kept = []
  let removedSpikeCount = 0
  let currentSubSeg = 0
  let anchor = null

  const getDtSec = (a, b) => {
    if (!Number.isFinite(a?.timeMs) || !Number.isFinite(b?.timeMs)) return null
    return (b.timeMs - a.timeMs) / 1000
  }

  const isReasonableStep = (a, b) => {
    const dist = haversineMeters(a.lat, a.lon, b.lat, b.lon)
    const dt = getDtSec(a, b)
    if (dt === null) {
      return dist <= cfg.gapBreakDistM
    }
    if (dt < 0) return false
    const allowed = cfg.gpsJitterM + dt * cfg.maxSpeedMps
    return dist <= allowed
  }

  // 檢查從 idx 開始是否為真實持續行走軌跡（而非靜止基地台飄移或孤立飛點）
  const hasSustainedTrailFrom = (startIdx) => {
    const base = rawPoints[startIdx]
    let validChain = 1
    let prev = base
    let maxDisp = 0

    for (let j = startIdx + 1; j < Math.min(n, startIdx + 12); j++) {
      const cand = rawPoints[j]
      if (cand.segIdx !== base.segIdx) break
      if (isReasonableStep(prev, cand)) {
        validChain++
        maxDisp = Math.max(maxDisp, haversineMeters(base.lat, base.lon, cand.lat, cand.lon))
        prev = cand
        if (validChain >= 5 && maxDisp >= 35) return true
      }
    }
    return validChain >= 6 && maxDisp >= 25
  }

  let i = 0
  let curSubSegCount = 0
  while (i < n) {
    const curr = rawPoints[i]
    if (!anchor) {
      anchor = curr
      kept.push({ ...curr, subSegId: currentSubSeg })
      curSubSegCount = 1
      i++
      continue
    }

    const dt = getDtSec(anchor, curr)
    const dist = haversineMeters(anchor.lat, anchor.lon, curr.lat, curr.lon)
    const segChanged = curr.segIdx !== anchor.segIdx

    // Case 1: 時間倒退（多日檔合併順序錯亂或裝置時鐘異常）
    if (!segChanged && dt !== null && dt < 0) {
      if (dist > cfg.gapBreakDistM) {
        currentSubSeg++
        anchor = curr
        kept.push({ ...curr, subSegId: currentSubSeg })
        curSubSegCount = 1
      } else {
        removedSpikeCount++
      }
      i++
      continue
    }

    // Case 2: 明確的 <trkseg> 切換或長時間訊號中斷
    // 若隔天在同一個山屋／營地（<= 250m）接續起走，維持同一 subSegId；僅在真正空間大跳躍（> 250m）時切新子段
    if (
      segChanged ||
      (dt !== null && dt > cfg.maxGapSec && dist > 250)
    ) {
      if (dist > 250) {
        currentSubSeg++
        curSubSegCount = 0
      }
      anchor = curr
      kept.push({ ...curr, subSegId: currentSubSeg })
      curSubSegCount++
      i++
      continue
    }

    // Case 3: 偵測不可能的瞬移／基地台飛點（單步超速或瞬間大跳躍）
    const allowedDist =
      dt !== null ? cfg.gpsJitterM + dt * cfg.maxSpeedMps : cfg.gapBreakDistM
    const isTeleport =
      dist > allowedDist || (dist > cfg.gapBreakDistM && (dt === null || dt <= 45))

    if (isTeleport) {
      // 開頭冷啟動保護：若目前子段僅有 <=3 點且 curr 之後是真實連續軌跡，直接切入真實軌跡（後續清除冷啟動碎片）
      if (curSubSegCount <= 3 && hasSustainedTrailFrom(i)) {
        currentSubSeg++
        anchor = curr
        kept.push({ ...curr, subSegId: currentSubSeg })
        curSubSegCount = 1
        i++
        continue
      }

      // 往前掃描看是否會回到原本的 anchor 附近（典型基地台／山屋漂移回彈）
      let returnIdx = -1
      const maxScan = Math.min(n, i + cfg.lookaheadPts)
      for (let k = i + 1; k < maxScan; k++) {
        const fut = rawPoints[k]
        if (fut.segIdx !== anchor.segIdx) break
        const dtAnchorToFut = getDtSec(anchor, fut)
        if (dtAnchorToFut !== null && dtAnchorToFut > cfg.lookaheadSec) break
        if (dtAnchorToFut !== null && dtAnchorToFut < 0) continue

        const distBack = haversineMeters(anchor.lat, anchor.lon, fut.lat, fut.lon)
        const maxWalkBack =
          dtAnchorToFut !== null
            ? Math.min(400, cfg.gpsJitterM + dtAnchorToFut * 1.3)
            : 150
        if (distBack <= maxWalkBack && distBack < dist * 0.35) {
          returnIdx = k
          break
        }
      }

      if (returnIdx !== -1) {
        // 整段瞬移群聚全數丟棄
        removedSpikeCount += returnIdx - i
        i = returnIdx
        continue
      }

      // 若沒回到 anchor：檢查 curr 是否開啟了一段真實的新軌跡（例如訊號大斷點）
      if (hasSustainedTrailFrom(i)) {
        currentSubSeg++
        anchor = curr
        kept.push({ ...curr, subSegId: currentSubSeg })
        curSubSegCount = 1
        i++
        continue
      }

      // 否則就是孤立飛點／尾端漂移，直接丟棄
      removedSpikeCount++
      i++
      continue
    }

    // 正常步幅但單步空間距離仍極大（例如低頻省電模式漏記超過 800m）：安全切斷子段避免橫切地形
    if (dist > 800) {
      currentSubSeg++
      curSubSegCount = 0
    }

    anchor = curr
    kept.push({ ...curr, subSegId: currentSubSeg })
    curSubSegCount++
    i++
  }

  // Pass 2: 清除單點急折 V 型側跳飛點（側跳 >50m 後 1 步內彈回）
  const noVSpikes = []
  for (let idx = 0; idx < kept.length; idx++) {
    const pt = kept[idx]
    if (idx > 0 && idx < kept.length - 1) {
      const prev = kept[idx - 1]
      const next = kept[idx + 1]
      if (prev.subSegId === pt.subSegId && next.subSegId === pt.subSegId) {
        const dPrev = haversineMeters(prev.lat, prev.lon, pt.lat, pt.lon)
        const dNext = haversineMeters(pt.lat, pt.lon, next.lat, next.lon)
        const dSpan = haversineMeters(prev.lat, prev.lon, next.lat, next.lon)
        const dtSpan = getDtSec(prev, next)
        if (
          dPrev > 50 &&
          dNext > 50 &&
          dSpan < Math.min(dPrev, dNext) * 0.35 &&
          (dtSpan === null || dtSpan <= 180)
        ) {
          removedSpikeCount++
          continue
        }
      }
    }
    noVSpikes.push(pt)
  }

  // Pass 3: 移除極短的孤立漂移碎片（< 3 點或位移 < 20m，避免冷啟動殘留點拉大外框）
  const groups = new Map()
  for (const pt of noVSpikes) {
    if (!groups.has(pt.subSegId)) groups.set(pt.subSegId, [])
    groups.get(pt.subSegId).push(pt)
  }

  const finalPoints = []
  let reindexedSubSeg = 0
  const groupList = Array.from(groups.values())
  const keepSmallFallback = groupList.every((g) => g.length < 3)

  for (const grp of groupList) {
    if (!keepSmallFallback && grp.length < 3) {
      removedSpikeCount += grp.length
      continue
    }
    if (!keepSmallFallback && groupList.length > 1) {
      let span = 0
      for (let k = 1; k < grp.length; k++) {
        span = Math.max(span, haversineMeters(grp[0].lat, grp[0].lon, grp[k].lat, grp[k].lon))
      }
      if (span < 20 && grp.length < 8) {
        removedSpikeCount += grp.length
        continue
      }
    }
    for (const pt of grp) {
      finalPoints.push({
        ...pt,
        index: finalPoints.length,
        subSegId: reindexedSubSeg,
      })
    }
    reindexedSubSeg++
  }

  return {
    points: finalPoints,
    removedSpikeCount,
    subSegmentCount: reindexedSubSeg,
  }
}

/**
 * 將預覽折線統一正規化為多段折線陣列 `[[[lat, lon], ...], ...]`
 * - 新版多段陣列已於全解析度清洗階段依真實斷點切分，預設不再誤砍長程路線（僅保留極端 >2500m 防呆）
 * - 舊版扁平陣列（如 50km 壓成 100 點、相鄰點距約 500m）以 1800m 門檻濾除跨山脈飛點直線
 */
export function normalizePreviewSegments(rawCoords, legacyMaxJumpM = 1800) {
  if (!Array.isArray(rawCoords) || rawCoords.length === 0) return []

  const splitSingleLine = (line, jumpLimitM) => {
    const segs = []
    let cur = []
    for (const pt of line) {
      if (!Array.isArray(pt) || pt.length < 2) continue
      const lat = Number(pt[0])
      const lon = Number(pt[1])
      if (!Number.isFinite(lat) || !Number.isFinite(lon)) continue
      if (cur.length > 0 && jumpLimitM > 0) {
        const prev = cur[cur.length - 1]
        if (haversineMeters(prev[0], prev[1], lat, lon) > jumpLimitM) {
          if (cur.length >= 2) segs.push(cur)
          cur = []
        }
      }
      cur.push([lat, lon])
    }
    if (cur.length >= 2) segs.push(cur)
    return segs
  }

  // 判斷是舊版扁平 [[lat, lon], ...] 還是新版多段 [[[lat, lon], ...], ...]
  const first = rawCoords[0]
  if (Array.isArray(first) && typeof first[0] === 'number') {
    return splitSingleLine(rawCoords, legacyMaxJumpM)
  }

  const out = []
  for (const part of rawCoords) {
    if (Array.isArray(part) && part.length >= 2) {
      out.push(...splitSingleLine(part, 2500))
    }
  }
  return out
}

/**
 * 將原始完整 GPX 軌跡跑完「GPS 漂移／飛點清洗 + 滑動視窗去休 + 4m 高程遲滯濾波」，
 * 產出精簡累積軌跡陣列，供日後查詢地圖上「任意兩點 A → B」做 O(1) 相減試算。
 *
 * 每點格式：[lat, lon, ele, cumDistM, cumAscM, cumDescM, cumMovingSec, cumElapsedSec, subSegId]
 */
export function buildCleanedCumulativeTrack(rawPoints, options = {}) {
  const cfg = { ...DEFAULT_ANALYZER_OPTIONS, sampleStepM: 20, maxPoints: 2500, ...options }
  if (!Array.isArray(rawPoints) || rawPoints.length < 2) {
    throw new Error('軌跡點不足（需至少 2 個點）')
  }

  // Step 0: 先徹底清除瞬移飛點、基地台漂移群聚與急折 V 型刺點
  const sanitized = sanitizeGpxTrackPoints(rawPoints, {
    maxGapSec: cfg.maxGapSec,
  })
  const points = sanitized.points
  if (points.length < 2) {
    throw new Error('清除 GPS 漂移點後有效軌跡點不足（需至少 2 個點）')
  }

  let timedPoints = 0
  let firstIso = ''
  for (let i = 0; i < points.length; i++) {
    if (Number.isFinite(points[i].timeMs)) {
      timedPoints++
      if (!firstIso && points[i].timeIso) {
        firstIso = points[i].timeIso.slice(0, 10)
      }
    }
  }
  const hasTimestamps = timedPoints >= 2

  // Step 1: 切割連續段並計算每一點的滑動視窗移動狀態
  const n = points.length
  const isMoving = new Uint8Array(n)
  if (hasTimestamps) {
    const runs = []
    let runStart = 0
    for (let i = 1; i < n; i++) {
      const prev = points[i - 1]
      const curr = points[i]
      const dt =
        Number.isFinite(curr.timeMs) && Number.isFinite(prev.timeMs)
          ? (curr.timeMs - prev.timeMs) / 1000
          : 0
      if (curr.subSegId !== prev.subSegId || dt > cfg.maxGapSec || dt < 0) {
        runs.push([runStart, i - 1])
        runStart = i
      }
    }
    runs.push([runStart, n - 1])

    const halfWinMs = (cfg.windowSec * 1000) / 2
    const fullWinMs = cfg.windowSec * 1000

    for (const [rStart, rEnd] of runs) {
      if (rEnd <= rStart) continue
      let left = rStart
      let right = rStart

      for (let i = rStart; i <= rEnd; i++) {
        const ti = points[i].timeMs
        if (!Number.isFinite(ti)) continue

        while (left < i && Number.isFinite(points[left].timeMs) && ti - points[left].timeMs > halfWinMs) {
          left++
        }
        if (right < i) right = i
        while (
          right < rEnd &&
          Number.isFinite(points[right + 1].timeMs) &&
          points[right + 1].timeMs - ti <= halfWinMs
        ) {
          right++
        }

        let wLeft = left
        let wRight = right
        while (
          wRight < rEnd &&
          Number.isFinite(points[wLeft].timeMs) &&
          Number.isFinite(points[wRight + 1].timeMs) &&
          points[wRight + 1].timeMs - points[wLeft].timeMs < fullWinMs
        ) {
          wRight++
        }
        while (
          wLeft > rStart &&
          Number.isFinite(points[wLeft - 1].timeMs) &&
          Number.isFinite(points[wRight].timeMs) &&
          points[wRight].timeMs - points[wLeft - 1].timeMs < fullWinMs
        ) {
          wLeft--
        }

        const spanSec =
          Number.isFinite(points[wRight].timeMs) && Number.isFinite(points[wLeft].timeMs)
            ? (points[wRight].timeMs - points[wLeft].timeMs) / 1000
            : 0

        const effort3d = (a, b) => {
          const horiz = haversineMeters(a.lat, a.lon, b.lat, b.lon)
          const dEle =
            a.hasEle && b.hasEle
              ? Math.max(0, Math.abs(b.ele - a.ele) - cfg.eleNoiseFloorM) * cfg.eleEffortWeight
              : 0
          return Math.hypot(horiz, dEle)
        }

        // 以視窗起點→終點淨位移為主，避免山屋內偶發單點飄移把整個靜止區間誤判成移動
        const netDisp = effort3d(points[wLeft], points[wRight])
        const effectiveMinDisp =
          spanSec >= cfg.windowSec * 0.85
            ? cfg.minNetDispM
            : Math.max(5, cfg.minNetDispM * (spanSec / Math.max(1, cfg.windowSec)))

        if (netDisp >= effectiveMinDisp) {
          isMoving[i] = 1
        }
      }

      // 短於 minPauseSec（預設 3 分鐘）的零星停頓（喘氣、喝水、拉繩排隊）還原為正常行進，
      // 僅扣除真正的大休、午餐、忘記暫停與山屋過夜
      let pStart = -1
      for (let i = rStart; i <= rEnd; i++) {
        if (isMoving[i] === 0) {
          if (pStart === -1) pStart = i
        } else if (pStart !== -1) {
          const t0 = points[pStart].timeMs
          const t1 = points[i].timeMs
          const durSec = Number.isFinite(t0) && Number.isFinite(t1) ? (t1 - t0) / 1000 : 0
          if (durSec < cfg.minPauseSec) {
            for (let k = pStart; k < i; k++) isMoving[k] = 1
          }
          pStart = -1
        }
      }
      if (pStart !== -1) {
        const t0 = points[pStart].timeMs
        const t1 = points[rEnd].timeMs
        const durSec = Number.isFinite(t0) && Number.isFinite(t1) ? (t1 - t0) / 1000 : 0
        if (durSec < cfg.minPauseSec) {
          for (let k = pStart; k <= rEnd; k++) isMoving[k] = 1
        }
      }
    }
  }

  // Step 2: 掃描清洗後的點位，計算累積數值（含異常高程跳變防護）
  const cumDist = new Float64Array(n)
  const cumAsc = new Float64Array(n)
  const cumDesc = new Float64Array(n)
  const cumMov = new Float64Array(n)
  const cumEla = new Float64Array(n)

  let distAcc = 0
  let ascAcc = 0
  let descAcc = 0
  let movAcc = 0
  let elaAcc = 0
  let refEle = points[0].hasEle ? points[0].ele : null

  const applyEleDiff = (curr, stepDist) => {
    if (!curr.hasEle) return
    if (refEle === null) {
      refEle = curr.ele
      return
    }
    const diff = curr.ele - refEle
    // 防護單點異常高程飆升／暴跌（例如 GPS 失鎖瞬間海拔亂跳 300m）
    const maxPlausibleEleDelta = Math.max(45, stepDist * 2.5 + 20)
    if (Math.abs(diff) > maxPlausibleEleDelta) {
      return
    }
    if (diff >= cfg.eleThresholdM) {
      ascAcc += diff
      refEle = curr.ele
    } else if (diff <= -cfg.eleThresholdM) {
      descAcc += -diff
      refEle = curr.ele
    }
  }

  for (let i = 1; i < n; i++) {
    const prev = points[i - 1]
    const curr = points[i]
    const sameSubSeg = curr.subSegId === prev.subSegId

    if (!hasTimestamps) {
      if (sameSubSeg) {
        const stepDist = haversineMeters(prev.lat, prev.lon, curr.lat, curr.lon)
        distAcc += stepDist
        applyEleDiff(curr, stepDist)
      } else {
        refEle = curr.hasEle ? curr.ele : null
      }
    } else {
      const dt =
        Number.isFinite(curr.timeMs) && Number.isFinite(prev.timeMs)
          ? (curr.timeMs - prev.timeMs) / 1000
          : 0
      if (dt >= 0) {
        if (!sameSubSeg || dt > cfg.maxGapSec) {
          elaAcc += dt
          refEle = curr.hasEle ? curr.ele : null
        } else {
          const stepDist = haversineMeters(prev.lat, prev.lon, curr.lat, curr.lon)
          const stepEleDiff =
            prev.hasEle && curr.hasEle
              ? Math.max(0, Math.abs(curr.ele - prev.ele) - 2.0) * cfg.eleEffortWeight
              : 0
          const stepEffort = Math.hypot(stepDist, stepEleDiff)
          const isStationaryGap = dt > 120 && stepEffort < 22 && stepEffort / dt < 0.12
          if (!isStationaryGap && (isMoving[i - 1] === 1 || isMoving[i] === 1)) {
            movAcc += dt
            distAcc += stepDist
            applyEleDiff(curr, stepDist)
          }
          elaAcc += dt
        }
      }
    }

    cumDist[i] = distAcc
    cumAsc[i] = ascAcc
    cumDesc[i] = descAcc
    cumMov[i] = movAcc
    cumEla[i] = elaAcc
  }

  // Step 3: 依移動距離精簡點數，並在靜止休息時抑制蜘蛛網亂飄座標
  const effectiveStepM = Math.max(
    cfg.sampleStepM,
    distAcc / Math.max(100, cfg.maxPoints - 50),
  )

  const packedPoints = []
  let lastKeptDist = -Infinity
  let lastKeptEle = points[0].ele
  let lastKeptSubSeg = -1
  let minLat = Infinity
  let maxLat = -Infinity
  let minLon = Infinity
  let maxLon = -Infinity

  const pushPacked = (idx) => {
    const p = points[idx]
    const lat = Number(p.lat.toFixed(6))
    const lon = Number(p.lon.toFixed(6))
    if (lat < minLat) minLat = lat
    if (lat > maxLat) maxLat = lat
    if (lon < minLon) minLon = lon
    if (lon > maxLon) maxLon = lon
    packedPoints.push([
      lat,
      lon,
      Number((p.ele || 0).toFixed(1)),
      Math.round(cumDist[idx]),
      Math.round(cumAsc[idx]),
      Math.round(cumDesc[idx]),
      Math.round(cumMov[idx]),
      Math.round(cumEla[idx]),
      p.subSegId,
    ])
    lastKeptDist = cumDist[idx]
    lastKeptEle = p.ele || 0
    lastKeptSubSeg = p.subSegId
  }

  pushPacked(0)
  for (let i = 1; i < n - 1; i++) {
    const subSegChanged = points[i].subSegId !== lastKeptSubSeg
    // 靜止休息期間不輸出飄移點（但子段切換或剛恢復移動時會輸出）
    if (hasTimestamps && !subSegChanged && isMoving[i] === 0 && isMoving[i - 1] === 0) {
      continue
    }
    const distDelta = cumDist[i] - lastKeptDist
    const eleDelta = Math.abs((points[i].ele || 0) - lastKeptEle)
    const nextSubSegChanges = points[i + 1].subSegId !== points[i].subSegId
    if (
      subSegChanged ||
      nextSubSegChanges ||
      distDelta >= effectiveStepM ||
      (distDelta >= 5 && eleDelta >= 15)
    ) {
      pushPacked(i)
    }
  }
  if (n > 1) {
    const lastIdx = n - 1
    if (
      packedPoints.length === 0 ||
      points[lastIdx].subSegId !== lastKeptSubSeg ||
      Math.round(cumDist[lastIdx]) !== packedPoints[packedPoints.length - 1][3] ||
      Math.round(cumMov[lastIdx]) !== packedPoints[packedPoints.length - 1][6]
    ) {
      pushPacked(lastIdx)
    }
  }

  // Step 4: 依 subSegId 分組產出多段預覽折線（最多 260 點，絕不在斷點拉直線）
  const groupedPacked = []
  for (const pt of packedPoints) {
    const segId = pt[8] ?? 0
    const lastGrp = groupedPacked[groupedPacked.length - 1]
    if (!lastGrp || lastGrp.segId !== segId) {
      groupedPacked.push({ segId, pts: [pt] })
    } else {
      lastGrp.pts.push(pt)
    }
  }

  const previewMaxTotal = 600
  const totalKeptPts = packedPoints.length
  const previewCoords = []
  for (const grp of groupedPacked) {
    if (grp.pts.length < 2) continue
    const quota = Math.max(
      2,
      Math.round((grp.pts.length / Math.max(1, totalKeptPts)) * previewMaxTotal),
    )
    const segLine = []
    if (grp.pts.length <= quota) {
      for (const pt of grp.pts) {
        segLine.push([Number(pt[0].toFixed(5)), Number(pt[1].toFixed(5))])
      }
    } else {
      const step = (grp.pts.length - 1) / (quota - 1)
      for (let k = 0; k < quota; k++) {
        const pt = grp.pts[Math.round(k * step)]
        segLine.push([Number(pt[0].toFixed(5)), Number(pt[1].toFixed(5))])
      }
    }
    if (segLine.length >= 2) {
      previewCoords.push(segLine)
    }
  }

  const pausedSec = Math.max(0, Math.round(elaAcc - movAcc))
  const avgSpeedKmh = movAcc > 0 ? (distAcc / 1000) / (movAcc / 3600) : 0
  const warnings = []
  if (!hasTimestamps) warnings.push('no_timestamps')
  if (distAcc < 50 || (hasTimestamps && movAcc < 30)) warnings.push('too_short')
  if (hasTimestamps && avgSpeedKmh > cfg.maxRealisticSpeedKmh) warnings.push('too_fast')

  return {
    packedPoints,
    previewCoords,
    bbox: {
      min_lat: minLat,
      max_lat: maxLat,
      min_lon: minLon,
      max_lon: maxLon,
    },
    summary: {
      raw_point_count: rawPoints.length,
      removed_spike_count: sanitized.removedSpikeCount,
      sub_segment_count: sanitized.subSegmentCount,
      point_count: packedPoints.length,
      total_distance_m: Number(distAcc.toFixed(1)),
      total_ascent_m: Math.round(ascAcc),
      total_descent_m: Math.round(descAcc),
      total_moving_seconds: Math.round(movAcc),
      total_elapsed_seconds: Math.round(elaAcc),
      total_paused_seconds: pausedSec,
      avg_speed_kmh: Number(avgSpeedKmh.toFixed(2)),
      hasTimestamps,
      recorded_at: firstIso,
      warnings,
    },
  }
}

/**
 * 從一條精簡累積軌跡中，抽取「經過點 A → 經過點 B」的直接有向區段（支援單攻來回、環狀與多段斷點防呆）
 */
/**
 * 自動切除 A → B 之間的中途支線繞路／O 型環（例如山屋出發先去撿其他山頭再回山屋才往目標 B）
 */
export function eraseDetourLoops(
  packedPoints,
  startIdx,
  endIdx,
  joinRadiusM = 70,
  minLoopDistM = 400,
  maxEleDiffM = 35,
) {
  if (endIdx <= startIdx) return [[startIdx, endIdx]]

  const cellSize = 0.00075
  const grid = new Map()
  for (let k = startIdx; k <= endIdx; k++) {
    const pt = packedPoints[k]
    const key = `${Math.floor(pt[0] / cellSize)},${Math.floor(pt[1] / cellSize)}`
    if (!grid.has(key)) grid.set(key, [])
    grid.get(key).push(k)
  }

  const keptSpans = []
  let curSpanStart = startIdx
  let i = startIdx

  while (i < endIdx) {
    const ptI = packedPoints[i]
    const latI = ptI[0]
    const lonI = ptI[1]
    const eleI = ptI[2]
    const distI = ptI[3]
    const cx = Math.floor(latI / cellSize)
    const cy = Math.floor(lonI / cellSize)

    let bestJ = -1
    for (let dx = -1; dx <= 1; dx++) {
      for (let dy = -1; dy <= 1; dy++) {
        const bucket = grid.get(`${cx + dx},${cy + dy}`)
        if (!bucket) continue
        for (let bi = bucket.length - 1; bi >= 0; bi--) {
          const j = bucket[bi]
          if (j <= i + 3 || j <= bestJ) break
          const ptJ = packedPoints[j]
          if (ptJ[3] - distI < minLoopDistM) break
          if (Math.abs(ptJ[2] - eleI) > maxEleDiffM) continue
          if (haversineMeters(latI, lonI, ptJ[0], ptJ[1]) <= joinRadiusM) {
            bestJ = j
            break
          }
        }
      }
    }

    if (bestJ !== -1) {
      if (i > curSpanStart) keptSpans.push([curSpanStart, i])
      curSpanStart = bestJ
      i = bestJ
    } else {
      i++
    }
  }

  if (endIdx >= curSpanStart) keptSpans.push([curSpanStart, endIdx])
  return keptSpans.length > 0 ? keptSpans : [[startIdx, endIdx]]
}

export function extractSegmentBetweenPoints(
  packedPoints,
  fromLat,
  fromLon,
  toLat,
  toLon,
  radiusM = 60,
) {
  if (!Array.isArray(packedPoints) || packedPoints.length < 2) return null

  const findPasses = (targetLat, targetLon) => {
    const passes = []
    let active = null
    const latMargin = radiusM / 80000
    const lonMargin = radiusM / 70000

    for (let i = 0; i < packedPoints.length; i++) {
      const pt = packedPoints[i]
      if (Math.abs(pt[0] - targetLat) <= latMargin && Math.abs(pt[1] - targetLon) <= lonMargin) {
        const d = haversineMeters(pt[0], pt[1], targetLat, targetLon)
        if (d <= radiusM) {
          if (!active) {
            active = { idx: i, minDistM: d }
          } else if (d < active.minDistM) {
            active.idx = i
            active.minDistM = d
          }
          continue
        }
      }
      if (active) {
        passes.push(active)
        active = null
      }
    }
    if (active) passes.push(active)
    return passes
  }

  const passesA = findPasses(fromLat, fromLon)
  const passesB = findPasses(toLat, toLon)
  if (passesA.length === 0 || passesB.length === 0) return null

  let best = null

  for (let bi = 0; bi < passesB.length; bi++) {
    const pb = passesB[bi]
    let latestA = null
    for (let ai = passesA.length - 1; ai >= 0; ai--) {
      if (passesA[ai].idx < pb.idx) {
        latestA = passesA[ai]
        break
      }
    }
    if (!latestA) continue

    const earlierB = bi > 0 ? passesB[bi - 1] : null
    if (earlierB && earlierB.idx > latestA.idx) continue

    const keptSpans = eraseDetourLoops(packedPoints, latestA.idx, pb.idx)
    let distM = 0
    let ascM = 0
    let descM = 0
    let movSec = 0
    let elaSec = 0
    let maxSingleGapM = 0
    let totalGapM = 0

    for (const [spanA, spanB] of keptSpans) {
      if (spanB <= spanA) continue
      const ptA = packedPoints[spanA]
      const ptB = packedPoints[spanB]
      distM += Math.max(0, ptB[3] - ptA[3])
      ascM += Math.max(0, ptB[4] - ptA[4])
      descM += Math.max(0, ptB[5] - ptA[5])
      movSec += Math.max(0, ptB[6] - ptA[6])
      elaSec += Math.max(0, ptB[7] - ptA[7])

      for (let k = spanA + 1; k <= spanB; k++) {
        const stepM = haversineMeters(
          packedPoints[k - 1][0],
          packedPoints[k - 1][1],
          packedPoints[k][0],
          packedPoints[k][1],
        )
        if (stepM > 300) {
          totalGapM += stepM
          if (stepM > maxSingleGapM) maxSingleGapM = stepM
        }
      }
    }

    if (distM < 20 || movSec < 10) continue
    if (maxSingleGapM > 1200 || totalGapM > Math.max(250, distM * 0.12)) continue
    const avgSpeedKmh = (distM / 1000) / (movSec / 3600)
    if (avgSpeedKmh > 14.0) continue

    if (!best || distM < best.distance_m) {
      best = {
        start_idx: latestA.idx,
        end_idx: pb.idx,
        distance_m: distM,
        ascent_m: Math.max(0, ascM),
        descent_m: Math.max(0, descM),
        moving_seconds: movSec,
        elapsed_seconds: Math.max(movSec, elaSec),
        paused_seconds: Math.max(0, elaSec - movSec),
        avg_speed_kmh: Number(avgSpeedKmh.toFixed(2)),
      }
    }
  }

  return best
}

