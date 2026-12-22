<script setup>
import { ref, reactive, computed, onMounted } from "vue";
import { useAuth } from "../composables/useAuth";

const { user, updateUser } = useAuth();

const loading = ref(true);
const saving = ref(false);
const avatarUploading = ref(false);
const errorMsg = ref("");
const successMsg = ref("");
const avatarHint = ref("");
const avatarInputRef = ref(null);

const username = ref("");
const avatarUrl = ref("");
const updatedAt = ref("");

const form = reactive({
  display_name: "",
  real_name: "",
  gender: "",
  birth_date: "",
  nationality: "",
  id_number: "",
  email: "",
  phone: "",
  address: "",
  emergency_contact_name: "",
  emergency_contact_relation: "",
  emergency_contact_phone: "",
  blood_type: "",
  medical_note: "",
  safety_note: ""
});

const savedSnapshot = ref("");

const avatarInitial = computed(() => {
  const name = (form.display_name || user.value?.display_name || username.value || "?").trim();
  return name ? name.slice(0, 1).toUpperCase() : "?";
});

const hasUnsavedChanges = computed(() => {
  if (!savedSnapshot.value) return false;
  return JSON.stringify(form) !== savedSnapshot.value;
});

function applyProfileToForm(profile) {
  username.value = profile.username || user.value?.username || "";
  avatarUrl.value = profile.avatar_url || "";
  updatedAt.value = profile.updated_at || "";

  form.display_name = profile.display_name || "";
  form.real_name = profile.real_name || "";
  form.gender = profile.gender || "";
  form.birth_date = profile.birth_date || "";
  form.nationality = profile.nationality || "";
  form.id_number = profile.id_number || "";
  form.email = profile.email || "";
  form.phone = profile.phone || "";
  form.address = profile.address || "";
  form.emergency_contact_name = profile.emergency_contact_name || "";
  form.emergency_contact_relation = profile.emergency_contact_relation || "";
  form.emergency_contact_phone = profile.emergency_contact_phone || "";
  form.blood_type = profile.blood_type || "";
  form.medical_note = profile.medical_note || "";
  form.safety_note = profile.safety_note || "";

  savedSnapshot.value = JSON.stringify(form);
}

function resetUnsaved() {
  if (!savedSnapshot.value) return;
  try {
    const parsed = JSON.parse(savedSnapshot.value);
    Object.assign(form, parsed);
    errorMsg.value = "";
    successMsg.value = "";
  } catch {
    // ignore
  }
}

async function loadProfile() {
  loading.value = true;
  errorMsg.value = "";
  try {
    const res = await fetch("/api/profile", { credentials: "same-origin" });
    const data = await res.json();
    if (!res.ok || !data.ok) {
      throw new Error(data.error || "無法載入個人資訊");
    }
    if (data.user) {
      updateUser(data.user);
    }
    applyProfileToForm(data.profile || {});
  } catch (err) {
    errorMsg.value = err.message || "載入失敗";
  } finally {
    loading.value = false;
  }
}

async function saveProfile() {
  errorMsg.value = "";
  successMsg.value = "";
  const trimmedName = form.display_name.trim();
  if (!trimmedName || trimmedName.length > 30) {
    errorMsg.value = "暱稱不可空白，且需為 1～30 字";
    return;
  }

  saving.value = true;
  try {
    const res = await fetch("/api/profile", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin",
      body: JSON.stringify({ ...form, display_name: trimmedName })
    });
    const data = await res.json();
    if (!res.ok || !data.ok) {
      throw new Error(data.error || "儲存失敗");
    }
    if (data.user) {
      updateUser(data.user);
    }
    if (data.profile) {
      applyProfileToForm(data.profile);
    } else {
      savedSnapshot.value = JSON.stringify(form);
    }
    successMsg.value = data.changed
      ? "個人資訊已儲存更新。"
      : "資料內容沒有變動。";
  } catch (err) {
    errorMsg.value = err.message || "儲存失敗，請稍後再試";
  } finally {
    saving.value = false;
  }
}

