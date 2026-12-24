<script setup>
import { ref, computed, onMounted, onBeforeUnmount } from 'vue'
import RouteMap from '../components/RouteMap.vue'
import ElevationChart from '../components/ElevationChart.vue'
import FeatureHelpModal from '../components/FeatureHelpModal.vue'
import {
  parseGpxContent,
  wgs84ToTwd97,
  buildExportGpx,
  recalculateGpxTrack,
  realignItemsToPoints,
  trimTrackBetweenIndices,
  getTrackStartTimestampMs,
  mergeGpxTracks,
} from '../utils/gpxParser.js'
import { sampleTaiwanElevation } from '../utils/catchmentTiles.js'
import { exportZipPackage, parseZipPackage } from '../utils/zipHandler.js'
import {
  isSupportedImageFile,
  convertImageFileToDataUrl,
  processBatchPhotos,
} from '../utils/photoExifHandler.js'
import { compressImageToBlob, imageUrlToDataUrl } from '../utils/cloudImageCompressor.js'
import { useAuth } from '../composables/useAuth'

const { isGuest } = useAuth()

const gpxData = ref(null)
const routeMapRef = ref(null)
const errorMessage = ref('')
const isDragging = ref(false)
const isProcessing = ref(false)
const batchProgressText = ref('')
const modalPhotoProgressText = ref('')
const deletingCloudId = ref('')
const isSavingBasicInfo = ref(false)
const isSavingQuickEdit = ref(false)
const isBusy = computed(
  () =>
    isProcessing.value ||
    isSavingCloud.value ||
    isSavingBasicInfo.value ||
    isSavingQuickEdit.value ||
    Boolean(deletingCloudId.value),
)

// 手機批次選取照片前的提醒彈窗（可勾選「之後不再顯示」，全站共用設定）
const PHOTO_TIP_DISMISSED_KEY = 'cc_photo_pick_tip_dismissed_v1'
const showPhotoTipModal = ref(false)
const dontShowPhotoTipAgain = ref(false)
const batchPhotoInputRef = ref(null)

function isPhotoTipDismissed() {
  try {
    return localStorage.getItem(PHOTO_TIP_DISMISSED_KEY) === '1'
  } catch {
    return false
  }
}

function handleOpenBatchPhotoPicker() {
  if (isProcessing.value) return
  if (isPhotoTipDismissed()) {
    batchPhotoInputRef.value?.click()
    return
  }
  dontShowPhotoTipAgain.value = false
  showPhotoTipModal.value = true
}

function confirmPhotoPickTip() {
  if (dontShowPhotoTipAgain.value) {
    try {
      localStorage.setItem(PHOTO_TIP_DISMISSED_KEY, '1')
    } catch {
      // 忽略瀏覽器無痕或空間限制
    }
  }
  showPhotoTipModal.value = false
}

function handleWorkbenchKeydown(event) {
  if (event.key !== 'Escape') return
  if (showPhotoTipModal.value) {
    showPhotoTipModal.value = false
  } else if (lightboxImages.value.length > 0) {
    closeLightbox()
  } else if (quickEditRecord.value && !isSavingQuickEdit.value) {
    closeQuickEditCloudModal()
  } else if (isSaveModalOpen.value && !isSavingCloud.value) {
    isSaveModalOpen.value = false
  } else if (viewingTarget.value) {
    closeAnnotationDetail()
  } else if (isModalOpen.value) {
    isModalOpen.value = false
  } else if (isHistoryOpen.value) {
    isHistoryOpen.value = false
  } else if (isEditingBasicInfo.value && !isSavingBasicInfo.value) {
    cancelEditingBasicInfo()
  }
}

// 多軌跡疊加比對與多日合併狀態（單檔時為空，不影響單軌介面）
const TRACK_PALETTE = [
  '#dc2626',
  '#0284c7',
  '#059669',
  '#7c3aed',
  '#d97706',
  '#db2777',
  '#0d9488',
  '#4f46e5',
  '#ea580c',
]
const overlayTracks = ref([])
const mainTrackVisible = ref(true)
const mainTrackColor = ref(TRACK_PALETTE[0])
const activeTrackPosition = ref(0)
let overlaySeq = 1

function pickNextOverlayColor() {
  const used = new Set([mainTrackColor.value, ...overlayTracks.value.map((t) => t.color)])
  const free = TRACK_PALETTE.find((c) => !used.has(c))
  return free || TRACK_PALETTE[(overlayTracks.value.length + overlaySeq) % TRACK_PALETTE.length]
}

const mainTrackStartMs = computed(() =>
  gpxData.value ? getTrackStartTimestampMs(gpxData.value.points) : null,
)

const unifiedTracks = computed(() => {
  if (!gpxData.value) return []
  const activeEntry = {
    key: 'active-track',
    isActive: true,
    overlayIdx: -1,
    name: gpxData.value.name || '未命名軌跡',
    stats: gpxData.value.stats,
    startMs: mainTrackStartMs.value,
    color: mainTrackColor.value,
    visible: mainTrackVisible.value,
    sourceLabel: currentCloudRecord.value ? '雲端' : '本機',
  }
  const others = overlayTracks.value.map((tr, idx) => ({
    key: tr.id,
    isActive: false,
    overlayIdx: idx,
    name: tr.name,
    stats: tr.stats,
    startMs: tr.startMs,
    color: tr.color,
    visible: tr.visible,
    sourceLabel: tr.sourceLabel || '本機',
  }))
  const insertAt = Math.max(0, Math.min(activeTrackPosition.value, others.length))
  others.splice(insertAt, 0, activeEntry)
  return others.map((item, listIndex) => ({ ...item, listIndex }))
})

const checkedTrackCount = computed(() => unifiedTracks.value.filter((t) => t.visible).length)

const allTracksVisible = computed(
  () => unifiedTracks.value.length > 0 && checkedTrackCount.value === unifiedTracks.value.length,
)

function toggleAllTracksVisibility() {
  const nextVisible = !allTracksVisible.value
  mainTrackVisible.value = nextVisible
  overlayTracks.value.forEach((tr) => {
    tr.visible = nextVisible
  })
}

function focusUnifiedTrack(item) {
  if (!item) return
  if (!item.visible) {
    toggleTrackVisibility(item)
  }
  const pts = item.isActive ? gpxData.value?.points : overlayTracks.value[item.overlayIdx]?.points
  if (pts?.length) {
    routeMapRef.value?.focusTrackPoints(pts)
  }
}

const visibleChartTracks = computed(() => {
  if (!gpxData.value) return []
  const formatStats = (st) =>
    st ? `${st.totalDistanceKm} km · +${st.totalAscent}m / -${st.totalDescent}m` : ''

  if (overlayTracks.value.length === 0) {
    return [
      {
        key: 'single-track',
        isActive: true,
        listIndex: 0,
        name: gpxData.value.name || '未命名路線',
        color: '#0284c7',
        statsText: formatStats(gpxData.value.stats),
        points: gpxData.value.points || [],
        waypoints: gpxData.value.waypoints || [],
        annotations: annotations.value || [],
      },
    ]
  }

  return unifiedTracks.value
    .filter((item) => item.visible)
    .map((item) => {
      const src = item.isActive
        ? {
            points: gpxData.value?.points || [],
            waypoints: gpxData.value?.waypoints || [],
            annotations: annotations.value || [],
          }
        : overlayTracks.value[item.overlayIdx] || {
            points: [],
            waypoints: [],
            annotations: [],
          }
      return {
        ...item,
        statsText: formatStats(item.stats),
        points: src.points || [],
        waypoints: src.waypoints || [],
        annotations: src.annotations || [],
      }
    })
})

function formatStartMs(ms) {
  if (!ms || !Number.isFinite(ms)) return ''
  const d = new Date(ms)
  const pad = (n) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}

// 底部自動消失通知（Toast）
const toastMessage = ref('')
let toastTimer = null

function showToast(message, duration = 3500) {
  toastMessage.value = message
  if (toastTimer) {
    clearTimeout(toastTimer)
  }
  toastTimer = setTimeout(() => {
    toastMessage.value = ''
    toastTimer = null
  }, duration)
}

function clearToast() {
  if (toastTimer) {
    clearTimeout(toastTimer)
    toastTimer = null
  }
  toastMessage.value = ''
}

// 雲端共享歷史紀錄狀態
const cloudRecords = ref([])
const isCloudLoading = ref(false)
const downloadingCloudId = ref('')
const isHistoryOpen = ref(false)
const historySearch = ref('')
const historyFilter = ref('all') // "all" | "mine"
const currentCloudRecord = ref(null)

// 儲存到雲端彈窗狀態
const isSaveModalOpen = ref(false)
const saveTitle = ref('')
const saveDescription = ref('')
const saveMode = ref('create') // "create" | "update"
const isSavingCloud = ref(false)
const saveProgressText = ref('')

// 工作台路線基本資訊（名稱／備註）內嵌編輯狀態
const isEditingBasicInfo = ref(false)
const basicInfoDraftName = ref('')
const basicInfoDraftDescription = ref('')

// 雲端清單快速編輯基本資訊彈窗狀態
const quickEditRecord = ref(null)
const quickEditTitle = ref('')
const quickEditDescription = ref('')

// 路徑點位圖文標註清單
const annotations = ref([])
const focusedPointIndex = ref(null)

// 新增標註彈窗狀態（支援名稱與多張照片）
const isModalOpen = ref(false)
const selectedPoint = ref(null)
const noteName = ref('')
const noteText = ref('')
const noteImages = ref([])
const isPhotoDragging = ref(false)

// 檢視／編輯／刪除既有航點或自訂標註的視窗狀態
const viewingTarget = ref(null) // { type: "waypoint" | "annotation", item }
const isConfirmingDelete = ref(false)
const isEditing = ref(false)
const editName = ref('')
const editText = ref('')
const editEle = ref('')
const editTakenAt = ref('')
const editImages = ref([])
const isEditPhotoDragging = ref(false)

// 全螢幕照片燈箱預覽狀態
const lightboxImages = ref([])
const lightboxIndex = ref(0)

const selectedTwd97 = computed(() => {
  if (!selectedPoint.value) return null
  return wgs84ToTwd97(selectedPoint.value.lat, selectedPoint.value.lon)
})

const viewingItem = computed(() => viewingTarget.value?.item || null)

const viewingTwd97 = computed(() => {
  const item = viewingItem.value
  if (!item) return null
  return item.twd97 || wgs84ToTwd97(item.lat, item.lon)
})

const filteredCloudRecords = computed(() => {
  const kw = historySearch.value.trim().toLowerCase()
  return cloudRecords.value.filter((rec) => {
    if (historyFilter.value === 'mine' && !rec.is_mine) return false
    if (!kw) return true
    return (
      (rec.title || '').toLowerCase().includes(kw) ||
      (rec.description || '').toLowerCase().includes(kw) ||
      (rec.author_name || '').toLowerCase().includes(kw)
    )
  })
})

const totalPhotoCount = computed(() => {
  const wpCount = (gpxData.value?.waypoints || []).reduce(
    (sum, w) => sum + (Array.isArray(w.images) ? w.images.length : 0),
    0,
  )
  const anCount = annotations.value.reduce(
    (sum, a) => sum + (Array.isArray(a.images) ? a.images.length : 0),
    0,
  )
  return wpCount + anCount
})

const editTool = ref('trim') // "trim" | "extend-end" | "extend-start"
const isEditingTrack = ref(false)
const trackHistory = ref([])
const trimIndices = ref([])

async function parseJsonSafe(res) {
  const text = await res.text()
  if (!text) {
    throw new Error(`伺服器無回應（HTTP ${res.status}）`)
  }
  try {
    return JSON.parse(text)
  } catch {
    throw new Error(`伺服器回傳格式錯誤（HTTP ${res.status}）`)
  }
}

async function fetchCloudRecords() {
  isCloudLoading.value = true
  try {
    const res = await fetch('/api/gpx/records', { credentials: 'same-origin' })
    const data = await parseJsonSafe(res)
    if (!res.ok || !data.ok) {
      throw new Error(data.error || '無法載入歷史紀錄')
    }
    cloudRecords.value = data.records || []
  } catch (err) {
    errorMessage.value = err.message || '載入歷史紀錄失敗'
  } finally {
    isCloudLoading.value = false
  }
}

function openHistoryDrawer() {
  isHistoryOpen.value = true
  fetchCloudRecords()
}

async function loadCloudRecord(recordId) {
  errorMessage.value = ''
  clearToast()
  isProcessing.value = true
  batchProgressText.value = '正在從雲端載入軌跡與標註...'

  try {
    const res = await fetch(`/api/gpx/records/${encodeURIComponent(recordId)}`, {
      credentials: 'same-origin',
    })
    const data = await parseJsonSafe(res)
    if (!res.ok || !data.ok || !data.record) {
      throw new Error(data.error || '載入雲端紀錄失敗')
    }

    const rec = data.record
    const parsed = parseGpxContent(rec.gpx_xml, rec.title)
    parsed.name = rec.title || parsed.name
    parsed.description = rec.description || ''
    if (Array.isArray(rec.waypoints)) {
      parsed.waypoints = realignItemsToPoints(rec.waypoints, parsed.points)
    }

    gpxData.value = parsed
    annotations.value = Array.isArray(rec.annotations)
      ? realignItemsToPoints(rec.annotations, parsed.points)
      : []
    overlayTracks.value = []
    mainTrackVisible.value = true
    mainTrackColor.value = TRACK_PALETTE[0]
    activeTrackPosition.value = 0
    currentCloudRecord.value = {
      id: rec.id,
      user_id: rec.user_id,
      title: rec.title,
      description: rec.description || '',
      author_name: rec.author_name,
      can_edit: Boolean(rec.can_edit),
      is_mine: Boolean(rec.is_mine),
      updated_at: rec.updated_at || rec.created_at || '',
    }

    isEditingBasicInfo.value = false
    isEditingTrack.value = false
    editTool.value = 'trim'
    trackHistory.value = []
    trimIndices.value = []
    focusedPointIndex.value = null
    closeAnnotationDetail()
    isHistoryOpen.value = false

    showToast(
      `已載入雲端紀錄「${rec.title}」（上傳者：${rec.author_name}，共 ${rec.photo_count} 張照片）`,
    )
  } catch (err) {
    errorMessage.value = err.message || '載入雲端紀錄失敗'
  } finally {
    isProcessing.value = false
    batchProgressText.value = ''
  }
}

function syncUpdatedCloudBasicInfo(updatedRec) {
  if (!updatedRec?.id) return
  const idx = cloudRecords.value.findIndex((r) => r.id === updatedRec.id)
  if (idx !== -1) {
    cloudRecords.value.splice(idx, 1, {
      ...cloudRecords.value[idx],
      title: updatedRec.title,
      description: updatedRec.description || '',
      updated_at: updatedRec.updated_at || cloudRecords.value[idx].updated_at,
    })
  }
  if (currentCloudRecord.value?.id === updatedRec.id) {
    currentCloudRecord.value = {
      ...currentCloudRecord.value,
      title: updatedRec.title,
      description: updatedRec.description || '',
      updated_at: updatedRec.updated_at || currentCloudRecord.value.updated_at,
    }
    if (gpxData.value) {
      gpxData.value.name = updatedRec.title
      gpxData.value.description = updatedRec.description || ''
    }
  }
}

function startEditingBasicInfo() {
  if (!gpxData.value || isBusy.value) return
  basicInfoDraftName.value = gpxData.value.name || ''
  basicInfoDraftDescription.value =
    typeof gpxData.value.description === 'string'
      ? gpxData.value.description
      : currentCloudRecord.value?.description || ''
  isEditingBasicInfo.value = true
}

function cancelEditingBasicInfo() {
  if (isSavingBasicInfo.value) return
  isEditingBasicInfo.value = false
}

function applyBasicInfoLocal() {
  if (!gpxData.value) return
  const trimmedName = basicInfoDraftName.value.trim()
  if (!trimmedName) {
    alert('請輸入路線名稱')
    return
  }
  gpxData.value.name = trimmedName
  gpxData.value.description = basicInfoDraftDescription.value.trim().slice(0, 1000)
  isEditingBasicInfo.value = false
  showToast('已更新路線基本資訊（匯出或儲存至雲端時將一併套用）')
}

async function saveBasicInfoToCloud() {
  if (!gpxData.value || !currentCloudRecord.value?.can_edit || isGuest.value) return
  const trimmedName = basicInfoDraftName.value.trim()
  if (!trimmedName) {
    alert('請輸入路線名稱')
    return
  }
  const trimmedDescription = basicInfoDraftDescription.value.trim().slice(0, 1000)

  errorMessage.value = ''
  clearToast()
  isSavingBasicInfo.value = true
  try {
    const res = await fetch(
      `/api/gpx/records/${encodeURIComponent(currentCloudRecord.value.id)}`,
      {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'same-origin',
        body: JSON.stringify({
          title: trimmedName,
          description: trimmedDescription,
        }),
      },
    )
    const data = await parseJsonSafe(res)
    if (!res.ok || !data.ok || !data.record) {
      throw new Error(data.error || '更新雲端基本資訊失敗')
    }
    syncUpdatedCloudBasicInfo(data.record)
    isEditingBasicInfo.value = false
    showToast(`已更新雲端路線基本資訊「${data.record.title}」`)
  } catch (err) {
    errorMessage.value = err.message || '更新雲端基本資訊失敗'
  } finally {
    isSavingBasicInfo.value = false
  }
}

