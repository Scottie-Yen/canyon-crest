<template>
  <section ref="canvasCardRef" class="topo-canvas-card">
    <div class="topo-canvas-header">
      <div>
        <h2 class="canvas-title">TOPO 圖紙預覽（共 {{ pages.length }} 張）</h2>
        <p class="canvas-subtitle">
          依畫面寬度自動調整版面並銜接換頁，匯出時固定輸出高解析列印用 PNG
        </p>
      </div>

      <button type="button" class="btn-export-png" @click="exportAllPagesAsPng">
        {{ pages.length > 1 ? `匯出全部圖紙 PNG（${pages.length} 張）` : '匯出高解析 PNG' }}
      </button>
    </div>

    <!-- 若所有節點皆被暫時隱藏，顯示空白提示 -->
    <div v-if="visibleItemsCount === 0" class="empty-canvas-hint">
      目前所有路段與瀑布皆已隱藏，請在上方重新開啟顯示或新增節點。
    </div>

    <!-- 依分頁結果由上往下顯示每一張獨立圖紙 -->
    <div v-else class="sheets-stack">
      <div v-for="(page, pIdx) in pages" :key="'sheet-' + pIdx" class="sheet-wrapper">
        <div v-if="pages.length > 1" class="sheet-toolbar">
          <span class="sheet-page-label"> 第 {{ pIdx + 1 }} / {{ pages.length }} 張 </span>
          <button type="button" class="btn-export-single" @click="exportSinglePageAsPng(pIdx)">
            單獨下載此頁 PNG
          </button>
        </div>

        <svg
          :ref="(el) => setSvgRef(el, pIdx)"
          xmlns="http://www.w3.org/2000/svg"
          :viewBox="`0 0 ${page.width} ${page.height}`"
          class="topo-svg-sheet"
        >
          <!-- 乾淨微暖白底色，接近手繪圖紙質感且利於列印 -->
          <rect x="0" y="0" :width="page.width" :height="page.height" fill="#fdfdf9" />

          <!-- 第 1 張圖紙：完整標頭與極簡圖例 -->
          <g v-if="pIdx === 0">
            <line
              x1="28"
              y1="96"
              :x2="page.width - 28"
              y2="96"
              stroke="#e2e8f0"
              stroke-width="1.2"
            />

            <text
              x="32"
              y="40"
              fill="#1e293b"
              font-size="20"
              font-weight="700"
              font-family="sans-serif"
            >
              {{ routeInfo.name || '未命名溪降路線' }}
              <tspan v-if="pages.length > 1" fill="#64748b" font-size="13" font-weight="600">
                （1 / {{ pages.length }}）
              </tspan>
            </text>

            <text
              v-if="routeInfo.note"
              x="32"
              y="62"
              fill="#64748b"
              font-size="12"
              font-family="sans-serif"
            >
              {{ routeInfo.note }}
            </text>

            <text
              x="32"
              y="84"
              fill="#0369a1"
              font-size="13"
              font-weight="700"
              font-family="sans-serif"
            >
              瀑布數：{{ stats.waterfallCount }} 座 ｜ 最長單段：{{ stats.maxDrop }} m ｜ 建議繩長
              (3×)：{{ stats.suggestedRope }} m
            </text>

            <!-- 右側極簡圖例（寬度足夠時顯示在右上角） -->
            <g v-if="page.width >= 820" :transform="`translate(${page.width - 302}, 24)`">
              <text
                x="0"
                y="12"
                fill="#64748b"
                font-size="11"
                font-weight="600"
                font-family="sans-serif"
              >
                ※ 左／右岸皆以「面朝下游」為準
              </text>

              <!-- 人工雙點（兩個獨立螺栓圓環） -->
              <g transform="translate(8, 34)">
                <circle
                  cx="-4.8"
                  cy="0"
                  r="3"
                  fill="#ffffff"
                  stroke="#0284c7"
                  stroke-width="1.7"
                />
                <circle cx="-4.8" cy="0" r="1" fill="#0284c7" />
                <circle
                  cx="4.8"
                  cy="0"
                  r="3"
                  fill="#ffffff"
                  stroke="#0284c7"
                  stroke-width="1.7"
                />
                <circle cx="4.8" cy="0" r="1" fill="#0284c7" />
              </g>
              <text x="22" y="38" fill="#334155" font-size="11" font-family="sans-serif">人工</text>

              <!-- 天然固定點（小樹） -->
              <g transform="translate(62, 41)">
                <rect x="-1.5" y="-8" width="3" height="8" fill="#78350f" />
                <circle cx="0" cy="-12" r="5.5" fill="#65a30d" />
              </g>
              <text x="74" y="38" fill="#334155" font-size="11" font-family="sans-serif">天然</text>

              <!-- 垂降 -->
              <line
                x1="112"
                y1="34"
                x2="134"
                y2="34"
                stroke="#ea580c"
                stroke-width="2"
                stroke-dasharray="4 3"
              />
              <text x="140" y="38" fill="#334155" font-size="11" font-family="sans-serif">
                垂降
              </text>

              <!-- 危險 -->
              <rect x="176" y="26" width="44" height="16" rx="4" fill="#fee2e2" />
              <text
                x="198"
                y="38"
                text-anchor="middle"
                fill="#dc2626"
                font-size="10"
                font-weight="700"
                font-family="sans-serif"
              >
                ⚠ 危險
              </text>

              <!-- 撤退 -->
              <text
                x="230"
                y="38"
                fill="#15803d"
                font-size="11"
                font-weight="700"
                font-family="sans-serif"
              >
                ↗ 撤退
              </text>
            </g>
          </g>

          <!-- 第 2 張起：精簡續頁標題 -->
          <g v-else>
            <line
              x1="28"
              y1="52"
              :x2="page.width - 28"
              y2="52"
              stroke="#e2e8f0"
              stroke-width="1.2"
            />
            <text
              x="32"
              y="36"
              fill="#1e293b"
              font-size="15"
              font-weight="700"
              font-family="sans-serif"
            >
              {{ routeInfo.name || '未命名溪降路線' }}（續）
            </text>
            <text
              :x="page.width - 32"
              y="36"
              text-anchor="end"
              fill="#64748b"
              font-size="12.5"
              font-weight="600"
              font-family="sans-serif"
            >
              第 {{ pIdx + 1 }} / {{ pages.length }} 張
            </text>
          </g>

          <!-- 主繪圖內容層：含自動垂直平移，確保爬升路段不會超出頁首 -->
          <g :transform="`translate(0, ${page.contentOffsetY})`">
            <!-- 承上頁標記 -->
            <text
              v-if="page.hasPrev"
              :x="page.startX"
              :y="page.startY - 14"
              fill="#0284c7"
              font-size="11.5"
              font-weight="700"
              font-family="sans-serif"
            >
              ← 承上頁
            </text>

            <!-- 水潭藍色凹槽與水波紋（畫在主線下方，視覺柔和不刺眼） -->
            <g v-for="(pool, poolIdx) in page.pools" :key="'pool-' + pIdx + '-' + poolIdx">
              <path :d="pool.basinPath" :fill="pool.fill" :fill-opacity="pool.opacity" />
              <path
                :d="pool.wavePath"
                fill="none"
                stroke="#0284c7"
                stroke-width="1.4"
                stroke-linecap="round"
              />
            </g>

            <!-- 圓滑主地形曲線（仿手繪極簡風格，無笨重灰底） -->
            <path
              :d="page.profilePath"
              fill="none"
              stroke="#1e293b"
              stroke-width="3.8"
              stroke-linecap="round"
              stroke-linejoin="round"
            />

            <!-- 續下頁標記 -->
            <text
              v-if="page.hasNext"
              :x="page.nextLabelX"
              :y="page.nextLabelY"
              :text-anchor="page.nextLabelAnchor"
              fill="#0284c7"
              font-size="11.5"
              font-weight="700"
              font-family="sans-serif"
            >
              續下頁 →
            </text>

            <!-- 路段節點：爬升箭頭、圖片化路況圖示、撤退箭頭、水深、危險與備註 -->
            <g v-for="(seg, sIdx) in page.segmentItems" :key="'seg-' + pIdx + '-' + sIdx">
              <!-- 上切／爬升輔助綠色虛線與高度膠囊 -->
              <g v-if="seg.isAscent">
                <path
                  :d="seg.ascentArrowPath"
                  fill="none"
                  stroke="#16a34a"
                  stroke-width="1.9"
                  stroke-dasharray="5 3"
                  stroke-linecap="round"
                />
                <polygon
                  :points="`${seg.ascentArrowEndX + 2},${seg.ascentArrowEndY} ${
                    seg.ascentArrowEndX - 5
                  },${seg.ascentArrowEndY - 3.5} ${seg.ascentArrowEndX - 5},${
                    seg.ascentArrowEndY + 3.5
                  }`"
                  fill="#16a34a"
                />

                <g :transform="`translate(${seg.ascentBadgeX}, ${seg.ascentBadgeY})`">
                  <rect
                    :x="-seg.ascentBadgeWidth / 2"
                    y="-10"
                    :width="seg.ascentBadgeWidth"
                    height="18"
                    rx="9"
                    fill="#dcfce7"
                    stroke="#86efac"
                    stroke-width="1"
                  />
                  <text
                    x="0"
                    y="2.5"
                    text-anchor="middle"
                    fill="#15803d"
                    font-size="10.5"
                    font-weight="700"
                    font-family="sans-serif"
                  >
                    {{ seg.ascentBadgeText }}
                  </text>
                </g>
              </g>

              <!-- 路況圖片化向量圖示列（置於路段曲線上方的視覺焦點） -->
              <g
                v-for="(icon, iIdx) in seg.icons"
                :key="'icon-' + sIdx + '-' + iIdx"
                :transform="`translate(${icon.x}, ${icon.y})`"
              >
                <!-- 巨石區：三顆堆疊圓潤石塊 -->
                <g v-if="icon.kind === 'boulder'">
                  <path
                    d="M -12 4 Q -13 -5, -5 -6 Q 1 -6, 2 4 Z"
                    fill="#cbd5e1"
                    stroke="#475569"
                    stroke-width="1.4"
                  />
                  <path
                    d="M -2 4 Q 0 -9, 8 -8 Q 14 -7, 13 4 Z"
                    fill="#94a3b8"
                    stroke="#475569"
                    stroke-width="1.4"
                  />
                  <path
                    d="M -7 5 Q -4 -2, 3 -1 Q 8 0, 7 5 Z"
                    fill="#e2e8f0"
                    stroke="#475569"
                    stroke-width="1.3"
                  />
                </g>

                <!-- 跳水：弧線跳躍箭頭 ＋ 水花波紋 ＋ 選填高度 -->
                <g v-else-if="icon.kind === 'jump'">
                  <path
                    d="M -9 -8 Q -1 -16, 6 -2"
                    fill="none"
                    stroke="#0284c7"
                    stroke-width="1.8"
                    stroke-linecap="round"
                  />
                  <polygon points="7,0 2,-3 8,-5" fill="#0284c7" />
                  <path
                    d="M -6 3 Q 0 0, 6 3 T 12 3"
                    fill="none"
                    stroke="#0284c7"
                    stroke-width="1.4"
                    stroke-linecap="round"
                  />
                  <circle cx="2" cy="-1" r="1.2" fill="#38bdf8" />
                  <circle cx="10" cy="-1" r="1.2" fill="#38bdf8" />
                  <text
                    v-if="icon.badge"
                    x="0"
                    y="-17"
                    text-anchor="middle"
                    fill="#0369a1"
                    font-size="10"
                    font-weight="700"
                    font-family="sans-serif"
                  >
                    {{ icon.badge }}
                  </text>
                </g>

                <!-- 深潭游泳：水波 ＋ 泳者意象 -->
                <g v-else-if="icon.kind === 'swim'">
                  <circle cx="-4" cy="-6" r="2.6" fill="#0284c7" />
                  <path
                    d="M -1 -4 Q 4 -8, 9 -3"
                    fill="none"
                    stroke="#0284c7"
                    stroke-width="1.7"
                    stroke-linecap="round"
                  />
                  <path
                    d="M -11 1 Q -5 -2, 0 1 T 11 1"
                    fill="none"
                    stroke="#0284c7"
                    stroke-width="1.5"
                    stroke-linecap="round"
                  />
                  <path
                    d="M -9 5 Q -4 2, 0 5 T 9 5"
                    fill="none"
                    stroke="#38bdf8"
                    stroke-width="1.4"
                    stroke-linecap="round"
                  />
                </g>

                <!-- 平溪涉水：柔和藍色水波 -->
                <g v-else-if="icon.kind === 'water'">
                  <path
                    d="M -10 -1 Q -5 -4, 0 -1 T 10 -1"
                    fill="none"
                    stroke="#0ea5e9"
                    stroke-width="1.6"
                    stroke-linecap="round"
                  />
                  <path
                    d="M -8 4 Q -4 1, 0 4 T 8 4"
                    fill="none"
                    stroke="#38bdf8"
                    stroke-width="1.4"
                    stroke-linecap="round"
                  />
                </g>

                <!-- 滑瀑：斜坡水流下滑箭頭 -->
                <g v-else-if="icon.kind === 'slide'">
                  <path
                    d="M -9 -8 Q -1 -6, 8 3"
                    fill="none"
                    stroke="#0284c7"
                    stroke-width="2"
                    stroke-linecap="round"
                  />
                  <polygon points="10,5 4,4 8,-1" fill="#0284c7" />
                  <path
                    d="M -10 -3 Q -3 -1, 3 5"
                    fill="none"
                    stroke="#7dd3fc"
                    stroke-width="1.4"
                    stroke-linecap="round"
                  />
                </g>

                <!-- 徒手下攀：小階梯下切符號 -->
                <g v-else-if="icon.kind === 'downclimb'">
                  <path
                    d="M -10 -7 H -4 V -2 H 2 V 3 H 8"
                    fill="none"
                    stroke="#475569"
                    stroke-width="1.8"
                    stroke-linecap="round"
                    stroke-linejoin="round"
                  />
                  <path
                    d="M 4 -8 L 10 -2"
                    stroke="#ea580c"
                    stroke-width="1.5"
                    stroke-linecap="round"
                  />
                  <polygon points="11,-1 7,-1 10,-5" fill="#ea580c" />
                </g>

                <!-- 狹窄峽谷：兩側收窄岩壁 -->
                <g v-else-if="icon.kind === 'narrow'">
                  <path
                    d="M -9 -9 Q -2 -2, -6 5"
                    fill="none"
                    stroke="#334155"
                    stroke-width="2"
                    stroke-linecap="round"
                  />
                  <path
                    d="M 9 -9 Q 2 -2, 6 5"
                    fill="none"
                    stroke="#334155"
                    stroke-width="2"
                    stroke-linecap="round"
                  />
                  <path d="M -3 3 Q 0 1, 3 3" fill="none" stroke="#0284c7" stroke-width="1.4" />
                </g>

                <!-- 架繩橫渡：雙點微垂橫渡繩 -->
                <g v-else-if="icon.kind === 'traverse'">
                  <circle cx="-10" cy="-3" r="2.2" fill="#ea580c" />
                  <circle cx="10" cy="-3" r="2.2" fill="#ea580c" />
                  <path
                    d="M -10 -3 Q 0 3, 10 -3"
                    fill="none"
                    stroke="#ea580c"
                    stroke-width="1.7"
                    stroke-dasharray="3 2"
                  />
                </g>

                <!-- 支流匯入：藍色 Y 型匯流 -->
                <g v-else-if="icon.kind === 'tributary'">
                  <path
                    d="M -8 -8 Q -2 -3, 0 0 M 8 -8 Q 2 -3, 0 0 L 0 5"
                    fill="none"
                    stroke="#0284c7"
                    stroke-width="1.8"
                    stroke-linecap="round"
                  />
                  <polygon points="0,7 -3,3 3,3" fill="#0284c7" />
                </g>

                <!-- 山路：虛線山徑與小樹 -->
                <g v-else-if="icon.kind === 'trail'">
                  <path
                    d="M -11 5 Q -4 1, 2 -1 T 11 -6"
                    fill="none"
                    stroke="#78350f"
                    stroke-width="1.8"
                    stroke-dasharray="3 2"
                    stroke-linecap="round"
                  />
                  <rect x="-8" y="-5" width="2" height="6" fill="#78350f" />
                  <circle cx="-7" cy="-8" r="4" fill="#65a30d" />
                </g>

                <!-- 邊坡：傾斜土坡與草叢 -->
                <g v-else-if="icon.kind === 'sidehill'">
                  <path
                    d="M -11 5 L 10 -7"
                    fill="none"
                    stroke="#a16207"
                    stroke-width="2"
                    stroke-linecap="round"
                  />
                  <path
                    d="M -4 1 Q -5 -5, -2 -7 M -4 1 Q -1 -4, 1 -4"
                    fill="none"
                    stroke="#16a34a"
                    stroke-width="1.5"
                    stroke-linecap="round"
                  />
                  <path
                    d="M 4 -3 Q 3 -8, 6 -10 M 4 -3 Q 7 -7, 9 -7"
                    fill="none"
                    stroke="#15803d"
                    stroke-width="1.4"
                    stroke-linecap="round"
                  />
                </g>

                <!-- 上溯：水波與向上溯行箭頭 -->
                <g v-else-if="icon.kind === 'upstream'">
                  <path
                    d="M -10 4 Q -5 1, 0 4 T 10 4"
                    fill="none"
                    stroke="#0284c7"
                    stroke-width="1.5"
                    stroke-linecap="round"
                  />
                  <path
                    d="M -6 -1 L 6 -9"
                    fill="none"
                    stroke="#0284c7"
                    stroke-width="1.8"
                    stroke-linecap="round"
                  />
                  <polygon points="8,-10 2,-9 6,-5" fill="#0284c7" />
                </g>

                <!-- 攀岩：向上岩階與攀升箭頭 -->
                <g v-else-if="icon.kind === 'climb'">
                  <path
                    d="M -10 5 H -4 V 0 H 2 V -5 H 8"
                    fill="none"
                    stroke="#475569"
                    stroke-width="1.8"
                    stroke-linecap="round"
                    stroke-linejoin="round"
                  />
                  <path
                    d="M -7 -1 L 0 -8"
                    stroke="#ea580c"
                    stroke-width="1.6"
                    stroke-linecap="round"
                  />
                  <polygon points="2,-10 -3,-8 0,-5" fill="#ea580c" />
                </g>

                <!-- 營地：三角帳篷 ＋ 可搭帳篷數 -->
                <g v-else-if="icon.kind === 'camp'">
                  <path
                    d="M -11 5 L 0 -9 L 11 5 Z"
                    fill="#fef3c7"
                    stroke="#b45309"
                    stroke-width="1.7"
                    stroke-linejoin="round"
                  />
                  <path d="M -3.5 5 L 0 -1 L 3.5 5 Z" fill="#d97706" />
                  <path
                    d="M -2.2 -11.5 L 0 -9 L 2.2 -11.5"
                    fill="none"
                    stroke="#b45309"
                    stroke-width="1.4"
                    stroke-linecap="round"
                  />
                  <text
                    v-if="icon.badge"
                    x="0"
                    y="-14"
                    text-anchor="middle"
                    fill="#b45309"
                    font-size="10"
                    font-weight="700"
                    font-family="sans-serif"
                  >
                    {{ icon.badge }}
                  </text>
                </g>
              </g>

              <!-- 高繞／撤退向上虛線箭頭 -->
              <g v-if="seg.hasEscape">
                <path
                  :d="`M ${seg.escapeX} ${seg.escapeBaseY - 4} Q ${
                    seg.escapeX + 6
                  } ${seg.escapeBaseY - 22}, ${seg.escapeX + 18} ${seg.escapeBaseY - 34}`"
                  fill="none"
                  stroke="#15803d"
                  stroke-width="2"
                  stroke-dasharray="4 2"
                  stroke-linecap="round"
                />
                <polygon
                  :points="`${seg.escapeX + 20},${seg.escapeBaseY - 36} ${
                    seg.escapeX + 12
                  },${seg.escapeBaseY - 33} ${seg.escapeX + 18},${seg.escapeBaseY - 27}`"
                  fill="#15803d"
                />
                <text
                  :x="seg.escapeX + 22"
                  :y="seg.escapeBaseY - 34"
                  fill="#15803d"
                  font-size="11"
                  font-weight="700"
                  font-family="sans-serif"
                >
                  撤退({{ seg.escapeSide }})
                </text>
              </g>

              <!-- 精簡路段標籤（文字收斂為輔助，重點由上方圖示呈現） -->
              <text
                v-if="seg.subText"
                :x="seg.midX"
                :y="seg.labelY"
                text-anchor="middle"
                fill="#475569"
                font-size="10.5"
                font-weight="600"
                font-family="sans-serif"
              >
                {{ seg.subText }}
              </text>

              <!-- 路段危險膠囊標籤 -->
              <g
                v-for="(hz, hIdx) in seg.hazards"
                :key="'shz-' + pIdx + '-' + sIdx + '-' + hIdx"
                :transform="`translate(${seg.midX}, ${seg.hazardStartY + hIdx * 19})`"
              >
                <rect
                  :x="-hz.width / 2"
                  y="-11"
                  :width="hz.width"
                  height="17"
                  rx="8"
                  fill="#fee2e2"
                  stroke="#fca5a5"
                  stroke-width="1"
                />
                <text
                  x="0"
                  y="1"
                  text-anchor="middle"
                  fill="#b91c1c"
                  font-size="10.5"
                  font-weight="700"
                  font-family="sans-serif"
                >
                  ⚠ {{ hz.label }}
                </text>
              </g>

              <!-- 補充備註 -->
              <text
                v-if="seg.note"
                :x="seg.midX"
                :y="seg.noteY"
                text-anchor="middle"
                fill="#64748b"
                font-size="10.5"
                font-family="sans-serif"
              >
                {{ seg.note }}
              </text>
            </g>

            <!-- 瀑布節點：壁面植被裝飾、固定點圖示、圓滑垂降虛線、極簡資訊與瀑底狀態 -->
            <g v-for="(wf, wfIdx) in page.waterfalls" :key="'wf-' + pIdx + '-' + wf.uid + '-' + wfIdx">
              <!-- 土坡植被：沿土坡內側加上泥土色虛線紋理 -->
              <path
                v-if="wf.soilAccentPath"
                :d="wf.soilAccentPath"
                fill="none"
                stroke="#a16207"
                stroke-width="2.4"
                stroke-dasharray="4 4"
                stroke-linecap="round"
                opacity="0.72"
              />

              <!-- S瀑：沿 S 型水道繪製柔和藍色水流線 -->
              <path
                v-if="wf.sWaterPath"
                :d="wf.sWaterPath"
                fill="none"
                stroke="#0ea5e9"
                stroke-width="2.2"
                stroke-linecap="round"
                opacity="0.82"
              />

              <!-- 壁面植被圖樣（植被岩壁／土坡植被） -->
              <g
                v-for="(decor, dIdx) in wf.wallDecors"
                :key="'wdec-' + pIdx + '-' + wf.wfNum + '-' + dIdx"
                :transform="`translate(${decor.x}, ${decor.y})`"
              >
                <!-- 植被岩壁：岩面小草簇 ＋ 岩紋短線 -->
                <g v-if="decor.kind === 'rock-tuft'">
                  <path
                    d="M -6 2 L -2 -2 M -5 5 L -1 2"
                    stroke="#94a3b8"
                    stroke-width="1.2"
                    stroke-linecap="round"
                  />
                  <path
                    d="M 1 1 Q 3 -5, 6 -7 M 1 1 Q 6 -2, 9 -2 M 1 1 Q 4 -6, 2 -8"
                    fill="none"
                    stroke="#16a34a"
                    stroke-width="1.5"
                    stroke-linecap="round"
                  />
                </g>

                <!-- 土坡植被：較茂密草叢灌木簇 -->
                <g v-else-if="decor.kind === 'slope-tuft'">
                  <circle cx="3" cy="-3" r="3.6" fill="#65a30d" opacity="0.9" />
                  <circle cx="7" cy="-1.5" r="2.8" fill="#4d7c0f" opacity="0.9" />
                  <path
                    d="M 1 1 Q 4 -6, 8 -7 M 3 1 Q 8 -3, 11 -4"
                    fill="none"
                    stroke="#15803d"
                    stroke-width="1.4"
                    stroke-linecap="round"
                  />
                </g>
              </g>

              <!-- HandLine（HL 進站保護線：安全處固定點 → 崖頂主工作站） -->
              <g v-if="wf.handlineGraphic">
                <circle
                  :cx="wf.handlineGraphic.startX"
                  :cy="wf.handlineGraphic.y"
                  r="2.8"
                  fill="#ffffff"
                  stroke="#0f766e"
                  stroke-width="1.8"
                />
                <path
                  :d="wf.handlineGraphic.path"
                  fill="none"
                  stroke="#0d9488"
                  stroke-width="1.8"
                  stroke-dasharray="4 3"
                  stroke-linecap="round"
                />
                <polygon
                  :points="`${wf.handlineGraphic.arrowX + 3},${wf.handlineGraphic.arrowY} ${
                    wf.handlineGraphic.arrowX - 3
                  },${wf.handlineGraphic.arrowY - 3} ${wf.handlineGraphic.arrowX - 3},${
                    wf.handlineGraphic.arrowY + 3
                  }`"
                  fill="#0d9488"
                />
                <text
                  :x="wf.handlineGraphic.midX"
                  :y="wf.handlineGraphic.y - 6"
                  text-anchor="middle"
                  fill="#0f766e"
                  font-size="9.5"
                  font-weight="700"
                  font-family="sans-serif"
                >
                  {{ wf.handlineGraphic.label }}
                </text>
              </g>

              <!-- 橫移進站保護線（先橫移接近垂降工作站，再進行垂降） -->
              <g v-if="wf.traverseLine">
                <circle
                  :cx="wf.traverseLine.startX"
                  :cy="wf.traverseLine.y"
                  r="2.6"
                  fill="#ffffff"
                  stroke="#ea580c"
                  stroke-width="1.7"
                />
                <path
                  :d="wf.traverseLine.path"
                  fill="none"
                  stroke="#ea580c"
                  stroke-width="1.8"
                  stroke-dasharray="4 3"
                  stroke-linecap="round"
                />
                <polygon
                  :points="`${wf.traverseLine.arrowX + 3},${wf.traverseLine.arrowY} ${
                    wf.traverseLine.arrowX - 3
                  },${wf.traverseLine.arrowY - 3} ${wf.traverseLine.arrowX - 3},${
                    wf.traverseLine.arrowY + 3
                  }`"
                  fill="#ea580c"
                />
                <text
                  :x="wf.traverseLine.midX"
                  :y="wf.traverseLine.y - 6"
                  text-anchor="middle"
                  fill="#c2410c"
                  font-size="9.5"
                  font-weight="700"
                  font-family="sans-serif"
                >
                  橫移
                </text>
              </g>

              <!-- 高繞路線：綠色弧形虛線繞過瀑布 -->
              <g v-if="wf.bypassLine">
                <path
                  :d="wf.bypassLine.path"
                  fill="none"
                  stroke="#15803d"
                  stroke-width="2"
                  stroke-dasharray="5 3"
                  stroke-linecap="round"
                />
                <polygon
                  :points="`${wf.bypassLine.endX},${wf.bypassLine.endY + 3} ${
                    wf.bypassLine.endX - 4
                  },${wf.bypassLine.endY - 4} ${wf.bypassLine.endX + 4},${wf.bypassLine.endY - 4}`"
                  fill="#15803d"
                />
              </g>

              <!-- 圓滑垂降虛線（支援單線直下、單線含中繼、或左右岸同時「一直下＋一中繼」分岔線） -->
              <g v-if="wf.showRappelLine">
                <path
                  :d="wf.rappelPath"
                  fill="none"
                  stroke="#ea580c"
                  stroke-width="1.9"
                  stroke-dasharray="4 4"
                  stroke-linecap="round"
                />
                <polygon
                  :points="`${wf.rappelEndX},${wf.rappelEndY + 2} ${
                    wf.rappelEndX - 3.5
                  },${wf.rappelEndY - 5} ${wf.rappelEndX + 3.5},${wf.rappelEndY - 5}`"
                  fill="#ea580c"
                />

                <!-- 若同時存在直下線與中繼線，另繪一條紫色中繼分岔虛線 -->
                <template v-if="wf.relayRappelPath">
                  <path
                    :d="wf.relayRappelPath"
                    fill="none"
                    stroke="#7c3aed"
                    stroke-width="1.8"
                    stroke-dasharray="3 3"
                    stroke-linecap="round"
                  />
                  <polygon
                    :points="`${wf.relayRappelEndX},${wf.relayRappelEndY + 2} ${
                      wf.relayRappelEndX - 3.2
                    },${wf.relayRappelEndY - 4.5} ${wf.relayRappelEndX + 3.2},${wf.relayRappelEndY - 4.5}`"
                    fill="#7c3aed"
                  />
                </template>

                <!-- 瀑壁中段中繼站圓環標記 -->
                <g
                  v-for="(rd, rdIdx) in wf.relayDots"
                  :key="'rdot-' + pIdx + '-' + wf.uid + '-' + rdIdx"
                  :transform="`translate(${rd.x}, ${rd.y})`"
                >
                  <circle
                    cx="0"
                    cy="0"
                    r="4"
                    fill="#ffffff"
                    :stroke="rd.stroke"
                    stroke-width="1.9"
                  />
                  <circle cx="0" cy="0" r="1.4" :fill="rd.stroke" />
                </g>
              </g>

              <!-- 崖頂固定點圖示（高繞不繪製固定點；多組固定點自動並排呈現） -->
              <g v-if="!wf.isBypass" :transform="`translate(${wf.anchorX}, ${wf.anchorY})`">
                <g
                  v-for="(ancIcon, aiIdx) in wf.anchorIcons"
                  :key="'ai-' + pIdx + '-' + wf.uid + '-' + aiIdx"
                  :transform="`translate(${ancIcon.dx}, 0)`"
                >
                  <!-- 天然・繞樹／繩環：小綠樹 -->
                  <g v-if="ancIcon.kind === 'tree'">
                    <rect x="-2" y="-11" width="4" height="11" rx="1" fill="#78350f" />
                    <circle cx="0" cy="-16" r="7" fill="#4d7c0f" />
                    <circle cx="-4" cy="-13" r="4.8" fill="#65a30d" />
                    <circle cx="4" cy="-13" r="4.8" fill="#84cc16" />
                  </g>

                  <!-- 人工・雙點：兩個分開的螺栓圓環（與單點同造型） -->
                  <g v-else-if="ancIcon.kind === 'double-bolt'">
                    <circle
                      cx="-5.5"
                      cy="-7"
                      r="3.6"
                      fill="#ffffff"
                      stroke="#0284c7"
                      stroke-width="1.8"
                    />
                    <circle cx="-5.5" cy="-7" r="1.2" fill="#0284c7" />
                    <circle
                      cx="5.5"
                      cy="-7"
                      r="3.6"
                      fill="#ffffff"
                      stroke="#0284c7"
                      stroke-width="1.8"
                    />
                    <circle cx="5.5" cy="-7" r="1.2" fill="#0284c7" />
                  </g>

                  <!-- 人工・單點：單圓環 -->
                  <g v-else-if="ancIcon.kind === 'single-bolt'">
                    <circle cx="0" cy="-7" r="4.2" fill="#ffffff" stroke="#0284c7" stroke-width="2" />
                    <circle cx="0" cy="-7" r="1.4" fill="#0284c7" />
                  </g>

                  <!-- 步行（下切／跳水／高繞）：簡潔琥珀色人行圓標 -->
                  <g v-else-if="ancIcon.kind === 'walk'">
                    <circle cx="0" cy="-14.5" r="2.1" fill="#b45309" />
                    <path
                      d="M -0.5 -12 L 0.5 -7.5 M 0.5 -7.5 L -2.8 -2.5 M 0.5 -7.5 L 3.4 -2.8 M -3.2 -9.5 L 3.4 -10"
                      fill="none"
                      stroke="#b45309"
                      stroke-width="1.7"
                      stroke-linecap="round"
                      stroke-linejoin="round"
                    />
                  </g>

                  <!-- 無固定點：淡灰虛線圓 -->
                  <circle
                    v-else
                    cx="0"
                    cy="-6"
                    r="4"
                    fill="#ffffff"
                    stroke="#94a3b8"
                    stroke-width="1.6"
                    stroke-dasharray="2 2"
                  />
                </g>
              </g>

              <!-- 瀑布右上極簡資訊列（支援單組與多岸別固定點分行標示） -->
              <g :transform="`translate(${wf.infoX}, ${wf.infoY})`">
                <text
                  x="0"
                  y="0"
                  :text-anchor="wf.infoAnchor"
                  fill="#0f172a"
                  font-size="14"
                  font-weight="800"
                  font-family="sans-serif"
                >
                  {{ wf.wfTitle }} · {{ wf.height }}m
                  <tspan
                    v-if="wf.sideShort"
                    :fill="wf.isBypass ? '#15803d' : '#0369a1'"
                    font-size="12.5"
                    font-weight="700"
                  >
                    ({{ wf.sideShort }})
                  </tspan>
                  <tspan
                    v-if="wf.shapeLabel"
                    :fill="wf.isBypass ? '#15803d' : '#64748b'"
                    font-size="11"
                    font-weight="600"
                  >
                    {{ wf.shapeLabel }}
                  </tspan>
                </text>

                <!-- 單組固定點（無 HL）／無固定點／高繞：沿用極簡單行排版 -->
                <text
                  v-if="!wf.isMultiInfo"
                  x="0"
                  y="17"
                  :text-anchor="wf.infoAnchor"
                  :fill="wf.anchorLines[0]?.fill || '#64748b'"
                  font-size="11"
                  font-weight="700"
                  font-family="sans-serif"
                >
                  {{ wf.anchorLines[0]?.text || wf.anchorSubText }}
                  <tspan v-if="wf.techText" fill="#7c3aed" font-weight="600">
                    {{ wf.techText }}
                  </tspan>
                </text>

                <!-- 含 HandLine 或多岸別固定點：依進站順序分列（HL 藍綠色 → 主站藍／綠／琥珀 → 技術紫色） -->
                <template v-else>
                  <text
                    v-for="(aLine, alIdx) in wf.anchorLines"
                    :key="'al-' + pIdx + '-' + wf.uid + '-' + alIdx"
                    x="0"
                    :y="17 + alIdx * 15"
                    :text-anchor="wf.infoAnchor"
                    :fill="aLine.fill"
                    font-size="11"
                    font-weight="700"
                    font-family="sans-serif"
                  >
                    {{ aLine.text }}
                  </text>
                  <text
                    v-if="wf.techText"
                    x="0"
                    :y="17 + wf.anchorLines.length * 15"
                    :text-anchor="wf.infoAnchor"
                    :fill="wf.hasDualRappelLines ? '#475569' : '#7c3aed'"
                    font-size="11"
                    font-weight="600"
                    font-family="sans-serif"
                  >
                    {{ wf.techText }}
                  </text>
                </template>

                <text
                  v-if="wf.note"
                  x="0"
                  :y="wf.noteY"
                  :text-anchor="wf.infoAnchor"
                  fill="#475569"
                  font-size="10.5"
                  font-family="sans-serif"
                >
                  {{ wf.note }}
                </text>
              </g>

              <!-- 瀑底水深文字（有深潭時同步已有藍色水潭繪製） -->
              <text
                v-if="wf.baseWaterText"
                :x="wf.baseCenterX"
                :y="wf.baseLabelY"
                text-anchor="middle"
                fill="#0369a1"
                font-size="10.5"
                font-weight="600"
                font-family="sans-serif"
              >
                {{ wf.baseWaterText }}
              </text>

              <!-- 瀑底危險膠囊標籤 -->
              <g
                v-for="(hz, bhIdx) in wf.baseHazards"
                :key="'bhz-' + pIdx + '-' + wf.wfNum + '-' + bhIdx"
                :transform="`translate(${wf.baseCenterX}, ${wf.baseHazardY + bhIdx * 19})`"
              >
                <rect
                  :x="-hz.width / 2"
                  y="-11"
                  :width="hz.width"
                  height="17"
                  rx="8"
                  fill="#fee2e2"
                  stroke="#fca5a5"
                  stroke-width="1"
                />
                <text
                  x="0"
                  y="1"
                  text-anchor="middle"
                  fill="#b91c1c"
                  font-size="10.5"
                  font-weight="700"
                  font-family="sans-serif"
                >
                  ⚠ {{ hz.label }}
                </text>
              </g>
            </g>
          </g>
        </svg>
      </div>
    </div>
  </section>
</template>

<script setup>
import { computed, onBeforeUnmount, onBeforeUpdate, onMounted, ref } from 'vue'

const props = defineProps({
  routeInfo: {
    type: Object,
    required: true,
  },
  stats: {
    type: Object,
    required: true,
  },
  items: {
    type: Array,
    required: true,
  },
})

const canvasCardRef = ref(null)
const containerWidth = ref(1120)
const svgRefs = ref([])
let resizeObserver = null

// 每次重新渲染前清空舊的 SVG DOM 參考，避免頁數減少後殘留無效參考
onBeforeUpdate(() => {
  svgRefs.value = []
})

/**
 * 監聽外層容器寬度變化，供響應式圖紙尺寸與換頁門檻計算使用
 */
onMounted(() => {
  if (!canvasCardRef.value) return
  containerWidth.value = canvasCardRef.value.clientWidth || 1120

  if (typeof ResizeObserver !== 'undefined') {
    resizeObserver = new ResizeObserver((entries) => {
      const w = entries[0]?.contentRect?.width
      if (w && w > 0) {
        containerWidth.value = Math.round(w)
      }
    })
    resizeObserver.observe(canvasCardRef.value)
  }
})

onBeforeUnmount(() => {
  if (resizeObserver) {
    resizeObserver.disconnect()
    resizeObserver = null
  }
})

// 路段長度 1~5 級對應的像素寬度（最小為 1 級，不再出現 0 寬度）
const SEGMENT_WIDTH_STEPS = [0, 76, 118, 165, 220, 280]

const WATER_DEPTH_MAP = {
  dry: { label: '', depthPx: 0, fill: '#bae6fd', opacity: 0 },
  knee: { label: '及膝～及腰', depthPx: 11, fill: '#bae6fd', opacity: 0.55 },
  swim: { label: '深潭', depthPx: 22, fill: '#38bdf8', opacity: 0.52 },
}

const SHAPE_LABEL_MAP = {
  vertical: '',
  'vegetated-rock': '植被岩壁',
  'vegetated-slope': '土坡植被',
  overhang: '懸空',
  sloped: '斜瀑',
  's-curve': 'S瀑',
  stepped: '階梯',
  bypass: '高繞',
}

const SIDE_SHORT_MAP = {
  左岸: '左',
  右岸: '右',
  中間: '中',
}

// 路況名稱對應到向量圖示代號
const TERRAIN_ICON_MAP = {
  巨石區: 'boulder',
  跳水: 'jump',
  深潭游泳: 'swim',
  平溪涉水: 'water',
  滑瀑: 'slide',
  徒手下攀: 'downclimb',
  狹窄峽谷: 'narrow',
  架繩橫渡: 'traverse',
  支流匯入: 'tributary',
  山路: 'trail',
  邊坡: 'sidehill',
  上溯: 'upstream',
  攀岩: 'climb',
  營地: 'camp',
}

/**
 * 記錄各分頁 SVG 的 DOM 參考，供匯出 PNG 使用
 */
function setSvgRef(el, index) {
  if (el) {
    svgRefs.value[index] = el
  }
}

/**
 * 計算三次貝茲曲線在參數 t（0~1）上的精確座標，讓壁面植被精準貼合曲線
 */
function evalCubicBezier(p0, p1, p2, p3, t) {
  const mt = 1 - t
  const mt2 = mt * mt
  const t2 = t * t
  return {
    x: mt2 * mt * p0.x + 3 * mt2 * t * p1.x + 3 * mt * t2 * p2.x + t2 * t * p3.x,
    y: mt2 * mt * p0.y + 3 * mt2 * t * p1.y + 3 * mt * t2 * p2.y + t2 * t * p3.y,
  }
}

/**
 * 估算 SVG 文字的視覺寬度（中文字以全形計算，英數以半形計算），供靠邊自動避讓使用
 */
function estimateVisualTextWidth(text, fontSize = 12) {
  if (!text) return 0
  let units = 0
  for (const ch of String(text)) {
    units += ch.charCodeAt(0) > 255 ? 1 : 0.58
  }
  return Math.ceil(units * fontSize)
}

/**
 * 依目前畫面寬度計算響應式圖紙尺寸與換頁邊界（提高橫向與縱向利用率，避免右側大片留白）
 */
const sheetConfig = computed(() => {
  if (containerWidth.value >= 960) {
    return {
      pageWidth: 1120,
      startX: 34,
      maxDrawX: 1084,
      maxDrawY: 1080,
    }
  }
  if (containerWidth.value >= 700) {
    return {
      pageWidth: 880,
      startX: 30,
      maxDrawX: 848,
      maxDrawY: 960,
    }
  }
  return {
    pageWidth: 640,
    startX: 26,
    maxDrawX: 612,
    maxDrawY: 900,
  }
})

/**
 * 過濾掉使用者暫時隱藏的節點，只保留要繪製的項目
 */
const visibleItems = computed(() => (props.items || []).filter((item) => !item.hidden))

const visibleItemsCount = computed(() => visibleItems.value.length)

/**
 * 估算危險標籤的膠囊寬度，避免中文字溢出圓角框
 */
function buildHazardPills(hazards = []) {
  return hazards.map((label) => ({
    label,
    width: Math.max(62, label.length * 12 + 24),
  }))
}

/**
 * 將路段長度等級（1~5）轉為水平繪圖像素寬度
 */
function getSegmentWidthPx(lengthLevel) {
  const idx = Math.max(1, Math.min(5, Number(lengthLevel) || 1))
  return SEGMENT_WIDTH_STEPS[idx]
}

/**
 * 取得瀑布有效固定點清單（優先讀取新版 anchors，向下相容舊版單組欄位）
 */
function getEffectiveAnchors(wf) {
  const resolveCategory = (c) => (['artificial', 'natural', 'walk'].includes(c) ? c : 'artificial')
  const defaultDetail = (c) => (c === 'natural' ? '繞樹' : c === 'walk' ? '下切' : '雙點')
  const normalizeRelays = (relays, cat) => {
    if (cat === 'walk' || !Array.isArray(relays)) return []
    return relays
      .filter(Boolean)
      .map((r) => {
        const rCat = r.category === 'natural' ? 'natural' : 'artificial'
        const drop = Number(r.dropM)
        return {
          dropM: Number.isFinite(drop) && drop > 0 ? Math.round(drop) : 10,
          category: rCat,
          detail: r.detail || (rCat === 'natural' ? '繞樹' : '雙點'),
        }
      })
  }

  if (Array.isArray(wf?.anchors)) {
    return wf.anchors
      .filter((a) => a && a.category !== 'none')
      .map((a) => {
        const category = resolveCategory(a.category)
        return {
          side: ['左岸', '中間', '右岸'].includes(a.side) ? a.side : '左岸',
          category,
          detail: a.detail || defaultDetail(category),
          note: typeof a.note === 'string' ? a.note.trim() : '',
          relays: normalizeRelays(a.relays, category),
        }
      })
  }
  if (wf?.anchorCategory === 'none') return []
  const category = resolveCategory(wf?.anchorCategory)
  return [
    {
      side: ['左岸', '中間', '右岸'].includes(wf?.anchorSide) ? wf.anchorSide : '左岸',
      category,
      detail: wf?.anchorDetail || defaultDetail(category),
      note: '',
      relays: [],
    },
  ]
}

/**
 * 根據單筆固定點／步行項目回傳向量圖示種類
 */
function resolveSingleAnchorIconKind(anc) {
  if (!anc || anc.category === 'none') return 'none'
  if (anc.category === 'natural') return 'tree'
  if (anc.category === 'walk') return 'walk'
  return anc.detail === '單點' ? 'single-bolt' : 'double-bolt'
}

/**
 * 依固定點清單產生崖頂向量圖示配置（單組置中；多組去重後緊湊並排）
 */
function buildAnchorIcons(anchors) {
  if (!anchors || anchors.length === 0) {
    return [{ kind: 'none', dx: 0 }]
  }
  const uniqueKinds = []
  anchors.forEach((a) => {
    const kind = resolveSingleAnchorIconKind(a)
    if (!uniqueKinds.includes(kind)) uniqueKinds.push(kind)
  })
  if (uniqueKinds.length === 1) {
    return [{ kind: uniqueKinds[0], dx: 0 }]
  }
  const step = 17
  return uniqueKinds.slice(0, 3).map((kind, idx) => ({
    kind,
    dx: -(uniqueKinds.slice(0, 3).length - 1 - idx) * step,
  }))
}

/**
 * 格式化單筆固定點／步行文字（不含岸別；含中繼分段與短備註）
 */
function formatAnchorCoreText(anc, totalHeight = 0, showStraightTag = false) {
  if (!anc || anc.category === 'none') return '無固定點'
  let base =
    anc.category === 'natural'
      ? `天然·${anc.detail || '繞樹'}`
      : anc.category === 'walk'
        ? `步行·${anc.detail || '下切'}`
        : `人工${anc.detail || '雙點'}`

  if (Array.isArray(anc.relays) && anc.relays.length > 0) {
    let used = 0
    const parts = anc.relays.map((r) => {
      used += r.dropM
      const rCore = r.category === 'natural' ? `天然·${r.detail}` : `人工${r.detail}`
      return `${r.dropM}m中繼(${rCore})`
    })
    const rem = Math.max(0, Math.round(totalHeight - used))
    if (rem > 0) parts.push(`${rem}m`)
    base += ` → ${parts.join(' + ')}`
  } else if (showStraightTag && anc.category !== 'walk' && totalHeight > 0) {
    base += `（直下${totalHeight}m）`
  }

  if (anc.note) {
    base += ` · ${anc.note}`
  }
  return base
}

/**
 * 取得瀑布 HandLine（HL 進站保護線）清單
 */
function getEffectiveHandlines(wf) {
  if (!Array.isArray(wf?.handlines)) return []
  return wf.handlines
    .filter((h) => h && h.category !== 'none')
    .map((h) => {
      const category = h.category === 'natural' ? 'natural' : 'artificial'
      const parsedLen = Number(h.length)
      return {
        side: ['左岸', '中間', '右岸'].includes(h.side) ? h.side : '左岸',
        category,
        detail: h.detail || (category === 'natural' ? '繞樹' : '單點'),
        length: Number.isFinite(parsedLen) && parsedLen > 0 ? Math.round(parsedLen) : 0,
      }
    })
}

/**
 * 格式化單筆 HandLine 顯示文字（例：HL 5m · 左岸 人工單點）
 */
function formatHandlineLineText(hl) {
  const core =
    hl.category === 'natural' ? `天然·${hl.detail || '繞樹'}` : `人工${hl.detail || '單點'}`
  const prefix = hl.length > 0 ? `HL ${hl.length}m` : 'HL'
  return `${prefix} · ${hl.side} ${core}`
}

/**
 * 依固定點／步行類型回傳對應文字色
 */
function getAnchorTextColor(category) {
  if (category === 'natural') return '#15803d'
  if (category === 'walk') return '#b45309'
  if (category === 'artificial') return '#0369a1'
  return '#64748b'
}

/**
 * 產生平滑水潭凹槽與水波紋的 SVG 路徑
 */
function createWaterPoolGraphic(x1, y1, x2, y2, waterCfg) {
  const midX = (x1 + x2) / 2
  const maxY = Math.max(y1, y2)
  const bottomY = maxY + waterCfg.depthPx
  const basinPath = `M ${x1} ${y1} Q ${midX} ${bottomY + 6}, ${x2} ${y2} Z`

  // 繪製水潭中央柔和雙波紋
  const span = Math.max(18, (x2 - x1) * 0.56)
  const wx1 = midX - span / 2
  const wy = maxY + Math.min(6, waterCfg.depthPx * 0.32)
  const q = span / 4
  const wavePath = `M ${wx1} ${wy} Q ${wx1 + q} ${wy - 2.5}, ${
    wx1 + q * 2
  } ${wy} T ${wx1 + q * 4} ${wy}`

  return {
    basinPath,
    wavePath,
    fill: waterCfg.fill,
    opacity: waterCfg.opacity,
  }
}

/**
 * 建立一張新圖紙的空白草稿
 */
function createPageDraft(pageIndex, cfg) {
  const startY = pageIndex === 0 ? 148 : 102
  const minSafeTopY = pageIndex === 0 ? 118 : 74
  const hasPrev = pageIndex > 0
  const startX = cfg.startX
  const curX = hasPrev ? startX + 34 : startX
  const pathCommands = hasPrev
    ? [`M ${startX} ${startY}`, `L ${curX} ${startY}`]
    : [`M ${startX} ${startY}`]

  return {
    pageIndex,
    width: cfg.pageWidth,
    minSafeTopY,
    startX,
    startY,
    curX,
    curY: startY,
    minTopY: startY - 26,
    maxBottomY: startY + 120,
    hasPrev,
    hasNext: false,
    nodeCount: 0,
    pathCommands,
    pools: [],
    segmentItems: [],
    waterfalls: [],
  }
}

/**
 * 結算單張圖紙的最終高度、頂部平移偏移與路徑資料
 */
function finalizePage(draft, hasNext) {
  draft.hasNext = hasNext
  const contentOffsetY = Math.max(0, Math.ceil(draft.minSafeTopY - draft.minTopY))
  const height = Math.max(360, Math.ceil(draft.maxBottomY + contentOffsetY + 34))

  const nextFitsOnRight = draft.curX + 60 <= draft.width - 10
  const nextLabelX = nextFitsOnRight ? draft.curX + 8 : draft.width - 14
  const nextLabelY = nextFitsOnRight ? draft.curY + 4 : draft.curY - 12
  const nextLabelAnchor = nextFitsOnRight ? 'start' : 'end'

  return {
    width: draft.width,
    height,
    contentOffsetY,
    startX: draft.startX,
    startY: draft.startY,
    endX: draft.curX,
    endY: draft.curY,
    nextLabelX,
    nextLabelY,
    nextLabelAnchor,
    hasPrev: draft.hasPrev,
    hasNext: draft.hasNext,
    profilePath: draft.pathCommands.join(' '),
    pools: draft.pools,
    segmentItems: draft.segmentItems,
    waterfalls: draft.waterfalls,
  }
}

/**
 * 將路段的所有路況選項轉為排列整齊的向量圖示陣列
 * 爬升路段略過深潭自動補圖，避免與無水設定衝突
 */
function buildSegmentIcons(seg, centerX, anchorY, isAscent = false) {
  const icons = []
  ;(seg.terrains || []).forEach((t) => {
    const kind = TERRAIN_ICON_MAP[t]
    if (!kind) return
    let badge = ''
    if (t === '跳水' && seg.jumpHeight) {
      badge = `${seg.jumpHeight}m`
    } else if (t === '營地' && seg.campTents) {
      badge = `${seg.campTents}頂`
    }
    icons.push({
      kind,
      badge,
    })
  })

  if (
    !isAscent &&
    seg.waterDepth === 'swim' &&
    !icons.some((ic) => ic.kind === 'swim' || ic.kind === 'jump')
  ) {
    icons.push({ kind: 'swim', badge: '' })
  }

  const spacing = 30
  const totalW = Math.max(0, (icons.length - 1) * spacing)
  return icons.map((ic, idx) => ({
    ...ic,
    x: centerX - totalW / 2 + idx * spacing,
    y: anchorY,
  }))
}

/**
 * 預估加入下一節點後的實際頁面底部位置（含爬升導致的整體下移量）
 */
function wouldOverflowPage(draft, cfg, neededRightX, nextTopY, nextBottomY) {
  if (draft.nodeCount === 0) return false
  if (draft.curX + neededRightX > cfg.maxDrawX) return true
  const mergedMinTop = Math.min(draft.minTopY, nextTopY)
  const mergedMaxBottom = Math.max(draft.maxBottomY, nextBottomY)
  const nextOffset = Math.max(0, Math.ceil(draft.minSafeTopY - mergedMinTop))
  return mergedMaxBottom + nextOffset > cfg.maxDrawY
}

/**
 * 核心自動排版與分頁引擎：
 * 依序走訪所有未隱藏的「路段」與「瀑布」，用圓滑貝茲曲線銜接，
 * 支援斜向上爬升並自動平移畫面避免裁切，超出單張空間時自動換頁。
 */
const pages = computed(() => {
  const list = visibleItems.value
  if (list.length === 0) return []

  const cfg = sheetConfig.value
  const finishedPages = []
  let current = createPageDraft(0, cfg)
  let wfCounter = 0
  let prevWasTraverse = false

  /**
   * 內部輔助函式：結算當前圖紙並開啟下一張新圖紙
   */
  function turnToNextPage() {
    finishedPages.push(finalizePage(current, true))
    current = createPageDraft(finishedPages.length, cfg)
  }

  list.forEach((item) => {
    // ===== 分支 A：繪製「路段」（平緩／緩下 或 上切／爬升） =====
    if (item.type === 'segment') {
      const baseSegW = getSegmentWidthPx(item.lengthLevel)
      const isAscent = item.slope === 'ascent'
      const ascentMeters = Math.max(0, Number(item.ascentHeight) || 0)
      const hasSlide = !isAscent && (item.terrains || []).includes('滑瀑')
      const hasDownclimb = !isAscent && (item.terrains || []).includes('徒手下攀')
      const hasEscape = (item.terrains || []).includes('高繞／撤退點')

      // 爬升採視覺上限比例（36px ~ 115px），讓開頭大幅上切時仍保有瀑布比例
      const dy = isAscent
        ? -Math.max(36, Math.min(115, ascentMeters > 0 ? 26 + ascentMeters * 0.65 : 42))
        : hasSlide
          ? 30
          : hasDownclimb
            ? 24
            : 8

      // 若右側剩餘空間略小於預設段寬但仍足夠容納，微幅收斂段寬以填滿圖紙右側空白
      let segW = baseSegW
      const remainingX = cfg.maxDrawX - current.curX
      if (
        current.nodeCount > 0 &&
        segW > remainingX &&
        remainingX >= 72 &&
        remainingX >= baseSegW * 0.65
      ) {
        segW = Math.floor(remainingX)
      }

      const estimatedTopY = Math.min(current.curY, current.curY + dy) - (isAscent ? 52 : 34)
      const estimatedBottomY = Math.max(current.curY, current.curY + dy) + 56

      if (wouldOverflowPage(current, cfg, segW, estimatedTopY, estimatedBottomY)) {
        turnToNextPage()
        segW = baseSegW
      }

      const x0 = current.curX
      const y0 = current.curY
      const x1 = x0 + segW
      const y1 = y0 + dy

      // 依地形繪製圓滑曲線
      if (hasDownclimb) {
        // 兩段平滑小階梯，維持圓潤手感
        const xm = x0 + segW * 0.5
        const ym = y0 + dy * 0.5
        current.pathCommands.push(
          `C ${x0 + segW * 0.25} ${y0}, ${x0 + segW * 0.25} ${ym}, ${xm} ${ym}`,
        )
        current.pathCommands.push(
          `C ${x0 + segW * 0.75} ${ym}, ${x0 + segW * 0.75} ${y1}, ${x1} ${y1}`,
        )
      } else {
        // 柔和 S 型過渡曲線（爬升、滑瀑與一般溪床皆滑順銜接）
        current.pathCommands.push(
          `C ${x0 + segW * 0.4} ${y0}, ${x0 + segW * 0.6} ${y1}, ${x1} ${y1}`,
        )
      }

      // 爬升路段不畫水潭也不顯示水深
      const waterCfg = isAscent
        ? WATER_DEPTH_MAP.dry
        : WATER_DEPTH_MAP[item.waterDepth] || WATER_DEPTH_MAP.dry

      if (waterCfg.depthPx > 0) {
        const px1 = x0 + segW * 0.14
        const px2 = x0 + segW * 0.86
        const py1 = y0 + dy * 0.14
        const py2 = y0 + dy * 0.86
        current.pools.push(createWaterPoolGraphic(px1, py1, px2, py2, waterCfg))
      }

      const midX = (x0 + x1) / 2
      const midY = (y0 + y1) / 2

      // 爬升輔助綠色虛線與高度膠囊
      let ascentArrowPath = ''
      let ascentArrowEndX = x1 - 8
      let ascentArrowEndY = y1 - 10
      let ascentBadgeText = ''
      let ascentBadgeWidth = 0
      let ascentBadgeX = midX
      let ascentBadgeY = y1 - 22

      if (isAscent) {
        const ax0 = x0 + 8
        const ay0 = y0 - 10
        const ax1 = x1 - 10
        const ay1 = y1 - 10
        ascentArrowPath = `M ${ax0} ${ay0} C ${x0 + segW * 0.4} ${ay0}, ${
          x0 + segW * 0.6
        } ${ay1}, ${ax1} ${ay1}`
        ascentArrowEndX = ax1
        ascentArrowEndY = ay1
        ascentBadgeText = ascentMeters > 0 ? `↗ +${ascentMeters}m` : '↗ 上切爬升'
        ascentBadgeWidth = Math.max(58, ascentBadgeText.length * 8 + 18)
        ascentBadgeX = hasEscape ? x0 + segW * 0.4 : midX
        ascentBadgeY = y1 - 22
      }

      const iconAnchorY = isAscent ? y1 - 46 : midY - 14
      const icons = buildSegmentIcons(item, midX, iconAnchorY, isAscent)

      // 只在文字有補充意義時顯示精簡副標（避免圖示與文字過度重複）
      const subParts = []
      if (item.terrains.length > 0) {
        subParts.push(
          item.terrains
            .filter((t) => t !== '高繞／撤退點')
            .map((t) => {
              if (t === '跳水' && item.jumpHeight) return `跳水${item.jumpHeight}m`
              if (t === '營地' && item.campTents) return `營地${item.campTents}頂`
              return t
            })
            .join('・'),
        )
      }
      if (waterCfg.label) {
        subParts.push(waterCfg.label)
      }
      const subText = subParts.filter(Boolean).join('｜')

      const hazardPills = isAscent ? [] : buildHazardPills(item.hazards)
      const baseY = Math.max(y0, y1) + waterCfg.depthPx
      const labelY = baseY + 18
      const hazardStartY = subText ? labelY + 18 : baseY + 18
      const noteY = hazardStartY + hazardPills.length * 19 + 4
      const usedBottomY = noteY + (item.note ? 16 : 6)
      if (usedBottomY > current.maxBottomY) current.maxBottomY = usedBottomY

      let segTopY = Math.min(y0, y1) - 10
      if (isAscent) {
        segTopY = Math.min(segTopY, ascentBadgeY - 14)
      }
      if (icons.length > 0) {
        segTopY = Math.min(segTopY, iconAnchorY - 26)
      }
      if (hasEscape) {
        segTopY = Math.min(segTopY, y1 - 46)
      }
      if (segTopY < current.minTopY) current.minTopY = segTopY

      const rawEscapeX = isAscent ? Math.max(x0 + 14, x1 - 24) : Math.max(x0 + 12, x1 - 44)
      const safeEscapeX = Math.min(rawEscapeX, cfg.pageWidth - 78)

      current.segmentItems.push({
        isAscent,
        ascentArrowPath,
        ascentArrowEndX,
        ascentArrowEndY,
        ascentBadgeText,
        ascentBadgeWidth,
        ascentBadgeX,
        ascentBadgeY,
        midX,
        icons,
        subText,
        labelY,
        hazards: hazardPills,
        hazardStartY,
        note: item.note,
        noteY,
        hasEscape,
        escapeSide: SIDE_SHORT_MAP[item.escapeSide] || '左',
        escapeX: safeEscapeX,
        escapeBaseY: y1,
      })

      current.curX = x1
      current.curY = y1
      current.nodeCount += 1
      return
    }

    // ===== 分支 B：繪製「瀑布」 =====
    const isBypass = item.shape === 'bypass'
    const isTraverse =
      !isBypass && ((item.techTags || []).includes('橫移') || item.shape === 'traverse')
    const isRelay = !isBypass && Array.isArray(item.techTags) && item.techTags.includes('中繼站')

    if (isRelay) {
      // 中繼站：與前一座瀑布同名不累加
      if (wfCounter === 0) wfCounter = 1
      prevWasTraverse = false
    } else if (isTraverse) {
      // 橫移：與下一座瀑布同名（先啟用下一座瀑布編號，若前一段已為橫移則沿用）
      if (!prevWasTraverse || wfCounter === 0) {
        wfCounter += 1
      }
      prevWasTraverse = true
    } else if (isBypass) {
      wfCounter += 1
      prevWasTraverse = false
    } else {
      // 一般瀑布：若前一段為橫移則沿用同編號，否則累加
      if (!prevWasTraverse || wfCounter === 0) {
        wfCounter += 1
      }
      prevWasTraverse = false
    }

    const subPitchLabels = []
    if (isTraverse) subPitchLabels.push('橫移')
    if (isRelay) subPitchLabels.push('中繼站')
    const wfTitle =
      subPitchLabels.length > 0 ? `W${wfCounter} ${subPitchLabels.join('・')}` : `W${wfCounter}`
    const heightMeters = Math.max(1, Number(item.height) || 1)
    const effectiveAnchors = isBypass ? [] : getEffectiveAnchors(item)
    const effectiveHandlines = isBypass ? [] : getEffectiveHandlines(item)
    const hasHandline = effectiveHandlines.length > 0
    const anchorIcons = isBypass ? [] : buildAnchorIcons(effectiveAnchors)
    const leftIconPad = Math.abs(anchorIcons.reduce((m, ic) => Math.min(m, ic.dx), 0))
    // 平衡瀑高縮放（44px ~ 116px），讓陡峭路線在單張紙面上充分往右展開再換頁
    const dropPx = Math.max(44, Math.min(116, 30 + heightMeters * 2.3))
    const traverseW = isTraverse
      ? 48 + leftIconPad
      : hasHandline
        ? 46 + leftIconPad
        : 0
    const dropWallDx =
      item.shape === 'vegetated-slope'
        ? 80
        : item.shape === 'sloped'
          ? 74
          : item.shape === 's-curve'
            ? 72
            : item.shape === 'stepped'
              ? 68
              : item.shape === 'vegetated-rock'
                ? 52
                : item.shape === 'overhang'
                  ? 38
                  : isBypass
                    ? 48
                    : 46
    const dropDx = traverseW + dropWallDx

    const hasBaseDetails =
      !isBypass && (item.baseWaterDepth !== 'dry' || (item.baseHazards?.length || 0) > 0)
    const landingW = hasBaseDetails ? 58 : 26
    // 以瀑布實際水平跨距計算換頁門檻（右側文字靠邊時自動避讓，不再預扣過寬空白）
    const neededRightSpace = dropDx + landingW + 8

    const estimatedWfTopY = current.curY - 28
    const estimatedWfBottomY = current.curY + dropPx + 48

    if (wouldOverflowPage(current, cfg, neededRightSpace, estimatedWfTopY, estimatedWfBottomY)) {
      turnToNextPage()
    }

    const lipX = current.curX
    const lipY = current.curY
    const dropStartX = lipX + traverseW
    const dropEndX = dropStartX + dropWallDx
    const dropEndY = lipY + dropPx

    const wallDecors = []
    let soilAccentPath = ''
    let sWaterPath = ''
    let traverseLine = null
    let handlineGraphic = null

    if (isTraverse) {
      // 先繪製水平橫移岩階，再銜接垂降段
      current.pathCommands.push(`L ${dropStartX} ${lipY}`)
      const tStartX = lipX + 5
      const tEndX = Math.max(tStartX + 18, dropStartX - 3 - leftIconPad)
      const tY = lipY - 8
      const tMidX = (tStartX + tEndX) / 2
      traverseLine = {
        startX: tStartX,
        y: tY,
        midX: tMidX,
        path: `M ${tStartX} ${tY} Q ${tMidX} ${tY + 4}, ${tEndX} ${tY}`,
        arrowX: tEndX - 2,
        arrowY: tY + 0.5,
      }
    } else if (hasHandline) {
      // 設有 HandLine（HL）：先繪製進站保護岩階與藍綠色 HL 虛線連往主工作站
      current.pathCommands.push(`L ${dropStartX} ${lipY}`)
      const hStartX = lipX + 5
      const hEndX = Math.max(hStartX + 18, dropStartX - 3 - leftIconPad)
      const hY = lipY - 8
      const hMidX = (hStartX + hEndX) / 2
      const firstLen = effectiveHandlines.find((h) => h.length > 0)?.length || 0
      handlineGraphic = {
        startX: hStartX,
        y: hY,
        midX: hMidX,
        label: firstLen > 0 ? `HL ${firstLen}m` : 'HL',
        path: `M ${hStartX} ${hY} Q ${hMidX} ${hY + 4}, ${hEndX} ${hY}`,
        arrowX: hEndX - 2,
        arrowY: hY + 0.5,
      }
    }

    // 繪製圓滑瀑布曲線（仿手繪 S 曲線）
    if (item.shape === 'overhang') {
      current.pathCommands.push(
        `C ${dropStartX + 26} ${lipY}, ${dropStartX + 4} ${lipY + dropPx * 0.62}, ${dropEndX} ${dropEndY}`,
      )
    } else if (item.shape === 's-curve') {
      // S瀑：連續雙折彎曲水道曲線 ＋ 藍色 S 型水流線
      const midX = dropStartX + dropWallDx * 0.5
      const midY = lipY + dropPx * 0.5
      current.pathCommands.push(
        `C ${dropStartX + dropWallDx * 0.42} ${lipY + dropPx * 0.04}, ${dropStartX + dropWallDx * 0.18} ${
          lipY + dropPx * 0.42
        }, ${midX} ${midY}`,
      )
      current.pathCommands.push(
        `C ${dropStartX + dropWallDx * 0.82} ${lipY + dropPx * 0.58}, ${dropStartX + dropWallDx * 0.58} ${
          lipY + dropPx * 0.96
        }, ${dropEndX} ${dropEndY}`,
      )
      const wx = 6
      sWaterPath = `M ${dropStartX + wx} ${lipY + 2} C ${dropStartX + dropWallDx * 0.42 + wx} ${
        lipY + dropPx * 0.04
      }, ${dropStartX + dropWallDx * 0.18 + wx} ${lipY + dropPx * 0.42}, ${midX + wx} ${midY} C ${
        dropStartX + dropWallDx * 0.82 + wx
      } ${lipY + dropPx * 0.58}, ${dropStartX + dropWallDx * 0.58 + wx} ${
        lipY + dropPx * 0.96
      }, ${dropEndX + wx - 2} ${dropEndY - 2}`
    } else if (item.shape === 'stepped') {
      const midX = dropStartX + dropWallDx * 0.5
      const midY = lipY + dropPx * 0.48
      current.pathCommands.push(
        `C ${dropStartX + dropWallDx * 0.28} ${lipY}, ${dropStartX + dropWallDx * 0.22} ${midY}, ${midX} ${midY}`,
      )
      current.pathCommands.push(
        `C ${dropStartX + dropWallDx * 0.78} ${midY}, ${dropStartX + dropWallDx * 0.72} ${
          dropEndY
        }, ${dropEndX} ${dropEndY}`,
      )
    } else {
      // 垂直壁、橫移垂降、植被岩壁、土坡植被、斜瀑皆採用圓滑平切進出的 S 曲線
      const cp1 = { x: dropStartX + dropWallDx * 0.56, y: lipY }
      const cp2 = { x: dropStartX + dropWallDx * 0.44, y: dropEndY }
      current.pathCommands.push(`C ${cp1.x} ${cp1.y}, ${cp2.x} ${cp2.y}, ${dropEndX} ${dropEndY}`)

      // 植被岩壁／土坡植被：沿著曲線自動點綴草叢與土坡紋理
      if (item.shape === 'vegetated-rock' || item.shape === 'vegetated-slope') {
        const p0 = { x: dropStartX, y: lipY }
        const p3 = { x: dropEndX, y: dropEndY }
        const isSlope = item.shape === 'vegetated-slope'
        const tList = isSlope
          ? dropPx >= 82
            ? [0.24, 0.46, 0.68, 0.86]
            : [0.28, 0.56, 0.82]
          : dropPx >= 82
            ? [0.28, 0.55, 0.8]
            : [0.35, 0.72]

        tList.forEach((t) => {
          const pt = evalCubicBezier(p0, cp1, cp2, p3, t)
          wallDecors.push({
            kind: isSlope ? 'slope-tuft' : 'rock-tuft',
            x: pt.x,
            y: pt.y,
          })
        })

        if (isSlope) {
          soilAccentPath = `M ${dropStartX - 4} ${lipY + 5} C ${cp1.x - 5} ${
            cp1.y + 6
          }, ${cp2.x - 5} ${cp2.y + 4}, ${dropEndX - 4} ${dropEndY + 4}`
        }
      }
    }

    // 瀑底小段平緩收尾（預留水潭與標籤空間）
    const baseEndX = dropEndX + landingW
    current.pathCommands.push(`L ${baseEndX} ${dropEndY}`)

    const baseWaterCfg = isBypass
      ? WATER_DEPTH_MAP.dry
      : WATER_DEPTH_MAP[item.baseWaterDepth] || WATER_DEPTH_MAP.dry
    if (baseWaterCfg.depthPx > 0) {
      current.pools.push(
        createWaterPoolGraphic(dropEndX - 4, dropEndY, baseEndX, dropEndY, baseWaterCfg),
      )
    }

    // 垂降虛線順著瀑布右側微彎落下（若同時存在直下岸與中繼岸，另繪一條紫色中繼分岔線與中繼點）
    const rStartX = dropStartX + (isTraverse ? 14 : 18)
    const rStartY = lipY + 2
    const rEndX = dropEndX + 8
    const rEndY = dropEndY - 5
    const rP0 = { x: rStartX, y: rStartY }
    const rCp1 = { x: rStartX + dropWallDx * 0.45, y: rStartY + 8 }
    const rCp2 = { x: rEndX - 6, y: rEndY - 12 }
    const rP3 = { x: rEndX, y: rEndY }
    const rappelPath = `M ${rP0.x} ${rP0.y} C ${rCp1.x} ${rCp1.y}, ${rCp2.x} ${rCp2.y}, ${rP3.x} ${rP3.y}`

    const rappelAnchors = effectiveAnchors.filter((a) => a.category !== 'walk')
    const relayedAnchors = rappelAnchors.filter((a) => Array.isArray(a.relays) && a.relays.length > 0)
    const hasRelayAnchor = relayedAnchors.length > 0
    const hasStraightAnchor = rappelAnchors.some((a) => !Array.isArray(a.relays) || a.relays.length === 0)
    const hasDualRappelLines = !isBypass && hasRelayAnchor && hasStraightAnchor

    let relayRappelPath = ''
    let relayRappelEndX = rEndX + 9
    let relayRappelEndY = rEndY
    const relayDots = []

    if (!isBypass && hasRelayAnchor) {
      const dxOff = hasDualRappelLines ? 9 : 0
      const rrP0 = { x: rP0.x + dxOff, y: rP0.y }
      const rrCp1 = { x: rCp1.x + dxOff, y: rCp1.y }
      const rrCp2 = { x: rCp2.x + dxOff, y: rCp2.y }
      const rrP3 = { x: rP3.x + dxOff, y: rP3.y }
      if (hasDualRappelLines) {
        relayRappelPath = `M ${rrP0.x} ${rrP0.y} C ${rrCp1.x} ${rrCp1.y}, ${rrCp2.x} ${rrCp2.y}, ${rrP3.x} ${rrP3.y}`
        relayRappelEndX = rrP3.x
        relayRappelEndY = rrP3.y
      }

      const primaryRelayed = relayedAnchors[0]
      let cumDrop = 0
      primaryRelayed.relays.forEach((rl, idx) => {
        cumDrop += rl.dropM
        const rawT = heightMeters > 0 ? cumDrop / heightMeters : (idx + 1) / (primaryRelayed.relays.length + 1)
        const t = Math.max(0.22, Math.min(0.82, rawT))
        const pt = evalCubicBezier(rrP0, rrCp1, rrCp2, rrP3, t)
        relayDots.push({
          x: pt.x,
          y: pt.y,
          stroke: hasDualRappelLines
            ? '#7c3aed'
            : rl.category === 'natural'
              ? '#15803d'
              : '#7c3aed',
        })
      })
    }

    const bypassLine = isBypass
      ? {
          path: `M ${lipX + 6} ${lipY - 4} C ${lipX + 26} ${lipY - 26}, ${dropEndX + 18} ${
            lipY + dropPx * 0.22
          }, ${dropEndX + 12} ${dropEndY - 6}`,
          endX: dropEndX + 12,
          endY: dropEndY - 6,
        }
      : null

    const baseHazards = isBypass ? [] : buildHazardPills(item.baseHazards)
    const baseLabelY = dropEndY + baseWaterCfg.depthPx + 18
    const baseHazardY = baseLabelY + (baseWaterCfg.label ? 18 : 4)
    const wfBottomY = baseHazardY + baseHazards.length * 19 + 8
    if (wfBottomY > current.maxBottomY) current.maxBottomY = wfBottomY

    const showRappelLine = !isBypass && (item.techTags || []).includes('垂降')
    const bypassSideLabel = item.bypassSide === '右岸' ? '右岸' : '左岸'
    const uniqueSideShorts = []
    effectiveAnchors.forEach((a) => {
      const s = SIDE_SHORT_MAP[a.side]
      if (s && !uniqueSideShorts.includes(s)) uniqueSideShorts.push(s)
    })
    const sideShort = isBypass
      ? SIDE_SHORT_MAP[bypassSideLabel]
      : uniqueSideShorts.join('/')
    const shapeLabel = SHAPE_LABEL_MAP[item.shape] || ''

    const handlineLines = effectiveHandlines.map((hl) => ({
      text: formatHandlineLineText(hl),
      fill: '#0f766e',
    }))

    const resolveStationLineColor = (anc) => {
      if (hasDualRappelLines && anc.category !== 'walk') {
        return Array.isArray(anc.relays) && anc.relays.length > 0 ? '#7c3aed' : '#ea580c'
      }
      return getAnchorTextColor(anc.category)
    }

    const stationLines = isBypass
      ? [{ text: `高繞（${bypassSideLabel}）`, fill: '#15803d' }]
      : effectiveAnchors.length === 0
        ? [{ text: '無固定點', fill: '#64748b' }]
        : effectiveAnchors.length === 1 && handlineLines.length === 0
          ? [
              {
                text: formatAnchorCoreText(effectiveAnchors[0], heightMeters, false),
                fill: getAnchorTextColor(effectiveAnchors[0].category),
              },
            ]
          : effectiveAnchors.map((a) => ({
              text: `${a.side} ${formatAnchorCoreText(a, heightMeters, hasDualRappelLines)}`,
              fill: resolveStationLineColor(a),
            }))

    // 行進順序：先 HandLine（HL 進站）→ 再主工作站／通過方式
    const anchorLines = [...handlineLines, ...stationLines]

    const anchorSubText = anchorLines.map((l) => l.text).join(' ｜ ')
    const displayTechTags = isBypass
      ? []
      : (item.techTags || []).filter((t) => !(isRelay && t === '中繼站') && !(isTraverse && t === '橫移'))
    const techText = displayTechTags.join(' / ')
    const anchorX = dropStartX + (isTraverse || hasHandline ? 6 : 10)

    // 計算資訊列總行數與高度（單組且無 HL 維持精簡 2~3 行；含 HL 或多岸別依序分列）
    const isMultiInfo = anchorLines.length > 1 || handlineLines.length > 0
    const noteY = isMultiInfo
      ? 17 + (anchorLines.length + (techText ? 1 : 0)) * 15 + 1
      : 33
    const lastLineOffsetY = isMultiInfo
      ? item.note
        ? noteY
        : techText
          ? 17 + anchorLines.length * 15
          : 17 + (anchorLines.length - 1) * 15
      : item.note
        ? 33
        : 17
    const infoBlockHeight = lastLineOffsetY + 18

    // 動態計算瀑布資訊列位置：靠近右邊界時自動微調或改置於固定點上方靠右對齊，避免裁切
    const line1W =
      estimateVisualTextWidth(`${wfTitle} · ${heightMeters}m`, 14) +
      (sideShort ? estimateVisualTextWidth(` (${sideShort})`, 12.5) : 0) +
      (shapeLabel ? estimateVisualTextWidth(` ${shapeLabel}`, 11) : 0)
    const anchorMaxW = isMultiInfo
      ? Math.max(
          ...anchorLines.map((l) => estimateVisualTextWidth(l.text, 11)),
          techText ? estimateVisualTextWidth(techText, 11) : 0,
        )
      : estimateVisualTextWidth(anchorLines[0]?.text || '', 11) +
        (techText ? estimateVisualTextWidth(` ${techText}`, 11) : 0)
    const line3W = estimateVisualTextWidth(item.note, 10.5)
    const estInfoW = Math.max(line1W, anchorMaxW, line3W, 76)

    const rightMarginLimit = cfg.pageWidth - 14
    const minClearInfoX = isBypass
      ? dropEndX + 16
      : showRappelLine
        ? (hasDualRappelLines ? relayRappelEndX : rEndX) + (hasRelayAnchor ? 10 : 8)
        : dropStartX + Math.max(34, dropWallDx * 0.58) + 8
    let infoX = minClearInfoX
    let infoY = lipY + 4
    let infoAnchor = 'start'

    // 多岸別固定點或低落差瀑布若文字底部會碰到瀑底溪床線，自動上移保留清晰間距
    const maxSafeInfoY = dropEndY - 12 - lastLineOffsetY
    if (infoY > maxSafeInfoY) {
      infoY = maxSafeInfoY
    }

    if (infoX + estInfoW > rightMarginLimit) {
      const shiftedX = rightMarginLimit - estInfoW
      if (shiftedX >= minClearInfoX) {
        infoX = shiftedX
      } else {
        infoAnchor = 'end'
        infoX = rightMarginLimit
        infoY = lipY - infoBlockHeight - 10
      }
    }

    const wfTopY = Math.min(lipY - (isBypass ? 30 : 26), infoY - 16)
    if (wfTopY < current.minTopY) current.minTopY = wfTopY
    const infoBottomY = infoY + infoBlockHeight + 6
    if (infoBottomY > current.maxBottomY) current.maxBottomY = infoBottomY

    const maxBaseHazardHalfW = baseHazards.reduce((m, hz) => Math.max(m, hz.width / 2), 28)
    const safeBaseCenterX = Math.min(
      dropEndX + landingW / 2,
      cfg.pageWidth - 14 - maxBaseHazardHalfW,
    )

    current.waterfalls.push({
      uid: item.id || `wf-${wfCounter}-${current.nodeCount}`,
      wfNum: wfCounter,
      wfTitle,
      isRelay,
      height: heightMeters,
      isBypass,
      bypassLine,
      shapeLabel,
      traverseLine,
      handlineGraphic,
      wallDecors,
      soilAccentPath,
      sWaterPath,
      anchorCategory: effectiveAnchors[0]?.category || 'none',
      anchorIcons,
      anchorX,
      anchorY: lipY,
      sideShort,
      anchorSubText,
      anchorLines,
      isMultiInfo,
      hasDualRappelLines,
      techText,
      note: item.note,
      noteY,
      showRappelLine,
      rappelPath,
      rappelEndX: rEndX,
      rappelEndY: rEndY,
      relayRappelPath,
      relayRappelEndX,
      relayRappelEndY,
      relayDots,
      infoX,
      infoY,
      infoAnchor,
      baseCenterX: safeBaseCenterX,
      baseWaterText: baseWaterCfg.label,
      baseLabelY,
      baseHazards,
      baseHazardY,
    })

    current.curX = baseEndX
    current.curY = dropEndY
    current.nodeCount += 1
  })

  finishedPages.push(finalizePage(current, false))
  return finishedPages
})

/**
 * 將指定頁碼的 SVG 轉成 2 倍高解析 PNG 並下載
 */
function exportSinglePageAsPng(pageIndex) {
  return new Promise((resolve) => {
    const svgEl = svgRefs.value[pageIndex]
    const pageData = pages.value[pageIndex]
    if (!svgEl || !pageData) {
      resolve()
      return
    }

    const serializer = new XMLSerializer()
    const svgString = serializer.serializeToString(svgEl)
    const svgBlob = new Blob([svgString], {
      type: 'image/svg+xml;charset=utf-8',
    })
    const url = URL.createObjectURL(svgBlob)

    const img = new Image()
    img.onload = () => {
      const scale = 2
      const canvas = document.createElement('canvas')
      canvas.width = pageData.width * scale
      canvas.height = pageData.height * scale

      const ctx = canvas.getContext('2d')
      ctx.scale(scale, scale)
      ctx.fillStyle = '#fdfdf9'
      ctx.fillRect(0, 0, pageData.width, pageData.height)
      ctx.drawImage(img, 0, 0, pageData.width, pageData.height)

      URL.revokeObjectURL(url)

      const pngUrl = canvas.toDataURL('image/png')
      const link = document.createElement('a')
      const safeName = (props.routeInfo.name || 'canyon-topo').trim()
      const suffix = pages.value.length > 1 ? `-P${pageIndex + 1}` : ''
      link.download = `${safeName}-TOPO${suffix}.png`
      link.href = pngUrl
      link.click()
      resolve()
    }

    img.onerror = () => {
      URL.revokeObjectURL(url)
      resolve()
    }

    img.src = url
  })
}

/**
 * 依序匯出所有分頁圖紙為獨立 PNG（加入短暫延遲避免瀏覽器阻擋多檔下載）
 */
async function exportAllPagesAsPng() {
  for (let i = 0; i < pages.value.length; i++) {
    await exportSinglePageAsPng(i)
    if (i < pages.value.length - 1) {
      await new Promise((r) => setTimeout(r, 250))
    }
  }
}
</script>

<style scoped>
.topo-canvas-card {
  background-color: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  padding: 18px 20px;
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.topo-canvas-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
}

.canvas-title {
  margin: 0;
  font-size: 1.05rem;
  color: #0f172a;
}

.canvas-subtitle {
  margin: 4px 0 0;
  font-size: 0.82rem;
  color: #64748b;
}

.btn-export-png {
  background-color: #0f766e;
  color: #ffffff;
  border: none;
  padding: 8px 16px;
  border-radius: 8px;
  font-size: 0.86rem;
  font-weight: 600;
  cursor: pointer;
}

.btn-export-png:hover {
  background-color: #0d9488;
}

.empty-canvas-hint {
  text-align: center;
  padding: 36px 16px;
  border: 1px dashed #cbd5e1;
  border-radius: 10px;
  color: #64748b;
  font-size: 0.88rem;
}

.sheets-stack {
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.sheet-wrapper {
  border: 1px solid #cbd5e1;
  border-radius: 10px;
  overflow: hidden;
  background-color: #fdfdf9;
  box-shadow: 0 2px 8px rgba(15, 23, 42, 0.04);
}

.sheet-toolbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 8px 14px;
  background-color: #f8fafc;
  border-bottom: 1px solid #e2e8f0;
}

.sheet-page-label {
  font-size: 0.82rem;
  font-weight: 700;
  color: #475569;
}

.btn-export-single {
  background-color: #ffffff;
  color: #0f766e;
  border: 1px solid #99f6e4;
  padding: 4px 10px;
  border-radius: 6px;
  font-size: 0.78rem;
  font-weight: 600;
  cursor: pointer;
}

.btn-export-single:hover {
  background-color: #f0fdfa;
}

.topo-svg-sheet {
  display: block;
  width: 100%;
  height: auto;
}
</style>