function triggerAvatarPicker() {
  avatarInputRef.value?.click();
}

function loadImageFromFile(file) {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(file);
    const img = new Image();
    img.onload = () => {
      URL.revokeObjectURL(url);
      resolve(img);
    };
    img.onerror = () => {
      URL.revokeObjectURL(url);
      reject(new Error("無法讀取此圖片檔案"));
    };
    img.src = url;
  });
}

function canvasToBlob(canvas, type, quality) {
  return new Promise((resolve) => {
    canvas.toBlob((blob) => resolve(blob), type, quality);
  });
}

async function compressAvatarFile(file) {
  const img = await loadImageFromFile(file);
  const srcW = img.naturalWidth || img.width;
  const srcH = img.naturalHeight || img.height;
  if (!srcW || !srcH) {
    throw new Error("圖片尺寸無效");
  }

  // 置中裁切為正方形並縮放至 256x256
  const targetSize = 256;
  const side = Math.min(srcW, srcH);
  const sx = Math.floor((srcW - side) / 2);
  const sy = Math.floor((srcH - side) / 2);

  const canvas = document.createElement("canvas");
  canvas.width = targetSize;
  canvas.height = targetSize;
  const ctx = canvas.getContext("2d");
  ctx.fillStyle = "#ffffff";
  ctx.fillRect(0, 0, targetSize, targetSize);
  ctx.imageSmoothingEnabled = true;
  ctx.imageSmoothingQuality = "high";
  ctx.drawImage(img, sx, sy, side, side, 0, 0, targetSize, targetSize);

  const maxBytes = 250 * 1024;
  let mime = "image/webp";
  let blob = await canvasToBlob(canvas, mime, 0.82);

  // 若瀏覽器不支援 WebP 編碼，退回 JPEG
  if (!blob || blob.type !== "image/webp") {
    mime = "image/jpeg";
    blob = await canvasToBlob(canvas, mime, 0.84);
  }

  // 若壓縮後仍偏大則逐步降品質，確保體積輕巧
  for (const q of [0.72, 0.6, 0.48]) {
    if (blob && blob.size <= maxBytes) break;
    blob = await canvasToBlob(canvas, mime, q);
  }

  if (!blob || blob.size <= 0) {
    throw new Error("圖片壓縮失敗，請改選其他圖片");
  }
  return blob;
}

function formatKB(bytes) {
  return `${Math.max(1, Math.round(bytes / 1024))} KB`;
}

async function handleAvatarChange(event) {
  const file = event.target?.files?.[0];
  if (event.target) event.target.value = "";
  if (!file) return;

  if (!file.type.startsWith("image/")) {
    errorMsg.value = "請選擇圖片檔案（JPG、PNG、WebP 等）";
    return;
  }

  errorMsg.value = "";
  successMsg.value = "";
  avatarHint.value = "";
  avatarUploading.value = true;

  try {
    const compressed = await compressAvatarFile(file);
    const res = await fetch("/api/profile/avatar", {
      method: "POST",
      headers: { "Content-Type": compressed.type },
      credentials: "same-origin",
      body: compressed
    });
    const data = await res.json();
    if (!res.ok || !data.ok) {
      throw new Error(data.error || "大頭照上傳失敗");
    }
    avatarUrl.value = data.avatar_url || "";
    if (data.user) {
      updateUser(data.user);
    }
    avatarHint.value = `已自動裁切並壓縮為 256×256（${formatKB(compressed.size)}），原檔 ${formatKB(file.size)}`;
    successMsg.value = "大頭照已更新。";
  } catch (err) {
    errorMsg.value = err.message || "大頭照上傳失敗";
  } finally {
    avatarUploading.value = false;
  }
}

