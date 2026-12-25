<template>
  <div class="topo-page">
    <!-- 頂部標題列 -->
    <header class="topo-header">
      <div class="topo-header-top">
        <h1 class="page-title">溪降 TOPO 剖面圖產生器</h1>
        <FeatureHelpModal guide-key="topo" />
        <span v-if="currentCloudRecord" class="cloud-active-badge">
          ☁️ 雲端紀錄・{{ currentCloudRecord.author_name }}（{{ currentCloudRecord.updated_at }}）
        </span>
      </div>
      <p class="page-subtitle">
        自由堆疊「路段」與「瀑布」節點，並可隨時隱藏或調整順序，下方即時產出分頁 TOPO 圖紙
      </p>
    </header>

    <div v-if="errorMessage" class="error-banner">
      {{ errorMessage }}
    </div>

    <!-- 1. 路線標頭 -->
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
    </section>

    <!-- 2. 路線結構編輯區 -->
    <section class="panel-card editor-panel">
      <div class="tree-toolbar">
        <div class="tree-toolbar-left">
          <h2 class="section-title">路線結構編輯</h2>
          <div class="add-buttons">
            <button type="button" class="btn-add-segment" @click="addSegmentNode">
              ＋ <span class="btn-prefix-desktop">新增</span>路段
            </button>
            <button type="button" class="btn-add-waterfall" @click="addWaterfallNode">
              ＋ <span class="btn-prefix-desktop">新增</span>瀑布
            </button>
          </div>
        </div>

        <div class="tree-toolbar-actions">
          <button type="button" class="btn-mini" @click="setAllExpanded(true)">
            <span class="btn-prefix-desktop">全部</span>展開
          </button>
          <button type="button" class="btn-mini" @click="setAllExpanded(false)">
            <span class="btn-prefix-desktop">全部</span>收合
          </button>
        </div>
      </div>

      <!-- 自由排序的「路段」與「瀑布」節點清單 -->
      <div class="nodes-list">
        <div
          v-for="(item, idx) in items"
          :key="item.id"
          :data-node-id="item.id"
          :class="[
            'route-node',
            item.type === 'waterfall' ? 'is-waterfall' : 'is-segment',
            { 'is-hidden': item.hidden },
          ]"
        >
          <!-- 節點標題列 -->
          <div class="node-header clickable" @click="item.expanded = !item.expanded">
            <div class="node-title-group">
              <span :class="item.type === 'waterfall' ? 'badge-waterfall' : 'badge-segment'">
                {{
                  item.type === 'waterfall'
                    ? getWaterfallBadgeLabel(item)
                    : item.slope === 'ascent'
                      ? '爬升路段'
                      : '路段'
                }}
              </span>

              <strong v-if="item.type === 'waterfall'" class="wf-height-preview">
                {{ item.height || 0 }} m
              </strong>

              <span v-if="item.hidden" class="badge-hidden">已暫時隱藏</span>

              <span class="node-summary">
                {{ item.type === 'waterfall' ? summarizeWaterfall(item) : summarizeSegment(item) }}
              </span>
            </div>

            <!-- 每個節點獨立控制：暫時隱藏、上移、下移、刪除 -->
            <div class="node-ops" @click.stop>
              <button
                type="button"
                :class="['btn-hide-toggle', { active: item.hidden }]"
                :title="item.hidden ? '恢復顯示於 TOPO 圖' : '暫時隱藏此節點'"
                :aria-label="item.hidden ? '恢復顯示於 TOPO 圖' : '暫時隱藏此節點'"
                @click="toggleItemHidden(item)"
              >
                <svg
                  v-if="item.hidden"
                  class="hide-toggle-icon"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  stroke-width="2"
                  stroke-linecap="round"
                  stroke-linejoin="round"
                  aria-hidden="true"
                >
                  <path
                    d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94"
                  />
                  <path
                    d="M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19"
                  />
                  <path d="M14.12 14.12a3 3 0 1 1-4.24-4.24" />
                  <line x1="1" y1="1" x2="23" y2="23" />
                </svg>
                <svg
                  v-else
                  class="hide-toggle-icon"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  stroke-width="2"
                  stroke-linecap="round"
                  stroke-linejoin="round"
                  aria-hidden="true"
                >
                  <path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z" />
                  <circle cx="12" cy="12" r="3" />
                </svg>
                <span class="hide-toggle-label">{{ item.hidden ? '顯示' : '隱藏' }}</span>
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
              <span class="collapse-arrow" @click="item.expanded = !item.expanded">
                {{ item.expanded ? '▲' : '▼' }}
              </span>
            </div>
          </div>

          <!-- ===== A. 路段編輯內容 ===== -->
          <div v-if="item.expanded && item.type === 'segment'" class="node-body">
            <!-- 路段長度滑桿：1~5 級，最少仍保留基本寬度 -->
            <div class="length-slider-row">
              <span class="field-label">
                圖面寬度：<strong>{{ getLengthLabel(item.lengthLevel) }}</strong>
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

            <!-- 先選下降或爬升，再依坡度呈現對應欄位與路況 -->
            <div class="inline-fields">
              <label class="field-item">
                <span class="field-label">坡度方向</span>
                <select v-model="item.slope" class="select-input" @change="handleSlopeChange(item)">
                  <option value="flat">下降（平緩／緩下）</option>
                  <option value="ascent">爬升（上切／爬升）</option>
                </select>
              </label>

              <label v-if="item.slope === 'ascent'" class="field-item">
                <span class="field-label">爬升高度 (m)</span>
                <input
                  v-model.number="item.ascentHeight"
                  type="number"
                  min="1"
                  max="1000"
                  class="text-input small-num"
                  placeholder="例如 50"
                />
              </label>

              <label v-if="item.slope !== 'ascent'" class="field-item">
                <span class="field-label">水深</span>
                <select v-model="item.waterDepth" class="select-input">
                  <option v-for="w in WATER_DEPTH_OPTIONS" :key="w.value" :value="w.value">
                    {{ w.label }}
                  </option>
                </select>
              </label>
            </div>

            <div class="field-block">
              <span class="field-label">路況選擇（可複選，圖面自動以圖示呈現）</span>
              <div class="chip-group">
                <button
                  v-for="opt in getTerrainOptions(item)"
                  :key="item.id + '-t-' + opt"
                  type="button"
                  :class="['toggle-chip', { active: item.terrains.includes(opt) }]"
                  @click="toggleArrayItem(item.terrains, opt)"
                >
                  {{ opt }}
                </button>
              </div>
            </div>

            <div
              v-if="
                item.terrains.includes('跳水') ||
                item.terrains.includes('高繞／撤退點') ||
                item.terrains.includes('營地')
              "
              class="inline-fields"
            >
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

              <label v-if="item.terrains.includes('高繞／撤退點')" class="field-item">
                <span class="field-label">撤退岸別</span>
                <select v-model="item.escapeSide" class="select-input">
                  <option value="左岸">左岸</option>
                  <option value="右岸">右岸</option>
                </select>
              </label>

              <label v-if="item.terrains.includes('營地')" class="field-item">
                <span class="field-label">營地可搭帳篷數（頂）</span>
                <input
                  v-model="item.campTents"
                  type="number"
                  min="1"
                  class="text-input small-num"
                  placeholder="例如 4"
                />
              </label>
            </div>

            <!-- 爬升路段不顯示危險水域／危險地形選項 -->
            <div v-if="item.slope !== 'ascent'" class="field-block">
              <span class="field-label danger-label">危險水域／地形標示（可複選）</span>
              <div class="chip-group">
                <button
                  v-for="hz in HAZARD_OPTIONS"
                  :key="item.id + '-h-' + hz"
                  type="button"
                  :class="['toggle-chip danger', { active: item.hazards.includes(hz) }]"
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
          <div v-if="item.expanded && item.type === 'waterfall'" class="node-body">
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
                <select
                  v-model="item.shape"
                  class="select-input"
                  @change="handleWaterfallShapeChange(item)"
                >
                  <option value="vertical">垂直壁</option>
                  <option value="vegetated-rock">植被岩壁</option>
                  <option value="vegetated-slope">土坡植被</option>
                  <option value="overhang">懸空瀑</option>
                  <option value="sloped">斜瀑</option>
                  <option value="s-curve">S瀑</option>
                  <option value="stepped">多段階梯</option>
                  <option value="bypass">高繞</option>
                </select>
              </label>

              <!-- 高繞型態：只需要選擇左岸或右岸 -->
              <label v-if="item.shape === 'bypass'" class="field-item">
                <span class="field-label">高繞岸別（面朝下游）</span>
                <select v-model="item.bypassSide" class="select-input">
                  <option value="左岸">左岸</option>
                  <option value="右岸">右岸</option>
                </select>
              </label>
            </div>

            <!-- 1. HandLine（HL 進站保護線，高繞不顯示，依進站順序置於主工作站上方） -->
            <div v-if="item.shape !== 'bypass'" class="anchors-box handline-box">
              <div class="anchors-box-header">
                <span class="field-label handline-label">HandLine</span>
                <button
                  type="button"
                  class="btn-add-anchor btn-add-handline"
                  @click="addWaterfallHandline(item)"
                >
                  ＋ 新增 HL
                </button>
              </div>

              <div v-if="item.handlines.length > 0" class="anchors-list">
                <div
                  v-for="(hl, hlIdx) in item.handlines"
                  :key="item.id + '-hl-' + hlIdx"
                  class="anchor-row"
                >
                  <select
                    v-model="hl.side"
                    class="select-input anchor-select"
                    aria-label="HL 岸別"
                  >
                    <option value="左岸">左岸</option>
                    <option value="中間">中間</option>
                    <option value="右岸">右岸</option>
                  </select>

                  <select
                    v-model="hl.category"
                    class="select-input anchor-select"
                    aria-label="HL 固定點類型"
                    @change="handleHandlineCategoryChange(hl)"
                  >
                    <option value="artificial">人工固定點</option>
                    <option value="natural">天然固定點</option>
                  </select>

                  <select
                    v-model="hl.detail"
                    class="select-input anchor-select"
                    :aria-label="hl.category === 'natural' ? 'HL 架設方式' : 'HL 點位數量'"
                  >
                    <option
                      v-for="opt in getAnchorDetailOptions(hl.category)"
                      :key="opt"
                      :value="opt"
                    >
                      {{ opt }}
                    </option>
                  </select>

                  <input
                    v-model="hl.length"
                    type="number"
                    min="1"
                    max="100"
                    class="text-input hl-length-input"
                    aria-label="HL 長度 (m)"
                    placeholder="長度 m (選填)"
                  />

                  <button
                    type="button"
                    class="btn-remove-anchor"
                    title="移除此 HL"
                    @click="removeWaterfallHandline(item, hlIdx)"
                  >
                    ✕
                  </button>
                </div>
              </div>
            </div>

            <!-- 2. 主工作站固定點／通過方式清單（核心項目，以淺藍重點框強調） -->
            <div v-if="item.shape !== 'bypass'" class="anchors-box main-anchors-box">
              <div class="anchors-box-header">
                <span class="field-label main-anchors-label">固定點／通過方式設定</span>
                <button
                  type="button"
                  class="btn-add-anchor"
                  @click="addWaterfallAnchor(item)"
                >
                  ＋ 新增項目
                </button>
              </div>

              <div v-if="item.anchors.length === 0" class="anchors-empty-hint">
                目前設為「無固定點」，點擊右上角「＋ 新增項目」即可加入固定點或步行通過方式。
              </div>

              <div v-else class="anchors-list">
                <div
                  v-for="(anc, aIdx) in item.anchors"
                  :key="item.id + '-anc-' + aIdx"
                  class="anchor-item-block"
                >
                  <div class="anchor-row">
                    <select
                      v-model="anc.side"
                      class="select-input anchor-select"
                      aria-label="岸別"
                      @change="syncLegacyAnchorFields(item)"
                    >
                      <option value="左岸">左岸</option>
                      <option value="中間">中間</option>
                      <option value="右岸">右岸</option>
                    </select>

                    <select
                      v-model="anc.category"
                      class="select-input anchor-select"
                      aria-label="固定點或步行類型"
                      @change="handleSingleAnchorCategoryChange(item, anc)"
                    >
                      <option value="artificial">人工固定點</option>
                      <option value="natural">天然固定點</option>
                      <option value="walk">步行</option>
                    </select>

                    <select
                      v-model="anc.detail"
                      class="select-input anchor-select"
                      :aria-label="
                        anc.category === 'natural'
                          ? '架設方式'
                          : anc.category === 'walk'
                            ? '步行方式'
                            : '點位數量'
                      "
                      @change="syncLegacyAnchorFields(item)"
                    >
                      <option
                        v-for="opt in getAnchorDetailOptions(anc.category)"
                        :key="opt"
                        :value="opt"
                      >
                        {{ opt }}
                      </option>
                    </select>

                    <input
                      v-model="anc.note"
                      type="text"
                      maxlength="40"
                      class="text-input anchor-note-input"
                      aria-label="岸別短備註"
                      placeholder="短備註，例：低水線 / 避水"
                    />

                    <button
                      v-if="anc.category !== 'walk'"
                      type="button"
                      class="btn-add-relay"
                      title="為此岸別加入中繼站分段"
                      @click="addAnchorRelay(item, anc)"
                    >
                      ＋ 中繼
                    </button>

                    <button
                      type="button"
                      class="btn-remove-anchor"
                      title="移除此項目"
                      @click="removeWaterfallAnchor(item, aIdx)"
                    >
                      ✕
                    </button>
                  </div>

                  <!-- 該岸別專屬的中繼站分段清單（選填，僅在新增後顯示） -->
                  <div v-if="anc.relays && anc.relays.length > 0" class="relay-sub-list">
                    <div
                      v-for="(rl, rIdx) in anc.relays"
                      :key="item.id + '-anc-' + aIdx + '-rl-' + rIdx"
                      class="relay-row"
                    >
                      <span class="relay-badge">↳ 中繼{{ anc.relays.length > 1 ? ` #${rIdx + 1}` : '' }}</span>

                      <label class="relay-drop-wrap">
                        <span>垂降</span>
                        <input
                          v-model.number="rl.dropM"
                          type="number"
                          min="1"
                          max="300"
                          class="text-input relay-drop-input"
                          aria-label="中繼站前垂降長度 (m)"
                        />
                        <span>m 後</span>
                      </label>

                      <select
                        v-model="rl.category"
                        class="select-input relay-select"
                        aria-label="中繼站固定點類型"
                        @change="handleRelayCategoryChange(rl)"
                      >
                        <option value="artificial">人工固定點</option>
                        <option value="natural">天然固定點</option>
                      </select>

                      <select
                        v-model="rl.detail"
                        class="select-input relay-select"
                        :aria-label="rl.category === 'natural' ? '中繼架設方式' : '中繼點位數量'"
                      >
                        <option
                          v-for="opt in getAnchorDetailOptions(rl.category)"
                          :key="opt"
                          :value="opt"
                        >
                          {{ opt }}
                        </option>
                      </select>

                      <span
                        v-if="rIdx === anc.relays.length - 1"
                        :class="[
                          'relay-remain-tag',
                          { warn: getAnchorRemainingDrop(item, anc) <= 0 },
                        ]"
                      >
                        剩餘 {{ getAnchorRemainingDrop(item, anc) }} m
                      </span>

                      <button
                        type="button"
                        class="btn-remove-anchor btn-remove-relay"
                        title="移除此中繼站"
                        @click="removeAnchorRelay(anc, rIdx)"
                      >
                        ✕
                      </button>
                    </div>
                  </div>
                </div>
              </div>
            </div>

            <template v-if="item.shape !== 'bypass'">
              <div class="field-block">
                <span class="field-label">架站／垂降技術標註</span>
                <div class="chip-group">
                  <button
                    v-for="tag in TECH_TAG_OPTIONS"
                    :key="item.id + '-tech-' + tag"
                    type="button"
                    :class="['toggle-chip purple', { active: item.techTags.includes(tag) }]"
                    @click="selectSingleTechTag(item, tag)"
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
                      <option v-for="w in WATER_DEPTH_OPTIONS" :key="w.value" :value="w.value">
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
                  <span class="field-label danger-label"> 瀑底危險標示（可複選） </span>
                  <div class="chip-group">
                    <button
                      v-for="hz in HAZARD_OPTIONS"
                      :key="item.id + '-bhz-' + hz"
                      type="button"
                      :class="['toggle-chip danger', { active: item.baseHazards.includes(hz) }]"
                      @click="toggleArrayItem(item.baseHazards, hz)"
                    >
                      ⚠ {{ hz }}
                    </button>
                  </div>
                </div>
              </div>
            </template>

            <label v-else class="field-item">
              <span class="field-label">高繞備註（選填）</span>
              <input
                v-model="item.note"
                type="text"
                class="text-input"
                placeholder="例如：左岸陡坡拉樹根繞下，約 10 分鐘"
              />
            </label>

          </div>
        </div>
      </div>

      <!-- 清單底部追加列：填完最後一筆即可直接接續新增，免回滾 -->
      <div class="nodes-append-bar">
        <span class="append-hint">接續新增於路線尾端</span>
        <div class="append-actions">
          <button type="button" class="btn-add-segment btn-append" @click="addSegmentNode">
            ＋ 新增路段
          </button>
          <button type="button" class="btn-add-waterfall btn-append" @click="addWaterfallNode">
            ＋ 新增瀑布
          </button>
        </div>
      </div>
    </section>

    <!-- 3. 下方全寬自動分頁 TOPO 圖紙 -->
    <TopoCanvas :route-info="routeInfo" :stats="stats" :items="items" />

    <!-- 3.5 互動式 3D 峽谷地形動畫預覽（獨立元件，按需載入 Three.js） -->
    <Topo3DViewer
      v-if="is3DViewerOpen"
      :route-info="routeInfo"
      :stats="stats"
      :items="items"
      @close="is3DViewerOpen = false"
    />

    <!-- 4. 右側固定垂直置中功能列（手機版自動改為底部橫排） -->
    <aside class="floating-toolbar" aria-label="功能列">
      <!-- 0. 3D 地形動畫預覽 -->
      <button type="button" class="toolbar-btn toolbar-3d" @click="is3DViewerOpen = true">
        <svg
          class="toolbar-icon"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="2"
          stroke-linecap="round"
          stroke-linejoin="round"
        >
          <path d="M12 2L2 7l10 5 10-5-10-5z" />
          <path d="M2 17l10 5 10-5" />
          <path d="M2 12l10 5 10-5" />
        </svg>
        <span class="mobile-label">3D</span>
        <span class="toolbar-tooltip">3D 地形動畫預覽</span>
      </button>

      <!-- 0.5 開啟全新空白 TOPO -->
      <button type="button" class="toolbar-btn toolbar-new" @click="startNewTopo">
        <svg
          class="toolbar-icon"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="2"
          stroke-linecap="round"
          stroke-linejoin="round"
        >
          <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
          <polyline points="14 2 14 8 20 8" />
          <line x1="12" y1="18" x2="12" y2="12" />
          <line x1="9" y1="15" x2="15" y2="15" />
        </svg>
        <span class="mobile-label">開新</span>
        <span class="toolbar-tooltip">開啟新空白 TOPO</span>
      </button>

      <div class="toolbar-divider"></div>

      <!-- 1. 雲端共享歷史紀錄 -->
      <button type="button" class="toolbar-btn toolbar-history" @click="openHistoryDrawer">
        <svg
          class="toolbar-icon"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="2"
          stroke-linecap="round"
          stroke-linejoin="round"
        >
          <path d="M3 12a9 9 0 1 0 3-6.7L3 8" />
          <path d="M3 3v5h5" />
          <path d="M12 7v5l4 2" />
        </svg>
        <span v-if="cloudRecords.length > 0" class="toolbar-badge">
          {{ cloudRecords.length }}
        </span>
        <span class="mobile-label">紀錄</span>
        <span class="toolbar-tooltip"> 共享 TOPO 紀錄（{{ cloudRecords.length }}） </span>
      </button>

      <!-- 2. 儲存／更新到雲端（遊客隱藏） -->
      <button
        v-if="!isGuest"
        type="button"
        class="toolbar-btn toolbar-cloud"
        :disabled="isSavingCloud || isCloudLoading"
        @click="openSaveCloudModal"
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
          <path d="M18 10h-1.26A8 8 0 1 0 9 20h9a5 5 0 0 0 0-10z" />
          <polyline points="12 13 12 17" />
          <polyline points="9.5 15.5 12 13 14.5 15.5" />
        </svg>
        <span class="mobile-label">雲端</span>
        <span class="toolbar-tooltip">
          {{ currentCloudRecord?.can_edit ? '更新 / 另存雲端' : '上傳到雲端共享' }}
        </span>
      </button>

      <div class="toolbar-divider"></div>

      <!-- 3. 讀取本機專案 .json -->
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
        <span class="toolbar-tooltip">讀取本機 .json</span>
        <input type="file" accept=".json,application/json" hidden @change="handleImportJson" />
      </label>

      <!-- 4. 儲存本機專案 .json -->
      <button type="button" class="toolbar-btn toolbar-save" @click="exportTopoJson">
        <svg
          class="toolbar-icon"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="2"
          stroke-linecap="round"
          stroke-linejoin="round"
        >
          <path d="M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2z" />
          <polyline points="17 21 17 13 7 13 7 21" />
          <polyline points="7 3 7 8 15 8" />
        </svg>
        <span class="mobile-label">下載</span>
        <span class="toolbar-tooltip">下載本機 .json</span>
      </button>
    </aside>

    <!-- 底部浮動通知（Toast） -->
    <Transition name="toast-slide">
      <div v-if="toastMessage" class="bottom-toast" role="status" aria-live="polite">
        <span class="toast-text">✅ {{ toastMessage }}</span>
        <button type="button" class="toast-close" aria-label="關閉通知" @click="clearToast">
          ✕
        </button>
      </div>
    </Transition>

    <!-- 側滑抽屜：雲端共享 TOPO 紀錄清單 -->
    <div v-if="isHistoryOpen" class="drawer-backdrop" @mousedown.self="isHistoryOpen = false">
      <div class="history-drawer">
        <div class="drawer-header">
          <div>
            <h3>共享 TOPO 紀錄</h3>
            <p class="drawer-sub">所有會員共享瀏覽與載入，原上傳者與管理者可修改或刪除</p>
          </div>
          <button type="button" class="btn-close" @click="isHistoryOpen = false">✕</button>
        </div>

        <div class="drawer-controls">
          <input
            v-model="historySearch"
            type="text"
            class="text-input"
            placeholder="搜尋路線名稱、備註或上傳者..."
          />
          <div class="drawer-tabs">
            <button
              type="button"
              :class="['drawer-tab', { active: historyFilter === 'all' }]"
              @click="historyFilter = 'all'"
            >
              全部共享（{{ cloudRecords.length }}）
            </button>
            <button
              v-if="!isGuest"
              type="button"
              :class="['drawer-tab', { active: historyFilter === 'mine' }]"
              @click="historyFilter = 'mine'"
            >
              我上傳的
            </button>
          </div>
        </div>

        <div class="drawer-body">
          <div v-if="isCloudLoading && cloudRecords.length === 0" class="history-empty">
            讀取雲端 TOPO 紀錄中...
          </div>
          <div v-else-if="filteredCloudRecords.length === 0" class="history-empty">
            找不到符合條件的 TOPO 紀錄
          </div>

          <div
            v-for="rec in filteredCloudRecords"
            :key="rec.id"
            :class="['history-card', { active: currentCloudRecord?.id === rec.id }]"
            @click="loadCloudRecord(rec.id)"
          >
            <div class="history-card-top">
              <div class="history-title-wrap">
                <strong class="history-card-title">{{ rec.title }}</strong>
                <span v-if="currentCloudRecord?.id === rec.id" class="active-pill"> 檢視中 </span>
              </div>
              <span class="author-tag">👤 {{ rec.author_name }}</span>
            </div>

            <p v-if="rec.note" class="history-card-desc">
              {{ rec.note }}
            </p>

            <div class="history-card-meta">
              <span>💧 {{ rec.waterfall_count }} 座瀑布</span>
              <span>⬇️ 最長 {{ rec.max_drop_m }} m</span>
              <span>🪢 建議繩長 {{ rec.suggested_rope_m }} m</span>
            </div>

            <div class="history-card-footer">
              <span class="history-time">{{ rec.updated_at || rec.created_at }}</span>
              <div class="history-card-btns">
                <button
                  type="button"
                  class="history-load-btn"
                  @click.stop="loadCloudRecord(rec.id)"
                >
                  載入
                </button>
                <button
                  v-if="rec.can_edit"
                  type="button"
                  class="history-del-btn"
                  @click.stop="deleteCloudRecord(rec)"
                >
                  刪除
                </button>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>

    <!-- 儲存至雲端彈窗 -->
    <div
      v-if="!isGuest && isSaveModalOpen"
      class="modal-backdrop"
      @mousedown.self="!isSavingCloud && (isSaveModalOpen = false)"
    >
      <div class="modal-card">
        <div class="modal-header">
          <h3>☁️ 儲存 TOPO 到雲端共享庫</h3>
          <button
            type="button"
            class="btn-close"
            :disabled="isSavingCloud"
            @click="isSaveModalOpen = false"
          >
            ✕
          </button>
        </div>

        <div class="cloud-summary-box">
          <span>💧 {{ stats.waterfallCount }} 座瀑布</span>
          <span>⬇️ 最長 {{ stats.maxDrop }} m</span>
          <span>🪢 建議繩長 {{ stats.suggestedRope }} m</span>
          <span>📋 共 {{ items.length }} 個節點</span>
        </div>

        <div v-if="currentCloudRecord?.can_edit" class="form-group">
          <label>儲存方式</label>
          <div class="save-mode-group">
            <label class="radio-option">
              <input v-model="saveMode" type="radio" value="update" :disabled="isSavingCloud" />
              <span>覆蓋更新「{{ currentCloudRecord.title }}」</span>
            </label>
            <label class="radio-option">
              <input v-model="saveMode" type="radio" value="create" :disabled="isSavingCloud" />
              <span>另存為一筆新紀錄</span>
            </label>
          </div>
        </div>

        <div class="form-group">
          <label>路線名稱 *</label>
          <input
            v-model="saveTitle"
            type="text"
            class="text-input"
            maxlength="100"
            :disabled="isSavingCloud"
            placeholder="例如：高義瀑布群"
          />
        </div>

        <div class="form-group">
          <label>路線備註（交通／水位／撤退說明，選填）</label>
          <textarea
            v-model="saveNote"
            rows="3"
            maxlength="500"
            class="textarea-input"
            :disabled="isSavingCloud"
            placeholder="例如：北橫台7線停車，豐水期注意瀑底迴流..."
          ></textarea>
        </div>

        <div class="modal-footer">
          <button
            type="button"
            class="btn-secondary"
            :disabled="isSavingCloud"
            @click="isSaveModalOpen = false"
          >
            取消
          </button>
          <button
            type="button"
            class="btn-primary"
            :disabled="isSavingCloud"
            @click="submitCloudSave"
          >
            {{
              isSavingCloud
                ? '儲存中...'
                : saveMode === 'update' && currentCloudRecord?.can_edit
                  ? '確認覆蓋更新'
                  : '確認上傳共享'
            }}
          </button>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import {
  computed,
  defineAsyncComponent,
  nextTick,
  onBeforeUnmount,
  onMounted,
  reactive,
  ref,
  watch,
} from 'vue'
import TopoCanvas from '../components/TopoCanvas.vue'
import FeatureHelpModal from '../components/FeatureHelpModal.vue'
import { useAuth } from '../composables/useAuth'

