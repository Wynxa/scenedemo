<template>
  <div class="association-page model-workspace">
    <el-alert v-if="!ready" type="info" :closable="false"
      :title="model?.readinessMessage || '跨摄像头关联待接入。模型就绪后可提交两路视频。'" />
    <el-card shadow="never">
      <template #header>
        <div class="bar">
          <strong>新建关联任务</strong>
          <el-tag v-if="model" effect="plain">{{ model.name }} · v{{ model.version }}</el-tag>
          <el-button size="small" @click="loadVideos">刷新素材</el-button>
        </div>
      </template>
      <el-form label-position="top" @submit.prevent="submit">
        <div class="form-settings">
          <el-form-item label="任务名称">
            <el-input v-model.trim="taskName" maxlength="128" placeholder="例如脚手架双路关联" />
          </el-form-item>
          <el-form-item label="短轨迹来源">
            <el-select popper-class="model-workspace-popper" v-model="trackletSource">
              <el-option v-if="trackletSources.includes('provided')" label="导入短轨迹" value="provided" />
              <el-option v-if="trackletSources.includes('runtime')" label="模型运行时生成" value="runtime" />
            </el-select>
          </el-form-item>
          <el-form-item v-if="methods.length" label="联合分配方法">
            <el-select popper-class="model-workspace-popper" v-model="method" clearable :placeholder="model?.capabilities?.defaultMethod || '模型默认方法'">
              <el-option v-for="item in methods" :key="item" :label="item" :value="item" />
            </el-select>
          </el-form-item>
        </div>
        <div class="two-panels">
          <section v-for="(input, index) in inputs" :key="index" class="camera-fields">
            <strong>机位 {{ index + 1 }}</strong>
            <el-form-item label="视频素材">
              <el-select popper-class="model-workspace-popper" v-model="input.videoId" filterable placeholder="从已上传的视频中选择" @change="selectInput(input)">
                <el-option v-for="video in videos" :key="video.id" :label="video.fileName" :value="video.id" />
              </el-select>
            </el-form-item>
            <div class="form-settings camera-settings">
              <el-form-item label="摄像头编号">
                <el-input v-model.trim="input.cameraId" placeholder="如 c1" />
              </el-form-item>
              <el-form-item label="起始偏移（毫秒）">
                <el-input-number v-model="input.offsetMs" :precision="0" :step="100" />
              </el-form-item>
            </div>
            <el-form-item v-if="trackletSource === 'provided'" label="轨迹集合">
              <el-select popper-class="model-workspace-popper" v-model="input.trackletSetId" :disabled="!ready || !input.videoId" placeholder="选择已导入的集合">
                <el-option v-for="set in input.sets" :key="set.trackletSetId"
                  :value="set.trackletSetId" :label="set.trackletSetId + ' · ' + set.trackletCount + ' 条轨迹'" />
              </el-select>
              <el-upload accept=".json,application/json" :auto-upload="false" :show-file-list="false"
                :disabled="!ready || !canRun || !input.videoId || input.importing" :on-change="(entry) => uploadSet(input, entry)">
                <el-button size="small" :loading="input.importing">导入 JSON</el-button>
              </el-upload>
            </el-form-item>
          </section>
        </div>
        <details class="time-range">
          <summary>设置关联时间区间</summary>
          <div class="form-settings">
            <el-form-item label="公共起点（毫秒）"><el-input-number v-model="rangeStartMs" :precision="0" /></el-form-item>
            <el-form-item label="公共终点（毫秒）"><el-input-number v-model="rangeEndMs" :precision="0" /></el-form-item>
          </div>
        </details>
        <el-button native-type="submit" type="primary" :disabled="!ready || !canRun" :loading="submitting">
          {{ mode === 'trial' ? '开始试跑' : '提交关联任务' }}
        </el-button>
      </el-form>
    </el-card>

    <el-card v-if="available || task" shadow="never">
      <template #header><div class="bar"><strong>关联任务</strong><el-button size="small" @click="loadHistory">刷新</el-button></div></template>
      <el-select popper-class="model-workspace-popper" v-model="taskId" placeholder="选择历史任务" @change="selectTask">
        <el-option v-for="item in history" :key="item.taskId" :label="item.taskName + ' · #' + item.taskId" :value="item.taskId" />
      </el-select>
      <el-button v-if="pollFailed && !task" link type="primary" @click="refreshTask(taskId, taskRequest)">重试查询</el-button>
      <div v-if="task" class="task-state">
        <el-tag :type="task.status === 'failed' ? 'danger' : task.status === 'completed' ? 'success' : 'info'">
          {{ taskLabels[task.status] || task.status }}
        </el-tag>
        <span v-if="task.method">{{ task.method }}</span>
        <span v-if="task.model?.version">v{{ task.model.version }}</span>
        <span v-if="task.status === 'running'">{{ stageLabels[task.currentStage] || task.currentStage }}</span>
        <span v-if="task.errorMessage">{{ task.errorMessage }}</span>
        <el-button v-if="pollFailed" link type="primary" @click="refreshTask(taskId, taskRequest)">重试查询</el-button>
      </div>
    </el-card>

    <div v-if="task?.status === 'completed'" class="results">
      <el-card shadow="never">
        <template #header>
          <div class="bar">
            <strong>双路回放</strong>
            <el-select popper-class="model-workspace-popper" v-model="windowKey" placeholder="选择时段 / 窗口" @change="selectWindow">
              <el-option v-for="item in windows" :key="item.windowKey"
                :label="item.period + ' / 窗口 ' + item.windowIndex" :value="item.windowKey" />
            </el-select>
          </div>
        </template>
        <el-pagination v-if="windowTotal > 20" class="paging" layout="prev, pager, next"
          :current-page="windowPage" :page-size="20" :total="windowTotal" @current-change="loadWindows" />
        <div class="two-panels">
          <section v-for="input in task.inputs || []" :key="input.videoId" class="camera-view">
            <div class="bar">
              <strong>{{ input.cameraId }} · {{ assets[input.videoId]?.fileName || '视频 ' + input.videoId }}</strong>
              <small>{{ input.offsetMs }} ms</small>
            </div>
            <div v-if="assets[input.videoId]?.fileUrl" class="video-stage">
              <div class="video-canvas" :style="{ '--ratio': assetRatio(input.videoId) }">
                <video :ref="(el) => setPlayer(input.videoId, el)" :src="assets[input.videoId].fileUrl" controls preload="metadata"
                  @loadedmetadata="seek(input.videoId, pendingSeek[input.videoId])"
                  @timeupdate="(event) => playerTimes[input.videoId] = event.target.currentTime * 1000" />
                <span v-if="overlay(input.videoId)" class="track-box" :style="overlay(input.videoId)">
                  <span>身份组 {{ selectedSlot }}</span>
                </span>
              </div>
            </div>
            <el-empty v-else description="视频暂不可回放" :image-size="45" />
          </section>
        </div>
        <div v-if="Number.isFinite(windowData?.startMs) && Number.isFinite(windowData?.endMs)" class="common-clock">
          <div class="bar"><strong>公共时间轴</strong><span>{{ timeLabel(alignedMs) }}</span></div>
          <el-slider v-model="alignedMs" :min="windowData.startMs" :max="windowData.endMs"
            :format-tooltip="timeLabel" @change="seekAligned" />
        </div>
      </el-card>
      <el-card shadow="never">
        <template #header><div class="bar"><strong>窗口内身份组</strong><small v-if="windowData">{{ windowData.period }} / 窗口 {{ windowData.windowIndex }}</small></div></template>
        <el-empty v-if="!windowData?.groups?.length && !windowData?.unassigned?.length"
          description="当前窗口无分配结果" :image-size="45" />
        <div v-for="group in windowData?.groups || []" :key="group.slot" class="group">
          <el-button class="group-button" :type="group.slot === selectedSlot ? 'primary' : ''" plain @click="selectGroup(group)">
            <strong>身份组 {{ group.slot }}</strong>
            <span>{{ group.members.map((member) => member.cameraId + ' · ' + member.sourceNodeId).join(' / ') }}</span>
          </el-button>
          <div v-if="group.slot === selectedSlot" class="member-buttons">
            <el-button v-for="member in group.members" :key="member.nodeId" size="small" link type="primary"
              @click="locateMember(member)">{{ member.cameraId }} · {{ timeLabel(member.videoStartMs) }}</el-button>
          </div>
        </div>
        <p v-if="windowData?.unassigned?.length" class="muted">未分配 {{ windowData.unassigned.length }} 条短轨迹</p>
        <template v-if="selectedGroup">
          <div v-if="pairOptions.length" class="detail">
            <strong>配对证据</strong>
            <div class="bar evidence-form">
              <el-select popper-class="model-workspace-popper" v-model="pairIndex" placeholder="选择两条轨迹">
                <el-option v-for="(pair, index) in pairOptions" :key="index" :value="index" :label="pairLabel(pair)" />
              </el-select>
              <el-button size="small" :disabled="pairIndex === null" @click="loadEvidence">查询</el-button>
            </div>
            <p v-if="evidence && !evidence.pairs?.length" class="muted">模型未返回这对轨迹的证据</p>
            <div v-for="(pair, index) in evidence?.pairs || []" :key="index" class="evidence">
              <span>同一人概率 <b>{{ percent(pair.associationProbability) }}</b></span>
              <span>不确定度 <b>{{ percent(pair.uncertainty) }}</b></span>
              <details><summary>证据参数</summary>α {{ pair.alpha }} · β {{ pair.beta }}</details>
            </div>
          </div>
          <div class="detail">
            <div class="bar"><strong>关联危险事件</strong><el-button size="small" link type="primary" @click="loadEvents(1)">查询</el-button></div>
            <p v-if="task.summary?.eventLinkStatus === 'unavailable'" class="muted">当前素材没有可关联的逐帧危险结果</p>
            <p v-else-if="events && !events.length" class="muted">该身份组没有关联危险事件</p>
            <div v-for="event in events || []" :key="event.hazardResultId" class="event">
              <span>{{ event.unsafeBehaviorCategory || '危险事件' }} · {{ timeLabel(event.videoTimeMs) }}</span>
              <el-button size="small" link type="primary" @click="locateOnTimeline(event.videoId, event.videoTimeMs)">定位画面</el-button>
            </div>
            <el-pagination v-if="eventTotal > 20" class="paging" layout="prev, pager, next"
              :current-page="eventPage" :page-size="20" :total="eventTotal" @current-change="loadEvents" />
          </div>
        </template>
      </el-card>
    </div>
  </div>
