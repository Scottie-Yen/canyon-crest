<script setup>
import { ref, computed, watch, onMounted, onBeforeUnmount, nextTick } from 'vue'
import * as THREE from 'three'
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js'
import { parseGpxContent } from '../utils/gpxParser'
import {
  buildDtmTerrainForGpx,
  computeAutoWaterfallProgressOnGpx,
} from '../utils/topo3dTerrain'

const props = defineProps({
  routeInfo: {
    type: Object,
    required: true,
  },
  stats: {
    type: Object,
    required: true,
  },
  items: {
    type: Array,
    required: true,
  },
})

const emit = defineEmits(['close'])

// ===== 常數與標籤對照 =====
const SHAPE_LABELS = {
  vertical: '垂直壁',
  'vegetated-rock': '植被岩壁',
  'vegetated-slope': '土坡植被',
  overhang: '懸空瀑',
  sloped: '斜瀑',
  's-curve': 'S瀑',
  stepped: '多段階梯',
  bypass: '高繞',
}

const WATER_DEPTH_LABELS = {
  dry: '乾溪／腳踝',
  knee: '及膝～及腰',
  swim: '深潭',
}

const ANCHOR_CAT_LABELS = {
  artificial: '人工',
  natural: '天然',
  walk: '步行',
}

// ===== 響應式 UI 狀態 =====
const canvasHostRef = ref(null)
const viewMode = ref('stylized') // "stylized" | "gpx"
const cameraMode = ref('follow') // "follow" | "orbit" | "overview"
const isPlaying = ref(true)
const playbackSpeed = ref(1)
const tourProgress = ref(0) // 0..1
const activeNodeIdx = ref(0)
const hudExpanded = ref(true)

// GPX 掛載與 20m DTM 真實峽谷狀態
const showGpxPicker = ref(false)
const showAlignPanel = ref(false)
const cloudGpxList = ref([])
const isLoadingCloudGpxList = ref(false)
const isBuildingGpxTerrain = ref(false)
const gpxTerrainError = ref('')
const attachedGpx = ref(null) // { title, points, photoSpots: [{ lat, lon, name, text, images, progress }] }
const terrainInfoText = ref('')
const waterfallGpxProgress = ref({}) // { [visibleNodeIdx]: 0..1 }
const lightboxPhotoUrl = ref('')

// 短片錄製狀態
const canRecordVideo = ref(false)
const isRecording = ref(false)
const recordingSeconds = ref(0)
let mediaRecorder = null
let recordedChunks = []
let recordTimer = null

// ===== 整理可見的 TOPO 節點清單（含瀑布編號 W1/W2...）=====
const visibleNodes = computed(() => {
  const out = []
  let wfNum = 0
  let segNum = 0
  for (const item of props.items || []) {
    if (!item || item.hidden) continue
    if (item.type === 'waterfall') {
      wfNum += 1
      const isBypass = item.shape === 'bypass'
      out.push({
        ...item,
        _displayIndex: out.length,
        _wfNumber: wfNum,
        _badge: isBypass ? `高繞${wfNum}` : `W${wfNum}`,
        _shortTitle: isBypass
          ? `高繞 #${wfNum}（${item.bypassSide || '左岸'}）`
          : `W${wfNum} · ${item.height || 0}m ${SHAPE_LABELS[item.shape] || '垂直壁'}`,
      })
    } else {
      segNum += 1
      out.push({
        ...item,
        _displayIndex: out.length,
        _segNumber: segNum,
        _badge: item.slope === 'ascent' ? `上切${segNum}` : `段${segNum}`,
        _shortTitle:
          item.slope === 'ascent'
            ? `上切路段 #${segNum}（+${item.ascentHeight || 20}m）`
            : `溪床路段 #${segNum}`,
      })
    }
  }
  return out
})

const activeNode = computed(() => visibleNodes.value[activeNodeIdx.value] || null)

const activeNodePhoto = computed(() => {
  if (viewMode.value !== 'gpx' || !attachedGpx.value?.photoSpots?.length) return null
  const t = tourProgress.value
  let best = null
  let bestDist = 0.045
  for (const spot of attachedGpx.value.photoSpots) {
    const d = Math.abs(spot.progress - t)
    if (d < bestDist) {
      bestDist = d
      best = spot
    }
  }
  return best
})

const waterfallNodesOnly = computed(() =>
  visibleNodes.value.filter((n) => n.type === 'waterfall'),
)

function formatAnchorsSummary(wf) {
  if (!wf || wf.shape === 'bypass') return []
  const list = Array.isArray(wf.anchors) ? wf.anchors : []
  return list.map((a) => {
    const cat = ANCHOR_CAT_LABELS[a.category] || a.category
    const relaysText =
      Array.isArray(a.relays) && a.relays.length > 0
        ? `（中繼：${a.relays.map((r) => `-${r.dropM}m ${r.detail}`).join(' → ')}）`
        : ''
    const noteText = a.note ? ` · ${a.note}` : ''
    return `${a.side} ${cat}${a.detail || ''}${relaysText}${noteText}`
  })
}

function formatHandlinesSummary(wf) {
  if (!wf || wf.shape === 'bypass') return []
  const list = Array.isArray(wf.handlines) ? wf.handlines : []
  return list.map((h) => {
    const len = h.length ? ` ${h.length}m` : ''
    return `${h.side} HL${len}（${ANCHOR_CAT_LABELS[h.category] || ''}${h.detail || ''}）`
  })
}

// ===== Three.js 場景核心變數 =====
let renderer = null
let scene = null
let camera = null
let controls = null
let worldGroup = null
let avatarGroup = null
let animFrameId = null
let resizeObserver = null
let lastFrameTs = 0

// 導覽路徑與動畫物件
let tourSamples = [] // [{ pos: Vector3, lookAt: Vector3, nodeIdx: number, t: number, speedMul: number }]
let nodeFocusInfo = [] // [{ nodeIdx, t, focusPos: Vector3, camOffset: Vector3 }]
let waterParticleSystems = [] // [{ points, basePositions, dropHeight, speed }]
let hazardRings = [] // [Mesh]
let cachedDtmTerrain = null // 避免微調瀑布位置時重複下載 DTM 與衛星圖磚

// ===== 輔助：3D 漂浮標籤（Canvas Sprite）=====
function createLabelSprite(text, options = {}) {
  const {
    bgColor = 'rgba(15, 23, 42, 0.86)',
    borderColor = '#38bdf8',
    textColor = '#ffffff',
    fontSize = 26,
    scaleX = 5.4,
    scaleY = 1.65,
  } = options

  const canvas = document.createElement('canvas')
  canvas.width = 512
  canvas.height = 148
  const ctx = canvas.getContext('2d')

  ctx.clearRect(0, 0, canvas.width, canvas.height)
  const pad = 16
  const r = 24
  ctx.fillStyle = bgColor
  ctx.strokeStyle = borderColor
  ctx.lineWidth = 6

  ctx.beginPath()
  ctx.moveTo(pad + r, pad)
  ctx.lineTo(canvas.width - pad - r, pad)
  ctx.quadraticCurveTo(canvas.width - pad, pad, canvas.width - pad, pad + r)
  ctx.lineTo(canvas.width - pad, canvas.height - pad - r)
  ctx.quadraticCurveTo(
    canvas.width - pad,
    canvas.height - pad,
    canvas.width - pad - r,
    canvas.height - pad,
  )
  ctx.lineTo(pad + r, canvas.height - pad)
  ctx.quadraticCurveTo(pad, canvas.height - pad, pad, canvas.height - pad - r)
  ctx.lineTo(pad, pad + r)
  ctx.quadraticCurveTo(pad, pad, pad + r, pad)
  ctx.closePath()
  ctx.fill()
  ctx.stroke()

  ctx.fillStyle = textColor
  ctx.font = `700 ${fontSize}px -apple-system, BlinkMacSystemFont, "Noto Sans TC", sans-serif`
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'

  const lines = String(text || '').split('\n').slice(0, 2)
  if (lines.length === 1) {
    ctx.fillText(lines[0], canvas.width / 2, canvas.height / 2 + 1)
  } else {
    ctx.fillText(lines[0], canvas.width / 2, canvas.height / 2 - 20)
    ctx.font = `600 ${Math.max(20, fontSize - 4)}px -apple-system, BlinkMacSystemFont, "Noto Sans TC", sans-serif`
    ctx.fillStyle = '#e2e8f0'
    ctx.fillText(lines[1], canvas.width / 2, canvas.height / 2 + 22)
  }

  const tex = new THREE.CanvasTexture(canvas)
  tex.colorSpace = THREE.SRGBColorSpace
  const mat = new THREE.SpriteMaterial({ map: tex, transparent: true, depthTest: false })
  const sprite = new THREE.Sprite(mat)
  sprite.scale.set(scaleX, scaleY, 1)
  sprite.renderOrder = 20
  return sprite
}

function sideToOffsetX(side, halfWidth) {
  if (side === '左岸') return -halfWidth * 0.74
  if (side === '右岸') return halfWidth * 0.74
  return 0
}

function getWaterAppearance(depth) {
  if (depth === 'swim') {
    return { color: 0x0284c7, opacity: 0.86, widthScale: 0.96 }
  }
  if (depth === 'knee') {
    return { color: 0x0ea5e9, opacity: 0.74, widthScale: 0.8 }
  }
  return { color: 0x7dd3fc, opacity: 0.48, widthScale: 0.45 }
}

function createCanyoneerAvatar() {
  const group = new THREE.Group()
  // 身體（潛水防寒衣）
  const body = new THREE.Mesh(
    new THREE.CapsuleGeometry(0.45, 0.9, 6, 12),
    new THREE.MeshStandardMaterial({ color: 0x0284c7, roughness: 0.5 }),
  )
  body.position.y = 1.05
  group.add(body)

  // 黃色溪降頭盔
  const helmet = new THREE.Mesh(
    new THREE.SphereGeometry(0.44, 14, 12),
    new THREE.MeshStandardMaterial({ color: 0xfacc15, roughness: 0.35 }),
  )
  helmet.position.y = 1.95
  group.add(helmet)

  // 橘色防水溪降背包
  const pack = new THREE.Mesh(
    new THREE.BoxGeometry(0.56, 0.85, 0.38),
    new THREE.MeshStandardMaterial({ color: 0xf97316, roughness: 0.55 }),
  )
  pack.position.set(0, 1.15, 0.42)
  group.add(pack)

  // 腳底光圈（方便在遠景或真實峽谷一眼看到小人所在位置）
  const halo = new THREE.Mesh(
    new THREE.RingGeometry(0.65, 1.05, 24),
    new THREE.MeshBasicMaterial({
      color: 0xfef08a,
      side: THREE.DoubleSide,
      transparent: true,
      opacity: 0.85,
    }),
  )
  halo.rotation.x = -Math.PI / 2
  halo.position.y = 0.08
  group.add(halo)

  return group
}

function addTubeCurve(parent, points, radius, color, options = {}) {
  if (!points || points.length < 2) return null
  const curve = new THREE.CatmullRomCurve3(points)
  const tubularSegs = options.segments || Math.max(12, points.length * 6)
  const geo = new THREE.TubeGeometry(curve, tubularSegs, radius, 8, false)
  const mat = new THREE.MeshStandardMaterial({
    color,
    roughness: 0.4,
    emissive: options.emissive || 0x000000,
    emissiveIntensity: options.emissiveIntensity || 0,
    transparent: Boolean(options.opacity && options.opacity < 1),
    opacity: options.opacity ?? 1,
  })
  const mesh = new THREE.Mesh(geo, mat)
  parent.add(mesh)
  return mesh
}

function addHazardWarningRing(parent, x, y, z, radius = 2.6, labelText = '') {
  const ring = new THREE.Mesh(
    new THREE.RingGeometry(radius * 0.72, radius, 32),
    new THREE.MeshBasicMaterial({
      color: 0xef4444,
      side: THREE.DoubleSide,
      transparent: true,
      opacity: 0.85,
    }),
  )
  ring.rotation.x = -Math.PI / 2
  ring.position.set(x, y + 0.14, z)
  parent.add(ring)
  hazardRings.push(ring)

  if (labelText) {
    const sprite = createLabelSprite(`⚠️ ${labelText}`, {
      bgColor: 'rgba(153, 27, 27, 0.9)',
      borderColor: '#fca5a5',
      fontSize: 23,
      scaleX: 4.8,
      scaleY: 1.35,
    })
    sprite.position.set(x, y + 2.4, z)
    parent.add(sprite)
  }
}

