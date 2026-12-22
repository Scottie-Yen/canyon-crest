<script setup>
import { ref, computed, onMounted, onBeforeUnmount } from "vue";
import { FEATURE_GUIDES } from "../data/featureGuides";

const props = defineProps({
  guideKey: {
    type: String,
    required: true,
  },
});

const guidesMap = FEATURE_GUIDES;
const isOpen = ref(false);
const activeCatIdx = ref(0);

const guide = computed(() => guidesMap[props.guideKey] || null);
const categories = computed(() => guide.value?.categories || []);
const activeCategory = computed(
  () => categories.value[activeCatIdx.value] || categories.value[0] || null
);

function openModal() {
  activeCatIdx.value = 0;
  isOpen.value = true;
}

function closeModal() {
  isOpen.value = false;
}

function selectCategory(idx) {
  if (idx >= 0 && idx < categories.value.length) {
    activeCatIdx.value = idx;
  }
}

function handleKeydown(e) {
  if (e.key === "Escape" && isOpen.value) {
    closeModal();
  }
}

onMounted(() => {
  window.addEventListener("keydown", handleKeydown);
});

onBeforeUnmount(() => {
  window.removeEventListener("keydown", handleKeydown);
});
</script>

<template>
  <button
    v-if="guide"
    type="button"
    class="help-trigger-btn"
    :title="`查看「${guide.title}」使用說明`"
    :aria-label="`查看「${guide.title}」使用說明`"
    @click="openModal"
  >
    ?
  </button>

  <Teleport to="body">
    <div
      v-if="isOpen && guide"
      class="help-modal-backdrop"
      role="dialog"
      aria-modal="true"
      :aria-labelledby="`help-modal-title-${props.guideKey}`"
      @mousedown.self="closeModal"
    >
      <div class="help-modal-card">
        <div class="help-modal-header">
          <div class="help-modal-title-wrap">
            <span class="help-modal-icon" aria-hidden="true">{{ guide.icon }}</span>
            <div>
              <h2 :id="`help-modal-title-${props.guideKey}`" class="help-modal-title">
                {{ guide.title }} — 使用說明
              </h2>
              <p class="help-modal-summary">
                <strong v-if="guide.summaryLead" class="help-modal-summary-lead">{{ guide.summaryLead }}</strong>{{ guide.summary }}
              </p>
            </div>
          </div>
          <button
            type="button"
            class="help-modal-close"
            title="關閉（Esc）"
            aria-label="關閉使用說明"
            @click="closeModal"
          >
            ✕
          </button>
        </div>

        <div class="help-cat-bar" role="tablist" aria-label="功能需求分類">
          <button
            v-for="(cat, idx) in categories"
            :key="cat.id"
            type="button"
            role="tab"
            :aria-selected="idx === activeCatIdx"
            class="help-cat-tab"
            :class="{ active: idx === activeCatIdx }"
            @click="selectCategory(idx)"
          >
            <span class="help-cat-num">{{ idx + 1 }}</span>
            <span>{{ cat.label }}</span>
          </button>
        </div>

        <div v-if="activeCategory" class="help-modal-body" role="tabpanel">
          <div class="help-scenario-box">
            <span class="help-scenario-badge">適用需求</span>
            <span class="help-scenario-text">{{ activeCategory.scenario }}</span>
          </div>

          <div class="help-steps-heading">使用步驟</div>
          <ol class="help-steps-list">
            <li
              v-for="(step, sIdx) in activeCategory.steps"
              :key="sIdx"
              class="help-step-item"
            >
              <span class="help-step-badge">{{ sIdx + 1 }}</span>
              <span class="help-step-text">{{ step }}</span>
            </li>
          </ol>

          <div v-if="activeCategory.tip" class="help-tip-box">
            <span class="help-tip-icon" aria-hidden="true">💡</span>
            <div>
              <span class="help-tip-label">小提醒：</span>
              <span class="help-tip-text">{{ activeCategory.tip }}</span>
            </div>
          </div>
        </div>

        <div class="help-modal-footer">
          <div class="help-nav-btns">
            <button
              type="button"
              class="help-nav-btn"
              :disabled="activeCatIdx <= 0"
              @click="selectCategory(activeCatIdx - 1)"
            >
              ← 上一分類
            </button>
            <button
              type="button"
              class="help-nav-btn"
              :disabled="activeCatIdx >= categories.length - 1"
              @click="selectCategory(activeCatIdx + 1)"
            >
              下一分類 →
            </button>
          </div>
          <button type="button" class="help-done-btn" @click="closeModal">
            我知道了
          </button>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.help-trigger-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  min-width: 24px;
  border-radius: 999px;
  border: 1.5px solid #cbd5e1;
  background: #f8fafc;
  color: #475569;
  font-size: 13px;
  font-weight: 700;
  line-height: 1;
  cursor: pointer;
  padding: 0;
  flex-shrink: 0;
  transition: background-color 0.15s ease, border-color 0.15s ease, color 0.15s ease,
    transform 0.15s ease;
}

.help-trigger-btn:hover {
  background: #e0f2fe;
  border-color: #0284c7;
  color: #0284c7;
  transform: translateY(-1px);
}

.help-trigger-btn:focus-visible {
  outline: 2px solid #0284c7;
  outline-offset: 2px;
}

.help-modal-backdrop {
  position: fixed;
  inset: 0;
  z-index: 2600;
  background: rgba(15, 23, 42, 0.52);
  backdrop-filter: blur(2px);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 16px;
}

