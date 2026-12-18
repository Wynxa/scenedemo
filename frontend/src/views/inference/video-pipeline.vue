<template>
  <div class="video-pipeline-page">
    <el-tabs v-model="videoMode" class="video-mode-tabs">
      <el-tab-pane label="单路视频推理" name="single" />
      <el-tab-pane label="跨摄像头关联" name="association" />
    </el-tabs>
    <CrossCameraAssociation v-if="videoMode === 'association'" />
    <div v-show="videoMode === 'single'">
    <div class="source-mode-row">
      <el-radio-group v-model="sourceMode" size="small">
        <el-radio-button value="live">实时采集</el-radio-button>
        <el-radio-button value="upload">上传视频</el-radio-button>
      </el-radio-group>
      <div v-if="sourceMode === 'upload' && liveSessionActive" class="live-running-banner">
        <span class="lr-dot" />
        实时采集正在后台运行
        <el-button size="small" text type="primary" @click="sourceMode = 'live'">查看实时画面</el-button>
      </div>
    </div>

    <LiveCapturePanel v-show="sourceMode === 'live'" @session-change="onLiveSessionChange" />

    <div v-show="sourceMode === 'upload'" class="upload-flow">
    <el-steps :active="step" align-center finish-status="success" class="page-steps">
      <el-step title="上传视频" description="选择施工现场视频文件" />
      <el-step title="抽帧采样" description="按采样率抽取关键帧" />
      <el-step title="帧级全链路推理" description="逐帧运行检测-场景图-危险推理" />
      <el-step title="结果回放" description="帧序列联动查看推理证据" />
    </el-steps>

    <el-card shadow="never" class="main-card">
      <!-- Step 1: upload -->
      <div v-if="step === 0" class="upload-row">
        <el-upload
          class="video-uploader"
          drag
          accept="video/*"
          :auto-upload="false"
          :show-file-list="false"
          :on-change="handleVideoSelect"
        >
          <div class="upload-placeholder">
            <el-icon :size="44"><VideoCameraFilled /></el-icon>
            <p>拖拽或点击上传施工现场视频</p>
            <p class="upload-hint">支持 mp4 / avi / mov / mkv，不超过 200MB</p>
          </div>
        </el-upload>

        <div class="upload-side">
          <div class="upload-side-title">或从历史视频中选择</div>
          <div v-if="historyLoading" class="history-loading"><el-skeleton :rows="3" animated /></div>
          <div v-else-if="!history.length" class="history-empty">暂无历史视频</div>
          <div v-else class="history-list">
            <div
              v-for="item in history" :key="item.id"
              class="history-item"
              @click="pickHistory(item)"
            >
              <el-icon><VideoCamera /></el-icon>
              <span class="hi-name">{{ item.fileName }}</span>
              <el-tag size="small" :type="statusTagType(item.status)">{{ statusText(item.status) }}</el-tag>
            </div>
          </div>
        </div>
      </div>

      <!-- Step 2: sampling -->
      <div v-else-if="step === 1" class="sampling-row">
        <div class="video-meta-card">
          <div class="vm-name"><el-icon><VideoCamera /></el-icon>{{ video.fileName }}</div>
          <div class="vm-grid">
            <div class="vm-item"><span class="vm-label">时长</span><span class="vm-value mono">{{ video.duration }}s</span></div>
            <div class="vm-item"><span class="vm-label">分辨率</span><span class="vm-value mono">{{ video.width }}×{{ video.height }}</span></div>
            <div class="vm-item"><span class="vm-label">源帧率</span><span class="vm-value mono">{{ video.fps }} fps</span></div>
            <div class="vm-item"><span class="vm-label">总帧数</span><span class="vm-value mono">{{ video.totalFrameCount }}</span></div>
          </div>
        </div>

        <div class="sampling-controls">
          <div class="rate-row">
            <span class="rate-label">采样率</span>
            <el-radio-group v-model="sampleFps" @change="refreshPlan">
              <el-radio-button :value="0.5">低 (0.5 fps)</el-radio-button>
              <el-radio-button :value="1">标准 (1 fps)</el-radio-button>
              <el-radio-button :value="2">高 (2 fps)</el-radio-button>
            </el-radio-group>
          </div>
          <div class="plan-summary">
            <div class="plan-stat">
              <span class="plan-value mono">{{ plan.estimatedFrames ?? '-' }}</span>
              <span class="plan-label">预估抽帧数</span>
            </div>
            <div class="plan-stat">
              <span class="plan-value mono">每 {{ plan.frameInterval ?? '-' }} 帧</span>
              <span class="plan-label">取样间隔</span>
            </div>
            <div class="plan-stat">
              <span class="plan-value mono">≤ {{ plan.maxFrames ?? 60 }}</span>
              <span class="plan-label">帧数上限</span>
            </div>
          </div>
          <div class="sampling-actions">
            <el-button @click="resetAll">重新上传</el-button>
            <el-button type="primary" :loading="extracting" @click="startExtract">
              <el-icon><Scissor /></el-icon>
              开始抽帧
            </el-button>
          </div>
        </div>
      </div>

      <!-- Step 3/4: inference & playback -->
      <div v-else class="workbench">
        <div class="workbench-side">
          <div class="side-title">
            帧序列
            <el-tag size="small" type="info">{{ frames.length }} 帧</el-tag>
          </div>
          <div class="frame-grid">
            <div
              v-for="(f, i) in frames" :key="f.id"
              class="frame-thumb"
              :class="{ active: i === currentIndex, done: f.taskStatus === 'completed', failed: f.taskStatus === 'failed' }"
              @click="selectFrame(i)"
            >
              <img :src="f.image?.fileUrl" loading="lazy" />
              <span class="ft-time mono">{{ f.timestamp.toFixed(2) }}s</span>
              <span class="ft-status" :class="f.taskStatus" />
            </div>
          </div>
          <div class="side-progress">
            <div class="progress-bar-seg">
              <span class="seg seg-done" :style="{ width: segWidths.done + '%' }" />
              <span class="seg seg-running tech-breathe" :style="{ width: segWidths.running + '%' }" />
              <span class="seg seg-failed" :style="{ width: segWidths.failed + '%' }" />
              <span class="seg seg-pending" :style="{ width: segWidths.pending + '%' }" />
            </div>
            <div class="progress-legend mono">
              <span class="pl-item"><span class="pl-dot pl-done" />完成 {{ progress.completed }}</span>
              <span v-if="progress.running" class="pl-item"><span class="pl-dot pl-running" />运行 {{ progress.running }}</span>
              <span v-if="progress.failed" class="pl-item"><span class="pl-dot pl-failed" />失败 {{ progress.failed }}</span>
              <span v-if="progress.pending" class="pl-item"><span class="pl-dot pl-pending" />待处理 {{ progress.pending }}</span>
              <span class="pl-percent">{{ progress.percent }}%</span>
            </div>
            <div v-if="batchRunning" class="progress-hint">
              <span class="pl-dot pl-running" /> 正在推理第 {{ progress.completed + progress.failed + 1 }} / {{ progress.frameTotal }} 帧…
            </div>
          </div>
        </div>

        <div class="workbench-main">
          <div class="player-header">
            <div class="player-title">
              <el-icon><Film /></el-icon>
              帧序列回放
              <span class="mono player-meta">{{ video.fileName }}</span>
            </div>
            <div class="player-actions">
              <el-button
                v-if="progress.pending > 0 || progress.failed > 0"
                size="small" type="primary" plain
                :disabled="batchRunning"
                @click="startInfer"
              >
                <el-icon><CaretRight /></el-icon>
                {{ progress.completed > 0 ? '继续推理剩余帧' : '开始全链路推理' }}
              </el-button>
              <el-button size="small" @click="resetAll">更换视频</el-button>
            </div>
          </div>

          <VideoFramePlayer
            v-model:current-index="currentIndex"
            :frames="frames"
            :objects="currentObjects"
            @frame-change="onFrameChange"
          />

          <el-tabs v-model="activeTab" class="result-tabs">
            <el-tab-pane label="工人风险报告" name="workers">
              <div v-if="workerReport" class="worker-report">
                <div class="wr-summary">
                  <div class="vs-stat">
                    <span class="vs-value mono">{{ workerReport.summary.workerCount }}</span>
                    <span class="vs-label">检出工人数</span>
                  </div>
                  <div class="vs-stat">
                    <span class="vs-value" :class="{ unsafe: workerReport.summary.unsafeWorkerCount > 0 }">{{ workerReport.summary.unsafeWorkerCount }}</span>
                    <span class="vs-label">存在不安全行为</span>
                  </div>
                  <div class="vs-stat">
                    <span class="vs-value mono">{{ (workerReport.summary.unsafeRatio * 100).toFixed(2) }}%</span>
                    <span class="vs-label">不安全行为帧占比</span>
                  </div>
                  <div class="vs-stat">
                    <span class="vs-value mono">{{ workerReport.summary.frameCount }}</span>
                    <span class="vs-label">分析帧数</span>
                  </div>
                </div>

                <div
                  v-for="worker in workerReport.workers" :key="worker.trackId"
                  class="worker-card"
                  :class="{ 'has-unsafe': worker.unsafeCount > 0 }"
                >
                  <div class="wc-head">
                    <div class="wc-title">
                      <el-icon><UserFilled /></el-icon>
                      工人 #{{ worker.workerNo }}
                      <el-tag
                        size="small" effect="dark"
                        :type="worker.unsafeCount > 0 ? 'danger' : 'success'"
                      >
                        {{ worker.unsafeCount > 0 ? formatCategory(worker.dominantCategory) : '全程安全' }}
                      </el-tag>
                    </div>
                    <div class="wc-meta mono">
                      出现 {{ worker.entryCount }} 帧 · {{ worker.firstTimestamp }}s ~ {{ worker.lastTimestamp }}s
                      <template v-if="worker.unsafeCount > 0"> · 不安全 {{ worker.unsafeCount }} 帧（{{ (worker.unsafeRatio * 100).toFixed(0) }}%）</template>
                    </div>
                  </div>

                  <div v-if="worker.unsafeCount > 0" class="wc-missing">
                    <span class="field-label">高频缺失 PPE：</span>
                    <el-tag v-for="p in worker.topMissingPpe" :key="p.name" size="small" type="danger" effect="plain">
                      {{ p.name }} × {{ p.count }}
                    </el-tag>
                  </div>

                  <div class="wc-timeline">
                    <span
                      v-for="e in worker.entries" :key="e.frameId"
                      class="tl-dot"
                      :class="{ unsafe: e.isUnsafe }"
                      :style="{ left: timelinePercent(e.timestamp) + '%' }"
                      :title="`t=${e.timestamp}s ${e.isUnsafe ? formatCategory(e.unsafeCategory) : '安全'}`"
                      @click="jumpToFrame(e)"
                    />
                    <span
                      v-for="f in frames" :key="'bg' + f.id"
                      class="tl-base"
                      :style="{ left: timelinePercent(f.timestamp) + '%' }"
                    />
                  </div>
                </div>
              </div>
              <el-empty v-else description="完成推理后生成工人级风险报告" />
            </el-tab-pane>
            <el-tab-pane label="当前帧结果" name="hazards">
              <HazardResultsPanel :worker-results="currentHazards" />
            </el-tab-pane>
            <el-tab-pane label="检测对象" name="objects">
              <el-table :data="currentObjects" stripe size="small">
                <el-table-column prop="objectIndex" label="#" width="50" />
                <el-table-column prop="labelName" label="类别" width="120">
                  <template #default="{ row }">
                    <el-tag size="small" :type="objectTagType(row.labelName)">{{ row.labelName }}</el-tag>
                  </template>
                </el-table-column>
                <el-table-column label="边界框">
                  <template #default="{ row }">
                    <code class="data-mono">{{ row.bbox.map(v => v.toFixed(0)).join(', ') }}</code>
                  </template>
                </el-table-column>
                <el-table-column prop="score" label="置信度" width="100">
                  <template #default="{ row }">{{ (row.score * 100).toFixed(2) }}%</template>
                </el-table-column>
                <el-table-column label="实际来源" min-width="140">
                  <template #default="{ row }">{{ describeDetectionSource(row) }}</template>
                </el-table-column>
              </el-table>
            </el-tab-pane>
            <el-tab-pane label="视频级汇总" name="summary">
              <div v-if="videoSummary" class="video-summary">
                <div class="vs-stat">
                  <span class="vs-value" :class="{ unsafe: videoSummary.unsafeFrames > 0 }">{{ videoSummary.unsafeFrames }}</span>
                  <span class="vs-label">不安全帧数</span>
                </div>
                <div class="vs-stat">
                  <span class="vs-value mono">{{ videoSummary.unsafeRatio }}%</span>
                  <span class="vs-label">不安全帧占比</span>
                </div>
                <div class="vs-stat">
                  <span class="vs-value risk">{{ videoSummary.peakRisk || '-' }}</span>
                  <span class="vs-label">最高风险类别</span>
                </div>
                <div class="vs-stat">
                  <span class="vs-value mono">{{ videoSummary.completedFrames }} / {{ videoSummary.totalFrames }}</span>
                  <span class="vs-label">已完成推理帧</span>
                </div>
              </div>
              <el-empty v-else description="完成推理后生成视频级风险汇总" />
            </el-tab-pane>
          </el-tabs>
        </div>
      </div>
    </el-card>
    </div>
    </div>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { CaretRight, Film, Scissor, UserFilled, VideoCamera, VideoCameraFilled } from '@element-plus/icons-vue'