function addFoliageCluster(parent, x, y, z, scale = 1) {
  const mat = new THREE.MeshStandardMaterial({ color: 0x15803d, roughness: 0.85, flatShading: true })
  const bush = new THREE.Mesh(new THREE.DodecahedronGeometry(0.95 * scale, 0), mat)
  bush.position.set(x, y + 0.55 * scale, z)
  bush.scale.set(1.1, 0.85, 1.0)
  parent.add(bush)
}

function addTreeProp(parent, x, y, z, scale = 1) {
  const trunk = new THREE.Mesh(
    new THREE.CylinderGeometry(0.16 * scale, 0.24 * scale, 1.4 * scale, 6),
    new THREE.MeshStandardMaterial({ color: 0x78350f, roughness: 0.9 }),
  )
  trunk.position.set(x, y + 0.7 * scale, z)
  parent.add(trunk)

  const crown = new THREE.Mesh(
    new THREE.ConeGeometry(0.95 * scale, 2.2 * scale, 7),
    new THREE.MeshStandardMaterial({ color: 0x166534, roughness: 0.82, flatShading: true }),
  )
  crown.position.set(x, y + 2.0 * scale, z)
  parent.add(crown)
}

function addTentProp(parent, x, y, z) {
  const tent = new THREE.Mesh(
    new THREE.ConeGeometry(1.15, 1.35, 4),
    new THREE.MeshStandardMaterial({ color: 0xf59e0b, roughness: 0.6, flatShading: true }),
  )
  tent.rotation.y = Math.PI / 4
  tent.position.set(x, y + 0.68, z)
  parent.add(tent)
}

function addAnchorProp(parent, x, y, z, category) {
  if (category === 'natural') {
    addTreeProp(parent, x, y, z, 0.85)
    const sling = new THREE.Mesh(
      new THREE.TorusGeometry(0.32, 0.08, 8, 16),
      new THREE.MeshStandardMaterial({ color: 0x22c55e, emissive: 0x166534, emissiveIntensity: 0.4 }),
    )
    sling.rotation.x = Math.PI / 2
    sling.position.set(x, y + 0.65, z)
    parent.add(sling)
  } else if (category === 'artificial') {
    const boltMat = new THREE.MeshStandardMaterial({
      color: 0x38bdf8,
      metalness: 0.5,
      roughness: 0.25,
      emissive: 0x0284c7,
      emissiveIntensity: 0.55,
    })
    for (const dx of [-0.26, 0.26]) {
      const ring = new THREE.Mesh(new THREE.TorusGeometry(0.2, 0.065, 8, 16), boltMat)
      ring.position.set(x + dx, y + 0.55, z)
      parent.add(ring)
    }
  } else {
    const stepMarker = new THREE.Mesh(
      new THREE.CylinderGeometry(0.32, 0.32, 0.16, 12),
      new THREE.MeshStandardMaterial({ color: 0x10b981, emissive: 0x047857, emissiveIntensity: 0.4 }),
    )
    stepMarker.position.set(x, y + 0.12, z)
    parent.add(stepMarker)
  }
}

function addWaterfallParticles(parent, topX, topY, topZ, dropH, horizRun, spreadW) {
  const count = Math.min(260, Math.max(85, Math.round(dropH * 9)))
  const positions = new Float32Array(count * 3)
  const basePositions = new Float32Array(count * 3)
  for (let i = 0; i < count; i += 1) {
    const frac = Math.random()
    const rx = (Math.random() - 0.5) * spreadW
    const y = topY - frac * dropH
    const z = topZ - frac * horizRun + (Math.random() - 0.5) * 0.6
    positions[i * 3] = topX + rx
    positions[i * 3 + 1] = y
    positions[i * 3 + 2] = z
    basePositions[i * 3] = topX + rx
    basePositions[i * 3 + 1] = frac
    basePositions[i * 3 + 2] = topZ
  }
  const geo = new THREE.BufferGeometry()
  geo.setAttribute('position', new THREE.BufferAttribute(positions, 3))
  const mat = new THREE.PointsMaterial({
    color: 0xe0f2fe,
    size: 0.42,
    transparent: true,
    opacity: 0.85,
  })
  const points = new THREE.Points(geo, mat)
  parent.add(points)
  waterParticleSystems.push({
    points,
    basePositions,
    topY,
    dropH,
    horizRun,
    speed: 0.55 + Math.min(0.8, dropH * 0.018),
  })
}

// ===== 清理舊 3D 場景資源 =====
function clearWorldGroup() {
  waterParticleSystems = []
  hazardRings = []
  tourSamples = []
  nodeFocusInfo = []
  if (!worldGroup) return
  worldGroup.traverse((obj) => {
    if (obj.geometry) obj.geometry.dispose()
    if (obj.material) {
      if (Array.isArray(obj.material)) {
        obj.material.forEach((m) => {
          if (m.map) m.map.dispose()
          m.dispose()
        })
      } else {
        if (obj.material.map) obj.material.map.dispose()
        obj.material.dispose()
      }
    }
  })
  while (worldGroup.children.length > 0) {
    worldGroup.remove(worldGroup.children[0])
  }
}

