# CanyonCrest 專案架構與開發寫作規範（AGENTS.md）

本文件為 **CanyonCrest**（台灣登山、溯溪、溪降戶外規劃工具站）的專案總覽、系統架構、權限模型、資料表慣例與 UI／程式碼寫作風格指南。所有 AI 開發代理與協作者在修改或新增功能前，應遵循本文件規範。

> **文件維護原則**：每次新增或調整重要頁面、資料庫資料表、權限／安全規則、外部資料源或共通 UI 互動慣例後，請順手同步更新本 `AGENTS.md`，確保文件與實際程式碼保持一致。

---

## 1. 技術棧與執行環境

- **前端**：Vue 3（`<script setup>` Composition API，**純 JavaScript，不使用 TypeScript**）、Vue Router 5、Vite 8、Leaflet 1.9、ExcelJS、JSZip、exifr / exifreader、heic2any / heic-to。
- **樣式**：各元件獨立 `<style scoped>` 純 CSS（**不引入 Tailwind / Bootstrap / UI 套件庫**）。
- **後端**：Cloudflare Python Worker（單檔入口 `backend/entry.py`，Pyodide 執行環境，由 `wrangler.jsonc` 定義）。
- **儲存**：
  - **Cloudflare D1（SQLite）**：綁定名稱 `DB`（資料庫 `canyon-crest-db`，結構定義於 `schema.sql`）。
  - **Cloudflare R2**：綁定名稱 `MEDIA`（存放 GPX 原檔、航點照片、大頭照、技術筆記圖片、天氣快照圖檔與意見回報附圖）。
- **環境變數**：`CWA_API_KEY`（中央氣象署開放資料授權碼，設於 `.dev.vars` 或 Cloudflare Secret）。

### 本機開發指令
```bash
# 1. 啟動後端 Python Worker（固定監聽 8787，Vite proxy 會將 /api 轉發到此埠）
npx wrangler dev --port 8787

# 2. 啟動前端 Vite Dev Server
npm run dev

# 3. 首次或重置本機 D1 資料表
npx wrangler d1 execute canyon-crest-db --local --file=schema.sql

# 4. 遠端部署 D1 schema（僅需在異動正式庫時執行）
npx wrangler d1 execute canyon-crest-db --remote --file=schema.sql
```

---

## 2. 目錄與檔案架構