function openQuickEditCloudModal(rec) {
  if (!rec?.id || !rec.can_edit || isGuest.value || isBusy.value) return
  quickEditRecord.value = rec
  quickEditTitle.value = rec.title || ''
  quickEditDescription.value = rec.description || ''
}

function closeQuickEditCloudModal() {
  if (isSavingQuickEdit.value) return
  quickEditRecord.value = null
}

async function submitQuickEditCloud() {
  const target = quickEditRecord.value
  if (!target?.id || isGuest.value) return
  const trimmedTitle = quickEditTitle.value.trim()
  if (!trimmedTitle) {
    alert('請輸入路線名稱')
    return
  }
  const trimmedDescription = quickEditDescription.value.trim().slice(0, 1000)

  errorMessage.value = ''
  clearToast()
  isSavingQuickEdit.value = true
  try {
    const res = await fetch(`/api/gpx/records/${encodeURIComponent(target.id)}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      credentials: 'same-origin',
      body: JSON.stringify({
        title: trimmedTitle,
        description: trimmedDescription,
      }),
    })
    const data = await parseJsonSafe(res)
    if (!res.ok || !data.ok || !data.record) {
      throw new Error(data.error || '更新雲端基本資訊失敗')
    }
    syncUpdatedCloudBasicInfo(data.record)
    quickEditRecord.value = null
    showToast(`已更新雲端路線「${data.record.title}」的基本資訊`)
  } catch (err) {
    errorMessage.value = err.message || '更新雲端基本資訊失敗'
  } finally {
    isSavingQuickEdit.value = false
  }
}

async function downloadCloudRecordGpx(rec) {
  if (!rec?.id || downloadingCloudId.value) return
  downloadingCloudId.value = rec.id
  errorMessage.value = ''
  try {
    const res = await fetch(`/api/gpx/records/${encodeURIComponent(rec.id)}`, {
      credentials: 'same-origin',
    })
    const data = await res.json()
    if (!res.ok || !data.ok || !data.record?.gpx_xml) {
      throw new Error(data.error || '下載 GPX 失敗')
    }
    const blob = new Blob([data.record.gpx_xml], {
      type: 'application/gpx+xml;charset=utf-8',
    })
    const safeName = (data.record.title || rec.title || 'route').replace(/[\\/:*?"<>|]/g, '_')
    const filename = safeName.toLowerCase().endsWith('.gpx') ? safeName : `${safeName}.gpx`
    triggerDownload(blob, filename)
  } catch (err) {
    errorMessage.value = err.message || '下載 GPX 失敗'
  } finally {
    downloadingCloudId.value = ''
  }
}

async function deleteCloudRecord(rec) {
  if (!rec?.id || isBusy.value) return
  if (
    !confirm(
      `確定要永久刪除「${rec.title}」嗎？\n（此動作會同時刪除雲端的 GPX 與 ${rec.photo_count} 張照片，無法復原）`,
    )
  ) {
    return
  }

  errorMessage.value = ''
  clearToast()
  deletingCloudId.value = rec.id
  batchProgressText.value = `正在刪除雲端紀錄「${rec.title}」...`

  try {
    const res = await fetch(`/api/gpx/records/${encodeURIComponent(rec.id)}`, {
      method: 'DELETE',
      credentials: 'same-origin',
    })
    const data = await parseJsonSafe(res)
    if (!res.ok || !data.ok) {
      throw new Error(data.error || '刪除失敗')
    }
    if (currentCloudRecord.value?.id === rec.id) {
      currentCloudRecord.value = null
    }
    await fetchCloudRecords()
    showToast(`已刪除雲端紀錄「${rec.title}」`)
  } catch (err) {
    errorMessage.value = err.message || '刪除失敗'
  } finally {
    deletingCloudId.value = ''
    batchProgressText.value = ''
  }
}

function openSaveCloudModal() {
  if (!gpxData.value) return
  saveTitle.value = (gpxData.value.name || '').trim() || currentCloudRecord.value?.title || ''
  saveDescription.value =
    typeof gpxData.value.description === 'string'
      ? gpxData.value.description
      : currentCloudRecord.value?.description || ''
  saveMode.value = currentCloudRecord.value?.can_edit ? 'update' : 'create'
  saveProgressText.value = ''
  isSaveModalOpen.value = true
}

async function uploadSingleBlobToR2(blob) {
  const res = await fetch('/api/gpx/upload-image', {
    method: 'POST',
    headers: { 'Content-Type': blob.type || 'image/webp' },
    credentials: 'same-origin',
    body: blob,
  })
  const data = await parseJsonSafe(res)
  if (!res.ok || !data.ok) {
    throw new Error(data.error || '上傳圖片失敗')
  }
  return { key: data.key, url: data.url }
}

async function submitCloudSave() {
  if (!gpxData.value) return
  const trimmedTitle = saveTitle.value.trim()
  if (!trimmedTitle) {
    alert('請輸入路線名稱')
    return
  }

  const isUpdate = saveMode.value === 'update' && Boolean(currentCloudRecord.value?.can_edit)

  errorMessage.value = ''
  clearToast()
  isSavingCloud.value = true
  saveProgressText.value = '正在準備上傳資料...'

  try {
    const allTotal = totalPhotoCount.value
    let processedCount = 0
    const collectedKeys = new Set()

    async function processItemList(items) {
      const result = []
      for (const item of items || []) {
        const nextImages = []
        for (const imgSrc of item.images || []) {
          processedCount += 1
          const isCloudUrl = typeof imgSrc === 'string' && imgSrc.startsWith('/api/gpx/media/')

          if (isUpdate && isCloudUrl) {
            const key = imgSrc.slice('/api/gpx/media/'.length)
            collectedKeys.add(key)
            nextImages.push(imgSrc)
          } else {
            saveProgressText.value = `正在壓縮並上傳照片（${processedCount} / ${allTotal}）...`
            let blobToUpload
            if (isCloudUrl) {
              const imgRes = await fetch(imgSrc, {
                credentials: 'same-origin',
              })
              if (!imgRes.ok) throw new Error('無法複製既有雲端照片')
              blobToUpload = await imgRes.blob()
            } else {
              blobToUpload = await compressImageToBlob(imgSrc, {
                maxEdge: 1280,
                quality: 0.75,
              })
            }
            const uploaded = await uploadSingleBlobToR2(blobToUpload)
            collectedKeys.add(uploaded.key)
            nextImages.push(uploaded.url)
          }
        }
        result.push({
          ...item,
          images: nextImages,
        })
      }
      return result
    }

    const nextWaypoints = await processItemList(gpxData.value.waypoints)
    const nextAnnotations = await processItemList(annotations.value)

    saveProgressText.value = '正在儲存軌跡與標註資料...'
    const trimmedDescription = saveDescription.value.trim().slice(0, 1000)
    const nextGpxForExport = {
      ...gpxData.value,
      name: trimmedTitle,
      description: trimmedDescription,
      waypoints: nextWaypoints,
    }
    const gpxXml = buildExportGpx(nextGpxForExport, nextAnnotations)

    const endpoint = isUpdate
      ? `/api/gpx/records/${encodeURIComponent(currentCloudRecord.value.id)}`
      : '/api/gpx/records'
    const method = isUpdate ? 'PUT' : 'POST'

    const res = await fetch(endpoint, {
      method,
      headers: { 'Content-Type': 'application/json' },
      credentials: 'same-origin',
      body: JSON.stringify({
        title: trimmedTitle,
        description: trimmedDescription,
        gpx_xml: gpxXml,
        stats: gpxData.value.stats,
        waypoints: nextWaypoints,
        annotations: nextAnnotations,
        image_keys: Array.from(collectedKeys),
      }),
    })
    const data = await parseJsonSafe(res)
    if (!res.ok || !data.ok) {
      throw new Error(data.error || '雲端儲存失敗')
    }

    gpxData.value = nextGpxForExport
    annotations.value = nextAnnotations
    currentCloudRecord.value = data.record
    isEditingBasicInfo.value = false
    isSaveModalOpen.value = false

    await fetchCloudRecords()
    showToast(
      isUpdate
        ? `已覆蓋更新雲端紀錄「${trimmedTitle}」（共 ${data.record.photo_count} 張照片）`
        : `已儲存新雲端紀錄「${trimmedTitle}」（共 ${data.record.photo_count} 張照片）`,
    )
  } catch (err) {
    errorMessage.value = err.message || '儲存到雲端時發生錯誤'
  } finally {
    isSavingCloud.value = false
    saveProgressText.value = ''
  }
}

/**
 * 將目前的軌跡點深拷貝存進歷史紀錄堆疊
 */
function pushTrackHistory() {
  if (!gpxData.value?.points) return
  trackHistory.value.push(gpxData.value.points.map((p) => ({ ...p })))
}

/**
 * 套用修改後的軌跡點陣列，並同步更新整份路線資料
 */
function applyUpdatedPoints(nextRawPoints) {
  if (!gpxData.value) return
  const rebuilt = recalculateGpxTrack(
    nextRawPoints,
    gpxData.value.name,
    gpxData.value.description || '',
  )
  gpxData.value = {
    ...gpxData.value,
    stats: rebuilt.stats,
    points: rebuilt.points,
    waypoints: realignItemsToPoints(gpxData.value.waypoints || [], rebuilt.points),
  }
  annotations.value = realignItemsToPoints(annotations.value, rebuilt.points)
}

function handleSelectTrimPoint(pt) {
  if (!isEditingTrack.value) return

  if (trimIndices.value.length === 0) {
    trimIndices.value = [pt.index]
    return
  }

  const startIdx = trimIndices.value[0]
  const endIdx = pt.index
  trimIndices.value = []

  if (Math.abs(endIdx - startIdx) <= 1) {
    return
  }

  pushTrackHistory()
  const trimmed = trimTrackBetweenIndices(gpxData.value.points, startIdx, endIdx)
  applyUpdatedPoints(trimmed)
}

function undoTrackEdit() {
  const prev = trackHistory.value.pop()
  if (!prev) return
  trimIndices.value = []
  applyUpdatedPoints(prev)
}

function toggleTrackEditMode() {
  isEditingTrack.value = !isEditingTrack.value
  editTool.value = gpxData.value?.points?.length >= 2 ? 'trim' : 'extend-end'
  trimIndices.value = []
}

function setEditTool(tool) {
  editTool.value = tool
  trimIndices.value = []
}

function startBlankDrawing() {
  if (isBusy.value) return
  errorMessage.value = ''
  clearToast()
  const now = new Date()
  const pad = (n) => String(n).padStart(2, '0')
  const defaultName = `自繪路線 ${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`
  const empty = recalculateGpxTrack([], defaultName, '')
  gpxData.value = {
    ...empty,
    waypoints: [],
  }
  annotations.value = []
  overlayTracks.value = []
  mainTrackVisible.value = true
  mainTrackColor.value = TRACK_PALETTE[0]
  activeTrackPosition.value = 0
  currentCloudRecord.value = null
  isEditingBasicInfo.value = false
  trackHistory.value = []
  trimIndices.value = []
  focusedPointIndex.value = null
  closeAnnotationDetail()
  isEditingTrack.value = true
  editTool.value = 'extend-end'
  showToast('已開啟空白地圖自繪模式：依序點擊地圖即可畫出路線（台灣範圍自動套用 20m DTM 海拔）', 4500)
}

function startOverlayDrawing() {
  if (isBusy.value || !gpxData.value) return
  errorMessage.value = ''
  clearToast()

  const existing = getFullTrackEntries().map((t) => ({ ...t, isActive: false }))
  const usedColors = new Set(existing.map((t) => t.color))
  const nextColor =
    TRACK_PALETTE.find((c) => !usedColors.has(c)) ||
    TRACK_PALETTE[(existing.length + overlaySeq) % TRACK_PALETTE.length]

  const draftName = `自繪支線 #${existing.length + 1}`
  const empty = recalculateGpxTrack([], draftName, '')

  existing.push({
    id: `ov-${overlaySeq++}`,
    isActive: true,
    name: empty.name,
    description: '',
    points: [],
    waypoints: [],
    annotations: [],
    stats: empty.stats,
    startMs: null,
    color: nextColor,
    visible: true,
    sourceLabel: '本機',
  })

  applyFullTrackEntries(existing, { resetEditor: true })
  isEditingTrack.value = true
  editTool.value = 'extend-end'
  showToast(
    '已新增一條自繪軌跡（原路線保留在底圖供對照）：請直接在地圖上依序點擊畫出撤退路線或支線',
    5000,
  )
}

async function enrichPointElevationFromDtm(targetLat, targetLon, atStart = false) {
  const dtmEle = await sampleTaiwanElevation(targetLat, targetLon)
  if (dtmEle === null || !gpxData.value?.points?.length) return
  const pts = gpxData.value.points
  const idx = atStart
    ? pts.findIndex((p) => Math.abs(p.lat - targetLat) < 1e-7 && Math.abs(p.lon - targetLon) < 1e-7)
    : (() => {
        for (let i = pts.length - 1; i >= 0; i--) {
          if (Math.abs(pts[i].lat - targetLat) < 1e-7 && Math.abs(pts[i].lon - targetLon) < 1e-7) {
            return i
          }
        }
        return -1
      })()
  if (idx === -1) return
  const updated = pts.map((p, i) => (i === idx ? { ...p, ele: dtmEle } : { ...p }))
  applyUpdatedPoints(updated)
}

function handleExtendTrack({ lat, lon }) {
  if (!isEditingTrack.value || !gpxData.value) return

  pushTrackHistory()
  const nextPoints = (gpxData.value.points || []).map((p) => ({ ...p }))

  if (nextPoints.length === 0) {
    nextPoints.push({
      lat,
      lon,
      ele: 0,
      time: null,
      segmentIndex: 0,
    })
    applyUpdatedPoints(nextPoints)
    enrichPointElevationFromDtm(lat, lon, false)
    return
  }

  if (editTool.value === 'extend-start') {
    const firstPt = nextPoints[0]
    nextPoints.unshift({
      lat,
      lon,
      ele: firstPt.ele,
      time: null,
      segmentIndex: firstPt.segmentIndex ?? 0,
    })
    applyUpdatedPoints(nextPoints)
    enrichPointElevationFromDtm(lat, lon, true)
  } else {
    const lastPt = nextPoints[nextPoints.length - 1]
    nextPoints.push({
      lat,
      lon,
      ele: lastPt.ele,
      time: null,
      segmentIndex: lastPt.segmentIndex ?? 0,
    })
    applyUpdatedPoints(nextPoints)
    enrichPointElevationFromDtm(lat, lon, false)
  }
}

function handleSelectOverlayPoint({ trackId, point }) {
  if (isBusy.value || !point) return
  const target = unifiedTracks.value.find((t) => t.key === trackId)
  if (target && !target.isActive) {
    selectTrackForInspection(target)
  }
  handleSelectPoint(point)
}

function handleChartSelectPoint(chartItem, point) {
  if (isBusy.value) return
  if (chartItem && !chartItem.isActive) {
    selectTrackForInspection(chartItem)
  }
  handleSelectPoint(point)
}

function handleChartViewAnnotation(chartItem, note) {
  if (isBusy.value) return
  if (chartItem && !chartItem.isActive) {
    selectTrackForInspection(chartItem)
  }
  openAnnotationDetail(note)
}

function handleChartViewWaypoint(chartItem, wpt) {
  if (isBusy.value) return
  if (chartItem && !chartItem.isActive) {
    selectTrackForInspection(chartItem)
  }
  openWaypointDetail(wpt)
}

function openAnnotationDetail(item) {
  viewingTarget.value = { type: 'annotation', item }
  isConfirmingDelete.value = false
  isEditing.value = false
  focusedPointIndex.value = item.pointIndex
}

function openWaypointDetail(item) {
  viewingTarget.value = { type: 'waypoint', item }
  isConfirmingDelete.value = false
  isEditing.value = false
  focusedPointIndex.value = item.pointIndex
}

function closeAnnotationDetail() {
  viewingTarget.value = null
  isConfirmingDelete.value = false
  isEditing.value = false
  isEditPhotoDragging.value = false
}

function startEditing() {
  if (!viewingItem.value) return
  editName.value = viewingItem.value.name || ''
  editText.value = viewingItem.value.text || ''
  editEle.value =
    viewingItem.value.ele !== null && viewingItem.value.ele !== undefined
      ? String(viewingItem.value.ele)
      : ''
  editTakenAt.value = viewingItem.value.takenAt || ''
  editImages.value = Array.isArray(viewingItem.value.images) ? [...viewingItem.value.images] : []
  isConfirmingDelete.value = false
  isEditing.value = true
}

function cancelEditing() {
  isEditing.value = false
  isEditPhotoDragging.value = false
}

async function appendEditImageFiles(fileList) {
  const files = Array.from(fileList || []).filter(isSupportedImageFile)
  if (files.length === 0) return

  isProcessing.value = true
  try {
    for (let i = 0; i < files.length; i += 1) {
      modalPhotoProgressText.value = `正在處理與轉換照片（${i + 1} / ${files.length}）...`
      const dataUrl = await convertImageFileToDataUrl(files[i])
      if (dataUrl) {
        editImages.value.push(dataUrl)
      }
    }
  } catch (err) {
    errorMessage.value = '讀取照片失敗：' + (err.message || '不支援的圖片格式')
  } finally {
    isProcessing.value = false
    modalPhotoProgressText.value = ''
  }
}

function handleEditImagesChange(event) {
  appendEditImageFiles(event.target.files)
  event.target.value = ''
}

function handleEditPhotoDrop(event) {
  isEditPhotoDragging.value = false
  appendEditImageFiles(event.dataTransfer?.files)
}

function removeEditImage(index) {
  editImages.value.splice(index, 1)
}

function saveEdit() {
  if (!viewingTarget.value) return
  const { type, item } = viewingTarget.value
  const trimmedName = editName.value.trim()
  const trimmedText = editText.value.trim()
  const trimmedTakenAt = editTakenAt.value.trim()
  const rawEleStr = String(editEle.value ?? '').trim()
  let nextEle = item.ele
  if (rawEleStr !== '') {
    const parsedEle = Number(rawEleStr)
    if (!Number.isFinite(parsedEle) || parsedEle < -500 || parsedEle > 9000) {
      alert('參考海拔請輸入有效數值（-500 ～ 9000 m）')
      return
    }
    nextEle = Math.round(parsedEle * 10) / 10
  }

  if (type === 'waypoint') {
    if (!gpxData.value) return
    const idx = gpxData.value.waypoints.findIndex((w) => w.id === item.id)
    if (idx !== -1) {
      const updated = {
        ...gpxData.value.waypoints[idx],
        name: trimmedName || item.name || `航點 #${idx + 1}`,
        text: trimmedText,
        ele: nextEle,
        takenAt: trimmedTakenAt,
        images: [...editImages.value],
      }
      gpxData.value.waypoints.splice(idx, 1, updated)
      viewingTarget.value = { type: 'waypoint', item: updated }
    }
  } else {
    if (!trimmedName && !trimmedText && editImages.value.length === 0) {
      alert('請至少填寫名稱、文字說明或保留一張照片！')
      return
    }
    const idx = annotations.value.findIndex((a) => a.id === item.id)
    if (idx !== -1) {
      const updated = {
        ...annotations.value[idx],
        name: trimmedName,
        text: trimmedText,
        ele: nextEle,
        takenAt: trimmedTakenAt,
        images: [...editImages.value],
      }
      annotations.value.splice(idx, 1, updated)
      viewingTarget.value = { type: 'annotation', item: updated }
    }
  }

  isEditing.value = false
}

function removeViewingPoint() {
  if (!viewingTarget.value) return
  const { type, item } = viewingTarget.value
  if (type === 'waypoint') {
    if (gpxData.value) {
      gpxData.value.waypoints = gpxData.value.waypoints.filter((w) => w.id !== item.id)
    }
    focusedPointIndex.value = null
    closeAnnotationDetail()
  } else {
    removeAnnotation(item.id)
  }
}

function openLightbox(images, index = 0) {
  if (!images || images.length === 0) return
  lightboxImages.value = images
  lightboxIndex.value = index
}

function closeLightbox() {
  lightboxImages.value = []
  lightboxIndex.value = 0
}

function prevLightboxImage() {
  if (lightboxImages.value.length <= 1) return
  lightboxIndex.value =
    (lightboxIndex.value - 1 + lightboxImages.value.length) % lightboxImages.value.length
}

function nextLightboxImage() {
  if (lightboxImages.value.length <= 1) return
  lightboxIndex.value = (lightboxIndex.value + 1) % lightboxImages.value.length
}

async function parseSingleTrackFile(file) {
  const lowerName = (file?.name || '').toLowerCase()
  if (lowerName.endsWith('.zip')) {
    const { gpxData: parsedGpx, annotations: restoredNotes } = await parseZipPackage(file)
    return {
      gpxData: parsedGpx,
      annotations: restoredNotes,
      startMs: getTrackStartTimestampMs(parsedGpx.points),
    }
  }
  if (lowerName.endsWith('.gpx')) {
    const xmlText = await file.text()
    const parsed = parseGpxContent(xmlText, file.name.replace(/\.gpx$/i, ''))
    return {
      gpxData: parsed,
      annotations: [],
      startMs: getTrackStartTimestampMs(parsed.points),
    }
  }
  throw new Error(`不支援的檔案格式：${file?.name || '未知檔案'}`)
}

function makeOverlayEntry(parsedGpx, restoredNotes = [], sourceLabel = '本機') {
  return {
    id: `ov-${overlaySeq++}`,
    name: parsedGpx.name || '未命名軌跡',
    description: parsedGpx.description || '',
    points: parsedGpx.points || [],
    waypoints: parsedGpx.waypoints || [],
    annotations: restoredNotes || [],
    stats: parsedGpx.stats,
    startMs: getTrackStartTimestampMs(parsedGpx.points),
    color: pickNextOverlayColor(),
    visible: true,
    sourceLabel,
  }
}

function readDirectoryEntryRecursive(entry) {
  return new Promise((resolve) => {
    if (!entry) {
      resolve([])
      return
    }
    if (entry.isFile) {
      entry.file(
        (file) => resolve([file]),
        () => resolve([]),
      )
      return
    }
    if (entry.isDirectory) {
      const reader = entry.createReader()
      const allEntries = []
      const readBatch = () => {
        reader.readEntries(
          async (entries) => {
            if (!entries || entries.length === 0) {
              const nested = await Promise.all(
                allEntries.map((child) => readDirectoryEntryRecursive(child)),
              )
              resolve(nested.flat())
              return
            }
            allEntries.push(...entries)
            readBatch()
          },
          () => resolve([]),
        )
      }
      readBatch()
      return
    }
    resolve([])
  })
}

async function extractFilesFromDataTransfer(dataTransfer) {
  const items = Array.from(dataTransfer?.items || [])
  const entries = items
    .map((item) => (typeof item.webkitGetAsEntry === 'function' ? item.webkitGetAsEntry() : null))
    .filter(Boolean)

  if (entries.some((e) => e.isDirectory)) {
    const nested = await Promise.all(entries.map((entry) => readDirectoryEntryRecursive(entry)))
    return { files: nested.flat(), fromFolder: true }
  }
  return { files: Array.from(dataTransfer?.files || []), fromFolder: false }
}

async function processFiles(fileList, { appendAsOverlay = false, fromFolder = false } = {}) {
  const rawFiles = Array.from(fileList || [])
  if (rawFiles.length === 0) return

  const validFiles = rawFiles
    .filter((f) => {
      const name = f?.name || ''
      if (!name || name.startsWith('._') || name.startsWith('.')) return false
      const lower = name.toLowerCase()
      return lower.endsWith('.gpx') || lower.endsWith('.zip')
    })
    .sort((a, b) =>
      (a.webkitRelativePath || a.name || '').localeCompare(
        b.webkitRelativePath || b.name || '',
        undefined,
        { numeric: true },
      ),
    )

  if (validFiles.length === 0) {
    errorMessage.value = fromFolder
      ? '所選資料夾（含子資料夾）中找不到符合規格的 .gpx 軌跡檔或 .zip 圖文包。'
      : '請上傳副檔名為 .gpx 的軌跡檔，或本工具匯出的 .zip 圖文壓縮包。'
    return
  }

  errorMessage.value = ''
  clearToast()
  isProcessing.value = true
  batchProgressText.value =
    validFiles.length > 1
      ? `正在準備解析 ${validFiles.length} 個軌跡檔案，請稍候...`
      : '正在解析軌跡檔案...'

  try {
    const parsedItems = []
    let failedCount = 0
    let lastError = null

    for (let i = 0; i < validFiles.length; i++) {
      if (validFiles.length > 1) {
        batchProgressText.value = `正在解析軌跡（${i + 1} / ${validFiles.length}），請勿重複點擊...`
        await new Promise((r) => setTimeout(r, 0))
      }
      try {
        parsedItems.push(await parseSingleTrackFile(validFiles[i]))
      } catch (err) {
        failedCount += 1
        lastError = err
      }
    }

    if (parsedItems.length === 0) {
      throw lastError || new Error('找不到可解析的有效 GPX 軌跡檔案。')
    }

    const ignoredOtherCount = rawFiles.length - validFiles.length
    const extraNotes = []
    if (fromFolder && ignoredOtherCount > 0) {
      extraNotes.push(`自動略過 ${ignoredOtherCount} 個非 GPX／ZIP 檔案`)
    }
    if (failedCount > 0) {
      extraNotes.push(`${failedCount} 個檔案無法解析已跳過`)
    }
    const extraSuffix = extraNotes.length > 0 ? `（${extraNotes.join('，')}）` : ''

    if (appendAsOverlay && gpxData.value) {
      for (const item of parsedItems) {
        overlayTracks.value.push(makeOverlayEntry(item.gpxData, item.annotations, '本機'))
      }
      showToast(
        `已疊加 ${parsedItems.length} 條軌跡到地圖${extraSuffix}，可在上方清單勾選顯示或一鍵合併`,
        4500,
      )
      return
    }

    currentCloudRecord.value = null
    isEditingBasicInfo.value = false
    isEditingTrack.value = false
    editTool.value = 'trim'
    trackHistory.value = []
    trimIndices.value = []
    focusedPointIndex.value = null
    mainTrackVisible.value = true
    mainTrackColor.value = TRACK_PALETTE[0]
    activeTrackPosition.value = 0
    closeAnnotationDetail()

    if (parsedItems.length === 1) {
      gpxData.value = parsedItems[0].gpxData
      annotations.value = parsedItems[0].annotations
      overlayTracks.value = []
      if (fromFolder || extraSuffix) {
        showToast(`已從資料夾載入「${parsedItems[0].gpxData.name}」${extraSuffix}`)
      }
      return
    }

    const ordered = sortItemsByGeo(parsedItems, (it) => it.gpxData?.points)

    gpxData.value = ordered[0].gpxData
    annotations.value = ordered[0].annotations
    overlayTracks.value = []
    for (let i = 1; i < ordered.length; i++) {
      overlayTracks.value.push(makeOverlayEntry(ordered[i].gpxData, ordered[i].annotations, '本機'))
    }

    showToast(
      `已載入 ${ordered.length} 條軌跡並依北→南、西→東自動排序${extraSuffix}，可於地圖上方管理或合併`,
      5000,
    )
  } catch (err) {
    errorMessage.value = err.message || '讀取檔案時發生錯誤，請確認檔案格式是否正確。'
  } finally {
    isProcessing.value = false
    batchProgressText.value = ''
  }
}

function handleFileInput(event) {
  if (isBusy.value) {
    event.target.value = ''
    return
  }
  processFiles(event.target.files, { appendAsOverlay: false, fromFolder: false })
  event.target.value = ''
}

function handleFolderInput(event) {
  if (isBusy.value) {
    event.target.value = ''
    return
  }
  processFiles(event.target.files, { appendAsOverlay: false, fromFolder: true })
  event.target.value = ''
}

function handleOverlayFilesInput(event) {
  if (isBusy.value) {
    event.target.value = ''
    return
  }
  processFiles(event.target.files, { appendAsOverlay: true, fromFolder: false })
  event.target.value = ''
}

function handleOverlayFolderInput(event) {
  if (isBusy.value) {
    event.target.value = ''
    return
  }
  processFiles(event.target.files, { appendAsOverlay: true, fromFolder: true })
  event.target.value = ''
}

async function handleDrop(event) {
  isDragging.value = false
  if (isBusy.value) return
  isProcessing.value = true
  batchProgressText.value = '正在掃描拖曳的檔案與資料夾...'
  try {
    const { files, fromFolder } = await extractFilesFromDataTransfer(event.dataTransfer)
    isProcessing.value = false
    batchProgressText.value = ''
    await processFiles(files, { appendAsOverlay: false, fromFolder })
  } catch (err) {
    errorMessage.value = err.message || '掃描資料夾失敗'
    isProcessing.value = false
    batchProgressText.value = ''
  }
}

async function overlayCloudRecord(rec) {
  if (!rec?.id) return
  if (!gpxData.value) {
    await loadCloudRecord(rec.id)
    return
  }

  errorMessage.value = ''
  clearToast()
  isProcessing.value = true
  batchProgressText.value = `正在載入雲端軌跡「${rec.title}」進行疊加...`

  try {
    const res = await fetch(`/api/gpx/records/${encodeURIComponent(rec.id)}`, {
      credentials: 'same-origin',
    })
    const data = await parseJsonSafe(res)
    if (!res.ok || !data.ok || !data.record) {
      throw new Error(data.error || '載入雲端軌跡失敗')
    }
    const full = data.record
    const parsed = parseGpxContent(full.gpx_xml, full.title)
    parsed.name = full.title || parsed.name
    parsed.description = full.description || ''
    if (Array.isArray(full.waypoints)) {
      parsed.waypoints = realignItemsToPoints(full.waypoints, parsed.points)
    }
    const restoredNotes = Array.isArray(full.annotations)
      ? realignItemsToPoints(full.annotations, parsed.points)
      : []

    overlayTracks.value.push(makeOverlayEntry(parsed, restoredNotes, '雲端'))
    isHistoryOpen.value = false
    showToast(`已將雲端紀錄「${full.title}」疊加到地圖上`)
  } catch (err) {
    errorMessage.value = err.message || '疊加雲端紀錄失敗'
  } finally {
    isProcessing.value = false
    batchProgressText.value = ''
  }
}

function getFullTrackEntries() {
  if (!gpxData.value) return []
  const activeFull = {
    id: `ov-${overlaySeq++}`,
    isActive: true,
    name: gpxData.value.name || '未命名軌跡',
    description: gpxData.value.description || '',
    points: gpxData.value.points || [],
    waypoints: gpxData.value.waypoints || [],
    annotations: annotations.value || [],
    stats: gpxData.value.stats,
    startMs: getTrackStartTimestampMs(gpxData.value.points),
    color: mainTrackColor.value,
    visible: mainTrackVisible.value,
    sourceLabel: currentCloudRecord.value ? '雲端' : '本機',
  }
  const list = overlayTracks.value.map((t) => ({ ...t, isActive: false }))
  const insertAt = Math.max(0, Math.min(activeTrackPosition.value, list.length))
  list.splice(insertAt, 0, activeFull)
  return list
}

function applyFullTrackEntries(entries, { resetEditor = false } = {}) {
  if (!entries || entries.length === 0) {
    gpxData.value = null
    annotations.value = []
    overlayTracks.value = []
    mainTrackVisible.value = true
    mainTrackColor.value = TRACK_PALETTE[0]
    activeTrackPosition.value = 0
    currentCloudRecord.value = null
    isEditingBasicInfo.value = false
    isEditingTrack.value = false
    editTool.value = 'trim'
    trackHistory.value = []
    trimIndices.value = []
    focusedPointIndex.value = null
    closeAnnotationDetail()
    return
  }

  let activeIdx = entries.findIndex((e) => e.isActive)
  if (activeIdx === -1) activeIdx = 0

  const nextActive = entries[activeIdx]
  const nextOthers = entries
    .filter((_, i) => i !== activeIdx)
    .map((item) => ({
      id: item.id || `ov-${overlaySeq++}`,
      name: item.name,
      description: item.description || '',
      points: item.points,
      waypoints: item.waypoints || [],
      annotations: item.annotations || [],
      stats: item.stats,
      startMs: item.startMs ?? getTrackStartTimestampMs(item.points),
      color: item.color || pickNextOverlayColor(),
      visible: item.visible ?? true,
      sourceLabel: item.sourceLabel || '本機',
    }))

  gpxData.value = {
    name: nextActive.name,
    description: nextActive.description || '',
    points: nextActive.points,
    waypoints: nextActive.waypoints || [],
    stats: nextActive.stats,
  }
  annotations.value = nextActive.annotations || []
  mainTrackVisible.value = nextActive.visible ?? true
  mainTrackColor.value = nextActive.color || TRACK_PALETTE[0]
  activeTrackPosition.value = activeIdx
  overlayTracks.value = nextOthers

  if (resetEditor) {
    currentCloudRecord.value = null
    isEditingBasicInfo.value = false
    isEditingTrack.value = false
    editTool.value = 'trim'
    trackHistory.value = []
    trimIndices.value = []
    focusedPointIndex.value = null
    closeAnnotationDetail()
  }
}

function toggleTrackVisibility(item) {
  if (item.isActive) {
    mainTrackVisible.value = !mainTrackVisible.value
  } else if (overlayTracks.value[item.overlayIdx]) {
    overlayTracks.value[item.overlayIdx].visible = !overlayTracks.value[item.overlayIdx].visible
  }
}

function selectTrackForInspection(item) {
  if (isBusy.value || !item || item.isActive) return
  const all = getFullTrackEntries()
  if (item.listIndex < 0 || item.listIndex >= all.length) return
  all.forEach((entry, idx) => {
    entry.isActive = idx === item.listIndex
  })
  applyFullTrackEntries(all, { resetEditor: true })
}

function removeUnifiedTrack(listIndex) {
  if (isBusy.value) return
  const all = getFullTrackEntries()
  if (listIndex < 0 || listIndex >= all.length) return
  const [removed] = all.splice(listIndex, 1)
  if (removed.isActive && all.length > 0) {
    all[Math.min(listIndex, all.length - 1)].isActive = true
  }
  applyFullTrackEntries(all, { resetEditor: Boolean(removed.isActive) })
}

function clearAllTracks() {
  if (isBusy.value) return
  applyFullTrackEntries([], { resetEditor: true })
}

function sortAllTracksByTime() {
  if (isBusy.value) return
  const all = getFullTrackEntries()
  if (all.length < 2) return

  const timedCount = all.filter((t) => t.startMs !== null).length
  if (timedCount === 0) {
    showToast('目前載入的軌跡皆無時間戳記，無法依時間排序')
    return
  }

  all.sort((a, b) => (a.startMs ?? Infinity) - (b.startMs ?? Infinity))
  applyFullTrackEntries(all)
  showToast('已依軌跡開始時間由早到晚重新排序')
}

function getTrackGeoCenter(points) {
  if (!Array.isArray(points) || points.length === 0) return null
  let sumLat = 0
  let sumLon = 0
  let count = 0
  for (const pt of points) {
    const lat = Number(pt?.lat)
    const lon = Number(pt?.lon)
    if (!Number.isFinite(lat) || !Number.isFinite(lon)) continue
    sumLat += lat
    sumLon += lon
    count += 1
  }
  if (count === 0) return null
  return {
    lat: sumLat / count,
    lon: sumLon / count,
  }
}

function sortItemsByGeo(items, getPoints = (it) => it.points) {
  // 以約 0.002°（約 220 公尺）為「差不多北」門檻，嚴格由北往南排；南北差距不到 220m 才由西往東（左到右）排
  const LAT_BAND_DEG = 0.002
  const decorated = (items || []).map((item) => {
    const center = getTrackGeoCenter(getPoints(item))
    return {
      item,
      center,
      latBand: center ? Math.round(center.lat / LAT_BAND_DEG) : -Infinity,
    }
  })

  decorated.sort((a, b) => {
    if (!a.center && !b.center) return 0
    if (!a.center) return 1
    if (!b.center) return -1
    if (b.latBand !== a.latBand) return b.latBand - a.latBand
    if (a.center.lon !== b.center.lon) return a.center.lon - b.center.lon
    return b.center.lat - a.center.lat
  })

  return decorated.map((d) => d.item)
}

function mergeVisibleTracksToMain() {
  const all = getFullTrackEntries()
  const checked = all.filter((t) => t.visible)
  if (checked.length < 2) {
    showToast('請至少勾選 2 條軌跡再進行合併')
    return
  }

  try {
    const { gpxData: mergedGpx, annotations: mergedNotes } = mergeGpxTracks(checked)
    const remainingHidden = all
      .filter((t) => !t.visible)
      .map((item) => ({
        id: item.id || `ov-${overlaySeq++}`,
        name: item.name,
        description: item.description || '',
        points: item.points,
        waypoints: item.waypoints || [],
        annotations: item.annotations || [],
        stats: item.stats,
        startMs: item.startMs,
        color: item.color,
        visible: false,
        sourceLabel: item.sourceLabel || '本機',
      }))

    gpxData.value = mergedGpx
    annotations.value = mergedNotes
    overlayTracks.value = remainingHidden
    mainTrackVisible.value = true
    mainTrackColor.value = TRACK_PALETTE[0]
    activeTrackPosition.value = 0
    currentCloudRecord.value = null
    isEditingBasicInfo.value = false
    isEditingTrack.value = false
    editTool.value = 'trim'
    trackHistory.value = []
    trimIndices.value = []
    focusedPointIndex.value = null
    closeAnnotationDetail()

    showToast(
      `已合併 ${checked.length} 條軌跡（總長 ${mergedGpx.stats.totalDistanceKm} km，爬升 +${mergedGpx.stats.totalAscent} m），可直接編輯、存雲端或匯出`,
      5000,
    )
  } catch (err) {
    errorMessage.value = err.message || '合併軌跡失敗'
  }
}

function handleSelectPoint(point) {
  selectedPoint.value = point
  noteName.value = ''
  noteText.value = ''
  noteImages.value = []
  isPhotoDragging.value = false
  isModalOpen.value = true
}

async function appendImageFiles(fileList) {
  const files = Array.from(fileList || []).filter(isSupportedImageFile)
  if (files.length === 0) return

  isProcessing.value = true
  try {
    for (let i = 0; i < files.length; i += 1) {
      modalPhotoProgressText.value = `正在處理與轉換照片（${i + 1} / ${files.length}）...`
      const dataUrl = await convertImageFileToDataUrl(files[i])
      if (dataUrl) {
        noteImages.value.push(dataUrl)
      }
    }
  } catch (err) {
    errorMessage.value = '讀取照片失敗：' + (err.message || '不支援的圖片格式')
  } finally {
    isProcessing.value = false
    modalPhotoProgressText.value = ''
  }
}

async function handleBatchPhotoInput(event) {
  const files = event.target.files
  if (!files || files.length === 0 || !gpxData.value) return

  errorMessage.value = ''
  clearToast()
  isProcessing.value = true
  batchProgressText.value = '準備解析照片定位資訊...'

  const maxTrackDistanceMeters = 200

  try {
    const { annotations: nextAnnotations, stats } = await processBatchPhotos(
      files,
      gpxData.value.points,
      annotations.value,
      { mergeRadiusMeters: 20, maxTrackDistanceMeters },
      (msg) => {
        batchProgressText.value = msg
      },
    )

    annotations.value = nextAnnotations

    const parts = [
      `共處理 ${stats.totalFiles} 張照片`,
      `新增 ${stats.createdPoints} 個點位`,
      `自動合併 ${stats.mergedPhotos} 張相近照片（20m 內）`,
    ]
    if (stats.matchedByTime > 0) {
      parts.push(`其中 ${stats.matchedByTime} 張透過拍攝時間反推落點`)
    }
    if (stats.outOfRangeFiles?.length > 0) {
      parts.push(
        `排除 ${stats.outOfRangeFiles.length} 張不在軌跡上（超過 ${maxTrackDistanceMeters}m）的照片`,
      )
    }
    if (stats.convertFailedFiles?.length > 0) {
      parts.push(`圖片轉檔失敗 ${stats.convertFailedFiles.length} 張`)
    }
    if (stats.skippedFiles?.length > 0) {
      parts.push(`略過 ${stats.skippedFiles.length} 張無座標／無吻合時間照片`)
    }
    showToast(parts.join('｜'), 5000)
  } catch (err) {
    errorMessage.value = '批次匯入照片時發生錯誤：' + (err.message || '未知錯誤')
  } finally {
    isProcessing.value = false
    batchProgressText.value = ''
    event.target.value = ''
  }
}

function handleNoteImagesChange(event) {
  appendImageFiles(event.target.files)
  event.target.value = ''
}

function handlePhotoDrop(event) {
  isPhotoDragging.value = false
  appendImageFiles(event.dataTransfer?.files)
}

function removeDraftImage(index) {
  noteImages.value.splice(index, 1)
}

function saveAnnotation() {
  if (!selectedPoint.value) return
  if (!noteName.value.trim() && !noteText.value.trim() && noteImages.value.length === 0) {
    alert('請至少輸入名稱、文字說明或選擇一張照片！')
    return
  }

  annotations.value.push({
    id: Date.now(),
    pointIndex: selectedPoint.value.index,
    distanceKm: selectedPoint.value.distanceKm,
    ele: selectedPoint.value.ele,
    lat: selectedPoint.value.lat,
    lon: selectedPoint.value.lon,
    twd97: wgs84ToTwd97(selectedPoint.value.lat, selectedPoint.value.lon),
    name: noteName.value.trim(),
    takenAt: '',
    text: noteText.value.trim(),
    images: [...noteImages.value],
  })

  annotations.value.sort((a, b) => a.pointIndex - b.pointIndex)
  focusedPointIndex.value = selectedPoint.value.index
  isModalOpen.value = false
}

function removeAnnotation(id) {
  annotations.value = annotations.value.filter((item) => item.id !== id)
  focusedPointIndex.value = null
  closeAnnotationDetail()
}

function triggerDownload(blob, filename) {
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  document.body.appendChild(link)
  link.click()
  document.body.removeChild(link)
  URL.revokeObjectURL(url)
}

function exportNewGpx() {
  if (!gpxData.value) return
  const xmlContent = buildExportGpx(gpxData.value, annotations.value)
  const blob = new Blob([xmlContent], {
    type: 'application/gpx+xml;charset=utf-8',
  })
  const safeName = (gpxData.value.name || 'route').replace(/[\\/:*?"<>|]/g, '_')
  triggerDownload(blob, `${safeName}_已標註.gpx`)
}

async function resolveItemsImagesToDataUrls(items) {
  const resolved = []
  for (const item of items || []) {
    const imgs = []
    for (const src of item.images || []) {
      imgs.push(await imageUrlToDataUrl(src))
    }
    resolved.push({ ...item, images: imgs })
  }
  return resolved
}

async function exportNewZip() {
  if (!gpxData.value) return
  try {
    isProcessing.value = true
    batchProgressText.value = '正在打包軌跡與照片...'
    const gpxForZip = {
      ...gpxData.value,
      waypoints: await resolveItemsImagesToDataUrls(gpxData.value.waypoints),
    }
    const notesForZip = await resolveItemsImagesToDataUrls(annotations.value)

    const zipBlob = await exportZipPackage(gpxForZip, notesForZip)
    const safeName = (gpxData.value.name || 'route').replace(/[\\/:*?"<>|]/g, '_')
    triggerDownload(zipBlob, `${safeName}_圖文包.zip`)
  } catch (err) {
    errorMessage.value = '打包壓縮檔失敗：' + (err.message || '未知錯誤')
  } finally {
    isProcessing.value = false
    batchProgressText.value = ''
  }
}

onMounted(() => {
  fetchCloudRecords()
  window.addEventListener('keydown', handleWorkbenchKeydown)
})

onBeforeUnmount(() => {
  if (toastTimer) {
    clearTimeout(toastTimer)
  }
  window.removeEventListener('keydown', handleWorkbenchKeydown)
})
</script>

<template>
  <div class="page-container">
    <!-- 頁面頂部標題 -->
    <div class="page-header">
      <div class="page-title-row">
        <h1 class="page-title">GPX 軌跡工作台</h1>
        <FeatureHelpModal guide-key="gpx" />
      </div>
    </div>

    <!-- 右側固定垂直置中功能列（手機版自動改為底部橫排） -->
    <aside class="floating-toolbar" aria-label="功能列">
      <!-- 1. 共享歷史紀錄（已載入 GPX 時顯示，初始頁下方已直接列出清單） -->
      <button
        v-if="gpxData"
        type="button"
        class="toolbar-btn toolbar-history"
        :disabled="isBusy"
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
        <span class="toolbar-tooltip"> 共享歷史紀錄（{{ cloudRecords.length }}） </span>
      </button>

      <!-- 2. 上傳 .gpx / .zip -->
      <label :class="['toolbar-btn', 'toolbar-upload', { disabled: isBusy }]">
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
        <span class="mobile-label">上傳</span>
        <span class="toolbar-tooltip">上傳本機 .gpx / .zip</span>
        <input
          key="gpx-zip-multi-input"
          type="file"
          accept=".gpx,.zip"
          :multiple="true"
          :disabled="isBusy"
          hidden
          @change="handleFileInput"
        />
      </label>

      <template v-if="gpxData">
        <!-- 3. 更新 / 另存雲端（遊客隱藏） -->
        <button
          v-if="!isGuest"
          type="button"
          class="toolbar-btn toolbar-cloud"
          :disabled="isProcessing || isSavingCloud"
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
            {{ currentCloudRecord?.can_edit ? '更新 / 另存雲端' : '儲存到雲端（自動壓縮圖片）' }}
          </span>
        </button>

        <div class="toolbar-divider"></div>

        <!-- 4. 批次匯入照片（自動定位） -->
        <button
          type="button"
          :class="['toolbar-btn', 'toolbar-photo', { disabled: isProcessing }]"
          :disabled="isProcessing"
          @click="handleOpenBatchPhotoPicker"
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
              d="M23 19a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4l2-3h6l2 3h4a2 2 0 0 1 2 2z"
            />
            <circle cx="12" cy="13" r="4" />
          </svg>
          <span class="mobile-label">照片</span>
          <span class="toolbar-tooltip">批次匯入照片（自動定位）</span>
        </button>
        <input
          id="gpx-batch-photo-file-input"
          ref="batchPhotoInputRef"
          key="batch-photo-input"
          type="file"
          accept="image/*,.heic,.heif"
          multiple
          hidden
          :disabled="isProcessing"
          @change="handleBatchPhotoInput"
        />

        <!-- 5. 匯出純 .gpx -->
        <button
          type="button"
          class="toolbar-btn toolbar-gpx"
          :disabled="isProcessing"
          @click="exportNewGpx"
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
            <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
            <polyline points="14 2 14 8 20 8" />
            <line x1="12" y1="18" x2="12" y2="12" />
            <polyline points="9 15 12 18 15 15" />
          </svg>
          <span class="mobile-label">GPX</span>
          <span class="toolbar-tooltip">匯出純 .gpx</span>
        </button>

        <!-- 6. 匯出圖文包 .zip -->
        <button
          type="button"
          class="toolbar-btn toolbar-zip"
          :disabled="isProcessing"
          @click="exportNewZip"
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
            <polyline points="21 8 21 21 3 21 3 8" />
            <rect x="1" y="3" width="22" height="5" />
            <line x1="10" y1="12" x2="14" y2="12" />
          </svg>
          <span class="mobile-label">ZIP</span>
          <span class="toolbar-tooltip">匯出圖文包 .zip</span>
        </button>
      </template>
    </aside>

    <div v-if="errorMessage" class="error-banner">
      {{ errorMessage }}
    </div>

    <div v-if="batchProgressText" class="progress-banner" role="status" aria-live="polite">
      <span class="progress-spinner" aria-hidden="true"></span>
      <span>{{ batchProgressText }}</span>
    </div>

    <!-- 尚未上傳檔案時的拖曳上傳區塊 + 雲端共享歷史紀錄 -->
    <template v-if="!gpxData">
      <div
        :class="['dropzone', { dragging: isDragging && !isBusy, disabled: isBusy }]"
        @dragover.prevent="!isBusy && (isDragging = true)"
        @dragleave.prevent="isDragging = false"
        @drop.prevent="handleDrop"
      >
        <div class="dropzone-icon">🗺️</div>
        <h3>將 .gpx、.zip 圖文包或整個資料夾拖曳至此處</h3>
        <p>
          支援單檔、按住 Ctrl／Shift 多選檔案，或選擇／拖曳整個資料夾，自動篩選其中的 .gpx 與本工具匯出的 .zip 圖文包
        </p>
        <div class="dropzone-btns">
          <label :class="['btn-primary', { disabled: isBusy }]">
            選取 .gpx / .zip 檔案
            <input
              key="dropzone-gpx-multi-input"
              type="file"
              accept=".gpx,.zip"
              :multiple="true"
              :disabled="isBusy"
              hidden
              @change="handleFileInput"
            />
          </label>
          <label :class="['btn-folder-pick', { disabled: isBusy }]">
            選擇整個資料夾
            <input
              key="dropzone-folder-input"
              type="file"
              webkitdirectory
              directory
              :multiple="true"
              :disabled="isBusy"
              hidden
              @change="handleFolderInput"
            />
          </label>
          <button type="button" class="btn-draw-new" :disabled="isBusy" @click="startBlankDrawing">
            手繪新 GPX 路線
          </button>
        </div>
      </div>

      <!-- 初始畫面底部的雲端共享庫快覽 -->
      <section class="inline-history-section">
        <div class="inline-history-header">
          <div>
            <h2>雲端共享歷史紀錄</h2>
            <p>直接點選團隊已整理的 GPX 軌跡與現場照片紀錄</p>
          </div>
        </div>

        <div v-if="isCloudLoading && cloudRecords.length === 0" class="history-empty">
          正在讀取雲端紀錄...
        </div>
        <div v-else-if="cloudRecords.length === 0" class="history-empty">
          目前尚無雲端紀錄。上傳並整理好 GPX 後，點擊右側雲端按鈕儲存就會出現在這裡。
        </div>
        <div v-else class="inline-history-grid">
          <div
            v-for="rec in cloudRecords.slice(0, 6)"
            :key="rec.id"
            :class="['history-card', { disabled: isBusy }]"
            @click="!isBusy && loadCloudRecord(rec.id)"
          >
            <div class="history-card-top">
              <strong class="history-card-title">{{ rec.title }}</strong>
              <span class="author-tag">👤 {{ rec.author_name }}</span>
            </div>
            <p v-if="rec.description" class="history-card-desc">
              {{ rec.description }}
            </p>
            <div class="history-card-meta">
              <span>📏 {{ rec.distance_km }} km</span>
              <span>⬆️ +{{ rec.ascent_m }} m</span>
              <span>⬇️ -{{ rec.descent_m }} m</span>
              <span>📷 {{ rec.photo_count }} 張</span>
            </div>
            <div class="history-card-footer">
              <span class="history-time">{{ rec.updated_at || rec.created_at }}</span>
              <div class="history-card-btns">
                <button
                  v-if="!isGuest && rec.can_edit"
                  type="button"
                  class="history-edit-btn"
                  :disabled="isBusy"
                  @click.stop="openQuickEditCloudModal(rec)"
                >
                  編輯
                </button>
                <button
                  type="button"
                  class="history-download-btn"
                  :disabled="isBusy || downloadingCloudId === rec.id"
                  @click.stop="downloadCloudRecordGpx(rec)"
                >
                  {{ downloadingCloudId === rec.id ? '下載中...' : '下載' }}
                </button>
                <button
                  v-if="!isGuest && rec.can_edit"
                  type="button"
                  class="history-del-btn"
                  :disabled="isBusy"
                  @click.stop="deleteCloudRecord(rec)"
                >
                  {{ deletingCloudId === rec.id ? '刪除中...' : '刪除' }}
                </button>
              </div>
            </div>
          </div>
        </div>

        <div v-if="cloudRecords.length > 6" class="inline-history-more">
          <button type="button" class="btn-secondary" :disabled="isBusy" @click="openHistoryDrawer">
            查看全部 {{ cloudRecords.length }} 筆歷史紀錄 →
          </button>
        </div>
      </section>
    </template>

    <!-- 已載入 GPX 後的完整分析與編輯畫面 -->
    <template v-else>
      <!-- 1. 路線資訊摘要卡片 -->
      <section class="route-summary-card">
        <template v-if="!isEditingBasicInfo">
          <div class="route-title-row">
            <div class="route-title-main">
              <h2 class="route-name">{{ gpxData.name || '未命名路線' }}</h2>
              <span v-if="currentCloudRecord" class="route-badge">
                ☁️ 雲端紀錄・{{ currentCloudRecord.author_name }}（{{
                  currentCloudRecord.updated_at
                }}）
              </span>
            </div>
            <button
              type="button"
              class="btn-edit-basic"
              :disabled="isBusy"
              @click="startEditingBasicInfo"
            >
              ✏️ 編輯基本資訊
            </button>
          </div>

          <p v-if="gpxData.description" class="route-cloud-desc">
            {{ gpxData.description }}
          </p>
        </template>

        <div v-else class="basic-info-editor">
          <div class="basic-info-editor-header">
            <span class="basic-info-editor-title">✏️ 編輯路線基本資訊</span>
            <span v-if="currentCloudRecord" class="route-badge">
              ☁️ 雲端紀錄・{{ currentCloudRecord.author_name }}
            </span>
          </div>

          <div class="form-group">
            <div class="basic-info-label-row">
              <label for="gpx-basic-name-input">路線名稱 *</label>
              <span class="char-counter">{{ basicInfoDraftName.length }} / 100</span>
            </div>
            <input
              id="gpx-basic-name-input"
              v-model="basicInfoDraftName"
              type="text"
              class="text-input"
              maxlength="100"
              :disabled="isSavingBasicInfo"
              placeholder="輸入路線名稱（例如：2026/12/18 風美溪溪降完整軌跡）"
            />
          </div>

          <div class="form-group">
            <div class="basic-info-label-row">
              <label for="gpx-basic-desc-input">路線備註（選填：行程日期、水量、繩長建議、路況、撤退資訊等）</label>
              <span class="char-counter">{{ basicInfoDraftDescription.length }} / 1000</span>
            </div>
            <textarea
              id="gpx-basic-desc-input"
              v-model="basicInfoDraftDescription"
              rows="3"
              maxlength="1000"
              :disabled="isSavingBasicInfo"
              placeholder="記錄這次行程日期、水量狀況、固定點／繩長建議或撤退資訊..."
            ></textarea>
          </div>

          <div class="basic-info-editor-actions">
            <button
              type="button"
              class="btn-secondary"
              :disabled="isSavingBasicInfo"
              @click="cancelEditingBasicInfo"
            >
              取消
            </button>
            <template v-if="currentCloudRecord?.can_edit && !isGuest">
              <button
                type="button"
                class="btn-secondary"
                :disabled="isSavingBasicInfo"
                @click="applyBasicInfoLocal"
              >
                僅套用於本機
              </button>
              <button
                type="button"
                class="btn-primary"
                :disabled="isSavingBasicInfo"
                @click="saveBasicInfoToCloud"
              >
                {{ isSavingBasicInfo ? '更新雲端中...' : '☁️ 套用並更新雲端' }}
              </button>
            </template>
            <button
              v-else
              type="button"
              class="btn-primary"
              :disabled="isSavingBasicInfo"
              @click="applyBasicInfoLocal"
            >
              套用變更
            </button>
          </div>
        </div>

        <div class="stats-grid">
          <div class="stat-item">
            <span class="stat-label">總距離</span>
            <span class="stat-value"> {{ gpxData.stats.totalDistanceKm }} <small>km</small> </span>
          </div>
          <div class="stat-item">
            <span class="stat-label">總爬升</span>
            <span class="stat-value ascent">
              +{{ gpxData.stats.totalAscent }} <small>m</small>
            </span>
          </div>
          <div class="stat-item">
            <span class="stat-label">總下降</span>
            <span class="stat-value descent">
              -{{ gpxData.stats.totalDescent }} <small>m</small>
            </span>
          </div>
          <div class="stat-item">
            <span class="stat-label">最高 / 最低海拔</span>
            <span class="stat-value">
              {{ gpxData.stats.maxEle }} / {{ gpxData.stats.minEle }}
              <small>m</small>
            </span>
          </div>
          <div class="stat-item">
            <span class="stat-label">最大海拔落差</span>
            <span class="stat-value"> {{ gpxData.stats.eleDrop }} <small>m</small> </span>
          </div>
          <div class="stat-item">
            <span class="stat-label">GPX 紀錄點數</span>
            <span class="stat-value"> {{ gpxData.stats.pointCount }} <small>點</small> </span>
          </div>
        </div>
      </section>

      <!-- 軌跡編輯模式控制列 -->
      <section class="track-edit-bar">
        <div class="track-edit-top">
          <div class="track-edit-left">
            <button
              type="button"
              :class="['btn-edit-mode', { active: isEditingTrack }]"
              :disabled="isBusy"
              @click="toggleTrackEditMode"
            >
              {{ isEditingTrack ? '結束軌跡編輯' : '編輯／清理軌跡' }}
            </button>

            <label v-if="!isEditingTrack" :class="['btn-overlay-add', { disabled: isBusy }]">
              ＋ 疊加／合併 GPX
              <input
                key="overlay-gpx-multi-input"
                type="file"
                accept=".gpx,.zip"
                :multiple="true"
                hidden
                :disabled="isBusy"
                @change="handleOverlayFilesInput"
              />
            </label>

            <label v-if="!isEditingTrack" :class="['btn-overlay-folder', { disabled: isBusy }]">
              ＋ 疊加整個資料夾
              <input
                key="overlay-folder-input"
                type="file"
                webkitdirectory
                directory
                :multiple="true"
                hidden
                :disabled="isBusy"
                @change="handleOverlayFolderInput"
              />
            </label>

            <button
              v-if="!isEditingTrack"
              type="button"
              class="btn-overlay-draw"
              :disabled="isBusy"
              @click="startOverlayDrawing"
            >
              ＋ 手繪新軌跡
            </button>

            <button
              v-if="!isEditingTrack"
              type="button"
              class="btn-clear-gpx"
              :disabled="isBusy"
              @click="clearAllTracks"
            >
              清除 GPX
            </button>

            <div v-if="isEditingTrack" class="edit-tool-tabs">
              <button
                type="button"
                :class="['btn-sub-tool', { active: editTool === 'trim' }]"
                :disabled="isBusy || (gpxData?.points?.length || 0) < 3"
                @click="setEditTool('trim')"
              >
                ✂️ 剪除區間
              </button>
              <button
                type="button"
                :class="['btn-sub-tool', { active: editTool === 'extend-end' }]"
                :disabled="isBusy"
                @click="setEditTool('extend-end')"
              >
                ➕ {{ (gpxData?.points?.length || 0) === 0 ? '手繪起點／延伸' : '從終點延長' }}
              </button>
              <button
                type="button"
                :class="['btn-sub-tool', { active: editTool === 'extend-start' }]"
                :disabled="isBusy || (gpxData?.points?.length || 0) === 0"
                @click="setEditTool('extend-start')"
              >
                ➕ 從起點延長
              </button>
            </div>
          </div>

          <div v-if="isEditingTrack" class="track-edit-actions">
            <button
              type="button"
              class="btn-tool-action"
              :disabled="isBusy || trackHistory.length === 0"
              @click="undoTrackEdit"
            >
              ↩ 復原（{{ trackHistory.length }}）
            </button>
          </div>
        </div>

        <div v-if="isEditingTrack" class="track-edit-note">
          <template v-if="editTool === 'trim'">
            💡 修剪 GPX：
            {{
              trimIndices.length === 0
                ? '依序點擊地圖上要剪除的「起點」與「終點」。重疊或來回打結處因時間交錯可能留有殘線，建議放大地圖分次修剪。'
                : `已選取起點（第 ${trimIndices[0] + 1} 點），請再點擊地圖上的「終點」。`
            }}
          </template>
          <template v-else-if="editTool === 'extend-end'">
            <div class="draw-guide-steps">
              <div>
                <strong>步驟 1｜繪製軌跡：</strong>
                {{
                  (gpxData?.points?.length || 0) === 0
                    ? '在地圖上依序點擊畫出新路線（如撤退路線／支線，台灣範圍自動讀取 20m DTM 真實海拔；上方可改路線名稱，點錯可按「復原」）。'
                    : '點擊地圖任意位置即可從終點持續延伸路線（台灣範圍自動讀取 20m DTM 真實海拔，點錯可按「復原」）。'
                }}
              </div>
              <div>
                <strong>步驟 2｜結束繪製：</strong>完成軌跡後，按上方藍色「<strong>結束軌跡編輯</strong>」回到檢視模式。
              </div>
              <div>
                <strong>步驟 3｜安排點位資訊：</strong>再點擊地圖上的軌跡或下方高度圖，即可新增航點名稱、文字備註與照片（也能存雲端、匯出 GPX 或合併路線）。
              </div>
            </div>
          </template>
          <template v-else>
            <div class="draw-guide-steps">
              <div>
                <strong>步驟 1｜從起點往前延伸：</strong>點擊地圖任意位置即可從起點往前延伸路線（台灣範圍自動讀取 20m DTM 真實海拔，點錯可按「復原」）。
              </div>
              <div>
                <strong>步驟 2｜結束編輯並安排點位：</strong>完成後按上方「<strong>結束軌跡編輯</strong>」，即可點擊軌跡或高度圖新增點位文字與照片。
              </div>
            </div>
          </template>
        </div>
      </section>

      <!-- 多軌跡疊加比對與合併管理列（僅在有 2 條以上軌跡時顯示） -->
      <section v-if="overlayTracks.length > 0" class="multi-track-card">
        <div class="multi-track-header">
          <div class="multi-track-title-group">
            <h3>多軌跡疊加與合併（共 {{ unifiedTracks.length }} 條）</h3>
            <span class="multi-track-hint">
              每條軌跡皆可獨立勾選顯示或隱藏，下方也會為每條已勾選軌跡分別產生對應顏色的高度剖面圖；勾選 2 條以上即可合併
            </span>
          </div>
          <div class="multi-track-actions">
            <button
              type="button"
              class="btn-multi-sec"
              :disabled="isBusy"
              @click="toggleAllTracksVisibility"
            >
              {{ allTracksVisible ? '全部隱藏' : '全部顯示' }}
            </button>
            <button
              type="button"
              class="btn-multi-sec"
              :disabled="isBusy"
              @click="sortAllTracksByTime"
            >
              依時間自動排序
            </button>
            <button
              type="button"
              class="btn-multi-merge"
              :disabled="isBusy || checkedTrackCount < 2"
              @click="mergeVisibleTracksToMain"
            >
              合併已勾選軌跡（{{ checkedTrackCount }} 條）
            </button>
            <button
              type="button"
              class="btn-multi-clear"
              :disabled="isBusy"
              @click="clearAllTracks"
            >
              清空全部
            </button>
          </div>
        </div>

        <div class="multi-track-list">
          <div
            v-for="item in unifiedTracks"
            :key="item.key"
            :class="[
              'multi-track-row',
              { 'is-selected': item.isActive, muted: !item.visible, disabled: isBusy },
            ]"
            @click="!isBusy && selectTrackForInspection(item)"
          >
            <div class="multi-track-info">
              <input
                type="checkbox"
                class="track-vis-check"
                :checked="item.visible"
                :disabled="isBusy"
                :aria-label="`顯示或隱藏軌跡：${item.name}`"
                @click.stop
                @change="toggleTrackVisibility(item)"
              />
              <span class="track-color-dot" :style="{ backgroundColor: item.color }"></span>
              <span v-if="item.sourceLabel === '雲端'" class="source-mini-badge">雲端</span>
              <strong class="track-row-name">{{ item.name }}</strong>
              <span class="track-row-meta">
                {{ item.stats?.totalDistanceKm }} km · +{{ item.stats?.totalAscent }}m / -{{
                  item.stats?.totalDescent
                }}m
                <template v-if="item.startMs"> · {{ formatStartMs(item.startMs) }}</template>
              </span>
            </div>

            <div class="track-row-btns" @click.stop>
              <span v-if="item.isActive" class="track-inspect-tag">編輯／摘要中</span>
              <button
                type="button"
                class="btn-row-mini"
                title="縮放地圖至此軌跡"
                :disabled="isBusy"
                @click="focusUnifiedTrack(item)"
              >
                定位
              </button>
              <button
                type="button"
                class="btn-row-mini danger"
                :disabled="isBusy"
                @click="removeUnifiedTrack(item.listIndex)"
              >
                移除
              </button>
            </div>
          </div>
        </div>
      </section>

      <!-- 2. 平面等高線路線圖 -->
      <RouteMap
        ref="routeMapRef"
        :points="gpxData.points"
        :waypoints="gpxData.waypoints"
        :annotations="annotations"
        :overlay-tracks="overlayTracks"
        :show-main-track="mainTrackVisible"
        :main-track-color="mainTrackColor"
        :main-track-name="gpxData.name"
        :focused-point-index="focusedPointIndex"
        :is-editing-track="isEditingTrack"
        :edit-tool="editTool"
        :trim-range="trimIndices"
        @select-point="handleSelectPoint"
        @select-overlay-point="handleSelectOverlayPoint"
        @select-trim-point="handleSelectTrimPoint"
        @extend-track="handleExtendTrack"
        @view-annotation="openAnnotationDetail"
        @view-waypoint="openWaypointDetail"
        @delete-annotation="removeAnnotation"
      />

      <!-- 3. 高度落差剖面圖（多檔時依勾選軌跡分別產生並清楚標註名稱與顏色） -->
      <div v-if="visibleChartTracks.length > 0" class="elevation-charts-stack">
        <ElevationChart
          v-for="chartItem in visibleChartTracks"
          :key="chartItem.key"
          :points="chartItem.points"
          :waypoints="chartItem.waypoints"
          :annotations="chartItem.annotations"
          :track-name="chartItem.name"
          :track-color="chartItem.color"
          :track-stats="chartItem.statsText"
          :focused-point-index="chartItem.isActive ? focusedPointIndex : null"
          @select-point="(pt) => handleChartSelectPoint(chartItem, pt)"
          @view-annotation="(note) => handleChartViewAnnotation(chartItem, note)"
          @view-waypoint="(wpt) => handleChartViewWaypoint(chartItem, wpt)"
        />
      </div>
      <div v-else class="charts-empty-card">
        目前所有軌跡皆已隱藏，請在上方清單勾選欲檢視的 GPX 以顯示對應高度剖面圖。
      </div>
    </template>

    <!-- 底部浮動通知（自動消失，不占用版面） -->
    <Transition name="toast-slide">
      <div v-if="toastMessage" class="bottom-toast" role="status" aria-live="polite">
        <span class="toast-text">✅ {{ toastMessage }}</span>
        <button type="button" class="toast-close" aria-label="關閉通知" @click="clearToast">
          ✕
        </button>
      </div>
    </Transition>

    <!-- 側滑抽屜：雲端共享歷史紀錄清單 -->
    <div v-if="isHistoryOpen" class="drawer-backdrop" @mousedown.self="isHistoryOpen = false">
      <div class="history-drawer">
        <div class="drawer-header">
          <div>
            <h3>共享歷史紀錄</h3>
            <p class="drawer-sub">所有會員共享瀏覽，原上傳者與管理者可修改或刪除</p>
          </div>
          <button class="btn-close" @click="isHistoryOpen = false">✕</button>
        </div>

        <div class="drawer-controls">
          <input
            v-model="historySearch"
            type="text"
            class="text-input"
            placeholder="搜尋路線名稱、備註或上傳者..."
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
          <div v-if="isCloudLoading && cloudRecords.length === 0" class="history-empty">
            讀取歷史紀錄中...
          </div>
          <div v-else-if="filteredCloudRecords.length === 0" class="history-empty">
            找不到符合條件的歷史紀錄
          </div>

          <div
            v-for="rec in filteredCloudRecords"
            :key="rec.id"
            :class="[
              'history-card',
              { active: currentCloudRecord?.id === rec.id, disabled: isBusy },
            ]"
            @click="!isBusy && loadCloudRecord(rec.id)"
          >
            <div class="history-card-top">
              <div class="history-title-wrap">
                <strong class="history-card-title">{{ rec.title }}</strong>
                <span v-if="currentCloudRecord?.id === rec.id" class="active-pill"> 檢視中 </span>
              </div>
              <span class="author-tag">👤 {{ rec.author_name }}</span>
            </div>

            <p v-if="rec.description" class="history-card-desc">
              {{ rec.description }}
            </p>

            <div class="history-card-meta">
              <span>📏 {{ rec.distance_km }} km</span>
              <span>⬆️ +{{ rec.ascent_m }} m</span>
              <span>⬇️ -{{ rec.descent_m }} m</span>
              <span>📷 {{ rec.photo_count }} 張照片</span>
            </div>

            <div class="history-card-footer">
              <span class="history-time">{{ rec.updated_at || rec.created_at }}</span>
              <div class="history-card-btns">
                <button
                  type="button"
                  class="history-load-btn"
                  :disabled="isBusy"
                  @click.stop="loadCloudRecord(rec.id)"
                >
                  載入
                </button>
                <button
                  v-if="gpxData && currentCloudRecord?.id !== rec.id"
                  type="button"
                  class="history-overlay-btn"
                  :disabled="isBusy"
                  @click.stop="overlayCloudRecord(rec)"
                >
                  疊加比對
                </button>
                <button
                  v-if="!isGuest && rec.can_edit"
                  type="button"
                  class="history-edit-btn"
                  :disabled="isBusy"
                  @click.stop="openQuickEditCloudModal(rec)"
                >
                  編輯
                </button>
                <button
                  type="button"
                  class="history-download-btn"
                  :disabled="isBusy || downloadingCloudId === rec.id"
                  @click.stop="downloadCloudRecordGpx(rec)"
                >
                  {{ downloadingCloudId === rec.id ? '下載中...' : '下載' }}
                </button>
                <button
                  v-if="!isGuest && rec.can_edit"
                  type="button"
                  class="history-del-btn"
                  :disabled="isBusy"
                  @click.stop="deleteCloudRecord(rec)"
                >
                  {{ deletingCloudId === rec.id ? '刪除中...' : '刪除' }}
                </button>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>

    <!-- 儲存至雲端彈窗 -->
    <div
      v-if="!isGuest && isSaveModalOpen"
      class="modal-backdrop"
      @mousedown.self="!isSavingCloud && (isSaveModalOpen = false)"
    >
      <div class="modal-card">
        <div class="modal-header">
          <h3>☁️ 儲存到雲端共享庫</h3>
          <button class="btn-close" :disabled="isSavingCloud" @click="isSaveModalOpen = false">
            ✕
          </button>
        </div>

        <div class="cloud-summary-box">
          <span>📏 {{ gpxData?.stats?.totalDistanceKm }} km</span>
          <span>⬆️ +{{ gpxData?.stats?.totalAscent }} m</span>
          <span>⬇️ -{{ gpxData?.stats?.totalDescent }} m</span>
          <span>📷 共 {{ totalPhotoCount }} 張照片（將自動壓縮為 WebP 省空間）</span>
        </div>

        <div v-if="currentCloudRecord?.can_edit" class="form-group">
          <label>儲存方式</label>
          <div class="save-mode-group">
            <label class="radio-option">
              <input v-model="saveMode" type="radio" value="update" :disabled="isSavingCloud" />
              <span>覆蓋更新「{{ currentCloudRecord.title }}」</span>
            </label>
            <label class="radio-option">
              <input v-model="saveMode" type="radio" value="create" :disabled="isSavingCloud" />
              <span>另存為一筆新紀錄</span>
            </label>
          </div>
        </div>

        <div class="form-group">
          <label>路線名稱 *</label>
          <input
            v-model="saveTitle"
            type="text"
            class="text-input"
            maxlength="100"
            :disabled="isSavingCloud"
            placeholder="例如：2026/12/18 風美溪溪降完整軌跡"
          />
        </div>

        <div class="form-group">
          <label>路線備註（選填：水量、繩長建議、路況等）</label>
          <textarea
            v-model="saveDescription"
            rows="3"
            maxlength="1000"
            :disabled="isSavingCloud"
            placeholder="簡單記錄這次行程日期、水量狀況或撤退資訊..."
          ></textarea>
        </div>

        <div v-if="saveProgressText" class="progress-banner">⏳ {{ saveProgressText }}</div>

        <div class="modal-footer">
          <button class="btn-secondary" :disabled="isSavingCloud" @click="isSaveModalOpen = false">
            取消
          </button>
          <button class="btn-primary" :disabled="isSavingCloud" @click="submitCloudSave">
            {{
              isSavingCloud
                ? '上傳中...'
                : saveMode === 'update' && currentCloudRecord?.can_edit
                  ? '確認覆蓋更新'
                  : '確認儲存上傳'
            }}
          </button>
        </div>
      </div>
    </div>

    <!-- 點擊後跳出的「新增文字與多張照片資訊」彈窗 -->
    <div
      v-if="isModalOpen && selectedPoint"
      class="modal-backdrop"
      @mousedown.self="isModalOpen = false"
    >
      <div class="modal-card">
        <div class="modal-header">
          <h3>新增點位資訊</h3>
          <button class="btn-close" @click="isModalOpen = false">✕</button>
        </div>

        <div class="coord-panel">
          <div class="coord-row">
            <span class="coord-label">WGS84 經緯度</span>
            <code class="coord-value">
              {{ selectedPoint.lat.toFixed(6) }},
              {{ selectedPoint.lon.toFixed(6) }}
            </code>
          </div>
          <div v-if="selectedTwd97" class="coord-row">
            <span class="coord-label">TWD97 二度分帶</span>
            <code class="coord-value"> X: {{ selectedTwd97.x }} , Y: {{ selectedTwd97.y }} </code>
          </div>
          <div class="coord-sub-row">
            <span
              >參考里程：<strong>{{ selectedPoint.distanceKm }} km</strong></span
            >
            <span
              >參考海拔：<strong>{{ selectedPoint.ele }} m</strong></span
            >
          </div>
        </div>

        <div class="form-group">
          <label>點位名稱（選填）</label>
          <input
            v-model="noteName"
            type="text"
            class="text-input"
            placeholder="例如：第一垂降點、拉繩橫渡處、水源營地..."
          />
        </div>

        <div class="form-group">
          <label>文字紀錄（地形描述、繩長需求、撤退路線等）</label>
          <textarea
            v-model="noteText"
            rows="3"
            placeholder="例如：15米瀑布垂降，左岸有樹幹可做自然固定點..."
          ></textarea>
        </div>

        <div class="form-group">
          <div class="upload-label-row">
            <label>現場照片（選填，可上傳多張）</label>
            <span v-if="noteImages.length > 0" class="photo-count-badge">
              已選 {{ noteImages.length }} 張
            </span>
          </div>

          <label
            :class="['photo-dropzone', { dragging: isPhotoDragging }]"
            @dragover.prevent="isPhotoDragging = true"
            @dragleave.prevent="isPhotoDragging = false"
            @drop.prevent="handlePhotoDrop"
          >
            <input
              key="modal-photo-input"
              type="file"
              accept="image/*,.heic,.heif"
              multiple
              hidden
              @change="handleNoteImagesChange"
            />
            <svg
              class="upload-svg-icon"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              stroke-width="1.8"
              stroke-linecap="round"
              stroke-linejoin="round"
            >
              <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
              <polyline points="17 8 12 3 7 8" />
              <line x1="12" y1="3" x2="12" y2="15" />
            </svg>
            <span class="photo-dropzone-title">
              {{ modalPhotoProgressText || (isProcessing ? '⏳ 正在處理與轉換照片...' : '點擊選擇照片，或將多張圖片拖曳至此') }}
            </span>
            <span class="photo-dropzone-sub">
              支援 JPG、PNG、WEBP、iPhone HEIC，可分次持續加入（手機建議每次選 20～30 張，按「✓」後請稍候轉檔）
            </span>
          </label>

          <div v-if="noteImages.length > 0" class="thumb-grid">
            <div v-for="(imgUrl, idx) in noteImages" :key="idx" class="thumb-item">
              <img
                :src="imgUrl"
                :alt="`預覽照片 ${idx + 1}`"
                @click="openLightbox(noteImages, idx)"
              />
              <button
                type="button"
                class="thumb-remove-btn"
                title="移除此照片"
                @click.stop="removeDraftImage(idx)"
              >
                ✕
              </button>
            </div>
          </div>
        </div>

        <div class="modal-footer">
          <button class="btn-secondary" @click="isModalOpen = false">取消</button>
          <button class="btn-primary" @click="saveAnnotation">儲存資訊</button>
        </div>
      </div>
    </div>

    <!-- 點擊既有航點或標註後跳出的「點位詳情 / 編輯 / 刪除」彈窗 -->
    <div v-if="viewingItem" class="modal-backdrop" @mousedown.self="closeAnnotationDetail">
      <div class="modal-card detail-modal-card">
        <div class="modal-header">
          <div class="modal-title-group">
            <span
              :class="['type-badge', viewingTarget.type === 'waypoint' ? 'waypoint' : 'annotation']"
            >
              {{ viewingTarget.type === 'waypoint' ? 'GPX 原始航點' : '自訂標註' }}
            </span>
            <h3>{{ isEditing ? '編輯點位資訊' : '點位資訊詳情' }}</h3>
          </div>
          <button class="btn-close" @click="closeAnnotationDetail">✕</button>
        </div>

        <div class="coord-panel">
          <div class="coord-row">
            <span class="coord-label">WGS84 經緯度</span>
            <code class="coord-value">
              {{ viewingItem.lat.toFixed(6) }}, {{ viewingItem.lon.toFixed(6) }}
            </code>
          </div>
          <div v-if="viewingTwd97" class="coord-row">
            <span class="coord-label">TWD97 二度分帶</span>
            <code class="coord-value"> X: {{ viewingTwd97.x }} , Y: {{ viewingTwd97.y }} </code>
          </div>
          <div v-if="viewingItem.takenAt" class="coord-row">
            <span class="coord-label">時間資訊</span>
            <code class="coord-value">{{ viewingItem.takenAt }}</code>
          </div>
          <div class="coord-sub-row">
            <span
              >參考里程：<strong>{{ viewingItem.distanceKm }} km</strong></span
            >
            <span
              >參考海拔：<strong>{{ viewingItem.ele }} m</strong></span
            >
          </div>
        </div>

        <!-- 檢視模式 -->
        <template v-if="!isEditing">
          <div v-if="viewingItem.name" class="detail-point-name">
            {{ viewingItem.name }}
          </div>

          <p v-if="viewingItem.text" class="detail-note-text">
            {{ viewingItem.text }}
          </p>
          <p
            v-else-if="!viewingItem.images || viewingItem.images.length === 0"
            class="detail-empty-tip"
          >
            此點位尚無文字說明或照片，點擊下方「編輯資訊／照片」即可補充。
          </p>

          <div
            v-if="viewingItem.images && viewingItem.images.length > 0"
            class="detail-gallery-block"
          >
            <div class="gallery-header">
              <span>現場照片（共 {{ viewingItem.images.length }} 張）</span>
              <span class="gallery-tip">點擊照片可放大檢視</span>
            </div>
            <div :class="['detail-gallery-grid', { single: viewingItem.images.length === 1 }]">
              <div
                v-for="(imgUrl, idx) in viewingItem.images"
                :key="idx"
                class="detail-gallery-item"
                @click="openLightbox(viewingItem.images, idx)"
              >
                <img :src="imgUrl" :alt="`點位現場照片 ${idx + 1}`" />
              </div>
            </div>
          </div>

          <div class="modal-footer delete-footer">
            <template v-if="!isConfirmingDelete">
              <button class="btn-danger-outline" @click="isConfirmingDelete = true">
                刪除點位
              </button>
              <button class="btn-edit-outline" @click="startEditing">✏️ 編輯資訊 / 照片</button>
              <button class="btn-secondary" @click="closeAnnotationDetail">關閉</button>
            </template>
            <template v-else>
              <span class="confirm-warn">確定要刪除此點位嗎？</span>
              <button class="btn-secondary" @click="isConfirmingDelete = false">取消</button>
              <button class="btn-danger" @click="removeViewingPoint">確認刪除</button>
            </template>
          </div>
        </template>

        <!-- 編輯模式 -->
        <template v-else>
          <div class="form-group">
            <label>點位名稱</label>
            <input
              v-model="editName"
              type="text"
              class="text-input"
              placeholder="輸入航點或標註名稱..."
            />
          </div>

          <div class="form-group">
            <label>文字紀錄（地形描述、繩長需求、撤退路線等）</label>
            <textarea
              v-model="editText"
              rows="3"
              placeholder="輸入詳細地形說明或注意事項..."
            ></textarea>
          </div>

          <div class="point-meta-edit-grid">
            <div class="form-group">
              <label>參考海拔（m，選填）</label>
              <input
                v-model="editEle"
                type="number"
                step="0.1"
                class="text-input"
                placeholder="例如：1250"
              />
            </div>

            <div class="form-group">
              <label>時間資訊（選填）</label>
              <input
                v-model="editTakenAt"
                type="text"
                class="text-input"
                maxlength="60"
                placeholder="例如：2026-12-24 09:30"
              />
            </div>
          </div>

          <div class="form-group">
            <div class="upload-label-row">
              <label>現場照片（可新增或移除）</label>
              <span v-if="editImages.length > 0" class="photo-count-badge">
                共 {{ editImages.length }} 張
              </span>
            </div>

            <label
              :class="['photo-dropzone', { dragging: isEditPhotoDragging }]"
              @dragover.prevent="isEditPhotoDragging = true"
              @dragleave.prevent="isEditPhotoDragging = false"
              @drop.prevent="handleEditPhotoDrop"
            >
              <input
                key="edit-modal-photo-input"
                type="file"
                accept="image/*,.heic,.heif"
                multiple
                hidden
                :disabled="isProcessing"
                @change="handleEditImagesChange"
              />
              <span class="photo-dropzone-title">
                {{ modalPhotoProgressText || (isProcessing ? '⏳ 正在處理與轉換照片...' : '點擊新增照片，或將圖片拖曳至此') }}
              </span>
              <span class="photo-dropzone-sub">
                支援 JPG、PNG、WEBP、iPhone HEIC，可分次補加（手機建議每次選 20～30 張，按「✓」後請稍候轉檔）
              </span>
            </label>

            <div v-if="editImages.length > 0" class="thumb-grid">
              <div v-for="(imgUrl, idx) in editImages" :key="idx" class="thumb-item">
                <img
                  :src="imgUrl"
                  :alt="`編輯照片 ${idx + 1}`"
                  @click="openLightbox(editImages, idx)"
                />
                <button
                  type="button"
                  class="thumb-remove-btn"
                  title="移除此照片"
                  @click.stop="removeEditImage(idx)"
                >
                  ✕
                </button>
              </div>
            </div>
          </div>

          <div class="modal-footer">
            <button class="btn-secondary" :disabled="isProcessing" @click="cancelEditing">
              取消編輯
            </button>
            <button class="btn-primary" :disabled="isProcessing" @click="saveEdit">儲存變更</button>
          </div>
        </template>
      </div>
    </div>

    <!-- 全螢幕照片放大檢視燈箱 -->
    <div v-if="lightboxImages.length > 0" class="lightbox-backdrop" @mousedown.self="closeLightbox">
      <button type="button" class="lightbox-close" title="關閉預覽" @click="closeLightbox">
        ✕
      </button>

      <button
        v-if="lightboxImages.length > 1"
        type="button"
        class="lightbox-nav prev"
        title="上一張"
        @click.stop="prevLightboxImage"
      >
        ‹
      </button>

      <div class="lightbox-content">
        <img :src="lightboxImages[lightboxIndex]" alt="照片放大檢視" class="lightbox-img" />
        <div class="lightbox-counter">{{ lightboxIndex + 1 }} / {{ lightboxImages.length }}</div>
      </div>

      <button
        v-if="lightboxImages.length > 1"
        type="button"
        class="lightbox-nav next"
        title="下一張"
        @click.stop="nextLightboxImage"
      >
        ›
      </button>
    </div>

    <!-- 批次匯入照片前小提醒彈窗（含 iPhone 大量選取說明） -->
    <Teleport to="body">
      <div
        v-if="showPhotoTipModal"
        class="modal-backdrop photo-tip-backdrop"
        @mousedown.self="showPhotoTipModal = false"
      >
        <div class="modal-card photo-tip-card" role="dialog" aria-modal="true" aria-labelledby="gpx-photo-tip-title">
          <div class="modal-header">
            <h3 id="gpx-photo-tip-title">📷 批次匯入照片小提醒</h3>
            <button type="button" class="btn-close" @click="showPhotoTipModal = false">✕</button>
          </div>

          <ul class="photo-tip-list">
            <li>
              <strong>手機／iPhone 選取大量照片時</strong>：在相簿按下右上角「<strong>✓</strong>」後，手機會先在背景下載並轉換格式，畫面可能停留數十秒沒有動靜，<strong>屬正常處理中，請耐心等候、切勿重複點擊「✓」</strong>。
            </li>
            <li>
              <strong>建議分批選取（每次約 20～30 張）</strong>：轉檔速度最快、最不易造成手機網頁閃退，匯入完成後隨時可再次點選補加。
            </li>
            <li>
              <strong>拍照記得開啟定位（GPS）並使用原圖</strong>：系統會自動讀取 EXIF 座標釘在軌跡上（經通訊軟體壓縮傳送的照片常會遺失 GPS 資訊）。
            </li>
          </ul>

          <label class="photo-tip-dismiss">
            <input v-model="dontShowPhotoTipAgain" type="checkbox" />
            <span>我知道了，之後不再顯示此提醒</span>
          </label>

          <div class="modal-footer">
            <button type="button" class="btn-secondary" @click="showPhotoTipModal = false">
              取消
            </button>
            <label
              for="gpx-batch-photo-file-input"
              class="btn-primary photo-tip-pick-btn"
              @click="confirmPhotoPickTip"
            >
              選擇照片開始匯入
            </label>
          </div>
        </div>
      </div>
    </Teleport>

    <!-- 雲端共享紀錄快速編輯基本資訊彈窗 -->
    <Teleport to="body">
      <div
        v-if="!isGuest && quickEditRecord"
        class="modal-backdrop quick-edit-backdrop"
        @mousedown.self="closeQuickEditCloudModal"
      >
        <div
          class="modal-card"
          role="dialog"
          aria-modal="true"
          aria-labelledby="gpx-quick-edit-title"
        >
          <div class="modal-header">
            <h3 id="gpx-quick-edit-title">✏️ 編輯路線基本資訊</h3>
            <button
              type="button"
              class="btn-close"
              :disabled="isSavingQuickEdit"
              @click="closeQuickEditCloudModal"
            >
              ✕
            </button>
          </div>

          <div class="cloud-summary-box">
            <span>📏 {{ quickEditRecord.distance_km }} km</span>
            <span>⬆️ +{{ quickEditRecord.ascent_m }} m</span>
            <span>⬇️ -{{ quickEditRecord.descent_m }} m</span>
            <span>📷 {{ quickEditRecord.photo_count }} 張照片</span>
          </div>

          <div class="form-group">
            <div class="basic-info-label-row">
              <label for="gpx-quick-edit-name">路線名稱 *</label>
              <span class="char-counter">{{ quickEditTitle.length }} / 100</span>
            </div>
            <input
              id="gpx-quick-edit-name"
              v-model="quickEditTitle"
              type="text"
              class="text-input"
              maxlength="100"
              :disabled="isSavingQuickEdit"
              placeholder="例如：2026/12/18 風美溪溪降完整軌跡"
            />
          </div>

          <div class="form-group">
            <div class="basic-info-label-row">
              <label for="gpx-quick-edit-desc">路線備註（選填：行程日期、水量、繩長建議、路況等）</label>
              <span class="char-counter">{{ quickEditDescription.length }} / 1000</span>
            </div>
            <textarea
              id="gpx-quick-edit-desc"
              v-model="quickEditDescription"
              rows="4"
              maxlength="1000"
              :disabled="isSavingQuickEdit"
              placeholder="記錄這次行程日期、水量狀況、固定點／繩長建議或撤退資訊..."
            ></textarea>
          </div>

          <div class="modal-footer">
            <button
              type="button"
              class="btn-secondary"
              :disabled="isSavingQuickEdit"
              @click="closeQuickEditCloudModal"
            >
              取消
            </button>
            <button
              type="button"
              class="btn-primary"
              :disabled="isSavingQuickEdit"
              @click="submitQuickEditCloud"
            >
              {{ isSavingQuickEdit ? '更新中...' : '儲存變更' }}
            </button>
          </div>
        </div>
      </div>
    </Teleport>
  </div>
</template>

<style scoped>
.page-container {
  max-width: 1120px;
  margin: 0 auto;
  padding: 24px;
  display: flex;
  flex-direction: column;
  gap: 20px;
}

.page-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
}

.page-title {
  font-size: 1.4rem;
  font-weight: 700;
  color: #0f172a;
}

/* 右側固定垂直置中功能列 */
.floating-toolbar {
  position: fixed;
  right: 20px;
  top: 50%;
  transform: translateY(-50%);
  z-index: 1100;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
  padding: 10px 8px;
  background-color: rgba(255, 255, 255, 0.94);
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
  border: none;
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  transition: all 0.18s ease;
  box-sizing: border-box;
}

.toolbar-icon {
  width: 20px;
  height: 20px;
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
  line-height: 18px;
  text-align: center;
  border: 2px solid #ffffff;
  box-sizing: border-box;
}

.mobile-label {
  display: none;
}

.toolbar-history {
  background-color: #f1f5f9;
  color: #0f172a;
  border: 1px solid #cbd5e1;
}

.toolbar-history:hover {
  background-color: #e2e8f0;
  transform: scale(1.06);
}

.toolbar-upload {
  background-color: #0284c7;
  color: #ffffff;
}

.toolbar-upload:hover {
  background-color: #0369a1;
  transform: scale(1.06);
}

.toolbar-cloud {
  background-color: #4f46e5;
  color: #ffffff;
}

.toolbar-cloud:hover:not(:disabled) {
  background-color: #4338ca;
  transform: scale(1.06);
}

.toolbar-photo {
  background-color: #ea580c;
  color: #ffffff;
}

.toolbar-photo:hover:not(.disabled) {
  background-color: #c2410c;
  transform: scale(1.06);
}

.toolbar-gpx {
  background-color: #ffffff;
  color: #047857;
  border: 1.5px solid #10b981;
}

.toolbar-gpx:hover:not(:disabled) {
  background-color: #ecfdf5;
  transform: scale(1.06);
}

.toolbar-zip {
  background-color: #059669;
  color: #ffffff;
}

.toolbar-zip:hover:not(:disabled) {
  background-color: #047857;
  transform: scale(1.06);
}

.toolbar-btn:disabled,
.toolbar-btn.disabled {
  opacity: 0.55;
  cursor: not-allowed;
}

.toolbar-tooltip {
  position: absolute;
  right: calc(100% + 14px);
  top: 50%;
  transform: translateY(-50%) translateX(6px);
  background-color: #0f172a;
  color: #ffffff;
  font-size: 0.82rem;
  font-weight: 600;
  padding: 6px 12px;
  border-radius: 8px;
  white-space: nowrap;
  pointer-events: none;
  opacity: 0;
  visibility: hidden;
  box-shadow: 0 4px 12px rgba(15, 23, 42, 0.2);
  transition:
    opacity 0.16s ease,
    transform 0.16s ease,
    visibility 0.16s ease;
}

.toolbar-tooltip::after {
  content: '';
  position: absolute;
  left: 100%;
  top: 50%;
  transform: translateY(-50%);
  border: 6px solid transparent;
  border-left-color: #0f172a;
}

.toolbar-btn:hover .toolbar-tooltip {
  opacity: 1;
  visibility: visible;
  transform: translateY(-50%) translateX(0);
}

/* 底部浮動通知（Toast） */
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

.btn-primary {
  background-color: #0284c7;
  color: #ffffff;
  border: none;
  padding: 9px 16px;
  border-radius: 8px;
  font-size: 0.9rem;
  font-weight: 600;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  transition: background-color 0.15s;
}

.btn-primary:hover:not(:disabled) {
  background-color: #0369a1;
}

.btn-primary:disabled,
.btn-secondary:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.btn-secondary {
  background-color: #ffffff;
  color: #334155;
  border: 1px solid #cbd5e1;
  padding: 9px 16px;
  border-radius: 8px;
  font-size: 0.9rem;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.15s;
}

.btn-secondary:hover:not(:disabled) {
  background-color: #f1f5f9;
  border-color: #94a3b8;
}

.error-banner {
  background-color: #fef2f2;
  border: 1px solid #fecaca;
  color: #b91c1c;
  padding: 12px 16px;
  border-radius: 8px;
  font-size: 0.9rem;
}

.progress-banner {
  position: sticky;
  top: 12px;
  z-index: 1250;
  display: flex;
  align-items: center;
  gap: 10px;
  background-color: #f0f9ff;
  border: 1px solid #7dd3fc;
  color: #0369a1;
  padding: 12px 16px;
  border-radius: 10px;
  font-size: 0.9rem;
  font-weight: 600;
  box-shadow: 0 8px 20px rgba(2, 132, 199, 0.16);
}

.progress-spinner {
  width: 16px;
  height: 16px;
  border-radius: 999px;
  border: 2.5px solid #bae6fd;
  border-top-color: #0284c7;
  flex-shrink: 0;
  animation: gpx-spin 0.8s linear infinite;
}

@keyframes gpx-spin {
  to {
    transform: rotate(360deg);
  }
}

.dropzone {
  background-color: #ffffff;
  border: 2px dashed #cbd5e1;
  border-radius: 14px;
  padding: 48px 24px;
  text-align: center;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
  transition: all 0.2s;
}

.dropzone.dragging {
  border-color: #0284c7;
  background-color: #f0f9ff;
}

.dropzone-icon {
  font-size: 2.5rem;
}

.dropzone h3 {
  font-size: 1.15rem;
  color: #0f172a;
}

.dropzone p {
  font-size: 0.9rem;
  color: #64748b;
}

.dropzone-btns {
  margin-top: 8px;
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 12px;
}

/* 初始頁近期共享紀錄區塊 */
.inline-history-section {
  background-color: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 14px;
  padding: 20px;
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.inline-history-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}

.inline-history-header h2 {
  margin: 0;
  font-size: 1.05rem;
  color: #0f172a;
}

.inline-history-header p {
  margin: 4px 0 0;
  font-size: 0.84rem;
  color: #64748b;
}

.inline-history-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(280px, 1fr));
  gap: 12px;
}

.inline-history-more {
  display: flex;
  justify-content: center;
}

/* 歷史紀錄卡片（共用：初始頁與側滑抽屜） */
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

.history-download-btn {
  padding: 4px 10px;
  border-radius: 6px;
  border: 1px solid #bae6fd;
  background-color: #f0f9ff;
  color: #0369a1;
  font-size: 0.78rem;
  font-weight: 600;
  cursor: pointer;
}

.history-download-btn:hover:not(:disabled) {
  background-color: #e0f2fe;
}

.history-download-btn:disabled {
  opacity: 0.6;
  cursor: not-allowed;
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

.history-empty {
  text-align: center;
  padding: 28px 16px;
  font-size: 0.88rem;
  color: #94a3b8;
}

/* 側滑抽屜樣式 */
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

/* 儲存雲端彈窗內部 */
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

/* 路線摘要卡片 */
.route-summary-card {
  background-color: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  padding: 20px;
  box-shadow: 0 1px 3px rgba(15, 23, 42, 0.04);
}

.route-title-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
  margin-bottom: 12px;
}

.route-badge {
  background-color: #eef2ff;
  color: #4338ca;
  font-size: 0.76rem;
  font-weight: 700;
  padding: 3px 9px;
  border-radius: 999px;
}

.route-name {
  font-size: 1.15rem;
  font-weight: 700;
  color: #0f172a;
}

.route-cloud-desc {
  margin: 0 0 14px;
  font-size: 0.86rem;
  color: #475569;
  background-color: #f8fafc;
  padding: 8px 12px;
  border-radius: 8px;
  border-left: 3px solid #6366f1;
  white-space: pre-wrap;
}

.stats-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  gap: 14px;
}

.stat-item {
  background-color: #f8fafc;
  border: 1px solid #f1f5f9;
  border-radius: 8px;
  padding: 12px 14px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.stat-label {
  font-size: 0.8rem;
  color: #64748b;
}

.stat-value {
  font-size: 1.25rem;
  font-weight: 700;
  color: #0f172a;
}

.stat-value small {
  font-size: 0.8rem;
  font-weight: 500;
  color: #64748b;
}

.stat-value.ascent {
  color: #059669;
}

.stat-value.descent {
  color: #ea580c;
}

/* 彈窗樣式 */
.modal-backdrop {
  position: fixed;
  inset: 0;
  background-color: rgba(15, 23, 42, 0.45);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 16px;
  z-index: 1700;
}

.modal-card {
  background-color: #ffffff;
  width: 100%;
  max-width: 520px;
  max-height: 90vh;
  overflow-y: auto;
  border-radius: 14px;
  padding: 22px;
  box-shadow: 0 20px 25px -5px rgba(15, 23, 42, 0.15);
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.detail-modal-card {
  max-width: 560px;
}

.modal-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.modal-title-group {
  display: flex;
  align-items: center;
  gap: 8px;
}

.type-badge {
  font-size: 0.72rem;
  font-weight: 700;
  padding: 2px 8px;
  border-radius: 999px;
  white-space: nowrap;
}

.type-badge.waypoint {
  background-color: #dbeafe;
  color: #1d4ed8;
}

.type-badge.annotation {
  background-color: #ffedd5;
  color: #c2410c;
}

.modal-header h3 {
  font-size: 1.1rem;
  color: #0f172a;
}

.btn-close {
  background: none;
  border: none;
  font-size: 1.1rem;
  color: #64748b;
  cursor: pointer;
}

.coord-panel {
  background-color: #f0f9ff;
  border: 1px solid #bae6fd;
  border-radius: 10px;
  padding: 12px 14px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.coord-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
}

.coord-label {
  font-size: 0.82rem;
  font-weight: 600;
  color: #0369a1;
}

.coord-value {
  font-size: 0.88rem;
  font-weight: 700;
  color: #0f172a;
  background-color: #ffffff;
  padding: 3px 8px;
  border-radius: 6px;
  border: 1px solid #e0f2fe;
}

.coord-sub-row {
  display: flex;
  gap: 16px;
  padding-top: 6px;
  border-top: 1px dashed #bae6fd;
  font-size: 0.82rem;
  color: #0369a1;
}

.form-group {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.form-group label {
  font-size: 0.85rem;
  font-weight: 600;
  color: #334155;
}

.text-input {
  width: 100%;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  padding: 9px 10px;
  font-size: 0.9rem;
  font-family: inherit;
  color: #0f172a;
  box-sizing: border-box;
}

.text-input:focus {
  outline: none;
  border-color: #0284c7;
}

textarea {
  width: 100%;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  padding: 10px;
  font-size: 0.9rem;
  font-family: inherit;
  resize: vertical;
  box-sizing: border-box;
}

textarea:focus {
  outline: none;
  border-color: #0284c7;
}

.upload-label-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.photo-count-badge {
  background-color: #e0f2fe;
  color: #0369a1;
  font-size: 0.78rem;
  font-weight: 700;
  padding: 2px 9px;
  border-radius: 999px;
}

.photo-dropzone {
  border: 1.8px dashed #cbd5e1;
  border-radius: 10px;
  background-color: #f8fafc;
  padding: 18px 16px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 4px;
  cursor: pointer;
  transition: all 0.18s ease;
  text-align: center;
}

.photo-dropzone:hover,
.photo-dropzone.dragging {
  border-color: #0284c7;
  background-color: #f0f9ff;
}

.upload-svg-icon {
  width: 26px;
  height: 26px;
  color: #0284c7;
  margin-bottom: 4px;
}

.photo-dropzone-title {
  font-size: 0.88rem;
  font-weight: 600;
  color: #0f172a;
}

.photo-dropzone-sub {
  font-size: 0.78rem;
  color: #64748b;
}

.thumb-grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 10px;
  margin-top: 6px;
}

.thumb-item {
  position: relative;
  aspect-ratio: 4 / 3;
  border-radius: 8px;
  overflow: hidden;
  border: 1px solid #e2e8f0;
  background-color: #f1f5f9;
}

.thumb-item img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
  cursor: zoom-in;
}

.thumb-remove-btn {
  position: absolute;
  top: 5px;
  right: 5px;
  width: 22px;
  height: 22px;
  border-radius: 50%;
  border: none;
  background-color: rgba(15, 23, 42, 0.72);
  color: #ffffff;
  font-size: 11px;
  cursor: pointer;
  display: flex;
  align-items: center;
  justify-content: center;
  transition: background-color 0.15s;
}

.thumb-remove-btn:hover {
  background-color: #dc2626;
}

.detail-point-name {
  font-size: 1.05rem;
  font-weight: 700;
  color: #0f172a;
}

.detail-note-text {
  font-size: 0.94rem;
  color: #1e293b;
  line-height: 1.6;
  white-space: pre-wrap;
  background-color: #f8fafc;
  padding: 12px 14px;
  border-radius: 8px;
  border: 1px solid #e2e8f0;
}

.detail-empty-tip {
  font-size: 0.85rem;
  color: #94a3b8;
  background-color: #f8fafc;
  padding: 12px 14px;
  border-radius: 8px;
  border: 1px dashed #cbd5e1;
}

.detail-gallery-block {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.gallery-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  font-size: 0.84rem;
  font-weight: 600;
  color: #334155;
}

.gallery-tip {
  font-size: 0.78rem;
  font-weight: 400;
  color: #64748b;
}

.detail-gallery-grid {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 10px;
}

.detail-gallery-grid.single {
  grid-template-columns: 1fr;
}

.detail-gallery-item {
  border-radius: 10px;
  overflow: hidden;
  border: 1px solid #e2e8f0;
  cursor: zoom-in;
  background-color: #f1f5f9;
  aspect-ratio: 4 / 3;
}

.detail-gallery-grid.single .detail-gallery-item {
  aspect-ratio: auto;
  max-height: 280px;
}

.detail-gallery-item img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
  transition: transform 0.2s ease;
}

.detail-gallery-item:hover img {
  transform: scale(1.03);
}

.modal-footer {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  margin-top: 4px;
  flex-wrap: wrap;
}

.delete-footer {
  align-items: center;
}

.confirm-warn {
  margin-right: auto;
  font-size: 0.85rem;
  font-weight: 600;
  color: #dc2626;
}

.btn-danger-outline {
  margin-right: auto;
  background-color: #fef2f2;
  color: #dc2626;
  border: 1px solid #fecaca;
  padding: 8px 14px;
  border-radius: 8px;
  font-size: 0.88rem;
  font-weight: 600;
  cursor: pointer;
}

.btn-danger-outline:hover {
  background-color: #fee2e2;
}

.btn-edit-outline {
  background-color: #f0f9ff;
  color: #0369a1;
  border: 1px solid #bae6fd;
  padding: 8px 14px;
  border-radius: 8px;
  font-size: 0.88rem;
  font-weight: 600;
  cursor: pointer;
}

.btn-edit-outline:hover {
  background-color: #e0f2fe;
}

.btn-danger {
  background-color: #dc2626;
  color: #ffffff;
  border: none;
  padding: 9px 16px;
  border-radius: 8px;
  font-size: 0.88rem;
  font-weight: 600;
  cursor: pointer;
}

.btn-danger:hover {
  background-color: #b91c1c;
}

.lightbox-backdrop {
  position: fixed;
  inset: 0;
  background-color: rgba(15, 23, 42, 0.88);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 2000;
  padding: 24px;
}

.lightbox-content {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 12px;
  max-width: 88vw;
}

.lightbox-img {
  max-width: 88vw;
  max-height: 82vh;
  object-fit: contain;
  border-radius: 8px;
  box-shadow: 0 20px 40px rgba(0, 0, 0, 0.45);
}

.lightbox-counter {
  color: #e2e8f0;
  font-size: 0.88rem;
  font-weight: 600;
  background-color: rgba(15, 23, 42, 0.65);
  padding: 4px 12px;
  border-radius: 999px;
}

.lightbox-close {
  position: fixed;
  top: 20px;
  right: 24px;
  width: 40px;
  height: 40px;
  border-radius: 50%;
  border: none;
  background-color: rgba(255, 255, 255, 0.16);
  color: #ffffff;
  font-size: 1.2rem;
  cursor: pointer;
}

.lightbox-close:hover {
  background-color: rgba(255, 255, 255, 0.28);
}

.lightbox-nav {
  position: fixed;
  top: 50%;
  transform: translateY(-50%);
  width: 44px;
  height: 44px;
  border-radius: 50%;
  border: none;
  background-color: rgba(255, 255, 255, 0.16);
  color: #ffffff;
  font-size: 1.8rem;
  line-height: 1;
  cursor: pointer;
  display: flex;
  align-items: center;
  justify-content: center;
}

.lightbox-nav:hover {
  background-color: rgba(255, 255, 255, 0.3);
}

.lightbox-nav.prev {
  left: 20px;
}

.lightbox-nav.next {
  right: 20px;
}

@media (max-width: 1320px) and (min-width: 769px) {
  .page-container {
    padding-right: 84px;
  }
}

@media (max-width: 768px) {
  .page-container {
    padding: 12px 8px 88px 8px;
    gap: 12px;
  }

  .page-title {
    font-size: 1.15rem;
  }

  .route-summary-card {
    padding: 12px;
  }

  .route-name {
    font-size: 1rem;
  }

  .stats-grid {
    grid-template-columns: repeat(3, 1fr);
    gap: 8px;
  }

  .stat-item {
    padding: 8px;
  }

  .stat-label {
    font-size: 0.72rem;
  }

  .stat-value {
    font-size: 0.98rem;
  }

  .floating-toolbar {
    top: auto;
    right: 8px;
    left: 8px;
    bottom: 8px;
    transform: none;
    flex-direction: row;
    justify-content: center;
    gap: 5px;
    padding: 6px 8px;
    padding-bottom: max(6px, env(safe-area-inset-bottom));
    border-radius: 16px;
  }

  .toolbar-divider {
    width: 1px;
    height: 26px;
    margin: 0 1px;
  }

  .toolbar-btn {
    flex: 1;
    max-width: 72px;
    width: auto;
    height: 44px;
    padding: 4px 2px;
    flex-direction: column;
    gap: 2px;
    border-radius: 10px;
  }

  .toolbar-icon {
    width: 16px;
    height: 16px;
    flex-shrink: 0;
  }

  .toolbar-badge {
    top: -3px;
    right: 2px;
    min-width: 16px;
    height: 16px;
    font-size: 0.62rem;
    line-height: 14px;
  }

  .mobile-label {
    display: inline;
    font-size: 0.68rem;
    font-weight: 600;
    line-height: 1;
    white-space: nowrap;
  }

  .toolbar-tooltip {
    display: none;
  }

  .bottom-toast {
    bottom: 72px;
    font-size: 0.82rem;
    padding: 9px 13px;
  }

  .modal-card {
    padding: 16px;
    max-height: 88vh;
  }

  .coord-row {
    flex-direction: column;
    align-items: flex-start;
    gap: 4px;
  }

  .thumb-grid {
    grid-template-columns: repeat(2, 1fr);
  }
}

.track-edit-bar {
  background-color: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  padding: 12px 16px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.track-edit-top {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}

.track-edit-note {
  margin: 0;
  font-size: 0.78rem;
  color: #475569;
  background-color: #f8fafc;
  border-left: 3px solid #38bdf8;
  padding: 8px 12px;
  border-radius: 6px;
  line-height: 1.55;
}

.draw-guide-steps {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.track-edit-left {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}

.track-edit-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.btn-edit-mode {
  background-color: #f8fafc;
  color: #0f172a;
  border: 1px solid #cbd5e1;
  padding: 7px 14px;
  border-radius: 8px;
  font-size: 0.86rem;
  font-weight: 600;
  cursor: pointer;
}

.btn-edit-mode:hover {
  background-color: #f1f5f9;
}

.btn-edit-mode.active {
  background-color: #0284c7;
  color: #ffffff;
  border-color: #0284c7;
}

.btn-tool-action {
  background-color: #ffffff;
  color: #334155;
  border: 1px solid #cbd5e1;
  padding: 7px 12px;
  border-radius: 8px;
  font-size: 0.84rem;
  font-weight: 600;
  cursor: pointer;
}

.btn-tool-action:hover:not(:disabled) {
  background-color: #f1f5f9;
}

.btn-tool-action:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.edit-tool-tabs {
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}

.btn-sub-tool {
  background-color: #f8fafc;
  color: #334155;
  border: 1px solid #cbd5e1;
  padding: 6px 11px;
  border-radius: 8px;
  font-size: 0.82rem;
  font-weight: 600;
  cursor: pointer;
}

.btn-sub-tool:hover {
  background-color: #f1f5f9;
}

.btn-sub-tool.active {
  background-color: #fff7ed;
  color: #c2410c;
  border-color: #fdba74;
}

.btn-overlay-add {
  display: inline-flex;
  align-items: center;
  background-color: #f0f9ff;
  color: #0369a1;
  border: 1px solid #bae6fd;
  padding: 7px 14px;
  border-radius: 8px;
  font-size: 0.86rem;
  font-weight: 600;
  cursor: pointer;
}

.btn-overlay-add:hover {
  background-color: #e0f2fe;
}

.btn-overlay-folder {
  display: inline-flex;
  align-items: center;
  background-color: #f8fafc;
  color: #334155;
  border: 1px solid #cbd5e1;
  padding: 7px 14px;
  border-radius: 8px;
  font-size: 0.86rem;
  font-weight: 600;
  cursor: pointer;
}

.btn-overlay-folder:hover {
  background-color: #f1f5f9;
}

.btn-folder-pick {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  background-color: #ffffff;
  color: #0369a1;
  border: 1px solid #7dd3fc;
  padding: 10px 20px;
  border-radius: 10px;
  font-size: 0.94rem;
  font-weight: 600;
  cursor: pointer;
  transition: background-color 0.15s ease;
}

.btn-folder-pick:hover {
  background-color: #f0f9ff;
}

.btn-draw-new {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  background-color: #f8fafc;
  color: #334155;
  border: 1px solid #cbd5e1;
  padding: 10px 20px;
  border-radius: 10px;
  font-size: 0.94rem;
  font-weight: 600;
  cursor: pointer;
  transition: background-color 0.15s ease;
}

.btn-draw-new:hover {
  background-color: #f1f5f9;
}

.btn-overlay-draw {
  display: inline-flex;
  align-items: center;
  background-color: #f0fdf4;
  color: #15803d;
  border: 1px solid #bbf7d0;
  padding: 7px 14px;
  border-radius: 8px;
  font-size: 0.86rem;
  font-weight: 600;
  cursor: pointer;
}

.btn-overlay-draw:hover:not(:disabled) {
  background-color: #dcfce7;
}

.btn-clear-gpx {
  display: inline-flex;
  align-items: center;
  background-color: #ffffff;
  color: #b91c1c;
  border: 1px solid #fecaca;
  padding: 7px 14px;
  border-radius: 8px;
  font-size: 0.86rem;
  font-weight: 600;
  cursor: pointer;
}

.btn-clear-gpx:hover:not(:disabled) {
  background-color: #fef2f2;
}

.dropzone.disabled,
.history-card.disabled,
.multi-track-row.disabled,
.btn-primary.disabled,
.btn-folder-pick.disabled,
.btn-overlay-add.disabled,
.btn-overlay-folder.disabled {
  opacity: 0.5;
  pointer-events: none;
  cursor: not-allowed;
}

.btn-edit-mode:disabled,
.btn-draw-new:disabled,
.btn-overlay-draw:disabled,
.btn-clear-gpx:disabled,
.btn-multi-sec:disabled,
.btn-multi-clear:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.btn-sub-tool:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.route-name-input {
  font-size: 1.08rem;
  font-weight: 700;
  color: #0f172a;
  border: 1px solid #93c5fd;
  background-color: #f8fafc;
  border-radius: 8px;
  padding: 4px 10px;
  min-width: 220px;
  max-width: 100%;
  flex: 0 1 380px;
}

.route-name-input:focus {
  outline: none;
  border-color: #0284c7;
  background-color: #ffffff;
}

.elevation-charts-stack {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.charts-empty-card {
  background-color: #ffffff;
  border: 1px dashed #cbd5e1;
  border-radius: 12px;
  padding: 24px 16px;
  text-align: center;
  font-size: 0.9rem;
  color: #64748b;
}

.history-overlay-btn {
  background-color: #f0f9ff;
  color: #0369a1;
  border: 1px solid #bae6fd;
  padding: 4px 10px;
  border-radius: 6px;
  font-size: 0.78rem;
  font-weight: 600;
  cursor: pointer;
}

.history-overlay-btn:hover:not(:disabled) {
  background-color: #e0f2fe;
}

.multi-track-card {
  background-color: #ffffff;
  border: 1px solid #cbd5e1;
  border-radius: 12px;
  padding: 14px 16px;
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.multi-track-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  flex-wrap: wrap;
  gap: 10px;
}

.multi-track-title-group {
  display: flex;
  flex-direction: column;
  gap: 3px;
}

.multi-track-title-group h3 {
  margin: 0;
  font-size: 0.96rem;
  color: #0f172a;
}

.multi-track-hint {
  font-size: 0.78rem;
  color: #64748b;
}

.multi-track-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.btn-multi-sec {
  background-color: #f8fafc;
  color: #334155;
  border: 1px solid #cbd5e1;
  padding: 6px 12px;
  border-radius: 8px;
  font-size: 0.82rem;
  font-weight: 600;
  cursor: pointer;
}

.btn-multi-sec:hover {
  background-color: #f1f5f9;
}

.btn-multi-merge {
  background-color: #0284c7;
  color: #ffffff;
  border: 1px solid #0284c7;
  padding: 6px 13px;
  border-radius: 8px;
  font-size: 0.82rem;
  font-weight: 600;
  cursor: pointer;
}

.btn-multi-merge:hover:not(:disabled) {
  background-color: #0369a1;
}

.btn-multi-merge:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.btn-multi-clear {
  background-color: #ffffff;
  color: #b91c1c;
  border: 1px solid #fecaca;
  padding: 6px 11px;
  border-radius: 8px;
  font-size: 0.82rem;
  font-weight: 600;
  cursor: pointer;
}

.btn-multi-clear:hover {
  background-color: #fef2f2;
}

.multi-track-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.multi-track-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px 12px;
  padding: 8px 12px;
  border-radius: 8px;
  border: 1px solid #e2e8f0;
  background-color: #f8fafc;
  cursor: pointer;
  transition: background-color 0.15s ease, border-color 0.15s ease;
}

.multi-track-row:hover {
  background-color: #f1f5f9;
}

.multi-track-row.is-selected {
  background-color: #f0f9ff;
  border-color: #7dd3fc;
}

.multi-track-row.muted {
  opacity: 0.55;
}

.multi-track-info {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  min-width: 0;
  flex: 1 1 260px;
}

.track-vis-check {
  width: 16px;
  height: 16px;
  cursor: pointer;
  accent-color: #0284c7;
}

.track-color-dot {
  width: 12px;
  height: 12px;
  border-radius: 999px;
  flex-shrink: 0;
  box-shadow: 0 0 0 2px #ffffff, 0 0 0 3px rgba(15, 23, 42, 0.15);
}

.main-track-badge {
  background-color: #dc2626;
  color: #ffffff;
  font-size: 0.72rem;
  font-weight: 700;
  padding: 1px 7px;
  border-radius: 999px;
}

.source-mini-badge {
  background-color: #e0f2fe;
  color: #0369a1;
  font-size: 0.72rem;
  font-weight: 600;
  padding: 1px 6px;
  border-radius: 999px;
}

.track-row-name {
  font-size: 0.88rem;
  color: #0f172a;
  word-break: break-word;
}

.track-row-meta {
  font-size: 0.78rem;
  color: #64748b;
}

.track-row-btns {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}

.track-inspect-tag {
  font-size: 0.74rem;
  color: #0369a1;
  background-color: #e0f2fe;
  padding: 2px 8px;
  border-radius: 999px;
  font-weight: 600;
}

.btn-row-mini {
  background-color: #ffffff;
  color: #334155;
  border: 1px solid #cbd5e1;
  padding: 3px 9px;
  border-radius: 6px;
  font-size: 0.76rem;
  font-weight: 600;
  cursor: pointer;
}

.btn-row-mini:hover:not(:disabled) {
  background-color: #f1f5f9;
}

.btn-row-mini:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

.btn-row-mini.danger {
  color: #b91c1c;
  border-color: #fecaca;
}

.btn-row-mini.danger:hover {
  background-color: #fef2f2;
}

.page-title-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.page-title-row .page-title {
  margin: 0;
}

.photo-tip-backdrop {
  z-index: 2200;
}

.photo-tip-card {
  max-width: 480px;
  width: calc(100% - 24px);
}

.photo-tip-list {
  margin: 0;
  padding-left: 20px;
  display: flex;
  flex-direction: column;
  gap: 10px;
  font-size: 0.9rem;
  line-height: 1.65;
  color: #334155;
}

.photo-tip-list strong {
  color: #0f172a;
}

.photo-tip-dismiss {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  margin-top: 4px;
  font-size: 0.85rem;
  color: #475569;
  cursor: pointer;
  user-select: none;
}

.photo-tip-dismiss input {
  width: 15px;
  height: 15px;
  accent-color: #0284c7;
  cursor: pointer;
}

.photo-tip-pick-btn {
  justify-content: center;
}

/* 路線基本資訊檢視與內嵌編輯 */
.route-title-row {
  justify-content: space-between;
}

.route-title-main {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px 10px;
  min-width: 0;
  flex: 1 1 220px;
}

.route-title-main .route-name {
  margin: 0;
  word-break: break-word;
}

.btn-edit-basic {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  background-color: #f0f9ff;
  color: #0369a1;
  border: 1px solid #bae6fd;
  padding: 6px 12px;
  border-radius: 8px;
  font-size: 0.84rem;
  font-weight: 600;
  cursor: pointer;
  white-space: nowrap;
  flex-shrink: 0;
  transition: background-color 0.15s ease, border-color 0.15s ease;
}

.btn-edit-basic:hover:not(:disabled) {
  background-color: #e0f2fe;
  border-color: #7dd3fc;
}

.btn-edit-basic:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}

.basic-info-editor {
  background-color: #f8fafc;
  border: 1px solid #cbd5e1;
  border-radius: 10px;
  padding: 14px 16px;
  margin-bottom: 14px;
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.basic-info-editor-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px;
}

.basic-info-editor-title {
  font-size: 0.94rem;
  font-weight: 700;
  color: #0f172a;
}

.basic-info-label-row {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  gap: 8px;
}

.char-counter {
  font-size: 0.75rem;
  color: #64748b;
  white-space: nowrap;
  flex-shrink: 0;
}

.basic-info-editor-actions {
  display: flex;
  justify-content: flex-end;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

/* 雲端紀錄卡片編輯按鈕與換行 */
.history-card-btns {
  flex-wrap: wrap;
  justify-content: flex-end;
}

.history-edit-btn {
  padding: 4px 10px;
  border-radius: 6px;
  border: 1px solid #cbd5e1;
  background-color: #ffffff;
  color: #334155;
  font-size: 0.76rem;
  font-weight: 600;
  cursor: pointer;
}

.history-edit-btn:hover:not(:disabled) {
  background-color: #f1f5f9;
  border-color: #94a3b8;
  color: #0f172a;
}

.history-edit-btn:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}

.quick-edit-backdrop {
  z-index: 2100;
}

/* 點位編輯彈窗：海拔與時間雙欄輸入 */
.point-meta-edit-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}

@media (max-width: 768px) {
  .btn-edit-basic {
    font-size: 0.8rem;
    padding: 5px 10px;
  }

  .basic-info-editor {
    padding: 12px;
  }

  .basic-info-editor-actions {
    justify-content: stretch;
  }

  .basic-info-editor-actions > button {
    flex: 1 1 auto;
    justify-content: center;
  }

  .point-meta-edit-grid {
    grid-template-columns: 1fr;
  }
}
</style>
