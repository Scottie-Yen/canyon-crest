<template>
  <div class="planner-page">
    <!-- 頂部標題列（主要操作已移至右側固定浮動功能列） -->
    <header class="planner-header">
      <h1 class="page-title">百岳上河行程規劃與時間試算</h1>
      <p class="page-subtitle">
        階段式挑選起點與連接節點，每日獨立管理與新增速度倍率，並可匯出含公式的離線
        Excel
      </p>
    </header>

    <!-- 1. 行程數據總覽（固定置頂） -->
    <section class="stats-overview-grid">
      <div class="stat-pill">
        <span class="stat-label">天數</span>
        <strong>{{ days.length }} 天</strong>
      </div>
      <div class="stat-pill">
        <span class="stat-label">總上河時間</span>
        <strong>{{ formatDuration(tripStats.totalSunriver) }}</strong>
      </div>
      <div class="stat-pill highlight">
        <span class="stat-label">總換算步程（不含休息）</span>
        <strong>{{ formatDuration(tripStats.totalWalking) }}</strong>
      </div>
      <div class="stat-pill">
        <span class="stat-label">
          百岳收錄（{{ tripStats.centuples.length }} 座）
        </span>
        <strong class="centuple-list">
          {{
            tripStats.centuples.length > 0
              ? tripStats.centuples.join("、")
              : "尚未加入"
          }}
        </strong>
      </div>
    </section>

    <!-- 2. 行程名稱與日期（上下換行排列） -->
    <section class="panel-card">
      <div class="meta-stack">
        <label class="field-item">
          <span class="field-label">行程名稱</span>
          <input
            v-model="tripName"
            type="text"
            class="text-input name-field-input"
            placeholder="例如：南一段五日縱走"
          />
        </label>

        <label class="field-item">
          <span class="field-label">D1 出發日期（選填，自動推算每日日期）</span>
          <input
            v-model="startDate"
            type="date"
            class="text-input date-field-input"
          />
        </label>
      </div>
    </section>

    <!-- 3. 階段式選點 ＋ 插入其他活動操作台 -->
    <section class="panel-card builder-card">
      <div class="builder-top-bar">
        <div class="active-day-switcher">
          <span class="builder-badge">目前編輯</span>
          <button
            v-for="(day, dIdx) in days"
            :key="day.id"
            type="button"
            :class="['day-tab-btn', { active: dIdx === activeDayIndex }]"
            @click="activeDayIndex = dIdx"
          >
            {{ day.dayLabel }}
            <span v-if="getDayDateText(dIdx)" class="tab-date">
              {{ getDayDateText(dIdx) }}
            </span>
          </button>

          <button
            v-if="!hasDayZero"
            type="button"
            class="btn-add-day-lite"
            @click="addDayZero"
          >
            ＋ D0 交通
          </button>
          <button type="button" class="btn-add-day-lite" @click="addBlankDay">
            ＋ 新增一天
          </button>
        </div>

        <div class="builder-right-ops">
          <button
            v-if="currentTrailNode"
            type="button"
            class="btn-camp-next"
            @click="campAndStartNextDay"
          >
            在「{{ currentTrailNode }}」紮營，開隔日行程
          </button>
        </div>
      </div>

      <div class="builder-columns">
        <!-- 左側：步道選點（先選起點 -> 只顯示連接節點與正常上河時間） -->
        <div class="builder-box">
          <div class="box-header">
            <h2 class="box-title">
              {{
                !currentTrailNode || isPickingStart
                  ? "選擇登山口／路線起點"
                  : `從「${currentTrailNode}」接續下一站`
              }}
            </h2>

            <!-- 上一步／重選：純 Icon 按鈕，滑鼠懸停顯示文字 -->
            <div v-if="currentTrailNode" class="step-controls">
              <button
                type="button"
                class="btn-icon-tip"
                data-tooltip="上一步"
                aria-label="上一步"
                @click="undoLastRowInActiveDay"
              >
                <svg
                  class="ctrl-svg-icon"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  stroke-width="2"
                  stroke-linecap="round"
                  stroke-linejoin="round"
                >
                  <path d="M9 14L4 9l5-5" />
                  <path d="M20 20v-7a4 4 0 0 0-4-4H4" />
                </svg>
              </button>

              <button
                type="button"
                class="btn-icon-tip"
                :data-tooltip="isPickingStart ? '返回' : '重選'"
                :aria-label="isPickingStart ? '返回' : '重選'"
                @click="isPickingStart = !isPickingStart"
              >
                <svg
                  class="ctrl-svg-icon"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  stroke-width="2"
                  stroke-linecap="round"
                  stroke-linejoin="round"
                >
                  <polyline points="1 4 1 10 7 10" />
                  <path d="M3.51 15a9 9 0 1 0 2.13-9.36L1 10" />
                </svg>
              </button>
            </div>
          </div>

          <!-- 模式 A：挑選起點／登山口 -->
          <div
            v-if="!currentTrailNode || isPickingStart"
            class="start-picker-area"
          >
            <div class="filter-row">
              <select v-model="selectedRouteFilter" class="select-input">
                <option value="ALL">全部路線（26 條）</option>
                <option v-for="r in ALL_ROUTE_NAMES" :key="r" :value="r">
                  {{ r }}
                </option>
              </select>

              <input
                v-model="nodeSearchKeyword"
                type="text"
                class="text-input search-input"
                placeholder="搜尋地標名稱（如：進涇橋、排雲）"
              />

              <label class="checkbox-label">
                <input v-model="onlyShowTrailheads" type="checkbox" />
                <span>只顯示起終點／登山口</span>
              </label>
            </div>

            <div class="node-chips-scroll">
              <button
                v-for="node in filteredStartNodes"
                :key="'start-' + node.name"
                type="button"
                class="start-node-btn"
                @click="selectStartNode(node.name)"
              >
                <span class="node-btn-name">
                  {{ node.name }}
                  <span v-if="node.centuple" class="tag-centuple">百岳</span>
                  <span v-if="node.stay" class="tag-stay">宿</span>
                </span>
                <span class="node-btn-route">{{ node.route }}</span>
              </button>

              <p v-if="filteredStartNodes.length === 0" class="empty-hint">
                找不到符合條件的節點，可取消勾選「只顯示起終點／登山口」或清除關鍵字。
              </p>
            </div>
          </div>

          <!-- 模式 B：接龍模式（只列出連接節點與正常上河時間） -->
          <div v-else class="next-nodes-area">
            <div class="pack-mode-bar">
              <span class="pack-bar-label">點擊加入時預設倍率：</span>
              <button
                v-for="(ratio, rIdx) in activeDayRatios"
                :key="'pick-ratio-' + ratio.id"
                type="button"
                :class="[
                  'pack-toggle-btn',
                  getRatioBadgeTone(rIdx),
                  { active: activeDefaultRatioId === ratio.id }
                ]"
                @click="selectedNextRatioId = ratio.id"
              >
                {{ ratio.label }}（{{ ratio.value }}×）
              </button>
            </div>

            <div class="next-cards-grid">
              <button
                v-for="opt in nextNodeOptions"
                :key="'next-' + opt.name"
                type="button"
                class="next-node-card"
                @click="appendTrailNode(opt)"
              >
                <div class="next-card-top">
                  <strong class="next-node-name">{{ opt.name }}</strong>
                  <div class="next-badges">
                    <span v-if="opt.centuple" class="tag-centuple">百岳</span>
                    <span v-if="opt.stay" class="tag-stay">宿</span>
                    <span v-if="opt.isReturnFallback" class="tag-return">
                      原路返回
                    </span>
                  </div>
                </div>
                <div class="next-card-time">
                  <span>上河 {{ opt.time }} 分</span>
                </div>
              </button>
            </div>
          </div>
        </div>

        <!-- 右側：插入「其他」活動（不改變目前步道位置） -->
        <div class="builder-box custom-box">
          <div class="box-header">
            <h2 class="box-title">插入其他活動／休息／車程</h2>
          </div>
          <p class="custom-desc">
            插入後會累加時間，但不會中斷目前步道接龍位置（例如排完午餐再繼續選下一座山）。
          </p>

          <div class="quick-custom-chips">
            <button
              v-for="preset in CUSTOM_PRESETS"
              :key="preset.label"
              type="button"
              class="preset-chip"
              @click="
                appendCustomActivity(preset.name, preset.minutes, preset.kind)
              "
            >
              ＋ {{ preset.label }}
            </button>
          </div>

          <div class="custom-form-grid">
            <label class="field-item">
              <span class="field-label">活動／地點名稱</span>
              <input
                v-model="customForm.name"
                type="text"
                class="text-input"
                placeholder="例如：吃午餐、梅山管制站"
              />
            </label>

            <label class="field-item">
              <span class="field-label">花費時間 (分鐘)</span>
              <input
                v-model.number="customForm.minutes"
                type="number"
                min="0"
                step="5"
                class="text-input"
              />
            </label>

            <label class="field-item">
              <span class="field-label">類型</span>
              <select v-model="customForm.kind" class="select-input">
                <option value="rest">休息／活動</option>
                <option value="transit">車程／交通</option>
              </select>
            </label>

            <label class="field-item">
              <span class="field-label">備註（選填）</span>
              <input
                v-model="customForm.note"
                type="text"
                class="text-input"
                placeholder="例如：0249車次"
              />
            </label>
          </div>

          <button
            type="button"
            class="btn-add-custom"
            :disabled="!customForm.name.trim()"
            @click="submitCustomForm"
          >
            加入至 {{ activeDay.dayLabel }}
          </button>
        </div>
      </div>
    </section>

    <!-- 4. 多日行程時間表（每日各自設定與新增倍率） -->
    <section class="days-stack">
      <div
        v-for="(day, dIdx) in computedDays"
        :key="day.id"
        :class="['day-card', { 'is-active': dIdx === activeDayIndex }]"
      >
        <!-- 每日卡片標題列 -->
        <div class="day-card-header" @click="activeDayIndex = dIdx">
          <div class="day-title-left">
            <span class="day-badge">
              {{ day.dayLabel }}
              <template v-if="day.dateText"> {{ day.dateText }}</template>
            </span>

            <input
              v-model="days[dIdx].sectionLabel"
              type="text"
              class="section-label-input"
              placeholder="車程 / 上山"
              @click.stop
            />

            <label class="inline-time-field" @click.stop>
              <span>出發時間</span>
              <input
                v-model="days[dIdx].startTime"
                type="time"
                class="time-input"
              />
            </label>
          </div>

          <div class="day-header-right" @click.stop>
            <button
              type="button"
              class="btn-del-day"
              title="刪除此天"
              :disabled="days.length <= 1"
              @click="removeDay(dIdx)"
            >
              ✕
            </button>
          </div>
        </div>

        <!-- 每日獨立倍率管理列（可編輯數值、名稱，並自由新增倍率如「急速 0.5」） -->
        <div class="day-ratios-strip" @click="activeDayIndex = dIdx">
          <span class="ratios-strip-label">本日倍率：</span>

          <div
            v-for="(ratio, rIdx) in days[dIdx].ratios"
            :key="ratio.id"
            :class="['day-ratio-box', getRatioBadgeTone(rIdx)]"
          >
            <input
              v-model="ratio.label"
              type="text"
              class="ratio-name-input"
              placeholder="名稱"
              @click.stop
            />
            <input
              v-model.number="ratio.value"
              type="number"
              step="0.05"
              min="0.1"
              max="3"
              class="day-ratio-input"
              @click.stop
            />
            <span class="ratio-unit">×</span>
            <button
              v-if="days[dIdx].ratios.length > 1"
              type="button"
              class="btn-del-ratio"
              title="刪除此倍率"
              @click.stop="removeRatioFromDay(dIdx, rIdx)"
            >
              ✕
            </button>
          </div>

          <!-- 新增自訂倍率 -->
          <div
            v-if="addingRatioDayId === day.id"
            class="add-ratio-inline-form"
            @click.stop
          >
            <input
              v-model="newRatioForm.label"
              type="text"
              class="ratio-add-name"
              placeholder="如：急速"
              @keyup.enter="confirmAddRatio(dIdx)"
            />
            <input
              v-model.number="newRatioForm.value"
              type="number"
              step="0.05"
              min="0.1"
              max="3"
              class="ratio-add-val"
              placeholder="0.5"
              @keyup.enter="confirmAddRatio(dIdx)"
            />
            <button
              type="button"
              class="btn-confirm-ratio"
              :disabled="
                !newRatioForm.label.trim() || !(newRatioForm.value > 0)
              "
              @click="confirmAddRatio(dIdx)"
            >
              確定
            </button>
            <button
              type="button"
              class="btn-cancel-ratio"
              @click="addingRatioDayId = ''"
            >
              取消
            </button>
          </div>

          <button
            v-else
            type="button"
            class="btn-add-ratio"
            @click.stop="startAddRatio(day.id)"
          >
            ＋ 新增倍率
          </button>
        </div>

        <!-- 每日行程明細表 -->
        <div class="table-scroll-wrap">
          <table class="schedule-table">
            <thead>
              <tr>
                <th class="col-note">備註</th>
                <th class="col-name">地標／活動</th>
                <th class="col-mode">類型／倍率</th>
                <th class="col-num">上河(分)</th>
                <th class="col-num">換算(分)</th>
                <th class="col-time">預計時間</th>
                <th class="col-ops">操作</th>
              </tr>
            </thead>

            <tbody>
              <tr v-if="day.rows.length === 0">
                <td colspan="7" class="empty-row-cell">
                  此日尚無行程，請在上方選擇起點或插入車程／活動。
                </td>
              </tr>

              <tr
                v-for="(row, rIdx) in day.rows"
                :key="row.id"
                :class="{
                  'row-centuple': row.centuple,
                  'row-custom': row.type === 'custom'
                }"
              >
                <!-- 備註 -->
                <td>
                  <input
                    v-model="days[dIdx].rows[rIdx].note"
                    type="text"
                    class="cell-input"
                    :placeholder="row.centuple ? '百岳' : ''"
                  />
                </td>

                <!-- 地標／活動名稱 -->
                <td>
                  <div class="name-cell-wrap">
                    <input
                      v-model="days[dIdx].rows[rIdx].name"
                      type="text"
                      class="cell-input name-input"
                    />
                    <span v-if="row.centuple" class="tag-centuple">百岳</span>
                    <span v-if="row.stay" class="tag-stay">宿</span>
                  </div>
                </td>

                <!-- 單段套用的倍率下拉 -->
                <td class="center-cell">
                  <select
                    v-if="row.type === 'trail'"
                    v-model="days[dIdx].rows[rIdx].ratioId"
                    class="row-ratio-select"
                  >
                    <option
                      v-for="rt in days[dIdx].ratios"
                      :key="rt.id"
                      :value="rt.id"
                    >
                      {{ rt.label }} ({{ rt.value }}×)
                    </option>
                  </select>
                  <span v-else-if="row.type === 'start'" class="mode-tag start">
                    起點
                  </span>
                  <span v-else class="mode-tag custom">
                    {{ row.kind === "transit" ? "車程" : "其他" }}
                  </span>
                </td>

                <!-- 上河原始時間 -->
                <td class="num-cell">
                  <input
                    v-if="row.type === 'trail'"
                    v-model.number="days[dIdx].rows[rIdx].sunriverTime"
                    type="number"
                    min="0"
                    class="cell-num-input"
                  />
                  <span v-else class="muted-dash">—</span>
                </td>

                <!-- RatioTime 換算後時間 -->
                <td class="num-cell">
                  <strong
                    v-if="row.type === 'trail'"
                    class="ratio-minutes-text"
                  >
                    {{ row.effectiveMinutes }}
                  </strong>
                  <input
                    v-else
                    v-model.number="days[dIdx].rows[rIdx].customMinutes"
                    type="number"
                    min="0"
                    class="cell-num-input"
                    placeholder="0"
                  />
                </td>

                <!-- 預計抵達時刻（純顯示） -->
                <td class="time-cell">
                  <span
                    :class="[
                      'est-time-badge',
                      { 'is-start': rIdx === 0 && day.startTime }
                    ]"
                  >
                    {{ row.estimatedTime || "—" }}
                  </span>
                </td>

                <!-- 刪除單列 -->
                <td class="center-cell">
                  <button
                    type="button"
                    class="btn-row-del"
                    title="刪除此列"
                    @click="removeRow(dIdx, rIdx)"
                  >
                    ✕
                  </button>
                </td>
              </tr>
            </tbody>

            <tfoot v-if="day.rows.length > 0">
              <tr class="summary-foot-row">
                <td colspan="3" class="foot-label">{{ day.dayLabel }} 統計</td>
                <td class="num-cell">
                  <strong>{{ day.summary.sunriverMins }} 分</strong>
                </td>
                <td class="num-cell">
                  <strong class="ratio-minutes-text">
                    {{ day.summary.totalMins }} 分
                  </strong>
                </td>
                <td colspan="2" class="foot-duration">
                  步程 {{ formatDuration(day.summary.walkingMins) }}
                  <span v-if="day.summary.otherMins > 0">
                    ＋ 其他 {{ formatDuration(day.summary.otherMins) }}
                  </span>
                </td>
              </tr>
            </tfoot>
          </table>
        </div>
      </div>
    </section>

    <!-- 5. 右側固定垂直置中功能列（與 GPX 工作台一致，手機版自動改為底部橫排） -->
    <aside class="floating-toolbar" aria-label="功能列">
      <!-- 1. 步程／高差圖 -->
      <button
        type="button"
        class="toolbar-btn toolbar-map"
        @click="openImagesModal"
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
          <path d="M3 18l5-8 4 5 3-4 6 7H3z" />
        </svg>
        <span class="mobile-label">步程圖</span>
        <span class="toolbar-tooltip">步程／高差圖</span>
      </button>

      <div class="toolbar-divider"></div>

      <!-- 2. 讀取 .json -->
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

      <!-- 3. 儲存 .json -->
      <button
        type="button"
        class="toolbar-btn toolbar-save"
        @click="exportPlannerJson"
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

      <div class="toolbar-divider"></div>

      <!-- 4. 複製行程文字 -->
      <button
        type="button"
        :class="['toolbar-btn', 'toolbar-copy', { copied: copySuccess }]"
        @click="copyScheduleText"
      >
        <svg
          v-if="copySuccess"
          class="toolbar-icon"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="2.2"
          stroke-linecap="round"
          stroke-linejoin="round"
        >
          <polyline points="20 6 9 17 4 12" />
        </svg>
        <svg
          v-else
          class="toolbar-icon"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="2"
          stroke-linecap="round"
          stroke-linejoin="round"
        >
          <rect x="9" y="9" width="13" height="13" rx="2" ry="2" />
          <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1" />
        </svg>
        <span class="mobile-label">{{ copySuccess ? "已複製" : "複製" }}</span>
        <span class="toolbar-tooltip">
          {{ copySuccess ? "已複製行程文字" : "複製行程文字" }}
        </span>
      </button>

      <!-- 5. 匯出 Excel (.xlsx) -->
      <button
        type="button"
        :class="['toolbar-btn', 'toolbar-excel', { disabled: isExporting }]"
        :disabled="isExporting"
        @click="handleExportExcel"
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
            d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"
          />
          <polyline points="14 2 14 8 20 8" />
          <line x1="8" y1="13" x2="16" y2="13" />
          <line x1="8" y1="17" x2="16" y2="17" />
        </svg>
        <span class="mobile-label">Excel</span>
        <span class="toolbar-tooltip">
          {{ isExporting ? "產生 Excel 中..." : "匯出 Excel (.xlsx)" }}
        </span>
      </button>
    </aside>

    <!-- 6. 上河步程與高差示意圖快速檢視視窗（掛載於 body 避免外層裁切與無法捲動） -->
    <Teleport to="body">
      <div
        v-if="showImagesModal"
        class="modal-backdrop"
        @click.self="showImagesModal = false"
      >
        <div class="modal-card">
          <div class="modal-header">
            <div>
              <h3 class="modal-title">上河步程與高差示意圖對照</h3>
              <p class="modal-sub">
                可上下捲動檢視完整圖表，或點擊右側連結開啟原圖放大
              </p>
            </div>
            <button
              type="button"
              class="btn-close-modal"
              @click="showImagesModal = false"
            >
              ✕
            </button>
          </div>

          <div class="modal-toolbar">
            <select v-model="imagePreviewRoute" class="select-input">
              <option v-for="r in ALL_ROUTE_NAMES" :key="'img-' + r" :value="r">
                {{ r }}
              </option>
            </select>
          </div>

          <div v-if="currentRouteImages" class="modal-images-list">
            <div
              v-for="(imgUrl, i) in currentRouteImages.Images"
              :key="imgUrl"
              class="ref-image-card"
            >
              <div class="ref-image-title">
                <span>{{ currentRouteImages.Title[i] || "示意圖" }}</span>
                <a :href="imgUrl" target="_blank" rel="noopener noreferrer">
                  開新分頁檢視原圖 ↗
                </a>
              </div>

              <div v-if="failedImageUrls[imgUrl]" class="img-fallback-box">
                <p>因來源網站防盜連或網路限制，無法直接於視窗內載入此圖片。</p>
                <a
                  :href="imgUrl"
                  target="_blank"
                  rel="noopener noreferrer"
                  class="btn-open-raw"
                >
                  直接開啟原圖檢視
                </a>
              </div>

              <img
                v-else
                :src="imgUrl"
                :alt="currentRouteImages.Title[i]"
                class="ref-image"
                referrerpolicy="no-referrer"
                @error="markImageFailed(imgUrl)"
              />
            </div>
          </div>
        </div>
      </div>
    </Teleport>
  </div>