```text
canyon-crest/
├── AGENTS.md                       # 本文件：專案架構、權限模型與寫作風格（AI 開新對話自動載入）
├── backend/
│   ├── entry.py                    # Cloudflare Python Worker 全部 API 與路由分發（Default.fetch）
│   └── wra_stations.py             # 經濟部水利署即時水位站座標清單
├── src/
│   ├── App.vue                     # 全站外殼：頂部導覽列、左側可收合選單、使用者選單、遊客提示
│   ├── router/index.js             # 路由表與全域守衛（登入、管理者、正式會員、版面顯示控制）
│   ├── constants/modules.js        # 全站功能模組清單（側邊欄、首頁、路由、後台版面控制單一來源）
│   ├── composables/useAuth.js      # 全域認證狀態、權限判斷（isAdmin/isGuest/canWriteCloud）與版面可見性
│   ├── components/
│   │   ├── RouteMap.vue            # GPX 工作台互動魯地圖
│   │   ├── ElevationChart.vue      # GPX 互動高度剖面圖
│   │   ├── TopoCanvas.vue          # 溪降 TOPO 自動分頁繪圖與匯出
│   │   ├── Topo3DViewer.vue        # 溪降 TOPO 3D 互動峽谷導覽動畫（純 TOPO 示意＋選填掛載 GPX 20m DTM 真實峽谷）
│   │   ├── RouteTagDropdown.vue    # 可即時打字搜尋的路線／山域標籤下拉選單（應對百條以上路線）
│   │   └── FeatureHelpModal.vue    # 各功能頁標題旁「?」使用教學彈窗（依需求分類與使用步驟）
│   ├── views/
│   │   ├── HomeView.vue            # 首頁功能輪播（依版面可見性動態過濾）
│   │   ├── LoginView.vue           # 會員登入、申請註冊、免註冊遊客登入
│   │   ├── GpxWorkbenchView.vue    # GPX 軌跡工作台（修剪、疊加、基本資訊編輯、照片航點與手機批次上傳進度、雲端共享、ZIP/GPX 匯出）
│   │   ├── TopoView.vue            # 溪降 TOPO 剖面圖產生器（HandLine、多岸別固定點／步行通過、單選技術標註、雲端共享、JSON、圖卡匯出）
│   │   ├── SunriverPlannerView.vue # 百岳上河行程規劃與時間試算（26 條路線、動態公式 Excel）
│   │   ├── SegmentStatsView.vue    # 路段時間預測資料庫（眾包 GPX 任意兩點查詢含跨軌拼接與反向地形推估＋多日行程規劃）
│   │   ├── WeatherView.vue         # 氣象與水文整合查詢（三大分頁：定點天氣查詢［不含集水區］／定點水文查詢［水文與實測＋集水區］／中央氣象局［全台圖資＋Windy 水氣］＋個人天氣快照復盤）
│   │   ├── TechNotesView.vue       # 個人技術筆記（Markdown 圖文編輯含 Ctrl+Z／圖片縮放並排／標籤自動補全＋自動目錄＋三段權限與常用分享群組）
│   │   ├── FeedbackView.vue        # 意見回報（三狀態、對話疊加、提案人按「已解決」結案）
│   │   ├── ProfileView.vue         # 個人資料、登山安全聯絡資訊與大頭照（異動自動留存 Log）
│   │   └── AdminView.vue           # 管理者後台（會員與權限管理、意見回報、版面控制、異動紀錄）
│   ├── utils/
│   │   ├── gpxParser.js            # GPX 解析、修剪、合併、匯出與 WGS84/TWD97 轉換
│   │   ├── segmentAnalyzer.js      # 路段實測 GPX 清洗（去漂移／停頓／異常速）與壓縮
│   │   ├── coordParser.js          # 智慧座標解析（WGS84 十進位／度分秒／TWD97 雙向轉換）
│   │   ├── catchmentTiles.js       # 集水區觀察員（wiwari/accTW）RGB 圖磚解碼（集水面積＋20m DTM 海拔）
│   │   ├── solarCalc.js            # 台灣日出／日落／天亮／天黑前端天文計算
│   │   ├── exportSunriverExcel.js  # 百岳上河含動態公式 Excel 匯出
│   │   ├── exportSegmentPlanExcel.js # 實測路段行程含動態公式＋點位座標工作表 Excel 匯出
│   │   ├── zipHandler.js           # GPX 圖文壓縮包打包與還原
│   │   ├── photoExifHandler.js     # 照片 EXIF GPS／時間讀取與 HEIC 轉檔
│   │   ├── cloudImageCompressor.js # 上傳雲端前前端 Canvas 壓縮為 WebP
│   │   └── markdownRenderer.js     # 純前端防 XSS Markdown 轉 HTML 與自動章節目錄（TOC）提取
│   └── data/
│       ├── sunriverData.js         # 百岳上河步程資料與示意圖清單
│       ├── taiwanOutdoorPlaces.js  # 內建台灣常見山岳／溪流地名座標庫
│       └── featureGuides.js        # 各功能頁「?」教學彈窗內容（依需求分類與操作步驟）
├── schema.sql                      # D1 完整資料表定義
├── wrangler.jsonc                  # Cloudflare Workers / D1 / R2 設定
└── vite.config.js                  # Vite 設定與 /api -> 127.0.0.1:8787 代理
```

---

## 3. 核心架構與權限設計規範

### 3.1 四段會員權限與免註冊遊客模式
- 系統角色與狀態由 `users.role`（`admin` | `member` | `guest`）與 `users.status`（`pending` | `approved` | `rejected`）組成：
  1. **管理員（`admin`）**：擁有全部功能、後台管理權限，且能看見被「版面控制」隱藏的測試中頁面。`is_super_admin = 1` 帳號不可被降權或停權。
  2. **一般會員（`member`）**：可使用所有已公開功能，並可上傳、編輯／刪除自己建立的雲端紀錄、提交意見回報與維護個人資料。
  3. **遊客／唯讀（`guest`）**：包含「登入頁免註冊遊客登入（不寫入 `users`/`sessions`，使用 `GUEST_SESSION_TOKEN` Cookie）」以及「被管理員調整為遊客權限的註冊會員」。**嚴格禁止任何寫入 D1 或 R2 的操作**，僅能查閱既有共享資料、本機編輯與匯出檔案（Excel / GPX / ZIP / JSON / 圖卡）。
  4. **停權（`status = 'rejected'`）**：帳號保留但立即清除所有 `sessions` 並禁止登入。