// ===== 建構模式一：純 TOPO 立體峽谷場景 =====
function buildStylizedTopoScene() {
  clearWorldGroup()
  const nodes = visibleNodes.value
  if (nodes.length === 0) return

  // 溪谷中心微彎函數（讓 3D 峽谷更有台灣溪谷蜿蜒層次，同時維持清楚的左岸 -X / 右岸 +X）
  const meanderX = (z) => Math.sin(z * 0.022) * 3.4 + Math.cos(z * 0.011) * 1.4

  const rockMat = new THREE.MeshStandardMaterial({
    color: 0x64748b,
    roughness: 0.88,
    metalness: 0.05,
    flatShading: true,
  })
  const darkRockMat = new THREE.MeshStandardMaterial({
    color: 0x475569,
    roughness: 0.9,
    flatShading: true,
  })
  const floorMat = new THREE.MeshStandardMaterial({
    color: 0x94a3b8,
    roughness: 0.92,
    flatShading: true,
  })
  const mossWallMat = new THREE.MeshStandardMaterial({
    color: 0x3f6212,
    roughness: 0.9,
    flatShading: true,
  })
  const earthSlopeMat = new THREE.MeshStandardMaterial({
    color: 0x6b5b3e,
    roughness: 0.94,
    flatShading: true,
  })

  // 輔助建立左右峽谷岩壁
  function addCanyonWalls(zStart, zEnd, yStart, yEnd, halfW, wallH, isMossy = false) {
    const segLen = Math.max(1.5, Math.abs(zEnd - zStart))
    const midZ = (zStart + zEnd) / 2
    const midY = (yStart + yEnd) / 2
    const cx = meanderX(midZ)
    const wallMat = isMossy ? mossWallMat : rockMat

    for (const dir of [-1, 1]) {
      const lowerWall = new THREE.Mesh(
        new THREE.BoxGeometry(4.4, wallH, segLen + 1.2),
        wallMat,
      )
      lowerWall.position.set(cx + dir * (halfW + 2.0), midY + wallH * 0.38, midZ)
      lowerWall.rotation.z = dir * -0.14
      worldGroup.add(lowerWall)

      // 上層山坡階梯增添立體感
      const upperWall = new THREE.Mesh(
        new THREE.BoxGeometry(7.2, wallH * 0.85, segLen + 1.6),
        darkRockMat,
      )
      upperWall.position.set(cx + dir * (halfW + 6.4), midY + wallH * 0.88, midZ)
      upperWall.rotation.z = dir * -0.22
      worldGroup.add(upperWall)

      // 點綴零星峽谷樹叢
      if (segLen >= 8) {
        addTreeProp(worldGroup, cx + dir * (halfW + 3.2), midY + wallH * 0.78, midZ, 0.9)
      }
    }
  }

  let curZ = 0
  let curY = 0
  const rawTrack = [] // [{ pos, lookAt, nodeIdx, speedMul }]

  // 起點左右岸方向提示（面朝下游：左岸 -X / 右岸 +X）
  const startCx = meanderX(0)
  const leftBankSprite = createLabelSprite('◀ 左岸（面朝下游）', {
    bgColor: 'rgba(3, 105, 161, 0.88)',
    borderColor: '#7dd3fc',
    fontSize: 22,
    scaleX: 5.2,
    scaleY: 1.25,
  })
  leftBankSprite.position.set(startCx - 6.2, 4.2, -1)
  worldGroup.add(leftBankSprite)

  const rightBankSprite = createLabelSprite('右岸（面朝下游） ▶', {
    bgColor: 'rgba(15, 118, 110, 0.88)',
    borderColor: '#5eead4',
    fontSize: 22,
    scaleX: 5.2,
    scaleY: 1.25,
  })
  rightBankSprite.position.set(startCx + 6.2, 4.2, -1)
  worldGroup.add(rightBankSprite)

  nodes.forEach((node, nodeIdx) => {
    if (node.type === 'segment') {
      const level = Math.min(5, Math.max(1, Number(node.lengthLevel) || 2))
      const segLen = 9 + level * 4.5
      const isAscent = node.slope === 'ascent'
      const terrains = Array.isArray(node.terrains) ? node.terrains : []
      const isNarrow = terrains.includes('狹窄峽谷')
      const isCamp = terrains.includes('營地')
      const halfW = isNarrow ? 2.6 : isCamp ? 6.2 : 4.4
      const dy = isAscent ? Math.min(18, Math.max(3, (Number(node.ascentHeight) || 20) * 0.38)) : -1.2

      const startZ = curZ
      const endZ = curZ - segLen
      const startY = curY
      const endY = curY + dy

      // 溪床坡面（分段建立以貼合微彎）
      const subSteps = Math.max(4, Math.round(segLen / 3))
      const waterCfg = getWaterAppearance(node.waterDepth)
      const segPathPts = []

      for (let s = 0; s < subSteps; s += 1) {
        const f0 = s / subSteps
        const f1 = (s + 1) / subSteps
        const z0 = startZ - f0 * segLen
        const z1 = startZ - f1 * segLen
        const y0 = startY + f0 * dy
        const y1 = startY + f1 * dy
        const zm = (z0 + z1) / 2
        const ym = (y0 + y1) / 2
        const xm = meanderX(zm)
        const pieceLen = Math.hypot(z1 - z0, y1 - y0) + 0.5
        const pitch = Math.atan2(y1 - y0, z0 - z1)

        const bed = new THREE.Mesh(
          new THREE.BoxGeometry(halfW * 2.1, 1.4, pieceLen),
          isAscent ? earthSlopeMat : floorMat,
        )
        bed.position.set(xm, ym - 0.7, zm)
        bed.rotation.x = pitch
        worldGroup.add(bed)

        if (!isAscent) {
          const water = new THREE.Mesh(
            new THREE.BoxGeometry(halfW * 2 * waterCfg.widthScale, 0.25, pieceLen),
            new THREE.MeshStandardMaterial({
              color: waterCfg.color,
              roughness: 0.2,
              metalness: 0.1,
              transparent: true,
              opacity: waterCfg.opacity,
            }),
          )
          water.position.set(xm, ym + 0.08, zm)
          water.rotation.x = pitch
          worldGroup.add(water)
        }

        const p = new THREE.Vector3(xm, ym + 0.2, zm)
        segPathPts.push(p)
        rawTrack.push({
          pos: p,
          lookAt: new THREE.Vector3(meanderX(z1), y1 + 0.8, z1 - 3.5),
          nodeIdx,
          speedMul: 1.15,
        })
      }

      addCanyonWalls(startZ, endZ, startY, endY, halfW, isNarrow ? 15 : 10.5, isAscent)

      // 路段行進軌跡線
      addTubeCurve(worldGroup, segPathPts, 0.14, isAscent ? 0xd97706 : 0x38bdf8, {
        opacity: 0.85,
      })

      const midZ = (startZ + endZ) / 2
      const midY = (startY + endY) / 2
      const midX = meanderX(midZ)

      // 特殊地形物件
      if (terrains.includes('巨石區')) {
        for (let b = 0; b < 5; b += 1) {
          const bz = startZ - ((b + 0.5) / 5) * segLen
          const bx = meanderX(bz) + (b % 2 === 0 ? -1.4 : 1.5)
          const by = startY + ((b + 0.5) / 5) * dy
          const boulder = new THREE.Mesh(
            new THREE.DodecahedronGeometry(0.85 + (b % 3) * 0.25, 0),
            darkRockMat,
          )
          boulder.position.set(bx, by + 0.55, bz)
          worldGroup.add(boulder)
        }
      }
      if (terrains.includes('營地')) {
        addTentProp(worldGroup, midX - halfW * 0.52, midY + 0.1, midZ)
        const campSprite = createLabelSprite(
          `⛺ 營地${node.campTents ? `（約 ${node.campTents} 帳）` : ''}`,
          { bgColor: 'rgba(180, 83, 9, 0.9)', borderColor: '#fde68a', fontSize: 22, scaleX: 4.5, scaleY: 1.25 },
        )
        campSprite.position.set(midX - halfW * 0.52, midY + 2.8, midZ)
        worldGroup.add(campSprite)
      }
      if (terrains.includes('跳水')) {
        const jumpPts = [
          new THREE.Vector3(midX - 1.2, midY + 1.8, midZ + 2),
          new THREE.Vector3(midX, midY + 3.2, midZ),
          new THREE.Vector3(midX + 0.4, midY + 0.2, midZ - 2.4),
        ]
        addTubeCurve(worldGroup, jumpPts, 0.12, 0x38bdf8, { emissive: 0x0284c7, emissiveIntensity: 0.4 })
        const jmpSprite = createLabelSprite(
          `🏊 跳水${node.jumpHeight ? ` ${node.jumpHeight}m` : ''}`,
          { bgColor: 'rgba(2, 132, 199, 0.9)', borderColor: '#bae6fd', fontSize: 22, scaleX: 4.0, scaleY: 1.2 },
        )
        jmpSprite.position.set(midX, midY + 4.3, midZ)
        worldGroup.add(jmpSprite)
      }
      if (terrains.includes('高繞／撤退點')) {
        const escSide = node.escapeSide || '左岸'
        const dir = escSide === '右岸' ? 1 : -1
        addTubeCurve(
          worldGroup,
          [
            new THREE.Vector3(midX, midY + 0.3, midZ),
            new THREE.Vector3(midX + dir * (halfW + 1.2), midY + 3.2, midZ - 1),
            new THREE.Vector3(midX + dir * (halfW + 4.2), midY + 6.8, midZ - 2),
          ],
          0.16,
          0x22c55e,
        )
        const escSprite = createLabelSprite(`🚪 撤退點（${escSide}）`, {
          bgColor: 'rgba(21, 128, 61, 0.9)',
          borderColor: '#86efac',
          fontSize: 22,
          scaleX: 4.5,
          scaleY: 1.2,
        })
        escSprite.position.set(midX + dir * (halfW + 3.2), midY + 8.2, midZ - 1.5)
        worldGroup.add(escSprite)
      }
      if (terrains.includes('支流匯入')) {
        addTubeCurve(
          worldGroup,
          [
            new THREE.Vector3(midX + halfW + 5.5, midY + 4.2, midZ + 2),
            new THREE.Vector3(midX + halfW * 0.6, midY + 0.3, midZ),
          ],
          0.55,
          0x38bdf8,
          { opacity: 0.72 },
        )
      }
      if (Array.isArray(node.hazards) && node.hazards.length > 0) {
        addHazardWarningRing(worldGroup, midX, midY, midZ, 2.3, node.hazards.join('・'))
      }

      nodeFocusInfo.push({
        nodeIdx,
        focusPos: new THREE.Vector3(midX, midY + 1.2, midZ),
        camOffset: new THREE.Vector3(9, 8.5, 13),
      })

      curZ = endZ
      curY = endY
    } else {
      // ===== 瀑布節點（支援 8 種型態＋左右岸 HandLine＋多組固定點＋中繼站＋高繞） =====
      const rawH = Math.max(3, Number(node.height) || 15)
      // 依真實高度比例縮放（讓 5m 小瀑與 60m 大瀑一眼有明顯震撼落差，同時不會拉太長）
      const dropH = Math.min(34, Math.max(4.5, rawH * 0.52))
      const shape = node.shape || 'vertical'
      const isBypass = shape === 'bypass'
      const halfW = 4.6

      // 不同瀑布外型的水平延伸距離
      let horizRun = 2.4
      if (shape === 'sloped' || shape === 'vegetated-slope') horizRun = dropH * 0.82
      else if (shape === 's-curve') horizRun = dropH * 0.68
      else if (shape === 'stepped') horizRun = dropH * 0.72
      else if (shape === 'overhang') horizRun = 1.6
      else if (shape === 'bypass') horizRun = Math.max(8, dropH * 0.65)

      const poolLen = isBypass ? 4.5 : 8.5
      const topZ = curZ
      const botZ = curZ - horizRun
      const topY = curY
      const botY = curY - dropH
      const topX = meanderX(topZ)
      const botX = meanderX(botZ)

      // 1. 瀑布岩壁本體
      const cliffMat =
        shape === 'vegetated-rock'
          ? mossWallMat
          : shape === 'vegetated-slope'
            ? earthSlopeMat
            : darkRockMat

      if (shape === 'stepped') {
        const steps = 3
        for (let k = 0; k < steps; k += 1) {
          const sy = topY - ((k + 0.5) / steps) * dropH
          const sz = topZ - ((k + 0.5) / steps) * horizRun
          const sx = meanderX(sz)
          const stepMesh = new THREE.Mesh(
            new THREE.BoxGeometry(halfW * 2.1, dropH / steps + 0.8, horizRun / steps + 1.4),
            cliffMat,
          )
          stepMesh.position.set(sx, sy - 0.3, sz + 0.5)
          worldGroup.add(stepMesh)
        }
      } else if (shape === 'overhang') {
        // 上緣突出唇部 + 內凹岩穴
        const lip = new THREE.Mesh(new THREE.BoxGeometry(halfW * 2.1, 2.2, 4.2), cliffMat)
        lip.position.set(topX, topY - 1.1, topZ - 0.5)
        worldGroup.add(lip)
        const backWall = new THREE.Mesh(
          new THREE.BoxGeometry(halfW * 2.1, dropH, 3.0),
          darkRockMat,
        )
        backWall.position.set(topX, topY - dropH / 2, topZ + 2.2)
        worldGroup.add(backWall)
      } else {
        const cliffLen = Math.hypot(horizRun, dropH)
        const cliffMesh = new THREE.Mesh(
          new THREE.BoxGeometry(halfW * 2.1, cliffLen + 1.2, 3.4),
          cliffMat,
        )
        const tilt = Math.atan2(horizRun, dropH)
        cliffMesh.position.set((topX + botX) / 2, (topY + botY) / 2, (topZ + botZ) / 2 + 1.4)
        cliffMesh.rotation.x = tilt
        worldGroup.add(cliffMesh)
      }

      // 植被點綴
      if (shape === 'vegetated-rock' || shape === 'vegetated-slope') {
        for (let v = 0; v < 5; v += 1) {
          const f = (v + 0.5) / 5
          addFoliageCluster(
            worldGroup,
            topX + (v % 2 === 0 ? -halfW * 0.65 : halfW * 0.65),
            topY - f * dropH,
            topZ - f * horizRun,
            1.05,
          )
        }
      }

      // 2. 瀑布水幕＋動態水花粒子
      const waterCurvePts = []
      const waterSub = 8
      for (let i = 0; i <= waterSub; i += 1) {
        const f = i / waterSub
        let wx = topX + (botX - topX) * f
        if (shape === 's-curve') {
          wx += Math.sin(f * Math.PI * 2) * 1.9
        }
        const wy = topY - f * dropH
        const wz =
          shape === 'overhang'
            ? topZ - 1.7 - f * 0.9
            : topZ - f * horizRun - 0.4
        waterCurvePts.push(new THREE.Vector3(wx, wy, wz))
      }
      addTubeCurve(worldGroup, waterCurvePts, isBypass ? 0.55 : 0.95, 0xbae6fd, {
        emissive: 0x38bdf8,
        emissiveIntensity: 0.28,
        opacity: 0.82,
      })
      addWaterfallParticles(
        worldGroup,
        topX,
        topY,
        shape === 'overhang' ? topZ - 1.8 : topZ - 0.5,
        dropH,
        shape === 'overhang' ? 0.8 : horizRun,
        isBypass ? 1.5 : 2.6,
      )

      // 3. 瀑底水潭＋左右岩壁
      const poolEndZ = botZ - poolLen
      const poolMidZ = (botZ + poolEndZ) / 2
      const poolX = meanderX(poolMidZ)
      const baseWaterCfg = getWaterAppearance(node.baseWaterDepth)

      const poolFloor = new THREE.Mesh(
        new THREE.BoxGeometry(halfW * 2.2, 1.4, poolLen + 2.5),
        floorMat,
      )
      poolFloor.position.set(poolX, botY - 0.7, poolMidZ)
      worldGroup.add(poolFloor)

      const poolSurface = new THREE.Mesh(
        new THREE.BoxGeometry(halfW * 2.0 * Math.max(0.75, baseWaterCfg.widthScale), 0.3, poolLen + 1.5),
        new THREE.MeshStandardMaterial({
          color: baseWaterCfg.color,
          roughness: 0.18,
          transparent: true,
          opacity: baseWaterCfg.opacity,
        }),
      )
      poolSurface.position.set(poolX, botY + 0.1, poolMidZ)
      worldGroup.add(poolSurface)

      addCanyonWalls(topZ + 1, poolEndZ, topY, botY, halfW, Math.max(12, dropH * 0.75 + 8))

      // 4. 技術系統：高繞 OR HandLine ＋ 多岸別固定點 ＋ 中繼站分段
      const wfTrackPts = []
      if (isBypass) {
        const bSide = node.bypassSide || '左岸'
        const bDir = bSide === '右岸' ? 1 : -1
        const bypassPts = [
          new THREE.Vector3(topX, topY + 0.3, topZ + 1.5),
          new THREE.Vector3(topX + bDir * (halfW + 1.6), topY + 2.6, topZ - horizRun * 0.25),
          new THREE.Vector3(botX + bDir * (halfW + 2.6), (topY + botY) / 2 + 2.8, topZ - horizRun * 0.65),
          new THREE.Vector3(botX + bDir * (halfW * 0.8), botY + 1.2, botZ - 1.5),
          new THREE.Vector3(poolX, botY + 0.3, poolEndZ + 1.2),
        ]
        addTubeCurve(worldGroup, bypassPts, 0.2, 0x22c55e, {
          emissive: 0x15803d,
          emissiveIntensity: 0.35,
        })
        const curve = new THREE.CatmullRomCurve3(bypassPts)
        for (let i = 0; i <= 14; i += 1) {
          wfTrackPts.push(curve.getPoint(i / 14))
        }
      } else {
        // HandLine 進站保護線
        const handlines = Array.isArray(node.handlines) ? node.handlines : []
        handlines.forEach((hl) => {
          const hx = topX + sideToOffsetX(hl.side, halfW)
          const hlPts = [
            new THREE.Vector3(hx, topY + 0.85, topZ + 4.2),
            new THREE.Vector3(hx, topY + 0.75, topZ + 2.0),
            new THREE.Vector3(hx, topY + 0.65, topZ + 0.2),
          ]
          addTubeCurve(worldGroup, hlPts, 0.13, 0xfacc15, {
            emissive: 0xca8a04,
            emissiveIntensity: 0.45,
          })
          addAnchorProp(worldGroup, hx, topY, topZ + 4.2, hl.category)
        })

        // 固定點與主垂降繩（含中繼站 relays）
        const anchors = Array.isArray(node.anchors) ? node.anchors : []
        let primaryRopeCurve = null

        anchors.forEach((anc, aIdx) => {
          const ax = topX + sideToOffsetX(anc.side, halfW)
          const bx = botX + sideToOffsetX(anc.side, halfW * 0.85)
          addAnchorProp(worldGroup, ax, topY, topZ + 0.1, anc.category)

          const ropePts = [new THREE.Vector3(ax, topY + 0.55, topZ - 0.15)]
          const relays = Array.isArray(anc.relays) ? anc.relays : []
          let accDropM = 0

          relays.forEach((rl) => {
            accDropM += Number(rl.dropM) || 10
            const frac = Math.min(0.88, Math.max(0.15, accDropM / rawH))
            const rx = ax + (bx - ax) * frac
            const ry = topY - frac * dropH
            const rz = topZ - frac * horizRun - 0.55
            ropePts.push(new THREE.Vector3(rx, ry, rz))

            // 中繼站發光標記環
            const relayRing = new THREE.Mesh(
              new THREE.TorusGeometry(0.38, 0.1, 10, 20),
              new THREE.MeshStandardMaterial({
                color: 0x22d3ee,
                emissive: 0x0891b2,
                emissiveIntensity: 0.65,
              }),
            )
            relayRing.position.set(rx, ry, rz + 0.15)
            worldGroup.add(relayRing)
          })

          ropePts.push(new THREE.Vector3(bx, botY + 0.35, botZ - 1.0))

          const ropeColor = anc.category === 'walk' ? 0x10b981 : 0xf97316
          addTubeCurve(worldGroup, ropePts, anc.category === 'walk' ? 0.14 : 0.16, ropeColor, {
            emissive: anc.category === 'walk' ? 0x047857 : 0xc2410c,
            emissiveIntensity: 0.35,
          })

          if (aIdx === 0) {
            primaryRopeCurve = new THREE.CatmullRomCurve3(ropePts)
          }
        })

        // 小人垂降動線
        const fallbackPts = [
          new THREE.Vector3(topX, topY + 0.4, topZ + 0.5),
          new THREE.Vector3(botX, botY + 0.35, botZ - 1.2),
        ]
        const descentCurve = primaryRopeCurve || new THREE.CatmullRomCurve3(fallbackPts)
        for (let i = 0; i <= 14; i += 1) {
          wfTrackPts.push(descentCurve.getPoint(i / 14))
        }
        wfTrackPts.push(new THREE.Vector3(poolX, botY + 0.25, poolEndZ + 1.0))

        // 瀑底危險光圈
        if (Array.isArray(node.baseHazards) && node.baseHazards.length > 0) {
          addHazardWarningRing(
            worldGroup,
            poolX,
            botY,
            botZ - 2.6,
            2.6,
            node.baseHazards.join('・'),
          )
        }
      }

      // 5. 瀑布漂浮 3D 標題牌（一眼看懂編號、高度、型態與主要岸別）
      const primarySideText = isBypass
        ? `${node.bypassSide || '左岸'}高繞`
        : node.anchors?.[0]
          ? `${node.anchors[0].side} ${ANCHOR_CAT_LABELS[node.anchors[0].category] || ''}${node.anchors[0].detail || ''}`
          : ''
      const wfLabel = createLabelSprite(
        `${node._badge} · ${rawH}m ${SHAPE_LABELS[shape] || ''}${primarySideText ? `\n${primarySideText}` : ''}`,
        {
          bgColor: isBypass ? 'rgba(21, 128, 61, 0.92)' : 'rgba(15, 23, 42, 0.9)',
          borderColor: isBypass ? '#86efac' : '#f97316',
          fontSize: 25,
          scaleX: 5.8,
          scaleY: 1.75,
        },
      )
      wfLabel.position.set(topX, topY + 3.8, topZ - 0.5)
      worldGroup.add(wfLabel)

      // 寫入導覽鏡頭樣本（瀑布段自動減速 0.48x 讓大家細看地形與架站）
      wfTrackPts.forEach((pt, pIdx) => {
        const nextPt = wfTrackPts[Math.min(wfTrackPts.length - 1, pIdx + 1)]
        rawTrack.push({
          pos: pt,
          lookAt: new THREE.Vector3(
            (topX + botX) / 2,
            Math.max(botY + 1.2, pt.y - 1.5),
            nextPt.z - 1.5,
          ),
          nodeIdx,
          speedMul: 0.48,
        })
      })

      nodeFocusInfo.push({
        nodeIdx,
        focusPos: new THREE.Vector3((topX + botX) / 2, (topY + botY) / 2 + 1.5, (topZ + botZ) / 2),
        camOffset: new THREE.Vector3(
          Math.max(10, dropH * 0.55),
          Math.max(6, dropH * 0.45),
          Math.max(12, dropH * 0.7),
        ),
      })

      curZ = poolEndZ
      curY = botY
    }
  })

  // 建立等權重進度取樣，讓播放條與跳轉精準對應
  tourSamples = rawTrack.map((s, i) => ({
    ...s,
    t: rawTrack.length > 1 ? i / (rawTrack.length - 1) : 0,
  }))

  // 記錄各節點進度位置
  nodeFocusInfo.forEach((info) => {
    const firstSample = tourSamples.find((s) => s.nodeIdx === info.nodeIdx)
    info.t = firstSample ? firstSample.t : 0
  })

  // 初始攝影機定位到起點或全覽
  if (nodeFocusInfo.length > 0) {
    const first = nodeFocusInfo[0]
    camera.position.copy(first.focusPos).add(first.camOffset)
    controls.target.copy(first.focusPos)
    controls.update()
  }
}