import {
  extractFrames, getSamplingPlan, getVideo, getVideoFrames,
  getVideoList, getVideoStatus, getWorkerReport, inferVideo, uploadVideo,
} from '@/api/video'
import { getTaskSceneGraph, getTaskHazards } from '@/api/infer'
import VideoFramePlayer from './components/VideoFramePlayer.vue'
import HazardResultsPanel from './components/HazardResultsPanel.vue'
import CrossCameraAssociation from './components/CrossCameraAssociation.vue'
import LiveCapturePanel from './components/LiveCapturePanel.vue'
import { describeDetectionSource } from '@/config/modelCatalog'

const videoMode = ref('single')
const sourceMode = ref('live')      // live capture | uploaded video (single mode)
const liveSessionActive = ref(false)

function onLiveSessionChange(active) {
  liveSessionActive.value = active
}

const step = ref(0)          // 0 upload / 1 sampling / 2 infer+play
const video = ref(null)
const history = ref([])
const historyLoading = ref(false)

const sampleFps = ref(1)
const plan = reactive({})
const extracting = ref(false)

const frames = ref([])
const currentIndex = ref(0)
const progress = reactive({ frameTotal: 0, completed: 0, failed: 0, running: 0, pending: 0, percent: 0 })
const batchRunning = ref(false)

