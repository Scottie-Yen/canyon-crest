<template>
  <div class="planner-page">
    <!-- 頂部標題列（主要操作已移至右側固定浮動功能列） -->
    <header class="planner-header">
      <div class="planner-header-top">
        <h1 class="page-title">百岳上河行程規劃與時間試算</h1>
        <FeatureHelpModal guide-key="sunriver" />
        <span v-if="currentCloudRecord" class="cloud-active-badge">
          ☁️ 雲端紀錄・{{ currentCloudRecord.author_name }}（{{ currentCloudRecord.updated_at }}）
        </span>
        <button
          v-if="currentCloudRecord"
          type="button"
          class="btn-header-new"
          @click="startNewPlan"
        >
          ＋ 開新行程
        </button>
      </div>
      <p class="page-subtitle">
        階段式挑選起點與連接節點，支援拖曳調整行程順序、雲端共享儲存，並可匯出含公式的離線
        Excel
      </p>
    </header>

    <div v-if="errorMessage" class="error-banner">
      {{ errorMessage }}
    </div>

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
        <span v-if="tripStats.matchedCrowdLegs > 0" class="stat-crowd-sub">
          📊 實測配對 {{ tripStats.matchedCrowdLegs }} 段：{{ tripStats.crowdDistanceKm }}km · +{{
            tripStats.crowdAscentM
          }}m / -{{ tripStats.crowdDescentM }}m
        </span>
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
        <div class="builder-day-row">
          <div class="active-day-switcher">
            <button
              v-for="(day, dIdx) in days"
              :key="day.id"
              type="button"
              :class="['day-tab-btn', { active: dIdx === activeDayIndex }]"
              @click="activeDayIndex = dIdx"
            >
              <span v-if="dIdx === activeDayIndex" class="day-active-dot"></span>
              <span>{{ day.dayLabel }}</span>
              <span v-if="getDayDateText(dIdx)" class="tab-date">
                {{ getDayDateText(dIdx) }}
              </span>
              <span v-if="day.sectionLabel" class="tab-section">
                {{ day.sectionLabel }}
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
              v-if="activeDayTrailNode"
              type="button"
              class="btn-camp-next"
              @click="campAndStartNextDay"
            >
              在「{{ activeDayTrailNode }}」紮營，開隔日行程
            </button>
          </div>
        </div>

        <p class="builder-banner-guide">
          先點選上方天數分頁，下方「步道選點」與「插入活動」皆會加入到該天行程
        </p>
      </div>

      <div class="builder-columns">
        <!-- 左側：步道選點（先選起點 -> 只顯示連接節點與正常上河時間） -->
        <div class="builder-box">
          <div class="box-header">
            <div class="box-title-group">
              <h2 class="box-title">
                {{
                  !currentTrailNode || isPickingStart
                    ? "選擇登山口／路線起點"
                    : `從「${currentTrailNode}」接續下一站`
                }}
              </h2>
              <span class="box-day-pill">→ {{ activeDay.dayLabel }}</span>
            </div>

            <!-- 上一步／重選：純 Icon 按鈕，滑鼠懸停顯示文字 -->
            <div v-if="currentTrailNode" class="step-controls">
              <button
                v-if="activeDay.rows.length > 0"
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
                :class="[
                  'next-node-card',
                  { 'is-prev-step': opt.isImmediatePrev && nextNodeOptions.length > 1 }
                ]"
                @click="appendTrailNode(opt)"
              >
                <div class="next-card-top">
                  <strong class="next-node-name">{{ opt.name }}</strong>
                  <div class="next-badges">
                    <span v-if="opt.centuple" class="tag-centuple">百岳</span>
                    <span v-if="opt.stay" class="tag-stay">宿</span>
                    <span
                      v-if="opt.isImmediatePrev && nextNodeOptions.length > 1"
                      class="tag-return"
                    >
                      剛經過
                    </span>
                    <span v-else-if="opt.isReturnFallback" class="tag-return">
                      原路返回
                    </span>
                  </div>
                </div>
                <div class="next-card-time">
                  <span>上河 {{ opt.time }} 分</span>
                </div>
                <div
                  v-if="opt.crowdStat"
                  class="next-card-crowd"
                  :title="`實測 P25～P75：${opt.crowdStat.p25_moving_mins}～${opt.crowdStat.p75_moving_mins} 分`"
                >
                  📊 實測 {{ Math.round(opt.crowdStat.median_moving_mins) }} 分（{{
                    opt.crowdStat.sample_count
                  }}筆）· {{ opt.crowdStat.median_distance_km }}km +{{
                    opt.crowdStat.median_ascent_m
                  }}m
                </div>
              </button>
            </div>
          </div>
        </div>

        <!-- 右側：插入「其他」活動（跟隨上方「目前編輯」天數，並清楚區分一鍵快捷與手動自訂表單） -->
        <div class="builder-box custom-box">
          <div class="box-header custom-box-header">
            <div class="box-title-group">
              <h2 class="box-title">插入其他活動／休息／車程</h2>
              <span class="box-day-pill">→ {{ activeDay.dayLabel }}</span>
            </div>

            <div class="insert-pos-toggle" role="group" aria-label="插入位置">
              <button
                type="button"
                :class="[
                  'pos-toggle-btn',
                  { active: customInsertPosition === 'end' }
                ]"
                @click="customInsertPosition = 'end'"
              >
                加在尾端
              </button>
              <button
                type="button"
                :class="[
                  'pos-toggle-btn',
                  { active: customInsertPosition === 'start' }
                ]"
                @click="customInsertPosition = 'start'"
              >
                加在最前
              </button>
            </div>
          </div>
          <p class="custom-desc">
            插入後會累加時間，但不會中斷目前步道接龍位置（例如排完午餐再繼續選下一座山）。
          </p>

          <!-- 區塊 1：一鍵快速插入（8 格滿版，點擊立即加入所選天數） -->
          <div class="custom-subsection quick-preset-panel">
            <div class="subsection-header">
              <span class="subsection-title">⚡ 一鍵快速插入</span>
              <span class="subsection-hint">點擊直接加入</span>
            </div>
            <div class="quick-custom-chips">
              <button
                v-for="preset in CUSTOM_PRESETS"
                :key="preset.label"
                type="button"
                :class="[
                  'preset-chip',
                  preset.kind === 'transit' ? 'preset-transit' : 'preset-rest'
                ]"
                @click="
                  appendCustomActivity(preset.name, preset.minutes, preset.kind)
                "
              >
                ＋{{ preset.label }}
              </button>
            </div>
          </div>

          <!-- 區塊 2：手動自訂活動／車程表單 -->
          <div class="custom-subsection manual-custom-panel">
            <div class="subsection-header">
              <span class="subsection-title">✏️ 自訂活動／車程</span>
              <span class="subsection-hint">手動填寫後按確認加入</span>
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
              確認加入
            </button>
          </div>
        </div>
      </div>
    </section>

    <!-- 4. 多日行程時間表（每日各自設定與新增倍率） -->
    <section class="days-stack">
      <div
        v-for="(day, dIdx) in computedDays"
        :key="day.id"
        :data-day-card-id="day.id"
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

        <!-- 每日行程明細表（支援拖曳排序與跨日移動） -->
        <div class="table-scroll-wrap">
          <table class="schedule-table">
            <thead>
              <tr>
                <th class="col-drag" title="按住手把拖曳排序"></th>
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
              <tr
                v-if="day.rows.length === 0"
                :data-empty-day-idx="dIdx"
                :class="{ 'drop-empty-active': isEmptyDayDropTarget(dIdx) }"
                @dragover.prevent="onEmptyDayDragOver(dIdx)"
                @drop.prevent="onDropToEmptyDay(dIdx)"
              >
                <td colspan="8" class="empty-row-cell">
                  此日尚無行程，請在上方選擇起點、插入活動，或直接從其他天拖曳行程到此。
                </td>
              </tr>

              <tr
                v-for="(row, rIdx) in day.rows"
                :key="row.id"
                :data-day-idx="dIdx"
                :data-row-idx="rIdx"
                :draggable="dragArmedRowId === row.id"
                :class="{
                  'row-centuple': row.centuple,
                  'row-custom': row.type === 'custom',
                  'row-dragging':
                    draggingState?.dayIdx === dIdx &&
                    draggingState?.rowIdx === rIdx,
                  'drop-before': isDropTarget(dIdx, rIdx, 'before'),
                  'drop-after': isDropTarget(dIdx, rIdx, 'after')
                }"
                @dragstart="onRowDragStart(dIdx, rIdx, $event)"
                @dragover.prevent="onRowDragOver(dIdx, rIdx, $event)"
                @drop.prevent="onRowDrop(dIdx, rIdx)"
                @dragend="onRowDragEnd"
              >
                <!-- 拖曳手把（電腦拖曳＋手機觸控拖曳） -->
                <td class="drag-cell">
                  <button
                    type="button"
                    class="drag-handle-btn"
                    title="按住拖曳調整順序（支援跨日）"
                    aria-label="拖曳調整順序"
                    @mousedown="dragArmedRowId = row.id"
                    @mouseup="dragArmedRowId = ''"
                    @touchstart="onTouchDragStart(dIdx, rIdx, $event)"
                    @touchmove.prevent="onTouchDragMove($event)"
                    @touchend="onTouchDragEnd"
                    @touchcancel="onTouchDragEnd"
                  >
                    <svg
                      class="drag-grip-icon"
                      viewBox="0 0 16 16"
                      fill="currentColor"
                      aria-hidden="true"
                    >
                      <circle cx="5.5" cy="3.5" r="1.3" />
                      <circle cx="10.5" cy="3.5" r="1.3" />
                      <circle cx="5.5" cy="8" r="1.3" />
                      <circle cx="10.5" cy="8" r="1.3" />
                      <circle cx="5.5" cy="12.5" r="1.3" />
                      <circle cx="10.5" cy="12.5" r="1.3" />
                    </svg>
                  </button>
                </td>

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
                      :class="[
                        'cell-input',
                        'name-input',
                        {
                          'origin-blank-input':
                            row.isInitialOriginPlaceholder && !row.name?.trim()
                        }
                      ]"
                      :placeholder="
                        row.isInitialOriginPlaceholder
                          ? '輸入出發地點（如：台中車站，不需要可按 ✕ 刪除）'
                          : ''
                      "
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

                <!-- 置頂／上移／下移／刪除單列 -->
                <td class="center-cell">
                  <div class="row-ops-group">
                    <button
                      type="button"
                      class="btn-row-move"
                      title="移至本日最上方"
                      :disabled="rIdx === 0"
                      @click="moveRowToTop(dIdx, rIdx)"
                    >
                      ⤒
                    </button>
                    <button
                      type="button"
                      class="btn-row-move"
                      title="上移一列"
                      :disabled="rIdx === 0"
                      @click="moveRowStep(dIdx, rIdx, -1)"
                    >
                      ↑
                    </button>
                    <button
                      type="button"
                      class="btn-row-move"
                      title="下移一列"
                      :disabled="rIdx === day.rows.length - 1"
                      @click="moveRowStep(dIdx, rIdx, 1)"
                    >
                      ↓
                    </button>
                    <button
                      type="button"
                      class="btn-row-del"
                      title="刪除此列"
                      @click="removeRow(dIdx, rIdx)"
                    >
                      ✕
                    </button>
                  </div>
                </td>
              </tr>
            </tbody>

            <tfoot v-if="day.rows.length > 0">
              <tr class="summary-foot-row">
                <td colspan="4" class="foot-label">{{ day.dayLabel }} 統計</td>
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

    <!-- 5. 右側固定垂直置中功能列（與 GPX / TOPO 一致，手機版自動改為底部橫排） -->
    <aside class="floating-toolbar" aria-label="功能列">
      <!-- 0. 開啟全新空白行程 -->
      <button type="button" class="toolbar-btn toolbar-new" @click="startNewPlan">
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
        <span class="toolbar-tooltip">開啟新空白行程</span>
      </button>

      <!-- 1. 雲端共享歷史紀錄 -->
      <button
        type="button"
        class="toolbar-btn toolbar-history"
        @click="openHistoryDrawer"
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
          <path d="M3 12a9 9 0 1 0 3-6.7L3 8" />
          <path d="M3 3v5h5" />
          <path d="M12 7v5l4 2" />
        </svg>
        <span v-if="cloudRecords.length > 0" class="toolbar-badge">
          {{ cloudRecords.length }}
        </span>
        <span class="mobile-label">紀錄</span>
        <span class="toolbar-tooltip">
          共享行程紀錄（{{ cloudRecords.length }}）
        </span>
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
          {{ currentCloudRecord?.can_edit ? "更新 / 另存雲端" : "上傳到雲端共享" }}
        </span>
      </button>

      <div class="toolbar-divider"></div>

      <!-- 3. 步程／高差圖 -->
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

      <!-- 4. 讀取 .json -->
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
        <input
          type="file"
          accept=".json,application/json"
          hidden
          @change="handleImportJson"
        />
      </label>

      <!-- 5. 下載 .json -->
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
        <span class="mobile-label">下載</span>
        <span class="toolbar-tooltip">下載本機 .json</span>
      </button>

      <div class="toolbar-divider"></div>

      <!-- 6. 複製行程文字 -->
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

      <!-- 7. 匯出 Excel (.xlsx) -->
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

    <!-- 底部浮動通知（Toast） -->
    <Transition name="toast-slide">
      <div
        v-if="toastMessage"
        class="bottom-toast"
        role="status"
        aria-live="polite"
      >
        <span class="toast-text">✅ {{ toastMessage }}</span>
        <button
          v-if="toastTargetDayId"
          type="button"
          class="toast-jump-btn"
          @click="scrollToDayCard(toastTargetDayId)"
        >
          查看 ↓
        </button>
        <button
          type="button"
          class="toast-close"
          aria-label="關閉通知"
          @click="clearToast"
        >
          ✕
        </button>
      </div>
    </Transition>

    <!-- 側滑抽屜：雲端共享百岳上河行程清單 -->
    <div
      v-if="isHistoryOpen"
      class="drawer-backdrop"
      @mousedown.self="isHistoryOpen = false"
    >
      <div class="history-drawer">
        <div class="drawer-header">
          <div>
            <h3>共享百岳行程紀錄</h3>
            <p class="drawer-sub">
              所有會員共享瀏覽與載入，原上傳者與管理者可修改或刪除
            </p>
          </div>
          <button
            type="button"
            class="btn-close-panel"
            @click="isHistoryOpen = false"
          >
            ✕
          </button>
        </div>

        <div class="drawer-controls">
          <input
            v-model="historySearch"
            type="text"
            class="text-input"
            placeholder="搜尋行程名稱、百岳、備註或上傳者..."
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
          <div
            v-if="isCloudLoading && cloudRecords.length === 0"
            class="history-empty"
          >
            讀取雲端行程紀錄中...
          </div>
          <div
            v-else-if="filteredCloudRecords.length === 0"
            class="history-empty"
          >
            找不到符合條件的行程紀錄
          </div>

          <div
            v-for="rec in filteredCloudRecords"
            :key="rec.id"
            :class="[
              'history-card',
              { active: currentCloudRecord?.id === rec.id }
            ]"
            @click="loadCloudRecord(rec.id)"
          >
            <div class="history-card-top">
              <div class="history-title-wrap">
                <strong class="history-card-title">{{ rec.title }}</strong>
                <span
                  v-if="currentCloudRecord?.id === rec.id"
                  class="active-pill"
                >
                  檢視中
                </span>
              </div>
              <span class="author-tag">👤 {{ rec.author_name }}</span>
            </div>

            <p v-if="rec.note" class="history-card-desc">
              {{ rec.note }}
            </p>

            <div class="history-card-meta">
              <span>📅 {{ rec.day_count }} 天</span>
              <span>🥾 步程 {{ formatDuration(rec.total_walking_mins) }}</span>
              <span v-if="rec.centuples?.length > 0">
                ⛰️ {{ rec.centuples.length }} 座百岳
              </span>
            </div>

            <div v-if="rec.centuples?.length > 0" class="history-peaks-line">
              {{ rec.centuples.join("、") }}
            </div>

            <div class="history-card-footer">
              <span class="history-time">{{
                rec.updated_at || rec.created_at
              }}</span>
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

    <!-- 儲存至雲端彈窗（獨立 class 避免與步程圖彈窗衝突） -->
    <div
      v-if="!isGuest && isSaveModalOpen"
      class="cloud-modal-backdrop"
      @mousedown.self="!isSavingCloud && (isSaveModalOpen = false)"
    >
      <div class="cloud-modal-card">
        <div class="cloud-modal-header">
          <h3>☁️ 儲存行程到雲端共享庫</h3>
          <button
            type="button"
            class="btn-close-panel"
            :disabled="isSavingCloud"
            @click="isSaveModalOpen = false"
          >
            ✕
          </button>
        </div>

        <div class="cloud-summary-box">
          <span>📅 共 {{ days.length }} 天</span>
          <span>⏱ 上河 {{ formatDuration(tripStats.totalSunriver) }}</span>
          <span>🥾 步程 {{ formatDuration(tripStats.totalWalking) }}</span>
          <span>⛰️ {{ tripStats.centuples.length }} 座百岳</span>
        </div>

        <div v-if="currentCloudRecord?.can_edit" class="cloud-form-group">
          <label>儲存方式</label>
          <div class="save-mode-group">
            <label class="radio-option">
              <input
                v-model="saveMode"
                type="radio"
                value="update"
                :disabled="isSavingCloud"
              />
              <span>覆蓋更新「{{ currentCloudRecord.title }}」</span>
            </label>
            <label class="radio-option">
              <input
                v-model="saveMode"
                type="radio"
                value="create"
                :disabled="isSavingCloud"
              />
              <span>另存為一筆新紀錄</span>
            </label>
          </div>
        </div>

        <div class="cloud-form-group">
          <label>行程名稱 *</label>
          <input
            v-model="saveTitle"
            type="text"
            class="text-input"
            maxlength="100"
            :disabled="isSavingCloud"
            placeholder="例如：南一段五日縱走"
          />
        </div>

        <div class="cloud-form-group">
          <label>行程備註（交通／水源／營地說明，選填）</label>
          <textarea
            v-model="saveNote"
            rows="3"
            maxlength="500"
            class="textarea-input"
            :disabled="isSavingCloud"
            placeholder="例如：進涇橋起登、庫哈諾辛山屋有雨水..."
          ></textarea>
        </div>

        <div class="cloud-modal-footer">
          <button
            type="button"
            class="btn-cloud-secondary"
            :disabled="isSavingCloud"
            @click="isSaveModalOpen = false"
          >
            取消
          </button>
          <button
            type="button"
            class="btn-cloud-primary"
            :disabled="isSavingCloud"
            @click="submitCloudSave"
          >
            {{
              isSavingCloud
                ? "儲存中..."
                : saveMode === "update" && currentCloudRecord?.can_edit
                  ? "確認覆蓋更新"
                  : "確認上傳共享"
            }}
          </button>
        </div>
      </div>
    </div>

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
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";
import { SunriverImages, SunriverMap } from "../data/sunriverData";
import { exportSunriverToExcel } from "../utils/exportSunriverExcel";
import FeatureHelpModal from "../components/FeatureHelpModal.vue";
import { useAuth } from "../composables/useAuth";