const Topo3DViewer = defineAsyncComponent(() => import('../components/Topo3DViewer.vue'))
const is3DViewerOpen = ref(false)

const { isGuest } = useAuth()

// ===== 固定選項定義 =====
const TERRAIN_OPTIONS = [
  '平溪涉水',
  '巨石區',
  '徒手下攀',
  '滑瀑',
  '跳水',
  '深潭游泳',
  '狹窄峽谷',
  '架繩橫渡',
  '高繞／撤退點',
  '支流匯入',
  '營地',
]

const ASCENT_TERRAIN_OPTIONS = ['山路', '邊坡', '上溯', '攀岩', '營地']

const WATER_DEPTH_OPTIONS = [
  { value: 'dry', label: '乾溪／腳踝' },
  { value: 'knee', label: '及膝～及腰' },
  { value: 'swim', label: '深潭' },
]

const HAZARD_OPTIONS = ['吸捲流', '迴流', '岩切', '水洞', '倒木卡點', '落石區', '強水壓']

const TECH_TAG_OPTIONS = ['垂降', '橫移', '中繼站', '確保線', '偏離點', '導引垂降', '磨繩風險']

const LENGTH_LABELS = ['', '極短', '短', '中', '長', '極長']

// ===== 雲端共享紀錄與通知狀態 =====
const errorMessage = ref('')
const toastMessage = ref('')
let toastTimer = null

