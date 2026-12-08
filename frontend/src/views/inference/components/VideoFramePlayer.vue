<template>
  <div class="vfp-root">
    <div class="vfp-stage">
      <img v-if="currentFrame" :src="currentFrame.image?.fileUrl" class="vfp-frame" @load="onImageLoad" />
      <div v-else class="vfp-empty">
        <el-icon :size="48"><Film /></el-icon>
        <p>抽帧后在此回放帧序列</p>
      </div>

      <!-- bbox overlay -->
      <svg v-if="currentFrame && stageW > 0" class="vfp-overlay" :viewBox="`0 0 ${stageW} ${stageH}`">
        <defs>
          <filter id="bbox-glow" x="-30%" y="-30%" width="160%" height="160%">
            <feGaussianBlur stdDeviation="4" result="blur" />
            <feMerge>
              <feMergeNode in="blur" />
              <feMergeNode in="SourceGraphic" />
            </feMerge>
          </filter>
        </defs>
        <g v-for="(box, i) in boxes" :key="i">
          <rect
            :x="box.x" :y="box.y" :width="box.w" :height="box.h"
            :fill="box.risk ? 'rgba(239,68,68,0.14)' : 'rgba(56,189,248,0.06)'"
            :stroke="box.color"
            :stroke-width="box.risk ? 4 : 3"
            rx="4"
            :filter="box.risk ? 'url(#bbox-glow)' : undefined"
            class="bbox-rect"
            :class="{ 'bbox-rect-risk': box.risk }"
          />
          <!-- corner accents -->
          <path
            v-for="(c, ci) in box.corners" :key="'c' + i + '-' + ci"
            :d="c"
            :stroke="box.color"
            :stroke-width="box.risk ? 6 : 5"
            stroke-linecap="round"
            fill="none"
          />
          <!-- label chip -->
          <rect
            :x="box.labelX" :y="box.labelY"
            :width="box.labelW" :height="26"
            :fill="box.color"
            rx="4"
            opacity="0.95"
          />
          <text
            :x="box.labelX + 7" :y="box.labelY + 18"
            :fill="box.risk ? '#ffffff' : '#0f172a'"
            font-size="13"
            font-weight="700"
            font-family="'JetBrains Mono', monospace"
          >{{ box.label }}</text>
        </g>
      </svg>

      <!-- frame badges -->
      <div v-if="currentFrame" class="vfp-badges">
        <el-tag v-if="currentFrame.taskStatus === 'completed'" type="success" size="small" effect="dark">已推理</el-tag>
        <el-tag v-else-if="currentFrame.taskStatus === 'failed'" type="danger" size="small" effect="dark">推理失败</el-tag>
        <el-tag v-else type="info" size="small">未推理</el-tag>
        <el-tag v-if="isUnsafeFrame" type="danger" size="small" effect="dark">发现不安全行为</el-tag>
      </div>
    </div>

    <!-- controls -->
    <div class="vfp-controls">
      <el-button circle size="small" :disabled="!frames.length" @click="stepBy(-1)">
        <el-icon><ArrowLeft /></el-icon>
      </el-button>
      <el-button
        type="primary" circle size="small"
        :disabled="!frames.length" @click="togglePlay"
      >
        <el-icon><VideoPause v-if="playing" /><VideoPlay v-else /></el-icon>
      </el-button>
      <el-button circle size="small" :disabled="!frames.length" @click="stepBy(1)">
        <el-icon><ArrowRight /></el-icon>
      </el-button>

      <div class="vfp-slider-wrap">
        <el-slider
          :model-value="currentIndex"
          :min="0"
          :max="Math.max(frames.length - 1, 0)"
          :show-tooltip="false"
          @input="onSliderInput"
        />
        <div class="vfp-ticks">
          <span
            v-for="(f, i) in frames" :key="f.id"
            class="vfp-tick"
            :class="{ unsafe: f.taskStatus === 'completed' && isUnsafe(f), error: f.taskStatus === 'failed' }"
            :style="{ left: (frames.length > 1 ? i * 100 / (frames.length - 1) : 0) + '%' }"
            @click="$emit('update:currentIndex', i)"
          />
        </div>
      </div>

      <span class="vfp-time mono">
        {{ currentIndex + 1 }} / {{ frames.length }}
        <template v-if="currentFrame"> · t={{ currentFrame.timestamp.toFixed(1) }}s</template>
      </span>
    </div>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { ArrowLeft, Film, VideoPause, VideoPlay } from '@element-plus/icons-vue'

const props = defineProps({
  frames: { type: Array, default: () => [] },
  currentIndex: { type: Number, default: 0 },
  objects: { type: Array, default: () => [] },   // detected objects of current frame
})
const emit = defineEmits(['update:currentIndex', 'frame-change'])

const playing = ref(false)
const stageW = ref(0)
const stageH = ref(0)
let playTimer = null

const currentFrame = computed(() => props.frames[props.currentIndex] || null)
const isUnsafeFrame = computed(() => isUnsafe(currentFrame.value))

function isUnsafe(frame) {
  const r = frame?.imageLevelResult
  return !!(r && (r.hasUnsafeBehavior || r.unsafe_worker_count > 0 || r.unsafeWorkerCount > 0))
}

