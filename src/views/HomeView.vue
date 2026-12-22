<script setup>
import { ref, computed, watch, onMounted, onBeforeUnmount } from "vue";
import { RouterLink } from "vue-router";
import { useAuth } from "../composables/useAuth";

const { isAdmin, isModuleVisibleToUser, isModuleHiddenForPublic } = useAuth();

const SLIDES = [
  {
    id: "gpx",
    badge: "軌跡整理與雲端紀錄",
    title: "GPX 軌跡工作台",
    headline: "檢視等高線地形、修剪飄移，打包附現場照片的完整軌跡",
    description:
      "匯入 GPX 即可在魯地圖與互動高度圖上同步檢視路線，支援修剪飄移打結、新增航點與照片標註，並存入團隊雲端共享紀錄庫。",
    highlights: [
      "魯地圖／OpenTopoMap 地形圖與高度剖面同步對齊",
      "自由修剪起終點飄移、整理航點並附加現場照片",
      "支援匯出標準 GPX 與雲端共享儲存，隨時回查紀錄"
    ],
    to: "/gpx",
    cta: "前往 GPX 軌跡工作台",
    accent: "#0284c7",
    accentSoft: "#f0f9ff",
    accentBorder: "#bae6fd"
  },
  {
    id: "topo",
    badge: "溪降技術圖卡製作",
    title: "溪降 TOPO 剖面圖",
    headline: "輸入瀑布落差與固定點，自動繪製清晰專業的溪降 TOPO 圖",
    description:
      "專為溪降與探勘規劃打造，快速記錄瀑布型態、固定點、架站垂降技術、營地帳數與危險水域，自動換算建議繩長並輸出圖卡。",
    highlights: [
      "支援直瀑、滑瀑、S瀑、高繞、中繼站與橫移智慧編號",
      "區分下降／爬升路況、危險水域標示與營地帳篷數",
      "自動統計最大落差與建議繩長，支援雲端存檔與匯出"
    ],
    to: "/topo",
    cta: "前往溪降 TOPO 剖面圖",
    accent: "#0f766e",
    accentSoft: "#f0fdfa",
    accentBorder: "#99f6e4"
  },
  {
    id: "sunriver",
    badge: "百岳排程與時間試算",
    title: "百岳上河行程規劃",
    headline: "階段式路線接龍排程，一鍵匯出含公式的離線 Excel 計畫書",
    description:
      "內建 26 條百岳上河步程資料與示意圖，透過接龍選點快速排出多日行程，可拖曳調整順序、設定每日重輕裝倍率並存檔共享。",
    highlights: [
      "智慧排序下一站與跨日自動延續起點，排程不卡手",
      "支援拖曳微調順序、一鍵插入休息／車程與每日獨立倍率",
      "即時推算各點抵達時間，匯出含自動加總公式 Excel"
    ],
    to: "/sunriver",
    cta: "前往百岳上河行程規劃",
    accent: "#15803d",
    accentSoft: "#f0fdf4",
    accentBorder: "#bbf7d0"
  },
  {
    id: "segments",
    badge: "眾包實測時間預測",
    title: "路段時間預測資料庫",
    headline: "地圖任意點選 A、B 兩點，用眾包 GPX 預測一般山友客觀時間",
    description:
      "上傳完整 GPX 即自動修正漂移與多日順序；免預先標定地標，在地圖點選或拖曳任意兩點，就能看距離、爬升、下降與客觀預估時間。",
    highlights: [
      "點擊或拖曳 A、B 點自動吸附軌跡，自動區分上坡與下坡",
      "自動切除中途支線繞路，提供中位數與常見時間區間",
      "內建手機即時 GPS 定位，行進中隨時查看走到目標剩餘時間"
    ],
    to: "/segments",
    cta: "前往路段時間預測資料庫",
    accent: "#1d4ed8",
    accentSoft: "#eff6ff",
    accentBorder: "#bfdbfe"
  },
  {
    id: "weather",
    badge: "氣象署 × 水利署 × 集水區",
    title: "氣象與水文查詢",
    headline: "全台雷達氣壓雨量圖資＋定點測站、水位與集水區面積一站掌握",
    description:
      "整合中央氣象署大範圍圖資、天氣警特報、鄉鎮預報、經濟部水利署即時水位站與開源集水區觀察員（accTW），支援地圖點擊、GPS、三種座標格式與地名查詢。",
    highlights: [
      "全台雷達、雨量實測、定量降水、氣壓、衛星與颱風圖資一鍵切換",
      "輸入 WGS84／度分秒／TWD97 座標或山岳溪谷地名，自動找最近 3 站與風險燈號",
      "地圖直接疊加開源集水區水系（accTW），估算上游集水面積與水利署即時水位"
    ],
    to: "/weather",
    cta: "前往氣象與水文查詢",
    accent: "#0369a1",
    accentSoft: "#f0f9ff",
    accentBorder: "#bae6fd"
  },
  {
    id: "notes",
    badge: "戶外知識庫與分權共享",
    title: "個人技術筆記",
    headline: "系統化整理溯溪、溪降與繩索筆記，彈性控管私人、指定群組或公開",
    description:
      "支援 Markdown 工具列、貼上截圖自動上傳雲端與自動章節目錄（TOC），每篇筆記皆可獨立設定僅限自己、指定會員／常用群組或公開分享。",
    highlights: [
      "支援多層標題自動生成章節目錄、圖文放大與 .md 匯入／匯出",
      "單篇三段隱私權限：僅限自己、指定站內會員／群組、公開筆記庫",
      "可建立「常用分享群組」（如溪降班同學），一鍵授權且成員異動自動同步"
    ],
    to: "/notes",
    cta: "前往個人技術筆記",
    accent: "#6d28d9",
    accentSoft: "#f5f3ff",
    accentBorder: "#ddd6fe"
  }
];