// ===== 建構模式二：真實 GPX ＋ 內政部 20m DTM 3D 峽谷場景 =====
async function buildRealGpxTerrainScene(reuseTerrain = false) {
  if (!attachedGpx.value?.points?.length) return
  gpxTerrainError.value = ''
  isBuildingGpxTerrain.value = true

  try {
    if (!reuseTerrain || !cachedDtmTerrain) {
      cachedDtmTerrain = await buildDtmTerrainForGpx(attachedGpx.value.points, { gridSize: 112 })
    }
    const terrain = cachedDtmTerrain
    terrainInfoText.value = `${terrain.hasDtm ? '內政部 20m DTM 真實高程' : 'GPX 高程插值'} ＋ ${terrain.hasSatellite ? '空拍衛星影像' : '等高線暈渲圖'}（海拔 ${Math.round(terrain.minEle)}～${Math.round(terrain.maxEle)} m）`

    clearWorldGroup()

    // 1. 建立 3D 地形網格
    const geo = new THREE.PlaneGeometry(
      terrain.sceneWidth,
      terrain.sceneDepth,
      terrain.segsX,
      terrain.segsZ,
    )
    geo.rotateX(-Math.PI / 2)
    const posAttr = geo.attributes.position
    for (let i = 0; i < posAttr.count; i += 1) {
      const h = terrain.heights[i]
      posAttr.setY(i, (h - terrain.minEle) * terrain.eleScale)
    }
    geo.computeVertexNormals()

    const texture = new THREE.CanvasTexture(terrain.textureCanvas)
    texture.colorSpace = THREE.SRGBColorSpace
    texture.anisotropy = 4
    const terrainMat = new THREE.MeshStandardMaterial({
      map: texture,
      roughness: 0.92,
      metalness: 0.02,
    })
    const terrainMesh = new THREE.Mesh(geo, terrainMat)
    worldGroup.add(terrainMesh)

    // 地形底台裙邊（視覺更像精緻沙盤）
    const baseBox = new THREE.Mesh(
      new THREE.BoxGeometry(terrain.sceneWidth, 3.5, terrain.sceneDepth),
      new THREE.MeshStandardMaterial({ color: 0x334155, roughness: 0.95 }),
    )
    baseBox.position.y = -2.0
    worldGroup.add(baseBox)

    // 2. 投影 GPX 軌跡為立體 3D 路線
    const gpxPts = attachedGpx.value.points
    const sampleStep = Math.max(1, Math.floor(gpxPts.length / 260))
    const track3D = []
    for (let i = 0; i < gpxPts.length; i += sampleStep) {
      const p = gpxPts[i]
      const proj = terrain.projectLatLon(Number(p.lat), Number(p.lon), Number(p.ele))
      track3D.push(new THREE.Vector3(proj.x, proj.y + 0.7, proj.z))
    }
    const lastGpx = gpxPts[gpxPts.length - 1]
    const lastProj = terrain.projectLatLon(Number(lastGpx.lat), Number(lastGpx.lon), Number(lastGpx.ele))
    track3D.push(new THREE.Vector3(lastProj.x, lastProj.y + 0.7, lastProj.z))

    const gpxCurve = new THREE.CatmullRomCurve3(track3D)
    addTubeCurve(worldGroup, track3D, 0.45, 0x38bdf8, {
      emissive: 0x0284c7,
      emissiveIntensity: 0.55,
      segments: Math.min(320, track3D.length * 2),
    })

    // 3. 將每個 TOPO 瀑布疊加到真實 3D 峽谷對應位置（含左右岸方向、固定點色標、危險光圈、水幕柱）
    const nodes = visibleNodes.value
    const wfAnchorsByProgress = []
    nodes.forEach((node, nodeIdx) => {
      if (node.type !== 'waterfall') return
      const t = Math.min(0.97, Math.max(0.03, waterfallGpxProgress.value[nodeIdx] ?? 0.5))
      const pos = gpxCurve.getPointAt(t)
      const tangent = gpxCurve.getTangentAt(t).normalize()
      // 面朝下游方向（tangent）：右手法則計算右岸向量 right = tangent × up
      const rightVec = new THREE.Vector3().crossVectors(tangent, new THREE.Vector3(0, 1, 0)).normalize()

      const rawH = Math.max(3, Number(node.height) || 15)
      const isBypass = node.shape === 'bypass'
      const pillarH = Math.min(14, Math.max(3.5, rawH * 0.22))

      // 瀑布垂直水柱標記
      const pillar = new THREE.Mesh(
        new THREE.CylinderGeometry(0.6, 0.9, pillarH, 12),
        new THREE.MeshStandardMaterial({
          color: isBypass ? 0x22c55e : 0x7dd3fc,
          emissive: isBypass ? 0x15803d : 0x0284c7,
          emissiveIntensity: 0.45,
          transparent: true,
          opacity: 0.82,
        }),
      )
      pillar.position.set(pos.x, pos.y + pillarH / 2, pos.z)
      worldGroup.add(pillar)

      // 依面朝下游的左右岸標示固定點／高繞方向
      if (isBypass) {
        const dir = node.bypassSide === '右岸' ? 1 : -1
        const bPt = pos.clone().addScaledVector(rightVec, dir * 3.8).add(new THREE.Vector3(0, 2.5, 0))
        addTubeCurve(worldGroup, [pos.clone().add(new THREE.Vector3(0, 0.6, 0)), bPt], 0.25, 0x22c55e)
      } else {
        ;(node.anchors || []).forEach((anc) => {
          const dir = anc.side === '左岸' ? -1 : anc.side === '右岸' ? 1 : 0
          const aPos = pos
            .clone()
            .addScaledVector(rightVec, dir * 2.4)
            .add(new THREE.Vector3(0, pillarH * 0.72, 0))
          addAnchorProp(worldGroup, aPos.x, aPos.y, aPos.z, anc.category)
        })
        if (Array.isArray(node.baseHazards) && node.baseHazards.length > 0) {
          addHazardWarningRing(worldGroup, pos.x, pos.y + 0.3, pos.z, 2.8)
        }
      }

      const primaryAnchor = node.anchors?.[0]
      const subText = isBypass
        ? `${node.bypassSide || '左岸'}高繞`
        : primaryAnchor
          ? `${primaryAnchor.side} ${ANCHOR_CAT_LABELS[primaryAnchor.category] || ''}${primaryAnchor.detail || ''}`
          : ''
      const label = createLabelSprite(
        `${node._badge} · ${rawH}m ${SHAPE_LABELS[node.shape] || ''}${subText ? `\n${subText}` : ''}`,
        {
          bgColor: isBypass ? 'rgba(21, 128, 61, 0.92)' : 'rgba(15, 23, 42, 0.92)',
          borderColor: isBypass ? '#86efac' : '#f97316',
          fontSize: 25,
          scaleX: 7.4,
          scaleY: 2.2,
        },
      )
      label.position.set(pos.x, pos.y + pillarH + 2.6, pos.z)
      worldGroup.add(label)

      wfAnchorsByProgress.push({ nodeIdx, t, pos, tangent })
    })

    // 4. 若 GPX 含現場照片航點，也在真實 3D 峽谷插上相機標記
    for (const spot of attachedGpx.value.photoSpots || []) {
      const pProj = terrain.projectLatLon(spot.lat, spot.lon)
      const pin = new THREE.Mesh(
        new THREE.SphereGeometry(0.95, 14, 12),
        new THREE.MeshStandardMaterial({
          color: 0xf59e0b,
          emissive: 0xd97706,
          emissiveIntensity: 0.45,
        }),
      )
      pin.position.set(pProj.x, pProj.y + 2.2, pProj.z)
      worldGroup.add(pin)
      const camLbl = createLabelSprite(`📷 ${spot.name || '現場照片'}`, {
        bgColor: 'rgba(146, 64, 14, 0.9)',
        borderColor: '#fcd34d',
        fontSize: 21,
        scaleX: 5.5,
        scaleY: 1.45,
      })
      camLbl.position.set(pProj.x, pProj.y + 4.4, pProj.z)
      worldGroup.add(camLbl)
    }

    // 5. 建立平滑飛越導覽取樣，每到瀑布自動對應 activeNodeIdx 並放慢
    const totalSamples = 180
    const sortedWfs = [...wfAnchorsByProgress].sort((a, b) => a.t - b.t)

    function resolveNodeAtProgress(t) {
      if (nodes.length === 0) return 0
      if (sortedWfs.length === 0) {
        return Math.min(nodes.length - 1, Math.floor(t * nodes.length))
      }
      // 接近瀑布 4% 範圍內優先顯示該瀑布 TOPO 資訊
      for (const wf of sortedWfs) {
        if (Math.abs(t - wf.t) <= 0.045) return wf.nodeIdx
      }
      // 否則落在對應的相鄰路段
      for (let i = 0; i < sortedWfs.length; i += 1) {
        if (t < sortedWfs[i].t) {
          return Math.max(0, sortedWfs[i].nodeIdx - 1)
        }
      }
      return Math.min(nodes.length - 1, sortedWfs[sortedWfs.length - 1].nodeIdx + 1)
    }

    const rawTour = []
    for (let i = 0; i <= totalSamples; i += 1) {
      const t = i / totalSamples
      const pos = gpxCurve.getPointAt(t)
      const lookT = Math.min(1, t + 0.03)
      const lookPos = gpxCurve.getPointAt(lookT)
      const nIdx = resolveNodeAtProgress(t)
      const nearWf = sortedWfs.some((wf) => Math.abs(t - wf.t) <= 0.045)
      rawTour.push({
        pos,
        lookAt: lookPos.clone().add(new THREE.Vector3(0, 1.5, 0)),
        nodeIdx: nIdx,
        t,
        speedMul: nearWf ? 0.45 : 1.0,
      })
    }
    tourSamples = rawTour

    // 各節點跳轉焦點
    nodes.forEach((node, nodeIdx) => {
      const wfMatch = sortedWfs.find((w) => w.nodeIdx === nodeIdx)
      const targetT = wfMatch
        ? wfMatch.t
        : nodes.length > 1
          ? nodeIdx / (nodes.length - 1)
          : 0.5
      const pos = gpxCurve.getPointAt(Math.min(1, Math.max(0, targetT)))
      nodeFocusInfo.push({
        nodeIdx,
        t: targetT,
        focusPos: pos.clone().add(new THREE.Vector3(0, 2, 0)),
        camOffset: new THREE.Vector3(16, 18, 20),
      })
    })

    // 預設先給一個壯闊峽谷全覽角度再開始飛越
    setOverviewCamera()
  } catch (err) {
    gpxTerrainError.value = err.message || '建立真實 3D 峽谷失敗'
    viewMode.value = 'stylized'
    buildStylizedTopoScene()
  } finally {
    isBuildingGpxTerrain.value = false
  }
}