const cloudRecords = ref([])
const isCloudLoading = ref(false)
const isHistoryOpen = ref(false)
const historySearch = ref('')
const historyFilter = ref('all') // "all" | "mine"
const currentCloudRecord = ref(null)

const isSaveModalOpen = ref(false)
const saveTitle = ref('')
const saveNote = ref('')
const saveMode = ref('create') // "create" | "update"
const isSavingCloud = ref(false)

function showToast(message, duration = 3500) {
  toastMessage.value = message
  if (toastTimer) {
    clearTimeout(toastTimer)
  }
  toastTimer = setTimeout(() => {
    toastMessage.value = ''
    toastTimer = null
  }, duration)
}

function clearToast() {
  if (toastTimer) {
    clearTimeout(toastTimer)
    toastTimer = null
  }
  toastMessage.value = ''
}

async function parseJsonSafe(res) {
  const text = await res.text()
  if (!text) {
    throw new Error(`伺服器無回應（HTTP ${res.status}）`)
  }
  try {
    return JSON.parse(text)
  } catch {
    throw new Error(`伺服器回傳格式錯誤（HTTP ${res.status}）`)
  }
}

const filteredCloudRecords = computed(() => {
  const kw = historySearch.value.trim().toLowerCase()
  return cloudRecords.value.filter((rec) => {
    if (historyFilter.value === 'mine' && !rec.is_mine) return false
    if (!kw) return true
    return (
      (rec.title || '').toLowerCase().includes(kw) ||
      (rec.note || '').toLowerCase().includes(kw) ||
      (rec.author_name || '').toLowerCase().includes(kw)
    )
  })
})

