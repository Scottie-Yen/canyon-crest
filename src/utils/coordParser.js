/**
 * 智慧座標解析器：支援 WGS84 十進位、度分秒（DMS／度分）、台灣 TWD97 二度分帶，
 * 並內建經緯度放反自動防呆修正。
 */

const A = 6378137.0;
const B = 6356752.314245;
const LON0 = (121.0 * Math.PI) / 180.0;
const K0 = 0.9999;
const DX = 250000.0;

export function twd97ToLatLon(xInput, yInput) {
  const e = Math.sqrt(1 - (B * B) / (A * A));
  const e2 = (e * e) / (1 - e * e);
  const x = xInput - DX;
  const M = yInput / K0;
  const mu =
    M /
    (A *
      (1 -
        Math.pow(e, 2) / 4 -
        (3 * Math.pow(e, 4)) / 64 -
        (5 * Math.pow(e, 6)) / 256));

  const e1 = (1 - Math.sqrt(1 - Math.pow(e, 2))) / (1 + Math.sqrt(1 - Math.pow(e, 2)));
  const J1 = (3 * e1) / 2 - (27 * Math.pow(e1, 3)) / 32;
  const J2 = (21 * Math.pow(e1, 2)) / 16 - (55 * Math.pow(e1, 4)) / 32;
  const J3 = (151 * Math.pow(e1, 3)) / 96;
  const J4 = (1097 * Math.pow(e1, 4)) / 512;

  const fp =
    mu +
    J1 * Math.sin(2 * mu) +
    J2 * Math.sin(4 * mu) +
    J3 * Math.sin(6 * mu) +
    J4 * Math.sin(8 * mu);

  const sinFp = Math.sin(fp);
  const cosFp = Math.cos(fp);
  const tanFp = Math.tan(fp);
  const C1 = e2 * cosFp * cosFp;
  const T1 = tanFp * tanFp;
  const R1 = (A * (1 - e * e)) / Math.pow(1 - e * e * sinFp * sinFp, 1.5);
  const N1 = A / Math.sqrt(1 - e * e * sinFp * sinFp);
  const D = x / (N1 * K0);

  const Q1 = (N1 * tanFp) / R1;
  const Q2 = (D * D) / 2;
  const Q3 =
    ((5 + 3 * T1 + 10 * C1 - 4 * C1 * C1 - 9 * e2) * Math.pow(D, 4)) / 24;
  const Q4 =
    ((61 + 90 * T1 + 298 * C1 + 45 * T1 * T1 - 3 * C1 * C1 - 252 * e2) *
      Math.pow(D, 6)) /
    720;
  const latRad = fp - Q1 * (Q2 - Q3 + Q4);

  const Q5 = D;
  const Q6 = ((1 + 2 * T1 + C1) * Math.pow(D, 3)) / 6;
  const Q7 =
    ((5 - 2 * C1 + 28 * T1 - 3 * C1 * C1 + 8 * e2 + 24 * T1 * T1) *
      Math.pow(D, 5)) /
    120;
  const lonRad = LON0 + (Q5 - Q6 + Q7) / cosFp;

  return {
    lat: (latRad * 180) / Math.PI,
    lon: (lonRad * 180) / Math.PI
  };
}

export function latLonToTwd97(latDeg, lonDeg) {
  const lat = (latDeg * Math.PI) / 180;
  const lon = (lonDeg * Math.PI) / 180;
  const e = Math.sqrt(1 - (B * B) / (A * A));
  const e2 = (e * e) / (1 - e * e);

  const sinLat = Math.sin(lat);
  const cosLat = Math.cos(lat);
  const tanLat = Math.tan(lat);

  const N = A / Math.sqrt(1 - e * e * sinLat * sinLat);
  const T = tanLat * tanLat;
  const C = e2 * cosLat * cosLat;
  const AA = (lon - LON0) * cosLat;

  const M =
    A *
    ((1 - (e * e) / 4 - (3 * Math.pow(e, 4)) / 64 - (5 * Math.pow(e, 6)) / 256) *
      lat -
      ((3 * e * e) / 8 +
        (3 * Math.pow(e, 4)) / 32 +
        (45 * Math.pow(e, 6)) / 1024) *
        Math.sin(2 * lat) +
      ((15 * Math.pow(e, 4)) / 256 + (45 * Math.pow(e, 6)) / 1024) *
        Math.sin(4 * lat) -
      ((35 * Math.pow(e, 6)) / 3072) * Math.sin(6 * lat));

  const x =
    DX +
    K0 *
      N *
      (AA +
        ((1 - T + C) * Math.pow(AA, 3)) / 6 +
        ((5 - 18 * T + T * T + 72 * C - 58 * e2) * Math.pow(AA, 5)) / 120);

  const y =
    K0 *
    (M +
      N *
        tanLat *
        ((AA * AA) / 2 +
          ((5 - T + 9 * C + 4 * C * C) * Math.pow(AA, 4)) / 24 +
          ((61 - 58 * T + T * T + 600 * C - 330 * e2) * Math.pow(AA, 6)) / 720));

  return {
    x: Math.round(x),
    y: Math.round(y)
  };
}