// ===== 攝影機控制與節點跳轉 =====
function setOverviewCamera() {
  if (!worldGroup || !camera || !controls) return
  const box = new THREE.Box3().setFromObject(worldGroup)
  if (box.isEmpty()) return
  const center = new THREE.Vector3()
  const size = new THREE.Vector3()
  box.getCenter(center)
  box.getSize(size)
  const radius = Math.max(size.x, size.y, size.z) * 0.72
  camera.position.set(center.x + radius * 0.65, center.y + radius * 0.78, center.z + radius * 0.82)
  controls.target.copy(center)
  controls.update()
}

function setCameraMode(mode) {
  cameraMode.value = mode
  if (mode === 'overview') {
    isPlaying.value = false
    setOverviewCamera()
  } else if (mode === 'follow') {
    isPlaying.value = true
  }
}

function jumpToNode(nodeIdx) {
  const info = nodeFocusInfo.find((x) => x.nodeIdx === nodeIdx)
  if (!info) return
  activeNodeIdx.value = nodeIdx
  tourProgress.value = info.t
  if (camera && controls) {
    camera.position.copy(info.focusPos).add(info.camOffset)
    controls.target.copy(info.focusPos)
    controls.update()
  }
  updateAvatarFromProgress(info.t)
}

function stepNode(delta) {
  if (visibleNodes.value.length === 0) return
  const next = Math.max(0, Math.min(visibleNodes.value.length - 1, activeNodeIdx.value + delta))
  jumpToNode(next)
}

function togglePlay() {
  if (tourSamples.length < 2) return
  if (tourProgress.value >= 0.995) {
    tourProgress.value = 0
  }
  isPlaying.value = !isPlaying.value
  if (isPlaying.value && cameraMode.value === 'overview') {
    cameraMode.value = 'follow'
  }
}

function handleScrubInput(event) {
  const val = Number(event.target.value)
  if (!Number.isFinite(val)) return
  tourProgress.value = val
  updateAvatarFromProgress(val, true)
}

function sampleTourAt(t) {
  if (tourSamples.length === 0) return null
  if (tourSamples.length === 1) return tourSamples[0]
  const clamped = Math.max(0, Math.min(1, t))
  const exact = clamped * (tourSamples.length - 1)
  const i0 = Math.floor(exact)
  const i1 = Math.min(tourSamples.length - 1, i0 + 1)
  const f = exact - i0
  const s0 = tourSamples[i0]
  const s1 = tourSamples[i1]
  return {
    pos: new THREE.Vector3().lerpVectors(s0.pos, s1.pos, f),
    lookAt: new THREE.Vector3().lerpVectors(s0.lookAt, s1.lookAt, f),
    nodeIdx: f < 0.5 ? s0.nodeIdx : s1.nodeIdx,
    speedMul: s0.speedMul + (s1.speedMul - s0.speedMul) * f,
  }
}

function updateAvatarFromProgress(t, snapCamera = false) {
  const cur = sampleTourAt(t)
  if (!cur) return
  if (avatarGroup) {
    avatarGroup.position.copy(cur.pos)
    // 面對下游前進方向
    const lookTarget = new THREE.Vector3(cur.lookAt.x, cur.pos.y, cur.lookAt.z)
    if (lookTarget.distanceToSquared(cur.pos) > 0.01) {
      avatarGroup.lookAt(lookTarget)
    }
  }
  if (activeNodeIdx.value !== cur.nodeIdx) {
    activeNodeIdx.value = cur.nodeIdx
  }
  if (snapCamera && camera && controls && cameraMode.value === 'follow') {
    const isReal = viewMode.value === 'gpx'
    const backVec = new THREE.Vector3()
      .subVectors(cur.pos, cur.lookAt)
      .setY(0)
      .normalize()
    if (backVec.lengthSq() < 0.01) backVec.set(0, 0, 1)
    const sideVec = new THREE.Vector3(-backVec.z, 0, backVec.x)
    const desiredCam = cur.pos
      .clone()
      .addScaledVector(backVec, isReal ? 19 : 13.5)
      .addScaledVector(sideVec, isReal ? 7 : 6.5)
      .add(new THREE.Vector3(0, isReal ? 15 : 8.5, 0))
    camera.position.copy(desiredCam)
    controls.target.copy(cur.pos).add(new THREE.Vector3(0, 1.4, 0))
    controls.update()
  }
}

// ===== 雲端／本機 GPX 掛載流程 =====
async function openGpxPickerPanel() {
  showGpxPicker.value = !showGpxPicker.value
  gpxTerrainError.value = ''
  if (showGpxPicker.value && cloudGpxList.value.length === 0) {
    isLoadingCloudGpxList.value = true
    try {
      const res = await fetch('/api/gpx/records', { credentials: 'same-origin' })
      const data = await res.json()
      if (res.ok && data.ok) {
        cloudGpxList.value = data.records || []
      }
    } catch {
      // 忽略錯誤，仍可上傳本機 GPX
    } finally {
      isLoadingCloudGpxList.value = false
    }
  }
}

function extractPhotoSpotsFromGpx(points, waypoints = [], annotations = []) {
  const totalDist = Math.max(0.01, Number(points[points.length - 1]?.distanceKm) || 1)
  const spots = []
  for (const item of [...(waypoints || []), ...(annotations || [])]) {
    if (!Array.isArray(item?.images) || item.images.length === 0) continue
    if (!Number.isFinite(Number(item.lat)) || !Number.isFinite(Number(item.lon))) continue
    const prog = Math.min(0.98, Math.max(0.02, (Number(item.distanceKm) || 0) / totalDist))
    spots.push({
      lat: Number(item.lat),
      lon: Number(item.lon),
      name: item.name || '現場照片',
      text: item.text || '',
      images: item.images,
      progress: prog,
    })
  }
  return spots
}

async function selectCloudGpx(rec) {
  if (!rec?.id || isBuildingGpxTerrain.value) return
  gpxTerrainError.value = ''
  isBuildingGpxTerrain.value = true
  try {
    const res = await fetch(`/api/gpx/records/${encodeURIComponent(rec.id)}`, {
      credentials: 'same-origin',
    })
    const data = await res.json()
    if (!res.ok || !data.ok || !data.record?.gpx_xml) {
      throw new Error(data.error || '讀取雲端 GPX 失敗')
    }
    const full = data.record
    const parsed = parseGpxContent(full.gpx_xml, full.title)
    const photoSpots = extractPhotoSpotsFromGpx(parsed.points, full.waypoints, full.annotations)
    attachedGpx.value = {
      title: full.title || parsed.name,
      points: parsed.points,
      photoSpots,
    }
    cachedDtmTerrain = null
    waterfallGpxProgress.value = computeAutoWaterfallProgressOnGpx(parsed.points, visibleNodes.value)
    showGpxPicker.value = false
    viewMode.value = 'gpx'
    tourProgress.value = 0
    await buildRealGpxTerrainScene(false)
    isPlaying.value = true
    cameraMode.value = 'follow'
  } catch (err) {
    gpxTerrainError.value = err.message || '載入雲端 GPX 失敗'
    isBuildingGpxTerrain.value = false
  }
}

async function handleLocalGpxFile(event) {
  const file = event.target.files?.[0]
  event.target.value = ''
  if (!file) return
  gpxTerrainError.value = ''
  isBuildingGpxTerrain.value = true
  try {
    const xmlText = await file.text()
    const parsed = parseGpxContent(xmlText, file.name.replace(/\.gpx$/i, ''))
    attachedGpx.value = {
      title: parsed.name || file.name,
      points: parsed.points,
      photoSpots: [],
    }
    cachedDtmTerrain = null
    waterfallGpxProgress.value = computeAutoWaterfallProgressOnGpx(parsed.points, visibleNodes.value)
    showGpxPicker.value = false
    viewMode.value = 'gpx'
    tourProgress.value = 0
    await buildRealGpxTerrainScene(false)
    isPlaying.value = true
    cameraMode.value = 'follow'
  } catch (err) {
    gpxTerrainError.value = err.message || '解析本機 GPX 失敗'
    isBuildingGpxTerrain.value = false
  }
}