</template>

<script setup>
import { computed, reactive, ref, watch } from "vue";
import { SunriverImages, SunriverMap } from "../data/sunriverData";
import { exportSunriverToExcel } from "../utils/exportSunriverExcel";

const CUSTOM_PRESETS = [
  { label: "小休 15m", name: "休息", minutes: 15, kind: "rest" },
  { label: "拍照 30m", name: "拍照", minutes: 30, kind: "rest" },
  { label: "午餐 30m", name: "午餐", minutes: 30, kind: "rest" },
  { label: "午餐 60m", name: "吃午餐", minutes: 60, kind: "rest" },
  { label: "車程 60m", name: "接駁車程", minutes: 60, kind: "transit" }
];

const ALL_ROUTE_NAMES = Object.keys(SunriverImages);

const TRAILHEAD_KEYWORDS = [
  "登山口",
  "停車場",
  "行車終點",
  "檢查哨",
  "起點",
  "管理站",
  "遊樂區",
  "進涇橋",
  "屯原",
  "武嶺",
  "觀霧",
  "東口",
  "東埔溫泉",
  "思源啞口",
  "克難關",
  "滑訓中心",
  "合歡山莊",
  "環山部落",
  "中興路口",
  "圓環",
  "柵欄",
  "奧萬大遊客中心",
  "岳王亭",
  "栗栖溪",
  "林道0K",
  "萬榮林道36K",
  "水泥路止",
  "武陵山莊",
  "奇萊保線所"
];