.help-modal-card {
  width: 100%;
  max-width: 680px;
  max-height: min(86vh, 720px);
  background: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 14px;
  box-shadow: 0 20px 50px rgba(15, 23, 42, 0.22);
  display: flex;
  flex-direction: column;
  overflow: hidden;
  color: #0f172a;
}

.help-modal-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  padding: 18px 20px 14px;
  border-bottom: 1px solid #e2e8f0;
  background: #f8fafc;
}

.help-modal-title-wrap {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  min-width: 0;
}

.help-modal-icon {
  font-size: 22px;
  line-height: 1.2;
  flex-shrink: 0;
}

.help-modal-title {
  margin: 0;
  font-size: 17px;
  font-weight: 700;
  color: #0f172a;
  line-height: 1.35;
}

.help-modal-summary {
  margin: 4px 0 0;
  font-size: 13px;
  color: #475569;
  line-height: 1.55;
}

.help-modal-summary-lead {
  color: #0f172a;
  font-weight: 700;
}

.help-modal-close {
  border: none;
  background: transparent;
  color: #64748b;
  width: 30px;
  height: 30px;
  border-radius: 8px;
  font-size: 16px;
  cursor: pointer;
  flex-shrink: 0;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  transition: background-color 0.15s ease, color 0.15s ease;
}

.help-modal-close:hover {
  background: #e2e8f0;
  color: #0f172a;
}

.help-cat-bar {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  padding: 12px 20px;
  border-bottom: 1px solid #e2e8f0;
  background: #ffffff;
}

.help-cat-tab {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 6px 12px;
  border-radius: 999px;
  border: 1px solid #cbd5e1;
  background: #f8fafc;
  color: #334155;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
  transition: background-color 0.15s ease, border-color 0.15s ease, color 0.15s ease;
}

.help-cat-tab:hover {
  background: #f0f9ff;
  border-color: #7dd3fc;
  color: #0369a1;
}

.help-cat-tab.active {
  background: #0284c7;
  border-color: #0284c7;
  color: #ffffff;
}

.help-cat-num {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 18px;
  height: 18px;
  border-radius: 999px;
  background: rgba(15, 23, 42, 0.08);
  font-size: 11px;
  font-weight: 700;
}

.help-cat-tab.active .help-cat-num {
  background: rgba(255, 255, 255, 0.24);
  color: #ffffff;
}

.help-modal-body {
  padding: 18px 20px;
  overflow-y: auto;
  flex: 1 1 auto;
}

.help-scenario-box {
  display: flex;
  align-items: baseline;
  gap: 8px;
  padding: 10px 12px;
  border-radius: 10px;
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  margin-bottom: 16px;
}

.help-scenario-badge {
  flex-shrink: 0;
  font-size: 11px;
  font-weight: 700;
  padding: 2px 7px;
  border-radius: 999px;
  background: #e0f2fe;
  color: #0369a1;
}

.help-scenario-text {
  font-size: 13.5px;
  color: #334155;
  line-height: 1.5;
  font-weight: 500;
}

.help-steps-heading {
  font-size: 13px;
  font-weight: 700;
  color: #64748b;
  letter-spacing: 0.02em;
  margin-bottom: 10px;
}

.help-steps-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.help-step-item {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 10px 12px;
  border-radius: 10px;
  background: #ffffff;
  border: 1px solid #e2e8f0;
}

.help-step-badge {
  flex-shrink: 0;
  width: 22px;
  height: 22px;
  border-radius: 999px;
  background: #e0f2fe;
  color: #0284c7;
  font-size: 12px;
  font-weight: 700;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  margin-top: 1px;
}

.help-step-text {
  font-size: 14px;
  color: #1e293b;
  line-height: 1.6;
}

.help-tip-box {
  margin-top: 14px;
  display: flex;
  align-items: flex-start;
  gap: 8px;
  padding: 10px 12px;
  border-radius: 10px;
  background: #f0f9ff;
  border: 1px solid #bae6fd;
  font-size: 13px;
  line-height: 1.55;
  color: #0c4a6e;
}

.help-tip-icon {
  flex-shrink: 0;
  line-height: 1.4;
}

.help-tip-label {
  font-weight: 700;
}

.help-modal-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 12px 20px;
  border-top: 1px solid #e2e8f0;
  background: #f8fafc;
}

.help-nav-btns {
  display: flex;
  align-items: center;
  gap: 8px;
}

.help-nav-btn {
  padding: 6px 12px;
  border-radius: 8px;
  border: 1px solid #cbd5e1;
  background: #ffffff;
  color: #334155;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
  transition: background-color 0.15s ease, border-color 0.15s ease;
}

.help-nav-btn:hover:not(:disabled) {
  background: #f0f9ff;
  border-color: #7dd3fc;
  color: #0369a1;
}

.help-nav-btn:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

.help-done-btn {
  padding: 7px 16px;
  border-radius: 8px;
  border: none;
  background: #0284c7;
  color: #ffffff;
  font-size: 13.5px;
  font-weight: 600;
  cursor: pointer;
  transition: background-color 0.15s ease;
}

.help-done-btn:hover {
  background: #0369a1;
}

@media (max-width: 640px) {
  .help-modal-backdrop {
    padding: 10px;
  }

  .help-modal-header {
    padding: 14px 16px 12px;
  }

  .help-cat-bar {
    padding: 10px 16px;
    gap: 6px;
  }

  .help-cat-tab {
    font-size: 12.5px;
    padding: 5px 10px;
  }

  .help-modal-body {
    padding: 14px 16px;
  }

  .help-modal-footer {
    padding: 10px 16px;
  }
}
</style>