async function fetchCloudRecords() {
  isCloudLoading.value = true
  try {
    const res = await fetch('/api/topo/records', {
      credentials: 'same-origin',
    })
    const data = await parseJsonSafe(res)
    if (!res.ok || !data.ok) {
      throw new Error(data.error || '無法載入雲端 TOPO 紀錄')
    }
    cloudRecords.value = data.records || []
  } catch (err) {
    errorMessage.value = err.message || '載入雲端 TOPO 紀錄失敗'
  } finally {
    isCloudLoading.value = false
  }
}

function openHistoryDrawer() {
  isHistoryOpen.value = true
  fetchCloudRecords()
}

async function loadCloudRecord(recordId) {
  errorMessage.value = ''
  clearToast()
  isCloudLoading.value = true

  try {
    const res = await fetch(`/api/topo/records/${encodeURIComponent(recordId)}`, {
      credentials: 'same-origin',
    })
    const data = await parseJsonSafe(res)
    if (!res.ok || !data.ok || !data.record) {
      throw new Error(data.error || '載入雲端 TOPO 紀錄失敗')
    }

    const rec = data.record
    routeInfo.name = rec.title || ''
    routeInfo.note = rec.note || ''

    if (Array.isArray(rec.items) && rec.items.length > 0) {
      items.value = rec.items.map((node) =>
        node.type === 'waterfall' ? normalizeWaterfall(node) : normalizeSegment(node),
      )
    }

    currentCloudRecord.value = {
      id: rec.id,
      user_id: rec.user_id,
      title: rec.title,
      note: rec.note || '',
      author_name: rec.author_name,
      can_edit: Boolean(rec.can_edit),
      is_mine: Boolean(rec.is_mine),
      updated_at: rec.updated_at || rec.created_at || '',
    }

    isHistoryOpen.value = false
    showToast(`已載入雲端 TOPO「${rec.title}」（上傳者：${rec.author_name}）`)
  } catch (err) {
    errorMessage.value = err.message || '載入雲端 TOPO 紀錄失敗'
  } finally {
    isCloudLoading.value = false
  }
}

async function deleteCloudRecord(rec) {
  if (!confirm(`確定要永久刪除雲端 TOPO「${rec.title}」嗎？（無法復原）`)) {
    return
  }

  errorMessage.value = ''
  try {
    const res = await fetch(`/api/topo/records/${encodeURIComponent(rec.id)}`, {
      method: 'DELETE',
      credentials: 'same-origin',
    })
    const data = await parseJsonSafe(res)
    if (!res.ok || !data.ok) {
      throw new Error(data.error || '刪除失敗')
    }
    if (currentCloudRecord.value?.id === rec.id) {
      currentCloudRecord.value = null
    }
    await fetchCloudRecords()
    showToast(`已刪除雲端 TOPO「${rec.title}」`)
  } catch (err) {
    errorMessage.value = err.message || '刪除失敗'
  }
}

function openSaveCloudModal() {
  saveTitle.value = routeInfo.name.trim() || currentCloudRecord.value?.title || ''
  saveNote.value = routeInfo.note.trim() || currentCloudRecord.value?.note || ''
  saveMode.value = currentCloudRecord.value?.can_edit ? 'update' : 'create'
  isSaveModalOpen.value = true
}

async function submitCloudSave() {
  const trimmedTitle = saveTitle.value.trim()
  const trimmedNote = saveNote.value.trim()

  if (!trimmedTitle) {
    alert('請輸入路線名稱')
    return
  }

  const isUpdate = saveMode.value === 'update' && Boolean(currentCloudRecord.value?.can_edit)

  errorMessage.value = ''
  clearToast()
  isSavingCloud.value = true

  try {
    const endpoint = isUpdate
      ? `/api/topo/records/${encodeURIComponent(currentCloudRecord.value.id)}`
      : '/api/topo/records'
    const method = isUpdate ? 'PUT' : 'POST'

    const res = await fetch(endpoint, {
      method,
      headers: { 'Content-Type': 'application/json' },
      credentials: 'same-origin',
      body: JSON.stringify({
        title: trimmedTitle,
        note: trimmedNote,
        items: items.value,
      }),
    })
    const data = await parseJsonSafe(res)
    if (!res.ok || !data.ok) {
      throw new Error(data.error || '雲端儲存失敗')
    }

    routeInfo.name = trimmedTitle
    routeInfo.note = trimmedNote
    currentCloudRecord.value = data.record
    isSaveModalOpen.value = false

    await fetchCloudRecords()
    showToast(
      isUpdate ? `已覆蓋更新雲端 TOPO「${trimmedTitle}」` : `已上傳新雲端 TOPO「${trimmedTitle}」`,
    )
  } catch (err) {
    errorMessage.value = err.message || '儲存到雲端時發生錯誤'
  } finally {
    isSavingCloud.value = false
  }
}

/**
 * 產生唯一節點識別碼，確保 Vue v-for 與排序穩定
 */
function generateNodeId(prefix) {
  return `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`
}

/**
 * 建立一筆「路段」節點物件（長度範圍 1~5，支援平緩／緩下與上切／爬升，可獨立隱藏）
 */
function createSegmentNode(overrides = {}) {
  return {
    id: generateNodeId('seg'),
    type: 'segment',
    hidden: false,
    expanded: true,
    lengthLevel: 2,
    slope: 'flat', // "flat" | "ascent"
    ascentHeight: 20,
    terrains: [],
    waterDepth: 'dry',
    hazards: [],
    jumpHeight: '',
    escapeSide: '左岸',
    campTents: '',
    note: '',
    ...overrides,
  }
}

/**
 * 清理單筆中繼站分段物件
 */
function sanitizeRelayItem(raw) {
  const category = raw?.category === 'natural' ? 'natural' : 'artificial'
  const allowed = getAnchorDetailOptions(category)
  const detail = allowed.includes(raw?.detail) ? raw.detail : allowed[0]
  const parsedDrop = Number(raw?.dropM)
  const dropM = Number.isFinite(parsedDrop) && parsedDrop > 0 ? Math.round(parsedDrop) : 10
  return { dropM, category, detail }
}

/**
 * 清理單筆固定點／步行通過物件，確保岸別／類型／細項／備註／中繼站皆有效
 */
function sanitizeAnchorItem(raw) {
  const side = ['左岸', '中間', '右岸'].includes(raw?.side) ? raw.side : '左岸'
  const category = ['artificial', 'natural', 'walk'].includes(raw?.category)
    ? raw.category
    : 'artificial'
  const allowed = getAnchorDetailOptions(category)
  const detail = allowed.includes(raw?.detail) ? raw.detail : allowed[0]
  const note = typeof raw?.note === 'string' ? raw.note.trim().slice(0, 40) : ''
  const relays =
    category === 'walk' || !Array.isArray(raw?.relays)
      ? []
      : raw.relays.filter(Boolean).map((r) => sanitizeRelayItem(r))
  return { side, category, detail, note, relays }
}

/**
 * 清理單筆 HandLine（HL 進站保護線）物件
 */
function sanitizeHandlineItem(raw) {
  const side = ['左岸', '中間', '右岸'].includes(raw?.side) ? raw.side : '左岸'
  const category = raw?.category === 'natural' ? 'natural' : 'artificial'
  const allowed = getAnchorDetailOptions(category)
  const detail = allowed.includes(raw?.detail) ? raw.detail : allowed[0]
  const parsedLen = Number(raw?.length)
  const length = Number.isFinite(parsedLen) && parsedLen > 0 ? Math.round(parsedLen) : ''
  return { side, category, detail, length }
}

/**
 * 同步第一筆固定點至舊欄位（anchorSide / anchorCategory / anchorDetail），維持 100% 向下相容
 */
function syncLegacyAnchorFields(wf) {
  const list = Array.isArray(wf?.anchors) ? wf.anchors : []
  if (list.length === 0) {
    wf.anchorCategory = 'none'
    wf.anchorDetail = ''
    wf.anchorSide = wf.anchorSide || '左岸'
  } else {
    wf.anchorSide = list[0].side
    wf.anchorCategory = list[0].category
    wf.anchorDetail = list[0].detail
  }
}

/**
 * 建立一筆「瀑布」節點物件（支援多岸別固定點與 HandLine，可獨立隱藏）
 */
function createWaterfallNode(height = 15, overrides = {}) {
  const fallbackCategory = overrides.anchorCategory || 'artificial'
  const fallbackSide = ['左岸', '中間', '右岸'].includes(overrides.anchorSide)
    ? overrides.anchorSide
    : '左岸'
  const fallbackDetail =
    fallbackCategory === 'none'
      ? ''
      : overrides.anchorDetail ||
        (fallbackCategory === 'natural'
          ? '繞樹'
          : fallbackCategory === 'walk'
            ? '下切'
            : '雙點')

  const anchors = Array.isArray(overrides.anchors)
    ? overrides.anchors
        .filter((a) => a && a.category !== 'none')
        .map((a) => sanitizeAnchorItem(a))
    : fallbackCategory === 'none'
      ? []
      : [sanitizeAnchorItem({ side: fallbackSide, category: fallbackCategory, detail: fallbackDetail })]

  const handlines = Array.isArray(overrides.handlines)
    ? overrides.handlines.filter(Boolean).map((h) => sanitizeHandlineItem(h))
    : []

  const node = {
    id: generateNodeId('wf'),
    type: 'waterfall',
    hidden: false,
    expanded: true,
    height,
    shape: 'vertical',
    bypassSide: '左岸',
    anchorSide: fallbackSide,
    anchorCategory: fallbackCategory,
    anchorDetail: fallbackDetail,
    anchors,
    handlines,
    techTags: ['垂降'],
    baseWaterDepth: 'dry',
    baseHazards: [],
    note: '',
    ...overrides,
    anchors,
    handlines,
  }
  syncLegacyAnchorFields(node)
  return node
}

// ===== 頁面核心響應式狀態 =====
const routeInfo = reactive({
  name: '',
  note: '',
})

// 預設提供一段入溪路段 ＋ 兩座瀑布 ＋ 一段瀑間路段，方便開啟後立即體驗
const items = ref([
  createSegmentNode({
    expanded: false,
    lengthLevel: 1,
    terrains: ['平溪涉水'],
  }),
  createWaterfallNode(15, { expanded: false }),
  createSegmentNode({ expanded: false, lengthLevel: 2, terrains: ['巨石區'] }),
  createWaterfallNode(20, {
    expanded: true,
    anchorCategory: 'natural',
    anchorDetail: '繞樹',
    anchorSide: '右岸',
  }),
])

