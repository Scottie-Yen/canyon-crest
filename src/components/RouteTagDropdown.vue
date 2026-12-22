<script setup>
import { ref, computed, nextTick, onMounted, onBeforeUnmount } from "vue";

const props = defineProps({
  modelValue: {
    type: String,
    default: ""
  },
  tags: {
    type: Array,
    default: () => []
  },
  totalCount: {
    type: Number,
    default: 0
  },
  placeholder: {
    type: String,
    default: "全部山域／路線"
  },
  fullWidth: {
    type: Boolean,
    default: false
  }
});

const emit = defineEmits(["update:modelValue"]);

const rootRef = ref(null);
const searchInputRef = ref(null);
const isOpen = ref(false);
const searchQuery = ref("");

const selectedTagObj = computed(() =>
  props.tags.find((t) => t.name === props.modelValue) || null
);

const filteredTags = computed(() => {
  const raw = searchQuery.value.trim().toLowerCase();
  if (!raw) return props.tags;
  const tokens = raw.split(/\s+/).filter(Boolean);
  return props.tags.filter((t) => {
    const nameLower = (t.name || "").toLowerCase();
    return tokens.every((tk) => nameLower.includes(tk));
  });
});

function toggleOpen() {
  if (isOpen.value) {
    closeDropdown();
    return;
  }
  isOpen.value = true;
  searchQuery.value = "";
  nextTick(() => {
    searchInputRef.value?.focus();
  });
}

function closeDropdown() {
  isOpen.value = false;
  searchQuery.value = "";
}

function selectTag(tagName) {
  emit("update:modelValue", tagName);
  closeDropdown();
}

function clearSelection() {
  emit("update:modelValue", "");
  closeDropdown();
}

function handleEnter() {
  if (!searchQuery.value.trim()) {
    selectTag("");
    return;
  }
  if (filteredTags.value.length > 0) {
    selectTag(filteredTags.value[0].name);
  }
}

function handleDocumentMouseDown(e) {
  if (!isOpen.value) return;
  if (rootRef.value && !rootRef.value.contains(e.target)) {
    closeDropdown();
  }
}

onMounted(() => {
  document.addEventListener("mousedown", handleDocumentMouseDown);
});

onBeforeUnmount(() => {
  document.removeEventListener("mousedown", handleDocumentMouseDown);
});
</script>

<template>
  <div
    ref="rootRef"
    class="rtd-wrap"
    :class="{ 'rtd-full': fullWidth, 'rtd-open': isOpen }"
  >
    <div
      class="rtd-trigger"
      :class="{ active: Boolean(modelValue) }"
      role="button"
      tabindex="0"
      :aria-expanded="isOpen"
      @click="toggleOpen"
      @keydown.enter.prevent="toggleOpen"
      @keydown.space.prevent="toggleOpen"
    >
      <span class="rtd-trigger-label">
        <span class="rtd-tag-icon" aria-hidden="true">🏷️</span>
        <span class="rtd-trigger-text">
          {{
            modelValue
              ? `${modelValue}（${selectedTagObj?.count ?? 0}）`
              : `${placeholder}（${totalCount}）`
          }}
        </span>
      </span>

      <span class="rtd-trigger-right">
        <button
          v-if="modelValue"
          type="button"
          class="rtd-clear-btn"
          title="清除標籤篩選"
          @click.stop="clearSelection"
        >
          ✕
        </button>
        <span class="rtd-caret" :class="{ up: isOpen }" aria-hidden="true">▾</span>
      </span>
    </div>

    <div v-if="isOpen" class="rtd-popover">
      <div class="rtd-search-box">
        <input
          ref="searchInputRef"
          v-model="searchQuery"
          type="text"
          class="rtd-search-input"
          :placeholder="`搜尋 ${tags.length} 個路線／山域標籤...`"
          @keydown.esc.stop.prevent="closeDropdown"
          @keydown.enter.prevent="handleEnter"
        />
        <button
          v-if="searchQuery"
          type="button"
          class="rtd-search-clear"
          aria-label="清除搜尋文字"
          @click="searchQuery = ''; searchInputRef?.focus()"
        >
          ✕
        </button>
      </div>

      <div class="rtd-options" role="listbox">
        <button
          v-if="!searchQuery.trim()"
          type="button"
          class="rtd-option"
          :class="{ selected: modelValue === '' }"
          role="option"
          :aria-selected="modelValue === ''"
          @click="selectTag('')"
        >
          <span class="rtd-opt-name">{{ placeholder }}</span>
          <span class="rtd-opt-count">{{ totalCount }}</span>
        </button>

        <button
          v-for="tag in filteredTags"
          :key="tag.name"
          type="button"
          class="rtd-option"
          :class="{ selected: modelValue === tag.name }"
          role="option"
          :aria-selected="modelValue === tag.name"
          @click="selectTag(tag.name)"
        >
          <span class="rtd-opt-name">🏷️ {{ tag.name }}</span>
          <span class="rtd-opt-count">{{ tag.count }}</span>
        </button>

        <div v-if="filteredTags.length === 0" class="rtd-empty">
          找不到符合「{{ searchQuery }}」的路線／山域
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.rtd-wrap {
  position: relative;
  display: inline-flex;
  flex-direction: column;
  flex: 0 1 200px;
  min-width: 155px;
  max-width: 240px;
}