/**
 * 產生唯一 ID，確保多日、多倍率與多列操作時 Vue 渲染穩定
 */
function createId(prefix) {
  return `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
}

/**
 * 建立一組預設的單日倍率清單（重裝 1×、輕裝 1×）
 */
function createDefaultRatios() {
  return [
    { id: createId("rt"), label: "重裝", value: 1.0 },
    { id: createId("rt"), label: "輕裝", value: 1.0 }
  ];
}

/**
 * 建立一天的預設資料物件，每一天獨立維護自己的 ratios 清單
 */
function createDay(
  dayLabel,
  sectionLabel = "上山",
  startTime = "06:00",
  rows = [],
  ratios = null
) {
  return {
    id: createId("day"),
    dayLabel,
    sectionLabel,
    startTime,
    ratios: ratios || createDefaultRatios(),
    rows
  };
}

/**
 * 將 "HH:MM" 轉成當日累計分鐘數
 */
function parseTimeToMinutes(timeStr) {
  if (!timeStr || !/^\d{1,2}:\d{2}$/.test(timeStr)) return null;
  const [h, m] = timeStr.split(":").map(Number);
  if (Number.isNaN(h) || Number.isNaN(m)) return null;
  return h * 60 + m;
}

/**
 * 將累計分鐘數格式化為 "HH:MM"（超過 24 小時自動循環）
 */
function formatMinutesToClock(totalMins) {
  if (totalMins === null || totalMins === undefined) return "";
  const normalized = ((Math.round(totalMins) % 1440) + 1440) % 1440;
  const h = Math.floor(normalized / 60);
  const m = normalized % 60;
  return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}`;
}

/**
 * 將分鐘數轉成易讀的「X 時 Y 分」格式
 */
function formatDuration(mins) {
  const safe = Math.max(0, Math.round(mins || 0));
  const h = Math.floor(safe / 60);
  const m = safe % 60;
  if (h === 0) return `${m} 分`;
  if (m === 0) return `${h} 小時`;
  return `${h} 時 ${m} 分`;
}

