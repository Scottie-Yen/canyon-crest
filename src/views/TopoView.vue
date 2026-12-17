<template>
  <div class="topo-page">
    <!-- 頂部標題列（JSON 讀取／儲存已移至右側固定浮動功能列） -->
    <header class="topo-header">
      <h1 class="page-title">溪降 TOPO 剖面圖產生器</h1>
      <p class="page-subtitle">
        自由堆疊「路段」與「瀑布」節點，並可隨時隱藏或調整順序，下方即時產出分頁
        TOPO 圖紙
      </p>
    </header>

    <!-- 1. 路線標頭與自動繩長計算 -->
    <section class="panel-card">
      <div class="route-meta-grid">
        <label class="field-item">
          <span class="field-label">路線名稱</span>
          <input
            v-model="routeInfo.name"
            type="text"
            class="text-input"
            placeholder="例如：高義瀑布群"
          />
        </label>

        <label class="field-item field-wide">
          <span class="field-label">路線備註（交通／水位／撤退說明）</span>
          <input
            v-model="routeInfo.note"
            type="text"
            class="text-input"
            placeholder="例如：北橫台7線停車，豐水期注意瀑底迴流"
          />
        </label>
      </div>

      <!-- 精簡核心統計列 -->
      <div class="summary-bar">
        <div class="stat-chips">
          <div class="stat-chip">
            <span class="stat-label">顯示中瀑布數</span>
            <strong class="stat-value">{{ stats.waterfallCount }} 座</strong>
          </div>
          <div class="stat-chip">
            <span class="stat-label">最長單段垂降</span>
            <strong class="stat-value">{{ stats.maxDrop }} m</strong>
          </div>
          <div class="stat-chip highlight">
            <span class="stat-label">建議總繩長（最高瀑 × 3）</span>
            <strong class="stat-value">{{ stats.suggestedRope }} m</strong>
          </div>
        </div>
      </div>
    </section>

    <!-- 2. 路線樹狀結構編輯區（新增路段／瀑布移至最上方） -->
    <section class="panel-card">
      <div class="tree-toolbar">
        <div class="tree-toolbar-left">
          <h2 class="section-title">路線樹狀結構編輯</h2>
          <div class="add-buttons">
            <button
              type="button"
              class="btn-add-segment"
              @click="addSegmentNode"
            >
              ＋ 新增路段
            </button>
            <button
              type="button"
              class="btn-add-waterfall"
              @click="addWaterfallNode"
            >
              ＋ 新增瀑布
            </button>
          </div>
        </div>

        <div class="tree-toolbar-actions">
          <button type="button" class="btn-mini" @click="setAllExpanded(true)">
            全部展開
          </button>
          <button type="button" class="btn-mini" @click="setAllExpanded(false)">
            全部收合
          </button>
        </div>
      </div>

      <!-- 自由排序的「路段」與「瀑布」節點清單 -->
      <div class="nodes-list">
        <div
          v-for="(item, idx) in items"
          :key="item.id"
          :class="[
            'route-node',
            item.type === 'waterfall' ? 'is-waterfall' : 'is-segment',
            { 'is-hidden': item.hidden }
          ]"
        >
          <!-- 節點標題列 -->
          <div
            class="node-header clickable"
            @click="item.expanded = !item.expanded"
          >
            <div class="node-title-group">
              <span
                :class="
                  item.type === 'waterfall'
                    ? 'badge-waterfall'
                    : 'badge-segment'
                "
              >
                {{
                  item.type === "waterfall"
                    ? item.hidden
                      ? "瀑布"
                      : `瀑布 W${waterfallNumberMap[item.id]}`
                    : "路段"
                }}
              </span>

              <strong
                v-if="item.type === 'waterfall'"
                class="wf-height-preview"
              >
                {{ item.height || 0 }} m
              </strong>

              <span v-if="item.hidden" class="badge-hidden">已暫時隱藏</span>

              <span class="node-summary">
                {{
                  item.type === "waterfall"
                    ? summarizeWaterfall(item)
                    : summarizeSegment(item)
                }}
              </span>
            </div>

            <!-- 每個節點獨立控制：暫時隱藏、上移、下移、刪除 -->
            <div class="node-ops" @click.stop>
              <button
                type="button"
                :class="['btn-hide-toggle', { active: item.hidden }]"
                :title="item.hidden ? '恢復顯示於 TOPO 圖' : '暫時隱藏此節點'"
                @click="toggleItemHidden(item)"
              >
                {{ item.hidden ? "顯示" : "隱藏" }}
              </button>
              <button
                type="button"
                class="btn-icon"
                title="往上移"
                :disabled="idx === 0"
                @click="moveItem(idx, -1)"
              >
                ↑
              </button>
              <button
                type="button"
                class="btn-icon"
                title="往下移"
                :disabled="idx === items.length - 1"
                @click="moveItem(idx, 1)"
              >
                ↓
              </button>
              <button
                type="button"
                class="btn-icon danger-icon"
                title="刪除此節點"
                :disabled="items.length <= 1"
                @click="removeItem(idx)"
              >
                ✕
              </button>
              <span
                class="collapse-arrow"
                @click="item.expanded = !item.expanded"
              >
                {{ item.expanded ? "▲" : "▼" }}
              </span>
            </div>
          </div>

          <!-- ===== A. 路段編輯內容 ===== -->
          <div
            v-if="item.expanded && item.type === 'segment'"
            class="node-body"
          >
            <!-- 路段長度滑桿：1~5 級，最少仍保留基本寬度 -->
            <div class="length-slider-row">
              <span class="field-label">
                圖面寬度：<strong>{{
                  getLengthLabel(item.lengthLevel)
                }}</strong>
              </span>
              <input
                v-model.number="item.lengthLevel"
                type="range"
                min="1"
                max="5"
                step="1"
                class="range-input"
              />
            </div>

            <div class="field-block">
              <span class="field-label"
                >路況選擇（可複選，圖面自動以圖示呈現）</span
              >
              <div class="chip-group">
                <button
                  v-for="opt in TERRAIN_OPTIONS"
                  :key="item.id + '-t-' + opt"
                  type="button"
                  :class="[
                    'toggle-chip',
                    { active: item.terrains.includes(opt) }
                  ]"
                  @click="toggleArrayItem(item.terrains, opt)"
                >
                  {{ opt }}
                </button>
              </div>
            </div>

            <div class="inline-fields">
              <label class="field-item">
                <span class="field-label">水深</span>
                <select v-model="item.waterDepth" class="select-input">
                  <option
                    v-for="w in WATER_DEPTH_OPTIONS"
                    :key="w.value"
                    :value="w.value"
                  >
                    {{ w.label }}
                  </option>
                </select>
              </label>

              <label v-if="item.terrains.includes('跳水')" class="field-item">
                <span class="field-label">跳水高度 (m)</span>
                <input
                  v-model="item.jumpHeight"
                  type="number"
                  min="1"
                  class="text-input small-num"
                  placeholder="例如 3"
                />
              </label>

              <label
                v-if="item.terrains.includes('高繞／撤退點')"
                class="field-item"
              >
                <span class="field-label">撤退岸別</span>
                <select v-model="item.escapeSide" class="select-input">
                  <option value="左岸">左岸</option>
                  <option value="右岸">右岸</option>
                </select>
              </label>
            </div>

            <div class="field-block">
              <span class="field-label danger-label"
                >危險地形標示（可複選）</span
              >
              <div class="chip-group">
                <button
                  v-for="hz in HAZARD_OPTIONS"
                  :key="item.id + '-h-' + hz"
                  type="button"
                  :class="[
                    'toggle-chip danger',
                    { active: item.hazards.includes(hz) }
                  ]"
                  @click="toggleArrayItem(item.hazards, hz)"
                >
                  ⚠ {{ hz }}
                </button>
              </div>
            </div>

            <label class="field-item">
              <span class="field-label">補充備註</span>
              <input
                v-model="item.note"
                type="text"
                class="text-input"
                placeholder="例如：巨石偏滑、右岸有獵徑可撤退"
              />
            </label>
          </div>

          <!-- ===== B. 瀑布編輯內容 ===== -->
          <div
            v-if="item.expanded && item.type === 'waterfall'"
            class="node-body"
          >
            <div class="inline-fields">
              <label class="field-item">
                <span class="field-label">瀑布高度 (m)</span>
                <input
                  v-model.number="item.height"
                  type="number"
                  min="1"
                  max="300"
                  class="text-input small-num"
                />
              </label>

              <label class="field-item">
                <span class="field-label">瀑布型態</span>
                <select v-model="item.shape" class="select-input">
                  <option value="vertical">垂直壁</option>
                  <option value="vertical">些許植被</option>
                  <option value="overhang">懸空瀑</option>
                  <option value="sloped">斜瀑</option>
                  <option value="stepped">多段階梯</option>
                </select>
              </label>

              <label class="field-item">
                <span class="field-label">固定點類型</span>
                <select
                  v-model="item.anchorCategory"
                  class="select-input"
                  @change="handleAnchorCategoryChange(item)"
                >
                  <option value="artificial">人工固定點</option>
                  <option value="natural">天然固定點</option>
                  <option value="none">無</option>
                </select>
              </label>

              <label v-if="item.anchorCategory !== 'none'" class="field-item">
                <span class="field-label">固定點岸別（面朝下游）</span>
                <select v-model="item.anchorSide" class="select-input">
                  <option value="左岸">左岸</option>
                  <option value="右岸">右岸</option>
                  <option value="中間">中間</option>
                </select>
              </label>

              <!-- 動態欄位：人工顯示單點／雙點，天然顯示繞樹／繩環，無則隱藏 -->
              <label v-if="item.anchorCategory !== 'none'" class="field-item">
                <span class="field-label">
                  {{
                    item.anchorCategory === "natural" ? "架設方式" : "點位數量"
                  }}
                </span>
                <select v-model="item.anchorDetail" class="select-input">
                  <option
                    v-for="opt in getAnchorDetailOptions(item.anchorCategory)"
                    :key="opt"
                    :value="opt"
                  >
                    {{ opt }}
                  </option>
                </select>
              </label>
            </div>

            <div class="field-block">
              <span class="field-label">架站／垂降技術標註（可複選）</span>
              <div class="chip-group">
                <button
                  v-for="tag in TECH_TAG_OPTIONS"
                  :key="item.id + '-tech-' + tag"
                  type="button"
                  :class="[
                    'toggle-chip purple',
                    { active: item.techTags.includes(tag) }
                  ]"
                  @click="toggleArrayItem(item.techTags, tag)"
                >
                  {{ tag }}
                </button>
              </div>
            </div>

            <div class="base-status-box">
              <div class="inline-fields">
                <label class="field-item">
                  <span class="field-label">瀑底水深</span>
                  <select v-model="item.baseWaterDepth" class="select-input">
                    <option
                      v-for="w in WATER_DEPTH_OPTIONS"
                      :key="w.value"
                      :value="w.value"
                    >
                      {{ w.label }}
                    </option>
                  </select>
                </label>

                <label class="field-item field-wide">
                  <span class="field-label">瀑布備註</span>
                  <input
                    v-model="item.note"
                    type="text"
                    class="text-input"
                    placeholder="例如：中段有銳利岩角需加護繩套"
                  />
                </label>
              </div>

              <div class="field-block">
                <span class="field-label danger-label">
                  瀑底危險標示（可複選）
                </span>
                <div class="chip-group">
                  <button
                    v-for="hz in HAZARD_OPTIONS"
                    :key="item.id + '-bhz-' + hz"
                    type="button"
                    :class="[
                      'toggle-chip danger',
                      { active: item.baseHazards.includes(hz) }
                    ]"
                    @click="toggleArrayItem(item.baseHazards, hz)"
                  >
                    ⚠ {{ hz }}
                  </button>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    </section>

    <!-- 3. 下方全寬自動分頁 TOPO 圖紙 -->
    <TopoCanvas :route-info="routeInfo" :stats="stats" :items="items" />

    <!-- 4. 右側固定垂直置中功能列（手機版自動改為底部橫排） -->
    <aside class="floating-toolbar" aria-label="功能列">
      <!-- 1. 讀取專案 .json -->
      <label class="toolbar-btn toolbar-import">
        <svg
          class="toolbar-icon"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="2"
          stroke-linecap="round"
          stroke-linejoin="round"
        >
          <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
          <polyline points="17 8 12 3 7 8" />
          <line x1="12" y1="3" x2="12" y2="15" />
        </svg>
        <span class="mobile-label">讀取</span>
        <span class="toolbar-tooltip">讀取專案 .json</span>
        <input
          type="file"
          accept=".json,application/json"
          hidden
          @change="handleImportJson"
        />
      </label>

      <!-- 2. 儲存專案 .json -->
      <button
        type="button"
        class="toolbar-btn toolbar-save"
        @click="exportTopoJson"
      >
        <svg
          class="toolbar-icon"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="2"
          stroke-linecap="round"
          stroke-linejoin="round"
        >
          <path
            d="M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2z"
          />
          <polyline points="17 21 17 13 7 13 7 21" />
          <polyline points="7 3 7 8 15 8" />
        </svg>
        <span class="mobile-label">儲存</span>
        <span class="toolbar-tooltip">儲存專案 .json</span>
      </button>
    </aside>
  </div>
