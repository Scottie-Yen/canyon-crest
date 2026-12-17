import { createRouter, createWebHistory } from "vue-router";
import HomeView from "../views/HomeView.vue";
import GpxWorkbenchView from "../views/GpxWorkbenchView.vue";
import TopoView from "../views/TopoView.vue";
import SunriverPlannerView from "../views/SunriverPlannerView.vue";

// 定義各個網址路徑對應要顯示的頁面元件
const routes = [
  {
    path: "/",
    name: "home",
    component: HomeView
  },
  {
    path: "/gpx",
    name: "gpx-workbench",
    component: GpxWorkbenchView
  },
  {
    path: "/topo",
    name: "topo",
    component: TopoView
  },
  {
    path: "/sunriver",
    name: "sunriver-planner",
    component: SunriverPlannerView
  }
];

// 建立 Vue Router 實例，使用 HTML5 History 模式管理網址切換
const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes
});

export default router;