/**
 * 依倍率索引分配對應的柔和色系類別，方便區分重裝、輕裝與自訂倍率
 */
function getRatioBadgeTone(idx) {
  const tones = [
    "tone-orange",
    "tone-yellow",
    "tone-blue",
    "tone-green",
    "tone-purple"
  ];
  return tones[idx % tones.length];
}

/**
 * 判斷指定節點是否屬於「起終點／登山口」，協助快速篩選起點
 */
function isTrailheadNode(node) {
  if (!node) return false;
  if (TRAILHEAD_KEYWORDS.some((kw) => node.name.includes(kw))) return true;
  if (node.next.some((n) => n.time === 0)) return true;

  const walkEdges = node.next.filter((n) => n.time > 0);
  if (
    walkEdges.length === 1 &&
    !node.centuple &&
    !node.stay &&
    !node.name.endsWith("山") &&
    !node.name.endsWith("峰") &&
    !node.name.includes("水源") &&
    !node.name.includes("池") &&
    !node.name.includes("天堂") &&
    !node.name.includes("堡壘") &&
    !node.name.includes("高登")
  ) {
    return true;
  }
  return false;
}

// ===== 核心響應式狀態 =====
const tripName = ref("百岳縱走行程");
const startDate = ref("");

const days = ref([createDay("D1", "上山", "06:00", [])]);
const activeDayIndex = ref(0);

// 選點操作區狀態
const selectedRouteFilter = ref("ALL");
const nodeSearchKeyword = ref("");
const onlyShowTrailheads = ref(true);
const isPickingStart = ref(false);
const selectedNextRatioId = ref("");

// 新增單日自訂倍率的內聯表單狀態
const addingRatioDayId = ref("");
const newRatioForm = reactive({
  label: "",
  value: 0.8
});

// 插入其他活動表單
const customForm = ref({
  name: "",
  minutes: 30,
  kind: "rest",
  note: ""
});

// 工具列與步程圖彈窗狀態
const copySuccess = ref(false);
const isExporting = ref(false);
const showImagesModal = ref(false);
const imagePreviewRoute = ref(ALL_ROUTE_NAMES[0]);
const failedImageUrls = reactive({});

// 切換路線篩選時，同步步程圖預覽的預設路線
watch(selectedRouteFilter, (val) => {
  if (val && val !== "ALL" && SunriverImages[val]) {
    imagePreviewRoute.value = val;
  }
});

// 切換編輯天數時，自動將「點擊加入時預設倍率」重設為該天的第一個倍率
watch(activeDayIndex, () => {
  const firstRatio = activeDay.value?.ratios?.[0];
  selectedNextRatioId.value = firstRatio ? firstRatio.id : "";
});

const hasDayZero = computed(() => days.value.some((d) => d.dayLabel === "D0"));

const activeDay = computed(
  () => days.value[activeDayIndex.value] || days.value[0]
);

const activeDayRatios = computed(() => activeDay.value?.ratios || []);

/**
 * 確保「點擊加入時預設倍率」永遠指向目前編輯日確實存在的倍率 ID
 */
const activeDefaultRatioId = computed(() => {
  const list = activeDayRatios.value;
  if (list.length === 0) return "";
  if (list.some((r) => r.id === selectedNextRatioId.value)) {
    return selectedNextRatioId.value;
  }
  return list[0].id;
});

/**
 * 依據 D1 出發日期推算每一天的 "M/D" 日期文字（有 D0 則自動往前推一天）
 */
function getDayDateText(dayIdx) {
  if (!startDate.value) return "";
  const base = new Date(`${startDate.value}T00:00:00`);
  if (Number.isNaN(base.getTime())) return "";

  const d1Index = days.value.findIndex((d) => d.dayLabel === "D1");
  const offset = d1Index >= 0 ? dayIdx - d1Index : dayIdx;
  const target = new Date(base);
  target.setDate(base.getDate() + offset);
  return `${target.getMonth() + 1}/${target.getDate()}`;
}

/**
 * 取得目前編輯日的最後一筆步道節點（插入「其他」活動不會影響接龍位置）
 */
const lastTrailRowInActiveDay = computed(() => {
  const rows = activeDay.value?.rows || [];
  for (let i = rows.length - 1; i >= 0; i--) {
    if (rows[i].nodeName) {
      return rows[i];
    }
  }
  return null;
});

const currentTrailNode = computed(
  () => lastTrailRowInActiveDay.value?.nodeName || ""
);

/**
 * 篩選可供選擇的起點節點清單
 */
const filteredStartNodes = computed(() => {
  const keyword = nodeSearchKeyword.value.trim().toLowerCase();
  const routeFilter = selectedRouteFilter.value;

  return Object.values(SunriverMap).filter((node) => {
    if (routeFilter !== "ALL") {
      const routeList = (node.route || "").split("、").map((s) => s.trim());
      if (!routeList.includes(routeFilter)) return false;
    }
    if (onlyShowTrailheads.value && !isTrailheadNode(node)) {
      return false;
    }
    if (keyword && !node.name.toLowerCase().includes(keyword)) {
      return false;
    }
    return true;
  });
});

/**
 * 取得目前節點「下一步可前往的連接節點」清單（僅提供正常上河分鐘數）
 */
const nextNodeOptions = computed(() => {
  const curName = currentTrailNode.value;
  if (!curName) return [];

  const node = SunriverMap[curName];
  if (node && Array.isArray(node.next)) {
    return node.next
      .filter((edge) => edge.time > 0)
      .map((edge) => {
        const targetInfo = SunriverMap[edge.name];
        return {
          name: edge.name,
          time: edge.time,
          centuple: Boolean(targetInfo?.centuple),
          stay: Boolean(targetInfo?.stay),
          isReturnFallback: false
        };
      });
  }

  // 防呆：若目標在資料庫無反向定義，提供原路退回前一站
  const prevRow = lastTrailRowInActiveDay.value;
  if (prevRow?.fromNodeName) {
    const prevInfo = SunriverMap[prevRow.fromNodeName];
    return [
      {
        name: prevRow.fromNodeName,
        time: Number(prevRow.sunriverTime) || 0,
        centuple: Boolean(prevInfo?.centuple),
        stay: Boolean(prevInfo?.stay),
        isReturnFallback: true
      }
    ];
  }

  return [];
});

/**
 * 核心即時試算引擎：依各日獨立倍率計算每列換算分鐘數、預計時間與單日統計
 */
const computedDays = computed(() => {
  return days.value.map((day, dIdx) => {
    const ratioLookup = {};
    (day.ratios || []).forEach((r) => {
      ratioLookup[r.id] = Number(r.value) > 0 ? Number(r.value) : 1;
    });
    const fallbackRatio =
      day.ratios?.[0]?.value > 0 ? Number(day.ratios[0].value) : 1;

    let clockMins = null;
    let sunriverMins = 0;
    let walkingMins = 0;
    let otherMins = 0;

    const computedRows = day.rows.map((row, rIdx) => {
      let effectiveMinutes = 0;

      if (row.type === "trail") {
        const sr = Math.max(0, Number(row.sunriverTime) || 0);
        const mult = ratioLookup[row.ratioId] ?? fallbackRatio;
        effectiveMinutes = Math.round(sr * mult);
        sunriverMins += sr;
        walkingMins += effectiveMinutes;
      } else {
        effectiveMinutes = Math.max(0, Number(row.customMinutes) || 0);
        otherMins += effectiveMinutes;
      }

      let estimatedTime = "";
      if (rIdx === 0 && day.startTime) {
        clockMins = parseTimeToMinutes(day.startTime);
        estimatedTime = formatMinutesToClock(clockMins);
      } else if (clockMins !== null) {
        clockMins += effectiveMinutes;
        estimatedTime = formatMinutesToClock(clockMins);
      }

      return {
        ...row,
        effectiveMinutes,
        estimatedTime
      };
    });

    return {
      ...day,
      dateText: getDayDateText(dIdx),
      rows: computedRows,
      summary: {
        sunriverMins,
        walkingMins,
        otherMins,
        totalMins: walkingMins + otherMins
      }
    };
  });
});

/**
 * 彙整整趟行程的總上河時間、總換算步程與不重複百岳清單
 */
const tripStats = computed(() => {
  let totalSunriver = 0;
  let totalWalking = 0;
  const centupleSet = new Set();

  computedDays.value.forEach((day) => {
    totalSunriver += day.summary.sunriverMins;
    totalWalking += day.summary.walkingMins;
    day.rows.forEach((row) => {
      if (row.centuple && row.name) {
        centupleSet.add(row.name);
      }
    });
  });

  return {
    totalSunriver,
    totalWalking,
    centuples: Array.from(centupleSet)
  };
});