/**
 * 取得瀑布節點的延伸角色（橫移屬於下一座瀑布、中繼站屬於前一座瀑布；高繞不適用）
 */
function getWaterfallPitchFlags(item) {
  const isBypass = item?.shape === 'bypass'
  const tags = Array.isArray(item?.techTags) ? item.techTags : []
  const isRelay = !isBypass && tags.includes('中繼站')
  const isTraverse = !isBypass && (tags.includes('橫移') || item?.shape === 'traverse')
  return { isBypass, isRelay, isTraverse }
}

/**
 * 產生清單標題列上的瀑布編號徽章文字
 */
function getWaterfallBadgeLabel(item) {
  if (item.hidden) return '瀑布'
  const num = waterfallNumberMap.value[item.id]
  const { isRelay, isTraverse } = getWaterfallPitchFlags(item)
  const subLabels = []
  if (isTraverse) subLabels.push('橫移')
  if (isRelay) subLabels.push('中繼站')
  if (subLabels.length > 0) {
    return `W${num} ${subLabels.join('・')}`
  }
  return `瀑布 W${num}`
}

/**
 * 為目前所有「未隱藏」的瀑布計算連續編號（W1、W2...）：
 * - 中繼站：與「前一座」瀑布同名不累加（W1 → W1 中繼站）
 * - 橫移：與「下一座」瀑布同名不累加（W1 → W2 橫移 → W2）
 */
const waterfallNumberMap = computed(() => {
  const map = {}
  let num = 0
  let prevWasTraverse = false

  items.value.forEach((item) => {
    if (item.type !== 'waterfall' || item.hidden) return
    const { isBypass, isRelay, isTraverse } = getWaterfallPitchFlags(item)

    if (isRelay) {
      if (num === 0) num = 1
      prevWasTraverse = false
    } else if (isTraverse) {
      if (!prevWasTraverse || num === 0) {
        num += 1
      }
      prevWasTraverse = true
    } else if (isBypass) {
      num += 1
      prevWasTraverse = false
    } else {
      if (!prevWasTraverse || num === 0) {
        num += 1
      }
      prevWasTraverse = false
    }

    map[item.id] = num
  })
  return map
})

/**
 * 計算單座瀑布實際最長單段垂降高度（任一岸直下採總高；若全部垂降路線皆有中繼分段則取最長單段）
 */
function getWaterfallMaxPitch(wf) {
  const totalH = Math.max(0, Number(wf?.height) || 0)
  if (!totalH || wf?.shape === 'bypass') return totalH
  const rappelAnchors = (Array.isArray(wf?.anchors) ? wf.anchors : []).filter(
    (a) => a && a.category !== 'walk' && a.category !== 'none',
  )
  if (rappelAnchors.length === 0) return totalH
  const hasStraightLine = rappelAnchors.some((a) => !Array.isArray(a.relays) || a.relays.length === 0)
  if (hasStraightLine) return totalH

  let maxSeg = 0
  rappelAnchors.forEach((a) => {
    let used = 0
    a.relays.forEach((r) => {
      const seg = Math.max(0, Number(r?.dropM) || 0)
      if (seg > maxSeg) maxSeg = seg
      used += seg
    })
    const remain = Math.max(0, totalH - used)
    if (remain > maxSeg) maxSeg = remain
  })
  return maxSeg > 0 ? maxSeg : totalH
}

/**
 * 即時計算所有「未隱藏」瀑布的核心統計：瀑布數（同瀑之橫移／中繼站不重複計數）、最長單段垂降、建議總繩長（最長單段 × 3）
 */
const stats = computed(() => {
  const activeWaterfalls = items.value.filter((item) => item.type === 'waterfall' && !item.hidden)
  const pitches = activeWaterfalls.map((w) => getWaterfallMaxPitch(w))
  const maxDrop = pitches.length > 0 ? Math.max(...pitches) : 0
  const assignedNums = Object.values(waterfallNumberMap.value)
  const waterfallCount = assignedNums.length > 0 ? Math.max(...assignedNums) : 0

  return {
    waterfallCount,
    maxDrop,
    suggestedRope: maxDrop * 3,
  }
})

/**
 * 清空目前編輯狀態並開啟一份全新的空白 TOPO（解除與舊雲端紀錄的關聯）
 */
function startNewTopo() {
  const confirmText = currentCloudRecord.value
    ? `確定要關閉「${currentCloudRecord.value.title}」並開啟一份全新的空白 TOPO 嗎？（未儲存的修改將會清除）`
    : '確定要清空目前內容並開啟一份全新的空白 TOPO 嗎？（未儲存的修改將會清除）'

  if (!confirm(confirmText)) {
    return
  }

  errorMessage.value = ''
  clearToast()
  currentCloudRecord.value = null
  isHistoryOpen.value = false
  routeInfo.name = ''
  routeInfo.note = ''
  items.value = [createSegmentNode({ expanded: true, lengthLevel: 2 })]
  clearTopoDraft()
  showToast('已開啟全新的空白 TOPO')
}

/**
 * 新增或插入節點後自動收合其他節點，並捲動聚焦到剛建立的卡片
 */
function collapseOtherNodes() {
  items.value.forEach((item) => {
    item.expanded = false
  })
}

function focusNewNode(nodeId) {
  nextTick(() => {
    const el = document.querySelector(`[data-node-id="${nodeId}"]`)
    if (el) {
      el.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
    }
  })
}

/**
 * 在路線結尾新增一筆「路段」節點（自動收合其他節點並聚焦新卡片）
 */
function addSegmentNode() {
  collapseOtherNodes()
  const node = createSegmentNode({ expanded: true, lengthLevel: 2 })
  items.value.push(node)
  focusNewNode(node.id)
}

/**
 * 在路線結尾新增一筆「瀑布」節點（自動收合其他節點並聚焦新卡片）
 */
function addWaterfallNode() {
  collapseOtherNodes()
  const node = createWaterfallNode(15, { expanded: true })
  items.value.push(node)
  focusNewNode(node.id)
}

/**
 * 在指定節點正下方插入一筆「路段」節點
 */
function insertSegmentAfter(index) {
  collapseOtherNodes()
  const node = createSegmentNode({ expanded: true, lengthLevel: 2 })
  items.value.splice(index + 1, 0, node)
  focusNewNode(node.id)
}

/**
 * 在指定節點正下方插入一筆「瀑布」節點
 */
function insertWaterfallAfter(index) {
  collapseOtherNodes()
  const node = createWaterfallNode(15, { expanded: true })
  items.value.splice(index + 1, 0, node)
  focusNewNode(node.id)
}

/**
 * 依路段坡度回傳對應的路況選項清單
 */
function getTerrainOptions(seg) {
  return seg.slope === 'ascent' ? ASCENT_TERRAIN_OPTIONS : TERRAIN_OPTIONS
}

/**
 * 切換路段坡度方向：自動清除不屬於該坡度的路況，上切時同步清除水深與危險水域標示
 */
function handleSlopeChange(seg) {
  const allowed = getTerrainOptions(seg)
  seg.terrains = (seg.terrains || []).filter((t) => allowed.includes(t))
  if (seg.slope === 'ascent') {
    seg.waterDepth = 'dry'
    seg.hazards = []
  }
}

/**
 * 切換指定節點的「暫時隱藏」狀態（隱藏時自動收合以保持編輯畫面清爽）
 */
function toggleItemHidden(item) {
  item.hidden = !item.hidden
  if (item.hidden) {
    item.expanded = false
  }
}

/**
 * 上下調整任意路段或瀑布節點的順序（direction 為 -1 上移，+1 下移）
 */
function moveItem(index, direction) {
  const targetIndex = index + direction
  if (targetIndex < 0 || targetIndex >= items.value.length) return
  const list = items.value
  const temp = list[index]
  list[index] = list[targetIndex]
  list[targetIndex] = temp
}

/**
 * 刪除指定索引的節點（至少保留 1 筆避免列表全空）
 */
function removeItem(index) {
  if (items.value.length <= 1) return
  items.value.splice(index, 1)
}

/**
 * 一鍵展開或收合清單中所有節點
 */
function setAllExpanded(expanded) {
  items.value.forEach((item) => {
    item.expanded = expanded
  })
}

/**
 * 切換瀑布型態：選為高繞時確保岸別為左岸／右岸，並清除不需顯示的瀑底設定
 */
function handleWaterfallShapeChange(wf) {
  if (wf.shape === 'bypass') {
    if (wf.bypassSide !== '左岸' && wf.bypassSide !== '右岸') {
      wf.bypassSide = wf.anchorSide === '右岸' ? '右岸' : '左岸'
    }
    wf.baseWaterDepth = 'dry'
    wf.baseHazards = []
  }
}

/**
 * 依固定點／步行類型回傳對應的動態細項選項
 */
function getAnchorDetailOptions(category) {
  if (category === 'natural') {
    return ['繞樹', '繩環']
  }
  if (category === 'walk') {
    return ['下切', '跳水', '高繞']
  }
  return ['單點', '雙點']
}

/**
 * 切換單一固定點類型時自動重設對應細項並同步舊欄位（改為步行時清除中繼站）
 */
function handleSingleAnchorCategoryChange(wf, anc) {
  const options = getAnchorDetailOptions(anc.category)
  if (!options.includes(anc.detail)) {
    anc.detail = options[0]
  }
  if (anc.category === 'walk') {
    anc.relays = []
  }
  syncLegacyAnchorFields(wf)
}

/**
 * 切換中繼站固定點類型時自動重設細項
 */
function handleRelayCategoryChange(rl) {
  const options = getAnchorDetailOptions(rl.category)
  if (!options.includes(rl.detail)) {
    rl.detail = options[0]
  }
}

/**
 * 計算該岸別中繼分段後剩餘的最後一段高度 (m)
 */
function getAnchorRemainingDrop(wf, anc) {
  const totalH = Math.max(0, Number(wf?.height) || 0)
  const used = (anc?.relays || []).reduce((sum, r) => sum + Math.max(0, Number(r?.dropM) || 0), 0)
  return Math.max(0, Math.round(totalH - used))
}

/**
 * 為指定岸別固定點新增一組中繼站（預設取剩餘高度的一半）
 */
function addAnchorRelay(wf, anc) {
  if (!Array.isArray(anc.relays)) {
    anc.relays = []
  }
  const remain = getAnchorRemainingDrop(wf, anc)
  const defaultDrop = Math.max(1, Math.round((remain || Number(wf?.height) || 10) / 2))
  anc.relays.push({
    dropM: defaultDrop,
    category: 'artificial',
    detail: '雙點',
  })
}

