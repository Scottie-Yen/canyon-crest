/**
 * 將 WGS84 經緯度轉換為台灣二度分帶座標 TWD97 (TM2 中央經線 121°)
 */
export function wgs84ToTwd97(lat, lon) {
  const a = 6378137.0 // GRS80 地球長半徑
  const f = 1 / 298.257222101 // 扁率
  const b = a * (1 - f)
  const e2 = (a * a - b * b) / (a * a)
  const ep2 = e2 / (1 - e2)
  const k0 = 0.9999
  const dx = 250000 // 東移量 250,000 公尺
  const dy = 0
  const lon0 = (121 * Math.PI) / 180 // 台灣本島中央經線 121°E

  const phi = (lat * Math.PI) / 180
  const lam = (lon * Math.PI) / 180

  const sinPhi = Math.sin(phi)
  const cosPhi = Math.cos(phi)
  const tanPhi = Math.tan(phi)

  const nu = a / Math.sqrt(1 - e2 * sinPhi * sinPhi)
  const rho = (a * (1 - e2)) / Math.pow(1 - e2 * sinPhi * sinPhi, 1.5)
  const eta2 = nu / rho - 1
  const p = lam - lon0

  const e4 = e2 * e2
  const e6 = e4 * e2

  const M =
    a *
    ((1 - e2 / 4 - (3 * e4) / 64 - (5 * e6) / 256) * phi -
      ((3 * e2) / 8 + (3 * e4) / 32 + (45 * e6) / 1024) * Math.sin(2 * phi) +
      ((15 * e4) / 256 + (45 * e6) / 1024) * Math.sin(4 * phi) -
      ((35 * e6) / 3072) * Math.sin(6 * phi))

  const I = M * k0
  const II = (k0 * nu * sinPhi * cosPhi) / 2
  const III =
    ((k0 * nu * sinPhi * Math.pow(cosPhi, 3)) / 24) *
    (5 - tanPhi * tanPhi + 9 * eta2 + 4 * eta2 * eta2)
  const IIIA =
    ((k0 * nu * sinPhi * Math.pow(cosPhi, 5)) / 720) *
    (61 - 58 * tanPhi * tanPhi + Math.pow(tanPhi, 4) + 270 * eta2 - 330 * tanPhi * tanPhi * eta2)

  const IV = k0 * nu * cosPhi
  const V = ((k0 * nu * Math.pow(cosPhi, 3)) / 6) * (nu / rho - tanPhi * tanPhi)
  const VI =
    ((k0 * nu * Math.pow(cosPhi, 5)) / 120) *
    (5 - 18 * tanPhi * tanPhi + Math.pow(tanPhi, 4) + 14 * eta2 - 58 * tanPhi * tanPhi * eta2)

  const x = dx + IV * p + V * Math.pow(p, 3) + VI * Math.pow(p, 5)
  const y = dy + I + II * Math.pow(p, 2) + III * Math.pow(p, 4) + IIIA * Math.pow(p, 6)

  return {
    x: Math.round(x),
    y: Math.round(y),
  }
}

function calcDistanceMeters(lat1, lon1, lat2, lon2) {
  const R = 6371000
  const toRad = (deg) => (deg * Math.PI) / 180
  const dLat = toRad(lat2 - lat1)
  const dLon = toRad(lon2 - lon1)
  const a =
    Math.sin(dLat / 2) * Math.sin(dLat / 2) +
    Math.cos(toRad(lat1)) * Math.cos(toRad(lat2)) * Math.sin(dLon / 2) * Math.sin(dLon / 2)
  const c = 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a))
  return R * c
}