const currentRouteImages = computed(
  () => SunriverImages[imagePreviewRoute.value] || null
);

/**
 * 開啟步程／高差圖視窗時重置圖片錯誤紀錄，重新嘗試載入
 */
function openImagesModal() {
  Object.keys(failedImageUrls).forEach((k) => {
    delete failedImageUrls[k];
  });
  showImagesModal.value = true;
}

/**
 * 記錄載入失敗的外部圖檔網址，讓畫面切換顯示直接開原圖的備用按鈕
 */
function markImageFailed(url) {
  failedImageUrls[url] = true;
}

/**
 * 展開指定天數的「新增自訂倍率」內聯表單
 */
function startAddRatio(dayId) {
  addingRatioDayId.value = dayId;
  newRatioForm.label = "";
  newRatioForm.value = 0.8;
}

/**
 * 確認新增一筆自訂倍率（例如：急速 0.5）至指定天數
 */
function confirmAddRatio(dIdx) {
  const label = newRatioForm.label.trim();
  const val = Number(newRatioForm.value);
  if (!label || !(val > 0)) return;

  const newRatio = {
    id: createId("rt"),
    label,
    value: val
  };
  days.value[dIdx].ratios.push(newRatio);

  if (dIdx === activeDayIndex.value) {
    selectedNextRatioId.value = newRatio.id;
  }

  addingRatioDayId.value = "";
  newRatioForm.label = "";
  newRatioForm.value = 0.8;
}

/**
 * 刪除指定天數的某個倍率（至少保留 1 組），並自動將原本套用該倍率的列改回該日第一個倍率
 */
function removeRatioFromDay(dIdx, rIdx) {
  const day = days.value[dIdx];
  if (!day || day.ratios.length <= 1) return;

  const [removed] = day.ratios.splice(rIdx, 1);
  const fallbackId = day.ratios[0].id;

  day.rows.forEach((row) => {
    if (row.type === "trail" && row.ratioId === removed.id) {
      row.ratioId = fallbackId;
    }
  });

  if (selectedNextRatioId.value === removed.id) {
    selectedNextRatioId.value = fallbackId;
  }
}

/**
 * 選擇一個登山口／起點節點，加入目前編輯日並切換為接龍模式
 */
function selectStartNode(nodeName) {
  const info = SunriverMap[nodeName];
  const day = activeDay.value;
  if (!day) return;

  day.rows.push({
    id: createId("row"),
    type: "start",
    nodeName,
    fromNodeName: "",
    name: nodeName,
    ratioId: activeDefaultRatioId.value,
    sunriverTime: null,
    customMinutes: "",
    centuple: Boolean(info?.centuple),
    stay: Boolean(info?.stay),
    kind: "trail",
    note: ""
  });

  const firstRoute = (info?.route || "").split("、")[0]?.trim();
  if (firstRoute && SunriverImages[firstRoute]) {
    imagePreviewRoute.value = firstRoute;
  }

  isPickingStart.value = false;
}

/**
 * 點擊連接節點，依目前選定的預設倍率加入編輯日並推進步道位置
 */
function appendTrailNode(opt) {
  const day = activeDay.value;
  if (!day) return;

  day.rows.push({
    id: createId("row"),
    type: "trail",
    nodeName: opt.name,
    fromNodeName: currentTrailNode.value,
    name: opt.name,
    ratioId: activeDefaultRatioId.value,
    sunriverTime: opt.time,
    customMinutes: "",
    centuple: Boolean(opt.centuple),
    stay: Boolean(opt.stay),
    kind: "trail",
    note: ""
  });
}

/**
 * 插入「其他」自訂活動（休息、午餐、拍照、車程），不改變目前步道接龍位置
 */
function appendCustomActivity(name, minutes, kind = "rest", note = "") {
  const day = activeDay.value;
  if (!day || !name.trim()) return;

  day.rows.push({
    id: createId("row"),
    type: "custom",
    nodeName: "",
    fromNodeName: "",
    name: name.trim(),
    ratioId: "",
    sunriverTime: null,
    customMinutes: Math.max(0, Number(minutes) || 0),
    centuple: false,
    stay: false,
    kind,
    note: note.trim()
  });
}

/**
 * 送出自訂活動表單並清空名稱與備註欄位
 */
function submitCustomForm() {
  if (!customForm.value.name.trim()) return;
  appendCustomActivity(
    customForm.value.name,
    customForm.value.minutes,
    customForm.value.kind,
    customForm.value.note
  );
  customForm.value.name = "";
  customForm.value.note = "";
}

/**
 * 退回目前編輯日的最後一筆行程列
 */
function undoLastRowInActiveDay() {
  const day = activeDay.value;
  if (!day || day.rows.length === 0) return;
  day.rows.pop();
}

/**
 * 在目前停留的節點紮營：自動建立隔日行程，並將該節點帶成隔日起點
 */
function campAndStartNextDay() {
  const stayNode = currentTrailNode.value;
  if (!stayNode) return;

  const info = SunriverMap[stayNode];
  const nextLabel = getNextDayLabel();
  const nextRatios = createDefaultRatios();

  const newDay = createDay(
    nextLabel,
    "上山",
    "05:00",
    [
      {
        id: createId("row"),
        type: "start",
        nodeName: stayNode,
        fromNodeName: "",
        name: stayNode,
        ratioId: nextRatios[0].id,
        sunriverTime: null,
        customMinutes: "",
        centuple: Boolean(info?.centuple),
        stay: Boolean(info?.stay),
        kind: "trail",
        note: ""
      }
    ],
    nextRatios
  );

  days.value.push(newDay);
  activeDayIndex.value = days.value.length - 1;
  isPickingStart.value = false;
}

/**
 * 計算下一個天數標籤（例如已有 D1、D2 則回傳 D3）
 */
function getNextDayLabel() {
  const nums = days.value
    .map((d) => {
      const m = /^D(\d+)$/.exec(d.dayLabel);
      return m ? Number(m[1]) : 0;
    })
    .filter((n) => n >= 0);
  const maxNum = nums.length > 0 ? Math.max(...nums) : 0;
  return `D${maxNum + 1}`;
}

/**
 * 在行程最前方插入 D0 前一日交通日
 */
function addDayZero() {
  if (hasDayZero.value) return;
  days.value.unshift(createDay("D0", "車程", "18:40", []));
  activeDayIndex.value = 0;
}

/**
 * 在尾端新增一天空白行程
 */
function addBlankDay() {
  days.value.push(createDay(getNextDayLabel(), "上山", "05:30", []));
  activeDayIndex.value = days.value.length - 1;
}

/**
 * 刪除指定天數並自動重新整理 D1、D2... 編號（保留 D0）
 */
function removeDay(dIdx) {
  if (days.value.length <= 1) return;
  days.value.splice(dIdx, 1);

  let dayNum = 1;
  days.value.forEach((d) => {
    if (d.dayLabel !== "D0") {
      d.dayLabel = `D${dayNum}`;
      dayNum += 1;
    }
  });

  if (activeDayIndex.value >= days.value.length) {
    activeDayIndex.value = days.value.length - 1;
  }
}

/**
 * 刪除指定天數的某一列行程
 */
function removeRow(dIdx, rIdx) {
  days.value[dIdx]?.rows.splice(rIdx, 1);
}

/**
 * 呼叫 exceljs 工具，匯出帶樣式與每日自訂倍率活公式的 .xlsx 檔案
 */
async function handleExportExcel() {
  if (isExporting.value) return;
  isExporting.value = true;
  try {
    await exportSunriverToExcel({
      tripName: tripName.value,
      days: computedDays.value
    });
  } finally {
    isExporting.value = false;
  }
}

/**
 * 產生純文字多日行程表並複製到剪貼簿，方便直接貼 LINE 群組或給留守人
 */