const visibleSlides = computed(() =>
  SLIDES.filter((s) => isModuleVisibleToUser(s.id))
);

const AUTOPLAY_MS = 6500;
const currentIndex = ref(0);
const isHovering = ref(false);
let autoplayTimer = null;
let touchStartX = null;

const activeSlide = computed(() => {
  const list = visibleSlides.value;
  if (!list.length) return null;
  return list[currentIndex.value % list.length] || list[0];
});

watch(visibleSlides, (list) => {
  if (!list.length) {
    currentIndex.value = 0;
  } else if (currentIndex.value >= list.length) {
    currentIndex.value = 0;
  }
});

function goToSlide(idx) {
  const total = visibleSlides.value.length;
  if (!total) return;
  currentIndex.value = ((idx % total) + total) % total;
  startAutoplay();
}

function nextSlide() {
  goToSlide(currentIndex.value + 1);
}

function prevSlide() {
  goToSlide(currentIndex.value - 1);
}

function stopAutoplay() {
  if (autoplayTimer) {
    clearInterval(autoplayTimer);
    autoplayTimer = null;
  }
}

function startAutoplay() {
  stopAutoplay();
  autoplayTimer = setInterval(() => {
    const total = visibleSlides.value.length;
    if (!isHovering.value && total > 1) {
      currentIndex.value = (currentIndex.value + 1) % total;
    }
  }, AUTOPLAY_MS);
}

function handleTouchStart(e) {
  touchStartX = e.touches?.[0]?.clientX ?? null;
}

function handleTouchEnd(e) {
  if (touchStartX === null) return;
  const endX = e.changedTouches?.[0]?.clientX ?? null;
  if (endX !== null) {
    const delta = endX - touchStartX;
    if (delta <= -45) nextSlide();
    else if (delta >= 45) prevSlide();
  }
  touchStartX = null;
}

onMounted(() => {
  startAutoplay();
});

onBeforeUnmount(() => {
  stopAutoplay();
});
</script>