- **後端強制守衛（`backend/entry.py`）**：
  - `require_login(request)`：僅限**純讀取／純計算** API（如 `GET` 共享列表、`POST /api/segments/query`）。
  - `require_member(request)`：**所有會寫入／修改／刪除 D1 或 R2 的 API，以及個人資料／意見回報 API 一律使用此守衛**（會拒絕 `role == "guest"` 並回傳 HTTP `403`）。
  - `require_admin(request)`：所有 `/api/admin/*` 後台 API。
  - 清單與詳情 API 的 `can_edit` 一律使用 `can_edit_record(user, owner_id)`（或先檢查 `user["role"] != "guest"`），確保降級為遊客的帳號對舊紀錄也不會出現編輯／刪除按鈕。

- **前端唯讀原則**：
  - 透過 `useAuth()` 取得 `isGuest` / `canWriteCloud`。
  - 只要 `isGuest` 為 `true`：**直接隱藏所有「上傳／儲存到雲端」、「＋ 新增上傳」、「我上傳的」等寫入介面**，不留無效按鈕；路由守衛亦禁止進入 `meta.requiresMember` 頁面（`/profile`、`/feedback`）。

### 3.2 管理者後台「版面控制（功能顯示開關）」
- 儲存於 D1 `app_settings`（`key = 'module_visibility'`），登入與 `/api/auth/me` 會一併回傳 `layout_visibility`，避免額外請求。
- 單一來源為 `src/constants/modules.js` 的 `APP_MODULES` 與 `backend/entry.py` 的 `TOGGLEABLE_MODULE_IDS`。
- 關閉顯示的功能會從一般會員與遊客的**左側選單、首頁輪播**消失，且直接輸入網址會被 `router/index.js` 導回首頁；**管理者帳號仍會看到全部功能**（側邊欄標示「隱藏」標籤）方便持續測試。
- **新增功能頁面檢查清單**：
  1. 在 `src/constants/modules.js` 的 `APP_MODULES` 新增模組定義（含 `guestAllowed`）。
  2. 在 `backend/entry.py` 的 `TOGGLEABLE_MODULE_IDS` 同步加入該 `id`。
  3. 在 `src/router/index.js` 加上 `meta: { moduleId: "<id>" }`（若遊客不可進入再加 `requiresMember: true`）。
  4. 若該頁有雲端寫入功能，前端以 `v-if="!isGuest"` 隱藏寫入 UI，後端使用 `require_member()`。

### 3.3 後端 Python Worker 與資料庫慣例（`backend/entry.py`）
- **單檔 Worker 結構**：全部 API handler 定義為 `class Default(WorkerEntrypoint)` 的 `async def handle_*` 方法，統一由最底部的 `Default.fetch()` 分發。
- **Pyodide 互操作安全包裝**：
  - 讀取 D1 單筆／多筆結果務必經過 `row_to_dict()` / `rows_to_list()`；判斷 JS null/undefined 使用 `is_nullish()`；傳遞選項物件給 R2 / `JsResponse` 使用 `to_js_obj()`。
- **台灣時間（UTC+8）**：SQLite 一律使用 `datetime('now', '+8 hours')`，Python 端使用 `datetime.now(TW_TZ)`。
- **自我修復建表（Self-Healing Schema）**：新增資料表或欄位除了同步寫入 `schema.sql`，也應在對應 handler 前呼叫輕量 `_ensure_*_table()`（以 `CREATE TABLE IF NOT EXISTS` 及 `try/except ALTER TABLE` 實作並於實例上快取 `_ready` flag），避免既有環境未重跑 `schema.sql` 就報 HTTP 500。
- **硬刪除原則**：目前全站除「會員停權」外，其餘所有「刪除／移除」操作皆為真正永久刪除（D1 列與對應 R2 檔案同步清除）。
- **外部 API 快取**：抓取 CWA / WRA / Open-Meteo 統一透過 `fetch_json_cached(url, cache_key, ttl_sec)`，並在多來源查詢時使用 `asyncio.gather` 並行降低延遲。
- **全站安全防線**：
  - 寫入型 API（`POST`/`PUT`/`PATCH`/`DELETE`）統一於 `Default.fetch()` 執行 `verify_same_origin()` 同源檢查（相容本機 Vite 代理）。
  - 登入失敗、註冊申請與外部氣象／地名查詢皆由 D1 `rate_limits` 執行速率限制（回傳 HTTP `429`）。
  - 所有圖片上傳皆透過 `_read_and_validate_image_upload()` 驗證真實檔頭 Magic Bytes（PNG／JPEG／WebP），回傳 R2 圖片一律附加 `X-Content-Type-Options: nosniff` 與 `Content-Security-Policy: default-src 'none'; sandbox`；靜態資源亦於 `public/_headers` 設定防點擊劫持與安全標頭。

