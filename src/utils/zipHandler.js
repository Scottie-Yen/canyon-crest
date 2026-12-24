import JSZip from "jszip";
import { parseGpxContent, buildExportGpx, wgs84ToTwd97 } from "./gpxParser.js";

function parseDataUrl(dataUrl) {
  const match = /^data:image\/([a-zA-Z0-9+.-]+);base64,(.+)$/.exec(
    dataUrl || ""
  );
  if (!match) return null;
  let ext = match[1].toLowerCase();
  if (ext === "jpeg") ext = "jpg";
  if (ext === "svg+xml") ext = "svg";
  return { ext, base64: match[2] };
}

function getMimeByFilename(filename) {
  const lower = filename.toLowerCase();
  if (lower.endsWith(".png")) return "image/png";
  if (lower.endsWith(".webp")) return "image/webp";
  if (lower.endsWith(".gif")) return "image/gif";
  return "image/jpeg";
}

async function restoreImagesFromZip(zip, paths) {
  const images = [];
  for (const path of Array.isArray(paths) ? paths : []) {
    const imgEntry = zip.file(path);
    if (imgEntry) {
      const base64 = await imgEntry.async("base64");
      const mime = getMimeByFilename(path);
      images.push(`data:${mime};base64,${base64}`);
    }
  }
  return images;
}

/**
 * 將 GPX 軌跡、原始航點（含修改與照片）、自訂標註與多張實體照片打包為 .zip Blob
 */
export async function exportZipPackage(gpxData, annotations = []) {
  const zip = new JSZip();
  const photosFolder = zip.folder("photos");

  const manifestWaypoints = (gpxData.waypoints || []).map((wpt, idx) => {
    const photoPaths = [];
    const imgList = Array.isArray(wpt.images) ? wpt.images : [];

    imgList.forEach((dataUrl, imgIdx) => {
      const parsed = parseDataUrl(dataUrl);
      if (parsed) {
        const fileName = `wpt_${idx + 1}_img_${imgIdx + 1}.${parsed.ext}`;
        photosFolder.file(fileName, parsed.base64, { base64: true });
        photoPaths.push(`photos/${fileName}`);
      }
    });

    return {
      id: wpt.id,
      pointIndex: wpt.pointIndex,
      distanceKm: wpt.distanceKm,
      ele: wpt.ele,
      lat: wpt.lat,
      lon: wpt.lon,
      twd97: wpt.twd97 || wgs84ToTwd97(wpt.lat, wpt.lon),
      name: wpt.name || "",
      takenAt: wpt.takenAt || "",
      text: wpt.text || "",
      photoPaths
    };
  });

  const manifestAnnotations = annotations.map((note, idx) => {
    const photoPaths = [];
    const imgList = Array.isArray(note.images) ? note.images : [];

    imgList.forEach((dataUrl, imgIdx) => {
      const parsed = parseDataUrl(dataUrl);
      if (parsed) {
        const fileName = `point_${idx + 1}_img_${imgIdx + 1}.${parsed.ext}`;
        photosFolder.file(fileName, parsed.base64, { base64: true });
        photoPaths.push(`photos/${fileName}`);
      }
    });

    return {
      id: note.id,
      pointIndex: note.pointIndex,
      distanceKm: note.distanceKm,
      ele: note.ele,
      lat: note.lat,
      lon: note.lon,
      twd97: note.twd97 || wgs84ToTwd97(note.lat, note.lon),
      name: note.name || "",
      takenAt: note.takenAt || "",
      text: note.text || "",
      photoPaths
    };
  });

  const gpxXml = buildExportGpx(gpxData, annotations);
  zip.file("route.gpx", gpxXml);

  zip.file(
    "annotations.json",
    JSON.stringify(
      {
        version: 2,
        description: gpxData.description || "",
        waypoints: manifestWaypoints,
        annotations: manifestAnnotations
      },
      null,
      2
    )
  );

  return await zip.generateAsync({ type: "blob" });
}

/**
 * 讀取上傳的 .zip 壓縮檔，還原 GPX 路線、原始航點（含照片）與自訂標註
 */
export async function parseZipPackage(file) {
  const zip = await JSZip.loadAsync(file);

  let gpxEntry = zip.file("route.gpx");
  if (!gpxEntry) {
    const gpxMatches = zip
      .file(/\.gpx$/i)
      .filter((f) => !f.name.startsWith("__MACOSX/"));
    gpxEntry = gpxMatches[0] || null;
  }

  if (!gpxEntry) {
    throw new Error("壓縮檔內找不到任何 .gpx 軌跡檔案。");
  }

  const manifestEntry = zip.file("annotations.json");
  const gpxXmlText = await gpxEntry.async("string");
  const fallbackName = file.name.replace(/\.zip$/i, "");

  const gpxData = parseGpxContent(gpxXmlText, fallbackName, {
    excludeCustomAnnotations: Boolean(manifestEntry)
  });

  const restoredAnnotations = [];

  if (manifestEntry) {
    const manifestText = await manifestEntry.async("string");
    const manifest = JSON.parse(manifestText);
    if (typeof manifest.description === "string") {
      gpxData.description = manifest.description;
    }
    const maxIdx = Math.max(gpxData.points.length - 1, 0);

    // 還原 v2 壓縮包內的原始航點（包含名稱、說明、照片與刪除結果）
    if (Array.isArray(manifest.waypoints)) {
      const restoredWaypoints = [];
      for (let i = 0; i < manifest.waypoints.length; i++) {
        const wpt = manifest.waypoints[i];
        const images = await restoreImagesFromZip(zip, wpt.photoPaths);
        const safeIndex = Math.min(Math.max(wpt.pointIndex ?? 0, 0), maxIdx);

        restoredWaypoints.push({
          id: wpt.id || `wpt-${i}`,
          pointIndex: safeIndex,
          distanceKm:
            wpt.distanceKm ?? gpxData.points[safeIndex]?.distanceKm ?? 0,
          ele: wpt.ele ?? gpxData.points[safeIndex]?.ele ?? 0,
          lat: wpt.lat,
          lon: wpt.lon,
          twd97: wpt.twd97 || wgs84ToTwd97(wpt.lat, wpt.lon),
          name: wpt.name || `航點 #${i + 1}`,
          takenAt: wpt.takenAt || "",
          text: wpt.text || "",
          images
        });
      }
      gpxData.waypoints = restoredWaypoints;
    }

    const items = Array.isArray(manifest.annotations)
      ? manifest.annotations
      : [];
    for (const item of items) {
      const images = await restoreImagesFromZip(zip, item.photoPaths);
      const safeIndex = Math.min(Math.max(item.pointIndex ?? 0, 0), maxIdx);

      restoredAnnotations.push({
        id: item.id || Date.now() + Math.random(),
        pointIndex: safeIndex,
        distanceKm:
          item.distanceKm ?? gpxData.points[safeIndex]?.distanceKm ?? 0,
        ele: item.ele ?? gpxData.points[safeIndex]?.ele ?? 0,
        lat: item.lat,
        lon: item.lon,
        twd97: item.twd97 || wgs84ToTwd97(item.lat, item.lon),
        name: item.name || "",
        takenAt: item.takenAt || "",
        text: item.text || "",
        images
      });
    }
  }

  return { gpxData, annotations: restoredAnnotations };
}