<template>
  <div class="home-page">
    <!-- 頂部簡潔介紹 -->
    <header class="home-hero-head">
      <div>
        <h1 class="home-title">CanyonCrest 戶外工具站</h1>
        <p class="home-subtitle">
          整合登山、溯溪與溪降常用規劃工具，從行前排程、GPX 整理到實測時間預測一站搞定。
        </p>
      </div>
    </header>

    <!-- 功能簡介輪播主卡片 -->
    <section v-if="!activeSlide" class="carousel-shell empty-home-card">
      <p class="empty-home-text">目前尚無開放的功能模組，請聯繫管理者或稍後再查看。</p>
    </section>

    <section
      v-else
      class="carousel-shell"
      aria-label="功能介紹輪播"
      @mouseenter="isHovering = true"
      @mouseleave="isHovering = false"
      @touchstart.passive="handleTouchStart"
      @touchend.passive="handleTouchEnd"
    >
      <!-- 左右切換箭頭 -->
      <button
        v-if="visibleSlides.length > 1"
        type="button"
        class="carousel-arrow prev"
        aria-label="上一個功能"
        @click="prevSlide"
      >
        ‹
      </button>
      <button
        v-if="visibleSlides.length > 1"
        type="button"
        class="carousel-arrow next"
        aria-label="下一個功能"
        @click="nextSlide"
      >
        ›
      </button>

      <!-- 輪播內容區（左：文字簡介與亮點；右：功能示意圖卡） -->
      <transition name="slide-fade" mode="out-in">
        <div :key="activeSlide.id" class="slide-body">
          <div class="slide-copy">
            <div class="slide-meta-row">
              <div class="slide-badges-group">
                <span
                  class="slide-badge"
                  :style="{
                    color: activeSlide.accent,
                    backgroundColor: activeSlide.accentSoft,
                    borderColor: activeSlide.accentBorder
                  }"
                >
                  {{ activeSlide.badge }}
                </span>
                <span
                  v-if="isAdmin && isModuleHiddenForPublic(activeSlide.id)"
                  class="admin-hidden-badge"
                >
                  🔒 僅管理者可見
                </span>
              </div>
              <div v-if="visibleSlides.length > 1" class="slide-meta-right">
                <button
                  type="button"
                  class="mobile-nav-btn"
                  aria-label="上一個功能"
                  @click="prevSlide"
                >
                  ‹
                </button>
                <span class="slide-counter">
                  {{ currentIndex + 1 }} / {{ visibleSlides.length }}
                </span>
                <button
                  type="button"
                  class="mobile-nav-btn"
                  aria-label="下一個功能"
                  @click="nextSlide"
                >
                  ›
                </button>
              </div>
            </div>

            <h2 class="slide-title">{{ activeSlide.title }}</h2>
            <p class="slide-headline">{{ activeSlide.headline }}</p>
            <p class="slide-desc">{{ activeSlide.description }}</p>

            <ul class="slide-highlights">
              <li v-for="(item, idx) in activeSlide.highlights" :key="idx">
                <span class="hl-dot" :style="{ backgroundColor: activeSlide.accent }"></span>
                <span>{{ item }}</span>
              </li>
            </ul>

            <div class="slide-actions">
              <RouterLink
                :to="activeSlide.to"
                class="slide-cta"
                :style="{ backgroundColor: activeSlide.accent }"
              >
                {{ activeSlide.cta }} →
              </RouterLink>
            </div>
          </div>

          <!-- 右側：各功能專屬視覺示意圖 -->
          <div
            class="slide-visual"
            :style="{
              backgroundColor: activeSlide.accentSoft,
              borderColor: activeSlide.accentBorder
            }"
          >
            <!-- 1. GPX 軌跡工作台示意 -->
            <div v-if="activeSlide.id === 'gpx'" class="mock-card">
              <div class="mock-bar">
                <span class="mock-title">魯地圖地形與高度剖面</span>
                <span class="mock-tag sky">雲端共享</span>
              </div>
              <svg viewBox="0 0 320 135" class="mock-svg" aria-hidden="true">
                <defs>
                  <linearGradient id="gpxGrad" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stop-color="#0284c7" stop-opacity="0.28" />
                    <stop offset="100%" stop-color="#0284c7" stop-opacity="0.02" />
                  </linearGradient>
                </defs>
                <path
                  d="M12 112 Q65 95 100 72 T190 46 T272 28 L308 55 L308 122 L12 122 Z"
                  fill="url(#gpxGrad)"
                />
                <path
                  d="M12 112 Q65 95 100 72 T190 46 T272 28 L308 55"
                  fill="none"
                  stroke="#0284c7"
                  stroke-width="3"
                  stroke-linecap="round"
                />
                <circle cx="12" cy="112" r="5" fill="#16a34a" stroke="#fff" stroke-width="2" />
                <circle cx="132" cy="60" r="5" fill="#f59e0b" stroke="#fff" stroke-width="2" />
                <circle cx="272" cy="28" r="5" fill="#0284c7" stroke="#fff" stroke-width="2" />
                <circle cx="308" cy="55" r="5" fill="#dc2626" stroke="#fff" stroke-width="2" />
              </svg>
              <div class="mock-stat-row">
                <div class="ms-box"><span>總里程</span><strong>14.8 km</strong></div>
                <div class="ms-box"><span>總爬升</span><strong>+1,420 m</strong></div>
                <div class="ms-box"><span>照片航點</span><strong>12 處</strong></div>
              </div>
            </div>

            <!-- 2. 溪降 TOPO 剖面圖示意 -->
            <div v-else-if="activeSlide.id === 'topo'" class="mock-card">
              <div class="mock-bar">
                <span class="mock-title">溪降剖面圖卡預覽</span>
                <span class="mock-tag teal">建議繩長 60m</span>
              </div>
              <svg viewBox="0 0 320 135" class="mock-svg" aria-hidden="true">
                <path
                  d="M18 24 L68 24 L76 62 L138 62 L148 106 L220 106 L232 120 L302 120"
                  fill="none"
                  stroke="#0f766e"
                  stroke-width="3.5"
                  stroke-linejoin="round"
                />
                <path
                  d="M72 28 L72 58"
                  stroke="#0284c7"
                  stroke-width="2"
                  stroke-dasharray="3 3"
                />
                <path
                  d="M143 66 L143 102"
                  stroke="#0284c7"
                  stroke-width="2"
                  stroke-dasharray="3 3"
                />
                <circle cx="62" cy="20" r="3.5" fill="#0f172a" />
                <circle cx="70" cy="20" r="3.5" fill="#0f172a" />
                <circle cx="136" cy="58" r="3.5" fill="#0f172a" />
                <text x="82" y="46" font-size="11" font-weight="700" fill="#0f172a">W1 · 12m 直瀑</text>
                <text x="154" y="88" font-size="11" font-weight="700" fill="#0f172a">W2 · 20m 雙點垂降</text>
                <text x="234" y="112" font-size="10.5" font-weight="600" fill="#475569">營地 4T</text>
              </svg>
              <div class="mock-stat-row">
                <div class="ms-box"><span>瀑布數</span><strong>6 座</strong></div>
                <div class="ms-box"><span>最大落差</span><strong>20 m</strong></div>
                <div class="ms-box"><span>建議主繩</span><strong>60 m</strong></div>
              </div>
            </div>

            <!-- 3. 百岳上河行程規劃示意 -->
            <div v-else-if="activeSlide.id === 'sunriver'" class="mock-card">
              <div class="mock-bar">
                <span class="mock-title">D1 上山 · 重裝 1.0×</span>
                <span class="mock-tag green">Excel 公式匯出</span>
              </div>
              <div class="mock-schedule">
                <div class="sched-row">
                  <span class="sched-time">06:00</span>
                  <span class="sched-name">塔塔加鞍部</span>
                  <span class="sched-chip">起點</span>
                </div>
                <div class="sched-row">
                  <span class="sched-time">08:40</span>
                  <span class="sched-name">西峰下觀景台</span>
                  <span class="sched-mins">160 分</span>
                </div>
                <div class="sched-row highlight">
                  <span class="sched-time">11:10</span>
                  <span class="sched-name">排雲山莊 <em class="mini-stay">宿</em></span>
                  <span class="sched-mins">150 分</span>
                </div>
                <div class="sched-row peak">
                  <span class="sched-time">13:35</span>
                  <span class="sched-name">玉山主峰 <em class="mini-peak">百岳</em></span>
                  <span class="sched-mins">145 分</span>
                </div>
              </div>
            </div>

            <!-- 4. 路段時間預測資料庫示意 -->
            <div v-else-if="activeSlide.id === 'segments'" class="mock-card">
              <div class="mock-bar">
                <span class="mock-title">A → B 任意兩點預測</span>
                <span class="mock-tag blue">GPS 即時定位</span>
              </div>
              <svg viewBox="0 0 320 96" class="mock-svg compact" aria-hidden="true">
                <path
                  d="M28 72 C78 66, 98 30, 152 38 C206 46, 232 20, 290 34"
                  fill="none"
                  stroke="#93c5fd"
                  stroke-width="6"
                  stroke-linecap="round"
                />
                <path
                  d="M28 72 C78 66, 98 30, 152 38 C206 46, 232 20, 290 34"
                  fill="none"
                  stroke="#059669"
                  stroke-width="3.5"
                  stroke-linecap="round"
                />
                <circle cx="28" cy="72" r="11" fill="#059669" stroke="#fff" stroke-width="2.5" />
                <text x="28" y="76" text-anchor="middle" font-size="11" font-weight="800" fill="#fff">A</text>
                <circle cx="290" cy="34" r="11" fill="#dc2626" stroke="#fff" stroke-width="2.5" />
                <text x="290" y="38" text-anchor="middle" font-size="11" font-weight="800" fill="#fff">B</text>
              </svg>
              <div class="mock-pred-hero">
                <span>預估時間（中位數）</span>
                <strong>11 時 33 分</strong>
              </div>
              <div class="mock-stat-row">
                <div class="ms-box"><span>距離</span><strong>15.8 km</strong></div>
                <div class="ms-box"><span>爬升</span><strong>+2,020 m</strong></div>
                <div class="ms-box"><span>下降</span><strong>-580 m</strong></div>
              </div>
            </div>

            <!-- 5. 氣象與水文查詢示意 -->
            <div v-else-if="activeSlide.id === 'weather'" class="mock-card">
              <div class="mock-bar">
                <span class="mock-title">定點氣象 × 集水區評估</span>
                <span class="mock-tag green">雨量偏低（綠燈）</span>
              </div>
              <div class="mock-schedule">
                <div class="sched-row">
                  <span class="sched-time">集水區</span>
                  <span class="sched-name">鄰近溪道上游面積</span>
                  <span class="sched-mins">8.4 km²</span>
                </div>
                <div class="sched-row highlight">
                  <span class="sched-time">氣象站</span>
                  <span class="sched-name">最近 3 站即時溫濕風雨</span>
                  <span class="sched-mins">24h 4.5mm</span>
                </div>
                <div class="sched-row peak">
                  <span class="sched-time">水位站</span>
                  <span class="sched-name">水利署即時河川水位</span>
                  <span class="sched-mins">1.42 m</span>
                </div>
              </div>
              <div class="mock-stat-row">
                <div class="ms-box"><span>1h 雨量</span><strong>0.5 mm</strong></div>
                <div class="ms-box"><span>3日累積</span><strong>12.0 mm</strong></div>
                <div class="ms-box"><span>降雨機率</span><strong>20%</strong></div>
              </div>
            </div>

            <!-- 6. 個人技術筆記示意 -->
            <div v-else class="mock-card">
              <div class="mock-bar">
                <span class="mock-title">沙蛙 - 溯溪 Level 1 筆記</span>
                <span class="mock-tag">👥 指定群組可見</span>
              </div>
              <div class="mock-schedule">
                <div class="sched-row">
                  <span class="sched-time">章節 01</span>
                  <span class="sched-name">裝備認證與安全鉤環受力</span>
                  <span class="sched-chip">目錄</span>
                </div>
                <div class="sched-row highlight">
                  <span class="sched-time">章節 03</span>
                  <span class="sched-name">基本繩結與背娃娃收繩</span>
                  <span class="sched-mins">含插圖</span>
                </div>
                <div class="sched-row peak">
                  <span class="sched-time">章節 12</span>
                  <span class="sched-name">雙固定點垂降架設（≤60°）</span>
                  <span class="sched-mins">影片</span>
                </div>
              </div>
              <div class="mock-stat-row">
                <div class="ms-box"><span>隱私權限</span><strong>3 段控管</strong></div>
                <div class="ms-box"><span>分享方式</span><strong>會員＋群組</strong></div>
                <div class="ms-box"><span>格式支援</span><strong>圖文 MD</strong></div>
              </div>
            </div>
          </div>
        </div>
      </transition>

      <!-- 底部功能切換分頁指示器 -->
      <div v-if="visibleSlides.length > 1" class="carousel-dots" role="tablist" aria-label="選擇要預覽的功能">
        <button
          v-for="(slide, idx) in visibleSlides"
          :key="slide.id"
          type="button"
          role="tab"
          :aria-selected="idx === currentIndex"
          class="dot-tab"
          :class="{ active: idx === currentIndex }"
          @click="goToSlide(idx)"
        >
          <span class="dot-num">0{{ idx + 1 }}</span>
          <span class="dot-label">{{ slide.title }}</span>
        </button>
      </div>
    </section>
  </div>