function onImageLoad(e) {
  stageW.value = e.target.naturalWidth || 0
  stageH.value = e.target.naturalHeight || 0
}

const LABEL_COLORS = {
  worker: '#f59e0b', person: '#f59e0b',
  helmet: '#22c55e', vest: '#22c55e', harness: '#22c55e',
}
function boxColor(label, risk) {
  if (risk) return '#ef4444'
  const key = (label || '').toLowerCase()
  for (const [k, c] of Object.entries(LABEL_COLORS)) {
    if (key.includes(k)) return c
  }
  return '#38bdf8'
}

const boxes = computed(() => {
  if (!props.objects.length || !stageW.value) return []
  const stroke = stageW.value / 400 // scale stroke width with frame resolution
  return props.objects.map(obj => {
    const [x1, y1, x2, y2] = obj.bbox || []
    const risk = !!(obj.riskCategory && obj.riskCategory !== 'safe')
    const w = Math.max(x2 - x1, 1)
    const h = Math.max(y2 - y1, 1)
    const cornerLen = Math.min(w, h, stageW.value * 0.035)
    const corners = [
      // top-left
      `M ${x1} ${y1 + cornerLen} L ${x1} ${y1} L ${x1 + cornerLen} ${y1}`,
      // top-right
      `M ${x2 - cornerLen} ${y1} L ${x2} ${y1} L ${x2} ${y1 + cornerLen}`,
      // bottom-left
      `M ${x1} ${y2 - cornerLen} L ${x1} ${y2} L ${x1 + cornerLen} ${y2}`,
      // bottom-right
      `M ${x2 - cornerLen} ${y2} L ${x2} ${y2} L ${x2} ${y2 - cornerLen}`,
    ]
    const labelText = obj.trackLabel
      ? `${obj.trackLabel} · ${(obj.score * 100).toFixed(0)}%`
      : `${obj.labelName} ${(obj.score * 100).toFixed(0)}%`
    const labelW = Math.max(labelText.length * 8.2 + 14, 56)
    const labelY = y1 - 26 >= 0 ? y1 - 26 : y2 + 4
    return {
      label: labelText,
      x: x1, y: y1, w, h,
      corners,
      labelX: Math.min(x1, Math.max(stageW.value - labelW, 0)),
      labelY,
      labelW,
      color: obj.trackColor || boxColor(obj.labelName, risk),
      risk,
    }
  })
})

function stepBy(delta) {
  const next = Math.min(Math.max(props.currentIndex + delta, 0), props.frames.length - 1)
  if (next !== props.currentIndex) {
    emit('update:currentIndex', next)
    emit('frame-change', props.frames[next])
  }
}

function togglePlay() {
  if (playing.value) {
    stopPlay()
  } else {
    playing.value = true
    playTimer = window.setInterval(() => {
      if (props.currentIndex >= props.frames.length - 1) {
        stopPlay()
        return
      }
      stepBy(1)
    }, 1000)
  }
}

function stopPlay() {
  playing.value = false
  if (playTimer) {
    window.clearInterval(playTimer)
    playTimer = null
  }
}

function onSliderInput(value) {
  stopPlay()
  emit('update:currentIndex', value)
  emit('frame-change', props.frames[value])
}

watch(() => props.frames, stopPlay)

onBeforeUnmount(stopPlay)
</script>

<style scoped>
.vfp-root {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.vfp-stage {
  position: relative;
  background: #0f172a;
  border-radius: 8px;
  min-height: 300px;
  display: flex;
  align-items: center;
  justify-content: center;
  overflow: hidden;
}

.vfp-frame {
  max-width: 100%;
  max-height: 460px;
  object-fit: contain;
  display: block;
}

.vfp-overlay {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  pointer-events: none;
}

.bbox-rect-risk {
  animation: bbox-pulse 1.6s ease-in-out infinite;
}

@keyframes bbox-pulse {
  0%, 100% { stroke-opacity: 1; }
  50% { stroke-opacity: 0.45; }
}

.vfp-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 12px;
  color: var(--tech-text-secondary);
  padding: 80px 0;
}

.vfp-badges {
  position: absolute;
  top: 10px;
  right: 10px;
  display: flex;
  gap: 6px;
}

.vfp-controls {
  display: flex;
  align-items: center;
  gap: 10px;
}

.vfp-slider-wrap {
  flex: 1;
  position: relative;
  padding: 0 8px;
}

.vfp-ticks {
  position: absolute;
  left: 8px;
  right: 8px;
  top: 20px;
  height: 6px;
}

.vfp-tick {
  position: absolute;
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: rgba(40, 190, 255, 0.35);
  transform: translateX(-50%);
  cursor: pointer;
}

.vfp-tick.unsafe {
  background: #ef4444;
  box-shadow: 0 0 4px rgba(239, 68, 68, 0.8);
}

.vfp-tick.error {
  background: #f97316;
}

.vfp-time {
  font-family: 'JetBrains Mono', 'Cascadia Code', monospace;
  font-size: 12px;
  color: var(--tech-text-secondary);
  white-space: nowrap;
}
</style>
