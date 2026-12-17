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
        {{
          pages.length > 1
            ? `匯出全部圖紙 PNG（${pages.length} 張）`
            : "匯出高解析 PNG"
        }}
      </button>
    </div>

    <!-- 若所有節點皆被暫時隱藏，顯示空白提示 -->
    <div v-if="visibleItemsCount === 0" class="empty-canvas-hint">
      目前所有路段與瀑布皆已隱藏，請在上方重新開啟顯示或新增節點。
    </div>

    <!-- 依分頁結果由上往下顯示每一張獨立圖紙 -->
    <div v-else class="sheets-stack">
      <div
        v-for="(page, pIdx) in pages"
        :key="'sheet-' + pIdx"
        class="sheet-wrapper"
      >
        <div v-if="pages.length > 1" class="sheet-toolbar">
          <span class="sheet-page-label">
            第 {{ pIdx + 1 }} / {{ pages.length }} 張
          </span>
          <button
            type="button"
            class="btn-export-single"
            @click="exportSinglePageAsPng(pIdx)"
          >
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
          <rect
            x="0"
            y="0"
            :width="page.width"
            :height="page.height"
            fill="#fdfdf9"
          />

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
              {{ routeInfo.name || "未命名溪降路線" }}
              <tspan
                v-if="pages.length > 1"
                fill="#64748b"
                font-size="13"
                font-weight="600"
              >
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
              瀑布數：{{ stats.waterfallCount }} 座 ｜ 最長單段：{{
                stats.maxDrop
              }}
              m ｜ 建議繩長 (3×)：{{ stats.suggestedRope }} m
            </text>

            <!-- 右側極簡圖例（寬度足夠時顯示在右上角） -->
            <g
              v-if="page.width >= 820"
              :transform="`translate(${page.width - 302}, 24)`"
            >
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

              <!-- 人工雙點 ∞ -->
              <g transform="translate(8, 34)">
                <circle
                  cx="-3.5"
                  cy="0"
                  r="3.2"
                  fill="none"
                  stroke="#0284c7"
                  stroke-width="1.8"
                />
                <circle
                  cx="3.5"
                  cy="0"
                  r="3.2"
                  fill="none"
                  stroke="#0284c7"
                  stroke-width="1.8"
                />
              </g>
              <text
                x="20"
                y="38"
                fill="#334155"
                font-size="11"
                font-family="sans-serif"
              >
                人工
              </text>

              <!-- 天然固定點（小樹） -->
              <g transform="translate(62, 41)">
                <rect x="-1.5" y="-8" width="3" height="8" fill="#78350f" />
                <circle cx="0" cy="-12" r="5.5" fill="#65a30d" />
              </g>
              <text
                x="74"
                y="38"
                fill="#334155"
                font-size="11"
                font-family="sans-serif"
              >
                天然
              </text>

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
              <text
                x="140"
                y="38"
                fill="#334155"
                font-size="11"
                font-family="sans-serif"
              >
                垂降
              </text>

              <!-- 危險 -->
              <rect
                x="176"
                y="26"
                width="44"
                height="16"
                rx="4"
                fill="#fee2e2"
              />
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
              {{ routeInfo.name || "未命名溪降路線" }}（續）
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
          <g
            v-for="(pool, poolIdx) in page.pools"
            :key="'pool-' + pIdx + '-' + poolIdx"
          >
            <path
              :d="pool.basinPath"
              :fill="pool.fill"
              :fill-opacity="pool.opacity"
            />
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
            :x="page.endX + 10"
            :y="page.endY + 4"
            fill="#0284c7"
            font-size="11.5"
            font-weight="700"
            font-family="sans-serif"
          >
            續下頁 →
          </text>

          <!-- 路段節點：圖片化路況圖示、撤退箭頭、水深、危險與備註 -->
          <g
            v-for="(seg, sIdx) in page.segmentItems"
            :key="'seg-' + pIdx + '-' + sIdx"
          >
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
                <path
                  d="M -3 3 Q 0 1, 3 3"
                  fill="none"
                  stroke="#0284c7"
                  stroke-width="1.4"
                />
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
            </g>

            <!-- 高繞／撤退向上虛線箭頭 -->
            <g v-if="seg.hasEscape">
              <path
                :d="`M ${seg.escapeX} ${seg.escapeBaseY - 4} Q ${
                  seg.escapeX + 6
                } ${seg.escapeBaseY - 22}, ${seg.escapeX + 18} ${
                  seg.escapeBaseY - 34
                }`"
                fill="none"
                stroke="#15803d"
                stroke-width="2"
                stroke-dasharray="4 2"
                stroke-linecap="round"
              />
              <polygon
                :points="`${seg.escapeX + 20},${seg.escapeBaseY - 36} ${
                  seg.escapeX + 12
                },${seg.escapeBaseY - 33} ${seg.escapeX + 18},${
                  seg.escapeBaseY - 27
                }`"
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
              :transform="`translate(${seg.midX}, ${
                seg.hazardStartY + hIdx * 19
              })`"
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

          <!-- 瀑布節點：固定點圖示、圓滑垂降虛線、極簡資訊與瀑底狀態 -->
          <g v-for="wf in page.waterfalls" :key="'wf-' + pIdx + '-' + wf.wfNum">
            <!-- 圓滑垂降虛線（僅在勾選垂降或技術確保時繪製） -->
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
                },${wf.rappelEndY - 5} ${wf.rappelEndX + 3.5},${
                  wf.rappelEndY - 5
                }`"
                fill="#ea580c"
              />
            </g>

            <!-- 崖頂固定點圖示（直接立在曲線上） -->
            <g :transform="`translate(${wf.anchorX}, ${wf.anchorY})`">
              <!-- 天然・繞樹：小綠樹 -->
              <g v-if="wf.anchorIcon === 'tree'">
                <rect
                  x="-2"
                  y="-11"
                  width="4"
                  height="11"
                  rx="1"
                  fill="#78350f"
                />
                <circle cx="0" cy="-16" r="7" fill="#4d7c0f" />
                <circle cx="-4" cy="-13" r="4.8" fill="#65a30d" />
                <circle cx="4" cy="-13" r="4.8" fill="#84cc16" />
              </g>

              <!-- 人工・雙點：∞ 雙環符號 -->
              <g v-else-if="wf.anchorIcon === 'double-bolt'">
                <circle
                  cx="-4.2"
                  cy="-7"
                  r="3.6"
                  fill="#ffffff"
                  stroke="#0284c7"
                  stroke-width="2"
                />
                <circle
                  cx="4.2"
                  cy="-7"
                  r="3.6"
                  fill="#ffffff"
                  stroke="#0284c7"
                  stroke-width="2"
                />
              </g>

              <!-- 人工・單點：單圓環 -->
              <g v-else-if="wf.anchorIcon === 'single-bolt'">
                <circle
                  cx="0"
                  cy="-7"
                  r="4.2"
                  fill="#ffffff"
                  stroke="#0284c7"
                  stroke-width="2"
                />
                <circle cx="0" cy="-7" r="1.4" fill="#0284c7" />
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

            <!-- 瀑布右上極簡資訊列 -->
            <g :transform="`translate(${wf.infoX}, ${wf.infoY})`">
              <text
                x="0"
                y="0"
                fill="#0f172a"
                font-size="14"
                font-weight="800"
                font-family="sans-serif"
              >
                W{{ wf.wfNum }} · {{ wf.height }}m
                <tspan
                  v-if="wf.sideShort"
                  fill="#0369a1"
                  font-size="12.5"
                  font-weight="700"
                >
                  ({{ wf.sideShort }})
                </tspan>
                <tspan
                  v-if="wf.shapeLabel"
                  fill="#64748b"
                  font-size="11"
                  font-weight="600"
                >
                  {{ wf.shapeLabel }}
                </tspan>
              </text>

              <text
                x="0"
                y="17"
                :fill="
                  wf.anchorCategory === 'natural'
                    ? '#15803d'
                    : wf.anchorCategory === 'artificial'
                      ? '#0369a1'
                      : '#64748b'
                "
                font-size="11"
                font-weight="700"
                font-family="sans-serif"
              >
                {{ wf.anchorSubText }}
                <tspan v-if="wf.techText" fill="#7c3aed" font-weight="600">
                  {{ wf.techText }}
                </tspan>
              </text>

              <text
                v-if="wf.note"
                x="0"
                y="33"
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
              :transform="`translate(${wf.baseCenterX}, ${
                wf.baseHazardY + bhIdx * 19
              })`"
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
        </svg>
      </div>
    </div>
  </section>
</template>

<script setup>
import { computed, onBeforeUnmount, onBeforeUpdate, onMounted, ref } from "vue";

const props = defineProps({
  routeInfo: {
    type: Object,
    required: true
  },
  stats: {
    type: Object,
    required: true
  },
  items: {
    type: Array,
    required: true
  }
});

const canvasCardRef = ref(null);
const containerWidth = ref(1120);
const svgRefs = ref([]);
let resizeObserver = null;

// 每次重新渲染前清空舊的 SVG DOM 參考，避免頁數減少後殘留無效參考
onBeforeUpdate(() => {
  svgRefs.value = [];
});

/**
 * 監聽外層容器寬度變化，供響應式圖紙尺寸與換頁門檻計算使用
 */
onMounted(() => {
  if (!canvasCardRef.value) return;
  containerWidth.value = canvasCardRef.value.clientWidth || 1120;

  if (typeof ResizeObserver !== "undefined") {
    resizeObserver = new ResizeObserver((entries) => {
      const w = entries[0]?.contentRect?.width;
      if (w && w > 0) {
        containerWidth.value = Math.round(w);
      }
    });
    resizeObserver.observe(canvasCardRef.value);
  }
});

onBeforeUnmount(() => {
  if (resizeObserver) {
    resizeObserver.disconnect();
    resizeObserver = null;
  }
});

// 路段長度 1~5 級對應的像素寬度（最小為 1 級，不再出現 0 寬度）
const SEGMENT_WIDTH_STEPS = [0, 76, 118, 165, 220, 280];

const WATER_DEPTH_MAP = {
  dry: { label: "", depthPx: 0, fill: "#bae6fd", opacity: 0 },
  knee: { label: "及膝～及腰", depthPx: 11, fill: "#bae6fd", opacity: 0.55 },
  swim: { label: "深潭", depthPx: 22, fill: "#38bdf8", opacity: 0.52 }
};

const SHAPE_LABEL_MAP = {
  vertical: "",
  overhang: "懸空",
  sloped: "斜瀑",
  stepped: "階梯"
};

const SIDE_SHORT_MAP = {
  左岸: "左",
  右岸: "右",
  中間: "中"
};

// 路況名稱對應到向量圖示代號
const TERRAIN_ICON_MAP = {
  巨石區: "boulder",
  跳水: "jump",
  深潭游泳: "swim",
  平溪涉水: "water",
  滑瀑: "slide",
  徒手下攀: "downclimb",
  狹窄峽谷: "narrow",
  架繩橫渡: "traverse",
  支流匯入: "tributary"
};

/**
 * 記錄各分頁 SVG 的 DOM 參考，供匯出 PNG 使用
 */
function setSvgRef(el, index) {
  if (el) {
    svgRefs.value[index] = el;
  }
}

/**
 * 依目前畫面寬度計算響應式圖紙尺寸與換頁邊界
 * - 電腦寬螢幕：單張寬 1120px、高度容納到 780px，避免太早換頁留白
 * - 平板／中型視窗：單張寬 880px，維持字體清晰
 * - 手機窄螢幕：單張寬 640px，自動提早換頁讓文字不會縮太小
 */
const sheetConfig = computed(() => {
  if (containerWidth.value >= 960) {
    return {
      pageWidth: 1120,
      startX: 46,
      maxDrawX: 1020,
      maxDrawY: 780
    };
  }
  if (containerWidth.value >= 700) {
    return {
      pageWidth: 880,
      startX: 42,
      maxDrawX: 790,
      maxDrawY: 740
    };
  }
  return {
    pageWidth: 640,
    startX: 38,
    maxDrawX: 560,
    maxDrawY: 760
  };
});

/**
 * 過濾掉使用者暫時隱藏的節點，只保留要繪製的項目
 */
const visibleItems = computed(() =>
  (props.items || []).filter((item) => !item.hidden)
);

const visibleItemsCount = computed(() => visibleItems.value.length);

/**
 * 估算危險標籤的膠囊寬度，避免中文字溢出圓角框
 */
function buildHazardPills(hazards = []) {
  return hazards.map((label) => ({
    label,
    width: Math.max(62, label.length * 12 + 24)
  }));
}

/**
 * 將路段長度等級（1~5）轉為水平繪圖像素寬度
 */
function getSegmentWidthPx(lengthLevel) {
  const idx = Math.max(1, Math.min(5, Number(lengthLevel) || 1));
  return SEGMENT_WIDTH_STEPS[idx];
}

/**
 * 根據固定點設定回傳崖頂要繪製的向量圖示種類
 * - 天然固定點（不論繞樹或繩環）統一使用 "tree" 小樹圖示，實際架設方式由下方文字區分
 * - 人工固定點依單點／雙點分別回傳單環或雙環圖示
 * - 無固定點回傳 "none"
 */
function resolveAnchorIcon(wf) {
  if (wf.anchorCategory === "none") return "none";
  if (wf.anchorCategory === "natural") return "tree";
  return wf.anchorDetail === "單點" ? "single-bolt" : "double-bolt";
}

/**
 * 組合瀑布簡潔固定點文字（岸別已在第一行括弧標示，這裡不重複）
 */
function formatAnchorSubText(wf) {
  if (wf.anchorCategory === "none") return "無固定點";
  if (wf.anchorCategory === "natural") {
    return `天然·${wf.anchorDetail || "繞樹"}`;
  }
  return `人工${wf.anchorDetail || "雙點"}`;
}

/**
 * 產生平滑水潭凹槽與水波紋的 SVG 路徑
 */
function createWaterPoolGraphic(x1, y1, x2, y2, waterCfg) {
  const midX = (x1 + x2) / 2;
  const maxY = Math.max(y1, y2);
  const bottomY = maxY + waterCfg.depthPx;
  const basinPath = `M ${x1} ${y1} Q ${midX} ${bottomY + 6}, ${x2} ${y2} Z`;

  // 繪製水潭中央柔和雙波紋
  const span = Math.max(18, (x2 - x1) * 0.56);
  const wx1 = midX - span / 2;
  const wy = maxY + Math.min(6, waterCfg.depthPx * 0.32);
  const q = span / 4;
  const wavePath = `M ${wx1} ${wy} Q ${wx1 + q} ${wy - 2.5}, ${
    wx1 + q * 2
  } ${wy} T ${wx1 + q * 4} ${wy}`;

  return {
    basinPath,
    wavePath,
    fill: waterCfg.fill,
    opacity: waterCfg.opacity
  };
}

/**
 * 建立一張新圖紙的空白草稿
 */
function createPageDraft(pageIndex, cfg) {
  const startY = pageIndex === 0 ? 148 : 102;
  const hasPrev = pageIndex > 0;
  const startX = cfg.startX;
  const curX = hasPrev ? startX + 34 : startX;
  const pathCommands = hasPrev
    ? [`M ${startX} ${startY}`, `L ${curX} ${startY}`]
    : [`M ${startX} ${startY}`];

  return {
    pageIndex,
    width: cfg.pageWidth,
    startX,
    startY,
    curX,
    curY: startY,
    maxBottomY: startY + 120,
    hasPrev,
    hasNext: false,
    nodeCount: 0,
    pathCommands,
    pools: [],
    segmentItems: [],
    waterfalls: []
  };
}

/**
 * 結算單張圖紙的最終高度與路徑資料
 */
function finalizePage(draft, hasNext) {
  draft.hasNext = hasNext;
  const height = Math.max(360, Math.ceil(draft.maxBottomY + 34));

  return {
    width: draft.width,
    height,
    startX: draft.startX,
    startY: draft.startY,
    endX: draft.curX,
    endY: draft.curY,
    hasPrev: draft.hasPrev,
    hasNext: draft.hasNext,
    profilePath: draft.pathCommands.join(" "),
    pools: draft.pools,
    segmentItems: draft.segmentItems,
    waterfalls: draft.waterfalls
  };
}

/**
 * 將路段的所有路況選項轉為排列整齊的向量圖示陣列
 * 若同時有水深達「深潭」且未勾選深潭游泳／跳水，會自動補上水波圖示強化視覺
 */
function buildSegmentIcons(seg, midX, midY) {
  const icons = [];
  (seg.terrains || []).forEach((t) => {
    const kind = TERRAIN_ICON_MAP[t];
    if (!kind) return;
    icons.push({
      kind,
      badge: t === "跳水" && seg.jumpHeight ? `${seg.jumpHeight}m` : ""
    });
  });

  // 即使沒特別勾地形，只要水深選到深潭也放上泳池波紋圖示
  if (
    seg.waterDepth === "swim" &&
    !icons.some((ic) => ic.kind === "swim" || ic.kind === "jump")
  ) {
    icons.push({ kind: "swim", badge: "" });
  }

  const spacing = 30;
  const totalW = Math.max(0, (icons.length - 1) * spacing);
  return icons.map((ic, idx) => ({
    ...ic,
    x: midX - totalW / 2 + idx * spacing,
    y: midY - 14
  }));
}

/**
 * 核心自動排版與分頁引擎：
 * 依序走訪所有未隱藏的「路段」與「瀑布」，用圓滑貝茲曲線銜接，
 * 僅在真正超出單張寬度或最大垂直空間時才換到下一張圖紙。
 */
const pages = computed(() => {
  const list = visibleItems.value;
  if (list.length === 0) return [];

  const cfg = sheetConfig.value;
  const finishedPages = [];
  let current = createPageDraft(0, cfg);
  let wfCounter = 0;

  /**
   * 內部輔助函式：結算當前圖紙並開啟下一張新圖紙
   */
  function turnToNextPage() {
    finishedPages.push(finalizePage(current, true));
    current = createPageDraft(finishedPages.length, cfg);
  }

  list.forEach((item) => {
    // ===== 分支 A：繪製「路段」 =====
    if (item.type === "segment") {
      const segW = getSegmentWidthPx(item.lengthLevel);
      const hasSlide = (item.terrains || []).includes("滑瀑");
      const hasDownclimb = (item.terrains || []).includes("徒手下攀");
      const hasEscape = (item.terrains || []).includes("高繞／撤退點");
      const dy = hasSlide ? 30 : hasDownclimb ? 24 : 8;

      if (
        current.nodeCount > 0 &&
        (current.curX + segW > cfg.maxDrawX || current.curY + dy > cfg.maxDrawY)
      ) {
        turnToNextPage();
      }

      const x0 = current.curX;
      const y0 = current.curY;
      const x1 = x0 + segW;
      const y1 = y0 + dy;

      // 依地形繪製圓滑曲線
      if (hasDownclimb) {
        // 兩段平滑小階梯，維持圓潤手感
        const xm = x0 + segW * 0.5;
        const ym = y0 + dy * 0.5;
        current.pathCommands.push(
          `C ${x0 + segW * 0.25} ${y0}, ${x0 + segW * 0.25} ${ym}, ${xm} ${ym}`
        );
        current.pathCommands.push(
          `C ${x0 + segW * 0.75} ${ym}, ${x0 + segW * 0.75} ${y1}, ${x1} ${y1}`
        );
      } else {
        // 柔和 S 型過渡曲線（滑瀑與一般溪床皆極為滑順）
        current.pathCommands.push(
          `C ${x0 + segW * 0.4} ${y0}, ${x0 + segW * 0.6} ${y1}, ${x1} ${y1}`
        );
      }

      const waterCfg = WATER_DEPTH_MAP[item.waterDepth] || WATER_DEPTH_MAP.dry;
      if (waterCfg.depthPx > 0) {
        const px1 = x0 + segW * 0.14;
        const px2 = x0 + segW * 0.86;
        const py1 = y0 + dy * 0.14;
        const py2 = y0 + dy * 0.86;
        current.pools.push(
          createWaterPoolGraphic(px1, py1, px2, py2, waterCfg)
        );
      }

      const midX = (x0 + x1) / 2;
      const midY = (y0 + y1) / 2;
      const icons = buildSegmentIcons(item, midX, midY);

      // 只在文字有補充意義時顯示精簡副標（避免圖示與文字過度重複）
      const subParts = [];
      if (item.terrains.length > 0) {
        subParts.push(
          item.terrains
            .filter((t) => t !== "高繞／撤退點")
            .map((t) =>
              t === "跳水" && item.jumpHeight ? `跳水${item.jumpHeight}m` : t
            )
            .join("・")
        );
      }
      if (waterCfg.label) {
        subParts.push(waterCfg.label);
      }
      const subText = subParts.filter(Boolean).join("｜");

      const hazardPills = buildHazardPills(item.hazards);
      const baseY = Math.max(y0, y1) + waterCfg.depthPx;
      const labelY = baseY + 18;
      const hazardStartY = subText ? labelY + 18 : baseY + 18;
      const noteY = hazardStartY + hazardPills.length * 19 + 4;
      const usedBottomY = noteY + (item.note ? 16 : 6);
      if (usedBottomY > current.maxBottomY) current.maxBottomY = usedBottomY;

      current.segmentItems.push({
        midX,
        icons,
        subText,
        labelY,
        hazards: hazardPills,
        hazardStartY,
        note: item.note,
        noteY,
        hasEscape,
        escapeSide: SIDE_SHORT_MAP[item.escapeSide] || "左",
        escapeX: Math.max(x0 + 12, x1 - 44),
        escapeBaseY: y1
      });

      current.curX = x1;
      current.curY = y1;
      current.nodeCount += 1;
      return;
    }

    // ===== 分支 B：繪製「瀑布」 =====
    wfCounter += 1;
    const heightMeters = Math.max(1, Number(item.height) || 1);
    // 平衡瀑高縮放（48px ~ 132px），確保 6~8 座瀑布能完整運用單張紙面
    const dropPx = Math.max(48, Math.min(132, 34 + heightMeters * 2.6));
    const dropDx =
      item.shape === "sloped"
        ? 74
        : item.shape === "stepped"
          ? 68
          : item.shape === "overhang"
            ? 38
            : 46;

    const hasBaseDetails =
      item.baseWaterDepth !== "dry" || (item.baseHazards?.length || 0) > 0;
    const landingW = hasBaseDetails ? 58 : 26;
    const neededRightSpace = Math.max(dropDx + landingW, dropDx + 135);

    if (
      current.nodeCount > 0 &&
      (current.curX + neededRightSpace > cfg.maxDrawX ||
        current.curY + dropPx > cfg.maxDrawY)
    ) {
      turnToNextPage();
    }

    const lipX = current.curX;
    const lipY = current.curY;
    const dropEndX = lipX + dropDx;
    const dropEndY = lipY + dropPx;

    // 繪製圓滑瀑布曲線（仿手繪 S 曲線）
    if (item.shape === "overhang") {
      current.pathCommands.push(
        `C ${lipX + 26} ${lipY}, ${lipX + 4} ${lipY + dropPx * 0.62}, ${
          dropEndX
        } ${dropEndY}`
      );
    } else if (item.shape === "stepped") {
      const midX = lipX + dropDx * 0.5;
      const midY = lipY + dropPx * 0.48;
      current.pathCommands.push(
        `C ${lipX + dropDx * 0.28} ${lipY}, ${lipX + dropDx * 0.22} ${midY}, ${
          midX
        } ${midY}`
      );
      current.pathCommands.push(
        `C ${lipX + dropDx * 0.78} ${midY}, ${lipX + dropDx * 0.72} ${
          dropEndY
        }, ${dropEndX} ${dropEndY}`
      );
    } else {
      // 垂直壁與斜瀑皆採用圓滑平切進出的 S 曲線
      current.pathCommands.push(
        `C ${lipX + dropDx * 0.56} ${lipY}, ${lipX + dropDx * 0.44} ${
          dropEndY
        }, ${dropEndX} ${dropEndY}`
      );
    }

    // 瀑底小段平緩收尾（預留水潭與標籤空間）
    const baseEndX = dropEndX + landingW;
    current.pathCommands.push(`L ${baseEndX} ${dropEndY}`);

    const baseWaterCfg =
      WATER_DEPTH_MAP[item.baseWaterDepth] || WATER_DEPTH_MAP.dry;
    if (baseWaterCfg.depthPx > 0) {
      current.pools.push(
        createWaterPoolGraphic(
          dropEndX - 4,
          dropEndY,
          baseEndX,
          dropEndY,
          baseWaterCfg
        )
      );
    }

    // 垂降虛線順著瀑布右側微彎落下
    const rStartX = lipX + 18;
    const rStartY = lipY + 2;
    const rEndX = dropEndX + 8;
    const rEndY = dropEndY - 5;
    const rappelPath = `M ${rStartX} ${rStartY} C ${
      rStartX + dropDx * 0.45
    } ${rStartY + 8}, ${rEndX - 6} ${rEndY - 12}, ${rEndX} ${rEndY}`;

    const baseHazards = buildHazardPills(item.baseHazards);
    const baseLabelY = dropEndY + baseWaterCfg.depthPx + 18;
    const baseHazardY = baseLabelY + (baseWaterCfg.label ? 18 : 4);
    const wfBottomY = baseHazardY + baseHazards.length * 19 + 8;
    if (wfBottomY > current.maxBottomY) current.maxBottomY = wfBottomY;

    const showRappelLine = (item.techTags || []).includes("垂降");
    const sideShort =
      item.anchorCategory === "none"
        ? ""
        : SIDE_SHORT_MAP[item.anchorSide] || "";

    current.waterfalls.push({
      wfNum: wfCounter,
      height: heightMeters,
      shapeLabel: SHAPE_LABEL_MAP[item.shape] || "",
      anchorCategory: item.anchorCategory,
      anchorIcon: resolveAnchorIcon(item),
      anchorX: lipX + 10,
      anchorY: lipY,
      sideShort,
      anchorSubText: formatAnchorSubText(item),
      techText: (item.techTags || []).join(" / "),
      note: item.note,
      showRappelLine,
      rappelPath,
      rappelEndX: rEndX,
      rappelEndY: rEndY,
      infoX: lipX + Math.max(30, dropDx * 0.52) + 8,
      infoY: lipY + 4,
      baseCenterX: dropEndX + landingW / 2,
      baseWaterText: baseWaterCfg.label,
      baseLabelY,
      baseHazards,
      baseHazardY
    });

    current.curX = baseEndX;
    current.curY = dropEndY;
    current.nodeCount += 1;
  });

  finishedPages.push(finalizePage(current, false));
  return finishedPages;
});

/**
 * 將指定頁碼的 SVG 轉成 2 倍高解析 PNG 並下載
 */
function exportSinglePageAsPng(pageIndex) {
  return new Promise((resolve) => {
    const svgEl = svgRefs.value[pageIndex];
    const pageData = pages.value[pageIndex];
    if (!svgEl || !pageData) {
      resolve();
      return;
    }

    const serializer = new XMLSerializer();
    const svgString = serializer.serializeToString(svgEl);
    const svgBlob = new Blob([svgString], {
      type: "image/svg+xml;charset=utf-8"
    });
    const url = URL.createObjectURL(svgBlob);

    const img = new Image();
    img.onload = () => {
      const scale = 2;
      const canvas = document.createElement("canvas");
      canvas.width = pageData.width * scale;
      canvas.height = pageData.height * scale;

      const ctx = canvas.getContext("2d");
      ctx.scale(scale, scale);
      ctx.fillStyle = "#fdfdf9";
      ctx.fillRect(0, 0, pageData.width, pageData.height);
      ctx.drawImage(img, 0, 0, pageData.width, pageData.height);

      URL.revokeObjectURL(url);

      const pngUrl = canvas.toDataURL("image/png");
      const link = document.createElement("a");
      const safeName = (props.routeInfo.name || "canyon-topo").trim();
      const suffix = pages.value.length > 1 ? `-P${pageIndex + 1}` : "";
      link.download = `${safeName}-TOPO${suffix}.png`;
      link.href = pngUrl;
      link.click();
      resolve();
    };

    img.onerror = () => {
      URL.revokeObjectURL(url);
      resolve();
    };

    img.src = url;
  });
}

/**
 * 依序匯出所有分頁圖紙為獨立 PNG（加入短暫延遲避免瀏覽器阻擋多檔下載）
 */
async function exportAllPagesAsPng() {
  for (let i = 0; i < pages.value.length; i++) {
    await exportSinglePageAsPng(i);
    if (i < pages.value.length - 1) {
      await new Promise((r) => setTimeout(r, 250));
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