</template>

<style scoped>
.home-page {
  width: 100%;
  max-width: 1120px;
  margin: 0 auto;
  padding: 24px 24px 44px;
  box-sizing: border-box;
  display: flex;
  flex-direction: column;
  gap: 20px;
  min-width: 0;
  color: #0f172a;
}

.home-hero-head {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: flex-end;
  gap: 12px;
  padding: 0 2px;
}

.home-title {
  margin: 0 0 6px;
  font-size: 24px;
  font-weight: 800;
  color: #0f172a;
  letter-spacing: -0.01em;
  line-height: 1.3;
}

.home-subtitle {
  margin: 0;
  font-size: 14px;
  color: #475569;
  line-height: 1.6;
}

/* 輪播外框 */
.carousel-shell {
  position: relative;
  background: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 16px;
  padding: 26px 56px 20px;
  box-shadow: 0 2px 10px rgba(15, 23, 42, 0.04);
  display: flex;
  flex-direction: column;
  gap: 22px;
  min-width: 0;
}

.empty-home-card {
  padding: 48px 24px;
  align-items: center;
  justify-content: center;
}

.empty-home-text {
  margin: 0;
  color: #64748b;
  font-size: 0.95rem;
}

.slide-badges-group {
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}

.admin-hidden-badge {
  display: inline-flex;
  align-items: center;
  padding: 3px 9px;
  border-radius: 999px;
  background-color: #fef3c7;
  border: 1px solid #fcd34d;
  color: #92400e;
  font-size: 11.5px;
  font-weight: 700;
}

