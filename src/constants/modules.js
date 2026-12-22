// 系統可由管理者後台「版面控制」開關顯示的功能模組清單
export const APP_MODULES = [
  {
    id: "gpx",
    label: "GPX 軌跡工作台",
    icon: "🗺️",
    to: "/gpx",
    desc: "檢視地形與高度剖面、修剪飄移、新增航點與匯出 GPX／ZIP",
    guestAllowed: true
  },
  {
    id: "topo",
    label: "TOPO 剖面圖",
    icon: "📐",
    to: "/topo",
    desc: "製作溪降瀑布落差、固定點與建議繩長剖面圖卡",
    guestAllowed: true
  },
  {
    id: "sunriver",
    label: "百岳上河行程規劃",
    icon: "⛰️",
    to: "/sunriver",
    desc: "百岳上河步程接龍排程、倍率換算與匯出含公式 Excel",
    guestAllowed: true
  },
  {
    id: "segments",
    label: "路段時間預測資料庫",
    icon: "📊",
    to: "/segments",
    desc: "眾包 GPX 任意兩點實測時間查詢與多日行程試算表",
    guestAllowed: true
  },
  {
    id: "weather",
    label: "氣象與水文查詢",
    icon: "🌤️",
    to: "/weather",
    desc: "中央氣象署圖資、定點預報、水利署水位與集水區面積查詢",
    guestAllowed: true
  },
  {
    id: "notes",
    label: "個人技術筆記",
    icon: "📓",
    to: "/notes",
    desc: "整理溯溪、溪降、繩索與搜救技術筆記，支援圖文排版、指定分享群組與公開庫",
    guestAllowed: true
  },
  {
    id: "feedback",
    label: "意見回報",
    icon: "💬",
    to: "/feedback",
    desc: "回報系統問題與功能建議（僅限正式會員使用）",
    guestAllowed: false
  }
];

export const APP_MODULE_MAP = Object.fromEntries(
  APP_MODULES.map((m) => [m.id, m])
);

export function createDefaultVisibilityMap() {
  const map = {};
  for (const mod of APP_MODULES) {
    map[mod.id] = true;
  }
  return map;
}
