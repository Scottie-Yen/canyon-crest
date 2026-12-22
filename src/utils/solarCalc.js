/**
 * 依經緯度與日期計算台灣時間（UTC+8）日出、日落、民用曙光（天亮）與民用暮光（天黑）。
 * 採用 NOAA 太陽位置簡化天文公式，台灣地區誤差小於 1 分鐘。
 */

const RAD = Math.PI / 180;
const DEG = 180 / Math.PI;

function calcSolarEventMinutes(latDeg, lonDeg, dayOfYear, zenithDeg, isRising) {
  const lngHour = lonDeg / 15;
  const t = dayOfYear + ((isRising ? 6 : 18) - lngHour) / 24;

  // 太陽平近點角 M
  const M = 0.9856 * t - 3.289;
  // 太陽真黃經 L
  let L = M + 1.916 * Math.sin(M * RAD) + 0.02 * Math.sin(2 * M * RAD) + 282.634;
  L = ((L % 360) + 360) % 360;

  // 太陽赤經 RA
  let RA = DEG * Math.atan(0.91764 * Math.tan(L * RAD));
  RA = ((RA % 360) + 360) % 360;
  const lQuad = Math.floor(L / 90) * 90;
  const raQuad = Math.floor(RA / 90) * 90;
  RA = (RA + (lQuad - raQuad)) / 15;

  // 太陽赤緯 sinDec / cosDec
  const sinDec = 0.39782 * Math.sin(L * RAD);
  const cosDec = Math.cos(Math.asin(sinDec));

  // 當地時角 cosH
  const cosH =
    (Math.cos(zenithDeg * RAD) - sinDec * Math.sin(latDeg * RAD)) /
    (cosDec * Math.cos(latDeg * RAD));
  if (cosH > 1 || cosH < -1) return null;

  const H = (isRising ? 360 - DEG * Math.acos(cosH) : DEG * Math.acos(cosH)) / 15;
  const T = H + RA - 0.06571 * t - 6.622;
  let ut = (T - lngHour) % 24;
  if (ut < 0) ut += 24;
  const twHours = (ut + 8) % 24;
  return Math.round(twHours * 60);
}

function formatHm(totalMins) {
  if (totalMins === null || totalMins === undefined) return "—";
  const mins = ((totalMins % 1440) + 1440) % 1440;
  const h = Math.floor(mins / 60);
  const m = mins % 60;
  return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}`;
}

export function calcTaiwanSunTimes(lat, lon, dateObj = new Date()) {
  // 轉成台灣日期計算一年中的第幾天
  const twMs = dateObj.getTime() + 8 * 3600 * 1000;
  const twDate = new Date(twMs);
  const year = twDate.getUTCFullYear();
  const startOfYear = Date.UTC(year, 0, 1);
  const curDayUtc = Date.UTC(year, twDate.getUTCMonth(), twDate.getUTCDate());
  const dayOfYear = Math.floor((curDayUtc - startOfYear) / 86400000) + 1;

  // 90.833° = 官方日出／日落；96° = 民用曙光（天亮不需頭燈）／民用暮光（天黑需開頭燈）
  const dawnMins = calcSolarEventMinutes(lat, lon, dayOfYear, 96.0, true);
  const sunriseMins = calcSolarEventMinutes(lat, lon, dayOfYear, 90.833, true);
  const sunsetMins = calcSolarEventMinutes(lat, lon, dayOfYear, 90.833, false);
  const duskMins = calcSolarEventMinutes(lat, lon, dayOfYear, 96.0, false);

  let daylightLabel = "";
  if (sunriseMins !== null && sunsetMins !== null) {
    const diff = sunsetMins - sunriseMins;
    if (diff > 0) {
      const h = Math.floor(diff / 60);
      const m = diff % 60;
      daylightLabel = `${h} 時 ${m} 分`;
    }
  }

  return {
    dawn: formatHm(dawnMins),
    sunrise: formatHm(sunriseMins),
    sunset: formatHm(sunsetMins),
    dusk: formatHm(duskMins),
    daylightLabel
  };
}
