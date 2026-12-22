/**
 * 開源「集水區觀察員」（wiwari/accTW）圖磚整合工具
 * 資料來源：內政部 20m DTM 經 GRASS GIS r.watershed 運算之 RGB 編碼圖磚
 * 原專案：https://wiwari.github.io/accTW/ （作者 wiwari）
 */

const ACCTW_COMMIT = "6ca5d0d4fdec59bea246aaa1b7cfab9dbfa1c161";
const ACC_TILE_BASE = `https://raw.githubusercontent.com/wiwari/accTW/${ACCTW_COMMIT}/dist/acc`;
const DEM_TILE_BASE = `https://raw.githubusercontent.com/wiwari/accTW/${ACCTW_COMMIT}/dist/dem`;
const MAX_NATIVE_ZOOM = 14;
const MIN_NATIVE_ZOOM = 7;

const tileImageCache = new Map();

export function buildAccTwDeepLink(lat, lon, zoom = 14) {
  return `https://wiwari.github.io/accTW/?center=${Number(lat).toFixed(5)},${Number(lon).toFixed(5)}&zoom=${zoom}`;
}

function latLonToTilePixel(lat, lon, zoom) {
  const n = Math.pow(2, zoom);
  const latRad = (lat * Math.PI) / 180;
  const xFloat = ((lon + 180) / 360) * n;
  const yFloat =
    ((1 - Math.log(Math.tan(latRad) + 1 / Math.cos(latRad)) / Math.PI) / 2) * n;

  const tileX = Math.floor(xFloat);
  const tileY = Math.floor(yFloat);
  const px = Math.min(255, Math.max(0, Math.floor((xFloat - tileX) * 256)));
  const py = Math.min(255, Math.max(0, Math.floor((yFloat - tileY) * 256)));
  return { tileX, tileY, px, py };
}

/**
 * 解碼 Mapbox Terrain-RGB 編碼（base -10000, step 0.1）
 */
function decodeAccTwRgb(r, g, b, a) {
  if (a === 0) return NaN;
  const raw = (r << 16) + (g << 8) + b;
  if (raw === 0x800000) return NaN;
  const signed = raw > 0x800000 ? raw - 0x1000000 : raw;
  return signed * 0.1 - 10000.0;
}

function loadTileImage(url) {
  if (tileImageCache.has(url)) {
    return tileImageCache.get(url);
  }
  const promise = new Promise((resolve, reject) => {
    const img = new Image();
    img.crossOrigin = "anonymous";
    img.onload = () => resolve(img);
    img.onerror = () => {
      tileImageCache.delete(url);
      reject(new Error("圖磚讀取失敗"));
    };
    img.src = url;
  });

  tileImageCache.set(url, promise);
  if (tileImageCache.size > 80) {
    const firstKey = tileImageCache.keys().next().value;
    tileImageCache.delete(firstKey);
  }
  return promise;
}

function classifyCatchmentScale(km2) {
  if (!Number.isFinite(km2) || km2 < 0.05) {
    return {
      label: "稜線／非主溪道",
      tone: "neutral",
      hint: "此點位偏向山坡或稜線，周邊 70m 內未偵測到明顯溪流匯流。"
    };
  }
  if (km2 < 1.5) {
    return {
      label: "微型源頭支溝（< 1.5 km²）",
      tone: "low",
      hint: "集水範圍小，平時水量偏小或呈乾溝，但遇短時強降雨仍須提防坡面逕流。"
    };
  }
  if (km2 < 6) {
    return {
      label: "小型溪谷（1.5～6 km²）",
      tone: "low",
      hint: "常見溯溪／溪降支流尺度，大雨後退水較快，仍須留意上游雷陣雨。"
    };
  }
  if (km2 < 25) {
    return {
      label: "中型溪流（6～25 km²）",
      tone: "medium",
      hint: "具明顯匯流規模，上游降雨容易造成水量快速上升，需留意撤退點與近 24h 雨量。"
    };
  }
  if (km2 < 100) {
    return {
      label: "大型流域（25～100 km²）",
      tone: "high",
      hint: "集水漏斗相當大，即便當地無雨，遠方上游降雨也可能引發暴漲，行前務必確認全流域雨量與水位站。"
    };
  }
  return {
    label: "主流大河段（> 100 km²）",
    tone: "high",
    hint: "屬主要河川幹流尺度，水量龐大且受整個上游流域降雨影響，渡溪與水域活動風險高。"
  };
}

/**
 * 讀取指定座標在 accTW 圖磚中的集水面積（km²）與 20m DTM 海拔（m）。
 * 同時掃描點位周圍 7×7 像素（約半徑 30~40m），避免點在溪岸邊緣讀到 0 而漏掉溪道集水面積。
 */