</template>

<script setup>
import { computed, reactive, ref, watch, onMounted, onBeforeUnmount } from 'vue'
import { ElMessage } from 'element-plus'
import { getModel, getModelList } from '@/api/model'
import {
  getVideo, getVideoList, importTrackletSet, getTrackletSets, createAssociationTask, getAssociationTasks, getAssociationTask,
  getAssociationWindows, getAssociationWindow, getAssociationObservations, getAssociationEvidence, getAssociationEvents,
} from '@/api/video'
import { CROSS_CAMERA_ASSOCIATION } from '@/config/modelCatalog'
import { useUserStore } from '@/store/user'

const props = defineProps({ mode: { type: String, default: 'business' }, model: { type: Object, default: null } })
const user = useUserStore()
const businessModel = ref(null)
const businessAvailable = ref(false)
const model = computed(() => props.mode === 'trial' ? props.model : businessModel.value)
const available = computed(() => props.mode === 'trial' ? Boolean(props.model?.capabilities) : businessAvailable.value)
const ready = computed(() => available.value && model.value?.readiness === 'ready')
const canRun = computed(() => ['admin', 'inspector'].some((role) => role === user.userInfo?.role || user.roles.includes(role)))
const inputs = reactive(['c1', 'c3'].map((cameraId) => ({ videoId: null, cameraId, offsetMs: 0, trackletSetId: null, sets: [], importing: false })))
const videos = ref([])
const trackletSources = computed(() => model.value?.capabilities?.trackletSources || ['provided'])
const methods = computed(() => model.value?.capabilities?.methods || [])
const taskName = ref('')
const trackletSource = ref('provided')
const method = ref('')
const rangeStartMs = ref()
const rangeEndMs = ref()
const submitting = ref(false)
const history = ref([])
const taskId = ref(null)
const task = ref(null)
const pollFailed = ref(false)
const windows = ref([])
const windowPage = ref(1)
const windowTotal = ref(0)
const windowKey = ref('')
const windowData = ref(null)
const selectedSlot = ref(null)
const selectedGroup = computed(() => windowData.value?.groups?.find((group) => group.slot === selectedSlot.value))
const pairOptions = computed(() => {
  const members = selectedGroup.value?.members || []
  return members.flatMap((member, index) => members.slice(index + 1)
    .filter((other) => other.cameraId !== member.cameraId).map((other) => [member, other]))
})
const pairIndex = ref(null)
const evidence = ref(null)
const events = ref(null)
const eventPage = ref(1)
const eventTotal = ref(0)
const assets = reactive({})
const players = {}
const pendingSeek = reactive({})
const playerTimes = reactive({})
const observations = reactive({})
const observationRequests = new Map()
const alignedMs = ref(0)
const taskLabels = { pending: '等待运行', running: '运行中', completed: '已完成', failed: '运行失败' }
const stageLabels = { prepare_tracklets: '生成短轨迹', associate: '关联中', link_events: '关联危险事件' }
let taskRequest = 0
let windowRequest = 0
let groupRequest = 0
let evidenceRequest = 0
let eventRequest = 0
let timer
let mounted = true

