import ExcelJS from "exceljs";
import { latLonToTwd97 } from "./coordParser";

/**
 * 將 "HH:MM" 時間字串轉為 Excel 內部一天的小數比例（0 ~ 1）
 */
function timeStrToExcelFraction(timeStr) {
  if (!timeStr || !/^\d{1,2}:\d{2}$/.test(timeStr)) return null;
  const [h, m] = timeStr.split(":").map(Number);
  if (Number.isNaN(h) || Number.isNaN(m)) return null;
  return (h * 60 + m) / 1440;
}

/**
 * 將 1-based 欄位索引轉為 Excel 欄名（如 4 -> "D"）
 */
function colIndexToLetter(colIdx) {
  let col = colIdx;
  let letter = "";
  while (col > 0) {
    const rem = (col - 1) % 26;
    letter = String.fromCharCode(65 + rem) + letter;
    col = Math.floor((col - 1) / 26);
  }
  return letter;
}

function sanitizeFileName(name) {
  return (name || "路段實測行程時間表")
    .trim()
    .replace(/[\\/:*?"<>|]/g, "_");
}

function applyBaseBorder(cell) {
  cell.border = {
    top: { style: "thin", color: { argb: "FFD9E1F2" } },
    left: { style: "thin", color: { argb: "FFD9E1F2" } },
    bottom: { style: "thin", color: { argb: "FFD9E1F2" } },
    right: { style: "thin", color: { argb: "FFD9E1F2" } }
  };
}

function getRatioColorPair(idx) {
  const palette = [
    { labelBg: "FFFCE5CD", valBg: "FFF9CB9C" }, // 橘（重裝）
    { labelBg: "FFFFF2CC", valBg: "FFFFE599" }, // 黃（輕裝）
    { labelBg: "FFE0F2FE", valBg: "FFBAE6FD" }, // 藍
    { labelBg: "FFDCFCE7", valBg: "FFBBF7D0" }, // 綠
    { labelBg: "FFF3E8FF", valBg: "FFE9D5FF" } // 紫
  ];
  return palette[idx % palette.length];
}

/**
 * 依路段時間預測行程表產出含樣式與動態公式的 .xlsx 檔案
 *
 * 內建離線動態公式：
 * 1. 每日上方皆列出該日獨立倍率格，修改數值會自動重算整天換算時間與預計抵達時刻
 * 2. 下山後在 F 欄填入實際抵達時間，G 欄自動換算該段與當日總實測腳程倍率
 * 3. 已自動帶入眾包 GPX 實測每段距離(km)、爬升(m)、下降(m)，並於每日小計自動加總
 */
export async function exportSegmentPlanToExcel({ tripName, days }) {
  const workbook = new ExcelJS.Workbook();
  workbook.creator = "CanyonCrest";
  workbook.created = new Date();

  const sheet = workbook.addWorksheet("行程時間表", {
    views: [{ state: "frozen", ySplit: 2 }]
  });

  sheet.columns = [
    { width: 16 }, // A: 備註
    { width: 24 }, // B: 階段 / 地標或活動
    { width: 15 }, // C: 實測時間(分)
    { width: 15 }, // D: 換算時間(分)
    { width: 11 }, // E: 預計時間
    { width: 11 }, // F: 實際時間
    { width: 13 }, // G: 腳程倍率
    { width: 12 }, // H: 距離(km)
    { width: 13 }, // I: 累計距離(km)
    { width: 12 }, // J: 爬升(m)
    { width: 12 } // K: 下降(m)
  ];

  // ===== 頂部標題列 =====
  sheet.mergeCells("A1:D2");
  const titleCell = sheet.getCell("A1");
  titleCell.value = tripName || "路段實測行程時間表";
  titleCell.font = {
    name: "微軟正黑體",
    size: 18,
    bold: true,
    color: { argb: "FF0F172A" }
  };
  titleCell.alignment = { vertical: "middle", horizontal: "left", indent: 1 };
  titleCell.fill = {
    type: "pattern",
    pattern: "solid",
    fgColor: { argb: "FF9FC5E8" }
  };
  applyBaseBorder(titleCell);

  sheet.mergeCells("E1:K2");
  const subCell = sheet.getCell("E1");
  subCell.value = "由 CanyonCrest 路段時間預測資料庫產出（修改每日倍率或填入實際時間可離線自動重算）";
  subCell.font = {
    name: "微軟正黑體",
    size: 10,
    color: { argb: "FF334155" }
  };
  subCell.alignment = { vertical: "middle", horizontal: "right", indent: 1 };
  subCell.fill = {
    type: "pattern",
    pattern: "solid",
    fgColor: { argb: "FFEFF6FF" }
  };
  applyBaseBorder(subCell);

  sheet.getRow(1).height = 22;
  sheet.getRow(2).height = 24;

  let curRow = 4;

  days.forEach((day) => {
    const dayRatios =
      Array.isArray(day.ratios) && day.ratios.length > 0
        ? day.ratios
        : [
            { id: "heavy", label: "重裝", value: 1 },
            { id: "light", label: "輕裝", value: 1 }
          ];

    // ----- 1. 每日獨立速度倍率列 -----
    const ratioCellMap = {};
    const ratiosPerRow = 4;

    for (let start = 0; start < dayRatios.length; start += ratiosPerRow) {
      const chunk = dayRatios.slice(start, start + ratiosPerRow);
      const mRow = sheet.getRow(curRow);
      mRow.height = 21;

      if (start === 0) {
        const dayBadgeCell = mRow.getCell(1);
        dayBadgeCell.value = day.dateText
          ? `${day.dayLabel} ${day.dateText}`
          : day.dayLabel;
        dayBadgeCell.font = { name: "微軟正黑體", size: 10, bold: true };
        dayBadgeCell.fill = {
          type: "pattern",
          pattern: "solid",
          fgColor: { argb: "FFFFFF00" }
        };
        dayBadgeCell.alignment = { vertical: "middle", horizontal: "left" };

        const multTitleCell = mRow.getCell(2);
        multTitleCell.value = "本日速度倍率";
        multTitleCell.font = {
          name: "微軟正黑體",
          size: 9.5,
          bold: true,
          color: { argb: "FF475569" }
        };
        multTitleCell.alignment = { vertical: "middle", horizontal: "right" };
      }

      chunk.forEach((ratio, offset) => {
        const globalIdx = start + offset;
        const labelCol = 3 + offset * 2;
        const valCol = labelCol + 1;
        const colors = getRatioColorPair(globalIdx);
        const safeVal = Number(ratio.value) > 0 ? Number(ratio.value) : 1;

        const lCell = mRow.getCell(labelCol);
        lCell.value = ratio.label || `倍率${globalIdx + 1}`;
        lCell.font = { name: "微軟正黑體", size: 9.5, bold: true };
        lCell.alignment = { vertical: "middle", horizontal: "center" };
        lCell.fill = {
          type: "pattern",
          pattern: "solid",
          fgColor: { argb: colors.labelBg }
        };
        applyBaseBorder(lCell);

        const vCell = mRow.getCell(valCol);
        vCell.value = safeVal;
        vCell.numFmt = "0.0#";
        vCell.font = { name: "微軟正黑體", size: 10, bold: true };
        vCell.alignment = { vertical: "middle", horizontal: "center" };
        vCell.fill = {
          type: "pattern",
          pattern: "solid",
          fgColor: { argb: colors.valBg }
        };
        applyBaseBorder(vCell);

        ratioCellMap[ratio.id] = {
          ref: `$${colIndexToLetter(valCol)}$${curRow}`,
          value: safeVal
        };
      });

      curRow += 1;
    }

    const fallbackRatioEntry = ratioCellMap[dayRatios[0].id];

    // ----- 2. 每日欄位表頭列 -----
    const hRow = sheet.getRow(curRow);
    hRow.height = 22;

    const headers = [
      "備註",
      day.sectionLabel || "上山",
      "實測時間(分)",
      "換算時間(分)",
      "預計時間",
      "實際時間",
      "實測倍率",
      "距離(km)",
      "累計距離(km)",
      "爬升(m)",
      "下降(m)"
    ];

    headers.forEach((text, i) => {
      const cell = hRow.getCell(i + 1);
      cell.value = text;
      cell.font = {
        name: "微軟正黑體",
        size: 10,
        bold: true,
        color: { argb: i === 1 ? "FFFFFFFF" : "FF0F172A" }
      };
      cell.alignment = {
        vertical: "middle",
        horizontal: i <= 1 ? "left" : "center"
      };
      cell.fill = {
        type: "pattern",
        pattern: "solid",
        fgColor: { argb: i === 1 ? "FF0284C7" : "FFF1F5F9" }
      };
      applyBaseBorder(cell);
    });

    curRow += 1;

    // ----- 3. 逐列寫入行程節點與動態公式 -----
    const firstDataRow = curRow;
    let lastTimeRow = null;
    let lastClockFraction = null;
    let prevRowIdx = null;
    let runningDist = 0;
    const legFormulaPairs = [];

    (day.rows || []).forEach((row, idx) => {
      const rIdx = curRow;
      const eRow = sheet.getRow(rIdx);
      eRow.height = 21;

      // A 欄：備註
      const noteCell = eRow.getCell(1);
      noteCell.value = row.note || "";
      noteCell.font = {
        name: "微軟正黑體",
        size: 10,
        color: { argb: "FF475569" }
      };
      noteCell.alignment = { vertical: "middle", horizontal: "left" };

      // B 欄：地標／活動名稱
      const nameCell = eRow.getCell(2);
      nameCell.value = row.name || "";
      nameCell.font = {
        name: "微軟正黑體",
        size: 10,
        bold: row.type === "start"
      };
      nameCell.alignment = { vertical: "middle", horizontal: "left" };

      // C 欄：實測時間(分) & D 欄：換算時間(分)
      const baseCell = eRow.getCell(3);
      const calcCell = eRow.getCell(4);
      baseCell.alignment = { vertical: "middle", horizontal: "right" };
      calcCell.alignment = { vertical: "middle", horizontal: "right" };

      let addedMinutes = 0;

      if (row.type === "segment" && Number(row.baseMins) > 0) {
        const baseMin = Math.round(Number(row.baseMins));
        const targetRatio = ratioCellMap[row.ratioId] || fallbackRatioEntry;
        const calcMin = Math.round(baseMin * targetRatio.value);
        addedMinutes = calcMin;

        baseCell.value = baseMin;
        baseCell.font = { name: "微軟正黑體", size: 10 };

        calcCell.value = {
          formula: `ROUND(C${rIdx}*${targetRatio.ref},0)`,
          result: calcMin
        };
        calcCell.font = {
          name: "微軟正黑體",
          size: 10,
          color: { argb: "FF0369A1" }
        };
      } else if (Number(row.customMinutes) > 0) {
        const cMin = Math.round(Number(row.customMinutes));
        addedMinutes = cMin;
        calcCell.value = cMin;
        calcCell.font = { name: "微軟正黑體", size: 10 };
      }

      // E 欄：預計時間 & F 欄：實際時間
      const estCell = eRow.getCell(5);
      const actCell = eRow.getCell(6);
      estCell.numFmt = "h:mm";
      actCell.numFmt = "h:mm";
      estCell.alignment = { vertical: "middle", horizontal: "right" };
      actCell.alignment = { vertical: "middle", horizontal: "right" };
      estCell.font = { name: "微軟正黑體", size: 10 };
      actCell.font = { name: "微軟正黑體", size: 10 };

      const dayStartFrac =
        idx === 0 ? timeStrToExcelFraction(day.startTime) : null;

      if (idx === 0 && dayStartFrac !== null) {
        estCell.value = dayStartFrac;
        lastClockFraction = dayStartFrac;
        lastTimeRow = rIdx;
        estCell.fill = {
          type: "pattern",
          pattern: "solid",
          fgColor: { argb: "FFFF6D01" }
        };
        actCell.fill = {
          type: "pattern",
          pattern: "solid",
          fgColor: { argb: "FFFF6D01" }
        };
      } else if (row.type === "start" && lastTimeRow !== null) {
        estCell.value = {
          formula: `E${lastTimeRow}`,
          result: lastClockFraction
        };
        lastTimeRow = rIdx;
        estCell.fill = {
          type: "pattern",
          pattern: "solid",
          fgColor: { argb: "FFFF6D01" }
        };
        actCell.fill = {
          type: "pattern",
          pattern: "solid",
          fgColor: { argb: "FFFF6D01" }
        };
        if (prevRowIdx !== null) {
          actCell.value = {
            formula: `IF(ISNUMBER(F${prevRowIdx}),F${prevRowIdx},"")`,
            result: ""
          };
        }
      } else if (lastTimeRow !== null && addedMinutes > 0) {
        const nextFrac = (lastClockFraction || 0) + addedMinutes / 1440;
        estCell.value = {
          formula: `E${lastTimeRow}+D${rIdx}/1440`,
          result: nextFrac
        };
        lastClockFraction = nextFrac;
        lastTimeRow = rIdx;
      }

      // G 欄：行後實際腳程倍率公式
      const realRatioCell = eRow.getCell(7);
      realRatioCell.alignment = { vertical: "middle", horizontal: "right" };
      realRatioCell.font = { name: "微軟正黑體", size: 10 };
      if (
        row.type === "segment" &&
        Number(row.baseMins) > 0 &&
        prevRowIdx !== null
      ) {
        realRatioCell.value = {
          formula: `IF(AND(ISNUMBER(F${rIdx}),ISNUMBER(F${prevRowIdx}),ISNUMBER(C${rIdx}),C${rIdx}>0),ROUND((F${rIdx}-F${prevRowIdx})*1440/C${rIdx},3),"")`,
          result: ""
        };
        legFormulaPairs.push({ row: rIdx, prev: prevRowIdx });
      }

      // H～K 欄：每段距離(km)、累計距離(km)、爬升(m)、下降(m)
      const distCell = eRow.getCell(8);
      const cumDistCell = eRow.getCell(9);
      const ascCell = eRow.getCell(10);
      const descCell = eRow.getCell(11);

      [distCell, cumDistCell, ascCell, descCell].forEach((c) => {
        c.alignment = { vertical: "middle", horizontal: "right" };
        c.font = { name: "微軟正黑體", size: 10 };
      });

      if (row.type === "segment") {
        const dKm = Math.max(0, Number(row.distanceKm) || 0);
        const ascM = Math.max(0, Math.round(Number(row.ascentM) || 0));
        const descM = Math.max(0, Math.round(Number(row.descentM) || 0));
        runningDist = Number((runningDist + dKm).toFixed(2));

        distCell.value = Number(dKm.toFixed(2));
        distCell.numFmt = "0.00";
        cumDistCell.value = {
          formula: `ROUND(SUM($H$${firstDataRow}:H${rIdx}),2)`,
          result: runningDist
        };
        cumDistCell.numFmt = "0.00";
        ascCell.value = ascM;
        descCell.value = descM;
      }

      for (let col = 1; col <= 11; col++) {
        applyBaseBorder(eRow.getCell(col));
      }

      prevRowIdx = rIdx;
      curRow += 1;
    });

    const lastDataRow = curRow - 1;

    // ----- 4. 每日小計列 -----
    if (lastDataRow >= firstDataRow) {
      const sRow = sheet.getRow(curRow);
      sRow.height = 22;

      const labelCell = sRow.getCell(2);
      labelCell.value = "本日小計";
      labelCell.font = { name: "微軟正黑體", size: 10, bold: true };
      labelCell.alignment = { vertical: "middle", horizontal: "right" };

      const sumBaseCell = sRow.getCell(3);
      sumBaseCell.value = {
        formula: `SUM(C${firstDataRow}:C${lastDataRow})`,
        result: (day.rows || []).reduce(
          (acc, r) =>
            acc + (r.type === "segment" ? Math.round(Number(r.baseMins) || 0) : 0),
          0
        )
      };
      sumBaseCell.font = { name: "微軟正黑體", size: 10, bold: true };
      sumBaseCell.alignment = { vertical: "middle", horizontal: "right" };

      const sumCalcCell = sRow.getCell(4);
      sumCalcCell.value = {
        formula: `SUM(D${firstDataRow}:D${lastDataRow})`,
        result: (day.rows || []).reduce((acc, r) => {
          if (r.type === "segment" && Number(r.baseMins) > 0) {
            const target = ratioCellMap[r.ratioId] || fallbackRatioEntry;
            return acc + Math.round(Math.round(Number(r.baseMins)) * target.value);
          }
          return acc + Math.round(Number(r.customMinutes) || 0);
        }, 0)
      };
      sumCalcCell.font = { name: "微軟正黑體", size: 10, bold: true };
      sumCalcCell.alignment = { vertical: "middle", horizontal: "right" };

      const avgRatioLabel = sRow.getCell(6);
      avgRatioLabel.value = "總實測倍率";
      avgRatioLabel.font = { name: "微軟正黑體", size: 10, bold: true };
      avgRatioLabel.alignment = { vertical: "middle", horizontal: "right" };

      const avgRatioVal = sRow.getCell(7);
      avgRatioVal.font = { name: "微軟正黑體", size: 10, bold: true };
      avgRatioVal.alignment = { vertical: "middle", horizontal: "right" };

      if (legFormulaPairs.length > 0) {
        const uniqueFCells = [
          ...new Set(legFormulaPairs.flatMap((p) => [`F${p.prev}`, `F${p.row}`]))
        ];
        const checkExpr = uniqueFCells.map((ref) => `ISNUMBER(${ref})`).join(",");
        const diffSumExpr = legFormulaPairs
          .map((p) => `(F${p.row}-F${p.prev})`)
          .join("+");
        avgRatioVal.value = {
          formula: `IF(AND(${checkExpr}),ROUND((${diffSumExpr})*1440/SUM(C${firstDataRow}:C${lastDataRow}),3),"")`,
          result: ""
        };
      }

      const sumDistCell = sRow.getCell(8);
      const totalDistVal = Number(
        (day.rows || [])
          .reduce(
            (acc, r) => acc + (r.type === "segment" ? Number(r.distanceKm) || 0 : 0),
            0
          )
          .toFixed(2)
      );
      sumDistCell.value = {
        formula: `ROUND(SUM(H${firstDataRow}:H${lastDataRow}),2)`,
        result: totalDistVal
      };
      sumDistCell.numFmt = "0.00";
      sumDistCell.font = { name: "微軟正黑體", size: 10, bold: true };
      sumDistCell.alignment = { vertical: "middle", horizontal: "right" };

      const distLabelCell = sRow.getCell(9);
      distLabelCell.value = "總距離 / 爬升 / 下降";
      distLabelCell.font = {
        name: "微軟正黑體",
        size: 9,
        bold: true,
        color: { argb: "FF475569" }
      };
      distLabelCell.alignment = { vertical: "middle", horizontal: "center" };

      const sumAscCell = sRow.getCell(10);
      sumAscCell.value = {
        formula: `SUM(J${firstDataRow}:J${lastDataRow})`,
        result: (day.rows || []).reduce(
          (acc, r) =>
            acc + (r.type === "segment" ? Math.round(Number(r.ascentM) || 0) : 0),
          0
        )
      };
      sumAscCell.font = { name: "微軟正黑體", size: 10, bold: true };
      sumAscCell.alignment = { vertical: "middle", horizontal: "right" };

      const sumDescCell = sRow.getCell(11);
      sumDescCell.value = {
        formula: `SUM(K${firstDataRow}:K${lastDataRow})`,
        result: (day.rows || []).reduce(
          (acc, r) =>
            acc + (r.type === "segment" ? Math.round(Number(r.descentM) || 0) : 0),
          0
        )
      };
      sumDescCell.font = { name: "微軟正黑體", size: 10, bold: true };
      sumDescCell.alignment = { vertical: "middle", horizontal: "right" };

      for (let col = 1; col <= 11; col++) {
        const c = sRow.getCell(col);
        c.fill = {
          type: "pattern",
          pattern: "solid",
          fgColor: { argb: "FFF8FAFC" }
        };
        applyBaseBorder(c);
      }

      curRow += 2;
    }
  });

  // ===== 第二張工作表：點位座標與海拔總覽（方便留守人／離線比對） =====
  const wpSheet = workbook.addWorksheet("點位座標與海拔", {
    views: [{ state: "frozen", ySplit: 1 }]
  });
  wpSheet.columns = [
    { width: 8 }, // #
    { width: 14 }, // 天數
    { width: 24 }, // 點位名稱
    { width: 12 }, // 預計時間
    { width: 12 }, // 海拔(m)
    { width: 15 }, // 緯度(Lat)
    { width: 15 }, // 經度(Lon)
    { width: 13 }, // TWD97 X
    { width: 13 }, // TWD97 Y
    { width: 22 } // 備註
  ];

  const wpHead = wpSheet.getRow(1);
  wpHead.height = 22;
  [
    "#",
    "天數",
    "點位名稱",
    "預計時間",
    "海拔(m)",
    "緯度(Lat)",
    "經度(Lon)",
    "TWD97 X",
    "TWD97 Y",
    "備註"
  ].forEach((text, idx) => {
    const c = wpHead.getCell(idx + 1);
    c.value = text;
    c.font = { name: "微軟正黑體", size: 10, bold: true, color: { argb: "FFFFFFFF" } };
    c.alignment = { vertical: "middle", horizontal: idx === 2 || idx === 9 ? "left" : "center" };
    c.fill = { type: "pattern", pattern: "solid", fgColor: { argb: "FF047857" } };
    applyBaseBorder(c);
  });

  let wpSeq = 0;
  let wpRowIdx = 2;
  days.forEach((day) => {
    const dayStr = day.dateText ? `${day.dayLabel} ${day.dateText}` : day.dayLabel;
    (day.rows || []).forEach((row) => {
      if ((row.type !== "start" && row.type !== "segment") || !row.coord) return;
      wpSeq += 1;
      const r = wpSheet.getRow(wpRowIdx);
      r.height = 20;
      const t97 = latLonToTwd97(Number(row.coord.lat), Number(row.coord.lon));
      const vals = [
        wpSeq,
        dayStr,
        row.name || `點位 ${wpSeq}`,
        row.estimatedTime || "",
        row.eleM !== null && row.eleM !== undefined && row.eleM !== "" ? Math.round(Number(row.eleM)) : "",
        Number(Number(row.coord.lat).toFixed(6)),
        Number(Number(row.coord.lon).toFixed(6)),
        t97.x,
        t97.y,
        row.note || ""
      ];
      vals.forEach((v, i) => {
        const c = r.getCell(i + 1);
        c.value = v;
        c.font = { name: "微軟正黑體", size: 10 };
        c.alignment = {
          vertical: "middle",
          horizontal: i === 2 || i === 9 ? "left" : i >= 4 ? "right" : "center"
        };
        if (i === 5 || i === 6) c.numFmt = "0.000000";
        applyBaseBorder(c);
      });
      wpRowIdx += 1;
    });
  });

  const buffer = await workbook.xlsx.writeBuffer();
  const blob = new Blob([buffer], {
    type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
  });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `${sanitizeFileName(tripName)}.xlsx`;
  link.click();
  URL.revokeObjectURL(url);
}