const activeTab = ref('workers')
const currentObjects = ref([])
const currentHazards = ref([])
const workerReport = ref(null)

let statusTimer = null
let lastPollStatus = null

const segWidths = computed(() => {
  const total = Math.max(progress.frameTotal, 1)
  return {
    done: (progress.completed / total) * 100,
    running: (progress.running / total) * 100,
    failed: (progress.failed / total) * 100,
    pending: Math.max(0, 100 - ((progress.completed + progress.running + progress.failed) / total) * 100),
  }
})

const videoSummary = computed(() => {
  const done = frames.value.filter(f => f.taskStatus === 'completed')
  if (!done.length) return null
  const unsafeFrames = done.filter(f => {
    const r = f.imageLevelResult
    return r && (r.hasUnsafeBehavior || r.unsafeWorkerCount > 0 || r.unsafe_worker_count > 0)
  }).length
  let peak = null
  let peakScore = 0
  done.forEach(f => {
    const r = f.imageLevelResult
    const cat = r?.highestRiskCategory || r?.highest_risk_category
    const score = r?.highestRiskScore || r?.highest_risk_score || 0
    if (cat && cat !== 'safe' && score > peakScore) {
      peak = cat
      peakScore = score
    }
  })
  return {
    totalFrames: frames.value.length,
    completedFrames: done.length,
    unsafeFrames,
    unsafeRatio: ((unsafeFrames * 100) / done.length).toFixed(2),
    peakRisk: peak,
  }
})