.rtd-wrap.rtd-full {
  display: flex;
  flex: none;
  width: 100%;
  min-width: 0;
  max-width: none;
}

.rtd-trigger {
  height: 36px;
  padding: 0 10px;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  background: #ffffff;
  color: #0f172a;
  font-size: 13px;
  font-weight: 600;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  cursor: pointer;
  user-select: none;
  box-sizing: border-box;
  transition: border-color 0.14s ease, background-color 0.14s ease;
}

.rtd-trigger:hover {
  border-color: #94a3b8;
  background: #f8fafc;
}

.rtd-wrap.rtd-open .rtd-trigger {
  border-color: #0284c7;
  box-shadow: 0 0 0 2px rgba(2, 132, 199, 0.14);
}

.rtd-trigger.active {
  background: #f0f9ff;
  border-color: #38bdf8;
  color: #0369a1;
}

.rtd-trigger-label {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  min-width: 0;
  overflow: hidden;
}

.rtd-tag-icon {
  flex-shrink: 0;
  font-size: 12.5px;
}

.rtd-trigger-text {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.rtd-trigger-right {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  flex-shrink: 0;
}

.rtd-clear-btn {
  width: 18px;
  height: 18px;
  border: none;
  border-radius: 999px;
  background: #bae6fd;
  color: #0369a1;
  font-size: 10.5px;
  font-weight: 800;
  line-height: 1;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  padding: 0;
}

.rtd-clear-btn:hover {
  background: #0284c7;
  color: #ffffff;
}

.rtd-caret {
  font-size: 12px;
  color: #64748b;
  transition: transform 0.14s ease;
}

.rtd-caret.up {
  transform: rotate(180deg);
}

.rtd-popover {
  position: absolute;
  top: calc(100% + 5px);
  left: 0;
  z-index: 1200;
  width: 100%;
  min-width: 240px;
  background: #ffffff;
  border: 1px solid #cbd5e1;
  border-radius: 10px;
  box-shadow: 0 12px 28px rgba(15, 23, 42, 0.16);
  overflow: hidden;
  display: flex;
  flex-direction: column;
}

.rtd-search-box {
  position: relative;
  padding: 8px;
  border-bottom: 1px solid #e2e8f0;
  background: #f8fafc;
}

.rtd-search-input {
  width: 100%;
  height: 32px;
  padding: 0 26px 0 10px;
  border: 1px solid #cbd5e1;
  border-radius: 7px;
  background: #ffffff;
  color: #0f172a;
  font-size: 12.5px;
  box-sizing: border-box;
  outline: none;
}

.rtd-search-input:focus {
  border-color: #0284c7;
  box-shadow: 0 0 0 2px rgba(2, 132, 199, 0.12);
}

.rtd-search-clear {
  position: absolute;
  right: 14px;
  top: 50%;
  transform: translateY(-50%);
  border: none;
  background: transparent;
  color: #64748b;
  font-size: 12px;
  cursor: pointer;
  padding: 2px 4px;
}

.rtd-search-clear:hover {
  color: #0f172a;
}

.rtd-options {
  max-height: 240px;
  overflow-y: auto;
  padding: 4px;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.rtd-option {
  width: 100%;
  border: none;
  border-radius: 7px;
  background: transparent;
  color: #1e293b;
  padding: 7px 9px;
  font-size: 12.5px;
  font-weight: 600;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  text-align: left;
  cursor: pointer;
}

.rtd-option:hover {
  background: #f1f5f9;
}

.rtd-option.selected {
  background: #e0f2fe;
  color: #0369a1;
  font-weight: 700;
}

.rtd-opt-name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.rtd-opt-count {
  flex-shrink: 0;
  padding: 1px 7px;
  border-radius: 999px;
  background: #e2e8f0;
  color: #475569;
  font-size: 11px;
  font-weight: 700;
}

.rtd-option.selected .rtd-opt-count {
  background: #0284c7;
  color: #ffffff;
}

.rtd-empty {
  padding: 14px 10px;
  text-align: center;
  font-size: 12.5px;
  color: #64748b;
}
</style>