async function loadVideos() {
  try {
    const res = await getVideoList({ pageNum: 1, pageSize: 100 })
    if (mounted) videos.value = res.rows || []
  } catch { /* displayed by request wrapper */ }
}

async function selectInput(input) {
  input.trackletSetId = null
  input.sets = []
  if (!ready.value || !input.videoId) return
  const videoId = input.videoId
  try {
    const res = await getTrackletSets(videoId)
    if (input.videoId === videoId) input.sets = res.rows || []
  } catch { /* displayed by request wrapper */ }
}

async function uploadSet(input, entry) {
  const videoId = input.videoId
  input.importing = true
  try {
    const set = await importTrackletSet(videoId, entry.raw)
    if (input.videoId !== videoId) return
    await selectInput(input)
    if (input.videoId === videoId) input.trackletSetId = set.trackletSetId
  } catch { /* displayed by request wrapper */ }
  finally { input.importing = false }
}

async function loadHistory() {
  if (!available.value) return
  try {
    const params = { mode: props.mode, pageNum: 1, pageSize: 100 }
    if (props.mode === 'trial') params.modelId = model.value.id
    const res = await getAssociationTasks(params)
    if (mounted) history.value = res.rows || []
  } catch { /* displayed by request wrapper */ }
}

async function submit() {
  if (!ready.value || !canRun.value || submitting.value) return
  const source = trackletSource.value
  if (inputs.some((input) => !input.videoId || !input.cameraId || !Number.isInteger(input.offsetMs) ||
    (source === 'provided' && !input.trackletSetId))) {
    ElMessage.warning('请为两路视频填写摄像头、偏移和所需轨迹')
    return
  }
  if (inputs[0].videoId === inputs[1].videoId || inputs[0].cameraId === inputs[1].cameraId) {
    ElMessage.warning('请选择不同的视频及摄像头编号')
    return
  }
  if ((rangeStartMs.value != null || rangeEndMs.value != null) &&
    (!Number.isInteger(rangeStartMs.value) || !Number.isInteger(rangeEndMs.value) || rangeEndMs.value <= rangeStartMs.value)) {
    ElMessage.warning('请填写有效的公共起止时间')
    return
  }
  const payload = {
    mode: props.mode, trackletSource: source,
    inputs: inputs.map(({ videoId, cameraId, offsetMs, trackletSetId }) => ({
      videoId, cameraId, offsetMs, ...(source === 'provided' ? { trackletSetId } : {}),
    })),
  }
  if (props.mode === 'trial') payload.modelId = model.value.id
  if (taskName.value) payload.taskName = taskName.value
  if (method.value) payload.method = method.value
  if (rangeStartMs.value != null) Object.assign(payload, { rangeStartMs: rangeStartMs.value, rangeEndMs: rangeEndMs.value })
  submitting.value = true
  try {
    const res = await createAssociationTask(payload)
    if (!mounted) return
    await loadHistory()
    if (!mounted) return
    if (!history.value.some((item) => item.taskId === res.taskId)) {
      history.value.unshift({ taskId: res.taskId, taskName: taskName.value || '关联任务' })
    }
    taskId.value = res.taskId
    await selectTask(res.taskId)
  } catch { /* displayed by request wrapper */ }
  finally { submitting.value = false }
}