export async function sampleCatchmentAndElevation(lat, lon) {
  const sourceUrl = buildAccTwDeepLink(lat, lon, 14);
  if (lat < 21.89 || lat > 25.31 || lon < 118.14 || lon > 122.01) {
    return {
      ok: false,
      unavailableReason: "此座標超出台灣 20m DTM 集水區圖磚涵蓋範圍",
      sourceUrl
    };
  }

  const z = MAX_NATIVE_ZOOM;
  const { tileX, tileY, px, py } = latLonToTilePixel(lat, lon, z);
  const accUrl = `${ACC_TILE_BASE}/${z}/${tileX}/${tileY}.png`;
  const demUrl = `${DEM_TILE_BASE}/${z}/${tileX}/${tileY}.png`;

  try {
    const [accRes, demRes] = await Promise.allSettled([
      loadTileImage(accUrl),
      loadTileImage(demUrl)
    ]);

    if (accRes.status !== "fulfilled") {
      return {
        ok: false,
        unavailableReason: "暫時無法讀取 accTW 集水區圖磚，可直接點擊右側連結前往原站檢視。",
        sourceUrl
      };
    }

    const canvas = document.createElement("canvas");
    canvas.width = 256;
    canvas.height = 256;
    const ctx = canvas.getContext("2d", { willReadFrequently: true });
    ctx.drawImage(accRes.value, 0, 0);

    const imgData = ctx.getImageData(0, 0, 256, 256).data;
    const centerOff = (py * 256 + px) * 4;
    const rawPointVal = decodeAccTwRgb(
      imgData[centerOff],
      imgData[centerOff + 1],
      imgData[centerOff + 2],
      imgData[centerOff + 3]
    );
    const pointKm2 = Number.isFinite(rawPointVal) && rawPointVal >= 0 ? rawPointVal : 0;

    // 掃描周圍 7x7 視窗（約 30~40m）抓取鄰近溪道最大集水面積
    let channelKm2 = pointKm2;
    const rWin = 3;
    for (let dy = -rWin; dy <= rWin; dy++) {
      const yy = py + dy;
      if (yy < 0 || yy > 255) continue;
      for (let dx = -rWin; dx <= rWin; dx++) {
        const xx = px + dx;
        if (xx < 0 || xx > 255) continue;
        const off = (yy * 256 + xx) * 4;
        const v = decodeAccTwRgb(imgData[off], imgData[off + 1], imgData[off + 2], imgData[off + 3]);
        if (Number.isFinite(v) && v > channelKm2) {
          channelKm2 = v;
        }
      }
    }

    let elevationM = null;
    if (demRes.status === "fulfilled") {
      ctx.clearRect(0, 0, 256, 256);
      ctx.drawImage(demRes.value, 0, 0);
      const demPix = ctx.getImageData(px, py, 1, 1).data;
      const dVal = decodeAccTwRgb(demPix[0], demPix[1], demPix[2], demPix[3]);
      if (Number.isFinite(dVal) && dVal > -100 && dVal < 4500) {
        elevationM = Math.round(dVal);
      }
    }

    const effectiveKm2 = Math.max(pointKm2, channelKm2);
    const funnelRadiusM =
      effectiveKm2 >= 0.1 ? Math.round(1000 * Math.sqrt(effectiveKm2 / Math.PI)) : 0;
    const scale = classifyCatchmentScale(effectiveKm2);

    return {
      ok: true,
      pointKm2: Number(pointKm2.toFixed(2)),
      channelKm2: Number(channelKm2.toFixed(2)),
      effectiveKm2: Number(effectiveKm2.toFixed(2)),
      elevationM,
      funnelRadiusM,
      scaleLabel: scale.label,
      scaleTone: scale.tone,
      scaleHint: scale.hint,
      sourceUrl
    };
  } catch {
    return {
      ok: false,
      unavailableReason: "讀取集水區圖磚時發生錯誤，可點擊下方按鈕直接開啟集水區觀察員原站。",
      sourceUrl
    };
  }
}

/**
 * 僅快速讀取指定座標的 20m DTM 海拔高度（公尺），用於計算鄉鎮代表點與山區點位之海拔溫差。
 */
export async function sampleElevationOnly(lat, lon) {
  if (lat < 21.89 || lat > 25.31 || lon < 118.14 || lon > 122.01) {
    return null;
  }
  const z = MAX_NATIVE_ZOOM;
  const { tileX, tileY, px, py } = latLonToTilePixel(lat, lon, z);
  const demUrl = `${DEM_TILE_BASE}/${z}/${tileX}/${tileY}.png`;
  try {
    const img = await loadTileImage(demUrl);
    const canvas = document.createElement("canvas");
    canvas.width = 256;
    canvas.height = 256;
    const ctx = canvas.getContext("2d", { willReadFrequently: true });
    ctx.drawImage(img, 0, 0);
    const demPix = ctx.getImageData(px, py, 1, 1).data;
    const dVal = decodeAccTwRgb(demPix[0], demPix[1], demPix[2], demPix[3]);
    if (Number.isFinite(dVal) && dVal > -100 && dVal < 4500) {
      return Math.round(dVal);
    }
    return null;
  } catch {
    return null;
  }
}