/**
 * 移除指定中繼站
 */
function removeAnchorRelay(anc, rIdx) {
  if (!Array.isArray(anc?.relays)) return
  anc.relays.splice(rIdx, 1)
}

/**
 * 智慧決定下一筆新增的岸別：左岸↔右岸自動交替，皆已有則帶入中間
 */
function pickNextBankSide(list, fallbackSide = '左岸') {
  if (!Array.isArray(list) || list.length === 0) {
    return ['左岸', '中間', '右岸'].includes(fallbackSide) ? fallbackSide : '左岸'
  }
  const lastSide = list[list.length - 1]?.side
  const usedSides = new Set(list.map((item) => item?.side))
  if (lastSide === '左岸' && !usedSides.has('右岸')) return '右岸'
  if (lastSide === '右岸' && !usedSides.has('左岸')) return '左岸'
  const unused = ['左岸', '右岸', '中間'].find((s) => !usedSides.has(s))
  if (unused) return unused
  return lastSide === '左岸' ? '右岸' : '左岸'
}

/**
 * 為同一座瀑布新增一組固定點（左↔右岸自動交替，皆已有則帶入中間）
 */
function addWaterfallAnchor(wf) {
  if (!Array.isArray(wf.anchors)) {
    wf.anchors = []
  }
  const nextSide = pickNextBankSide(wf.anchors, '左岸')
  wf.anchors.push({
    side: nextSide,
    category: 'artificial',
    detail: '雙點',
    note: '',
    relays: [],
  })
  syncLegacyAnchorFields(wf)
}

/**
 * 移除指定索引的固定點（全部移除即表示無固定點）
 */
function removeWaterfallAnchor(wf, idx) {
  if (!Array.isArray(wf.anchors)) return
  wf.anchors.splice(idx, 1)
  syncLegacyAnchorFields(wf)
}

/**
 * 切換 HandLine 固定點類型時自動重設細項
 */
function handleHandlineCategoryChange(hl) {
  const options = getAnchorDetailOptions(hl.category)
  if (!options.includes(hl.detail)) {
    hl.detail = options[0]
  }
}

/**
 * 為瀑布新增一組 HandLine（首筆預設同主工作站岸別，續增自動左↔右岸交替）
 */
function addWaterfallHandline(wf) {
  if (!Array.isArray(wf.handlines)) {
    wf.handlines = []
  }
  const defaultSide = wf.anchors?.[0]?.side || '左岸'
  const nextSide = pickNextBankSide(wf.handlines, defaultSide)
  wf.handlines.push({
    side: nextSide,
    category: 'artificial',
    detail: '單點',
    length: '',
  })
}

/**
 * 移除指定索引的 HandLine
 */
function removeWaterfallHandline(wf, idx) {
  if (!Array.isArray(wf.handlines)) return
  wf.handlines.splice(idx, 1)
}

/**
 * 格式化單筆固定點／步行摘要文字（含中繼分段與短備註）
 */
function formatSingleAnchorLabel(anc, wf, includeSeparator = true) {
  const detailText =
    anc.category === 'natural'
      ? `天然(${anc.detail || '繞樹'})`
      : anc.category === 'walk'
        ? `步行(${anc.detail || '下切'})`
        : `人工${anc.detail || '雙點'}`
  let relayPart = ''
  if (Array.isArray(anc.relays) && anc.relays.length > 0) {
    const segs = anc.relays.map((r) => `${Math.max(1, Number(r.dropM) || 0)}m中繼`)
    const rem = getAnchorRemainingDrop(wf, anc)
    if (rem > 0) segs.push(`${rem}m`)
    relayPart = `[${segs.join('+')}]`
  }
  const notePart = anc.note ? `(${anc.note})` : ''
  const sep = includeSeparator ? '・' : ' '
  return `${anc.side}${sep}${detailText}${relayPart}${notePart}`
}

/**
 * 格式化單筆 HandLine 摘要文字
 */
function formatSingleHandlineLabel(hl) {
  const detailText =
    hl.category === 'natural' ? `天然(${hl.detail || '繞樹'})` : `人工${hl.detail || '單點'}`
  const lenNum = Number(hl.length)
  const lenPart = Number.isFinite(lenNum) && lenNum > 0 ? ` ${Math.round(lenNum)}m` : ''
  return `${hl.side} ${detailText}${lenPart}`
}

/**
 * 依路段寬度等級（1~5）回傳中文寬度說明
 */
function getLengthLabel(level) {
  const idx = Math.max(1, Math.min(5, Number(level) || 1))
  return LENGTH_LABELS[idx]
}

/**
 * 通用複選標籤切換：已存在就移除，不存在就加入
 */
function toggleArrayItem(arr, value) {
  const idx = arr.indexOf(value)
  if (idx >= 0) {
    arr.splice(idx, 1)
  } else {
    arr.push(value)
  }
}

/**
 * 瀑布架站／垂降技術標註單選切換（再點一次可取消選取）
 */
function selectSingleTechTag(wf, tag) {
  if (Array.isArray(wf.techTags) && wf.techTags.length === 1 && wf.techTags[0] === tag) {
    wf.techTags = []
  } else {
    wf.techTags = [tag]
  }
}

/**
 * 產生瀑布收合列上的簡短摘要（HandLine ＋ 多岸別固定點 ＋ 瀑底危險）
 */
function summarizeWaterfall(wf) {
  if (wf.shape === 'bypass') {
    return `高繞（${wf.bypassSide === '右岸' ? '右岸' : '左岸'}）`
  }
  const hlList = Array.isArray(wf.handlines) ? wf.handlines : []
  const hlPrefix =
    hlList.length > 0 ? `HL(${hlList.map(formatSingleHandlineLabel).join('／')}) → ` : ''
  const list = Array.isArray(wf.anchors) ? wf.anchors : []
  let anchorSummary = '無固定點'
  if (list.length === 1) {
    anchorSummary = formatSingleAnchorLabel(list[0], wf, true)
  } else if (list.length > 1) {
    anchorSummary = list.map((a) => formatSingleAnchorLabel(a, wf, false)).join(' ／ ')
  }
  const hazardText = wf.baseHazards.length > 0 ? ` ｜ ⚠ ${wf.baseHazards.join('、')}` : ''
  return `${hlPrefix}${anchorSummary}${hazardText}`
}

/**
 * 產生路段收合列上的簡短摘要（寬度等級 ＋ 爬升高度 ＋ 路況 ＋ 危險）
 */
function summarizeSegment(seg) {
  const lengthTag = getLengthLabel(seg.lengthLevel)
  const isAscent = seg.slope === 'ascent'
  const ascentM = Number(seg.ascentHeight) || 0
  const slopeTag = isAscent ? (ascentM > 0 ? `↗ 爬升 +${ascentM}m` : '↗ 上切爬升') : ''
  const terrainText =
    seg.terrains.length > 0
      ? seg.terrains
          .map((t) => {
            if (t === '跳水' && seg.jumpHeight) return `跳水(${seg.jumpHeight}m)`
            if (t === '營地' && seg.campTents) return `營地(${seg.campTents}頂)`
            return t
          })
          .join('、')
      : isAscent
        ? ''
        : '一般溪床'
  const mainText = [slopeTag, terrainText].filter(Boolean).join(' ｜ ')
  const hazardText = seg.hazards.length > 0 ? ` ｜ ⚠ ${seg.hazards.join('、')}` : ''
  return `[${lengthTag}] ${mainText}${hazardText}`
}

/**
 * 整理匯入的路段物件，確保寬度、坡度、路況與水深符合新版規格
 */
function normalizeSegment(raw) {
  const level = Math.max(1, Math.min(5, Number(raw?.lengthLevel) || 2))
  const slope = raw?.slope === 'ascent' ? 'ascent' : 'flat'
  const ascentHeight = Math.max(0, Number(raw?.ascentHeight ?? 20) || 0)
  const waterDepth =
    slope === 'ascent'
      ? 'dry'
      : raw?.waterDepth === 'bottomless'
        ? 'swim'
        : raw?.waterDepth || 'dry'
  const allowedTerrains = slope === 'ascent' ? ASCENT_TERRAIN_OPTIONS : TERRAIN_OPTIONS
  const terrains = Array.isArray(raw?.terrains)
    ? raw.terrains.filter((t) => allowedTerrains.includes(t))
    : []

  return createSegmentNode({
    ...raw,
    id: raw?.id || generateNodeId('seg'),
    type: 'segment',
    expanded: false,
    hidden: Boolean(raw?.hidden),
    lengthLevel: level,
    slope,
    ascentHeight,
    terrains,
    hazards: slope === 'ascent' ? [] : Array.isArray(raw?.hazards) ? raw.hazards : [],
    campTents: raw?.campTents ?? '',
    waterDepth,
  })
}

/**
 * 整理匯入的瀑布物件，確保多岸別固定點動態細項與水深符合新版規格（100% 向下相容舊資料）
 */
function normalizeWaterfall(raw) {
  const category = raw?.anchorCategory || 'artificial'
  const fallbackSide = ['左岸', '中間', '右岸'].includes(raw?.anchorSide) ? raw.anchorSide : '左岸'
  const fallbackDetail =
    category === 'natural' ? '繞樹' : category === 'walk' ? '下切' : '雙點'
  const detail =
    category === 'none'
      ? ''
      : raw?.anchorDetail ||
        (category === 'artificial' && ['單點', '雙點'].includes(raw?.anchorCount)
          ? raw.anchorCount
          : fallbackDetail)

  const anchors = Array.isArray(raw?.anchors)
    ? raw.anchors
        .filter((a) => a && a.category !== 'none')
        .map((a) => sanitizeAnchorItem(a))
    : category === 'none'
      ? []
      : [sanitizeAnchorItem({ side: fallbackSide, category, detail })]

  const handlines = Array.isArray(raw?.handlines)
    ? raw.handlines.filter(Boolean).map((h) => sanitizeHandlineItem(h))
    : []

  const wasTraverseShape = raw?.shape === 'traverse'
  const rawTechTags = Array.isArray(raw?.techTags) ? [...raw.techTags] : ['垂降']
  if (wasTraverseShape && !rawTechTags.includes('橫移')) {
    rawTechTags.push('橫移')
  }

  return createWaterfallNode(raw?.height || 15, {
    ...raw,
    id: raw?.id || generateNodeId('wf'),
    type: 'waterfall',
    shape: wasTraverseShape ? 'vertical' : raw?.shape || 'vertical',
    expanded: false,
    hidden: Boolean(raw?.hidden),
    bypassSide: raw?.bypassSide === '右岸' ? '右岸' : '左岸',
    anchorSide: fallbackSide,
    anchorCategory: category,
    anchorDetail: detail,
    anchors,
    handlines,
    techTags: rawTechTags,
    baseHazards: raw?.shape === 'bypass' ? [] : Array.isArray(raw?.baseHazards) ? raw.baseHazards : [],
    baseWaterDepth:
      raw?.shape === 'bypass'
        ? 'dry'
        : raw?.baseWaterDepth === 'bottomless'
          ? 'swim'
          : raw?.baseWaterDepth || 'dry',
  })
}

