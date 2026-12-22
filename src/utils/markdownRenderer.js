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

function renderInline(rawText) {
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

  // 2. 圖片 ![alt](url)
  s = s.replace(/!\[([^\]]*)\]\(([^)\s]+)\)/g, (match, alt, url) => {
    const cleanUrl = url.trim();
    if (!isSafeImageUrl(cleanUrl)) {
      return escapeHtml(match);
    }
    const safeAlt = escapeHtml(alt.trim() || "筆記圖片");
    const safeSrc = escapeHtml(cleanUrl);
    return hold(
      `<span class="md-img-wrap"><img src="${safeSrc}" alt="${safeAlt}" class="md-img" loading="lazy" data-lightbox-src="${safeSrc}" /></span>`
    );
  });

  // 3. Markdown 超連結 [label](url)
  s = s.replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (match, label, url) => {
    const cleanUrl = url.trim();
    if (!isSafeLinkUrl(cleanUrl)) {
      return escapeHtml(match);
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

/**
 * 將 Markdown 轉成安全 HTML，同時回傳自動章節目錄（headings）與純文字摘要
 */
export function renderSafeMarkdown(markdownText) {
  const src = String(markdownText ?? "").replace(/\r\n/g, "\n").replace(/\r/g, "\n");
  const lines = src.split("\n");
  const headings = [];
  const blocks = [];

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
        `<h${level} id="${id}" class="md-h md-h${level}">${renderInline(rawTitle)}</h${level}>`
      );
      i += 1;
      continue;
    }

    // 4. 單行獨立圖片段落（放大置中呈現更美觀）
    const soloImgMatch = trimmed.match(/^!\[([^\]]*)\]\(([^)\s]+)\)$/);
    if (soloImgMatch && isSafeImageUrl(soloImgMatch[2])) {
      const alt = escapeHtml(soloImgMatch[1].trim() || "筆記圖片");
      const srcUrl = escapeHtml(soloImgMatch[2].trim());
      const caption = soloImgMatch[1].trim()
        ? `<figcaption class="md-figcaption">${alt}</figcaption>`
        : "";
      blocks.push(
        `<figure class="md-figure"><img src="${srcUrl}" alt="${alt}" class="md-img" loading="lazy" data-lightbox-src="${srcUrl}" />${caption}</figure>`
      );
      i += 1;
      continue;
    }

    // 5. 引言區塊 >
    if (trimmed.startsWith(">")) {
      const quoteLines = [];
      while (i < lines.length && lines[i].trim().startsWith(">")) {
        quoteLines.push(lines[i].trim().replace(/^>\s?/, ""));
        i += 1;
      }
      blocks.push(
        `<blockquote class="md-quote">${quoteLines.map((q) => renderInline(q)).join("<br />")}</blockquote>`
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
        .map((h) => `<th>${renderInline(h)}</th>`)
        .join("")}</tr></thead>`;
      const tbodyHtml = `<tbody>${bodyRows
        .map(
          (row) =>
            `<tr>${headers
              .map((_, idx) => `<td>${renderInline(row[idx] || "")}</td>`)
              .join("")}</tr>`
        )
        .join("")}</tbody>`;
      blocks.push(
        `<div class="md-table-wrap"><table class="md-table">${theadHtml}${tbodyHtml}</table></div>`
      );
      continue;
    }

    // 7. 項目符號／編號清單（支援多層縮排）
    const listMatch = line.match(/^(\s*)([-*+]|\d+\.)\s+(.*)$/);
    if (listMatch) {
      const items = [];
      while (i < lines.length) {
        const cur = lines[i];
        const m = cur.match(/^(\s*)([-*+]|\d+\.)\s+(.*)$/);
        if (!m) break;
        const indentSpaces = m[1].replace(/\t/g, "  ").length;
        const depth = Math.min(3, Math.floor(indentSpaces / 2));
        const ordered = /^\d+\.$/.test(m[2]);
        items.push({
          depth,
          ordered,
          marker: m[2],
          html: renderInline(m[3])
        });
        i += 1;
      }
      const listHtml = items
        .map((it) => {
          const cls = `md-list-row depth-${it.depth} ${it.ordered ? "is-ol" : "is-ul"}`;
          const bullet = it.ordered ? `<span class="md-li-num">${escapeHtml(it.marker)}</span>` : `<span class="md-li-dot">•</span>`;
          return `<div class="${cls}">${bullet}<span class="md-li-body">${it.html}</span></div>`;
        })
        .join("");
      blocks.push(`<div class="md-list">${listHtml}</div>`);
      continue;
    }

    // 8. 一般文字段落（合併連續非特殊行）
    const paraLines = [];
    while (i < lines.length) {
      const cur = lines[i];
      const curTrim = cur.trim();
      if (!curTrim) break;
      if (
        curTrim.startsWith("```") ||
        curTrim.startsWith(">") ||
        /^#{1,4}\s+/.test(curTrim) ||
        /^(-{3,}|\*{3,}|_{3,})$/.test(curTrim) ||
        /^!\[([^\]]*)\]\(([^)\s]+)\)$/.test(curTrim) ||
        /^(\s*)([-*+]|\d+\.)\s+/.test(cur) ||
        (curTrim.includes("|") && i + 1 < lines.length && isTableSeparatorLine(lines[i + 1]))
      ) {
        break;
      }
      paraLines.push(curTrim);
      i += 1;
    }
    if (paraLines.length > 0) {
      blocks.push(
        `<p class="md-p">${paraLines.map((l) => renderInline(l)).join("<br />")}</p>`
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