async function copyScheduleText() {
  const lines = [];
  lines.push(`【${tripName.value || "百岳行程規劃"}】`);
  if (tripStats.value.centuples.length > 0) {
    lines.push(
      `預計百岳（${tripStats.value.centuples.length}座）：${tripStats.value.centuples.join("、")}`
    );
  }
  lines.push("");

  computedDays.value.forEach((day) => {
    const datePart = day.dateText ? ` (${day.dateText})` : "";
    const ratioSummary = (day.ratios || [])
      .map((r) => `${r.label}${r.value}×`)
      .join(" / ");
    lines.push(
      `■ ${day.dayLabel}${datePart} ${day.sectionLabel}（${ratioSummary}）`
    );
    day.rows.forEach((row) => {
      const timePart = row.estimatedTime || "--:--";
      const peakPart = row.centuple ? " [百岳]" : "";
      const minPart =
        row.effectiveMinutes > 0 ? ` (${row.effectiveMinutes}分)` : "";
      const notePart = row.note ? ` - ${row.note}` : "";
      lines.push(`  ${timePart} ${row.name}${peakPart}${minPart}${notePart}`);
    });
    lines.push(
      `  小計：步程 ${formatDuration(day.summary.walkingMins)}` +
        (day.summary.otherMins > 0
          ? ` ＋ 其他 ${formatDuration(day.summary.otherMins)}`
          : "")
    );
    lines.push("");
  });

  try {
    await navigator.clipboard.writeText(lines.join("\n"));
    copySuccess.value = true;
    setTimeout(() => {
      copySuccess.value = false;
    }, 2000);
  } catch {
    // 瀏覽器不允許剪貼簿存取時略過
  }
}

/**
 * 將目前行程資料匯出成 .json 專案檔（v2：每日獨立倍率清單結構）
 */
function exportPlannerJson() {
  const payload = {
    version: 2,
    tripName: tripName.value,
    startDate: startDate.value,
    days: days.value
  };

  const blob = new Blob([JSON.stringify(payload, null, 2)], {
    type: "application/json;charset=utf-8"
  });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  const safeName = (tripName.value || "sunriver-plan")
    .trim()
    .replace(/[\\/:*?"<>|]/g, "_");
  link.download = `${safeName}-plan.json`;
  link.href = url;
  link.click();
  URL.revokeObjectURL(url);
}

/**
 * 解析並還原 .json 行程專案檔（同時向下相容舊版 v1 的重裝／輕裝欄位格式）
 */
function handleImportJson(event) {
  const file = event.target.files?.[0];
  if (!file) return;

  const reader = new FileReader();
  reader.onload = () => {
    try {
      const parsed = JSON.parse(String(reader.result));
      if (!Array.isArray(parsed.days) || parsed.days.length === 0) return;

      tripName.value = parsed.tripName || "百岳縱走行程";
      startDate.value = parsed.startDate || "";

      const oldGlobalHeavy = Number(parsed.globalHeavyRatio) || 1.0;
      const oldGlobalLight = Number(parsed.globalLightRatio) || 1.0;

      days.value = parsed.days.map((d) => {
        if (Array.isArray(d.ratios) && d.ratios.length > 0) {
          return {
            ...d,
            id: d.id || createId("day")
          };
        }

        const heavyId = createId("rt");
        const lightId = createId("rt");
        const hVal =
          Number(d.heavyRatio) > 0 ? Number(d.heavyRatio) : oldGlobalHeavy;
        const lVal =
          Number(d.lightRatio) > 0 ? Number(d.lightRatio) : oldGlobalLight;

        return {
          id: d.id || createId("day"),
          dayLabel: d.dayLabel || "D1",
          sectionLabel: d.sectionLabel || "上山",
          startTime: d.startTime || "06:00",
          ratios: [
            { id: heavyId, label: "重裝", value: hVal },
            { id: lightId, label: "輕裝", value: lVal }
          ],
          rows: (d.rows || []).map((r) => ({
            ...r,
            ratioId: r.packMode === "light" ? lightId : heavyId
          }))
        };
      });

      activeDayIndex.value = 0;
      isPickingStart.value = false;
    } catch {
      // 格式不符時維持現有資料
    } finally {
      event.target.value = "";
    }
  };
  reader.readAsText(file);
}
</script>

<style scoped>
.planner-page {
  max-width: 1240px;
  margin: 0 auto;
  padding: 20px 84px 56px 16px;
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.planner-header {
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
  margin: 0;
  font-size: 0.85rem;
  color: #64748b;
}

/* 最上方統計總覽四格卡片 */
.stats-overview-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
  gap: 10px;
}

.stat-pill {
  background-color: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  padding: 10px 14px;
  display: flex;
  flex-direction: column;
  gap: 3px;
}

.stat-pill.highlight {
  background-color: #f0f9ff;
  border-color: #7dd3fc;
}

.stat-label {
  font-size: 0.74rem;
  color: #64748b;
}

.stat-pill strong {
  font-size: 0.98rem;
  color: #0f172a;
}

.stat-pill.highlight strong {
  color: #0369a1;
}

.centuple-list {
  font-size: 0.86rem !important;
  color: #15803d !important;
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

/* 行程名稱與日期上下換行排列 */
.meta-stack {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.field-item {
  display: flex;
  flex-direction: column;
  gap: 5px;
}

.field-label {
  font-size: 0.78rem;
  font-weight: 700;
  color: #475569;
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

.name-field-input {
  width: 100%;
  max-width: 480px;
}

.date-field-input {
  width: 100%;
  max-width: 240px;
}

/* ===== 階段式選點操作台 ===== */
.builder-top-bar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
  padding-bottom: 12px;
  border-bottom: 1px solid #f1f5f9;
}

.active-day-switcher {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}

.builder-badge {
  font-size: 0.78rem;
  font-weight: 700;
  color: #64748b;
  margin-right: 4px;
}

.day-tab-btn {
  padding: 6px 12px;
  border-radius: 8px;
  border: 1px solid #cbd5e1;
  background-color: #f8fafc;
  color: #334155;
  font-size: 0.84rem;
  font-weight: 600;
  cursor: pointer;
}

.day-tab-btn.active {
  background-color: #0284c7;
  border-color: #0284c7;
  color: #ffffff;
}

.tab-date {
  font-size: 0.74rem;
  opacity: 0.85;
  margin-left: 3px;
}

.btn-add-day-lite {
  padding: 6px 10px;
  border-radius: 8px;
  border: 1px dashed #94a3b8;
  background-color: #ffffff;
  color: #475569;
  font-size: 0.8rem;
  font-weight: 600;
  cursor: pointer;
}

.btn-add-day-lite:hover {
  background-color: #f1f5f9;
}

.btn-camp-next {
  background-color: #fef3c7;
  color: #92400e;
  border: 1px solid #fcd34d;
  padding: 7px 14px;
  border-radius: 8px;
  font-size: 0.84rem;
  font-weight: 700;
  cursor: pointer;
}

.btn-camp-next:hover {
  background-color: #fde68a;
}

.builder-columns {
  display: grid;
  grid-template-columns: 1.55fr 1fr;
  gap: 16px;
}

.builder-box {
  background-color: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  padding: 14px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.box-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.box-title {
  margin: 0;
  font-size: 0.96rem;
  color: #0f172a;
}

.step-controls {
  display: flex;
  gap: 6px;
}

/* 上一步／重選：純 Icon 按鈕，滑鼠懸停顯示文字 */
.btn-icon-tip {
  position: relative;
  width: 32px;
  height: 32px;
  border-radius: 8px;
  border: 1px solid #cbd5e1;
  background-color: #ffffff;
  color: #334155;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  transition:
    background-color 0.15s,
    border-color 0.15s,
    color 0.15s;
}

.btn-icon-tip:hover {
  background-color: #f0f9ff;
  border-color: #0284c7;
  color: #0369a1;
}

.ctrl-svg-icon {
  width: 16px;
  height: 16px;
}

.btn-icon-tip::after {
  content: attr(data-tooltip);
  position: absolute;
  bottom: calc(100% + 7px);
  left: 50%;
  transform: translateX(-50%) translateY(3px);
  background-color: #0f172a;
  color: #ffffff;
  font-size: 0.74rem;
  font-weight: 600;
  white-space: nowrap;
  padding: 4px 8px;
  border-radius: 6px;
  pointer-events: none;
  opacity: 0;
  transition:
    opacity 0.15s ease,
    transform 0.15s ease;
  z-index: 20;
}

.btn-icon-tip:hover::after,
.btn-icon-tip:focus-visible::after {
  opacity: 1;
  transform: translateX(-50%) translateY(0);
}

.filter-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.search-input {
  flex: 1;
  min-width: 150px;
}

.checkbox-label {
  display: flex;
  align-items: center;
  gap: 5px;
  font-size: 0.82rem;
  color: #334155;
  cursor: pointer;
}

.node-chips-scroll {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(175px, 1fr));
  gap: 8px;
  max-height: 220px;
  overflow-y: auto;
  padding-right: 4px;
}

.start-node-btn {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 3px;
  padding: 8px 10px;
  border-radius: 8px;
  border: 1px solid #cbd5e1;
  background-color: #ffffff;
  text-align: left;
  cursor: pointer;
}

.start-node-btn:hover {
  border-color: #0284c7;
  background-color: #f0f9ff;
}

.node-btn-name {
  font-size: 0.85rem;
  font-weight: 700;
  color: #0f172a;
}

.node-btn-route {
  font-size: 0.72rem;
  color: #64748b;
}

.pack-mode-bar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}

.pack-bar-label {
  font-size: 0.8rem;
  font-weight: 600;
  color: #475569;
}

.pack-toggle-btn {
  padding: 5px 12px;
  border-radius: 16px;
  border: 1px solid #cbd5e1;
  background-color: #ffffff;
  color: #475569;
  font-size: 0.8rem;
  font-weight: 600;
  cursor: pointer;
}

.pack-toggle-btn.tone-orange.active {
  background-color: #ffedd5;
  border-color: #f97316;
  color: #c2410c;
}

.pack-toggle-btn.tone-yellow.active {
  background-color: #fef9c3;
  border-color: #eab308;
  color: #a16207;
}

.pack-toggle-btn.tone-blue.active {
  background-color: #e0f2fe;
  border-color: #0284c7;
  color: #0369a1;
}

.pack-toggle-btn.tone-green.active {
  background-color: #dcfce7;
  border-color: #16a34a;
  color: #15803d;
}

.pack-toggle-btn.tone-purple.active {
  background-color: #f3e8ff;
  border-color: #9333ea;
  color: #7e22ce;
}

.next-cards-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(190px, 1fr));
  gap: 10px;
}

.next-node-card {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 11px 12px;
  border-radius: 10px;
  border: 1px solid #bae6fd;
  background-color: #ffffff;
  text-align: left;
  cursor: pointer;
  transition:
    transform 0.1s,
    border-color 0.15s;
}

.next-node-card:hover {
  border-color: #0284c7;
  background-color: #f0f9ff;
  transform: translateY(-1px);
}

.next-card-top {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 6px;
}

.next-node-name {
  font-size: 0.92rem;
  color: #0f172a;
}

.next-badges {
  display: flex;
  gap: 4px;
  flex-shrink: 0;
}

.next-card-time {
  font-size: 0.82rem;
  font-weight: 600;
  color: #475569;
}

.tag-centuple {
  background-color: #dcfce7;
  color: #15803d;
  font-size: 0.7rem;
  font-weight: 700;
  padding: 1px 6px;
  border-radius: 999px;
}

.tag-stay {
  background-color: #fef3c7;
  color: #92400e;
  font-size: 0.7rem;
  font-weight: 700;
  padding: 1px 6px;
  border-radius: 999px;
}

.tag-return {
  background-color: #e2e8f0;
  color: #475569;
  font-size: 0.7rem;
  font-weight: 700;
  padding: 1px 6px;
  border-radius: 999px;
}

/* 自訂活動區 */
.custom-desc {
  margin: 0;
  font-size: 0.78rem;
  color: #64748b;
}

.quick-custom-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.preset-chip {
  padding: 5px 10px;
  border-radius: 16px;
  border: 1px solid #cbd5e1;
  background-color: #ffffff;
  color: #334155;
  font-size: 0.78rem;
  font-weight: 600;
  cursor: pointer;
}

.preset-chip:hover {
  border-color: #0284c7;
  color: #0369a1;
}

.custom-form-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
}

