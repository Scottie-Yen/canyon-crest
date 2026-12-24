// 純前端、無第三方依賴且嚴格防 XSS 的 Markdown 轉 HTML 與自動章節目錄（TOC）工具

function escapeHtml(raw) {
  return String(raw ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function isSafeImageUrl(url) {
  const s = String(url || "").trim();
  if (!s) return false;
  if (s.startsWith("/api/notes/media/notes/images/") && !s.includes("..")) {
    return true;
  }
  return /^https?:\/\/[^\s"'<>]+$/i.test(s);
}

function isSafeLinkUrl(url) {
  const s = String(url || "").trim();
  return /^https?:\/\/[^\s"'<>]+$/i.test(s);
}

function parseImageMeta(rawAlt) {
  const parts = String(rawAlt ?? "").split("|");
  const altText = (parts[0] || "").trim();
  let widthCss = "";
  let sizeToken = "";
  let align = "left"; // "left" | "center" | "right"

  for (let i = 1; i < parts.length; i += 1) {
    const tok = parts[i].trim().toLowerCase();
    if (!tok) continue;
    if (tok === "left" || tok === "center" || tok === "right") {
      align = tok;
      continue;
    }
    const sizeMatch = tok.match(/^(\d{2,4})(px|%)?$/i);
    if (sizeMatch) {
      const num = Number(sizeMatch[1]);
      const unit = (sizeMatch[2] || "px").toLowerCase();
      if (unit === "%") {
        const pct = Math.max(10, Math.min(100, num));
        widthCss = `${pct}%`;
        sizeToken = `${pct}%`;
      } else {
        const px = Math.max(60, Math.min(1200, num));
        widthCss = `${px}px`;
        sizeToken = `${px}`;
      }
    }
  }

  return { altText, widthCss, sizeToken, align };
}

function buildEditableImageHtml(
  imgIdx,
  safeSrc,
  safeAlt,
  sizeStyle,
  editableImages,
  align = "left",
  showAlignControls = true
) {
  const imgTag = `<img src="${safeSrc}" alt="${safeAlt}" class="md-img" loading="lazy" data-lightbox-src="${safeSrc}"${sizeStyle} />`;
  if (!editableImages) return imgTag;
  const alignBar = showAlignControls
    ? `<span class="md-img-align-bar"><button type="button" class="md-img-align-btn${align === "left" ? " active" : ""}" data-img-index="${imgIdx}" data-align-val="left" title="靠左對齊">左</button><button type="button" class="md-img-align-btn${align === "center" ? " active" : ""}" data-img-index="${imgIdx}" data-align-val="center" title="置中對齊">中</button><button type="button" class="md-img-align-btn${align === "right" ? " active" : ""}" data-img-index="${imgIdx}" data-align-val="right" title="靠右對齊">右</button></span>`
    : "";
  const handleCls =
    align === "right"
      ? "md-img-resize-handle handle-left"
      : "md-img-resize-handle";
  return `<span class="md-img-stage align-${align}" data-img-index="${imgIdx}" data-align="${align}">${alignBar}${imgTag}<span class="${handleCls}" data-resize-handle="1" data-img-index="${imgIdx}" title="拖曳調整圖片大小（雙擊還原原尺寸）"></span><span class="md-img-size-badge" aria-hidden="true"></span></span>`;
}

function renderInline(rawText, ctx = null) {
  const placeholders = [];
  const hold = (html) => {
    const idx = placeholders.length;
    placeholders.push(html);
    return `\u0000PH${idx}\u0000`;
  };

  let s = String(rawText ?? "");

  // 1. 先抽出 inline code，避免內部符號被當成粗體或連結
  s = s.replace(/`([^`\n]+)`/g, (_, code) =>
    hold(`<code class="md-inline-code">${escapeHtml(code)}</code>`)
  );

  // 2. 圖片 ![alt](url)（支援 ![說明|240|center](url) 調整大小與位置）
  s = s.replace(/!\[([^\]]*)\]\(([^)\s]+)\)/g, (match, rawAlt, url) => {
    const cleanUrl = url.trim();
    if (!isSafeImageUrl(cleanUrl)) {
      return match;
    }
    const imgIdx = ctx ? ctx.imgIndex++ : 0;
    const { altText, widthCss, align } = parseImageMeta(rawAlt);
    const safeAlt = escapeHtml(altText || "筆記圖片");
    const safeSrc = escapeHtml(cleanUrl);
    const sizeStyle = widthCss
      ? ` style="width: ${widthCss}; max-width: 100%; max-height: none;"`
      : "";
    const inner = buildEditableImageHtml(
      imgIdx,
      safeSrc,
      safeAlt,
      sizeStyle,
      Boolean(ctx?.editableImages),
      align,
      false
    );
    return hold(`<span class="md-img-wrap">${inner}</span>`);
  });

  // 3. Markdown 超連結 [label](url)
  s = s.replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (match, label, url) => {
    const cleanUrl = url.trim();
    if (!isSafeLinkUrl(cleanUrl)) {
      return match;
    }
    return hold(
      `<a href="${escapeHtml(cleanUrl)}" target="_blank" rel="noopener noreferrer" class="md-link">${escapeHtml(label)}</a>`
    );
  });

  // 4. HTML 跳脫其餘純文字
  s = escapeHtml(s);

  // 5. 裸網址自動轉超連結（例如 Google Photos、YouTube 連結）
  s = s.replace(
    /(https?:\/\/[^\s<>"')]+)/gi,
    (url) =>
      `<a href="${url}" target="_blank" rel="noopener noreferrer" class="md-link">${url}</a>`
  );

  // 6. 粗體、刪除線、斜體
  s = s.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
  s = s.replace(/~~([^~]+)~~/g, "<del>$1</del>");
  s = s.replace(/(^|[^\w*])\*([^*\n]+)\*(?!\*)/g, "$1<em>$2</em>");

  // 7. 還原 placeholder
  s = s.replace(/\u0000PH(\d+)\u0000/g, (_, idx) => placeholders[Number(idx)] || "");
  return s;
}

function stripInlineSyntax(rawText) {
  return String(rawText ?? "")
    .replace(/!\[([^\]]*)\]\([^)]+\)/g, "$1")
    .replace(/\[([^\]]+)\]\([^)]+\)/g, "$1")
    .replace(/`([^`]+)`/g, "$1")
    .replace(/\*\*([^*]+)\*\*/g, "$1")
    .replace(/~~([^~]+)~~/g, "$1")
    .replace(/\*([^*]+)\*/g, "$1")
    .replace(/^#+\s*/, "")
    .trim();
}

function isTableSeparatorLine(line) {
  const trimmed = line.trim();
  if (!trimmed.includes("|")) return false;
  const cleaned = trimmed.replace(/^\|/, "").replace(/\|$/, "");
  const cells = cleaned.split("|").map((c) => c.trim());
  return cells.length >= 1 && cells.every((c) => /^:?-{3,}:?$/.test(c));
}

function splitTableCells(line) {
  const trimmed = line.trim().replace(/^\|/, "").replace(/\|$/, "");
  return trimmed.split("|").map((c) => c.trim());
}

function getIndentDepth(leadingWhitespace) {
  const spaces = String(leadingWhitespace || "")
    .replace(/\t/g, "  ")
    .replace(/\u3000/g, "  ").length;
  return Math.min(10, Math.floor(spaces / 2));
}

function buildIndentStyleAttr(depth) {
  const safeDepth = Math.max(0, Math.min(10, Number(depth) || 0));
  return safeDepth > 0 ? ` style="padding-left: ${safeDepth * 24}px;"` : "";
}

const UL_DEPTH_GLYPHS = ["●", "○", "▪", "▫", "▸", "–"];

/**
 * 辨識各種清單類型：
 * - 待辦核取：- [ ] / - [x]
 * - 項目符號：- （依縮排層級自動變換 ● ○ ▪ ▫）、*（○）、+（▪）
 * - 編號清單：1. / a. / A. / (1) / （1） / 一、 / i. / ii. / I.
 */
function parseListLine(line) {
  // 1. 待辦核取清單
  const checkMatch = line.match(/^(\s*)[-*+]\s+\[([ xX])\]\s+(.*)$/);
  if (checkMatch) {
    return {
      depth: getIndentDepth(checkMatch[1]),
      kind: "check",
      checked: checkMatch[2].toLowerCase() === "x",
      marker: checkMatch[2].toLowerCase() === "x" ? "☑" : "☐",
      text: checkMatch[3]
    };
  }

  // 2. 項目符號（- / * / +）
  const ulMatch = line.match(/^(\s*)([-*+])\s+(.*)$/);
  if (ulMatch) {
    const depth = getIndentDepth(ulMatch[1]);
    const sym = ulMatch[2];
    let glyph = UL_DEPTH_GLYPHS[depth] || "●";
    if (sym === "*") glyph = "○";
    else if (sym === "+") glyph = "▪";
    return {
      depth,
      kind: "ul",
      checked: false,
      marker: glyph,
      text: ulMatch[3]
    };
  }

  // 3. 編號清單：阿拉伯數字 / 括號數字 / 中文數字 / 羅馬數字 / 英文字母
  const olMatch = line.match(
    /^(\s*)(\d+\.|\(\d+\)|（\d+）|[一二三四五六七八九十百]+、|(?:x{0,2}(?:ix|iv|v?i{1,3}|v))\.|(?:X{0,2}(?:IX|IV|V?I{1,3}|V))\.|[a-zA-Z]\.)(?:\s+|$)(.*)$/
  );
  if (olMatch) {
    const marker = olMatch[2];
    const body = olMatch[3] || "";
    // 單純中文數字「一、」後方即使沒打空白也可辨識，這裡確保至少有內容或空白
    if (body || /\s/.test(line.slice(olMatch[1].length + marker.length))) {
      return {
        depth: getIndentDepth(olMatch[1]),
        kind: "ol",
        checked: false,
        marker,
        text: body
      };
    }
  }

  // 3b. 中文數字無空白（如「一、裝備認證」）
  const zhOlMatch = line.match(/^(\s*)([一二三四五六七八九十百]+、)(.+)$/);
  if (zhOlMatch) {
    return {
      depth: getIndentDepth(zhOlMatch[1]),
      kind: "ol",
      checked: false,
      marker: zhOlMatch[2],
      text: zhOlMatch[3].trim()
    };
  }

  return null;
}

/**
 * 將 Markdown 轉成安全 HTML，同時回傳自動章節目錄（headings）與純文字摘要
 */
export function renderSafeMarkdown(markdownText, options = {}) {
  const src = String(markdownText ?? "").replace(/\r\n/g, "\n").replace(/\r/g, "\n");
  const lines = src.split("\n");
  const headings = [];
  const blocks = [];
  const ctx = {
    imgIndex: 0,
    editableImages: Boolean(options?.editableImages)
  };

  let i = 0;
  let headingCounter = 0;

  while (i < lines.length) {
    const line = lines[i];
    const trimmed = line.trim();

    // 空行略過
    if (!trimmed) {
      i += 1;
      continue;
    }

    // 1. 圍欄程式碼區塊 ```
    if (trimmed.startsWith("```")) {
      const lang = trimmed.slice(3).trim();
      const codeLines = [];
      i += 1;
      while (i < lines.length && !lines[i].trim().startsWith("```")) {
        codeLines.push(lines[i]);
        i += 1;
      }
      if (i < lines.length) i += 1;
      const langAttr = lang ? ` data-lang="${escapeHtml(lang)}"` : "";
      blocks.push(
        `<pre class="md-pre"${langAttr}><code>${escapeHtml(codeLines.join("\n"))}</code></pre>`
      );
      continue;
    }

    // 2. 分隔線 --- / ***
    if (/^(-{3,}|\*{3,}|_{3,})$/.test(trimmed)) {
      blocks.push(`<hr class="md-hr" />`);
      i += 1;
      continue;
    }

    // 3. 標題 # ~ ####
    const headingMatch = trimmed.match(/^(#{1,4})\s+(.+)$/);
    if (headingMatch) {
      const level = headingMatch[1].length;
      const rawTitle = headingMatch[2].replace(/\s+#+\s*$/, "").trim();
      const plainTitle = stripInlineSyntax(rawTitle);
      const id = `note-h-${headingCounter}`;
      headingCounter += 1;
      headings.push({ id, level, text: plainTitle });
      blocks.push(
        `<h${level} id="${id}" class="md-h md-h${level}">${renderInline(rawTitle, ctx)}</h${level}>`
      );
      i += 1;
      continue;
    }

    // 4. 獨立圖片行（支援單張或多張相鄰連續圖片自動並排，寬度夠就同行、超出自動換行；空行則強制分行）
    const parseImageOnlyLine = (rawLine) => {
      const t = rawLine.trim();
      if (!t || !t.startsWith("![")) return null;
      const re = /!\[([^\]]*)\]\(([^)\s]+)\)/g;
      const found = [];
      let lastEnd = 0;
      let m;
      while ((m = re.exec(t)) !== null) {
        if (t.slice(lastEnd, m.index).trim() !== "") return null;
        if (!isSafeImageUrl(m[2])) return null;
        found.push({ metaRaw: m[1], url: m[2].trim() });
        lastEnd = re.lastIndex;
      }
      if (found.length === 0 || t.slice(lastEnd).trim() !== "") return null;
      return {
        indent: getIndentDepth((rawLine.match(/^(\s*)/) || ["", ""])[1]),
        items: found
      };
    };

    const firstImgLine = parseImageOnlyLine(line);
    if (firstImgLine) {
      const groupIndent = firstImgLine.indent;
      const groupedItems = [...firstImgLine.items];
      i += 1;
      while (i < lines.length) {
        const nextParsed = parseImageOnlyLine(lines[i]);
        if (!nextParsed || nextParsed.indent !== groupIndent) break;
        groupedItems.push(...nextParsed.items);
        i += 1;
      }

      const indentStyleAttr = buildIndentStyleAttr(groupIndent);
      const renderedFigures = groupedItems.map(({ metaRaw, url }) => {
        const imgIdx = ctx.imgIndex++;
        const { altText, widthCss, align } = parseImageMeta(metaRaw);
        const isGenericAlt = !altText || /^(image|筆記圖片|screenshot)$/i.test(altText);
        const alt = escapeHtml(altText || "筆記圖片");
        const srcUrl = escapeHtml(url);
        const sizeStyle = widthCss
          ? ` style="width: ${widthCss}; max-width: 100%; max-height: none;"`
          : "";
        const caption = !isGenericAlt
          ? `<figcaption class="md-figcaption">${alt}</figcaption>`
          : "";
        const inner = buildEditableImageHtml(
          imgIdx,
          srcUrl,
          alt,
          sizeStyle,
          ctx.editableImages,
          align,
          true
        );
        return {
          align,
          html: `<figure class="md-figure md-fig-${align}"${groupedItems.length === 1 ? indentStyleAttr : ""}>${inner}${caption}</figure>`
        };
      });

      if (renderedFigures.length === 1) {
        blocks.push(renderedFigures[0].html);
      } else {
        const allCenter = renderedFigures.every((f) => f.align === "center");
        const allRight = renderedFigures.every((f) => f.align === "right");
        const rowAlignCls = allCenter
          ? " md-fig-row-center"
          : allRight
            ? " md-fig-row-right"
            : "";
        blocks.push(
          `<div class="md-figure-row${rowAlignCls}"${indentStyleAttr}>${renderedFigures
            .map((f) => f.html)
            .join("")}</div>`
        );
      }
      continue;
    }

    // 5. 引言／重點區塊 >（支援 6 種顏色標記 [!BLUE]/[!RED]/[!YELLOW]/[!GREEN]/[!PURPLE]/[!GRAY]）
    if (trimmed.startsWith(">")) {
      const quoteLines = [];
      while (i < lines.length && lines[i].trim().startsWith(">")) {
        quoteLines.push(lines[i].trim().replace(/^>\s?/, ""));
        i += 1;
      }
      let tone = "blue";
      const QUOTE_TONE_ALIASES = {
        BLUE: "blue",
        INFO: "blue",
        NOTE: "blue",
        RED: "red",
        DANGER: "red",
        CAUTION: "red",
        YELLOW: "yellow",
        WARN: "yellow",
        WARNING: "yellow",
        GREEN: "green",
        TIP: "green",
        SUCCESS: "green",
        PURPLE: "purple",
        IMPORTANT: "purple",
        GRAY: "gray",
        GREY: "gray",
        QUOTE: "gray"
      };
      if (quoteLines.length > 0) {
        const tagMatch = quoteLines[0].match(/^\[!([A-Za-z]+)\]\s*(.*)$/);
        if (tagMatch) {
          const mapped = QUOTE_TONE_ALIASES[tagMatch[1].toUpperCase()];
          if (mapped) {
            tone = mapped;
            if (tagMatch[2]) {
              quoteLines[0] = tagMatch[2];
            } else {
              quoteLines.shift();
            }
          }
        }
      }
      // 若重點區塊內有超連結因換行被拆在相鄰兩行 `> ` 之間，先合併成同一行讓超連結正常生效
      const mergedQuoteLines = [];
      for (const rawQl of quoteLines) {
        if (
          mergedQuoteLines.length > 0 &&
          /\[[^\]]+\]\(https?:\/\/[^\s)]*$/i.test(mergedQuoteLines[mergedQuoteLines.length - 1].trimEnd())
        ) {
          mergedQuoteLines[mergedQuoteLines.length - 1] =
            mergedQuoteLines[mergedQuoteLines.length - 1].trimEnd() + rawQl.trim();
        } else {
          mergedQuoteLines.push(rawQl);
        }
      }

      // 支援重點區塊內包含多層編號清單、項目符號、核取方塊與一般縮排文字
      const quoteInnerBlocks = [];
      let qi = 0;
      while (qi < mergedQuoteLines.length) {
        const ql = mergedQuoteLines[qi];
        if (!ql.trim()) {
          qi += 1;
          continue;
        }
        if (parseListLine(ql)) {
          const qItems = [];
          while (qi < mergedQuoteLines.length) {
            const parsed = parseListLine(mergedQuoteLines[qi]);
            if (!parsed) break;
            qItems.push(parsed);
            qi += 1;
          }
          const qListHtml = qItems
            .map((it) => {
              const doneCls = it.kind === "check" && it.checked ? " is-done" : "";
              const cls = `md-list-row depth-${Math.min(5, it.depth)} is-${it.kind}${doneCls}`;
              const styleAttr = buildIndentStyleAttr(it.depth);
              let markerHtml = "";
              if (it.kind === "check") {
                markerHtml = `<span class="md-li-check${it.checked ? " checked" : ""}">${it.marker}</span>`;
              } else if (it.kind === "ol") {
                markerHtml = `<span class="md-li-num">${escapeHtml(it.marker)}</span>`;
              } else {
                markerHtml = `<span class="md-li-dot">${it.marker}</span>`;
              }
              return `<div class="${cls}"${styleAttr}>${markerHtml}<span class="md-li-body">${renderInline(it.text, ctx)}</span></div>`;
            })
            .join("");
          quoteInnerBlocks.push(`<div class="md-list md-quote-list">${qListHtml}</div>`);
          continue;
        }
        const qTextLines = [];
        while (qi < mergedQuoteLines.length && mergedQuoteLines[qi].trim() && !parseListLine(mergedQuoteLines[qi])) {
          const qIndent = getIndentDepth((mergedQuoteLines[qi].match(/^(\s*)/) || ["", ""])[1]);
          const qStyle = buildIndentStyleAttr(qIndent);
          qTextLines.push(
            qStyle
              ? `<div${qStyle}>${renderInline(mergedQuoteLines[qi].trim(), ctx)}</div>`
              : `<div>${renderInline(mergedQuoteLines[qi].trim(), ctx)}</div>`
          );
          qi += 1;
        }
        if (qTextLines.length > 0) {
          quoteInnerBlocks.push(`<div class="md-quote-text">${qTextLines.join("")}</div>`);
        }
      }
      blocks.push(
        `<blockquote class="md-quote md-quote-${tone}">${quoteInnerBlocks.join("")}</blockquote>`
      );
      continue;
    }

    // 6. 表格（需有標題列＋分隔列）
    if (
      trimmed.includes("|") &&
      i + 1 < lines.length &&
      isTableSeparatorLine(lines[i + 1])
    ) {
      const headers = splitTableCells(lines[i]);
      i += 2;
      const bodyRows = [];
      while (i < lines.length && lines[i].trim() && lines[i].includes("|")) {
        bodyRows.push(splitTableCells(lines[i]));
        i += 1;
      }
      const theadHtml = `<thead><tr>${headers
        .map((h) => `<th>${renderInline(h, ctx)}</th>`)
        .join("")}</tr></thead>`;
      const tbodyHtml = `<tbody>${bodyRows
        .map(
          (row) =>
            `<tr>${headers
              .map((_, idx) => `<td>${renderInline(row[idx] || "", ctx)}</td>`)
              .join("")}</tr>`
        )
        .join("")}</tbody>`;
      blocks.push(
        `<div class="md-table-wrap"><table class="md-table">${theadHtml}${tbodyHtml}</table></div>`
      );
      continue;
    }

    // 7. 項目符號／待辦核取／多類型編號清單（支援 6 層縮排）
    const firstList = parseListLine(line);
    if (firstList) {
      const items = [];
      while (i < lines.length) {
        const parsed = parseListLine(lines[i]);
        if (!parsed) break;
        items.push(parsed);
        i += 1;
      }
      const listHtml = items
        .map((it) => {
          const doneCls = it.kind === "check" && it.checked ? " is-done" : "";
          const cls = `md-list-row depth-${Math.min(5, it.depth)} is-${it.kind}${doneCls}`;
          const styleAttr = buildIndentStyleAttr(it.depth);
          let markerHtml = "";
          if (it.kind === "check") {
            markerHtml = `<span class="md-li-check${it.checked ? " checked" : ""}">${it.marker}</span>`;
          } else if (it.kind === "ol") {
            markerHtml = `<span class="md-li-num">${escapeHtml(it.marker)}</span>`;
          } else {
            markerHtml = `<span class="md-li-dot">${it.marker}</span>`;
          }
          return `<div class="${cls}"${styleAttr}>${markerHtml}<span class="md-li-body">${renderInline(it.text, ctx)}</span></div>`;
        })
        .join("");
      blocks.push(`<div class="md-list">${listHtml}</div>`);
      continue;
    }

    // 8. 一般文字段落（保留縮排層級，相鄰同縮排連續行合併）
    const baseIndent = getIndentDepth((line.match(/^(\s*)/) || ["", ""])[1]);
    const paraLines = [];
    while (i < lines.length) {
      const cur = lines[i];
      const curTrim = cur.trim();
      if (!curTrim) break;
      const curIndent = getIndentDepth((cur.match(/^(\s*)/) || ["", ""])[1]);
      if (paraLines.length > 0 && curIndent !== baseIndent) break;
      if (
        curTrim.startsWith("```") ||
        curTrim.startsWith(">") ||
        /^#{1,4}\s+/.test(curTrim) ||
        /^(-{3,}|\*{3,}|_{3,})$/.test(curTrim) ||
        /^!\[([^\]]*)\]\(([^)\s]+)\)(?:\s+!\[([^\]]*)\]\(([^)\s]+)\))*$/.test(curTrim) ||
        parseListLine(cur) !== null ||
        (curTrim.includes("|") && i + 1 < lines.length && isTableSeparatorLine(lines[i + 1]))
      ) {
        break;
      }
      paraLines.push(curTrim);
      i += 1;
    }
    if (paraLines.length > 0) {
      const indentCls = baseIndent > 0 ? ` md-indent-${Math.min(5, baseIndent)}` : "";
      const styleAttr = buildIndentStyleAttr(baseIndent);
      blocks.push(
        `<p class="md-p${indentCls}"${styleAttr}>${paraLines.map((l) => renderInline(l, ctx)).join("<br />")}</p>`
      );
    } else {
      i += 1;
    }
  }

  // 純文字摘要（供列表預覽用）
  const plainText = lines
    .map((l) => stripInlineSyntax(l))
    .filter((l) => l && !l.startsWith("```"))
    .join(" ")
    .replace(/\s+/g, " ")
    .trim();

  return {
    html: blocks.join("\n"),
    headings,
    plainTextPreview: plainText.slice(0, 180)
  };
}

/**
 * 擷取 Markdown 內所有本站 R2 筆記圖片 key
 */
export function extractNoteImageKeys(markdownText) {
  const keys = [];
  const regex = /\/api\/notes\/media\/(notes\/images\/[a-zA-Z0-9_./-]+)/g;
  const text = String(markdownText ?? "");
  let m;
  while ((m = regex.exec(text)) !== null) {
    const k = m[1];
    if (k && !k.includes("..") && !keys.includes(k)) {
      keys.push(k);
    }
  }
  return keys;
}