---

## 4. UI / UX 視覺設計與程式碼寫作風格

### 4.1 語言與領域術語
- 全站介面、提示、註解與錯誤訊息一律使用**繁體中文（台灣慣用詞彙）**。
- 遵循台灣戶外／登山／溪降慣用語：魯地圖、百岳、上河時間、TWD97 二度分帶、20m DTM、白牆、集水區、固定點、架站、垂降、高繞。

### 4.2 色彩與版面系統
- **明亮簡潔高對比風格**：
  - 頁面底色：`#f8fafc`
  - 卡片容器：`#ffffff`、`border: 1px solid #e2e8f0`、`border-radius: 12px ~ 14px`
  - 主色（Sky Blue）：`#0284c7`（hover `#0369a1`、淡底 `#f0f9ff` / `#e0f2fe`）
  - 文字主色：`#0f172a`、次要 `#334155` / `#475569`、弱化 `#64748b`
  - 語意色：成功／已通過 `#16a34a`（底 `#f0fdf4`）、警告／待處理／隱藏 `#92400e`（底 `#fffbeb` / `#fef3c7`）、危險／刪除 `#dc2626` / `#b91c1c`（底 `#fef2f2`）
- **雙欄並排對齊**：左右並排卡片（如左地圖、右資訊欄）使用 CSS Grid 搭配 `align-items: stretch`，地圖區以 `flex: 1 1 560px; min-height: 560px` 自動延展，確保左右卡片上下邊界切齊（手機版 `<= 960px` 改為單欄固定高度）。

### 4.3 全站統一互動元件與細節慣例
1. **右側固定垂直置中功能列（`.floating-toolbar`）**：
   - 凡屬規劃／工作台型頁面（`GpxWorkbenchView`、`TopoView`、`SunriverPlannerView`、`SegmentStatsView`、`TechNotesView`、`WeatherView`），開新空白、雲端存取、匯出 Excel／GPX／ZIP／MD／圖卡、天氣快照與筆記管理等主要操作**一律統一收斂在右側固定垂直置中圖示列**（桌機左側浮現深色 tooltip；手機 `<= 640px` 自動轉為底部橫排工具列），**不要在頁面標題旁或內文表單內重複放置「開新」「更新雲端」等按鈕**。
   - `SunriverPlannerView` 與 `SegmentStatsView` 已移除本機 JSON 匯入／匯出與複製行程文字，僅保留 Excel 匯出與雲端共享。
2. **底部深色浮動小提示（Toast）**：
   - 操作成功提示（儲存、加入行程、送出回報、結案等）優先使用畫面底部中央深色浮動小提示（`background: #0f172a`、3.5 秒自動消失、附 `✕` 關閉按鈕，必要時附「查看 ↓」捲動按鈕），**不要在表單內塞靜態佔位的綠色長條框**。
3. **彈跳視窗（Modal）遮罩事件**：
   - **一律使用 `@mousedown.self`（嚴禁使用 `@click.self`）** 關閉彈窗！否則使用者在輸入框內反白拖曳選取文字時若滑鼠移出視窗外放開，會誤觸關閉彈窗。
   - 同步支援按 `Escape` 關閉彈窗與圖片放大燈箱。
4. **避免大量標籤／表格撐爆畫面**：
   - 可能累積數十到上百個分類的標籤（如 GPX 路線／山域）**不要平鋪成一整排 Pill 按鈕**，一律改用可打字即時過濾的下拉選單（參考 `src/components/RouteTagDropdown.vue`）。
   - 欄位較多或跨多組資料的對照表（如 4 模型 7 天逐 3 小時比對）改用寬版彈跳視窗（`<Teleport to="body">`），並加上 **滑鼠移過整列反藍高亮（`tr:hover td { background-color: #dbeafe }`）** 方便橫向閱讀。