.btn-add-custom {
  background-color: #334155;
  color: #ffffff;
  border: none;
  padding: 8px 14px;
  border-radius: 8px;
  font-size: 0.84rem;
  font-weight: 600;
  cursor: pointer;
}

.btn-add-custom:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

/* ===== 每日卡片、獨立倍率列與表格 ===== */
.days-stack {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.day-card {
  background-color: #ffffff;
  border: 1px solid #cbd5e1;
  border-radius: 12px;
  overflow: hidden;
}

.day-card.is-active {
  border-color: #0284c7;
  box-shadow: 0 0 0 2px rgba(2, 132, 199, 0.14);
}

.day-card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
  padding: 10px 14px;
  background-color: #f8fafc;
  border-bottom: 1px solid #e2e8f0;
  cursor: pointer;
}

.day-title-left {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.day-badge {
  background-color: #fef08a;
  color: #0f172a;
  font-size: 0.86rem;
  font-weight: 800;
  padding: 4px 10px;
  border-radius: 6px;
  border: 1px solid #fde047;
}

.section-label-input {
  width: 82px;
  padding: 4px 8px;
  border-radius: 6px;
  border: 1px solid #93c5fd;
  background-color: #eff6ff;
  color: #1d4ed8;
  font-size: 0.82rem;
  font-weight: 700;
}

.inline-time-field {
  display: flex;
  align-items: center;
  gap: 5px;
  font-size: 0.8rem;
  font-weight: 600;
  color: #475569;
}

.time-input {
  padding: 4px 7px;
  border: 1px solid #fdba74;
  background-color: #fff7ed;
  border-radius: 6px;
  font-size: 0.82rem;
  font-weight: 700;
  color: #c2410c;
}

.btn-del-day {
  width: 26px;
  height: 26px;
  border-radius: 6px;
  border: 1px solid #fecaca;
  background-color: #ffffff;
  color: #dc2626;
  cursor: pointer;
}

.btn-del-day:disabled {
  opacity: 0.35;
  cursor: not-allowed;
}

/* 每日獨立倍率列 */
.day-ratios-strip {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  padding: 9px 14px;
  background-color: #ffffff;
  border-bottom: 1px solid #e2e8f0;
}

.ratios-strip-label {
  font-size: 0.78rem;
  font-weight: 700;
  color: #475569;
}

.day-ratio-box {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 3px 7px;
  border-radius: 8px;
  border: 1px solid transparent;
}

.day-ratio-box.tone-orange {
  background-color: #fff7ed;
  border-color: #fed7aa;
  color: #c2410c;
}

.day-ratio-box.tone-yellow {
  background-color: #fefce8;
  border-color: #fde047;
  color: #a16207;
}

.day-ratio-box.tone-blue {
  background-color: #f0f9ff;
  border-color: #bae6fd;
  color: #0369a1;
}

.day-ratio-box.tone-green {
  background-color: #f0fdf4;
  border-color: #bbf7d0;
  color: #15803d;
}

.day-ratio-box.tone-purple {
  background-color: #faf5ff;
  border-color: #e9d5ff;
  color: #7e22ce;
}

.ratio-name-input {
  width: 52px;
  border: none;
  background: transparent;
  font-size: 0.78rem;
  font-weight: 700;
  color: inherit;
  padding: 2px 3px;
}

.ratio-name-input:focus {
  outline: none;
  background-color: #ffffff;
  border-radius: 4px;
}

.day-ratio-input {
  width: 54px;
  padding: 2px 4px;
  border: 1px solid rgba(15, 23, 42, 0.16);
  border-radius: 5px;
  background-color: #ffffff;
  font-size: 0.78rem;
  font-weight: 700;
  text-align: center;
  color: #0f172a;
}

.ratio-unit {
  font-size: 0.75rem;
  font-weight: 700;
}

.btn-del-ratio {
  border: none;
  background: transparent;
  color: inherit;
  opacity: 0.55;
  cursor: pointer;
  font-size: 0.74rem;
  padding: 0 2px;
}

.btn-del-ratio:hover {
  opacity: 1;
  color: #dc2626;
}

.btn-add-ratio {
  padding: 4px 10px;
  border-radius: 8px;
  border: 1px dashed #94a3b8;
  background-color: #f8fafc;
  color: #334155;
  font-size: 0.78rem;
  font-weight: 600;
  cursor: pointer;
}

.btn-add-ratio:hover {
  border-color: #0284c7;
  color: #0369a1;
  background-color: #f0f9ff;
}

.add-ratio-inline-form {
  display: flex;
  align-items: center;
  gap: 5px;
  padding: 3px 8px;
  border-radius: 8px;
  background-color: #f1f5f9;
  border: 1px solid #cbd5e1;
}

.ratio-add-name {
  width: 72px;
  padding: 3px 6px;
  border: 1px solid #cbd5e1;
  border-radius: 5px;
  font-size: 0.78rem;
}

.ratio-add-val {
  width: 56px;
  padding: 3px 5px;
  border: 1px solid #cbd5e1;
  border-radius: 5px;
  font-size: 0.78rem;
  text-align: center;
}

.btn-confirm-ratio {
  padding: 3px 8px;
  border-radius: 5px;
  border: none;
  background-color: #0284c7;
  color: #ffffff;
  font-size: 0.75rem;
  font-weight: 600;
  cursor: pointer;
}

.btn-confirm-ratio:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

.btn-cancel-ratio {
  padding: 3px 7px;
  border-radius: 5px;
  border: 1px solid #cbd5e1;
  background-color: #ffffff;
  color: #475569;
  font-size: 0.75rem;
  cursor: pointer;
}

.table-scroll-wrap {
  overflow-x: auto;
}

.schedule-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 0.85rem;
}