async function switchViewMode(mode) {
  if (mode === viewMode.value) return
  if (mode === 'gpx' && !attachedGpx.value) {
    openGpxPickerPanel()
    return
  }
  viewMode.value = mode
  tourProgress.value = 0
  if (mode === 'stylized') {
    showAlignPanel.value = false
    buildStylizedTopoScene()
    updateAvatarFromProgress(0, true)
  } else {
    await buildRealGpxTerrainScene(true)
    updateAvatarFromProgress(0, true)
  }
}

let alignRebuildTimer = null
function handleWaterfallProgressAdjust(nodeIdx, event) {
  const v = Number(event.target.value)
  if (!Number.isFinite(v)) return
  waterfallGpxProgress.value = {
    ...waterfallGpxProgress.value,
    [nodeIdx]: v,
  }
  if (alignRebuildTimer) clearTimeout(alignRebuildTimer)
  alignRebuildTimer = setTimeout(() => {
    if (viewMode.value === 'gpx' && attachedGpx.value) {
      buildRealGpxTerrainScene(true)
    }
  }, 160)
}

// ===== 錄製 3D 導覽短片（WebM / MP4）=====
function toggleRecording() {
  if (isRecording.value) {
    stopRecording()
    return
  }
  if (!renderer?.domElement || typeof renderer.domElement.captureStream !== 'function') return
  try {
    const stream = renderer.domElement.captureStream(30)
    const mimeCandidates = ['video/webm;codecs=vp9', 'video/webm;codecs=vp8', 'video/webm', 'video/mp4']
    const mimeType = mimeCandidates.find((m) => window.MediaRecorder?.isTypeSupported(m)) || ''
    recordedChunks = []
    mediaRecorder = mimeType ? new MediaRecorder(stream, { mimeType }) : new MediaRecorder(stream)
    mediaRecorder.ondataavailable = (ev) => {
      if (ev.data && ev.data.size > 0) recordedChunks.push(ev.data)
    }
    mediaRecorder.onstop = () => {
      const ext = mimeType.includes('mp4') ? 'mp4' : 'webm'
      const blob = new Blob(recordedChunks, { type: mimeType || 'video/webm' })
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      const safeName = (props.routeInfo?.name || 'canyon-topo-3d').replace(/[\\/:*?"<>|]/g, '_')
      a.href = url
      a.download = `${safeName}_3D導覽.${ext}`
      document.body.appendChild(a)
      a.click()
      document.body.removeChild(a)
      URL.revokeObjectURL(url)
    }
    mediaRecorder.start(250)
    isRecording.value = true
    recordingSeconds.value = 0
    if (!isPlaying.value) {
      tourProgress.value = 0
      isPlaying.value = true
      cameraMode.value = 'follow'
    }
    recordTimer = setInterval(() => {
      recordingSeconds.value += 1
    }, 1000)
  } catch {
    isRecording.value = false
  }
}

function stopRecording() {
  if (recordTimer) {
    clearInterval(recordTimer)
    recordTimer = null
  }
  if (mediaRecorder && mediaRecorder.state !== 'inactive') {
    mediaRecorder.stop()
  }
  isRecording.value = false
}

// ===== 初始化與動畫主迴圈 =====
function initThreeEngine() {
  const container = canvasHostRef.value
  if (!container) return

  const width = Math.max(300, container.clientWidth)
  const height = Math.max(260, container.clientHeight)

  scene = new THREE.Scene()
  scene.background = new THREE.Color(0xdbeafe)
  scene.fog = new THREE.FogExp2(0xdbeafe, 0.0042)

  camera = new THREE.PerspectiveCamera(48, width / height, 0.4, 900)
  camera.position.set(14, 12, 16)

  renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true })
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2))
  renderer.setSize(width, height)
  renderer.toneMapping = THREE.ACESFilmicToneMapping
  renderer.toneMappingExposure = 1.06
  container.innerHTML = ''
  container.appendChild(renderer.domElement)

  // 光源（溫暖日光＋天空峽谷補光）
  const hemi = new THREE.HemisphereLight(0xf0f9ff, 0x475569, 1.05)
  scene.add(hemi)
  const sun = new THREE.DirectionalLight(0xfffbeb, 1.15)
  sun.position.set(45, 85, 50)
  scene.add(sun)
  const fill = new THREE.DirectionalLight(0xbae6fd, 0.42)
  fill.position.set(-40, 35, -35)
  scene.add(fill)

  controls = new OrbitControls(camera, renderer.domElement)
  controls.enableDamping = true
  controls.dampingFactor = 0.08
  controls.maxPolarAngle = Math.PI * 0.485
  controls.minDistance = 4
  controls.maxDistance = 260

  // 使用者主動拖曳旋轉時，自動轉為「自由環視」避免鏡頭跟手指搶控制權
  controls.addEventListener('start', () => {
    if (cameraMode.value === 'follow') {
      cameraMode.value = 'orbit'
    }
  })

  worldGroup = new THREE.Group()
  scene.add(worldGroup)

  avatarGroup = createCanyoneerAvatar()
  scene.add(avatarGroup)

  buildStylizedTopoScene()
  updateAvatarFromProgress(0, true)

  if (typeof ResizeObserver !== 'undefined') {
    resizeObserver = new ResizeObserver(() => {
      if (!canvasHostRef.value || !renderer || !camera) return
      const w = Math.max(240, canvasHostRef.value.clientWidth)
      const h = Math.max(220, canvasHostRef.value.clientHeight)
      camera.aspect = w / h
      camera.updateProjectionMatrix()
      renderer.setSize(w, h)
    })
    resizeObserver.observe(container)
  }

  lastFrameTs = performance.now()
  const animate = (now) => {
    animFrameId = requestAnimationFrame(animate)
    const dt = Math.min(0.05, Math.max(0.001, (now - lastFrameTs) / 1000))
    lastFrameTs = now

    // 1. 更新瀑布動態水花粒子
    for (const sys of waterParticleSystems) {
      const arr = sys.points.geometry.attributes.position.array
      const base = sys.basePositions
      const count = arr.length / 3
      for (let i = 0; i < count; i += 1) {
        let frac = base[i * 3 + 1] + dt * sys.speed
        if (frac > 1) frac -= 1
        base[i * 3 + 1] = frac
        arr[i * 3 + 1] = sys.topY - frac * sys.dropH
        arr[i * 3 + 2] = base[i * 3 + 2] - frac * sys.horizRun
      }
      sys.points.geometry.attributes.position.needsUpdate = true
    }

    // 2. 更新危險警示環脈衝
    const pulse = 1 + Math.sin(now * 0.0055) * 0.14
    for (const ring of hazardRings) {
      ring.scale.set(pulse, pulse, 1)
    }

    // 3. 推進自動巡航導覽
    if (isPlaying.value && tourSamples.length > 1) {
      const cur = sampleTourAt(tourProgress.value)
      const baseDurationSec = Math.max(14, visibleNodes.value.length * 4.2)
      const deltaT = (dt / baseDurationSec) * playbackSpeed.value * (cur?.speedMul || 1)
      let nextT = tourProgress.value + deltaT
      if (nextT >= 1) {
        nextT = 1
        isPlaying.value = false
      }
      tourProgress.value = nextT
      const nextState = sampleTourAt(nextT)
      if (nextState) {
        updateAvatarFromProgress(nextT, false)
        if (cameraMode.value === 'follow') {
          const isReal = viewMode.value === 'gpx'
          const backVec = new THREE.Vector3()
            .subVectors(nextState.pos, nextState.lookAt)
            .setY(0)
            .normalize()
          if (backVec.lengthSq() < 0.01) backVec.set(0, 0, 1)
          const sideVec = new THREE.Vector3(-backVec.z, 0, backVec.x)
          const desiredCam = nextState.pos
            .clone()
            .addScaledVector(backVec, isReal ? 19 : 13.5)
            .addScaledVector(sideVec, isReal ? 7 : 6.5)
            .add(new THREE.Vector3(0, isReal ? 15 : 8.5, 0))
          const desiredTarget = nextState.pos.clone().add(new THREE.Vector3(0, 1.4, 0))
          camera.position.lerp(desiredCam, Math.min(1, dt * 2.6))
          controls.target.lerp(desiredTarget, Math.min(1, dt * 3.4))
        }
      }
    }

    controls.update()
    renderer.render(scene, camera)
  }
  animFrameId = requestAnimationFrame(animate)
}

function handleKeydown(event) {
  if (event.key === 'Escape') {
    if (lightboxPhotoUrl.value) {
      lightboxPhotoUrl.value = ''
    } else if (showGpxPicker.value) {
      showGpxPicker.value = false
    } else {
      emit('close')
    }
  } else if (event.key === ' ' && !showGpxPicker.value) {
    event.preventDefault()
    togglePlay()
  }
}

watch(
  () => props.items,
  () => {
    if (!worldGroup) return
    if (viewMode.value === 'stylized') {
      buildStylizedTopoScene()
      updateAvatarFromProgress(tourProgress.value, false)
    } else if (attachedGpx.value) {
      waterfallGpxProgress.value = computeAutoWaterfallProgressOnGpx(
        attachedGpx.value.points,
        visibleNodes.value,
      )
      buildRealGpxTerrainScene(true)
    }
  },
  { deep: true },
)

onMounted(async () => {
  canRecordVideo.value =
    typeof window !== 'undefined' &&
    typeof window.MediaRecorder !== 'undefined' &&
    typeof HTMLCanvasElement.prototype.captureStream === 'function'
  window.addEventListener('keydown', handleKeydown)
  await nextTick()
  initThreeEngine()
})

onBeforeUnmount(() => {
  window.removeEventListener('keydown', handleKeydown)
  if (alignRebuildTimer) clearTimeout(alignRebuildTimer)
  stopRecording()
  if (animFrameId) cancelAnimationFrame(animFrameId)
  if (resizeObserver) {
    resizeObserver.disconnect()
    resizeObserver = null
  }
  clearWorldGroup()
  if (controls) {
    controls.dispose()
    controls = null
  }
  if (renderer) {
    renderer.dispose()
    renderer = null
  }
  scene = null
  camera = null
  worldGroup = null
  avatarGroup = null
})
</script>