const { isGuest } = useAuth();

const CUSTOM_PRESETS = [
  { label: "小休 15m", name: "休息", minutes: 15, kind: "rest" },
  { label: "拍照 30m", name: "拍照", minutes: 30, kind: "rest" },
  { label: "拍照 60m", name: "拍照", minutes: 60, kind: "rest" },
  { label: "午餐 30m", name: "午餐", minutes: 30, kind: "rest" },
  { label: "午餐 60m", name: "吃午餐", minutes: 60, kind: "rest" },
  { label: "車程 60m", name: "接駁車程", minutes: 60, kind: "transit" },
  { label: "車程 120m", name: "接駁車程", minutes: 120, kind: "transit" },
  { label: "車程 180m", name: "接駁車程", minutes: 180, kind: "transit" }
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

/**
 * 建立最前面一天（D0 或 D1）預設空出的第 1 列「出發地點」自填欄位
 */
function createBlankOriginRow() {
  return {
    id: createId("row"),
    type: "custom",
    nodeName: "",
    fromNodeName: "",
    name: "",
    ratioId: "",
    sunriverTime: null,
    customMinutes: 0,
    centuple: false,
    stay: false,
    kind: "transit",
    note: "",
    isInitialOriginPlaceholder: true
  };
}

// ===== 核心響應式狀態 =====
const tripName = ref("百岳縱走行程");
const startDate = ref("");

const days = ref([createDay("D1", "上山", "06:00", [createBlankOriginRow()])]);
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

// 插入其他活動表單與插入位置（尾端／最前）
const customInsertPosition = ref("end"); // "end" | "start"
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

// 雲端共享紀錄與通知狀態（比照 GPX / TOPO 模式）
const errorMessage = ref("");
const toastMessage = ref("");
let toastTimer = null;

const cloudRecords = ref([]);
const isCloudLoading = ref(false);
const crowdSegmentStatsMap = ref({});
const isHistoryOpen = ref(false);
const historySearch = ref("");
const historyFilter = ref("all"); // "all" | "mine"
const currentCloudRecord = ref(null);

const isSaveModalOpen = ref(false);
const saveTitle = ref("");
const saveNote = ref("");
const saveMode = ref("create"); // "create" | "update"
const isSavingCloud = ref(false);

// 行程列拖曳排序狀態（支援電腦 HTML5 拖曳與手機觸控拖曳）
const dragArmedRowId = ref("");
const draggingState = ref(null); // { dayIdx, rowIdx }
const dragOverTarget = ref(null); // { dayIdx, rowIdx, position: 'before' | 'after' | 'empty' }

const toastTargetDayId = ref("");

function showToast(message, duration = 3500, targetDayId = "") {
  toastMessage.value = message;
  toastTargetDayId.value = targetDayId;
  if (toastTimer) {
    clearTimeout(toastTimer);
  }
  toastTimer = setTimeout(() => {
    toastMessage.value = "";
    toastTargetDayId.value = "";
    toastTimer = null;
  }, duration);
}

function clearToast() {
  if (toastTimer) {
    clearTimeout(toastTimer);
    toastTimer = null;
  }
  toastMessage.value = "";
  toastTargetDayId.value = "";
}

function scrollToDayCard(dayId) {
  const el = document.querySelector(`[data-day-card-id="${dayId}"]`);
  if (el) {
    el.scrollIntoView({ behavior: "smooth", block: "start" });
  }
  clearToast();
}

async function parseJsonSafe(res) {
  const text = await res.text();
  if (!text) {
    throw new Error(`伺服器無回應（HTTP ${res.status}）`);
  }
  try {
    return JSON.parse(text);
  } catch {
    throw new Error(`伺服器回傳格式錯誤（HTTP ${res.status}）`);
  }
}

const filteredCloudRecords = computed(() => {
  const kw = historySearch.value.trim().toLowerCase();
  return cloudRecords.value.filter((rec) => {
    if (historyFilter.value === "mine" && !rec.is_mine) return false;
    if (!kw) return true;
    const peaksText = Array.isArray(rec.centuples)
      ? rec.centuples.join(" ").toLowerCase()
      : "";
    return (
      (rec.title || "").toLowerCase().includes(kw) ||
      (rec.note || "").toLowerCase().includes(kw) ||
      (rec.author_name || "").toLowerCase().includes(kw) ||
      peaksText.includes(kw)
    );
  });
});

async function fetchCloudRecords() {
  isCloudLoading.value = true;
  try {
    const res = await fetch("/api/sunriver/records", {
      credentials: "same-origin"
    });
    const data = await parseJsonSafe(res);
    if (!res.ok || !data.ok) {
      throw new Error(data.error || "無法載入雲端行程紀錄");
    }
    cloudRecords.value = data.records || [];
  } catch (err) {
    errorMessage.value = err.message || "載入雲端行程紀錄失敗";
  } finally {
    isCloudLoading.value = false;
  }
}

function openHistoryDrawer() {
  isHistoryOpen.value = true;
  fetchCloudRecords();
}

function normalizeDaysList(rawDays, oldGlobalHeavy = 1.0, oldGlobalLight = 1.0) {
  return rawDays.map((d, idx) => {
    if (Array.isArray(d.ratios) && d.ratios.length > 0) {
      return {
        ...d,
        id: d.id || createId("day"),
        dayLabel: d.dayLabel || `D${idx + 1}`,
        sectionLabel: d.sectionLabel || "上山",
        startTime: d.startTime || "06:00",
        rows: Array.isArray(d.rows)
          ? d.rows.map((r) => ({ ...r, id: r.id || createId("row") }))
          : []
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
      dayLabel: d.dayLabel || `D${idx + 1}`,
      sectionLabel: d.sectionLabel || "上山",
      startTime: d.startTime || "06:00",
      ratios: [
        { id: heavyId, label: "重裝", value: hVal },
        { id: lightId, label: "輕裝", value: lVal }
      ],
      rows: (d.rows || []).map((r) => ({
        ...r,
        id: r.id || createId("row"),
        ratioId: r.packMode === "light" ? lightId : heavyId
      }))
    };
  });
}

async function loadCloudRecord(recordId) {
  errorMessage.value = "";
  clearToast();
  isCloudLoading.value = true;

  try {
    const res = await fetch(
      `/api/sunriver/records/${encodeURIComponent(recordId)}`,
      { credentials: "same-origin" }
    );
    const data = await parseJsonSafe(res);
    if (!res.ok || !data.ok || !data.record) {
      throw new Error(data.error || "載入雲端行程紀錄失敗");
    }

    const rec = data.record;
    tripName.value = rec.title || "百岳縱走行程";
    startDate.value = rec.start_date || "";

    if (Array.isArray(rec.days) && rec.days.length > 0) {
      days.value = normalizeDaysList(rec.days);
    } else {
      days.value = [createDay("D1", "上山", "06:00", [])];
    }

    activeDayIndex.value = 0;
    isPickingStart.value = false;
    syncAutoStartRows();
    syncImagePreviewRouteFromTrip();
    currentCloudRecord.value = {
      id: rec.id,
      user_id: rec.user_id,
      title: rec.title,
      note: rec.note || "",
      start_date: rec.start_date || "",
      author_name: rec.author_name,
      can_edit: Boolean(rec.can_edit),
      is_mine: Boolean(rec.is_mine),
      updated_at: rec.updated_at || rec.created_at || ""
    };

    isHistoryOpen.value = false;
    showToast(`已載入雲端行程「${rec.title}」（上傳者：${rec.author_name}）`);
  } catch (err) {
    errorMessage.value = err.message || "載入雲端行程紀錄失敗";
  } finally {
    isCloudLoading.value = false;
  }
}

async function deleteCloudRecord(rec) {
  if (!confirm(`確定要永久刪除雲端行程「${rec.title}」嗎？（無法復原）`)) {
    return;
  }

  errorMessage.value = "";
  try {
    const res = await fetch(
      `/api/sunriver/records/${encodeURIComponent(rec.id)}`,
      {
        method: "DELETE",
        credentials: "same-origin"
      }
    );
    const data = await parseJsonSafe(res);
    if (!res.ok || !data.ok) {
      throw new Error(data.error || "刪除失敗");
    }
    if (currentCloudRecord.value?.id === rec.id) {
      currentCloudRecord.value = null;
    }
    await fetchCloudRecords();
    showToast(`已刪除雲端行程「${rec.title}」`);
  } catch (err) {
    errorMessage.value = err.message || "刪除失敗";
  }
}

function openSaveCloudModal() {
  saveTitle.value =
    tripName.value.trim() || currentCloudRecord.value?.title || "";
  saveNote.value = currentCloudRecord.value?.note || "";
  saveMode.value = currentCloudRecord.value?.can_edit ? "update" : "create";
  isSaveModalOpen.value = true;
}

async function submitCloudSave() {
  const trimmedTitle = saveTitle.value.trim();
  const trimmedNote = saveNote.value.trim();

  if (!trimmedTitle) {
    alert("請輸入行程名稱");
    return;
  }

  const isUpdate =
    saveMode.value === "update" && Boolean(currentCloudRecord.value?.can_edit);

  errorMessage.value = "";
  clearToast();
  isSavingCloud.value = true;

  try {
    const endpoint = isUpdate
      ? `/api/sunriver/records/${encodeURIComponent(currentCloudRecord.value.id)}`
      : "/api/sunriver/records";
    const method = isUpdate ? "PUT" : "POST";

    const res = await fetch(endpoint, {
      method,
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin",
      body: JSON.stringify({
        title: trimmedTitle,
        note: trimmedNote,
        start_date: startDate.value || "",
        days: days.value
      })
    });
    const data = await parseJsonSafe(res);
    if (!res.ok || !data.ok) {
      throw new Error(data.error || "雲端儲存失敗");
    }

    tripName.value = trimmedTitle;
    currentCloudRecord.value = data.record;
    isSaveModalOpen.value = false;

    await fetchCloudRecords();
    showToast(
      isUpdate
        ? `已覆蓋更新雲端行程「${trimmedTitle}」`
        : `已上傳新雲端行程「${trimmedTitle}」`
    );
  } catch (err) {
    errorMessage.value = err.message || "儲存到雲端時發生錯誤";
  } finally {
    isSavingCloud.value = false;
  }
}

function startNewPlan() {
  const confirmText = currentCloudRecord.value
    ? `確定要關閉「${currentCloudRecord.value.title}」並開啟一份全新的空白行程嗎？（未儲存的修改將會清除）`
    : "確定要清空目前行程並開啟一份全新的空白行程嗎？（未儲存的修改將會清除）";

  if (!confirm(confirmText)) {
    return;
  }

  errorMessage.value = "";
  clearToast();
  currentCloudRecord.value = null;
  isHistoryOpen.value = false;
  tripName.value = "百岳縱走行程";
  startDate.value = "";
  days.value = [createDay("D1", "上山", "06:00", [createBlankOriginRow()])];
  activeDayIndex.value = 0;
  isPickingStart.value = false;
  clearSunriverDraft();
  showToast("已開啟全新的空白行程");
}

// 切換路線篩選時，同步步程圖預覽的預設路線
watch(selectedRouteFilter, (val) => {
  if (val && val !== "ALL" && SunriverImages[val]) {
    imagePreviewRoute.value = val;
  }
});

// 切換編輯天數時，自動重設該日預設倍率並退出手動重選起點模式（若有前日終點會直接進入接龍模式）
watch(activeDayIndex, () => {
  const firstRatio = activeDay.value?.ratios?.[0];
  selectedNextRatioId.value = firstRatio ? firstRatio.id : "";
  isPickingStart.value = false;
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

const activeDayTrailNode = computed(
  () => lastTrailRowInActiveDay.value?.nodeName || ""
);

/**
 * 尋找目前編輯日之前最近一天最後停留的步道節點（用於延續前一日進度）
 */
function findLastTrailNodeBefore(dayIdx) {
  for (let i = dayIdx - 1; i >= 0; i--) {
    const day = days.value[i];
    const rows = day?.rows || [];
    for (let j = rows.length - 1; j >= 0; j--) {
      if (rows[j].nodeName) {
        return {
          dayLabel: day.dayLabel,
          nodeName: rows[j].nodeName
        };
      }
    }
  }
  return null;
}

const previousDayTrailInfo = computed(() =>
  findLastTrailNodeBefore(activeDayIndex.value)
);

// 目前接龍基準點：優先使用本日最後步道節點，若本日尚未加入步道則直接預設延續前一日終點
const currentTrailNode = computed(
  () => activeDayTrailNode.value || previousDayTrailInfo.value?.nodeName || ""
);

/**
 * 建立一筆「起點」列物件
 */
function createStartRow(nodeName, ratioId, autoSyncedFromPrev = false, driveMinutes = "") {
  const info = SunriverMap[nodeName];
  return {
    id: createId("row"),
    type: "start",
    nodeName,
    fromNodeName: "",
    name: nodeName,
    ratioId,
    sunriverTime: null,
    customMinutes: driveMinutes,
    centuple: Boolean(info?.centuple),
    stay: Boolean(info?.stay),
    kind: "trail",
    note: "",
    autoSyncedFromPrev
  };
}

/**
 * 自動同步每一天（D2、D3...）的起點列：預設等於前一天的結束地點
 * 若前一日終點變更，且隔日尚未開始排入其他行程，亦自動同步更新隔日起點
 */
function syncAutoStartRows() {
  for (let i = 1; i < days.value.length; i++) {
    const day = days.value[i];
    if (!day || day.dayLabel === "D0" || day.skipAutoStart) continue;
    const prevDay = days.value[i - 1];
    if (!prevDay || prevDay.dayLabel === "D0") continue;

    let prevTrailName = "";
    for (let j = prevDay.rows.length - 1; j >= 0; j--) {
      if (prevDay.rows[j].nodeName) {
        prevTrailName = prevDay.rows[j].nodeName;
        break;
      }
    }
    if (!prevTrailName) continue;

    const fallbackRatioId = day.ratios?.[0]?.id || "";
    if (day.rows.length === 0) {
      day.rows.push(createStartRow(prevTrailName, fallbackRatioId, true));
    } else if (
      day.rows.length === 1 &&
      day.rows[0].type === "start" &&
      day.rows[0].autoSyncedFromPrev &&
      day.rows[0].nodeName !== prevTrailName
    ) {
      day.rows.splice(
        0,
        1,
        createStartRow(prevTrailName, fallbackRatioId, true)
      );
    }
  }
}

// 監聽各天結束節點與列數變化，即時維持「隔日起點＝前日終點」
const daysEndSignature = computed(() =>
  days.value
    .map((d) => {
      let lastNode = "";
      for (let j = d.rows.length - 1; j >= 0; j--) {
        if (d.rows[j].nodeName) {
          lastNode = d.rows[j].nodeName;
          break;
        }
      }
      return `${d.id}:${d.dayLabel}:${d.rows.length}:${lastNode}:${d.skipAutoStart ? 1 : 0}`;
    })
    .join("|")
);

watch(daysEndSignature, () => {
  syncAutoStartRows();
});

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
 * 收集從行程起點至目前編輯日的連續步道足跡（自動合併跨日同點起點），
 * 供下一步節點依行進方向自動排序（新節點優先、剛走過來的上一站排最後）
 */
const trailHistoryUntilActiveDay = computed(() => {
  const history = [];
  const limit = Math.min(activeDayIndex.value, days.value.length - 1);
  for (let i = 0; i <= limit; i++) {
    const rows = days.value[i]?.rows || [];
    rows.forEach((row) => {
      if (row.nodeName && history[history.length - 1] !== row.nodeName) {
        history.push(row.nodeName);
      }
    });
  }
  return history;
});

/**
 * 取得目前節點「下一步可前往的連接節點」清單（僅提供正常上河分鐘數），
 * 並依目前行進方向自動排序：未走過的新節點 > 曾經過的回程節點 > 剛走過來的上一站
 */
const nextNodeOptions = computed(() => {
  const curName = currentTrailNode.value;
  if (!curName) return [];

  const history = trailHistoryUntilActiveDay.value;
  const visitedSet = new Set(history);
  const immediatePrevNode =
    history.length >= 2 && history[history.length - 1] === curName
      ? history[history.length - 2]
      : "";

  const node = SunriverMap[curName];
  if (node && Array.isArray(node.next)) {
    return node.next
      .filter((edge) => edge.time > 0)
      .map((edge, origIdx) => {
        const targetInfo = SunriverMap[edge.name];
        const isImmediatePrev = Boolean(
          immediatePrevNode && edge.name === immediatePrevNode
        );
        const isVisited = visitedSet.has(edge.name);
        const sortRank = isImmediatePrev ? 2 : isVisited ? 1 : 0;
        const crowdStat = crowdSegmentStatsMap.value[`${curName}__${edge.name}`] || null;
        return {
          name: edge.name,
          time: edge.time,
          centuple: Boolean(targetInfo?.centuple),
          stay: Boolean(targetInfo?.stay),
          isReturnFallback: false,
          isImmediatePrev,
          sortRank,
          origIdx,
          crowdStat
        };
      })
      .sort((a, b) => a.sortRank - b.sortRank || a.origIdx - b.origIdx);
  }

  // 防呆：若目標在資料庫無反向定義，提供原路退回前一站
  const prevRow = lastTrailRowInActiveDay.value;
  if (prevRow?.fromNodeName) {
    const prevInfo = SunriverMap[prevRow.fromNodeName];
    const crowdStat =
      crowdSegmentStatsMap.value[`${curName}__${prevRow.fromNodeName}`] || null;
    return [
      {
        name: prevRow.fromNodeName,
        time: Number(prevRow.sunriverTime) || 0,
        centuple: Boolean(prevInfo?.centuple),
        stay: Boolean(prevInfo?.stay),
        isReturnFallback: true,
        isImmediatePrev: false,
        crowdStat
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
      let effectiveMinutes;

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
  let matchedCrowdLegs = 0;
  let crowdDistanceKm = 0;
  let crowdAscentM = 0;
  let crowdDescentM = 0;
  const centupleSet = new Set();

  computedDays.value.forEach((day) => {
    totalSunriver += day.summary.sunriverMins;
    totalWalking += day.summary.walkingMins;
    day.rows.forEach((row) => {
      if (row.centuple && row.name) {
        centupleSet.add(row.name);
      }
      if (row.type === "trail" && row.fromNodeName && row.nodeName) {
        const stat = crowdSegmentStatsMap.value[`${row.fromNodeName}__${row.nodeName}`];
        if (stat) {
          matchedCrowdLegs += 1;
          crowdDistanceKm += Number(stat.median_distance_km) || 0;
          crowdAscentM += Number(stat.median_ascent_m) || 0;
          crowdDescentM += Number(stat.median_descent_m) || 0;
        }
      }
    });
  });

  return {
    totalSunriver,
    totalWalking,
    matchedCrowdLegs,
    crowdDistanceKm: Number(crowdDistanceKm.toFixed(1)),
    crowdAscentM: Math.round(crowdAscentM),
    crowdDescentM: Math.round(crowdDescentM),
    centuples: Array.from(centupleSet)
  };
});

const currentRouteImages = computed(
  () => SunriverImages[imagePreviewRoute.value] || null
);

/**
 * 依據目前行程中所有步道節點（並參考當前節點）自動推斷最相符的上河路線名稱
 */
function detectTripRouteName() {
  const counts = {};
  const addRoutesForNode = (nodeName, weight = 1) => {
    const info = SunriverMap[nodeName];
    if (!info?.route) return;
    info.route
      .split("、")
      .map((s) => s.trim())
      .filter((r) => Boolean(SunriverImages[r]))
      .forEach((r) => {
        counts[r] = (counts[r] || 0) + weight;
      });
  };

  days.value.forEach((day) => {
    (day.rows || []).forEach((row) => {
      if (row.nodeName) {
        addRoutesForNode(row.nodeName, 1);
      } else if (row.name && SunriverMap[row.name]) {
        addRoutesForNode(row.name, 1);
      }
    });
  });

  if (currentTrailNode.value) {
    addRoutesForNode(currentTrailNode.value, 0.5);
  }

  let bestRoute = "";
  let bestScore = 0;
  Object.entries(counts).forEach(([routeName, score]) => {
    if (score > bestScore) {
      bestScore = score;
      bestRoute = routeName;
    }
  });
  return bestRoute;
}

function syncImagePreviewRouteFromTrip() {
  const detected = detectTripRouteName();
  if (detected && SunriverImages[detected]) {
    imagePreviewRoute.value = detected;
  }
}

/**
 * 開啟步程／高差圖視窗時自動切換至目前行程對應路線，並重置圖片錯誤紀錄
 */
function openImagesModal() {
  syncImagePreviewRouteFromTrip();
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

  day.skipAutoStart = false;

  const startRow = createStartRow(nodeName, activeDefaultRatioId.value, false);

  // 若當天目前只有一列自動同步的起點，直接替換避免出現重複起點列
  if (
    day.rows.length === 1 &&
    day.rows[0].type === "start" &&
    day.rows[0].autoSyncedFromPrev
  ) {
    day.rows.splice(0, 1, startRow);
  } else {
    day.rows.push(startRow);
  }

  const firstRoute = (info?.route || "").split("、")[0]?.trim();
  if (firstRoute && SunriverImages[firstRoute]) {
    imagePreviewRoute.value = firstRoute;
  }

  isPickingStart.value = false;
  showToast(`「${nodeName}」已加入下方 ${day.dayLabel} 時間表`, 2600, day.id);
}

/**
 * 點擊連接節點，依目前選定的預設倍率加入編輯日並推進步道位置；
 * 若本日尚未建立起點且係直接延續前一日終點，會自動先補上起點列再接續下一站
 */
function appendTrailNode(opt) {
  const day = activeDay.value;
  if (!day) return;

  const fromName = currentTrailNode.value;

  if (!activeDayTrailNode.value && previousDayTrailInfo.value?.nodeName) {
    const startName = previousDayTrailInfo.value.nodeName;
    const startInfo = SunriverMap[startName];
    day.rows.push({
      id: createId("row"),
      type: "start",
      nodeName: startName,
      fromNodeName: "",
      name: startName,
      ratioId: activeDefaultRatioId.value,
      sunriverTime: null,
      customMinutes: "",
      centuple: Boolean(startInfo?.centuple),
      stay: Boolean(startInfo?.stay),
      kind: "trail",
      note: ""
    });
  }

  day.rows.push({
    id: createId("row"),
    type: "trail",
    nodeName: opt.name,
    fromNodeName: fromName,
    name: opt.name,
    ratioId: activeDefaultRatioId.value,
    sunriverTime: opt.time,
    customMinutes: "",
    centuple: Boolean(opt.centuple),
    stay: Boolean(opt.stay),
    kind: "trail",
    note: ""
  });
  showToast(`「${opt.name}」已加入下方 ${day.dayLabel} 時間表`, 2600, day.id);
}

/**
 * 插入「其他」自訂活動（休息、午餐、拍照、車程）至目前編輯天數，可選加在尾端或最前，不改變目前步道接龍位置
 */
function appendCustomActivity(name, minutes, kind = "rest", note = "") {
  const day = activeDay.value;
  if (!day || !name.trim()) return;

  const newRow = {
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
  };

  if (customInsertPosition.value === "start") {
    day.rows.unshift(newRow);
  } else {
    day.rows.push(newRow);
  }
  showToast(`「${newRow.name}」已加入下方 ${day.dayLabel} 時間表`, 2600, day.id);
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
  showToast(`已在「${stayNode}」紮營並開啟下方 ${newDay.dayLabel} 時間表`, 2600, newDay.id);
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
 * 在行程最前方插入 D0 前一日交通日：預設空出第 1 列出發地欄位，並清掉原 D1 尚未填寫的預設空白出發列
 */
function addDayZero() {
  if (hasDayZero.value) return;
  const firstDay = days.value[0];
  if (firstDay?.rows?.length > 0) {
    const r0 = firstDay.rows[0];
    if (r0.isInitialOriginPlaceholder && !r0.name?.trim() && !r0.note?.trim()) {
      firstDay.rows.shift();
    }
  }
  days.value.unshift(createDay("D0", "車程", "18:40", [createBlankOriginRow()]));
  activeDayIndex.value = 0;
}

/**
 * 在尾端新增一天行程：若前一天已有步道終點，自動延續該節點作為隔日起點以便無縫接龍
 */
function addBlankDay() {
  const prevTrail = findLastTrailNodeBefore(days.value.length);
  const nextLabel = getNextDayLabel();
  const nextRatios = createDefaultRatios();

  if (prevTrail?.nodeName) {
    const newDay = createDay(
      nextLabel,
      "上山",
      "05:30",
      [createStartRow(prevTrail.nodeName, nextRatios[0].id, true)],
      nextRatios
    );
    days.value.push(newDay);
    activeDayIndex.value = days.value.length - 1;
    isPickingStart.value = false;
    showToast(`已新增 ${nextLabel}，並延續「${prevTrail.nodeName}」作為起點`);
    return;
  }

  days.value.push(createDay(nextLabel, "上山", "05:30", [], nextRatios));
  activeDayIndex.value = days.value.length - 1;
}

/**
 * 確保目前最前面一天（D0 或 D1）在未手動移除的前提下，第 1 列保有可自填的出發地點欄位
 */
function ensureFirstDayOriginRow() {
  const firstDay = days.value[0];
  if (!firstDay || firstDay.skipBlankOrigin) return;
  if (firstDay.rows.length === 0 || firstDay.rows[0].type !== "custom") {
    firstDay.rows.unshift(createBlankOriginRow());
  }
}

/**
 * 刪除指定天數並自動重新整理 D1、D2... 編號（保留 D0）；
 * 若刪除了最前面一天（例如 D0），確保新的第 1 天仍保有第 1 列空白出發欄位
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

  if (dIdx === 0) {
    ensureFirstDayOriginRow();
  }

  if (activeDayIndex.value >= days.value.length) {
    activeDayIndex.value = days.value.length - 1;
  }
}

/**
 * 刪除指定天數的某一列行程；若手動刪光非首日的起點列或主動刪掉首日空白出發列，暫停自動補回避免干擾
 */
function removeRow(dIdx, rIdx) {
  const day = days.value[dIdx];
  if (!day) return;
  const [removed] = day.rows.splice(rIdx, 1);
  if (dIdx === 0 && removed?.isInitialOriginPlaceholder) {
    day.skipBlankOrigin = true;
  }
  if (dIdx > 0 && day.rows.length === 0) {
    day.skipAutoStart = true;
  }
}

/**
 * 單列上移或下移一步（供按鈕快速微調順序）
 */
function moveRowStep(dIdx, rIdx, delta) {
  const rows = days.value[dIdx]?.rows;
  if (!rows) return;
  const targetIdx = rIdx + delta;
  if (targetIdx < 0 || targetIdx >= rows.length) return;
  const [moved] = rows.splice(rIdx, 1);
  rows.splice(targetIdx, 0, moved);
}

/**
 * 一鍵將指定列移到該日最上方（第 1 列）
 */
function moveRowToTop(dIdx, rIdx) {
  const rows = days.value[dIdx]?.rows;
  if (!rows || rIdx <= 0 || rIdx >= rows.length) return;
  const [moved] = rows.splice(rIdx, 1);
  rows.unshift(moved);
}

/**
 * 將行程列搬移至同日或跨日的指定插入位置，跨日時自動補齊有效倍率 ID
 */
function moveRowBetweenDays(fromDayIdx, fromRowIdx, toDayIdx, insertIdx) {
  const fromDay = days.value[fromDayIdx];
  const toDay = days.value[toDayIdx];
  if (!fromDay || !toDay) return;
  if (fromRowIdx < 0 || fromRowIdx >= fromDay.rows.length) return;

  let adjustedIdx = Math.max(0, Math.min(insertIdx, toDay.rows.length));
  if (fromDayIdx === toDayIdx) {
    if (adjustedIdx === fromRowIdx || adjustedIdx === fromRowIdx + 1) return;
    const [moved] = fromDay.rows.splice(fromRowIdx, 1);
    if (fromRowIdx < adjustedIdx) {
      adjustedIdx -= 1;
    }
    fromDay.rows.splice(adjustedIdx, 0, moved);
    return;
  }

  const [moved] = fromDay.rows.splice(fromRowIdx, 1);
  if (moved.type === "trail") {
    const hasRatio = (toDay.ratios || []).some((r) => r.id === moved.ratioId);
    if (!hasRatio && toDay.ratios?.[0]) {
      moved.ratioId = toDay.ratios[0].id;
    }
  }
  toDay.rows.splice(adjustedIdx, 0, moved);
  activeDayIndex.value = toDayIdx;
}

function isDropTarget(dayIdx, rowIdx, position) {
  return (
    dragOverTarget.value?.dayIdx === dayIdx &&
    dragOverTarget.value?.rowIdx === rowIdx &&
    dragOverTarget.value?.position === position
  );
}

function isEmptyDayDropTarget(dayIdx) {
  return (
    dragOverTarget.value?.dayIdx === dayIdx &&
    dragOverTarget.value?.position === "empty"
  );
}

function onRowDragStart(dayIdx, rowIdx, event) {
  draggingState.value = { dayIdx, rowIdx };
  dragOverTarget.value = null;
  if (event.dataTransfer) {
    event.dataTransfer.effectAllowed = "move";
    event.dataTransfer.setData("text/plain", `${dayIdx}:${rowIdx}`);
  }
}

function onRowDragOver(dayIdx, rowIdx, event) {
  if (!draggingState.value) return;
  const tr = event.currentTarget;
  const rect = tr.getBoundingClientRect();
  const position = event.clientY < rect.top + rect.height / 2 ? "before" : "after";
  dragOverTarget.value = { dayIdx, rowIdx, position };
}

function onEmptyDayDragOver(dayIdx) {
  if (!draggingState.value) return;
  dragOverTarget.value = { dayIdx, rowIdx: 0, position: "empty" };
}

function commitDragDrop() {
  if (!draggingState.value || !dragOverTarget.value) {
    draggingState.value = null;
    dragOverTarget.value = null;
    dragArmedRowId.value = "";
    return;
  }
  const { dayIdx: fromDay, rowIdx: fromRow } = draggingState.value;
  const { dayIdx: toDay, rowIdx: toRow, position } = dragOverTarget.value;
  const insertIdx =
    position === "empty" ? 0 : position === "after" ? toRow + 1 : toRow;
  moveRowBetweenDays(fromDay, fromRow, toDay, insertIdx);
  draggingState.value = null;
  dragOverTarget.value = null;
  dragArmedRowId.value = "";
}

function onRowDrop(dayIdx, rowIdx) {
  if (!draggingState.value) return;
  if (!dragOverTarget.value) {
    dragOverTarget.value = { dayIdx, rowIdx, position: "before" };
  }
  commitDragDrop();
}

function onDropToEmptyDay(dayIdx) {
  if (!draggingState.value) return;
  dragOverTarget.value = { dayIdx, rowIdx: 0, position: "empty" };
  commitDragDrop();
}

function onRowDragEnd() {
  draggingState.value = null;
  dragOverTarget.value = null;
  dragArmedRowId.value = "";
}

// 手機觸控拖曳支援（透過拖曳手把 touchstart/touchmove/touchend）
function onTouchDragStart(dayIdx, rowIdx) {
  draggingState.value = { dayIdx, rowIdx };
  dragOverTarget.value = null;
}

function onTouchDragMove(event) {
  if (!draggingState.value) return;
  const touch = event.touches?.[0];
  if (!touch) return;
  const el = document.elementFromPoint(touch.clientX, touch.clientY);
  if (!el) return;

  const targetRow = el.closest("tr[data-day-idx]");
  if (targetRow) {
    const dayIdx = Number(targetRow.dataset.dayIdx);
    const rowIdx = Number(targetRow.dataset.rowIdx);
    const rect = targetRow.getBoundingClientRect();
    const position =
      touch.clientY < rect.top + rect.height / 2 ? "before" : "after";
    dragOverTarget.value = { dayIdx, rowIdx, position };
    return;
  }

  const emptyRow = el.closest("tr[data-empty-day-idx]");
  if (emptyRow) {
    const dayIdx = Number(emptyRow.dataset.emptyDayIdx);
    dragOverTarget.value = { dayIdx, rowIdx: 0, position: "empty" };
  }
}

function onTouchDragEnd() {
  commitDragDrop();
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
      currentCloudRecord.value = null;

      const oldGlobalHeavy = Number(parsed.globalHeavyRatio) || 1.0;
      const oldGlobalLight = Number(parsed.globalLightRatio) || 1.0;

      days.value = normalizeDaysList(parsed.days, oldGlobalHeavy, oldGlobalLight);

      activeDayIndex.value = 0;
      isPickingStart.value = false;
      syncAutoStartRows();
      syncImagePreviewRouteFromTrip();
      showToast(`已讀取本機專案檔「${file.name}」`);
    } catch {
      errorMessage.value = "讀取 .json 失敗，請確認檔案格式是否正確";
    } finally {
      event.target.value = "";
    }
  };
  reader.readAsText(file);
}

async function fetchCrowdSegmentStats() {
  try {
    const res = await fetch("/api/segments/stats");
    if (!res.ok) return;
    const data = await res.json();
    if (!data?.ok || !Array.isArray(data.segments)) return;
    const map = {};
    for (const seg of data.segments) {
      if (!seg.from_sunriver_name || !seg.to_sunriver_name) continue;
      const key = `${seg.from_sunriver_name}__${seg.to_sunriver_name}`;
      if (!map[key] || seg.sample_count > map[key].sample_count) {
        map[key] = seg;
      }
    }
    crowdSegmentStatsMap.value = map;
  } catch {
    // 靜默失敗，不影響原本上河排程功能
  }
}

const SUNRIVER_DRAFT_KEY = "canyon_crest_sunriver_draft_v1";
let isSunriverDraftReady = false;

function clearSunriverDraft() {
  try {
    localStorage.removeItem(SUNRIVER_DRAFT_KEY);
  } catch {
    // 忽略瀏覽器儲存限制
  }
}

function saveSunriverDraft() {
  if (!isSunriverDraftReady) return;
  try {
    localStorage.setItem(
      SUNRIVER_DRAFT_KEY,
      JSON.stringify({
        tripName: tripName.value,
        startDate: startDate.value,
        days: days.value,
        activeDayIndex: activeDayIndex.value,
        currentCloudRecord: currentCloudRecord.value
      })
    );
  } catch {
    // 忽略儲存空間滿或無痕模式限制
  }
}

function restoreSunriverDraft() {
  try {
    const raw = localStorage.getItem(SUNRIVER_DRAFT_KEY);
    if (!raw) return;
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed.days) || parsed.days.length === 0) return;

    tripName.value = parsed.tripName || "百岳縱走行程";
    startDate.value = parsed.startDate || "";
    days.value = normalizeDaysList(parsed.days);
    const savedIdx = Number(parsed.activeDayIndex);
    activeDayIndex.value =
      Number.isInteger(savedIdx) && savedIdx >= 0 && savedIdx < days.value.length
        ? savedIdx
        : 0;
    currentCloudRecord.value =
      parsed.currentCloudRecord && parsed.currentCloudRecord.id
        ? parsed.currentCloudRecord
        : null;
    syncAutoStartRows();
    syncImagePreviewRouteFromTrip();
  } catch {
    // 忽略損壞的草稿資料
  }
}

watch(
  [tripName, startDate, days, activeDayIndex, currentCloudRecord],
  () => {
    saveSunriverDraft();
  },
  { deep: true }
);

onMounted(() => {
  restoreSunriverDraft();
  isSunriverDraftReady = true;
  fetchCloudRecords();
  fetchCrowdSegmentStats();
});

onBeforeUnmount(() => {
  if (toastTimer) {
    clearTimeout(toastTimer);
  }
});
</script>

<style scoped>
.planner-page {
  width: 100%;
  max-width: 1240px;
  margin: 0 auto;
  padding: 20px 84px 56px 16px;
  display: flex;
  flex-direction: column;
  gap: 16px;
  min-width: 0;
}

.planner-header {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.planner-header-top {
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

.btn-header-new {
  background-color: #f0fdf4;
  color: #15803d;
  border: 1px solid #86efac;
  font-size: 0.78rem;
  font-weight: 700;
  padding: 3px 10px;
  border-radius: 999px;
  cursor: pointer;
}

.btn-header-new:hover {
  background-color: #dcfce7;
}

.error-banner {
  background-color: #fef2f2;
  border: 1px solid #fecaca;
  color: #b91c1c;
  padding: 12px 16px;
  border-radius: 8px;
  font-size: 0.9rem;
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
  min-width: 0;
  max-width: 100%;
}

/* 行程名稱與日期上下換行排列 */
.meta-stack {
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-width: 0;
}

.field-item {
  display: flex;
  flex-direction: column;
  gap: 5px;
  min-width: 0;
}

.field-label {
  font-size: 0.78rem;
  font-weight: 700;
  color: #475569;
}

.text-input,
.select-input {
  width: 100%;
  min-width: 0;
  max-width: 100%;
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

/* ===== 階段式選點操作台（上方天數切換列） ===== */
.builder-top-bar {
  display: flex;
  flex-direction: column;
  gap: 7px;
  padding: 12px 14px;
  border-radius: 10px;
  background-color: #f8fafc;
  border: 1px solid #e2e8f0;
}

.builder-day-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.builder-banner-guide {
  margin: 0;
  font-size: 0.78rem;
  color: #64748b;
}

.active-day-switcher {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 7px;
}

.day-tab-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 7px 13px;
  border-radius: 9px;
  border: 1px solid #bae6fd;
  background-color: #ffffff;
  color: #334155;
  font-size: 0.85rem;
  font-weight: 700;
  cursor: pointer;
  transition:
    background-color 0.14s,
    border-color 0.14s,
    box-shadow 0.14s,
    transform 0.1s;
}

.day-tab-btn:hover:not(.active) {
  border-color: #0284c7;
  background-color: #f8fafc;
  color: #0369a1;
}

.day-tab-btn.active {
  background-color: #0284c7;
  border-color: #0369a1;
  color: #ffffff;
  box-shadow: 0 3px 10px rgba(2, 132, 199, 0.28);
}

.day-active-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background-color: #fde047;
  flex-shrink: 0;
}

.tab-date {
  font-size: 0.74rem;
  opacity: 0.88;
}

.tab-section {
  font-size: 0.72rem;
  font-weight: 600;
  padding: 1px 6px;
  border-radius: 999px;
  background-color: rgba(15, 23, 42, 0.07);
}

.day-tab-btn.active .tab-section {
  background-color: rgba(255, 255, 255, 0.22);
  color: #ffffff;
}

.btn-add-day-lite {
  padding: 7px 11px;
  border-radius: 9px;
  border: 1px dashed #38bdf8;
  background-color: rgba(255, 255, 255, 0.78);
  color: #0369a1;
  font-size: 0.8rem;
  font-weight: 700;
  cursor: pointer;
}

.btn-add-day-lite:hover {
  background-color: #ffffff;
  border-color: #0284c7;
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
  grid-template-columns: minmax(0, 1.55fr) minmax(0, 1fr);
  gap: 16px;
  min-width: 0;
}

.builder-box {
  background-color: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  padding: 14px;
  display: flex;
  flex-direction: column;
  gap: 10px;
  min-width: 0;
  max-width: 100%;
}

.box-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.box-title-group {
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.box-title {
  margin: 0;
  font-size: 0.96rem;
  color: #0f172a;
}

.box-day-pill {
  display: inline-flex;
  align-items: center;
  padding: 2px 9px;
  border-radius: 999px;
  background-color: #e0f2fe;
  border: 1px solid #7dd3fc;
  color: #0369a1;
  font-size: 0.75rem;
  font-weight: 800;
  white-space: nowrap;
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

.start-picker-area,
.next-nodes-area {
  display: flex;
  flex-direction: column;
  gap: 12px;
  flex: 1;
  min-height: 0;
}

.filter-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.filter-row .select-input {
  width: auto;
  max-width: 100%;
}

.search-input {
  flex: 1;
  min-width: 140px;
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
  grid-template-columns: repeat(auto-fill, minmax(min(165px, 100%), 1fr));
  align-content: start;
  gap: 8px;
  flex: 1;
  min-height: 260px;
  max-height: 360px;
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

.pack-toggle-btn.tone-orange.active,
.pack-toggle-btn.tone-yellow.active,
.pack-toggle-btn.tone-blue.active,
.pack-toggle-btn.tone-green.active,
.pack-toggle-btn.tone-purple.active {
  background-color: #e0f2fe;
  border-color: #0284c7;
  color: #0369a1;
}

.next-cards-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(175px, 100%), 1fr));
  gap: 10px;
  min-width: 0;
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

.next-node-card.is-prev-step {
  border-color: #e2e8f0;
  background-color: #f8fafc;
  opacity: 0.85;
}

.next-node-card.is-prev-step:hover {
  opacity: 1;
  border-color: #94a3b8;
  background-color: #f1f5f9;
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

.next-card-crowd {
  font-size: 0.74rem;
  font-weight: 600;
  color: #0369a1;
  background-color: #f0f9ff;
  border: 1px solid #e0f2fe;
  border-radius: 6px;
  padding: 2px 6px;
  line-height: 1.35;
}

.stat-crowd-sub {
  display: block;
  margin-top: 3px;
  font-size: 0.72rem;
  font-weight: 600;
  color: #0369a1;
}

.tag-centuple {
  background-color: #dcfce7;
  color: #15803d;
  font-size: 0.7rem;
  font-weight: 700;
  padding: 2px 7px;
  border-radius: 999px;
  white-space: nowrap;
  flex-shrink: 0;
  line-height: 1.35;
}

.tag-stay {
  background-color: #fef3c7;
  color: #92400e;
  font-size: 0.7rem;
  font-weight: 700;
  padding: 2px 7px;
  border-radius: 999px;
  white-space: nowrap;
  flex-shrink: 0;
  line-height: 1.35;
}

.tag-return {
  background-color: #e2e8f0;
  color: #475569;
  font-size: 0.7rem;
  font-weight: 700;
  padding: 2px 7px;
  border-radius: 999px;
  white-space: nowrap;
  flex-shrink: 0;
  line-height: 1.35;
}

/* 自訂活動區：清楚區分「一鍵快速插入」與「手動自訂表單」 */
.custom-box-header {
  gap: 10px;
}

.insert-pos-toggle {
  display: inline-flex;
  padding: 2px;
  border-radius: 8px;
  background-color: #e2e8f0;
  gap: 2px;
}

.pos-toggle-btn {
  padding: 4px 9px;
  border: none;
  border-radius: 6px;
  background: transparent;
  color: #475569;
  font-size: 0.74rem;
  font-weight: 700;
  cursor: pointer;
  white-space: nowrap;
}

.pos-toggle-btn.active {
  background-color: #ffffff;
  color: #0f172a;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.12);
}

.custom-desc {
  margin: 0;
  font-size: 0.78rem;
  color: #64748b;
}

.custom-subsection {
  border-radius: 9px;
  padding: 10px 12px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.quick-preset-panel {
  background-color: #f0f9ff;
  border: 1px solid #bae6fd;
}

.manual-custom-panel {
  background-color: #ffffff;
  border: 1px solid #cbd5e1;
}

.subsection-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
}

.subsection-title {
  font-size: 0.8rem;
  font-weight: 800;
  color: #0f172a;
}

.subsection-hint {
  font-size: 0.72rem;
  font-weight: 600;
  color: #64748b;
}

.quick-custom-chips {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 6px;
}

.preset-chip {
  padding: 6px 4px;
  border-radius: 8px;
  border: 1px solid #cbd5e1;
  background-color: #ffffff;
  color: #1e293b;
  font-size: 0.75rem;
  font-weight: 700;
  cursor: pointer;
  white-space: nowrap;
  text-align: center;
  transition:
    background-color 0.14s,
    border-color 0.14s,
    color 0.14s;
}

.preset-chip.preset-rest:hover {
  border-color: #0284c7;
  background-color: #e0f2fe;
  color: #0369a1;
}

.preset-chip.preset-transit {
  background-color: #eef2ff;
  border-color: #c7d2fe;
  color: #3730a3;
}

.preset-chip.preset-transit:hover {
  border-color: #6366f1;
  background-color: #e0e7ff;
  color: #312e81;
}

.custom-form-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
  min-width: 0;
}

.textarea-input {
  width: 100%;
  padding: 7px 10px;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  font-size: 0.86rem;
  font-family: inherit;
  color: #0f172a;
  background-color: #ffffff;
  box-sizing: border-box;
  resize: vertical;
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
  min-width: 0;
  max-width: 100%;
}

.day-card {
  background-color: #ffffff;
  border: 1px solid #cbd5e1;
  border-radius: 12px;
  overflow: hidden;
  min-width: 0;
  max-width: 100%;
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
  width: 88px;
  padding: 4px 9px;
  border-radius: 6px;
  border: 1px solid #cbd5e1;
  background-color: #ffffff;
  color: #1e293b;
  font-size: 0.83rem;
  font-weight: 700;
}

.section-label-input:focus {
  outline: none;
  border-color: #0284c7;
}

.inline-time-field {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 0.8rem;
  font-weight: 600;
  color: #475569;
}

.time-input {
  padding: 4px 8px;
  border: 1px solid #cbd5e1;
  background-color: #ffffff;
  border-radius: 6px;
  font-size: 0.83rem;
  font-weight: 700;
  color: #0f172a;
}

.time-input:focus {
  outline: none;
  border-color: #0284c7;
}

.btn-del-day {
  width: 26px;
  height: 26px;
  border-radius: 6px;
  border: 1px solid #e2e8f0;
  background-color: #ffffff;
  color: #94a3b8;
  cursor: pointer;
  transition:
    color 0.15s,
    border-color 0.15s,
    background-color 0.15s;
}

.btn-del-day:hover:not(:disabled) {
  border-color: #fecaca;
  background-color: #fef2f2;
  color: #dc2626;
}

.btn-del-day:disabled {
  opacity: 0.35;
  cursor: not-allowed;
}

/* 每日獨立倍率列：統一低彩度中性色，減少視覺負擔 */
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
  color: #64748b;
}

.day-ratio-box {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 3px 8px;
  border-radius: 7px;
  border: 1px solid #e2e8f0;
  border-left-width: 3px;
  background-color: #f8fafc;
  color: #334155;
}

.day-ratio-box.tone-orange {
  border-left-color: #94a3b8;
}

.day-ratio-box.tone-yellow {
  border-left-color: #cbd5e1;
}

.day-ratio-box.tone-blue {
  border-left-color: #7dd3fc;
}

.day-ratio-box.tone-green {
  border-left-color: #86efac;
}

.day-ratio-box.tone-purple {
  border-left-color: #c4b5fd;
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
  width: 100%;
  max-width: 100%;
  overflow-x: auto;
  -webkit-overflow-scrolling: touch;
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

.col-drag {
  width: 34px;
  padding: 8px 4px !important;
  text-align: center !important;
}

.drag-cell {
  padding: 4px !important;
  text-align: center;
}

.drag-handle-btn {
  width: 26px;
  height: 28px;
  border: none;
  border-radius: 6px;
  background: transparent;
  color: #94a3b8;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: grab;
  touch-action: none;
}

.drag-handle-btn:hover {
  background-color: #f1f5f9;
  color: #475569;
}

.drag-handle-btn:active {
  cursor: grabbing;
}

.drag-grip-icon {
  width: 14px;
  height: 14px;
}

.row-dragging {
  opacity: 0.4;
  background-color: #e0f2fe !important;
}

.drop-before td {
  box-shadow: inset 0 2.5px 0 0 #0284c7;
}

.drop-after td {
  box-shadow: inset 0 -2.5px 0 0 #0284c7;
}

.drop-empty-active td {
  background-color: #e0f2fe !important;
  color: #0369a1 !important;
  font-weight: 700;
}

.col-note {
  width: 140px;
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
  width: 118px;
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
  flex: 1;
  min-width: 110px;
  width: auto;
  font-weight: 600;
}

.origin-blank-input {
  border-color: #cbd5e1;
  border-style: dashed;
  background-color: #ffffff;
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
  color: #0f172a;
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
  background-color: #f1f5f9;
  color: #0f172a;
  border: 1px solid #cbd5e1;
}

.row-ops-group {
  display: inline-flex;
  align-items: center;
  gap: 3px;
}

.btn-row-move {
  width: 24px;
  height: 24px;
  border: 1px solid #e2e8f0;
  border-radius: 5px;
  background-color: #ffffff;
  color: #475569;
  font-size: 0.76rem;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}

.btn-row-move:hover:not(:disabled) {
  background-color: #f1f5f9;
  border-color: #cbd5e1;
  color: #0f172a;
}

.btn-row-move:disabled {
  opacity: 0.3;
  cursor: not-allowed;
}

.btn-row-del {
  width: 24px;
  height: 24px;
  border: none;
  background: transparent;
  color: #94a3b8;
  cursor: pointer;
  font-size: 0.85rem;
  display: inline-flex;
  align-items: center;
  justify-content: center;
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

.toast-jump-btn {
  padding: 3px 9px;
  border-radius: 999px;
  border: 1px solid rgba(125, 211, 252, 0.55);
  background-color: rgba(2, 132, 199, 0.25);
  color: #7dd3fc;
  font-size: 0.78rem;
  font-weight: 700;
  cursor: pointer;
  white-space: nowrap;
  flex-shrink: 0;
}

.toast-jump-btn:hover {
  background-color: #0284c7;
  color: #ffffff;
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

/* ===== 側滑抽屜：雲端共享百岳上河行程 ===== */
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

.btn-close-panel {
  background: none;
  border: none;
  font-size: 1.1rem;
  color: #64748b;
  cursor: pointer;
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

.history-peaks-line {
  font-size: 0.76rem;
  font-weight: 600;
  color: #15803d;
  line-height: 1.4;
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
.cloud-modal-backdrop {
  position: fixed;
  inset: 0;
  background-color: rgba(15, 23, 42, 0.45);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 16px;
  z-index: 1700;
}

.cloud-modal-card {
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

.cloud-modal-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.cloud-modal-header h3 {
  margin: 0;
  font-size: 1.08rem;
  color: #0f172a;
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

.cloud-form-group {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.cloud-form-group label {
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

.cloud-modal-footer {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  margin-top: 4px;
}

.btn-cloud-primary {
  background-color: #0284c7;
  color: #ffffff;
  border: none;
  padding: 8px 14px;
  border-radius: 8px;
  font-size: 0.85rem;
  font-weight: 600;
  cursor: pointer;
}

.btn-cloud-primary:hover:not(:disabled) {
  background-color: #0369a1;
}

.btn-cloud-secondary {
  background-color: #ffffff;
  color: #334155;
  border: 1px solid #cbd5e1;
  padding: 8px 14px;
  border-radius: 8px;
  font-size: 0.85rem;
  font-weight: 600;
  cursor: pointer;
}

.btn-cloud-secondary:hover:not(:disabled) {
  background-color: #f1f5f9;
}

.btn-cloud-primary:disabled,
.btn-cloud-secondary:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

@media (max-width: 900px) {
  .builder-columns {
    grid-template-columns: minmax(0, 1fr);
  }
}

@media (max-width: 560px) {
  .quick-custom-chips {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .custom-form-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}

/* 手機版：徹底防溢位、精簡內距，底部 8 顆功能鍵等寬排列免捲動 */
@media (max-width: 768px) {
  .planner-page {
    padding: 12px 10px 88px;
    gap: 12px;
  }

  .page-title {
    font-size: 1.22rem;
  }

  .stats-overview-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 8px;
  }

  .stat-pill {
    padding: 9px 10px;
  }

  .panel-card {
    padding: 12px;
    gap: 12px;
  }

  .builder-top-bar {
    padding: 10px;
  }

  .day-tab-btn {
    padding: 5px 9px;
    font-size: 0.8rem;
  }

  .btn-camp-next {
    width: 100%;
    white-space: normal;
    text-align: center;
    line-height: 1.35;
  }

  .builder-box {
    padding: 11px;
  }

  .custom-subsection {
    padding: 9px 10px;
  }

  .box-title {
    font-size: 0.9rem;
    word-break: break-word;
  }

  .filter-row .select-input,
  .search-input {
    width: 100%;
    flex: 1 1 100%;
  }

  .next-cards-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 8px;
  }

  .next-node-card {
    padding: 9px 10px;
  }

  .next-node-name {
    font-size: 0.84rem;
    word-break: break-word;
  }

  .floating-toolbar {
    right: 6px;
    left: 6px;
    bottom: 6px;
    top: auto;
    transform: none;
    flex-direction: row;
    justify-content: space-between;
    overflow-x: auto;
    scrollbar-width: none;
    padding: 5px 5px;
    padding-bottom: max(5px, env(safe-area-inset-bottom));
    border-radius: 14px;
    gap: 3px;
  }

  .floating-toolbar::-webkit-scrollbar {
    display: none;
  }

  .toolbar-divider {
    display: none;
  }

  .toolbar-btn {
    flex: 1 1 0;
    min-width: 38px;
    width: auto;
    height: auto;
    padding: 5px 2px;
    gap: 2px;
    border-radius: 9px;
  }

  .toolbar-badge {
    top: -3px;
    right: 0;
    min-width: 15px;
    height: 15px;
    font-size: 0.6rem;
    line-height: 11px;
  }

  .bottom-toast {
    bottom: 66px;
    font-size: 0.82rem;
    padding: 9px 13px;
  }

  .toolbar-icon {
    width: 16px;
    height: 16px;
  }

  .mobile-label {
    display: block;
    font-size: 0.62rem;
    font-weight: 700;
    line-height: 1;
    white-space: nowrap;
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