.carousel-arrow {
  position: absolute;
  top: 44%;
  transform: translateY(-50%);
  width: 36px;
  height: 36px;
  border-radius: 999px;
  border: 1px solid #cbd5e1;
  background: #ffffff;
  color: #334155;
  font-size: 22px;
  line-height: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  box-shadow: 0 2px 6px rgba(15, 23, 42, 0.08);
  z-index: 2;
  transition: all 0.15s ease;
}

.carousel-arrow:hover {
  border-color: #0284c7;
  color: #0284c7;
  background: #f0f9ff;
}

.carousel-arrow.prev {
  left: 12px;
}

.carousel-arrow.next {
  right: 12px;
}

.slide-body {
  display: grid;
  grid-template-columns: minmax(0, 1.15fr) minmax(0, 1fr);
  gap: 28px;
  align-items: center;
  min-height: 310px;
}

.slide-copy {
  display: flex;
  flex-direction: column;
  gap: 10px;
  min-width: 0;
}

.slide-meta-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.slide-badge {
  display: inline-block;
  padding: 4px 10px;
  border-radius: 999px;
  border: 1px solid transparent;
  font-size: 12px;
  font-weight: 700;
}

.slide-meta-right {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
}

.mobile-nav-btn {
  display: none;
  width: 26px;
  height: 26px;
  border-radius: 999px;
  border: 1px solid #cbd5e1;
  background: #ffffff;
  color: #475569;
  font-size: 16px;
  line-height: 1;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  padding: 0;
}