<template>
  <Teleport to="body">
    <div
      class="topo3d-backdrop"
      role="dialog"
      aria-modal="true"
      aria-label="TOPO 3D 地形動畫預覽"
      @mousedown.self="emit('close')"
    >
      <div class="topo3d-shell">
        <!-- 頂部工具列 -->
        <header class="topo3d-header">
          <div class="topo3d-title-block">
            <h2 class="topo3d-title">
              🎬 {{ routeInfo.name || '未命名溪降路線' }} · 3D 地形動畫
            </h2>
            <span class="topo3d-sub">
              {{ stats.waterfallCount }} 座瀑布 · 最長 {{ stats.maxDrop }}m · 建議繩長 {{ stats.suggestedRope }}m
            </span>
          </div>

          <div class="topo3d-header-actions">
            <!-- 切換純 TOPO / 真實 GPX 3D 峽谷 -->
            <div class="mode-switch">
              <button
                type="button"
                :class="['mode-btn', { active: viewMode === 'stylized' }]"
                @click="switchViewMode('stylized')"
              >
                純 TOPO 峽谷
              </button>
              <button
                type="button"
                :class="['mode-btn', { active: viewMode === 'gpx' }]"
                @click="switchViewMode('gpx')"
              >
                {{ attachedGpx ? '真實 GPX 峽谷' : '＋ 掛載 GPX' }}
              </button>
            </div>

            <button
              v-if="viewMode === 'gpx' && attachedGpx"
              type="button"
              class="btn-top-chip"
              @click="openGpxPickerPanel"
            >
              換 GPX
            </button>

            <button
              v-if="viewMode === 'gpx' && waterfallNodesOnly.length > 0"
              type="button"
              :class="['btn-top-chip', { active: showAlignPanel }]"
              @click="showAlignPanel = !showAlignPanel"
            >
              微調瀑布位置
            </button>

            <button
              v-if="canRecordVideo"
              type="button"
              :class="['btn-top-chip', { recording: isRecording }]"
              @click="toggleRecording"
            >
              {{ isRecording ? `⏹ 停止錄製 (${recordingSeconds}s)` : '🎥 錄製短片' }}
            </button>

            <button type="button" class="btn-top-close" title="關閉 3D 預覽" @click="emit('close')">
              ✕
            </button>
          </div>
        </header>

        <!-- 3D 畫布主區域 -->
        <div class="topo3d-stage">
          <div ref="canvasHostRef" class="topo3d-canvas-host"></div>

          <!-- 建置真實 20m DTM 地形中遮罩 -->
          <div v-if="isBuildingGpxTerrain" class="stage-loading-overlay">
            <span class="stage-spinner"></span>
            <span>正在讀取 20m DTM 地形圖磚與空拍影像，建構真實 3D 峽谷中...</span>
          </div>

          <!-- 錯誤訊息提示 -->
          <div v-if="gpxTerrainError" class="stage-error-pill">
            ⚠️ {{ gpxTerrainError }}
          </div>

          <!-- 左上角模式與操作小提示 -->
          <div class="stage-corner-info">
            <span class="corner-pill">
              {{
                viewMode === 'gpx' && attachedGpx
                  ? `🗺️ ${attachedGpx.title}（${terrainInfoText || '真實 20m DTM 地形'}）`
                  : '🧭 單指旋轉 / 雙指縮放 · 左右岸皆以面朝下游為準'
              }}
            </span>
          </div>

          <!-- 右上角視角快速切換 -->
          <div class="stage-cam-bar">
            <button
              type="button"
              :class="['cam-btn', { active: cameraMode === 'follow' }]"
              @click="setCameraMode('follow')"
            >
              跟隨導覽
            </button>
            <button
              type="button"
              :class="['cam-btn', { active: cameraMode === 'orbit' }]"
              @click="setCameraMode('orbit')"
            >
              自由環視
            </button>
            <button
              type="button"
              :class="['cam-btn', { active: cameraMode === 'overview' }]"
              @click="setCameraMode('overview')"
            >
              全覽俯視
            </button>
          </div>

          <!-- GPX 選擇面板（從站內雲端 GPX 庫選取或上傳本機 .gpx） -->
          <div v-if="showGpxPicker" class="floating-panel gpx-picker-panel">
            <div class="fp-header">
              <strong>🗺️ 掛載 GPX 升級為真實 20m DTM 3D 峽谷</strong>
              <button type="button" class="fp-close" @click="showGpxPicker = false">✕</button>
            </div>
            <p class="fp-desc">
              選擇站內已上傳的 GPX（若有照片航點也會一併顯示），或直接選取本機 <code>.gpx</code> 檔案，將 TOPO 瀑布資訊疊加到真實台灣峽谷中：
            </p>
            <label class="btn-upload-local-gpx">
              📂 選擇本機 .gpx 檔案
              <input type="file" accept=".gpx" hidden @change="handleLocalGpxFile" />
            </label>

            <div class="cloud-gpx-title">站內雲端 GPX 庫</div>
            <div v-if="isLoadingCloudGpxList" class="fp-empty">讀取雲端 GPX 清單中...</div>
            <div v-else-if="cloudGpxList.length === 0" class="fp-empty">
              目前尚無雲端 GPX 紀錄，可使用上方按鈕上傳本機 .gpx。
            </div>
            <div v-else class="cloud-gpx-list">
              <button
                v-for="rec in cloudGpxList"
                :key="rec.id"
                type="button"
                class="cloud-gpx-item"
                @click="selectCloudGpx(rec)"
              >
                <span class="cgi-title">{{ rec.title }}</span>
                <span class="cgi-meta">
                  {{ rec.distance_km }}km · +{{ rec.ascent_m }}m / -{{ rec.descent_m }}m
                  <template v-if="rec.photo_count"> · 📷{{ rec.photo_count }}</template>
                </span>
              </button>
            </div>
          </div>

          <!-- 瀑布對位微調面板（真實 GPX 模式） -->
          <div v-if="showAlignPanel && viewMode === 'gpx'" class="floating-panel align-panel">
            <div class="fp-header">
              <strong>📍 瀑布在 GPX 上的位置微調</strong>
              <button type="button" class="fp-close" @click="showAlignPanel = false">✕</button>
            </div>
            <div class="align-list">
              <div v-for="wf in waterfallNodesOnly" :key="wf.id" class="align-row">
                <div class="align-row-top">
                  <span>{{ wf._shortTitle }}</span>
                  <strong>{{ Math.round((waterfallGpxProgress[wf._displayIndex] ?? 0.5) * 100) }}%</strong>
                </div>
                <input
                  type="range"
                  min="0.03"
                  max="0.97"
                  step="0.01"
                  :value="waterfallGpxProgress[wf._displayIndex] ?? 0.5"
                  @input="handleWaterfallProgressAdjust(wf._displayIndex, $event)"
                />
              </div>
            </div>
          </div>

          <!-- 真實 GPX 模式：經過照片航點時的現場照片小浮窗 -->
          <div
            v-if="activeNodePhoto"
            class="photo-spot-card"
            @click="lightboxPhotoUrl = activeNodePhoto.images[0]"
          >
            <img :src="activeNodePhoto.images[0]" :alt="activeNodePhoto.name" />
            <div class="photo-spot-caption">
              <strong>📷 {{ activeNodePhoto.name }}</strong>
              <span v-if="activeNodePhoto.text">{{ activeNodePhoto.text }}</span>
            </div>
          </div>

          <!-- 底部浮動 TOPO 重點解說卡（HUD） -->
          <div v-if="activeNode" :class="['hud-card', { collapsed: !hudExpanded }]">
            <div class="hud-header" @click="hudExpanded = !hudExpanded">
              <div class="hud-title-wrap">
                <span
                  :class="[
                    'hud-badge',
                    activeNode.type === 'waterfall'
                      ? activeNode.shape === 'bypass'
                        ? 'is-bypass'
                        : 'is-waterfall'
                      : 'is-segment',
                  ]"
                >
                  {{ activeNode._badge }}
                </span>
                <strong class="hud-title">{{ activeNode._shortTitle }}</strong>
              </div>
              <button type="button" class="hud-toggle-btn">
                {{ hudExpanded ? '收合 ▼' : '展開 ▲' }}
              </button>
            </div>

            <div v-if="hudExpanded" class="hud-body">
              <!-- 瀑布詳細 TOPO 資訊 -->
              <template v-if="activeNode.type === 'waterfall'">
                <div class="hud-chips">
                  <span v-if="activeNode.shape !== 'bypass'" class="hud-chip chip-water">
                    瀑底水深：{{ WATER_DEPTH_LABELS[activeNode.baseWaterDepth] || '乾溪／腳踝' }}
                  </span>
                  <span
                    v-for="tag in activeNode.techTags || []"
                    :key="tag"
                    class="hud-chip chip-tech"
                  >
                    {{ tag }}
                  </span>
                  <span
                    v-for="hz in activeNode.baseHazards || []"
                    :key="hz"
                    class="hud-chip chip-danger"
                  >
                    ⚠️ {{ hz }}
                  </span>
                </div>

                <div
                  v-for="(hlText, hIdx) in formatHandlinesSummary(activeNode)"
                  :key="'hl-' + hIdx"
                  class="hud-line hud-hl"
                >
                  🟡 <strong>HandLine：</strong>{{ hlText }}
                </div>

                <div
                  v-for="(ancText, aIdx) in formatAnchorsSummary(activeNode)"
                  :key="'anc-' + aIdx"
                  class="hud-line"
                >
                  🔵 <strong>固定點：</strong>{{ ancText }}
                </div>

                <div v-if="activeNode.note" class="hud-note">📝 {{ activeNode.note }}</div>
              </template>

              <!-- 路段詳細 TOPO 資訊 -->
              <template v-else>
                <div class="hud-chips">
                  <span v-if="activeNode.slope !== 'ascent'" class="hud-chip chip-water">
                    水深：{{ WATER_DEPTH_LABELS[activeNode.waterDepth] || '乾溪／腳踝' }}
                  </span>
                  <span
                    v-for="tr in activeNode.terrains || []"
                    :key="tr"
                    class="hud-chip chip-tech"
                  >
                    {{ tr }}
                    <template v-if="tr === '跳水' && activeNode.jumpHeight">
                      ({{ activeNode.jumpHeight }}m)
                    </template>
                    <template v-if="tr === '營地' && activeNode.campTents">
                      ({{ activeNode.campTents }}帳)
                    </template>
                    <template v-if="tr === '高繞／撤退點' && activeNode.escapeSide">
                      ({{ activeNode.escapeSide }})
                    </template>
                  </span>
                  <span
                    v-for="hz in activeNode.hazards || []"
                    :key="hz"
                    class="hud-chip chip-danger"
                  >
                    ⚠️ {{ hz }}
                  </span>
                </div>
                <div v-if="activeNode.note" class="hud-note">📝 {{ activeNode.note }}</div>
              </template>
            </div>
          </div>
        </div>

        <!-- 底部導覽控制列＋節點快速跳轉 -->
        <footer class="topo3d-controls">
          <div class="node-pills-strip">
            <button
              v-for="node in visibleNodes"
              :key="node.id"
              type="button"
              :class="[
                'node-pill',
                {
                  active: activeNodeIdx === node._displayIndex,
                  'is-wf': node.type === 'waterfall',
                },
              ]"
              @click="jumpToNode(node._displayIndex)"
            >
              {{ node._badge }}
              <template v-if="node.type === 'waterfall'">{{ node.height }}m</template>
            </button>
          </div>

          <div class="playback-bar">
            <div class="playback-btns">
              <button type="button" class="pb-btn" title="上一節點" @click="stepNode(-1)">⏮</button>
              <button type="button" class="pb-btn pb-play" @click="togglePlay">
                {{ isPlaying ? '⏸ 暫停' : '▶ 播放導覽' }}
              </button>
              <button type="button" class="pb-btn" title="下一節點" @click="stepNode(1)">⏭</button>
            </div>

            <input
              type="range"
              class="tour-scrubber"
              min="0"
              max="1"
              step="0.002"
              :value="tourProgress"
              aria-label="導覽進度條"
              @input="handleScrubInput"
            />

            <div class="speed-pills">
              <button
                v-for="sp in [0.5, 1, 2]"
                :key="sp"
                type="button"
                :class="['speed-btn', { active: playbackSpeed === sp }]"
                @click="playbackSpeed = sp"
              >
                {{ sp }}x
              </button>
            </div>
          </div>
        </footer>
      </div>

      <!-- 現場照片放大燈箱 -->
      <div
        v-if="lightboxPhotoUrl"
        class="photo-lightbox"
        @mousedown.self="lightboxPhotoUrl = ''"
      >
        <img :src="lightboxPhotoUrl" alt="現場照片放大預覽" />
        <button type="button" class="photo-lightbox-close" @click="lightboxPhotoUrl = ''">✕</button>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.topo3d-backdrop {
  position: fixed;
  inset: 0;
  z-index: 2300;
  background-color: rgba(15, 23, 42, 0.72);
  backdrop-filter: blur(4px);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 14px;
}

.topo3d-shell {
  width: 100%;
  max-width: 1280px;
  height: min(92vh, 860px);
  background-color: #0f172a;
  border-radius: 16px;
  overflow: hidden;
  display: flex;
  flex-direction: column;
  box-shadow: 0 24px 48px rgba(15, 23, 42, 0.45);
  border: 1px solid rgba(148, 163, 184, 0.25);
}

.topo3d-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px 12px;
  padding: 10px 14px;
  background-color: #ffffff;
  border-bottom: 1px solid #e2e8f0;
}

.topo3d-title-block {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.topo3d-title {
  margin: 0;
  font-size: 1rem;
  font-weight: 700;
  color: #0f172a;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.topo3d-sub {
  font-size: 0.76rem;
  color: #0369a1;
  font-weight: 600;
}

.topo3d-header-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}

.mode-switch {
  display: inline-flex;
  background-color: #e2e8f0;
  padding: 3px;
  border-radius: 9px;
  gap: 3px;
}