/* ---------- step 1: upload ---------- */
async function loadHistory() {
  historyLoading.value = true
  try {
    const res = await getVideoList({ pageNum: 1, pageSize: 10 })
    history.value = res.rows || []
  } catch { /* ignore */ } finally {
    historyLoading.value = false
  }
}
loadHistory()

async function handleVideoSelect(file) {
  const raw = file.raw
  if (!raw) return
  if (raw.size > 200 * 1024 * 1024) {
    ElMessage.error('视频超过 200MB 限制')
    return
  }
  const formData = new FormData()
  formData.append('file', raw)
  try {
    const data = await uploadVideo(formData)
    enterSampling(data)
    ElMessage.success('视频上传成功')
  } catch (e) {
    ElMessage.error('上传失败: ' + (e.message || '未知错误'))
  }
}

async function pickHistory(item) {
  try {
    const data = await getVideo(item.id)
    enterSampling(data.video || data)
  } catch {
    ElMessage.error('获取视频信息失败')
  }
}

function enterSampling(data) {
  if (['extracting', 'inferring'].includes(data.status)) {
    ElMessage.warning('该视频正在处理中')
    return
  }
  video.value = data
  if (data.extractedCount > 0) {
    // Resume existing extraction
    step.value = 2
    loadFrames()
    startStatusPolling()
  } else {
    step.value = 1
    refreshPlan()
  }
}

/* ---------- step 2: sampling ---------- */
async function refreshPlan() {
  try {
    const data = await getSamplingPlan(video.value.id, sampleFps.value)
    Object.assign(plan, data)
  } catch { /* ignore */ }
}