.mobile-nav-btn:hover {
  border-color: #0284c7;
  color: #0284c7;
  background: #f0f9ff;
}

.slide-counter {
  font-size: 12px;
  font-weight: 700;
  color: #94a3b8;
  min-width: 30px;
  text-align: center;
}

.slide-title {
  margin: 2px 0 0;
  font-size: 24px;
  font-weight: 800;
  color: #0f172a;
}

.slide-headline {
  margin: 0;
  font-size: 15px;
  font-weight: 700;
  color: #1e293b;
  line-height: 1.45;
}

.slide-desc {
  margin: 0;
  font-size: 13.5px;
  color: #475569;
  line-height: 1.6;
}

.slide-highlights {
  margin: 4px 0 6px;
  padding: 0;
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: 7px;
}

.slide-highlights li {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  font-size: 13px;
  color: #334155;
  line-height: 1.45;
}

.hl-dot {
  width: 7px;
  height: 7px;
  border-radius: 999px;
  margin-top: 6px;
  flex-shrink: 0;
}

.slide-actions {
  margin-top: 4px;
}

.slide-cta {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 10px 18px;
  border-radius: 10px;
  color: #ffffff;
  text-decoration: none;
  font-size: 14px;
  font-weight: 700;
  transition: opacity 0.15s ease, transform 0.15s ease;
}