function parseDmsCoords(input) {
  // 支援 25°03'04.8"N 121°33'47.1"E、23度28分12秒 120度57分26秒、或度分格式 25°03.08' 121°33.78'
  const pattern =
    /(-?\d+(?:\.\d+)?)\s*[°度]\s*(?:(\d+(?:\.\d+)?)\s*['′分]\s*)?(?:(\d+(?:\.\d+)?)\s*["″秒]?\s*)?([NSEWnsew])?/g;
  const matches = [...input.matchAll(pattern)];
  if (matches.length < 2) return null;

  const vals = matches.slice(0, 2).map((m) => {
    const deg = parseFloat(m[1]);
    const min = m[2] ? parseFloat(m[2]) : 0;
    const sec = m[3] ? parseFloat(m[3]) : 0;
    const hemi = (m[4] || "").toUpperCase();
    const sign = deg < 0 || hemi === "S" || hemi === "W" ? -1 : 1;
    return {
      val: sign * (Math.abs(deg) + min / 60 + sec / 3600),
      hemi
    };
  });

  let lat = vals[0].val;
  let lon = vals[1].val;
  if (vals[0].hemi === "E" || vals[0].hemi === "W" || vals[1].hemi === "N" || vals[1].hemi === "S") {
    lat = vals[1].val;
    lon = vals[0].val;
  }
  return { lat, lon };
}

/**
 * 若輸入字串像是座標（十進位、DMS、TWD97），回傳 { lat, lon, formatLabel }；
 * 若非座標（例如地名文字），回傳 null。
 */
export function parseSmartCoords(rawInput) {
  const text = String(rawInput || "").trim();
  if (!text) return null;

  let lat;
  let lon;
  let formatLabel = "WGS84 經緯度";

  if (/[°度]/.test(text)) {
    const parsed = parseDmsCoords(text);
    if (!parsed) return null;
    lat = parsed.lat;
    lon = parsed.lon;
    formatLabel = "度分秒（DMS）";
  } else {
    // 僅當文字主要由數字、空白、逗號、斜線與方向字元組成時才判定為座標，避免把「百岳 100」誤判為座標
    if (/[\u4e00-\u9fff]/.test(text)) return null;
    const nums = text.match(/-?\d+(?:\.\d+)?/g);
    if (!nums || nums.length < 2) return null;

    const n1 = parseFloat(nums[0]);
    const n2 = parseFloat(nums[1]);
    if (!Number.isFinite(n1) || !Number.isFinite(n2)) return null;

    if (Math.abs(n1) > 100000 || Math.abs(n2) > 100000) {
      const x = Math.min(n1, n2);
      const y = Math.max(n1, n2);
      if (x < 100000 || x > 450000 || y < 2000000 || y > 3000000) return null;
      const converted = twd97ToLatLon(x, y);
      lat = converted.lat;
      lon = converted.lon;
      formatLabel = "TWD97 二度分帶";
    } else {
      lat = n1;
      lon = n2;
    }
  }

  // 防呆：台灣緯度約 21~26，經度約 118~123，放反自動對調
  if (lat > 90 && lon < 90) {
    const tmp = lat;
    lat = lon;
    lon = tmp;
  }

  if (!Number.isFinite(lat) || !Number.isFinite(lon)) return null;
  if (lat < 18 || lat > 28 || lon < 117 || lon > 125) return null;

  return {
    lat: Number(lat.toFixed(5)),
    lon: Number(lon.toFixed(5)),
    formatLabel
  };
}