function resetWindow() {
  windowRequest += 1
  groupRequest += 1
  windowData.value = null
  selectedSlot.value = null
  evidence.value = null
  events.value = null
  eventTotal.value = 0
  Object.keys(observations).forEach((key) => delete observations[key])
}

async function selectTask(id) {
  window.clearTimeout(timer)
  const current = ++taskRequest
  task.value = null
  windowKey.value = ''
  windows.value = []
  windowTotal.value = 0
  resetWindow()
  Object.keys(pendingSeek).forEach((key) => delete pendingSeek[key])
  if (id) await refreshTask(id, current)
}

async function refreshTask(id, current) {
  if (current !== taskRequest || !mounted) return
  window.clearTimeout(timer)
  pollFailed.value = false
  try {
    const detail = await getAssociationTask(id)
    if (current !== taskRequest || !mounted) return
    task.value = detail
    if (detail.status === 'completed') {
      const inputAssets = await Promise.allSettled((detail.inputs || []).map((input) => getVideo(input.videoId)))
      if (current !== taskRequest || !mounted) return
      for (const asset of inputAssets) {
        if (asset.status === 'fulfilled') assets[asset.value.id] = asset.value
      }
      await loadWindows(1)
    } else if (detail.status === 'running' || detail.status === 'pending') {
      timer = window.setTimeout(() => refreshTask(id, current), 1500)
    }
  } catch {
    if (current === taskRequest) pollFailed.value = true
  }
}