async function removeAvatar() {
  if (!avatarUrl.value) return;
  if (!confirm("確定要移除目前的個人大頭照嗎？")) return;

  errorMsg.value = "";
  successMsg.value = "";
  avatarUploading.value = true;
  try {
    const res = await fetch("/api/profile/avatar", {
      method: "DELETE",
      credentials: "same-origin"
    });
    const data = await res.json();
    if (!res.ok || !data.ok) {
      throw new Error(data.error || "移除失敗");
    }
    avatarUrl.value = "";
    avatarHint.value = "";
    if (data.user) {
      updateUser(data.user);
    }
    successMsg.value = "已移除個人大頭照。";
  } catch (err) {
    errorMsg.value = err.message || "移除失敗";
  } finally {
    avatarUploading.value = false;
  }
}

onMounted(loadProfile);
</script>

<template>
  <div class="profile-page">
    <div class="profile-header">
      <div>
        <h1 class="page-title">編輯個人資訊</h1>
        <p class="page-sub">
          管理您的顯示名稱、大頭照，以及登山活動通報、入山入園與保險常用資料（除暱稱外皆為選填）。
        </p>
      </div>
    </div>

    <div v-if="errorMsg" class="alert alert-error">{{ errorMsg }}</div>
    <div v-if="successMsg" class="alert alert-success">{{ successMsg }}</div>

    <div v-if="loading" class="loading-card">載入個人資料中...</div>

    <div v-else class="profile-stack">
      <!-- 大頭照區塊 -->
      <section class="card avatar-card">
        <div class="avatar-preview-wrap">
          <img
            v-if="avatarUrl"
            :src="avatarUrl"
            alt="個人大頭照"
            class="avatar-img"
          />
          <div v-else class="avatar-fallback">{{ avatarInitial }}</div>
        </div>

        <div class="avatar-info">
          <div class="avatar-title-row">
            <h2 class="section-title">個人大頭照</h2>
            <span class="optional-tag">選填</span>
          </div>
          <p class="avatar-desc">
            系統會自動將圖片置中裁切並壓縮為 256×256 輕量圖檔後上傳，不佔用多餘空間。
          </p>
          <p v-if="avatarHint" class="avatar-hint">{{ avatarHint }}</p>
          <div class="avatar-actions">
            <input
              ref="avatarInputRef"
              type="file"
              accept="image/*"
              class="sr-file-input"
              @change="handleAvatarChange"
            />
            <button
              type="button"
              class="btn btn-primary"
              :disabled="avatarUploading"
              @click="triggerAvatarPicker"
            >
              {{ avatarUploading ? "壓縮上傳中..." : avatarUrl ? "更換大頭照" : "上傳大頭照" }}
            </button>
            <button
              v-if="avatarUrl"
              type="button"
              class="btn btn-outline-danger"
              :disabled="avatarUploading"
              @click="removeAvatar"
            >
              移除頭貼
            </button>
          </div>
        </div>
      </section>

      <!-- 基本資料與聯絡方式 -->
      <form class="profile-form" @submit.prevent="saveProfile">
        <section class="card">
          <div class="section-head">
            <div>
              <h2 class="section-title">帳號與基本聯絡資料</h2>
              <p class="section-desc">
                暱稱會顯示在網站與您上傳的路線紀錄；修改暱稱或個人資料時，管理者後台將留存異動紀錄以利辨識。
              </p>
            </div>
          </div>

          <div class="form-grid">
            <div class="field">
              <label class="field-label" for="pf-username">登入帳號</label>
              <input
                id="pf-username"
                :value="username"
                type="text"
                class="field-input field-readonly"
                disabled
              />
            </div>

            <div class="field">
              <label class="field-label" for="pf-display-name">
                暱稱 <span class="req-mark">*</span>
              </label>
              <input
                id="pf-display-name"
                v-model="form.display_name"
                type="text"
                maxlength="30"
                required
                class="field-input"
                placeholder="請輸入顯示暱稱（1～30 字）"
              />
            </div>

            <div class="field">
              <label class="field-label" for="pf-real-name">
                真實姓名 <span class="opt-text">選填</span>
              </label>
              <input
                id="pf-real-name"
                v-model="form.real_name"
                type="text"
                maxlength="60"
                class="field-input"
                placeholder="入園證／登山險投保用"
              />
            </div>

            <div class="field">
              <label class="field-label" for="pf-gender">
                性別 <span class="opt-text">選填</span>
              </label>
              <select id="pf-gender" v-model="form.gender" class="field-input">
                <option value="">不填寫</option>
                <option value="男">男</option>
                <option value="女">女</option>
                <option value="其他">其他</option>
              </select>
            </div>

            <div class="field">
              <label class="field-label" for="pf-birth">
                出生年月日 <span class="opt-text">選填</span>
              </label>
              <input
                id="pf-birth"
                v-model="form.birth_date"
                type="date"
                class="field-input"
              />
            </div>

            <div class="field">
              <label class="field-label" for="pf-phone">
                手機號碼 <span class="opt-text">選填</span>
              </label>
              <input
                id="pf-phone"
                v-model="form.phone"
                type="tel"
                maxlength="30"
                class="field-input"
                placeholder="09xx-xxx-xxx"
              />
            </div>

            <div class="field">
              <label class="field-label" for="pf-nationality">
                國籍 <span class="opt-text">選填</span>
              </label>
              <input
                id="pf-nationality"
                v-model="form.nationality"
                type="text"
                list="nationality-options"
                maxlength="40"
                class="field-input"
                placeholder="例如：台灣（中華民國）、日本、美國"
              />
              <datalist id="nationality-options">
                <option value="台灣（中華民國）" />
                <option value="香港" />
                <option value="澳門" />
                <option value="日本" />
                <option value="韓國" />
                <option value="新加坡" />
                <option value="馬來西亞" />
                <option value="美國" />
                <option value="加拿大" />
              </datalist>
            </div>

            <div class="field">
              <label class="field-label" for="pf-id-number">
                身分證字號／護照號碼 <span class="opt-text">選填</span>
              </label>
              <input
                id="pf-id-number"
                v-model="form.id_number"
                type="text"
                maxlength="40"
                class="field-input"
                placeholder="入山入園申請／投保使用"
              />
            </div>

            <div class="field field-full">
              <label class="field-label" for="pf-email">
                Email <span class="opt-text">選填</span>
              </label>
              <input
                id="pf-email"
                v-model="form.email"
                type="email"
                maxlength="120"
                class="field-input"
                placeholder="example@mail.com"
              />
            </div>

            <div class="field field-full">
              <label class="field-label" for="pf-address">
                聯絡地址 <span class="opt-text">選填</span>
              </label>
              <input
                id="pf-address"
                v-model="form.address"
                type="text"
                maxlength="200"
                class="field-input"
                placeholder="通訊地址或戶籍地址"
              />
            </div>
          </div>
        </section>

        <!-- 緊急聯絡人與安全通報資料 -->
        <section class="card">
          <div class="section-head">
            <div>
              <h2 class="section-title">緊急聯絡人與登山安全資訊</h2>
              <p class="section-desc">
                供團隊開團、入園申請、登山險投保或緊急山難通報時快速核對使用，所有欄位均可自由選填。
              </p>
            </div>
          </div>

          <div class="form-grid">
            <div class="field">
              <label class="field-label" for="pf-ec-name">
                緊急聯絡人姓名 <span class="opt-text">選填</span>
              </label>
              <input
                id="pf-ec-name"
                v-model="form.emergency_contact_name"
                type="text"
                maxlength="60"
                class="field-input"
                placeholder="緊急聯絡人姓名"
              />
            </div>

            <div class="field">
              <label class="field-label" for="pf-ec-rel">
                與本人關係 <span class="opt-text">選填</span>
              </label>
              <input
                id="pf-ec-rel"
                v-model="form.emergency_contact_relation"
                type="text"
                maxlength="40"
                class="field-input"
                placeholder="例如：父親、母親、配偶、朋友"
              />
            </div>

            <div class="field">
              <label class="field-label" for="pf-ec-phone">
                緊急聯絡人電話 <span class="opt-text">選填</span>
              </label>
              <input
                id="pf-ec-phone"
                v-model="form.emergency_contact_phone"
                type="tel"
                maxlength="30"
                class="field-input"
                placeholder="市話或手機號碼"
              />
            </div>

            <div class="field">
              <label class="field-label" for="pf-blood">
                血型 <span class="opt-text">選填</span>
              </label>
              <select id="pf-blood" v-model="form.blood_type" class="field-input">
                <option value="">不填寫</option>
                <option value="A">A 型</option>
                <option value="B">B 型</option>
                <option value="O">O 型</option>
                <option value="AB">AB 型</option>
                <option value="不清楚">不清楚</option>
              </select>
            </div>

            <div class="field field-full">
              <label class="field-label" for="pf-medical">
                醫療／過敏／特殊病史備註 <span class="opt-text">選填</span>
              </label>
              <textarea
                id="pf-medical"
                v-model="form.medical_note"
                rows="3"
                maxlength="500"
                class="field-input field-textarea"
                placeholder="例如：藥物過敏（如止痛藥、抗生素）、氣喘、高血壓、個人常備藥品等"
              ></textarea>
            </div>

            <div class="field field-full">
              <label class="field-label" for="pf-safety">
                保險／衛星通訊／留守備註 <span class="opt-text">選填</span>
              </label>
              <textarea
                id="pf-safety"
                v-model="form.safety_note"
                rows="3"
                maxlength="500"
                class="field-input field-textarea"
                placeholder="例如：Garmin inReach 帳號或號碼、慣用登山險公司、常用留守人聯絡方式等"
              ></textarea>
            </div>
          </div>
        </section>

        <div class="save-bar">
          <div class="save-meta">
            <span v-if="hasUnsavedChanges" class="unsaved-dot">尚未儲存修改</span>
            <span v-else-if="updatedAt" class="updated-time">
              最後更新：{{ updatedAt }}
            </span>
            <span v-else class="updated-time">
              所有聯絡與安全資料僅供本人與管理者查閱，不會對外公開。
            </span>
          </div>
          <div class="save-actions">
            <button
              v-if="hasUnsavedChanges"
              type="button"
              class="btn btn-outline"
              :disabled="saving"
              @click="resetUnsaved"
            >
              還原
            </button>
            <button
              type="submit"
              class="btn btn-primary"
              :disabled="saving"
            >
              {{ saving ? "儲存中..." : "儲存個人資訊" }}
            </button>
          </div>
        </div>
      </form>
    </div>
  </div>