async function startExtract() {
  extracting.value = true
  try {
    await extractFrames(video.value.id, { sampleFps: sampleFps.value })
    step.value = 2
    frames.value = []
    loadFrames()
    startStatusPolling()
    ElMessage.success('抽帧任务已启动')
  } catch (e) {
    ElMessage.error('抽帧启动失败: ' + (e.message || '未知错误'))
  } finally {
    extracting.value = false
  }
}

/* ---------- step 3: inference & playback ---------- */
async function loadFrames() {
  try {
    const data = await getVideoFrames(video.value.id)
    frames.value = data.frames || []
    if (frames.value.length && step.value === 2 && !frames.value.some(f => f.taskStatus === 'completed')) {
      // stay on frames view; user clicks start
    }
    if (frames.value.length && currentIndex.value >= frames.value.length) {
      currentIndex.value = 0
    }
    await refreshProgress()
    if (currentIndex.value >= 0) {
      await loadFrameDetail(frames.value[currentIndex.value])
    }
    if (frames.value.some(f => f.taskStatus === 'completed')) {
      await loadWorkerReport()
    }
  } catch { /* ignore */ }
}

async function loadWorkerReport() {
  try {
    workerReport.value = await getWorkerReport(video.value.id)
  } catch { /* ignore */ }
}

function timelinePercent(timestamp) {
  if (!workerReport.value || !frames.value.length) return 0
  const maxT = Math.max(...frames.value.map(f => f.timestamp), 1)
  return Math.min((timestamp / maxT) * 100, 100)
}

function jumpToFrame(entry) {
  const idx = frames.value.findIndex(f => f.id === entry.frameId)
  if (idx >= 0) {
    currentIndex.value = idx
    loadFrameDetail(frames.value[idx])
  }
}

function formatCategory(category) {
  if (!category) return '-'
  return category
}

async function refreshProgress() {
  try {
    const data = await getVideoStatus(video.value.id)
    Object.assign(progress, {
      frameTotal: data.frameTotal,
      completed: data.completed,
      failed: data.failed,
      running: data.running,
      pending: data.pending,
      percent: data.percent,
    })
    const wasRunning = batchRunning.value
    const stillBusy = data.status === 'extracting' || data.status === 'inferring' || data.running > 0
    if (wasRunning && !stillBusy) {
      batchRunning.value = false
      await loadFrames()
      ElMessage.success(data.failed > 0
        ? `批量推理完成，${data.failed} 帧失败`
        : '批量推理完成')
    }
  } catch { /* ignore */ }
}

function startStatusPolling() {
  if (statusTimer) window.clearInterval(statusTimer)
  statusTimer = window.setInterval(async () => {
    const prevStatus = lastPollStatus
    try {
      const data = await getVideoStatus(video.value.id)
      lastPollStatus = data.video?.status
      Object.assign(progress, {
        frameTotal: data.frameTotal,
        completed: data.completed,
        failed: data.failed,
        running: data.running,
        pending: data.pending,
        percent: data.percent,
      })
      // extraction just finished -> refresh frame list once
      if (prevStatus === 'extracting' && lastPollStatus !== 'extracting') {
        await loadFrames()
      }
      const wasRunning = batchRunning.value
      const stillBusy = ['extracting', 'inferring'].includes(lastPollStatus) || data.running > 0
      if (wasRunning && !stillBusy) {
        batchRunning.value = false
        await loadFrames()
        ElMessage.success(data.failed > 0 ? `批量推理完成，${data.failed} 帧失败` : '批量推理完成')
      }
      if (lastPollStatus === 'completed' && prevStatus !== 'completed' && prevStatus !== 'extracting') {
        await loadWorkerReport()
      }
      // Keep frame thumbnails in sync while inference is running.
      if (lastPollStatus === 'inferring' || data.running > 0) {
        await loadFrames()
      }
    } catch { /* transient */ }
  }, 2000)
}

async function startInfer() {
  batchRunning.value = true
  startStatusPolling()
  try {
    await inferVideo(video.value.id, {})
    ElMessage.success('批量推理已启动')
    refreshProgress()
  } catch (e) {
    batchRunning.value = false
    ElMessage.error('推理启动失败: ' + (e.message || '未知错误'))
  }
}

function selectFrame(i) {
  currentIndex.value = i
  loadFrameDetail(frames.value[i])
}

async function onFrameChange(frame) {
  if (frame) await loadFrameDetail(frame)
}