async function loadWindows(page) {
  const id = taskId.value
  const current = taskRequest
  const request = ++windowRequest
  windowPage.value = page
  try {
    const res = await getAssociationWindows(id, page)
    if (current !== taskRequest || request !== windowRequest) return
    windows.value = res.rows || []
    windowTotal.value = res.total || 0
    windowKey.value = windows.value[0]?.windowKey || ''
    await selectWindow(windowKey.value)
  } catch { /* displayed by request wrapper */ }
}

async function selectWindow(key) {
  resetWindow()
  if (!key) return
  const current = windowRequest
  try {
    const data = await getAssociationWindow(taskId.value, key)
    if (current !== windowRequest) return
    windowData.value = data
    if (Number.isFinite(data.startMs)) {
      alignedMs.value = data.startMs
      seekAligned(data.startMs)
    }
    if (data.groups?.length) await selectGroup(data.groups[0])
  } catch { /* displayed by request wrapper */ }
}

async function selectGroup(group) {
  const current = ++groupRequest
  const id = taskId.value
  const key = windowKey.value
  selectedSlot.value = group.slot
  pairIndex.value = null
  evidence.value = null
  events.value = null
  eventTotal.value = 0
  Object.keys(observations).forEach((entry) => delete observations[entry])
  const membersByVideo = new Map()
  group.members.forEach((member) => {
    const members = membersByVideo.get(member.videoId) || []
    members.push(member)
    membersByVideo.set(member.videoId, members)
  })
  for (const [, members] of membersByVideo) {
    if (members.length === 1) loadObservations(id, key, members[0], current)
  }
}

