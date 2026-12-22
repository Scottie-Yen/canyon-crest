/**
 * 將圖片（DataURL 或 Blob）透過 Canvas 縮圖並壓縮成 WebP（失敗時自動降級 JPEG）
 * 預設長邊上限 1280px、品質 0.75，一般手機照片可從 4~8MB 壓縮至 80~160KB
 */
export async function compressImageToBlob(
  source,
  { maxEdge = 1280, quality = 0.75 } = {}
) {
  const img = await loadImageElement(source);
  const srcWidth = img.naturalWidth || img.width;
  const srcHeight = img.naturalHeight || img.height;

  const scale = Math.min(1, maxEdge / Math.max(srcWidth, srcHeight));
  const targetWidth = Math.max(1, Math.round(srcWidth * scale));
  const targetHeight = Math.max(1, Math.round(srcHeight * scale));

  const canvas = document.createElement("canvas");
  canvas.width = targetWidth;
  canvas.height = targetHeight;

  const ctx = canvas.getContext("2d");
  ctx.drawImage(img, 0, 0, targetWidth, targetHeight);

  let blob = await canvasToBlob(canvas, "image/webp", quality);
  if (!blob || blob.type !== "image/webp") {
    blob = await canvasToBlob(canvas, "image/jpeg", Math.min(0.82, quality + 0.05));
  }
  if (!blob) {
    throw new Error("瀏覽器圖片壓縮失敗");
  }
  return blob;
}

/**
 * 將雲端圖片網址（如 /api/gpx/media/...）轉為 DataURL，供既有 zipHandler.js 打包使用
 */
export async function imageUrlToDataUrl(url) {
  if (!url || url.startsWith("data:")) return url;
  const res = await fetch(url, { credentials: "same-origin" });
  if (!res.ok) {
    throw new Error(`讀取雲端照片失敗（HTTP ${res.status}）`);
  }
  const blob = await res.blob();
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onloadend = () => resolve(String(reader.result || ""));
    reader.onerror = () => reject(new Error("照片轉換失敗"));
    reader.readAsDataURL(blob);
  });
}

function loadImageElement(source) {
  return new Promise((resolve, reject) => {
    const img = new Image();
    let objectUrl = null;

    img.onload = () => {
      if (objectUrl) URL.revokeObjectURL(objectUrl);
      resolve(img);
    };
    img.onerror = () => {
      if (objectUrl) URL.revokeObjectURL(objectUrl);
      reject(new Error("無法解析圖片內容"));
    };

    if (source instanceof Blob) {
      objectUrl = URL.createObjectURL(source);
      img.src = objectUrl;
    } else {
      img.src = source;
    }
  });
}

function canvasToBlob(canvas, type, quality) {
  return new Promise((resolve) => {
    canvas.toBlob((blob) => resolve(blob), type, quality);
  });
}