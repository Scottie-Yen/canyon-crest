<template>
  <div class="home-placeholder">
    <h1 class="home-title">CanyonCrest</h1>
    <p class="home-desc">首頁內容規劃中，可先從左側選單或下方直接進入工具：</p>

    <div class="quick-links">
      <RouterLink to="/gpx" class="quick-card">
        <span class="card-icon">🗺️</span>
        <div>
          <strong>GPX 軌跡工作台</strong>
          <p>檢視等高線、修剪飄移打結、整理航點與照片打包</p>
        </div>
      </RouterLink>

      <RouterLink to="/topo" class="quick-card">
        <span class="card-icon">📐</span>
        <div>
          <strong>溪降 TOPO 剖面圖</strong>
          <p>輸入瀑布高度、固定點與危險地形，自動產出 TOPO 圖卡</p>
        </div>
      </RouterLink>

      <RouterLink to="/sunriver" class="quick-card">
        <span class="card-icon">⛰️</span>
        <div>
          <strong>百岳上河行程規劃</strong>
          <p>階段式選點排程、每日獨立上河倍率試算，並匯出含公式離線 Excel</p>
        </div>
      </RouterLink>
    </div>
  </div>
</template>

<script setup>
import { RouterLink } from "vue-router";
</script>

<style scoped>
.home-placeholder {
  max-width: 820px;
  margin: 0 auto;
  padding: 40px 20px;
}

.home-title {
  margin: 0;
  font-size: 1.6rem;
  color: #0f172a;
}

.home-desc {
  margin: 8px 0 24px;
  font-size: 0.92rem;
  color: #64748b;
}

.quick-links {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
  gap: 16px;
}

.quick-card {
  display: flex;
  align-items: flex-start;
  gap: 14px;
  padding: 18px;
  background-color: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  text-decoration: none;
  color: #0f172a;
  transition:
    border-color 0.15s,
    box-shadow 0.15s;
}

.quick-card:hover {
  border-color: #0284c7;
  box-shadow: 0 4px 12px rgba(2, 132, 199, 0.08);
}

.card-icon {
  font-size: 1.6rem;
  line-height: 1;
}

.quick-card strong {
  display: block;
  font-size: 1rem;
  margin-bottom: 4px;
}

.quick-card p {
  margin: 0;
  font-size: 0.84rem;
  color: #64748b;
  line-height: 1.5;
}
</style>