export function parseGpxContent(xmlText, fallbackName = "未命名路線", options = {}) {
  const parser = new DOMParser()
  const doc = parser.parseFromString(xmlText, 'application/xml')

  if (doc.querySelector('parsererror')) {
    throw new Error('GPX 檔案格式錯誤，無法解析 XML 內容。')
  }

  const nameNode = doc.querySelector('trk > name') || doc.querySelector('metadata > name')
  const routeName = nameNode ? nameNode.textContent.trim() : fallbackName

  let rawPoints = Array.from(doc.querySelectorAll('trkpt'))
  if (rawPoints.length === 0) {
    rawPoints = Array.from(doc.querySelectorAll('rtept'))
  }

  if (rawPoints.length === 0) {
    throw new Error('此 GPX 檔案中找不到任何軌跡點（trkpt / rtept）。')
  }

  let totalDistanceMeters = 0
  let totalAscent = 0
  let totalDescent = 0
  let maxEle = -Infinity
  let minEle = Infinity
  let prevEle = null

  const points = rawPoints.map((pt, index) => {
    const lat = parseFloat(pt.getAttribute('lat'))
    const lon = parseFloat(pt.getAttribute('lon'))

    const eleNode = pt.querySelector('ele')
    const rawEle = eleNode ? parseFloat(eleNode.textContent) : NaN
    const ele = !Number.isNaN(rawEle) ? rawEle : prevEle !== null ? prevEle : 0

    const timeNode = pt.querySelector('time')
    const time = timeNode ? timeNode.textContent.trim() : null

    let segmentDist = 0
    let eleDiff = 0

    if (index > 0) {
      const prevPt = rawPoints[index - 1]
      const prevLat = parseFloat(prevPt.getAttribute('lat'))
      const prevLon = parseFloat(prevPt.getAttribute('lon'))
      segmentDist = calcDistanceMeters(prevLat, prevLon, lat, lon)
      totalDistanceMeters += segmentDist

      eleDiff = ele - prevEle
      if (eleDiff > 0.5) {
        totalAscent += eleDiff
      } else if (eleDiff < -0.5) {
        totalDescent += Math.abs(eleDiff)
      }
    }

    if (ele > maxEle) maxEle = ele
    if (ele < minEle) minEle = ele
    prevEle = ele

    return {
      index,
      lat,
      lon,
      ele: Math.round(ele * 10) / 10,
      distanceKm: Math.round((totalDistanceMeters / 1000) * 1000) / 1000,
      eleDiffFromPrev: Math.round(eleDiff * 10) / 10,
      cumAscent: Math.round(totalAscent),
      cumDescent: Math.round(totalDescent),
      time,
    }
  })

  const rawWaypoints = Array.from(doc.querySelectorAll("wpt")).filter((wpt) => {
    if (!options.excludeCustomAnnotations) return true;
    const typeText = wpt.querySelector("type")?.textContent?.trim();
    return typeText !== "CanyonCrestAnnotation";
  });

  const waypoints = rawWaypoints.map((wpt, idx) => {
    const lat = parseFloat(wpt.getAttribute("lat"));
    const lon = parseFloat(wpt.getAttribute("lon"));
    const name =
      wpt.querySelector("name")?.textContent?.trim() || `航點 #${idx + 1}`;
    const desc = wpt.querySelector("desc")?.textContent?.trim() || "";
    const time = wpt.querySelector("time")?.textContent?.trim() || "";
    const eleText = wpt.querySelector("ele")?.textContent;
    const parsedEle = eleText ? Math.round(parseFloat(eleText)) : null;

    let closestIndex = 0;
    let minMeters = Infinity;
    points.forEach((pt, pIdx) => {
      const dist = calcDistanceMeters(lat, lon, pt.lat, pt.lon);
      if (dist < minMeters) {
        minMeters = dist;
        closestIndex = pIdx;
      }
    });

    const matchedPoint = points[closestIndex];

    return {
      id: `wpt-${idx}`,
      lat,
      lon,
      name,
      text: desc,
      takenAt: time,
      twd97: wgs84ToTwd97(lat, lon),
      images: [],
      ele:
        parsedEle !== null && !Number.isNaN(parsedEle)
          ? parsedEle
          : matchedPoint.ele,
      pointIndex: closestIndex,
      distanceKm: matchedPoint.distanceKm
    };
  });

  return {
    name: routeName,
    stats: {
      totalDistanceKm: (totalDistanceMeters / 1000).toFixed(2),
      totalAscent: Math.round(totalAscent),
      totalDescent: Math.round(totalDescent),
      maxEle: Math.round(maxEle),
      minEle: Math.round(minEle),
      eleDrop: Math.round(maxEle - minEle),
      pointCount: points.length,
    },
    waypoints,
    points,
  }
}

function escapeXml(str) {
  if (!str) return "";
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&apos;");
}

/**
 * 將原始軌跡、原始航點與使用者新增的標註合併為標準 GPX 1.1 XML 字串
 */
export function buildExportGpx(gpxData, annotations = []) {
  const routeName = escapeXml(gpxData.name || "CanyonCrest_Route");

  // 1. 保留原本 GPX 檔案內的航點 (<wpt>)（反映編輯與刪除結果）
  const originalWptsXml = (gpxData.waypoints || [])
    .map((wpt) => {
      const eleTag =
        wpt.ele !== null && wpt.ele !== undefined
          ? `\n    <ele>${wpt.ele}</ele>`
          : "";
      const cleanText = (wpt.text || "").trim();
      const descTag = cleanText
        ? `\n    <desc>${escapeXml(cleanText)}</desc>`
        : "";
      return `  <wpt lat="${wpt.lat}" lon="${wpt.lon}">${eleTag}
    <name>${escapeXml(wpt.name)}</name>${descTag}
  </wpt>`;
    })
    .join("\n");

  // 2. 將使用者自訂的點位標註轉換為新的 <wpt> 航點
  const customWptsXml = annotations
    .map((note, idx) => {
      const cleanName = (note.name || "").trim();
      const cleanText = (note.text || "").trim();
      const shortTitle = cleanName
        ? cleanName
        : cleanText
          ? `#${idx + 1} ${cleanText.slice(0, 16)}${cleanText.length > 16 ? "..." : ""}`
          : `#${idx + 1} 自訂標註`;

      const photoCount = Array.isArray(note.images) ? note.images.length : 0;
      const descParts = [];
      if (note.takenAt) descParts.push(`拍攝時間: ${note.takenAt}`);
      if (cleanText) descParts.push(cleanText);
      if (note.twd97) descParts.push(`TWD97: ${note.twd97.x}, ${note.twd97.y}`);
      if (photoCount > 0) descParts.push(`(已附 ${photoCount} 張現場照片紀錄)`);

      return `  <wpt lat="${note.lat}" lon="${note.lon}">
    <ele>${note.ele}</ele>
    <name>${escapeXml(shortTitle)}</name>
    <desc>${escapeXml(descParts.join(" | "))}</desc>
    <type>CanyonCrestAnnotation</type>
  </wpt>`;
    })
    .join("\n");

  // 3. 保留完整原始軌跡點 (<trkpt>)
  const trkptsXml = (gpxData.points || [])
    .map((pt) => {
      const timeTag = pt.time ? `\n        <time>${escapeXml(pt.time)}</time>` : "";
      return `      <trkpt lat="${pt.lat}" lon="${pt.lon}">
        <ele>${pt.ele}</ele>${timeTag}
      </trkpt>`;
    })
    .join("\n");

  return `<?xml version="1.0" encoding="UTF-8"?>
<gpx version="1.1" creator="CanyonCrest" xmlns="http://www.topografix.com/GPX/1/1">
  <metadata>
    <name>${routeName}</name>
  </metadata>
${originalWptsXml ? originalWptsXml + "\n" : ""}${customWptsXml ? customWptsXml + "\n" : ""}  <trk>
    <name>${routeName}</name>
    <trkseg>
${trkptsXml}
    </trkseg>
  </trk>
</gpx>`;
}