async function loadObservations(id, key, member, current) {
  const req = (observationRequests.get(member.videoId) || 0) + 1
  observationRequests.set(member.videoId, req)
  try {
    const rows = []
    let page = 1
    let total = 0
    do {
      const result = await getAssociationObservations(id, key, member.nodeId, page++)
      if (current !== groupRequest || req !== observationRequests.get(member.videoId) || !result.rows?.length) break
      rows.push(...result.rows)
      total = result.total || 0
      observations[member.videoId] = [...rows]
    } while (rows.length < total)
  } catch { /* displayed by request wrapper */ }
}

function locateMember(member) {
  delete observations[member.videoId]
  loadObservations(taskId.value, windowKey.value, member, groupRequest)
  locateOnTimeline(member.videoId, member.videoStartMs)
}

function locateOnTimeline(videoId, ms) {
  if (!Number.isFinite(ms)) return
  const input = task.value?.inputs?.find((item) => item.videoId === videoId)
  if (!input) return
  alignedMs.value = ms + input.offsetMs
  seekAligned(alignedMs.value)
}

function pairLabel(pair) {
  return pair.map((entry) => entry.cameraId + ' · ' + entry.sourceNodeId).join(' / ')
}
async function loadEvidence() {
  const pair = pairOptions.value[pairIndex.value]
  if (!pair) return
  const current = groupRequest
  const req = ++evidenceRequest
  try {
    const result = await getAssociationEvidence(taskId.value, windowKey.value, pair[0].nodeId, pair[1].nodeId)
    if (current === groupRequest && req === evidenceRequest) evidence.value = result
  } catch { /* displayed by request wrapper */ }
}
async function loadEvents(page) {
  if (selectedSlot.value === null) return
  const current = groupRequest
  const req = ++eventRequest
  try {
    const result = await getAssociationEvents(taskId.value, windowKey.value, selectedSlot.value, page)
    if (current !== groupRequest || req !== eventRequest) return
    events.value = result.rows || []
    eventTotal.value = result.total || 0
    eventPage.value = page
  } catch { /* displayed by request wrapper */ }
}
function setPlayer(id, el) {
  if (el) players[id] = el
  else delete players[id]
}
function seek(id, ms) {
  if (!Number.isFinite(ms)) return
  pendingSeek[id] = ms
  const player = players[id]
  if (!player || player.readyState < 1) return
  const upper = Number.isFinite(player.duration) ? player.duration : Infinity
  player.currentTime = Math.max(0, Math.min(upper, ms / 1000))
  playerTimes[id] = player.currentTime * 1000
}
function seekAligned(ms) {
  for (const input of task.value?.inputs || []) seek(input.videoId, ms - input.offsetMs)
}
function assetRatio(id) {
  const asset = assets[id]
  return asset?.width > 0 && asset?.height > 0 ? asset.width / asset.height : 16 / 9
}
function overlay(videoId) {
  const asset = assets[videoId]
  if (!(asset?.width > 0 && asset?.height > 0)) return
  const point = observations[videoId]?.find(({ videoTimeMs }) =>
    Math.abs(videoTimeMs - playerTimes[videoId]) <= 500 / (asset.fps || 30))
  if (!point) return
  const [x1, y1, x2, y2] = point.bbox
  return { left: (100 * x1 / asset.width) + '%', top: (100 * y1 / asset.height) + '%',
    width: (100 * (x2 - x1) / asset.width) + '%', height: (100 * (y2 - y1) / asset.height) + '%' }
}
function timeLabel(ms) {
  return Number.isFinite(ms) ? (ms / 1000).toFixed(3) + ' s' : '—'
}
function percent(value) {
  return Number.isFinite(value) ? (100 * value).toFixed(1) + '%' : '—'
}