/**
 * 建立 Leaflet 自訂 Canvas 圖層，將 accTW RGB 圖磚即時繪製為半透明藍色溪流水系圖層。
 */
export function createCatchmentOverlayLayer(L) {
  const CatchmentLayer = L.GridLayer.extend({
    createTile(coords, done) {
      const tile = document.createElement("canvas");
      const size = this.getTileSize();
      tile.width = size.x;
      tile.height = size.y;

      const z = coords.z;
      if (z < MIN_NATIVE_ZOOM) {
        done(null, tile);
        return tile;
      }

      // 超過 native zoom 14 時自動從 z=14 局部裁切放大
      let srcZ = z;
      let srcX = coords.x;
      let srcY = coords.y;
      let sx = 0;
      let sy = 0;
      let sw = 256;
      let sh = 256;
      if (z > MAX_NATIVE_ZOOM) {
        const diff = z - MAX_NATIVE_ZOOM;
        const factor = Math.pow(2, diff);
        srcZ = MAX_NATIVE_ZOOM;
        srcX = Math.floor(coords.x / factor);
        srcY = Math.floor(coords.y / factor);
        sw = 256 / factor;
        sh = 256 / factor;
        sx = (coords.x - srcX * factor) * sw;
        sy = (coords.y - srcY * factor) * sh;
      }

      const url = `${ACC_TILE_BASE}/${srcZ}/${srcX}/${srcY}.png`;
      loadTileImage(url)
        .then((img) => {
          const ctx = tile.getContext("2d", { willReadFrequently: true });
          ctx.imageSmoothingEnabled = false;
          ctx.drawImage(img, sx, sy, sw, sh, 0, 0, size.x, size.y);
          const imageData = ctx.getImageData(0, 0, size.x, size.y);
          const d = imageData.data;

          // 依縮放層級調整顯示門檻（越放大顯示越細的支流），配色比照集水區觀察員：綠 → 青 → 深藍 → 紫
          const thresholdKm2 = z >= 14 ? 0.15 : z >= 12 ? 0.6 : z >= 10 ? 2.5 : 10.0;

          for (let i = 0; i < d.length; i += 4) {
            const val = decodeAccTwRgb(d[i], d[i + 1], d[i + 2], d[i + 3]);
            if (!Number.isFinite(val) || val < thresholdKm2) {
              d[i + 3] = 0;
              continue;
            }
            if (val < 2.0) {
              // 翠綠：微型支溝 (< 2 km²)
              d[i] = 16;
              d[i + 1] = 185;
              d[i + 2] = 129;
              d[i + 3] = 205;
            } else if (val < 15.0) {
              // 亮青藍：中小型溪流 (2 ~ 15 km²)
              d[i] = 6;
              d[i + 1] = 182;
              d[i + 2] = 212;
              d[i + 3] = 225;
            } else if (val < 100.0) {
              // 深藍：大型流域 (15 ~ 100 km²)
              d[i] = 29;
              d[i + 1] = 78;
              d[i + 2] = 216;
              d[i + 3] = 238;
            } else {
              // 紫紅：主流大河 (100+ km²)
              d[i] = 147;
              d[i + 1] = 51;
              d[i + 2] = 234;
              d[i + 3] = 242;
            }
          }
          ctx.putImageData(imageData, 0, 0);
          done(null, tile);
        })
        .catch(() => {
          done(null, tile);
        });

      return tile;
    }
  });

  return new CatchmentLayer({
    tileSize: 256,
    opacity: 0.78,
    maxZoom: 18,
    minZoom: 7,
    attribution: '集水區圖磚 &copy; <a href="https://wiwari.github.io/accTW/" target="_blank" rel="noopener">集水區觀察員 (wiwari/accTW)</a>'
  });
}

/**
 * 輕量讀取台灣 20m DTM 圖磚單點海拔（m）；超出範圍或讀取失敗回傳 null
 */
export async function sampleTaiwanElevation(lat, lon) {
  if (!Number.isFinite(lat) || !Number.isFinite(lon)) return null;
  if (lat < 21.89 || lat > 25.31 || lon < 118.14 || lon > 122.01) return null;

  const { tileX, tileY, px, py } = latLonToTilePixel(lat, lon, MAX_NATIVE_ZOOM);
  const demUrl = `${DEM_TILE_BASE}/${MAX_NATIVE_ZOOM}/${tileX}/${tileY}.png`;

  try {
    const img = await loadTileImage(demUrl);
    const canvas = document.createElement("canvas");
    canvas.width = 256;
    canvas.height = 256;
    const ctx = canvas.getContext("2d", { willReadFrequently: true });
    ctx.drawImage(img, 0, 0);
    const data = ctx.getImageData(px, py, 1, 1).data;
    const ele = decodeAccTwRgb(data[0], data[1], data[2], data[3]);
    if (Number.isFinite(ele) && ele > -100 && ele < 4200) {
      return Math.round(ele * 10) / 10;
    }
    return null;
  } catch {
    return null;
  }
}