.slide-cta:hover {
  opacity: 0.92;
  transform: translateY(-1px);
}

/* 右側功能示意視覺卡 */
.slide-visual {
  border: 1px solid #e2e8f0;
  border-radius: 14px;
  padding: 16px;
  min-width: 0;
}

.mock-card {
  background: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  padding: 14px;
  display: flex;
  flex-direction: column;
  gap: 10px;
  box-shadow: 0 4px 12px rgba(15, 23, 42, 0.05);
}

.mock-bar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
}

.mock-title {
  font-size: 13px;
  font-weight: 800;
  color: #0f172a;
}

.mock-tag {
  font-size: 11px;
  font-weight: 700;
  padding: 2px 8px;
  border-radius: 999px;
}

.mock-tag.sky {
  background: #e0f2fe;
  color: #0369a1;
}

.mock-tag.teal {
  background: #ccfbf1;
  color: #0f766e;
}

.mock-tag.green {
  background: #dcfce7;
  color: #15803d;
}

.mock-tag.blue {
  background: #dbeafe;
  color: #1d4ed8;
}

.mock-svg {
  width: 100%;
  height: 130px;
  display: block;
}

.mock-svg.compact {
  height: 90px;
}

.mock-stat-row {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px;
}

.ms-box {
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  padding: 7px 8px;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.ms-box span {
  font-size: 11px;
  color: #64748b;
}

.ms-box strong {
  font-size: 13.5px;
  font-weight: 800;
  color: #0f172a;
}

.mock-schedule {
  display: flex;
  flex-direction: column;
  gap: 7px;
}

.sched-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 10px;
  border-radius: 8px;
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  font-size: 12.5px;
}

.sched-row.highlight {
  background: #fffbeb;
  border-color: #fde68a;
}

.sched-row.peak {
  background: #f0fdf4;
  border-color: #bbf7d0;
}

.sched-time {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-weight: 700;
  color: #334155;
  flex-shrink: 0;
}