const TRACK_COLORS = ['#f59e0b', '#3b82f6', '#a78bfa', '#06b6d4', '#ec4899', '#84cc16']

async function loadFrameDetail(frame) {
  currentObjects.value = []
  currentHazards.value = []
  if (!frame?.inferenceTaskId || frame.taskStatus !== 'completed') return
  try {
    const [sg, hz] = await Promise.all([
      getTaskSceneGraph(frame.inferenceTaskId),
      getTaskHazards(frame.inferenceTaskId),
    ])
    // Map detected worker object -> cross-frame track id (from worker report).
    const objectTrackMap = {}
    if (workerReport.value) {
      for (const w of workerReport.value.workers || []) {
        for (const e of w.entries || []) {
          if (e.inferenceTaskId === frame.inferenceTaskId && e.workerObjectId != null) {
            objectTrackMap[e.workerObjectId] = w.trackId
          }
        }
      }
    }
    currentObjects.value = (sg.objects || []).map(obj => {
      const isWorker = /worker|person|工人|人员/i.test(obj.labelName || '')
      const trackId = isWorker ? objectTrackMap[obj.id] : undefined
      return {
        ...obj,
        riskCategory: (hz.workerResults || []).some(w => w.workerObjectId === obj.id && w.unsafeBehaviorCategory !== 'safe')
          ? 'unsafe' : 'safe',
        trackId,
        trackLabel: trackId != null ? `工人#${(workerReport.value?.workers || []).find(w => w.trackId === trackId)?.workerNo ?? trackId + 1}` : null,
        trackColor: trackId != null ? TRACK_COLORS[trackId % TRACK_COLORS.length] : null,
      }
    })
    currentHazards.value = hz.workerResults || []
  } catch { /* ignore */ }
}

function resetAll() {
  stopPolling()
  lastPollStatus = null
  video.value = null
  frames.value = []
  currentIndex.value = 0
  step.value = 0
  batchRunning.value = false
  loadHistory()
}

/* ---------- helpers ---------- */
function statusText(status) {
  return {
    pending: '待抽帧', extracting: '抽帧中', extracted: '已抽帧',
    inferring: '推理中', completed: '已完成', failed: '失败',
  }[status] || status
}
function statusTagType(status) {
  return {
    pending: 'info', extracting: '', extracted: 'success',
    inferring: '', completed: 'success', failed: 'danger',
  }[status] || 'info'
}
function objectTagType(label) {
  if (!label) return 'info'
  if (/worker|person|工人|人员/i.test(label)) return 'warning'
  if (/helmet|vest|harness|安全帽|安全带|反光衣/i.test(label)) return 'success'
  if (/scaffold|guardrail|edge|ladder|脚手架|护栏|边缘/i.test(label)) return 'danger'
  if (/crane|excavator|machinery|吊车|挖掘机|机械/i.test(label)) return ''
  return 'info'
}

function stopPolling() {
  if (statusTimer) {
    window.clearInterval(statusTimer)
    statusTimer = null
  }
}
onBeforeUnmount(stopPolling)
</script>

<style scoped>
.video-mode-tabs { margin-bottom: 10px; }

.source-mode-row {
  display: flex;
  align-items: center;
  gap: 16px;
  margin-bottom: 12px;
  flex-wrap: wrap;
}

.live-running-banner {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
  color: var(--tech-text-secondary);
  padding: 4px 12px;
  border: 1px solid rgba(33, 214, 163, 0.35);
  border-radius: 6px;
  background: rgba(33, 214, 163, 0.06);
}
.lr-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: #21d6a3;
  box-shadow: 0 0 6px rgba(33, 214, 163, 0.9);
  animation: live-pulse 1.6s ease-in-out infinite;
}
@keyframes live-pulse {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.35; }
}

.upload-flow {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.video-pipeline-page {
  display: flex;
  flex-direction: column;
  gap: 16px;
  min-height: 100%;
}

.video-pipeline-page :deep(.main-card) {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
}
.video-pipeline-page :deep(.main-card .el-card__body) {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
}
.video-pipeline-page :deep(.main-card .el-card__body > .workbench) {
  flex: 1;
  min-height: 0;
}

.page-steps {
  background: transparent;
  border-radius: 8px;
  padding: 18px 8px 12px;
  border: 1px solid var(--tech-border-faint);
}

.main-card {
  min-height: 480px;
}

.mono {
  font-family: 'JetBrains Mono', 'Cascadia Code', 'Fira Code', monospace;
}

/* upload */
.upload-row {
  display: grid;
  grid-template-columns: 1fr 360px;
  gap: 20px;
}

.video-uploader {
  width: 100%;
}

.upload-placeholder {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
  color: var(--tech-text-faint);
  padding: 70px 0;
}

.upload-placeholder p {
  margin: 0;
  font-size: 14px;
}

.upload-hint {
  font-size: 12px !important;
  color: #cbd5e1;
}

.upload-side {
  border-left: 1px solid #f1f5f9;
  padding-left: 20px;
  display: flex;
  flex-direction: column;
}

.upload-side-title {
  font-weight: 600;
  font-size: 14px;
  color: var(--tech-text-primary);
  margin-bottom: 12px;
}

.history-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  overflow-y: auto;
  max-height: 320px;
}