</template>

<script setup>
import { computed, reactive, ref } from "vue";
import TopoCanvas from "../components/TopoCanvas.vue";

// ===== 固定選項定義 =====
const TERRAIN_OPTIONS = [
  "平溪涉水",
  "巨石區",
  "徒手下攀",
  "滑瀑",
  "跳水",
  "深潭游泳",
  "狹窄峽谷",
  "架繩橫渡",
  "高繞／撤退點",
  "支流匯入"
];

const WATER_DEPTH_OPTIONS = [
  { value: "dry", label: "乾溪／腳踝" },
  { value: "knee", label: "及膝～及腰" },
  { value: "swim", label: "深潭" }
];

const HAZARD_OPTIONS = [
  "吸捲流",
  "迴流",
  "岩切",
  "水洞",
  "倒木卡點",
  "落石區",
  "強水壓"
];

const TECH_TAG_OPTIONS = [
  "垂降",
  "中繼站",
  "確保線",
  "偏離點",
  "導引垂降",
  "磨繩風險"
];

const LENGTH_LABELS = ["", "極短", "短", "中", "長", "極長"];

/**
 * 產生唯一節點識別碼，確保 Vue v-for 與拖移排序穩定
 */
function generateNodeId(prefix) {
  return `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
}

/**
 * 建立一筆「路段」節點物件（長度範圍 1~5，可獨立隱藏）
 */
function createSegmentNode(overrides = {}) {
  return {
    id: generateNodeId("seg"),
    type: "segment",
    hidden: false,
    expanded: true,
    lengthLevel: 2,
    terrains: [],
    waterDepth: "dry",
    hazards: [],
    jumpHeight: "",
    escapeSide: "左岸",
    note: "",
    ...overrides
  };
}

/**
 * 建立一筆「瀑布」節點物件（可獨立隱藏）
 */
function createWaterfallNode(height = 15, overrides = {}) {
  return {
    id: generateNodeId("wf"),
    type: "waterfall",
    hidden: false,
    expanded: true,
    height,
    shape: "vertical",
    anchorSide: "左岸",
    anchorCategory: "artificial",
    anchorDetail: "雙點",
    techTags: ["垂降"],
    baseWaterDepth: "dry",
    baseHazards: [],
    note: "",
    ...overrides
  };
}

// ===== 頁面核心響應式狀態 =====
const routeInfo = reactive({
  name: "",
  note: ""
});

// 預設提供一段入溪路段 ＋ 兩座瀑布 ＋ 一段瀑間路段，方便開啟後立即體驗
const items = ref([
  createSegmentNode({
    expanded: false,
    lengthLevel: 1,
    terrains: ["平溪涉水"]
  }),
  createWaterfallNode(15, { expanded: false }),
  createSegmentNode({ expanded: false, lengthLevel: 2, terrains: ["巨石區"] }),
  createWaterfallNode(20, {
    expanded: true,
    anchorCategory: "natural",
    anchorDetail: "繞樹",
    anchorSide: "右岸"
  })
]);

/**
 * 為目前所有「未隱藏」的瀑布計算連續編號（W1、W2...），讓編輯清單與圖紙編號完全一致
 */
const waterfallNumberMap = computed(() => {
  const map = {};
  let num = 0;
  items.value.forEach((item) => {
    if (item.type === "waterfall" && !item.hidden) {
      num += 1;
      map[item.id] = num;
    }
  });
  return map;
});

/**
 * 即時計算所有「未隱藏」瀑布的核心統計：瀑布數、最長單段垂降、建議總繩長（最高瀑 × 3）
 */
const stats = computed(() => {
  const activeWaterfalls = items.value.filter(
    (item) => item.type === "waterfall" && !item.hidden
  );
  const heights = activeWaterfalls.map((w) =>
    Math.max(0, Number(w.height) || 0)
  );
  const maxDrop = heights.length > 0 ? Math.max(...heights) : 0;

  return {
    waterfallCount: activeWaterfalls.length,
    maxDrop,
    suggestedRope: maxDrop * 3
  };
});

/**
 * 在路線結尾新增一筆「路段」節點並自動展開以便編輯
 */
function addSegmentNode() {
  items.value.push(createSegmentNode({ expanded: true, lengthLevel: 2 }));
}

/**
 * 在路線結尾新增一筆「瀑布」節點並自動展開以便編輯
 */
function addWaterfallNode() {
  items.value.push(createWaterfallNode(15, { expanded: true }));
}

/**
 * 切換指定節點的「暫時隱藏」狀態（隱藏時自動收合以保持編輯畫面清爽）
 */
function toggleItemHidden(item) {
  item.hidden = !item.hidden;
  if (item.hidden) {
    item.expanded = false;
  }
}

/**
 * 上下調整任意路段或瀑布節點的順序（direction 為 -1 上移，+1 下移）
 */
function moveItem(index, direction) {
  const targetIndex = index + direction;
  if (targetIndex < 0 || targetIndex >= items.value.length) return;
  const list = items.value;
  const temp = list[index];
  list[index] = list[targetIndex];
  list[targetIndex] = temp;
}

/**
 * 刪除指定索引的節點（至少保留 1 筆避免列表全空）
 */
function removeItem(index) {
  if (items.value.length <= 1) return;
  items.value.splice(index, 1);
}

/**
 * 一鍵展開或收合清單中所有節點
 */
function setAllExpanded(expanded) {
  items.value.forEach((item) => {
    item.expanded = expanded;
  });
}

/**
 * 依固定點類型回傳對應的動態細項選項
 * - 人工固定點：單點、雙點
 * - 天然固定點：繞樹、繩環
 */
function getAnchorDetailOptions(category) {
  if (category === "natural") {
    return ["繞樹", "繩環"];
  }
  return ["單點", "雙點"];
}

/**
 * 切換固定點類型時自動重設對應的細項欄位，避免殘留不相符的舊值
 */
function handleAnchorCategoryChange(wf) {
  if (wf.anchorCategory === "none") {
    wf.anchorDetail = "";
    return;
  }
  const options = getAnchorDetailOptions(wf.anchorCategory);
  if (!options.includes(wf.anchorDetail)) {
    wf.anchorDetail = options[0];
  }
}

/**
 * 依路段寬度等級（1~5）回傳中文寬度說明
 */
function getLengthLabel(level) {
  const idx = Math.max(1, Math.min(5, Number(level) || 1));
  return LENGTH_LABELS[idx];
}

/**
 * 通用複選標籤切換：已存在就移除，不存在就加入
 */
function toggleArrayItem(arr, value) {
  const idx = arr.indexOf(value);
  if (idx >= 0) {
    arr.splice(idx, 1);
  } else {
    arr.push(value);
  }
}

/**
 * 產生瀑布收合列上的簡短摘要（固定點 ＋ 瀑底危險）
 */
function summarizeWaterfall(wf) {
  let anchorSummary = "無固定點";
  if (wf.anchorCategory === "artificial") {
    anchorSummary = `${wf.anchorSide}・人工${wf.anchorDetail || "雙點"}`;
  } else if (wf.anchorCategory === "natural") {
    anchorSummary = `${wf.anchorSide}・天然(${wf.anchorDetail || "繞樹"})`;
  }
  const hazardText =
    wf.baseHazards.length > 0 ? ` ｜ ⚠ ${wf.baseHazards.join("、")}` : "";
  return `${anchorSummary}${hazardText}`;
}

/**
 * 產生路段收合列上的簡短摘要（寬度等級 ＋ 路況 ＋ 危險）
 */
function summarizeSegment(seg) {
  const lengthTag = getLengthLabel(seg.lengthLevel);
  const terrainText =
    seg.terrains.length > 0 ? seg.terrains.join("、") : "一般溪床";
  const hazardText =
    seg.hazards.length > 0 ? ` ｜ ⚠ ${seg.hazards.join("、")}` : "";
  return `[${lengthTag}] ${terrainText}${hazardText}`;
}

/**
 * 整理匯入的路段物件，確保寬度落在 1~5 且水深符合新版規格
 */
function normalizeSegment(raw) {
  const level = Math.max(1, Math.min(5, Number(raw?.lengthLevel) || 2));
  const waterDepth =
    raw?.waterDepth === "bottomless" ? "swim" : raw?.waterDepth || "dry";
  return createSegmentNode({
    ...raw,
    id: raw?.id || generateNodeId("seg"),
    type: "segment",
    expanded: false,
    hidden: Boolean(raw?.hidden),
    lengthLevel: level,
    waterDepth
  });
}

/**
 * 整理匯入的瀑布物件，確保固定點動態細項與水深符合新版規格
 */
function normalizeWaterfall(raw) {
  const category = raw?.anchorCategory || "artificial";
  const fallbackDetail = category === "natural" ? "繞樹" : "雙點";
  const detail =
    category === "none"
      ? ""
      : raw?.anchorDetail ||
        (category === "artificial" &&
        ["單點", "雙點"].includes(raw?.anchorCount)
          ? raw.anchorCount
          : fallbackDetail);

  return createWaterfallNode(raw?.height || 15, {
    ...raw,
    id: raw?.id || generateNodeId("wf"),
    type: "waterfall",
    expanded: false,
    hidden: Boolean(raw?.hidden),
    anchorCategory: category,
    anchorDetail: detail,
    baseWaterDepth:
      raw?.baseWaterDepth === "bottomless"
        ? "swim"
        : raw?.baseWaterDepth || "dry"
  });
}

/**
 * 將目前的 TOPO 路線資料匯出成 .json 專案檔（v3 獨立節點清單結構）
 */
function exportTopoJson() {
  const payload = {
    version: 3,
    routeInfo: { ...routeInfo },
    items: items.value
  };

  const blob = new Blob([JSON.stringify(payload, null, 2)], {
    type: "application/json;charset=utf-8"
  });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  const safeName = (routeInfo.name || "canyon-topo").trim();
  link.download = `${safeName}-topo-project.json`;
  link.href = url;
  link.click();
  URL.revokeObjectURL(url);
}

/**
 * 讀取 .json 專案檔並還原為節點清單（同時相容舊版 v1/v2 的樹狀結構）
 */
function handleImportJson(event) {
  const file = event.target.files?.[0];
  if (!file) return;

  const reader = new FileReader();
  reader.onload = () => {
    try {
      const parsed = JSON.parse(String(reader.result));
      routeInfo.name = parsed.routeInfo?.name || "";
      routeInfo.note = parsed.routeInfo?.note || "";

      // v3 格式：直接還原 items 陣列
      if (Array.isArray(parsed.items) && parsed.items.length > 0) {
        items.value = parsed.items.map((node) =>
          node.type === "waterfall"
            ? normalizeWaterfall(node)
            : normalizeSegment(node)
        );
        return;
      }

      // 向下相容舊版 v1 / v2（entrySegment + waterfalls）
      if (Array.isArray(parsed.waterfalls) && parsed.waterfalls.length > 0) {
        const converted = [];
        if (
          parsed.entrySegment &&
          Number(parsed.entrySegment.lengthLevel) !== 0
        ) {
          converted.push(normalizeSegment(parsed.entrySegment));
        }
        parsed.waterfalls.forEach((wf) => {
          converted.push(normalizeWaterfall(wf));
          if (wf.afterSegment && Number(wf.afterSegment.lengthLevel) !== 0) {
            converted.push(normalizeSegment(wf.afterSegment));
          }
        });
        if (converted.length > 0) {
          items.value = converted;
        }
      }
    } catch {
      // 格式不符時保留原本資料
    } finally {
      event.target.value = "";
    }
  };
  reader.readAsText(file);
}
</script>

<style scoped>
.topo-page {
  max-width: 1200px;
  margin: 0 auto;
  padding: 20px 84px 48px 16px;
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.topo-header {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.page-title {
  margin: 0;
  font-size: 1.4rem;
  color: #0f172a;
}

.page-subtitle {
  margin: 4px 0 0;
  font-size: 0.86rem;
  color: #64748b;
}

.header-actions {
  display: flex;
  gap: 8px;
}

.hidden-input {
  display: none;
}

.panel-card {
  background-color: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  padding: 18px 20px;
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.route-meta-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
  gap: 12px;
}

.field-item {
  display: flex;
  flex-direction: column;
  gap: 5px;
}

.field-wide {
  grid-column: span 2;
}

.field-label {
  font-size: 0.78rem;
  font-weight: 600;
  color: #475569;
}

.danger-label {
  color: #b91c1c;
}

.text-input,
.select-input {
  padding: 7px 10px;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  font-size: 0.86rem;
  color: #0f172a;
  background-color: #ffffff;
}

.small-num {
  width: 96px;
}

.summary-bar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
  padding-top: 10px;
  border-top: 1px solid #f1f5f9;
}

.stat-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
}

.stat-chip {
  background-color: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  padding: 8px 14px;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.stat-chip.highlight {
  background-color: #f0f9ff;
  border-color: #7dd3fc;
}

.stat-label {
  font-size: 0.74rem;
  color: #64748b;
}

.stat-value {
  font-size: 1rem;
  color: #0f172a;
}

.stat-chip.highlight .stat-value {
  color: #0369a1;
}

.tree-toolbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}

.tree-toolbar-left {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
}

.section-title {
  margin: 0;
  font-size: 1.02rem;
  color: #0f172a;
}

.add-buttons {
  display: flex;
  gap: 8px;
}

.btn-add-segment {
  background-color: #f0fdf4;
  color: #15803d;
  border: 1px solid #86efac;
  padding: 6px 12px;
  border-radius: 8px;
  font-size: 0.84rem;
  font-weight: 700;
  cursor: pointer;
}

.btn-add-segment:hover {
  background-color: #dcfce7;
}

.btn-add-waterfall {
  background-color: #e0f2fe;
  color: #0369a1;
  border: 1px solid #7dd3fc;
  padding: 6px 12px;
  border-radius: 8px;
  font-size: 0.84rem;
  font-weight: 700;
  cursor: pointer;
}

.btn-add-waterfall:hover {
  background-color: #bae6fd;
}

.tree-toolbar-actions {
  display: flex;
  gap: 6px;
}

.nodes-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.route-node {
  border: 1px solid #cbd5e1;
  border-radius: 10px;
  background-color: #ffffff;
  overflow: hidden;
  transition: opacity 0.15s;
}

.route-node.is-waterfall {
  border-left: 4px solid #0284c7;
}

.route-node.is-segment {
  border-left: 4px solid #16a34a;
  background-color: #f8fafc;
}

.route-node.is-hidden {
  opacity: 0.55;
  border-style: dashed;
}

.node-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 10px 14px;
  gap: 10px;
}

.clickable {
  cursor: pointer;
}

.node-title-group {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.badge-waterfall {
  background-color: #0284c7;
  color: #ffffff;
  font-size: 0.78rem;
  font-weight: 700;
  padding: 3px 9px;
  border-radius: 6px;
}

.badge-segment {
  background-color: #16a34a;
  color: #ffffff;
  font-size: 0.78rem;
  font-weight: 700;
  padding: 3px 9px;
  border-radius: 6px;
}

.badge-hidden {
  background-color: #e2e8f0;
  color: #475569;
  font-size: 0.72rem;
  font-weight: 700;
  padding: 2px 7px;
  border-radius: 999px;
}

.wf-height-preview {
  font-size: 0.94rem;
  color: #0f172a;
}

.node-summary {
  font-size: 0.82rem;
  color: #64748b;
}

.node-ops {
  display: flex;
  align-items: center;
  gap: 4px;
}

.btn-hide-toggle {
  height: 28px;
  padding: 0 9px;
  border-radius: 6px;
  border: 1px solid #cbd5e1;
  background-color: #ffffff;
  color: #475569;
  font-size: 0.76rem;
  font-weight: 600;
  cursor: pointer;
}

.btn-hide-toggle:hover {
  background-color: #f1f5f9;
}

.btn-hide-toggle.active {
  background-color: #fef3c7;
  border-color: #fcd34d;
  color: #92400e;
}

.btn-icon {
  width: 28px;
  height: 28px;
  border-radius: 6px;
  border: 1px solid #cbd5e1;
  background-color: #ffffff;
  color: #334155;
  font-size: 0.82rem;
  cursor: pointer;
}

.btn-icon:hover:not(:disabled) {
  background-color: #f1f5f9;
}

.btn-icon:disabled {
  opacity: 0.35;
  cursor: not-allowed;
}

.danger-icon {
  color: #dc2626;
}

.collapse-arrow {
  font-size: 0.76rem;
  color: #64748b;
  margin-left: 6px;
}

.node-body {
  padding: 12px 14px 14px;
  border-top: 1px solid #e2e8f0;
  background-color: #ffffff;
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.length-slider-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px;
  background-color: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  padding: 8px 12px;
}

.range-input {
  flex: 1;
  min-width: 160px;
  max-width: 280px;
  cursor: pointer;
}

.inline-fields {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  align-items: flex-end;
}

.field-block {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.chip-group {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.toggle-chip {
  padding: 5px 10px;
  border-radius: 16px;
  border: 1px solid #cbd5e1;
  background-color: #f8fafc;
  color: #334155;
  font-size: 0.8rem;
  cursor: pointer;
}

.toggle-chip.active {
  background-color: #e0f2fe;
  border-color: #0284c7;
  color: #0369a1;
  font-weight: 600;
}

.toggle-chip.purple.active {
  background-color: #f3e8ff;
  border-color: #9333ea;
  color: #6b21a8;
}

.toggle-chip.danger.active {
  background-color: #fee2e2;
  border-color: #dc2626;
  color: #b91c1c;
}

.base-status-box {
  background-color: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  padding: 10px 12px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.btn-primary {
  background-color: #0284c7;
  color: #ffffff;
  border: none;
  padding: 8px 14px;
  border-radius: 8px;
  font-size: 0.85rem;
  font-weight: 600;
  cursor: pointer;
}

.btn-secondary {
  background-color: #ffffff;
  color: #334155;
  border: 1px solid #cbd5e1;
  padding: 8px 14px;
  border-radius: 8px;
  font-size: 0.85rem;
  font-weight: 600;
  cursor: pointer;
}

.btn-mini {
  background-color: #f8fafc;
  color: #334155;
  border: 1px solid #cbd5e1;
  padding: 5px 10px;
  border-radius: 6px;
  font-size: 0.78rem;
  cursor: pointer;
}

@media (max-width: 720px) {
  .field-wide {
    grid-column: span 1;
  }
}

/* ===== 右側固定垂直置中功能列（與 GPX 工作台、上河規劃頁一致） ===== */
.floating-toolbar {
  position: fixed;
  right: 18px;
  top: 50%;
  transform: translateY(-50%);
  z-index: 1200;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  padding: 10px 8px;
  background-color: rgba(255, 255, 255, 0.96);
  backdrop-filter: blur(8px);
  border: 1px solid #e2e8f0;
  border-radius: 16px;
  box-shadow: 0 8px 24px rgba(15, 23, 42, 0.12);
}

.toolbar-btn {
  position: relative;
  width: 44px;
  height: 44px;
  border-radius: 12px;
  border: 1px solid transparent;
  background-color: #f8fafc;
  color: #334155;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  transition:
    background-color 0.15s ease,
    border-color 0.15s ease,
    color 0.15s ease,
    transform 0.12s ease;
}

.toolbar-btn:hover {
  transform: translateY(-1px);
}

.toolbar-import {
  color: #475569;
  background-color: #f8fafc;
  border-color: #cbd5e1;
}

.toolbar-import:hover {
  background-color: #f1f5f9;
  color: #0f172a;
}

.toolbar-save {
  color: #7c3aed;
  background-color: #f5f3ff;
  border-color: #ddd6fe;
}

.toolbar-save:hover {
  background-color: #ede9fe;
}

.toolbar-icon {
  width: 20px;
  height: 20px;
  flex-shrink: 0;
}

.mobile-label {
  display: none;
}

/* 電腦版滑鼠懸停時於左側浮出文字提示 */
.toolbar-tooltip {
  position: absolute;
  right: calc(100% + 12px);
  top: 50%;
  transform: translateY(-50%) translateX(4px);
  background-color: #0f172a;
  color: #ffffff;
  font-size: 0.78rem;
  font-weight: 600;
  white-space: nowrap;
  padding: 5px 10px;
  border-radius: 8px;
  pointer-events: none;
  opacity: 0;
  transition:
    opacity 0.15s ease,
    transform 0.15s ease;
  box-shadow: 0 4px 12px rgba(15, 23, 42, 0.2);
}

.toolbar-btn:hover .toolbar-tooltip,
.toolbar-btn:focus-visible .toolbar-tooltip {
  opacity: 1;
  transform: translateY(-50%) translateX(0);
}

/* 手機版：浮動功能列改為底部橫排，並預留底部空間避免遮擋 */
@media (max-width: 768px) {
  .topo-page {
    padding: 16px 14px 96px;
  }

  .floating-toolbar {
    right: 12px;
    left: 12px;
    bottom: 12px;
    top: auto;
    transform: none;
    flex-direction: row;
    justify-content: center;
    padding: 6px 10px;
    border-radius: 14px;
    gap: 12px;
  }

  .toolbar-btn {
    width: auto;
    min-width: 72px;
    height: auto;
    padding: 6px 12px;
    gap: 3px;
    border-radius: 10px;
  }

  .toolbar-icon {
    width: 18px;
    height: 18px;
  }

  .mobile-label {
    display: block;
    font-size: 0.68rem;
    font-weight: 700;
    line-height: 1;
  }

  .toolbar-tooltip {
    display: none;
  }
}
</style>