.sched-name {
  flex: 1;
  font-weight: 700;
  color: #0f172a;
  min-width: 0;
}

.sched-chip,
.sched-mins {
  font-size: 11.5px;
  font-weight: 700;
  color: #475569;
  flex-shrink: 0;
}

.mini-stay {
  font-style: normal;
  margin-left: 4px;
  padding: 1px 5px;
  border-radius: 4px;
  background: #fef3c7;
  color: #92400e;
  font-size: 10.5px;
}

.mini-peak {
  font-style: normal;
  margin-left: 4px;
  padding: 1px 5px;
  border-radius: 4px;
  background: #dcfce7;
  color: #15803d;
  font-size: 10.5px;
}

.mock-pred-hero {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  background: #eff6ff;
  border: 1px solid #bfdbfe;
  border-radius: 8px;
  padding: 8px 12px;
}

.mock-pred-hero span {
  font-size: 12px;
  font-weight: 600;
  color: #475569;
}

.mock-pred-hero strong {
  font-size: 18px;
  font-weight: 800;
  color: #1d4ed8;
}

/* 底部功能分頁指示按鈕 */
.carousel-dots {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 8px;
  padding-top: 14px;
  border-top: 1px solid #f1f5f9;
}

.dot-tab {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 9px 11px;
  border-radius: 10px;
  border: 1px solid #e2e8f0;
  background: #f8fafc;
  color: #475569;
  font-size: 12.5px;
  font-weight: 700;
  text-align: left;
  cursor: pointer;
  transition: all 0.15s ease;
  min-width: 0;
}

.dot-tab:hover {
  border-color: #cbd5e1;
  color: #0f172a;
}

.dot-tab.active {
  background: #f0f9ff;
  border-color: #0284c7;
  color: #0369a1;
}

.dot-num {
  font-size: 11px;
  font-weight: 800;
  opacity: 0.7;
  flex-shrink: 0;
}

.dot-label {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

/* 切換淡入動畫 */
.slide-fade-enter-active,
.slide-fade-leave-active {
  transition: opacity 0.2s ease, transform 0.2s ease;
}

.slide-fade-enter-from {
  opacity: 0;
  transform: translateX(8px);
}

.slide-fade-leave-to {
  opacity: 0;
  transform: translateX(-8px);
}

@media (max-width: 960px) {
  .home-page {
    padding: 20px 18px 40px;
  }
  .carousel-shell {
    padding: 22px 46px 18px;
  }
  .slide-body {
    grid-template-columns: minmax(0, 1fr);
    gap: 18px;
  }
  .carousel-dots {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 640px) {
  .home-page {
    padding: 18px 16px 36px;
    gap: 16px;
  }
  .home-title {
    font-size: 20px;
    margin-bottom: 5px;
  }
  .home-subtitle {
    font-size: 13px;
    color: #64748b;
    line-height: 1.55;
  }
  .carousel-shell {
    padding: 18px 16px 16px;
    border-radius: 14px;
    gap: 16px;
  }
  .carousel-arrow {
    display: none;
  }
  .mobile-nav-btn {
    display: inline-flex;
  }
  .slide-body {
    min-height: 0;
    gap: 16px;
  }
  .slide-copy {
    gap: 8px;
  }
  .slide-title {
    font-size: 19px;
  }
  .slide-headline {
    font-size: 14px;
  }
  .slide-desc {
    font-size: 13px;
  }
  .slide-cta {
    width: 100%;
    justify-content: center;
    box-sizing: border-box;
    padding: 11px 16px;
  }
  .slide-visual {
    padding: 12px;
    border-radius: 12px;
  }
  .mock-card {
    padding: 12px;
  }
  .carousel-dots {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 6px;
    padding-top: 12px;
  }
  .dot-tab {
    padding: 8px 9px;
    gap: 5px;
    font-size: 12px;
    border-radius: 8px;
  }
  .dot-num {
    font-size: 10.5px;
  }
}
</style>
