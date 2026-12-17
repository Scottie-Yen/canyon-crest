import exifr from "exifr";
import ExifReader from "exifreader";
import { heicTo } from "heic-to";
import { wgs84ToTwd97 } from "./gpxParser.js";

function calcDistanceMeters(lat1, lon1, lat2, lon2) {
  const R = 6371000;
  const toRad = (deg) => (deg * Math.PI) / 180;
  const dLat = toRad(lat2 - lat1);
  const dLon = toRad(lon2 - lon1);
  const a =
    Math.sin(dLat / 2) * Math.sin(dLat / 2) +
    Math.cos(toRad(lat1)) *
      Math.cos(toRad(lat2)) *
      Math.sin(dLon / 2) *
      Math.sin(dLon / 2);
  const c = 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
  return R * c;
}

/**
 * 計算照片座標到 GPX 線段 (ptA -> ptB) 的最短距離（公尺）
 */
function calcPointToSegmentMeters(lat, lon, ptA, ptB) {
  const cosLat = Math.cos((((ptA.lat + ptB.lat) / 2) * Math.PI) / 180);
  const mPerDegLat = 111320;
  const mPerDegLon = 111320 * cosLat;

  const bx = (ptB.lon - ptA.lon) * mPerDegLon;
  const by = (ptB.lat - ptA.lat) * mPerDegLat;
  const px = (lon - ptA.lon) * mPerDegLon;
  const py = (lat - ptA.lat) * mPerDegLat;

  const lenSq = bx * bx + by * by;
  if (lenSq === 0) {
    return { dist: Math.hypot(px, py), t: 0 };
  }

  const t = Math.max(0, Math.min(1, (px * bx + py * by) / lenSq));
  const projX = t * bx;
  const projY = t * by;
  return { dist: Math.hypot(px - projX, py - projY), t };
}

export function isHeicFile(file) {
  const name = (file?.name || "").toLowerCase();
  const type = (file?.type || "").toLowerCase();
  return (
    name.endsWith(".heic") ||
    name.endsWith(".heif") ||
    type === "image/heic" ||
    type === "image/heif"
  );
}

/**
 * 判斷是否為支援的圖片檔（Windows 上 .heic 的 file.type 常為空字串，需額外檢查副檔名）
 */
export function isSupportedImageFile(file) {
  if (!file) return false;
  if (file.type && file.type.startsWith("image/")) return true;
  return /\.(heic|heif|jpg|jpeg|png|webp|gif)$/i.test(file.name || "");
}

function blobToDataUrl(blob) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = (e) => resolve(e.target.result);
    reader.onerror = () => reject(new Error("讀取圖片資料失敗"));
    reader.readAsDataURL(blob);
  });
}

/**
 * 將單張圖片轉為瀏覽器可顯示的 DataURL（不縮圖、維持原始解析度）
 */
export async function convertImageFileToDataUrl(file) {
  if (isHeicFile(file)) {
    const converted = await heicTo({
      blob: file,
      type: "image/jpeg",
      quality: 0.95
    });
    const outputBlob = Array.isArray(converted) ? converted[0] : converted;
    return await blobToDataUrl(outputBlob);
  }
  return await blobToDataUrl(file);
}

/**
 * 將 Date 物件或 EXIF 標準時間字串 ("2026:12:05 10:53:40") 轉為 Date
 */
function parseExifDate(raw) {
  if (!raw) return null;
  if (raw instanceof Date) {
    return Number.isNaN(raw.getTime()) ? null : raw;
  }
  if (typeof raw === "string") {
    const normalized = raw
      .trim()
      .replace(/^(\d{4}):(\d{2}):(\d{2})\s+/, "$1-$2-$3T");
    const parsed = new Date(normalized);
    return Number.isNaN(parsed.getTime()) ? null : parsed;
  }
  return null;
}

function toFiniteNumber(val) {
  if (val === null || val === undefined || val === "") return null;
  const num = Number(val);
  return Number.isFinite(num) ? num : null;
}

/**
 * 雙引擎讀取照片 EXIF：先用 exifr，讀不到（例如新版 iOS HEIC）自動切換 ExifReader
 */