</template>

<style scoped>
.profile-page {
  max-width: 920px;
  margin: 0 auto;
  padding: 24px 20px 48px;
}

.profile-header {
  margin-bottom: 18px;
}

.page-title {
  margin: 0;
  font-size: 1.4rem;
  font-weight: 800;
  color: #0f172a;
}

.page-sub {
  margin: 6px 0 0;
  font-size: 0.88rem;
  color: #64748b;
  line-height: 1.5;
}

.alert {
  padding: 11px 14px;
  border-radius: 10px;
  font-size: 0.88rem;
  font-weight: 600;
  margin-bottom: 14px;
}

.alert-error {
  background-color: #fef2f2;
  border: 1px solid #fecaca;
  color: #b91c1c;
}

.alert-success {
  background-color: #f0fdf4;
  border: 1px solid #bbf7d0;
  color: #15803d;
}

.loading-card {
  background-color: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 14px;
  padding: 40px 20px;
  text-align: center;
  color: #64748b;
  font-size: 0.92rem;
}

.profile-stack {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.profile-form {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.card {
  background-color: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 14px;
  padding: 20px 22px;
  box-shadow: 0 2px 8px rgba(15, 23, 42, 0.03);
}

.avatar-card {
  display: flex;
  align-items: center;
  gap: 20px;
}

.avatar-preview-wrap {
  flex-shrink: 0;
}

.avatar-img,
.avatar-fallback {
  width: 88px;
  height: 88px;
  border-radius: 999px;
  border: 2px solid #e2e8f0;
}

.avatar-img {
  object-fit: cover;
  display: block;
  background-color: #f1f5f9;
}

.avatar-fallback {
  background: linear-gradient(135deg, #0284c7, #0369a1);
  color: #ffffff;
  font-size: 2rem;
  font-weight: 800;
  display: flex;
  align-items: center;
  justify-content: center;
}

.avatar-info {
  min-width: 0;
  flex: 1;
}

.avatar-title-row {
  display: flex;
  align-items: center;
  gap: 8px;
}

.optional-tag {
  font-size: 0.72rem;
  font-weight: 600;
  color: #64748b;
  background-color: #f1f5f9;
  padding: 2px 7px;
  border-radius: 999px;
}

.avatar-desc {
  margin: 5px 0 0;
  font-size: 0.84rem;
  color: #64748b;
  line-height: 1.5;
}

.avatar-hint {
  margin: 6px 0 0;
  font-size: 0.8rem;
  color: #0369a1;
  font-weight: 600;
}

.avatar-actions {
  margin-top: 12px;
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.sr-file-input {
  display: none;
}

.section-head {
  margin-bottom: 16px;
}

.section-title {
  margin: 0;
  font-size: 1.02rem;
  font-weight: 800;
  color: #0f172a;
}

.section-desc {
  margin: 4px 0 0;
  font-size: 0.83rem;
  color: #64748b;
  line-height: 1.5;
}

.form-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px 16px;
}

.field {
  display: flex;
  flex-direction: column;
  gap: 6px;
  min-width: 0;
}

.field-full {
  grid-column: 1 / -1;
}

.field-label {
  font-size: 0.84rem;
  font-weight: 700;
  color: #334155;
  display: flex;
  align-items: center;
  gap: 5px;
}

.req-mark {
  color: #dc2626;
}

.opt-text {
  font-size: 0.74rem;
  font-weight: 500;
  color: #94a3b8;
}

.field-input {
  width: 100%;
  box-sizing: border-box;
  padding: 9px 12px;
  border-radius: 8px;
  border: 1px solid #cbd5e1;
  background-color: #ffffff;
  color: #0f172a;
  font-size: 0.9rem;
  font-family: inherit;
  transition: border-color 0.15s, box-shadow 0.15s;
}

.field-input:focus {
  outline: none;
  border-color: #0284c7;
  box-shadow: 0 0 0 3px rgba(2, 132, 199, 0.12);
}

.field-readonly {
  background-color: #f8fafc;
  color: #64748b;
  cursor: not-allowed;
}

.field-textarea {
  resize: vertical;
  min-height: 76px;
  line-height: 1.5;
}

.save-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  background-color: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 14px;
  padding: 14px 18px;
}

.save-meta {
  font-size: 0.82rem;
  color: #64748b;
  min-width: 0;
}

.unsaved-dot {
  color: #b45309;
  font-weight: 700;
}

.save-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}

.btn {
  padding: 8px 16px;
  border-radius: 8px;
  font-size: 0.86rem;
  font-weight: 700;
  cursor: pointer;
  white-space: nowrap;
  border: 1px solid transparent;
  transition: background-color 0.15s, border-color 0.15s;
}

.btn:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.btn-primary {
  background-color: #0284c7;
  color: #ffffff;
}

.btn-primary:hover:not(:disabled) {
  background-color: #0369a1;
}

.btn-outline {
  background-color: #ffffff;
  color: #334155;
  border-color: #cbd5e1;
}

.btn-outline:hover:not(:disabled) {
  background-color: #f1f5f9;
}

.btn-outline-danger {
  background-color: #ffffff;
  color: #be123c;
  border-color: #fecdd3;
}

.btn-outline-danger:hover:not(:disabled) {
  background-color: #fff1f2;
}

@media (max-width: 640px) {
  .profile-page {
    padding: 16px 12px 36px;
  }

  .card {
    padding: 16px 14px;
  }

  .avatar-card {
    flex-direction: column;
    align-items: flex-start;
    gap: 14px;
  }

  .form-grid {
    grid-template-columns: minmax(0, 1fr);
  }

  .save-bar {
    flex-direction: column;
    align-items: stretch;
  }

  .save-actions {
    justify-content: flex-end;
  }
}
</style>