/**
 * 依目前軌跡點陣列重新計算里程、累積爬升／下降與路線統計數據
 */
export function recalculateGpxTrack(rawPoints, previousName = "未命名路線") {
  if (!Array.isArray(rawPoints) || rawPoints.length === 0) {
    return {
      name: previousName,
      stats: {
        totalDistanceKm: "0.00",
        totalAscent: 0,
        totalDescent: 0,
        maxEle: 0,
        minEle: 0,
        eleDrop: 0,
        pointCount: 0
      },
      points: []
    };
  }

  let totalDistanceMeters = 0;
  let totalAscent = 0;
  let totalDescent = 0;
  let maxEle = -Infinity;
  let minEle = Infinity;
  let prevEle = null;

  const points = rawPoints.map((pt, index) => {
    const lat = Number(pt.lat);
    const lon = Number(pt.lon);
    const rawEle = Number(pt.ele);
    const ele = Number.isFinite(rawEle) ? rawEle : prevEle !== null ? prevEle : 0;

    if (index > 0) {
      const prev = rawPoints[index - 1];
      totalDistanceMeters += calcDistanceMeters(prev.lat, prev.lon, lat, lon);

      const eleDiff = ele - prevEle;
      if (eleDiff > 0.5) {
        totalAscent += eleDiff;
      } else if (eleDiff < -0.5) {
        totalDescent += Math.abs(eleDiff);
      }
    }

    if (ele > maxEle) maxEle = ele;
    if (ele < minEle) minEle = ele;
    prevEle = ele;

    return {
      ...pt,
      index,
      lat,
      lon,
      ele: Math.round(ele * 10) / 10,
      distanceKm: Math.round((totalDistanceMeters / 1000) * 1000) / 1000,
      cumAscent: Math.round(totalAscent),
      cumDescent: Math.round(totalDescent),
      time: pt.time || null
    };
  });

  for (let i = 0; i < points.length; i++) {
    if (i === 0) {
      points[i].eleDiffFromPrev = 0;
    } else {
      points[i].eleDiffFromPrev =
        Math.round((points[i].ele - points[i - 1].ele) * 10) / 10;
    }
  }

  return {
    name: previousName,
    stats: {
      totalDistanceKm: (totalDistanceMeters / 1000).toFixed(2),
      totalAscent: Math.round(totalAscent),
      totalDescent: Math.round(totalDescent),
      maxEle: Math.round(maxEle),
      minEle: Math.round(minEle),
      eleDrop: Math.round(maxEle - minEle),
      pointCount: points.length
    },
    points
  };
}

/**
 * 將既有航點或自訂標註重新吸附到最新軌跡點上，更新 pointIndex 與 distanceKm
 */
export function realignItemsToPoints(items = [], points = []) {
  if (!Array.isArray(items) || points.length === 0) return items || [];

  return items.map((item) => {
    let closestIdx = 0;
    let minDist = Infinity;

    for (let i = 0; i < points.length; i++) {
      const d = calcDistanceMeters(item.lat, item.lon, points[i].lat, points[i].lon);
      if (d < minDist) {
        minDist = d;
        closestIdx = i;
      }
    }

    return {
      ...item,
      pointIndex: closestIdx,
      distanceKm: points[closestIdx].distanceKm
    };
  });
}

/**
 * 區間剪刀：移除 startIdx 與 endIdx 之間的混亂點位（保留起點端與終點端）
 */
export function trimTrackBetweenIndices(points = [], indexA, indexB) {
  if (points.length < 3) return points;
  const start = Math.max(0, Math.min(indexA, indexB));
  const end = Math.min(points.length - 1, Math.max(indexA, indexB));
  if (end - start <= 1) return points;

  return [...points.slice(0, start + 1), ...points.slice(end)];
}