.schedule-table th {
  background-color: #f1f5f9;
  color: #334155;
  font-weight: 700;
  text-align: left;
  padding: 8px 10px;
  border-bottom: 1px solid #e2e8f0;
  white-space: nowrap;
}

.schedule-table td {
  padding: 7px 10px;
  border-bottom: 1px solid #f1f5f9;
  vertical-align: middle;
}

.row-centuple {
  background-color: #f0fdf4;
}

.row-custom {
  background-color: #fafafa;
}

.col-note {
  width: 150px;
}

.col-mode {
  width: 136px;
  text-align: center !important;
}

.col-num {
  width: 92px;
  text-align: right !important;
}

.col-time {
  width: 100px;
  text-align: center !important;
}

.col-ops {
  width: 56px;
  text-align: center !important;
}

.cell-input {
  width: 100%;
  padding: 4px 7px;
  border: 1px solid transparent;
  border-radius: 6px;
  background-color: transparent;
  font-size: 0.85rem;
  color: #0f172a;
}

.cell-input:hover,
.cell-input:focus {
  border-color: #cbd5e1;
  background-color: #ffffff;
  outline: none;
}

.name-cell-wrap {
  display: flex;
  align-items: center;
  gap: 6px;
}

.name-input {
  font-weight: 600;
}

.center-cell {
  text-align: center;
}

.num-cell {
  text-align: right;
  white-space: nowrap;
}

.cell-num-input {
  width: 64px;
  padding: 4px 6px;
  border: 1px solid #e2e8f0;
  border-radius: 6px;
  text-align: right;
  font-size: 0.84rem;
}

.muted-dash {
  color: #cbd5e1;
}

.ratio-minutes-text {
  color: #7e22ce;
}

.row-ratio-select {
  padding: 3px 6px;
  border-radius: 6px;
  border: 1px solid #cbd5e1;
  background-color: #ffffff;
  font-size: 0.78rem;
  font-weight: 600;
  color: #0f172a;
}

.mode-tag {
  display: inline-block;
  padding: 2px 8px;
  border-radius: 12px;
  font-size: 0.74rem;
  font-weight: 600;
}

.mode-tag.start {
  background-color: #e0f2fe;
  color: #0369a1;
}

.mode-tag.custom {
  background-color: #e2e8f0;
  color: #475569;
}

.time-cell {
  text-align: center;
}

.est-time-badge {
  font-weight: 700;
  color: #0f172a;
  padding: 2px 8px;
  border-radius: 6px;
}

.est-time-badge.is-start {
  background-color: #ffedd5;
  color: #c2410c;
}

.btn-row-del {
  border: none;
  background: transparent;
  color: #94a3b8;
  cursor: pointer;
  font-size: 0.85rem;
}

.btn-row-del:hover {
  color: #dc2626;
}

.empty-row-cell,
.empty-hint {
  text-align: center;
  color: #94a3b8;
  font-size: 0.84rem;
  padding: 18px 10px;
}

.summary-foot-row td {
  background-color: #f8fafc;
  border-top: 1px solid #e2e8f0;
  font-size: 0.82rem;
  color: #334155;
}

.foot-label {
  font-weight: 700;
  text-align: right;
}

.foot-duration {
  font-weight: 600;
  color: #0369a1;
}

/* ===== 右側固定垂直置中功能列（與 GPX 工作台一致） ===== */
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
}

.toolbar-btn:hover:not(.disabled):not(:disabled) {
  transform: translateY(-1px);
}

.toolbar-btn.disabled,
.toolbar-btn:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.toolbar-map {
  color: #0369a1;
  background-color: #f0f9ff;
  border-color: #bae6fd;
}

.toolbar-map:hover {
  background-color: #e0f2fe;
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

.toolbar-copy {
  color: #ffffff;
  background-color: #0284c7;
  border-color: #0284c7;
}

.toolbar-copy:hover {
  background-color: #0369a1;
}

.toolbar-copy.copied {
  background-color: #0f766e;
  border-color: #0f766e;
}

.toolbar-excel {
  color: #ffffff;
  background-color: #15803d;
  border-color: #15803d;
}

.toolbar-excel:hover:not(:disabled) {
  background-color: #166534;
}

.toolbar-icon {
  width: 20px;
  height: 20px;
  flex-shrink: 0;
}

.mobile-label {
  display: none;
}

/* 電腦版滑鼠懸停在右側功能列時，於左側浮出文字提示 */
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

@media (max-width: 900px) {
  .builder-columns {
    grid-template-columns: 1fr;
  }
}

/* 手機版：浮動功能列改為底部橫排，並替頁面底部留出空間避免遮擋 */
@media (max-width: 768px) {
  .planner-page {
    padding: 16px 14px 96px;
  }

  .floating-toolbar {
    right: 12px;
    left: 12px;
    bottom: 12px;
    top: auto;
    transform: none;
    flex-direction: row;
    justify-content: space-around;
    padding: 6px 8px;
    border-radius: 14px;
    gap: 4px;
  }

  .toolbar-divider {
    width: 1px;
    height: 24px;
    margin: 0 2px;
  }

  .toolbar-btn {
    width: auto;
    min-width: 52px;
    height: auto;
    padding: 6px 8px;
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

<!-- Teleport 彈窗掛載在 body 下，使用非 scoped 樣式確保版面寬敞且可正常滾動 -->
<style>
.modal-backdrop {
  position: fixed;
  inset: 0;
  background-color: rgba(15, 23, 42, 0.62);
  z-index: 2500;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 20px;
  box-sizing: border-box;
}

.modal-card {
  width: 94vw;
  max-width: 1180px;
  height: 90vh;
  background-color: #ffffff;
  border-radius: 14px;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  box-shadow: 0 20px 50px rgba(15, 23, 42, 0.35);
}

.modal-header {
  flex-shrink: 0;
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 14px 20px;
  border-bottom: 1px solid #e2e8f0;
}

.modal-title {
  margin: 0;
  font-size: 1.08rem;
  color: #0f172a;
}

.modal-sub {
  margin: 3px 0 0;
  font-size: 0.8rem;
  color: #64748b;
}

.btn-close-modal {
  width: 34px;
  height: 34px;
  border-radius: 8px;
  border: 1px solid #cbd5e1;
  background-color: #ffffff;
  color: #334155;
  font-size: 1rem;
  cursor: pointer;
}

.btn-close-modal:hover {
  background-color: #f1f5f9;
}

.modal-toolbar {
  flex-shrink: 0;
  padding: 10px 20px;
  background-color: #f8fafc;
  border-bottom: 1px solid #e2e8f0;
}

.modal-images-list {
  flex: 1;
  min-height: 0;
  padding: 18px 20px 28px;
  overflow-y: auto;
  overscroll-behavior: contain;
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.ref-image-card {
  flex-shrink: 0;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  overflow: hidden;
  background-color: #ffffff;
}

.ref-image-title {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 9px 14px;
  background-color: #f8fafc;
  border-bottom: 1px solid #e2e8f0;
  font-size: 0.86rem;
  font-weight: 700;
  color: #0f172a;
}

.ref-image-title a {
  font-size: 0.82rem;
  color: #0284c7;
  text-decoration: none;
}

.ref-image {
  display: block;
  width: 100%;
  height: auto;
}

.img-fallback-box {
  padding: 28px 16px;
  text-align: center;
  background-color: #f8fafc;
  color: #475569;
  font-size: 0.86rem;
}

.img-fallback-box p {
  margin: 0 0 12px;
}

.btn-open-raw {
  display: inline-block;
  padding: 7px 14px;
  border-radius: 8px;
  background-color: #0284c7;
  color: #ffffff;
  text-decoration: none;
  font-weight: 600;
  font-size: 0.84rem;
}
</style>