/**
 * 將目前的 TOPO 路線資料匯出成 .json 專案檔（v3 獨立節點清單結構）
 */
function exportTopoJson() {
  const payload = {
    version: 3,
    routeInfo: { ...routeInfo },
    items: items.value,
  }

  const blob = new Blob([JSON.stringify(payload, null, 2)], {
    type: 'application/json;charset=utf-8',
  })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  const safeName = (routeInfo.name || 'canyon-topo').trim()
  link.download = `${safeName}-topo-project.json`
  link.href = url
  link.click()
  URL.revokeObjectURL(url)
}

/**
 * 讀取本機 .json 專案檔並還原為節點清單（同時相容舊版 v1/v2）
 */
function handleImportJson(event) {
  const file = event.target.files?.[0]
  if (!file) return

  const reader = new FileReader()
  reader.onload = () => {
    try {
      const parsed = JSON.parse(String(reader.result))
      routeInfo.name = parsed.routeInfo?.name || ''
      routeInfo.note = parsed.routeInfo?.note || ''
      currentCloudRecord.value = null

      if (Array.isArray(parsed.items) && parsed.items.length > 0) {
        items.value = parsed.items.map((node) =>
          node.type === 'waterfall' ? normalizeWaterfall(node) : normalizeSegment(node),
        )
        showToast(`已讀取本機專案檔「${file.name}」`)
        return
      }

      if (Array.isArray(parsed.waterfalls) && parsed.waterfalls.length > 0) {
        const converted = []
        if (parsed.entrySegment && Number(parsed.entrySegment.lengthLevel) !== 0) {
          converted.push(normalizeSegment(parsed.entrySegment))
        }
        parsed.waterfalls.forEach((wf) => {
          converted.push(normalizeWaterfall(wf))
          if (wf.afterSegment && Number(wf.afterSegment.lengthLevel) !== 0) {
            converted.push(normalizeSegment(wf.afterSegment))
          }
        })
        if (converted.length > 0) {
          items.value = converted
          showToast(`已讀取本機專案檔「${file.name}」`)
        }
      }
    } catch {
      errorMessage.value = '讀取 .json 失敗，請確認檔案格式是否正確'
    } finally {
      event.target.value = ''
    }
  }
  reader.readAsText(file)
}

const TOPO_DRAFT_KEY = 'canyon_crest_topo_draft_v1'
let isTopoDraftReady = false

function clearTopoDraft() {
  try {
    localStorage.removeItem(TOPO_DRAFT_KEY)
  } catch {
    // 忽略瀏覽器儲存限制
  }
}

function saveTopoDraft() {
  if (!isTopoDraftReady) return
  try {
    localStorage.setItem(
      TOPO_DRAFT_KEY,
      JSON.stringify({
        routeInfo: { name: routeInfo.name, note: routeInfo.note },
        items: items.value,
        currentCloudRecord: currentCloudRecord.value,
      }),
    )
  } catch {
    // 忽略儲存空間滿或無痕模式限制
  }
}

function restoreTopoDraft() {
  try {
    const raw = localStorage.getItem(TOPO_DRAFT_KEY)
    if (!raw) return
    const parsed = JSON.parse(raw)
    if (!Array.isArray(parsed.items) || parsed.items.length === 0) return

    routeInfo.name = parsed.routeInfo?.name || ''
    routeInfo.note = parsed.routeInfo?.note || ''
    items.value = parsed.items.map((node) => {
      const normalized =
        node.type === 'waterfall' ? normalizeWaterfall(node) : normalizeSegment(node)
      return { ...normalized, expanded: Boolean(node.expanded) }
    })
    currentCloudRecord.value =
      parsed.currentCloudRecord && parsed.currentCloudRecord.id
        ? parsed.currentCloudRecord
        : null
  } catch {
    // 忽略損壞的草稿資料
  }
}

watch(
  [() => routeInfo.name, () => routeInfo.note, items, currentCloudRecord],
  () => {
    saveTopoDraft()
  },
  { deep: true },
)

onMounted(() => {
  restoreTopoDraft()
  isTopoDraftReady = true
  fetchCloudRecords()
})

onBeforeUnmount(() => {
  if (toastTimer) {
    clearTimeout(toastTimer)
  }
})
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

.topo-header-top {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}

.cloud-active-badge {
  background-color: #eef2ff;
  color: #4338ca;
  font-size: 0.76rem;
  font-weight: 700;
  padding: 3px 10px;
  border-radius: 999px;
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

.error-banner {
  background-color: #fef2f2;
  border: 1px solid #fecaca;
  color: #b91c1c;
  padding: 12px 16px;
  border-radius: 8px;
  font-size: 0.9rem;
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
.select-input,
.textarea-input {
  padding: 7px 10px;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  font-size: 0.86rem;
  font-family: inherit;
  color: #0f172a;
  background-color: #ffffff;
  box-sizing: border-box;
}

.textarea-input {
  width: 100%;
  resize: vertical;
}

.small-num {
  width: 96px;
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
  white-space: nowrap;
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
  white-space: nowrap;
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
  scroll-margin-top: 16px;
}

.node-insert-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px;
  padding-top: 10px;
  margin-top: 2px;
  border-top: 1px dashed #e2e8f0;
}

.insert-hint {
  font-size: 0.76rem;
  font-weight: 600;
  color: #64748b;
}

.insert-actions {
  display: flex;
  gap: 6px;
}

.btn-insert-segment,
.btn-insert-waterfall {
  padding: 4px 10px;
  border-radius: 999px;
  font-size: 0.78rem;
  font-weight: 700;
  cursor: pointer;
  white-space: nowrap;
}

.btn-insert-segment {
  background-color: #f0fdf4;
  color: #15803d;
  border: 1px solid #bbf7d0;
}

.btn-insert-segment:hover {
  background-color: #dcfce7;
}

.btn-insert-waterfall {
  background-color: #f0f9ff;
  color: #0369a1;
  border: 1px solid #bae6fd;
}

.btn-insert-waterfall:hover {
  background-color: #e0f2fe;
}

.nodes-append-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px;
  padding: 10px 14px;
  border: 1px dashed #cbd5e1;
  border-radius: 10px;
  background-color: #f8fafc;
}

.append-hint {
  font-size: 0.8rem;
  font-weight: 600;
  color: #64748b;
}

.append-actions {
  display: flex;
  gap: 8px;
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
  flex: 1;
  min-width: 0;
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
  overflow-wrap: anywhere;
}

.node-ops {
  display: flex;
  align-items: center;
  gap: 4px;
  flex-shrink: 0;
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
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 4px;
  white-space: nowrap;
  flex-shrink: 0;
}