async function readPhotoExif(file) {
  let lat = null;
  let lon = null;
  let ele = null;
  let takenDate = null;

  // 引擎一：exifr
  try {
    const exif = await exifr.parse(file);
    if (exif) {
      lat = toFiniteNumber(exif.latitude);
      lon = toFiniteNumber(exif.longitude);
      ele = toFiniteNumber(exif.GPSAltitude);
      takenDate = parseExifDate(
        exif.DateTimeOriginal || exif.CreateDate || exif.ModifyDate
      );
    }
  } catch {
    // 交由下方 ExifReader 接手
  }

  // 引擎二：ExifReader（專門處理新版 iPhone HEIC）
  if (lat === null || lon === null || takenDate === null) {
    try {
      const buffer = await file.arrayBuffer();
      const tags = await ExifReader.load(buffer, { expanded: true });

      if (lat === null && tags.gps?.Latitude !== undefined) {
        lat = toFiniteNumber(tags.gps.Latitude);
      }
      if (lon === null && tags.gps?.Longitude !== undefined) {
        lon = toFiniteNumber(tags.gps.Longitude);
      }
      if (ele === null && tags.gps?.Altitude !== undefined) {
        ele = toFiniteNumber(tags.gps.Altitude);
      }
      if (takenDate === null) {
        const rawDateStr =
          tags.exif?.DateTimeOriginal?.description ||
          tags.exif?.DateTimeDigitized?.description ||
          tags.exif?.DateTime?.description ||
          null;
        takenDate = parseExifDate(rawDateStr);
      }
    } catch (err) {
      console.warn(`[ExifReader 讀取失敗] ${file.name}:`, err);
    }
  }

  console.log(`[EXIF 結果] ${file.name}:`, { lat, lon, ele, takenDate });
  return { lat, lon, ele, takenDate };
}

function formatDateTime(date) {
  if (!(date instanceof Date) || Number.isNaN(date.getTime())) return "";
  const pad = (n) => String(n).padStart(2, "0");
  return `${date.getFullYear()}/${pad(date.getMonth() + 1)}/${pad(
    date.getDate()
  )} ${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(
    date.getSeconds()
  )}`;
}

/**
 * 找出距離照片最近的 GPX 軌跡線段，並回傳對應軌跡點與實際距離（公尺）
 */
function findNearestTrackPointByCoords(lat, lon, gpxPoints) {
  if (gpxPoints.length === 1) {
    return {
      point: gpxPoints[0],
      distanceMeters: calcDistanceMeters(
        lat,
        lon,
        gpxPoints[0].lat,
        gpxPoints[0].lon
      )
    };
  }

  let closestPoint = gpxPoints[0];
  let minMeters = Infinity;

  for (let i = 0; i < gpxPoints.length - 1; i++) {
    const ptA = gpxPoints[i];
    const ptB = gpxPoints[i + 1];
    const { dist, t } = calcPointToSegmentMeters(lat, lon, ptA, ptB);
    if (dist < minMeters) {
      minMeters = dist;
      closestPoint = t < 0.5 ? ptA : ptB;
    }
  }

  return { point: closestPoint, distanceMeters: minMeters };
}

function findNearestTrackPointByTime(
  targetDate,
  gpxPoints,
  maxToleranceMs = 30 * 60 * 1000
) {
  const targetMs = targetDate.getTime();
  let closest = null;
  let minDiffMs = Infinity;

  for (const pt of gpxPoints) {
    if (!pt.time) continue;
    const ptMs = new Date(pt.time).getTime();
    if (Number.isNaN(ptMs)) continue;
    const diff = Math.abs(ptMs - targetMs);
    if (diff < minDiffMs) {
      minDiffMs = diff;
      closest = pt;
    }
  }

  return minDiffMs <= maxToleranceMs ? closest : null;
}

/**
 * 批次解析多張照片的 EXIF 定位與時間
 * - 超過 maxTrackDistanceMeters（預設 200 公尺）的照片會自動排除
 * - 距離 mergeRadiusMeters（預設 20 公尺）內的相近照片會自動合併
 */