.history-item {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 12px;
  border: 1px solid var(--tech-border-faint);
  border-radius: 6px;
  cursor: pointer;
  transition: all 0.2s;
  font-size: 13px;
}

.history-item:hover {
  border-color: var(--cyan-500);
  background: rgba(25, 200, 255, 0.06);
}

.hi-name {
  flex: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--tech-text-primary);
}

.history-empty {
  color: var(--tech-text-faint);
  font-size: 13px;
  text-align: center;
  padding: 40px 0;
}

/* sampling */
.sampling-row {
  display: grid;
  grid-template-columns: minmax(340px, 400px) minmax(0, 1fr);
  gap: 20px;
  align-items: start;
}

.video-meta-card {
  background: rgba(6, 21, 37, 0.5);
  border: 1px solid var(--tech-border-faint);
  border-radius: 8px;
  padding: 18px;
}

.vm-name {
  display: flex;
  align-items: center;
  gap: 8px;
  font-weight: 600;
  color: var(--tech-text-primary);
  margin-bottom: 14px;
  word-break: break-all;
}

.vm-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
}

.vm-item {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.vm-label {
  font-size: 12px;
  color: var(--tech-text-faint);
}

.vm-value {
  font-size: 14px;
  color: var(--tech-text-primary);
  font-weight: 600;
}

.sampling-controls {
  display: flex;
  flex-direction: column;
  gap: 20px;
  padding-top: 8px;
}

.rate-row {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}

.rate-label {
  font-size: 14px;
  color: var(--tech-text-secondary);
  font-weight: 500;
}

.plan-summary {
  display: flex;
  flex-wrap: wrap;
  gap: 24px 32px;
  background: rgba(6, 21, 37, 0.5);
  border: 1px solid var(--tech-border-faint);
  border-radius: 8px;
  padding: 16px 20px;
}

.plan-stat {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.plan-value {
  font-size: 18px;
  white-space: nowrap;
  font-weight: 700;
  color: var(--cyan-400);
}

.plan-label {
  font-size: 12px;
  color: var(--tech-text-secondary);
}

.sampling-actions {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
}

/* workbench */
.workbench {
  display: grid;
  grid-template-columns: 240px minmax(0, 1fr);
  gap: 20px;
  align-items: start;
}

.workbench-side {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.side-title {
  font-weight: 600;
  font-size: 14px;
  color: var(--tech-text-primary);
  display: flex;
  align-items: center;
  gap: 8px;
}

.frame-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 2px;
  align-content: start;
}

.frame-thumb {
  position: relative;
  border: 2px solid transparent;
  border-radius: 6px;
  overflow: hidden;
  cursor: pointer;
  transition: border-color 0.15s;
}

.frame-thumb.active {
  border-color: var(--cyan-500);
}

.frame-thumb.done .ft-status { background: #21d6a3; }
.frame-thumb.failed .ft-status { background: #ff5c68; }

.frame-thumb img {
  width: 100%;
  height: 64px;
  object-fit: cover;
  display: block;
  background: rgba(6, 21, 37, 0.6);
}

.ft-time {
  position: absolute;
  bottom: 2px;
  left: 4px;
  font-size: 12px;
  font-weight: 600;
  color: #eaf8ff;
  background: rgba(4, 16, 29, 0.72);
  padding: 0 4px;
  border-radius: 2px;
}

.ft-status {
  position: absolute;
  top: 4px;
  right: 4px;
  width: 9px;
  height: 9px;
  border-radius: 50%;
  background: rgba(40, 190, 255, 0.3);
}

.side-progress { display: flex; flex-direction: column; gap: 8px; }

.progress-bar-seg {
  display: flex;
  height: 10px;
  border-radius: 3px;
  overflow: hidden;
  background: rgba(6, 21, 37, 0.8);
  border: 1px solid var(--tech-border-faint);
}

.seg {
  height: 100%;
  transition: width 0.6s ease;
  min-width: 0;
}
.seg-done { background: linear-gradient(90deg, #16a34a, #21d6a3); }
.seg-running { background: linear-gradient(90deg, #19c8ff, #49e6ff); }
.seg-failed { background: linear-gradient(90deg, #cc3038, #ff5c68); }
.seg-pending { background: rgba(40, 190, 255, 0.22); }

.progress-legend {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  font-size: 12px;
  color: var(--tech-text-secondary);
  align-items: center;
}
.pl-item { display: inline-flex; align-items: center; gap: 5px; }
.pl-dot { width: 9px; height: 9px; border-radius: 50%; flex-shrink: 0; }
.pl-done { background: #21d6a3; }
.pl-running { background: #49e6ff; box-shadow: 0 0 5px rgba(73, 230, 255, 0.8); }
.pl-failed { background: #ff5c68; }
.pl-pending { background: rgba(40, 190, 255, 0.55); }
.pl-percent {
  margin-left: auto;
  font-size: 14px;
  font-weight: 700;
  color: var(--cyan-400);
}

.progress-hint {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  color: var(--tech-text-secondary);
}

.workbench-main {
  display: flex;
  flex-direction: column;
  gap: 14px;
  min-width: 0;
}

.player-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.player-title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-weight: 600;
  font-size: 15px;
  color: var(--tech-text-primary);
}

.player-meta {
  font-size: 12px;
  color: var(--tech-text-secondary);
  font-weight: 400;
}

.player-actions {
  display: flex;
  gap: 8px;
}

.result-tabs {
  border-top: 1px solid var(--tech-border-faint);
  padding-top: 4px;
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
}
.result-tabs :deep(.el-tabs__content) {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
}

/* video summary */
.video-summary {
  display: flex;
  gap: 40px;
  padding: 20px;
  background: rgba(6, 21, 37, 0.5);
  border: 1px solid var(--tech-border-faint);
  border-radius: 8px;
}

.vs-stat {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.vs-value {
  font-size: 24px;
  font-weight: 700;
  color: #21d6a3;
  font-family: 'JetBrains Mono', monospace;
}

.vs-value.unsafe {
  color: #ff5c68;
}

.vs-value.risk {
  color: var(--cyan-400);
  font-size: 15px;
}

.vs-label {
  font-size: 12px;
  color: var(--tech-text-secondary);
}

.data-mono {
  font-family: 'JetBrains Mono', monospace;
  font-size: 12px;
  background: rgba(6, 21, 37, 0.6);
  padding: 2px 6px;
  border-radius: 3px;
  color: var(--tech-text-primary);
}

/* worker report */
.worker-report {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.wr-summary {
  display: flex;
  gap: 40px;
  padding: 16px 20px;
  background: rgba(6, 21, 37, 0.5);
  border: 1px solid var(--tech-border-faint);
  border-radius: 8px;
}

.worker-card {
  border: 1px solid var(--tech-border-faint);
  border-radius: 8px;
  padding: 14px 16px;
  transition: border-color 0.2s;
}

.worker-card.has-unsafe {
  border-color: #fecaca;
  background: rgba(239, 68, 68, 0.02);
}

.wc-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.wc-title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-weight: 600;
  font-size: 14px;
  color: var(--tech-text-primary);
}

.wc-meta {
  font-family: 'JetBrains Mono', monospace;
  font-size: 12px;
  color: var(--tech-text-secondary);
}

.wc-missing {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-top: 10px;
  font-size: 12px;
}

.field-label {
  color: var(--tech-text-secondary);
}

.wc-timeline {
  position: relative;
  height: 26px;
  margin-top: 12px;
  background: rgba(6, 21, 37, 0.5);
  border-radius: 4px;
  border: 1px solid var(--tech-border-faint);
}

.tl-base {
  position: absolute;
  top: 50%;
  width: 3px;
  height: 3px;
  border-radius: 50%;
  background: rgba(40, 190, 255, 0.3);
  transform: translate(-50%, -50%);
}

.tl-dot {
  position: absolute;
  top: 50%;
  width: 9px;
  height: 9px;
  border-radius: 50%;
  background: #21d6a3;
  transform: translate(-50%, -50%);
  cursor: pointer;
  transition: transform 0.12s;
  z-index: 1;
}

.tl-dot:hover {
  transform: translate(-50%, -50%) scale(1.5);
}

.tl-dot.unsafe {
  background: #ff5c68;
  box-shadow: 0 0 5px rgba(239, 68, 68, 0.7);
}
</style>