watch(ready, (value) => {
  if (value) {
    trackletSource.value = trackletSources.value.includes('provided') ? 'provided' : trackletSources.value[0] || 'provided'
  }
}, { immediate: true })
watch(available, (value) => { if (value) loadHistory() }, { immediate: true })
onMounted(async () => {
  if (!user.userInfo) user.getUserInfo().catch(() => {})
  loadVideos()
  if (props.mode === 'trial') return
  try {
    const res = await getModelList({ serviceType: CROSS_CAMERA_ASSOCIATION, status: 'active', pageNum: 1, pageSize: 10 })
    if (!mounted || !res.meta?.registrationServiceTypes?.includes(CROSS_CAMERA_ASSOCIATION)) return
    businessAvailable.value = true
    const row = res.rows?.find((item) => item.serviceType === CROSS_CAMERA_ASSOCIATION && item.status === 'active')
    if (row) {
      const detail = await getModel(row.id)
      if (mounted) businessModel.value = detail
    }
  } catch { /* displayed by request wrapper */ }
})
onBeforeUnmount(() => {
  mounted = false
  taskRequest += 1
  resetWindow()
  window.clearTimeout(timer)
})
</script>

<style scoped>
.association-page { display: grid; gap: 14px; }
.bar { display: flex; justify-content: space-between; align-items: center; gap: 9px; flex-wrap: wrap; }
.bar .el-select { width: min(220px, 100%); }
.form-settings, .two-panels { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
.form-settings { grid-template-columns: repeat(3, minmax(0, 1fr)); }
.camera-settings { grid-template-columns: repeat(2, minmax(0, 1fr)); }
.camera-fields, .camera-view { border: 1px solid var(--tech-border-faint); border-radius: 7px; padding: 11px; }
.camera-fields > strong { display: block; margin-bottom: 7px; color: var(--color-primary); }
.el-select { width: 100%; }
.time-range { margin: 13px 0; color: var(--tech-text-secondary); }
.time-range > summary { cursor: pointer; }
.task-state { margin-top: 10px; display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
.results { display: grid; grid-template-columns: minmax(0, 1.9fr) minmax(280px, 1fr); gap: 12px; align-items: start; }
.video-stage { margin-top: 8px; background: var(--navy-950); display: grid; place-items: center; height: clamp(180px, 20vw, 320px); container-type: size; }
.video-canvas { position: relative; width: min(100cqw, calc(100cqh * var(--ratio))); aspect-ratio: var(--ratio); }
.video-canvas video { display: block; width: 100%; height: 100%; }
.track-box { position: absolute; border: 2px solid var(--cyan-400); pointer-events: none; }
.track-box span { position: absolute; inset: auto auto 100% -2px; background: var(--cyan-400); color: var(--color-text-inverse); white-space: nowrap; font-size: 11px; padding: 0 4px; }
.common-clock, .detail { margin-top: 12px; padding-top: 10px; border-top: 1px solid var(--tech-border-faint); }
.group + .group { margin-top: 7px; }
.group-button { width: 100%; height: auto; white-space: normal; }
.group-button :deep(span) { width: 100%; display: flex; justify-content: space-between; align-items: center; gap: 8px; }
.group-button :deep(strong) { white-space: nowrap; }
.member-buttons, .evidence-form, .event { margin-top: 8px; }
.evidence { margin-top: 8px; display: grid; grid-template-columns: 1fr 1fr; gap: 6px; }
.evidence b { color: var(--color-primary); }
.event { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.muted, small { color: var(--tech-text-secondary); }
.paging { margin: 0 0 8px; }
@media (max-width: 1000px) {
  .results, .form-settings { grid-template-columns: 1fr; }
}
@media (max-width: 680px) {
  .two-panels { grid-template-columns: 1fr; }
}
</style>