export async function processBatchPhotos(
  fileList,
  gpxPoints,
  existingAnnotations = [],
  options = {},
  onProgress = null
) {
  const mergeRadiusMeters = options.mergeRadiusMeters ?? 20;
  const maxTrackDistanceMeters = options.maxTrackDistanceMeters ?? 200;
  const files = Array.from(fileList || []).filter(isSupportedImageFile);

  const stats = {
    totalFiles: files.length,
    matchedByGps: 0,
    matchedByTime: 0,
    createdPoints: 0,
    mergedPhotos: 0,
    outOfRangeFiles: [],
    convertFailedFiles: [],
    skippedFiles: []
  };

  if (files.length === 0 || !gpxPoints || gpxPoints.length === 0) {
    return { annotations: existingAnnotations, stats };
  }

  // 1. 先快速讀取全部照片的 EXIF 資訊
  const parsedItems = [];
  for (let i = 0; i < files.length; i++) {
    const file = files[i];
    if (onProgress) {
      onProgress(`正在讀取照片 EXIF 資訊（${i + 1} / ${files.length}）...`);
    }

    const exifData = await readPhotoExif(file);

    parsedItems.push({
      file,
      lat: exifData.lat,
      lon: exifData.lon,
      ele: exifData.ele,
      takenDate: exifData.takenDate
    });
  }

  // 依拍攝時間由早到晚排序
  parsedItems.sort((a, b) => {
    const tA = a.takenDate ? a.takenDate.getTime() : Infinity;
    const tB = b.takenDate ? b.takenDate.getTime() : Infinity;
    return tA - tB;
  });

  const resultList = existingAnnotations.map((item) => ({
    ...item,
    images: Array.isArray(item.images) ? [...item.images] : []
  }));

  // 2. 逐張比對是否位於 GPX 軌跡範圍內、轉換圖片並合併相近點位
  for (let i = 0; i < parsedItems.length; i++) {
    const item = parsedItems[i];
    if (onProgress) {
      onProgress(
        `正在處理與定位照片（${i + 1} / ${parsedItems.length}）：${item.file.name}`
      );
    }

    let targetLat = null;
    let targetLon = null;
    let targetEle = null;
    let closestTrackPt = null;

    const hasValidGps =
      item.lat !== null &&
      item.lon !== null &&
      (Math.abs(item.lat) > 0.0001 || Math.abs(item.lon) > 0.0001);

    if (hasValidGps) {
      const nearest = findNearestTrackPointByCoords(
        item.lat,
        item.lon,
        gpxPoints
      );

      if (nearest.distanceMeters > maxTrackDistanceMeters) {
        stats.outOfRangeFiles.push({
          name: item.file.name,
          distanceMeters: Math.round(nearest.distanceMeters)
        });
        continue;
      }

      targetLat = item.lat;
      targetLon = item.lon;
      closestTrackPt = nearest.point;
      targetEle =
        item.ele !== null && !Number.isNaN(item.ele)
          ? item.ele
          : closestTrackPt.ele;
      stats.matchedByGps += 1;
    } else if (item.takenDate) {
      closestTrackPt = findNearestTrackPointByTime(item.takenDate, gpxPoints);
      if (closestTrackPt) {
        targetLat = closestTrackPt.lat;
        targetLon = closestTrackPt.lon;
        targetEle = closestTrackPt.ele;
        stats.matchedByTime += 1;
      }
    }

    if (targetLat === null || targetLon === null || !closestTrackPt) {
      stats.skippedFiles.push(item.file.name);
      continue;
    }

    let dataUrl = "";
    try {
      dataUrl = await convertImageFileToDataUrl(item.file);
    } catch (err) {
      console.warn(`[HEIC 轉檔失敗] ${item.file.name}:`, err);
      stats.convertFailedFiles.push(item.file.name);
      continue;
    }

    const formattedTime = formatDateTime(item.takenDate);

    let mergeTarget = null;
    let minMergeDist = Infinity;

    for (const ann of resultList) {
      const dist = calcDistanceMeters(targetLat, targetLon, ann.lat, ann.lon);
      if (dist <= mergeRadiusMeters && dist < minMergeDist) {
        minMergeDist = dist;
        mergeTarget = ann;
      }
    }

    if (mergeTarget) {
      mergeTarget.images.push(dataUrl);
      if (!mergeTarget.takenAt && formattedTime) {
        mergeTarget.takenAt = formattedTime;
      }
      stats.mergedPhotos += 1;
    } else {
      resultList.push({
        id: Date.now() + Math.random(),
        pointIndex: closestTrackPt.index,
        distanceKm: closestTrackPt.distanceKm,
        ele: Math.round(targetEle * 10) / 10,
        lat: targetLat,
        lon: targetLon,
        twd97: wgs84ToTwd97(targetLat, targetLon),
        takenAt: formattedTime,
        text: "",
        images: [dataUrl]
      });
      stats.createdPoints += 1;
    }
  }

  resultList.sort((a, b) => a.pointIndex - b.pointIndex);
  return { annotations: resultList, stats };
}