.mode-btn {
  border: none;
  background: transparent;
  color: #475569;
  font-size: 0.78rem;
  font-weight: 700;
  padding: 5px 10px;
  border-radius: 7px;
  cursor: pointer;
}

.mode-btn.active {
  background-color: #ffffff;
  color: #0284c7;
  box-shadow: 0 1px 4px rgba(15, 23, 42, 0.12);
}

.btn-top-chip {
  background-color: #f8fafc;
  color: #334155;
  border: 1px solid #cbd5e1;
  padding: 5px 10px;
  border-radius: 8px;
  font-size: 0.78rem;
  font-weight: 600;
  cursor: pointer;
}

.btn-top-chip.active {
  background-color: #e0f2fe;
  color: #0369a1;
  border-color: #7dd3fc;
}

.btn-top-chip.recording {
  background-color: #dc2626;
  color: #ffffff;
  border-color: #dc2626;
}

.btn-top-close {
  width: 32px;
  height: 32px;
  border-radius: 8px;
  border: 1px solid #cbd5e1;
  background-color: #f8fafc;
  color: #334155;
  font-size: 1rem;
  font-weight: 700;
  cursor: pointer;
}

.btn-top-close:hover {
  background-color: #fee2e2;
  color: #dc2626;
  border-color: #fecaca;
}

.topo3d-stage {
  position: relative;
  flex: 1 1 auto;
  min-height: 260px;
  overflow: hidden;
  background-color: #dbeafe;
}

.topo3d-canvas-host {
  width: 100%;
  height: 100%;
  touch-action: none;
}

.stage-loading-overlay {
  position: absolute;
  inset: 0;
  z-index: 30;
  background-color: rgba(15, 23, 42, 0.62);
  color: #f8fafc;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 12px;
  font-size: 0.9rem;
  font-weight: 600;
  padding: 20px;
  text-align: center;
}

.stage-spinner {
  width: 28px;
  height: 28px;
  border-radius: 999px;
  border: 3px solid rgba(186, 230, 253, 0.35);
  border-top-color: #38bdf8;
  animation: t3d-spin 0.8s linear infinite;
}

@keyframes t3d-spin {
  to {
    transform: rotate(360deg);
  }
}

.stage-error-pill {
  position: absolute;
  top: 48px;
  left: 50%;
  transform: translateX(-50%);
  z-index: 26;
  background-color: #fef2f2;
  border: 1px solid #fecaca;
  color: #b91c1c;
  padding: 6px 12px;
  border-radius: 999px;
  font-size: 0.8rem;
  font-weight: 600;
  max-width: 90%;
}

.stage-corner-info {
  position: absolute;
  top: 10px;
  left: 10px;
  z-index: 15;
  pointer-events: none;
  max-width: calc(100% - 210px);
}

.corner-pill {
  display: inline-block;
  background-color: rgba(15, 23, 42, 0.72);
  color: #f8fafc;
  font-size: 0.74rem;
  font-weight: 600;
  padding: 4px 10px;
  border-radius: 999px;
  backdrop-filter: blur(4px);
}

.stage-cam-bar {
  position: absolute;
  top: 10px;
  right: 10px;
  z-index: 15;
  display: flex;
  gap: 4px;
  background-color: rgba(15, 23, 42, 0.7);
  padding: 3px;
  border-radius: 9px;
  backdrop-filter: blur(4px);
}

.cam-btn {
  border: none;
  background: transparent;
  color: #cbd5e1;
  font-size: 0.74rem;
  font-weight: 600;
  padding: 4px 8px;
  border-radius: 6px;
  cursor: pointer;
}

.cam-btn.active {
  background-color: #0284c7;
  color: #ffffff;
}

.floating-panel {
  position: absolute;
  top: 48px;
  right: 12px;
  z-index: 28;
  width: min(340px, calc(100% - 24px));
  max-height: calc(100% - 140px);
  overflow-y: auto;
  background-color: rgba(255, 255, 255, 0.96);
  border: 1px solid #cbd5e1;
  border-radius: 12px;
  padding: 12px 14px;
  box-shadow: 0 12px 28px rgba(15, 23, 42, 0.25);
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.fp-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  font-size: 0.88rem;
  color: #0f172a;
}

.fp-close {
  border: none;
  background: transparent;
  color: #64748b;
  font-size: 1rem;
  cursor: pointer;
}

.fp-desc {
  margin: 0;
  font-size: 0.78rem;
  color: #475569;
  line-height: 1.5;
}

.btn-upload-local-gpx {
  display: flex;
  align-items: center;
  justify-content: center;
  background-color: #0284c7;
  color: #ffffff;
  padding: 8px 12px;
  border-radius: 8px;
  font-size: 0.84rem;
  font-weight: 600;
  cursor: pointer;
}

.cloud-gpx-title {
  font-size: 0.78rem;
  font-weight: 700;
  color: #334155;
  padding-top: 4px;
  border-top: 1px solid #e2e8f0;
}

.fp-empty {
  font-size: 0.8rem;
  color: #64748b;
  text-align: center;
  padding: 12px 4px;
}

.cloud-gpx-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.cloud-gpx-item {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 2px;
  padding: 8px 10px;
  border-radius: 8px;
  border: 1px solid #e2e8f0;
  background-color: #f8fafc;
  cursor: pointer;
  text-align: left;
}

.cloud-gpx-item:hover {
  border-color: #0284c7;
  background-color: #f0f9ff;
}

.cgi-title {
  font-size: 0.84rem;
  font-weight: 700;
  color: #0f172a;
}

.cgi-meta {
  font-size: 0.74rem;
  color: #64748b;
}

.align-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.align-row {
  display: flex;
  flex-direction: column;
  gap: 3px;
}

.align-row-top {
  display: flex;
  justify-content: space-between;
  font-size: 0.78rem;
  color: #334155;
}

.photo-spot-card {
  position: absolute;
  top: 50px;
  left: 12px;
  z-index: 20;
  width: 156px;
  background-color: rgba(15, 23, 42, 0.86);
  border: 1.5px solid #fcd34d;
  border-radius: 10px;
  overflow: hidden;
  cursor: zoom-in;
  box-shadow: 0 8px 20px rgba(15, 23, 42, 0.35);
}

.photo-spot-card img {
  width: 100%;
  height: 96px;
  object-fit: cover;
  display: block;
}

.photo-spot-caption {
  padding: 5px 8px;
  display: flex;
  flex-direction: column;
  gap: 2px;
  color: #f8fafc;
  font-size: 0.72rem;
}

.photo-spot-caption span {
  color: #cbd5e1;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

/* 底部浮動 TOPO 解說 HUD */
.hud-card {
  position: absolute;
  left: 12px;
  bottom: 12px;
  z-index: 18;
  width: min(440px, calc(100% - 24px));
  background-color: rgba(15, 23, 42, 0.86);
  color: #f8fafc;
  border: 1px solid rgba(148, 163, 184, 0.35);
  border-radius: 12px;
  backdrop-filter: blur(6px);
  overflow: hidden;
}

.hud-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  cursor: pointer;
}

.hud-title-wrap {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.hud-badge {
  font-size: 0.72rem;
  font-weight: 700;
  padding: 2px 7px;
  border-radius: 999px;
  white-space: nowrap;
}

.hud-badge.is-waterfall {
  background-color: #ea580c;
  color: #ffffff;
}

.hud-badge.is-bypass {
  background-color: #16a34a;
  color: #ffffff;
}

.hud-badge.is-segment {
  background-color: #0284c7;
  color: #ffffff;
}

.hud-title {
  font-size: 0.88rem;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.hud-toggle-btn {
  border: none;
  background: transparent;
  color: #94a3b8;
  font-size: 0.72rem;
  font-weight: 600;
  cursor: pointer;
  white-space: nowrap;
}

.hud-body {
  padding: 0 12px 10px;
  display: flex;
  flex-direction: column;
  gap: 6px;
  font-size: 0.8rem;
  max-height: 170px;
  overflow-y: auto;
}

.hud-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
}

.hud-chip {
  font-size: 0.72rem;
  font-weight: 600;
  padding: 2px 7px;
  border-radius: 6px;
}

.chip-water {
  background-color: rgba(14, 165, 233, 0.25);
  color: #bae6fd;
  border: 1px solid rgba(56, 189, 248, 0.45);
}

.chip-tech {
  background-color: rgba(148, 163, 184, 0.22);
  color: #e2e8f0;
}

.chip-danger {
  background-color: rgba(220, 38, 38, 0.35);
  color: #fecaca;
  border: 1px solid rgba(248, 113, 113, 0.6);
}

.hud-line {
  line-height: 1.45;
  color: #e2e8f0;
}

.hud-hl {
  color: #fef08a;
}

.hud-note {
  background-color: rgba(30, 41, 59, 0.78);
  padding: 5px 8px;
  border-radius: 6px;
  color: #cbd5e1;
  line-height: 1.45;
}

/* 底部導覽列 */
.topo3d-controls {
  background-color: #ffffff;
  border-top: 1px solid #e2e8f0;
  padding: 8px 14px 10px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.node-pills-strip {
  display: flex;
  gap: 6px;
  overflow-x: auto;
  padding-bottom: 2px;
}

.node-pill {
  flex-shrink: 0;
  border: 1px solid #cbd5e1;
  background-color: #f8fafc;
  color: #334155;
  padding: 4px 10px;
  border-radius: 999px;
  font-size: 0.76rem;
  font-weight: 700;
  cursor: pointer;
}

.node-pill.is-wf {
  border-color: #fdba74;
  background-color: #fff7ed;
  color: #c2410c;
}

.node-pill.active {
  background-color: #0284c7;
  border-color: #0284c7;
  color: #ffffff;
}

.playback-bar {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.playback-btns {
  display: flex;
  align-items: center;
  gap: 6px;
}

.pb-btn {
  border: 1px solid #cbd5e1;
  background-color: #f8fafc;
  color: #0f172a;
  padding: 6px 10px;
  border-radius: 8px;
  font-size: 0.82rem;
  font-weight: 700;
  cursor: pointer;
}

.pb-play {
  background-color: #0284c7;
  border-color: #0284c7;
  color: #ffffff;
  min-width: 96px;
}

.tour-scrubber {
  flex: 1 1 160px;
  accent-color: #0284c7;
  cursor: pointer;
}

.speed-pills {
  display: inline-flex;
  background-color: #f1f5f9;
  padding: 2px;
  border-radius: 8px;
  gap: 2px;
}

.speed-btn {
  border: none;
  background: transparent;
  color: #475569;
  font-size: 0.75rem;
  font-weight: 700;
  padding: 4px 8px;
  border-radius: 6px;
  cursor: pointer;
}

.speed-btn.active {
  background-color: #ffffff;
  color: #0284c7;
  box-shadow: 0 1px 3px rgba(15, 23, 42, 0.12);
}

.photo-lightbox {
  position: fixed;
  inset: 0;
  z-index: 2500;
  background-color: rgba(15, 23, 42, 0.9);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 20px;
}

.photo-lightbox img {
  max-width: 92vw;
  max-height: 86vh;
  border-radius: 10px;
  object-fit: contain;
}

.photo-lightbox-close {
  position: fixed;
  top: 18px;
  right: 18px;
  width: 38px;
  height: 38px;
  border-radius: 999px;
  border: none;
  background-color: rgba(255, 255, 255, 0.2);
  color: #ffffff;
  font-size: 1.1rem;
  cursor: pointer;
}

@media (max-width: 640px) {
  .topo3d-backdrop {
    padding: 0;
  }

  .topo3d-shell {
    height: 100dvh;
    border-radius: 0;
    border: none;
  }

  .topo3d-header {
    padding: 8px 10px;
  }

  .topo3d-title {
    font-size: 0.9rem;
  }

  .stage-corner-info {
    display: none;
  }

  .stage-cam-bar {
    top: 8px;
    right: 8px;
  }

  .hud-card {
    left: 8px;
    bottom: 8px;
    width: calc(100% - 16px);
  }

  .topo3d-controls {
    padding: 6px 10px max(8px, env(safe-area-inset-bottom));
  }
}
</style>