5. **精簡操作與防呆自動化（Anti-Clutter）**：
   - 拿掉多餘按鈕與沒意義的開關（例如：排程接龍只留主動作、D2 起自動延續前一日最後一站、點位海拔自動取 20m DTM、查詢歷史只存「主動搜尋」而非隨手點擊地圖、集水區水系與水氣等壓線固定常開、預報直接呈現最長 7 天）。
   - 橫排多欄卡片（如 GPX 初始頁雲端歷史紀錄）固定保留單行備註高度以確保同排卡片切齊；單欄垂直抽屜列表則不為空備註保留空白行。
   - 三大規劃工具（`SegmentStatsView`、`SunriverPlannerView`、`TopoView`）與技術筆記草稿皆實作 `localStorage` 自動暫存，避免重整頁面資料遺失。
   - **手機批次照片上傳體驗**：`GpxWorkbenchView` 與 `TechNotesView` 共用 `cc_photo_pick_tip_dismissed_v1` 提醒彈窗（提醒 iPhone 按「✓」後稍候背景轉檔並建議每次選 20～30 張，彈窗內以 `<label for="...">` 直接觸發 `<input type="file">` 保留 iOS Safari 信任點擊手勢），並顯示逐張 `X / Y` 進度。
   - **溪降 TOPO 節點向下相容慣例**：瀑布依進站順序將 `HandLine`（`handlines[]`，低調灰底）置於主「固定點／通過方式設定」（`anchors[]`，淺藍重點框，支援多岸別人工／天然／步行）上方；`techTags` 採單選操作但維持 0～1 元素陣列，並同步寫回舊單一欄位（`anchorSide`/`anchorCategory`/`anchorDetail`）確保舊資料 100% 相容。
6. **各功能頁標題旁「?」使用說明彈窗**：
   - 每個主要功能頁的 `<h1>` 標題旁皆附 `<FeatureHelpModal guide-key="..." />`，點擊後以 `<Teleport to="body">` 彈窗呈現（`@mousedown.self`＋`Escape` 關閉），依使用需求分門別類提供編號操作步驟與小提醒；新增功能頁時請同步於 `src/data/featureGuides.js` 補齊對應教學。

### 4.4 Vue 3 與 Leaflet 常見避坑規範
- **Vue `<script setup>` 匯入常數**：若從外部檔案匯入的常數（如 `APP_MODULES`）要在 `<template>` 中直接使用，建議於 `<script setup>` 內指派給區域變數（例如 `const layoutModules = APP_MODULES`），避免 Vite 熱重載時偶發 `_ctx.XXX is undefined`。
- **條件區塊順序**：修改大型 `<template v-if>` / `<template v-else-if>` / `<template v-else>` 分頁時，務必確認 `v-else` 永遠位於最後一個分支。
- **Leaflet 防捲動跑位與自動重算尺寸**：
  - 建立地圖後一律呼叫 `map.getContainer().removeAttribute("tabindex")` 並設定 `keyboard: false`，防止第一次點擊地圖時瀏覽器自動 focus 造成整頁捲動跑位。
  - 使用 `ResizeObserver` 監聽地圖容器並呼叫 `map.invalidateSize(false)`。
- **前端回傳解析**：呼叫後端 API 時留意 `parseJsonSafe` 或驗證 `res.ok && data.ok`，並在網路請求加 `credentials: "same-origin"`。

---

## 5. 常用外部資料來源速查

| 用途 | 來源 | 專案位置 |
|---|---|---|
| 台灣等高線底圖 | 魯地圖（`tile.happyman.idv.tw/map/moi_osm` & `rudy`）、OpenTopoMap、OSM | `RouteMap.vue`, `SegmentStatsView.vue`, `WeatherView.vue` |
| 集水區面積與 20m 海拔 | 集水區觀察員（`wiwari/accTW`，內政部 20m DTM RGB 圖磚） | `src/utils/catchmentTiles.js` |
| 氣象雷達／雨量／預報／警特報 | 中央氣象署（CWA）Open Data（`O-A0001/2/3`、`F-D0047-*`、`F-C0035-*`、`W-C0033-001`） | `backend/entry.py` |
| 河川即時水位 | 經濟部水利署（WRA）即時水位 API ＋ `backend/wra_stations.py` | `backend/entry.py` |
| 國際數值模式高空雲霧與雨量 | Open-Meteo（支援 `best_match`、`ecmwf_ifs025`、`gfs_seamless`、`jma_seamless`、`icon_seamless` 完整 7 天逐 3h） | `backend/entry.py`, `WeatherView.vue` |
| 水氣動態大圖 | Windy Embed（`embed.windy.com/embed2.html`，支援相對濕度 850h/700h、雲量、降雨與 ECMWF/GFS/ICON） | `WeatherView.vue` |