.hide-toggle-icon {
  width: 15px;
  height: 15px;
  flex-shrink: 0;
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
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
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

.btn-primary:hover:not(:disabled) {
  background-color: #0369a1;
}

.btn-primary:disabled,
.btn-secondary:disabled {
  opacity: 0.6;
  cursor: not-allowed;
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

.btn-secondary:hover:not(:disabled) {
  background-color: #f1f5f9;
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

/* ===== 右側固定垂直置中功能列 ===== */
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

.toolbar-divider {
  width: 24px;
  height: 1px;
  background-color: #e2e8f0;
  margin: 2px 0;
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
  box-sizing: border-box;
}

.toolbar-btn:hover:not(:disabled) {
  transform: translateY(-1px);
}

.toolbar-btn:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}

.toolbar-3d {
  background-color: #0284c7;
  color: #ffffff;
  border-color: #0284c7;
}

.toolbar-3d:hover {
  background-color: #0369a1;
  border-color: #0369a1;
}

.toolbar-new {
  background-color: #f0fdf4;
  color: #15803d;
  border-color: #86efac;
}

.toolbar-new:hover {
  background-color: #dcfce7;
}

.toolbar-history {
  background-color: #f1f5f9;
  color: #0f172a;
  border-color: #cbd5e1;
}

.toolbar-history:hover {
  background-color: #e2e8f0;
}

.toolbar-cloud {
  background-color: #4f46e5;
  color: #ffffff;
}

.toolbar-cloud:hover:not(:disabled) {
  background-color: #4338ca;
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

.toolbar-badge {
  position: absolute;
  top: -4px;
  right: -4px;
  min-width: 18px;
  height: 18px;
  padding: 0 4px;
  border-radius: 999px;
  background-color: #0284c7;
  color: #ffffff;
  font-size: 0.68rem;
  font-weight: 700;
  line-height: 14px;
  text-align: center;
  border: 2px solid #ffffff;
  box-sizing: border-box;
}

.mobile-label {
  display: none;
}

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

/* ===== 底部浮動通知（Toast） ===== */
.bottom-toast {
  position: fixed;
  left: 50%;
  bottom: 24px;
  transform: translateX(-50%);
  z-index: 1850;
  max-width: min(640px, calc(100vw - 32px));
  background-color: #0f172a;
  color: #f8fafc;
  padding: 11px 16px;
  border-radius: 12px;
  box-shadow: 0 12px 28px rgba(15, 23, 42, 0.24);
  display: flex;
  align-items: center;
  gap: 12px;
  font-size: 0.88rem;
  line-height: 1.45;
}

.toast-text {
  word-break: break-word;
}

.toast-close {
  background: none;
  border: none;
  color: #94a3b8;
  font-size: 0.95rem;
  cursor: pointer;
  padding: 2px 4px;
  flex-shrink: 0;
}

.toast-close:hover {
  color: #ffffff;
}

.toast-slide-enter-active,
.toast-slide-leave-active {
  transition:
    opacity 0.22s ease,
    transform 0.22s ease;
}

.toast-slide-enter-from,
.toast-slide-leave-to {
  opacity: 0;
  transform: translate(-50%, 16px);
}

/* ===== 側滑抽屜：雲端共享 TOPO 紀錄 ===== */
.drawer-backdrop {
  position: fixed;
  inset: 0;
  background-color: rgba(15, 23, 42, 0.45);
  display: flex;
  justify-content: flex-end;
  z-index: 1600;
}

.history-drawer {
  width: 100%;
  max-width: 440px;
  height: 100%;
  background-color: #ffffff;
  display: flex;
  flex-direction: column;
  box-shadow: -8px 0 28px rgba(15, 23, 42, 0.16);
}

.drawer-header {
  padding: 18px 20px;
  border-bottom: 1px solid #e2e8f0;
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
}

.drawer-header h3 {
  margin: 0;
  font-size: 1.08rem;
  color: #0f172a;
}

.drawer-sub {
  margin: 4px 0 0;
  font-size: 0.78rem;
  color: #64748b;
}

.drawer-controls {
  padding: 14px 20px;
  border-bottom: 1px solid #f1f5f9;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.drawer-tabs {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

.drawer-tab {
  padding: 5px 12px;
  border-radius: 999px;
  border: 1px solid #cbd5e1;
  background-color: #ffffff;
  color: #475569;
  font-size: 0.8rem;
  font-weight: 600;
  cursor: pointer;
}

.drawer-tab.active {
  background-color: #0284c7;
  border-color: #0284c7;
  color: #ffffff;
}

.drawer-body {
  flex: 1;
  overflow-y: auto;
  padding: 16px 20px;
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.history-empty {
  text-align: center;
  padding: 28px 16px;
  font-size: 0.88rem;
  color: #94a3b8;
}

.history-card {
  background-color: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  padding: 13px 14px;
  display: flex;
  flex-direction: column;
  gap: 8px;
  cursor: pointer;
  transition: all 0.15s;
}

.history-card:hover {
  border-color: #0284c7;
  background-color: #f0f9ff;
}

.history-card.active {
  border-color: #0284c7;
  background-color: #e0f2fe;
}

.history-card-top {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 8px;
}

.history-title-wrap {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}

.history-card-title {
  font-size: 0.95rem;
  color: #0f172a;
  word-break: break-word;
}

.active-pill {
  font-size: 0.72rem;
  font-weight: 700;
  background-color: #0284c7;
  color: #ffffff;
  padding: 1px 7px;
  border-radius: 999px;
}

.author-tag {
  font-size: 0.76rem;
  font-weight: 600;
  color: #0369a1;
  background-color: #e0f2fe;
  padding: 2px 8px;
  border-radius: 999px;
  white-space: nowrap;
  flex-shrink: 0;
}

.history-card-desc {
  margin: 0;
  font-size: 0.82rem;
  color: #475569;
  line-height: 1.45;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.history-card-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  font-size: 0.8rem;
  font-weight: 600;
  color: #334155;
}

.history-card-footer {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  padding-top: 6px;
  border-top: 1px dashed #cbd5e1;
}

.history-time {
  font-size: 0.75rem;
  color: #64748b;
}

.history-card-btns {
  display: flex;
  gap: 6px;
}

.history-load-btn {
  background-color: #0284c7;
  color: #ffffff;
  border: none;
  padding: 4px 10px;
  border-radius: 6px;
  font-size: 0.76rem;
  font-weight: 600;
  cursor: pointer;
}

.history-load-btn:hover {
  background-color: #0369a1;
}

.history-del-btn {
  background-color: #fff1f2;
  color: #be123c;
  border: 1px solid #fecdd3;
  padding: 4px 10px;
  border-radius: 6px;
  font-size: 0.76rem;
  font-weight: 600;
  cursor: pointer;
}

.history-del-btn:hover {
  background-color: #ffe4e6;
}

/* ===== 儲存至雲端彈窗 ===== */
.modal-backdrop {
  position: fixed;
  inset: 0;
  background-color: rgba(15, 23, 42, 0.45);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 16px;
  z-index: 1700;
}

.modal-card {
  background-color: #ffffff;
  width: 100%;
  max-width: 500px;
  max-height: 90vh;
  overflow-y: auto;
  border-radius: 14px;
  padding: 22px;
  box-shadow: 0 20px 25px -5px rgba(15, 23, 42, 0.15);
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.modal-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.modal-header h3 {
  margin: 0;
  font-size: 1.08rem;
  color: #0f172a;
}

.btn-close {
  background: none;
  border: none;
  font-size: 1.1rem;
  color: #64748b;
  cursor: pointer;
}

.cloud-summary-box {
  background-color: #eef2ff;
  border: 1px solid #c7d2fe;
  color: #3730a3;
  border-radius: 8px;
  padding: 10px 12px;
  font-size: 0.83rem;
  font-weight: 600;
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
}

.form-group {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.form-group label {
  font-size: 0.85rem;
  font-weight: 600;
  color: #334155;
}

.save-mode-group {
  display: flex;
  flex-direction: column;
  gap: 8px;
  background-color: #f8fafc;
  padding: 10px 12px;
  border-radius: 8px;
  border: 1px solid #e2e8f0;
}

.radio-option {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.88rem;
  font-weight: 500 !important;
  color: #1e293b !important;
  cursor: pointer;
}

.modal-footer {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  margin-top: 4px;
}

@media (max-width: 720px) {
  .field-wide {
    grid-column: span 1;
  }
}

/* 手機版：浮動功能列改為底部橫排，並預留底部空間避免遮擋 */
@media (max-width: 768px) {
  .topo-page {
    padding: 16px 14px 96px;
  }

  .panel-card {
    padding: 14px 12px;
  }

  .nodes-append-bar {
    padding: 10px;
  }

  .append-hint {
    display: none;
  }

  .append-actions {
    width: 100%;
  }

  .btn-append {
    flex: 1;
    padding: 9px 10px;
    text-align: center;
  }

  .node-header {
    align-items: flex-start;
    padding: 10px 10px;
    gap: 8px;
  }

  .btn-hide-toggle {
    width: 28px;
    padding: 0;
  }

  .hide-toggle-label {
    display: none;
  }

  .floating-toolbar {
    right: 8px;
    left: 8px;
    bottom: 8px;
    top: auto;
    transform: none;
    flex-direction: row;
    justify-content: center;
    padding: 6px 8px;
    padding-bottom: max(6px, env(safe-area-inset-bottom));
    border-radius: 16px;
    gap: 6px;
  }

  .toolbar-divider {
    width: 1px;
    height: 26px;
    margin: 0 2px;
  }

  .toolbar-btn {
    flex: 1;
    max-width: 80px;
    width: auto;
    height: 44px;
    padding: 4px 2px;
    gap: 2px;
    border-radius: 10px;
  }

  .toolbar-icon {
    width: 16px;
    height: 16px;
  }

  .toolbar-badge {
    top: -3px;
    right: 4px;
    min-width: 16px;
    height: 16px;
    font-size: 0.62rem;
    line-height: 12px;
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

  .bottom-toast {
    bottom: 72px;
    font-size: 0.82rem;
    padding: 9px 13px;
  }
}

/* 多岸別固定點清單 */
.anchors-box {
  background-color: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  padding: 10px 12px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.anchors-box-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
}

.btn-add-anchor {
  background-color: #f0f9ff;
  color: #0369a1;
  border: 1px solid #bae6fd;
  border-radius: 7px;
  padding: 4px 10px;
  font-size: 0.78rem;
  font-weight: 700;
  cursor: pointer;
  transition: all 0.15s;
}

.btn-add-anchor:hover {
  background-color: #e0f2fe;
  border-color: #7dd3fc;
}

.anchors-empty-hint {
  font-size: 0.82rem;
  color: #64748b;
  padding: 4px 2px;
}

.anchors-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.anchor-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.anchor-select {
  min-width: 108px;
}

.anchor-item-block {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.anchor-note-input {
  flex: 1 1 140px;
  min-width: 120px;
  max-width: 220px;
}

.btn-add-relay {
  background-color: #faf5ff;
  color: #7c3aed;
  border: 1px solid #d8b4fe;
  border-radius: 7px;
  padding: 5px 9px;
  font-size: 0.76rem;
  font-weight: 700;
  cursor: pointer;
  white-space: nowrap;
  transition: all 0.15s;
}

.btn-add-relay:hover {
  background-color: #f3e8ff;
  border-color: #c084fc;
}

.relay-sub-list {
  margin-left: 16px;
  padding-left: 10px;
  border-left: 2.5px solid #c084fc;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.relay-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.relay-badge {
  font-size: 0.76rem;
  font-weight: 700;
  color: #7c3aed;
  white-space: nowrap;
}

.relay-drop-wrap {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 0.8rem;
  font-weight: 600;
  color: #334155;
}

.relay-drop-input {
  width: 68px;
  padding: 5px 8px;
}

.relay-select {
  min-width: 96px;
}

.relay-remain-tag {
  font-size: 0.76rem;
  font-weight: 700;
  color: #6d28d9;
  background-color: #f3e8ff;
  padding: 3px 8px;
  border-radius: 999px;
  white-space: nowrap;
}

.relay-remain-tag.warn {
  color: #b45309;
  background-color: #fef3c7;
}

.btn-remove-relay {
  width: 26px;
  height: 26px;
  font-size: 0.76rem;
}

.btn-remove-anchor {
  width: 30px;
  height: 30px;
  border-radius: 7px;
  border: 1px solid #fecaca;
  background-color: #ffffff;
  color: #dc2626;
  font-size: 0.82rem;
  font-weight: 700;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  transition: all 0.15s;
}

.btn-remove-anchor:hover {
  background-color: #fef2f2;
  border-color: #f87171;
}

.main-anchors-box {
  background-color: #f0f9ff;
  border-color: #bae6fd;
}

.main-anchors-label {
  color: #0369a1;
  font-weight: 700;
}

.handline-box {
  background-color: #f8fafc;
  border-color: #e2e8f0;
}

.handline-label {
  color: #475569;
}

.btn-add-handline {
  background-color: #ffffff;
  color: #475569;
  border-color: #cbd5e1;
}

.btn-add-handline:hover {
  background-color: #f1f5f9;
  border-color: #94a3b8;
  color: #0f172a;
}

.hl-length-input {
  width: 118px;
}
</style>
