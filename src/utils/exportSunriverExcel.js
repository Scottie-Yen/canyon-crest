import ExcelJS from "exceljs";

/**
 * 將 "HH:MM" 時間字串轉為 Excel 內部使用的「一天小數比例」（0 ~ 1）
 * 例如 "06:00" -> 0.25，搭配 numFmt "h:mm" 即可正確參與時間加減公式
 */
function timeStrToExcelFraction(timeStr) {
  if (!timeStr || !/^\d{1,2}:\d{2}$/.test(timeStr)) return null;
  const [h, m] = timeStr.split(":").map(Number);
  if (Number.isNaN(h) || Number.isNaN(m)) return null;
  return (h * 60 + m) / 1440;
}

/**
 * 將欄位編號（1-based）轉為 Excel 欄位英文字母（例如 4 -> "D"）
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

/**
 * 清理匯出檔名，避免作業系統不允許的特殊字元導致存檔失敗
 */
function sanitizeFileName(name) {
  return (name || "百岳上河行程表")
    .trim()
    .replace(/[\\/:*?"<>|]/g, "_");
}

/**
 * 替單一儲存格套用細框線樣式
 */
function applyBaseBorder(cell) {
  cell.border = {
    top: { style: "thin", color: { argb: "FFD9E1F2" } },
    left: { style: "thin", color: { argb: "FFD9E1F2" } },
    bottom: { style: "thin", color: { argb: "FFD9E1F2" } },
    right: { style: "thin", color: { argb: "FFD9E1F2" } }
  };
}

/**
 * 依倍率順序回傳對應的淺色底色，方便在 Excel 中一眼區分不同負重／速度設定
 */
function getRatioColorPair(idx) {
  const palette = [
    { labelBg: "FFFCE5CD", valBg: "FFF9CB9C" }, // 橘（預設重裝）
    { labelBg: "FFFFF2CC", valBg: "FFFFE599" }, // 黃（預設輕裝）
    { labelBg: "FFE0F2FE", valBg: "FFBAE6FD" }, // 藍（自訂倍率）
    { labelBg: "FFDCFCE7", valBg: "FFBBF7D0" }, // 綠（自訂倍率）
    { labelBg: "FFF3E8FF", valBg: "FFE9D5FF" } // 紫（自訂倍率）
  ];
  return palette[idx % palette.length];
}

/**
 * 依據行程規劃器資料產出含樣式與動態公式的 .xlsx 檔案並觸發下載
 *
 * 支援離線互動公式：
 * 1. 每一天上方皆獨立列出該日的倍率格（含重裝、輕裝及使用者自訂倍率），修改任一倍率格立即重算當天時間
 * 2. 下山後在 F 欄填入實際抵達時間，G 欄自動算出每段與當日「總上河倍率」
 * 3. 補填 H 欄海拔與 J 欄累計距離，I/K 欄自動算出爬升、總爬升/總下降與每段距離差
 */
export async function exportSunriverToExcel({ tripName, days }) {
  const workbook = new ExcelJS.Workbook();
  workbook.creator = "CanyonCrest";
  workbook.created = new Date();

  const sheet = workbook.addWorksheet("行程時間表", {
    views: [{ state: "frozen", ySplit: 2 }]
  });

  // 設定 11 欄寬度，避免在 Excel 或 Google 試算表開啟時出現 ### 截斷
  sheet.columns = [
    { width: 16 }, // A: 天數 / 備註
    { width: 24 }, // B: 階段 / 地標名稱
    { width: 15 }, // C: 上河時間(分鐘)
    { width: 15 }, // D: RatioTime(mins)
    { width: 11 }, // E: 預計時間
    { width: 11 }, // F: 實際時間
    { width: 14 }, // G: 上河倍率
    { width: 13 }, // H: 海拔(m)
    { width: 13 }, // I: 爬升(m)
    { width: 12 }, // J: 距離(km)
    { width: 15 } // K: 每段距離差(km)
  ];

  // ===== 頂部行程標題列（第 1～2 列） =====
  sheet.mergeCells("A1:C2");
  const titleCell = sheet.getCell("A1");
  titleCell.value = tripName || "百岳上河行程表";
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

  sheet.getRow(1).height = 22;
  sheet.getRow(2).height = 24;

  // 從第 4 列起依序寫入每一天
  let curRow = 4;

  days.forEach((day) => {
    const dayRatios =
      Array.isArray(day.ratios) && day.ratios.length > 0
        ? day.ratios
        : [
            { id: "heavy", label: "重裝", value: 1 },
            { id: "light", label: "輕裝", value: 1 }
          ];

    // ----- 1. 每日獨立倍率設定列（每列最多放 4 組倍率，超過自動換列） -----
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
      "上河時間(分鐘)",
      "RatioTime(mins)",
      "時間",
      "實際時間",
      "上河倍率",
      "海拔(m)",
      "爬升(m)",
      "距離(km)",
      "每段距離差(km)"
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
        fgColor: { argb: i === 1 ? "FF4A86E8" : "FFF1F5F9" }
      };
      applyBaseBorder(cell);
    });

    curRow += 1;

    // ----- 3. 逐列寫入行程節點與動態公式 -----
    const firstDataRow = curRow;
    let lastTimeRow = null;
    let lastClockFraction = null;
    let prevRowIdx = null;
    const trailFormulaPairs = [];

    (day.rows || []).forEach((row, idx) => {
      const rIdx = curRow;
      const eRow = sheet.getRow(rIdx);
      eRow.height = 21;

      // A 欄：備註（百岳若無自訂備註則自動標註「百岳」）
      const noteCell = eRow.getCell(1);
      noteCell.value = row.note || (row.centuple ? "百岳" : "");
      noteCell.font = {
        name: "微軟正黑體",
        size: 10,
        color: { argb: "FF475569" }
      };
      noteCell.alignment = { vertical: "middle", horizontal: "left" };

      // B 欄：地標或活動名稱
      const nameCell = eRow.getCell(2);
      nameCell.value = row.name || "";
      nameCell.font = {
        name: "微軟正黑體",
        size: 10,
        bold: Boolean(row.centuple)
      };
      nameCell.alignment = { vertical: "middle", horizontal: "left" };

      // C 欄：上河時間(分鐘) 與 D 欄：RatioTime(mins)
      const srCell = eRow.getCell(3);
      const ratioCell = eRow.getCell(4);
      srCell.alignment = { vertical: "middle", horizontal: "right" };
      ratioCell.alignment = { vertical: "middle", horizontal: "right" };

      let addedMinutes = 0;

      if (row.type === "trail" && Number(row.sunriverTime) > 0) {
        const srMin = Number(row.sunriverTime);
        const targetRatio = ratioCellMap[row.ratioId] || fallbackRatioEntry;
        const calcMin = Math.round(srMin * targetRatio.value);
        addedMinutes = calcMin;

        srCell.value = srMin;
        srCell.font = { name: "微軟正黑體", size: 10 };

        ratioCell.value = {
          formula: `ROUND(C${rIdx}*${targetRatio.ref},0)`,
          result: calcMin
        };
        ratioCell.font = {
          name: "微軟正黑體",
          size: 10,
          color: { argb: "FF7E22CE" }
        };
      } else if (Number(row.customMinutes) > 0) {
        const cMin = Number(row.customMinutes);
        addedMinutes = cMin;
        ratioCell.value = cMin;
        ratioCell.font = { name: "微軟正黑體", size: 10 };
      }

      // E 欄：預計時間（第 1 列為出發時間橘底，後續由公式自動累加）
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

      // G 欄：行後實際上河倍率公式（填寫 F 欄實際時間後自動顯示）
      const realRatioCell = eRow.getCell(7);
      realRatioCell.alignment = { vertical: "middle", horizontal: "right" };
      realRatioCell.font = { name: "微軟正黑體", size: 10 };
      if (
        row.type === "trail" &&
        Number(row.sunriverTime) > 0 &&
        prevRowIdx !== null
      ) {
        realRatioCell.value = {
          formula: `IF(AND(ISNUMBER(F${rIdx}),ISNUMBER(F${prevRowIdx}),ISNUMBER(C${rIdx}),C${rIdx}>0),ROUND((F${rIdx}-F${prevRowIdx})*1440/C${rIdx},3),"")`,
          result: ""
        };
        trailFormulaPairs.push({ row: rIdx, prev: prevRowIdx });
      }

      // H～K 欄：海拔、爬升、距離、每段距離差（預留公式供離線補填）
      const elevCell = eRow.getCell(8);
      const gainCell = eRow.getCell(9);
      const distCell = eRow.getCell(10);
      const distDiffCell = eRow.getCell(11);

      [elevCell, gainCell, distCell, distDiffCell].forEach((c) => {
        c.alignment = { vertical: "middle", horizontal: "right" };
        c.font = { name: "微軟正黑體", size: 10 };
      });

      if (prevRowIdx !== null) {
        gainCell.value = {
          formula: `IF(AND(ISNUMBER(H${rIdx}),ISNUMBER(H${prevRowIdx})),H${rIdx}-H${prevRowIdx},"")`,
          result: ""
        };
        distDiffCell.value = {
          formula: `IF(AND(ISNUMBER(J${rIdx}),ISNUMBER(J${prevRowIdx})),ROUND(J${rIdx}-J${prevRowIdx},2),"")`,
          result: ""
        };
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

      const labelTotalSr = sRow.getCell(2);
      labelTotalSr.value = "本日小計";
      labelTotalSr.font = { name: "微軟正黑體", size: 10, bold: true };
      labelTotalSr.alignment = { vertical: "middle", horizontal: "right" };

      const sumSrCell = sRow.getCell(3);
      sumSrCell.value = {
        formula: `SUM(C${firstDataRow}:C${lastDataRow})`,
        result: (day.rows || []).reduce(
          (acc, r) =>
            acc + (r.type === "trail" ? Number(r.sunriverTime) || 0 : 0),
          0
        )
      };
      sumSrCell.font = { name: "微軟正黑體", size: 10, bold: true };
      sumSrCell.alignment = { vertical: "middle", horizontal: "right" };

      const sumRatioCell = sRow.getCell(4);
      sumRatioCell.value = {
        formula: `SUM(D${firstDataRow}:D${lastDataRow})`,
        result: (day.rows || []).reduce((acc, r) => {
          if (r.type === "trail" && Number(r.sunriverTime) > 0) {
            const target = ratioCellMap[r.ratioId] || fallbackRatioEntry;
            return acc + Math.round(Number(r.sunriverTime) * target.value);
          }
          return acc + (Number(r.customMinutes) || 0);
        }, 0)
      };
      sumRatioCell.font = { name: "微軟正黑體", size: 10, bold: true };
      sumRatioCell.alignment = { vertical: "middle", horizontal: "right" };

      const avgRatioLabel = sRow.getCell(6);
      avgRatioLabel.value = "總上河倍率";
      avgRatioLabel.font = { name: "微軟正黑體", size: 10, bold: true };
      avgRatioLabel.alignment = { vertical: "middle", horizontal: "right" };

      const avgRatioVal = sRow.getCell(7);
      avgRatioVal.font = { name: "微軟正黑體", size: 10, bold: true };
      avgRatioVal.alignment = { vertical: "middle", horizontal: "right" };

      if (trailFormulaPairs.length > 0) {
        const uniqueFCells = [
          ...new Set(
            trailFormulaPairs.flatMap((p) => [`F${p.prev}`, `F${p.row}`])
          )
        ];
        const checkExpr = uniqueFCells.map((ref) => `ISNUMBER(${ref})`).join(",");
        const diffSumExpr = trailFormulaPairs
          .map((p) => `(F${p.row}-F${p.prev})`)
          .join("+");
        avgRatioVal.value = {
          formula: `IF(AND(${checkExpr}),ROUND((${diffSumExpr})*1440/SUM(C${firstDataRow}:C${lastDataRow}),3),"")`,
          result: ""
        };
      }

      const gainSummaryLabel = sRow.getCell(8);
      gainSummaryLabel.value = "總爬升/總下降";
      gainSummaryLabel.font = { name: "微軟正黑體", size: 10, bold: true };
      gainSummaryLabel.alignment = { vertical: "middle", horizontal: "right" };

      const gainSummaryVal = sRow.getCell(9);
      gainSummaryVal.value = {
        formula: `IF(COUNT(I${firstDataRow}:I${lastDataRow})=0,"",SUMIF(I${firstDataRow}:I${lastDataRow},">0")&"/"&ABS(SUMIF(I${firstDataRow}:I${lastDataRow},"<0")))`,
        result: ""
      };
      gainSummaryVal.font = { name: "微軟正黑體", size: 10, bold: true };
      gainSummaryVal.alignment = { vertical: "middle", horizontal: "right" };

      const distSummaryLabel = sRow.getCell(10);
      distSummaryLabel.value = "總距離";
      distSummaryLabel.font = { name: "微軟正黑體", size: 10, bold: true };
      distSummaryLabel.alignment = { vertical: "middle", horizontal: "right" };

      const distSummaryVal = sRow.getCell(11);
      distSummaryVal.value = {
        formula: `IF(COUNT(K${firstDataRow}:K${lastDataRow})=0,"",ROUND(SUM(K${firstDataRow}:K${lastDataRow}),2))`,
        result: ""
      };
      distSummaryVal.font = { name: "微軟正黑體", size: 10, bold: true };
      distSummaryVal.alignment = { vertical: "middle", horizontal: "right" };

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

  // 產出二進位 .xlsx 並觸發瀏覽器下載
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