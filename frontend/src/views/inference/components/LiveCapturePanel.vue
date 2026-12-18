<template>
  <div class="live-capture-panel">
    <!-- ── toolbar ─────────────────────────────────────────────── -->
    <div class="live-toolbar">
      <div class="lt-left">
        <el-select
          v-model="selectedSourceId"
          placeholder="选择摄像头视频源"
          class="source-select"
          :disabled="!!activeSession"
          filterable
        >
          <el-option
            v-for="s in sources" :key="s.id"
            :label="s.name" :value="s.id"
            :disabled="!s.enabled"
          >
            <span>{{ s.name }}</span>
            <span class="opt-url mono">{{ s.mainUrl }}</span>
          </el-option>
        </el-select>
        <el-select v-model="streamChoice" class="stream-select" :disabled="!!activeSession">
          <el-option label="主码流" value="main" />
          <el-option label="子码流" value="sub" />
        </el-select>
      </div>

      <div class="lt-right">
        <template v-if="!activeSession">
          <el-button :disabled="!selectedSourceId" @click="openSourceDialog">
            <el-icon><Setting /></el-icon>视频源管理
          </el-button>
          <el-button
            type="primary" :loading="starting" :disabled="!selectedSourceId"
            @click="handleStart"
          >
            <el-icon><VideoPlay /></el-icon>启动采集
          </el-button>
        </template>
        <template v-else>
          <div class="session-ctl">
            <span class="ctl-label">推理</span>
            <el-switch
              v-model="inferenceOn"
              :loading="togglingInference"
              :disabled="!sessionActive"
              @change="handleToggleInference"
            />
            <span class="ctl-label">采样率</span>
            <el-select v-model="sampleFps" class="fps-select" :disabled="!sessionActive" @change="handleSampleFpsChange">
              <el-option v-for="f in fpsOptions" :key="f" :label="`${f} fps`" :value="f" />
            </el-select>
          </div>
          <el-button type="danger" plain :loading="stopping" @click="handleStop">
            <el-icon><VideoPause /></el-icon>停止采集
          </el-button>
        </template>
      </div>
    </div>

    <!-- ── start options (only when idle) ──────────────────────── -->
    <div v-if="!activeSession" class="start-options">
      <el-checkbox v-model="enableInferenceAtStart">启动后立即开启推理</el-checkbox>
      <span class="opt-hint">
        采集与预览始终运行；推理按采样率抽取最新帧送入共享推理队列，与离线视频批量推理公平轮换。
      </span>
    </div>

    <!-- ── status / metrics strip ──────────────────────────────── -->
    <div v-if="activeSession" class="live-status-strip">
      <el-tag :type="statusTagType(session?.status)" effect="dark" size="small">
        {{ statusText(session?.status) }}
      </el-tag>
      <span class="ss-item"><span class="ss-label">源</span>{{ session?.sourceName }}</span>
      <span class="ss-item"><span class="ss-label">取流后端</span><span class="mono">{{ session?.captureBackend || '-' }}<template v-if="session?.captureBackendSource && session.captureBackendSource !== 'unknown'"> · {{ session.captureBackendSource }}</template></span></span>
      <span class="ss-item"><span class="ss-label">接收帧率</span><span class="mono">{{ fmtFps(metrics.receivedFps) }}</span></span>
      <span class="ss-item"><span class="ss-label">有效推理</span><span class="mono">{{ fmtFps(metrics.effectiveInferenceFps) }}</span></span>
      <span class="ss-item"><span class="ss-label">已收帧</span><span class="mono">{{ session?.framesReceived ?? 0 }}</span></span>
      <span class="ss-item"><span class="ss-label">推理 完成/失败/跳过</span>
        <span class="mono">{{ session?.inferenceCompleted ?? 0 }} / {{ session?.inferenceFailed ?? 0 }} / {{ metrics.skippedFrames ?? 0 }}</span>
      </span>
      <span v-if="metrics.resultAgeSeconds != null" class="ss-item">
        <span class="ss-label">最近结果</span><span class="mono">{{ metrics.resultAgeSeconds }}s 前</span>
      </span>
      <span v-if="session?.reconnectCount" class="ss-item ss-warn">
        <span class="ss-label">重连</span><span class="mono">{{ session.reconnectCount }}</span> 次
      </span>
      <span v-if="session?.lastError" class="ss-item ss-error" :title="session.lastError">
        ⚠ {{ session.lastError }}
      </span>
    </div>

    <!-- ── preview + results ───────────────────────────────────── -->
    <div v-if="activeSession" class="live-body">
      <div class="preview-pane">
        <div class="pane-title">实时预览 <span class="pane-hint">（与推理共享解码帧，独立低帧率编码）</span></div>
        <div class="preview-box">
          <img v-if="previewSrc" :src="previewSrc" alt="live preview" @error="onPreviewError" />
          <div v-else class="preview-placeholder">
            <el-icon :size="42"><VideoCamera /></el-icon>
            <p>{{ previewHint }}</p>
          </div>
        </div>
      </div>

      <div class="results-pane">
        <div class="pane-title">
          推理结果时间线
          <el-tag size="small" type="info">{{ resultsTotal }} 条证据</el-tag>
        </div>
        <div class="results-split">
          <div class="results-list">
            <div
              v-for="r in results" :key="r.id"
              class="result-row"
              :class="{ active: selectedResult?.id === r.id }"
              @click="selectResult(r)"
            >
              <img v-if="r.image?.fileUrl" :src="r.image.fileUrl" loading="lazy" class="rr-thumb" />
              <div v-else class="rr-thumb rr-thumb-empty" />
              <div class="rr-meta">
                <div class="rr-line1 mono">#{{ r.frameSeq }} · {{ r.receivedAt }}</div>
                <el-tag size="small" :type="resultTagType(r)" effect="plain">{{ resultText(r) }}</el-tag>
              </div>
            </div>
            <div v-if="!results.length" class="results-empty">
              {{ session?.inferenceEnabled ? '等待采样推理…' : '推理未开启，仅预览' }}
            </div>
            <el-button
              v-if="hasMore" size="small" text type="primary" :loading="loadingMore"
              @click="loadMoreResults"
            >加载更多</el-button>
          </div>

          <div class="result-detail">
            <template v-if="selectedResult">
              <div class="rd-head mono">
                帧 #{{ selectedResult.frameSeq }} · 任务 {{ selectedResult.inferenceTaskId ?? '-' }}
                <el-tag size="small" :type="resultTagType(selectedResult)">{{ resultText(selectedResult) }}</el-tag>
              </div>
              <div class="rd-image">
                <img v-if="selectedResult.image?.fileUrl" :src="selectedResult.image.fileUrl" alt="evidence frame" />
              </div>
              <div class="rd-hazards">
                <HazardResultsPanel :worker-results="selectedHazards" />
              </div>
            </template>
            <el-empty v-else description="点击左侧证据帧查看详情" :image-size="72" />
          </div>
        </div>
      </div>
    </div>

    <!-- ── source management dialog ────────────────────────────── -->
    <el-dialog v-model="sourceDialogVisible" title="视频源管理" width="760px">
      <div class="sd-toolbar">
        <el-button type="primary" size="small" @click="openSourceForm()">
          <el-icon><Plus /></el-icon>新增视频源
        </el-button>
        <el-input v-model="sourceKeyword" placeholder="按名称搜索" size="small" clearable
                  class="sd-search" @input="loadSources" />
      </div>
      <el-table :data="sources" size="small" stripe>
        <el-table-column prop="name" label="名称" width="130" />
        <el-table-column label="主码流" min-width="220">
          <template #default="{ row }"><span class="mono sd-url">{{ row.mainUrl }}</span></template>
        </el-table-column>
        <el-table-column label="凭据" width="70">
          <template #default="{ row }">
            <el-tag v-if="row.hasMainCredentials" size="small" type="warning">已存</el-tag>
            <span v-else class="sd-none">-</span>
          </template>
        </el-table-column>
        <el-table-column label="默认采样率" width="90">
          <template #default="{ row }"><span class="mono">{{ row.sampleFps }}</span></template>
        </el-table-column>
        <el-table-column label="启用" width="60">
          <template #default="{ row }">
            <el-tag size="small" :type="row.enabled ? 'success' : 'info'">{{ row.enabled ? '是' : '否' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="200" fixed="right">
          <template #default="{ row }">
            <el-button size="small" link type="primary" :loading="testingId === row.id" @click="handleTest(row)">测试</el-button>
            <el-button size="small" link @click="openSourceForm(row)">编辑</el-button>
            <el-button size="small" link type="danger" @click="handleDeleteSource(row)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-dialog>

    <!-- ── source create/edit form ─────────────────────────────── -->
    <el-dialog v-model="sourceFormVisible" :title="sourceForm.id ? '编辑视频源' : '新增视频源'" width="520px">
      <el-form label-width="110px" size="default">
        <el-form-item label="名称" required>
          <el-input v-model="sourceForm.name" placeholder="例如：1#塔吊摄像头" maxlength="128" />
        </el-form-item>
        <el-form-item label="主码流地址" required>
          <el-input v-model="sourceForm.mainUrl" placeholder="rtsp://192.168.1.106:554/mainstream" class="mono" />
        </el-form-item>
        <el-form-item label="子码流地址">
          <el-input v-model="sourceForm.subUrl" placeholder="rtsp://192.168.1.106:554/stream/av0_1（可选）" class="mono" />
        </el-form-item>
        <el-form-item label="用户名">
          <el-input v-model="sourceForm.username" placeholder="可选" autocomplete="off" />
        </el-form-item>
        <el-form-item label="密码">
          <el-input
            v-model="sourceForm.password" type="password" autocomplete="new-password"
            :placeholder="sourceForm.id ? '留空保持不变' : '可选'"
          />
        </el-form-item>
        <el-form-item v-if="sourceForm.id && sourceFormHasCredentials" label="清除凭据">
          <el-checkbox v-model="sourceForm.clearCredentials">删除已保存的用户名/密码</el-checkbox>
        </el-form-item>
        <el-form-item label="默认采样率">
          <el-input-number v-model="sourceForm.sampleFps" :min="0.05" :max="5" :step="0.05" :precision="2" />
          <span class="form-hint">帧/秒，启动采集时可临时覆盖</span>
        </el-form-item>
        <el-form-item label="启用">
          <el-switch v-model="sourceForm.enabled" />
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="sourceForm.remark" maxlength="256" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="sourceFormVisible = false">取消</el-button>
        <el-button type="primary" :loading="savingSource" @click="handleSaveSource">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  Plus, Setting, VideoCamera, VideoPause, VideoPlay,
} from '@element-plus/icons-vue'
import {
  createVideoSource, deleteVideoSource, getLivePreviewTicket, getLiveSession,
  getLiveSessionResults, getLiveSessions, getVideoSources, livePreviewUrl,
  startLiveSession, stopLiveSession, testVideoSource, updateLiveSessionInference,
  updateVideoSource,
} from '@/api/video'
import { getTaskHazards } from '@/api/infer'
import HazardResultsPanel from './HazardResultsPanel.vue'

const ACTIVE_STATUSES = ['connecting', 'streaming', 'reconnecting', 'stopping']
const fpsOptions = [0.1, 0.2, 0.5, 1, 2]

const emit = defineEmits(['session-change'])

function reportSessionChange() {
  emit('session-change', !!activeSession.value)
}

/* ---------- sources ---------- */
const sources = ref([])
const selectedSourceId = ref(null)
const streamChoice = ref('main')
const sourceKeyword = ref('')

const sourceDialogVisible = ref(false)
const sourceFormVisible = ref(false)
const savingSource = ref(false)
const testingId = ref(null)
const sourceForm = reactive({
  id: null, name: '', mainUrl: '', subUrl: '', username: '', password: '',
  sampleFps: 0.2, enabled: true, remark: '', clearCredentials: false,
})
const sourceFormHasCredentials = ref(false)
// Remember the (masked) URL values loaded into the form so unchanged fields
// are never echoed back — that would overwrite stored credentials-in-URL.
const sourceFormOriginalUrls = reactive({ mainUrl: '', subUrl: '' })

async function loadSources() {
  try {
    const res = await getVideoSources({ keyword: sourceKeyword.value || undefined })
    sources.value = res.rows || []
    if (sources.value.length && !selectedSourceId.value) {
      const firstEnabled = sources.value.find(s => s.enabled) || sources.value[0]
      selectedSourceId.value = firstEnabled.id
    }
  } catch { /* ignore */ }
}

function openSourceDialog() {
  sourceDialogVisible.value = true
  loadSources()
}

function openSourceForm(row) {
  if (row) {
    Object.assign(sourceForm, {
      id: row.id, name: row.name, mainUrl: row.mainUrl, subUrl: row.subUrl || '',
      username: row.username || '', password: '', sampleFps: row.sampleFps ?? 0.2,
      enabled: row.enabled, remark: row.remark || '', clearCredentials: false,
    })
    sourceFormHasCredentials.value = !!row.hasMainCredentials
    sourceFormOriginalUrls.mainUrl = row.mainUrl
    sourceFormOriginalUrls.subUrl = row.subUrl || ''
  } else {
    Object.assign(sourceForm, {
      id: null, name: '', mainUrl: '', subUrl: '', username: '', password: '',
      sampleFps: 0.2, enabled: true, remark: '', clearCredentials: false,
    })
    sourceFormHasCredentials.value = false
    sourceFormOriginalUrls.mainUrl = ''
    sourceFormOriginalUrls.subUrl = ''
  }
  sourceFormVisible.value = true
}

async function handleSaveSource() {
  if (!sourceForm.name.trim() || !sourceForm.mainUrl.trim()) {
    ElMessage.warning('名称与主码流地址必填')
    return
  }
  savingSource.value = true
  try {
    const payload = {
      name: sourceForm.name.trim(),
      sampleFps: sourceForm.sampleFps,
      enabled: sourceForm.enabled,
      remark: sourceForm.remark.trim() || null,
    }
    // Masked values are never echoed back unchanged: URLs are only sent when
    // the user edited them, username only when typed, and an empty password
    // keeps stored credentials (clearCredentials removes them explicitly).
    if (!sourceForm.id || sourceForm.mainUrl !== sourceFormOriginalUrls.mainUrl) {
      payload.mainUrl = sourceForm.mainUrl.trim()
    }
    if (!sourceForm.id || sourceForm.subUrl !== sourceFormOriginalUrls.subUrl) {
      payload.subUrl = sourceForm.subUrl.trim() || null
    }
    if (sourceForm.username.trim()) payload.username = sourceForm.username.trim()
    if (sourceForm.password) payload.password = sourceForm.password
    if (sourceForm.id && sourceForm.clearCredentials) payload.clearCredentials = true
    if (sourceForm.id) {
      await updateVideoSource(sourceForm.id, payload)
      ElMessage.success('视频源已更新')
    } else {
      await createVideoSource(payload)
      ElMessage.success('视频源已创建')
    }
    sourceFormVisible.value = false
    await loadSources()
  } catch (e) {
    ElMessage.error('保存失败: ' + (e.message || '未知错误'))
  } finally {
    savingSource.value = false
  }
}

async function handleDeleteSource(row) {
  try {
    await ElMessageBox.confirm(
      `删除视频源「${row.name}」将同时删除其历史会话与实时证据，确定删除？`,
      '删除确认', { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' },
    )
  } catch { return }
  try {
    await deleteVideoSource(row.id)
    ElMessage.success('视频源已删除')
    if (selectedSourceId.value === row.id) selectedSourceId.value = null
    await loadSources()
  } catch (e) {
    ElMessage.error('删除失败: ' + (e.message || '未知错误'))
  }
}

async function handleTest(row) {
  testingId.value = row.id
  try {
    const data = await testVideoSource(row.id, { stream: streamChoice.value })
    if (data.ok) {
      const backendLabel = data.backend + (data.source ? `（${data.source}）` : '')
      ElMessage.success(`连接成功（${data.width}×${data.height}，后端 ${backendLabel}）`)
    } else {
      ElMessage.warning(`连接失败: ${data.message || '未知原因'}`)
    }
  } catch (e) {
    ElMessage.error('测试失败: ' + (e.message || '未知错误'))
  } finally {
    testingId.value = null
  }
}

/* ---------- session ---------- */
const activeSession = ref(null)
const session = ref(null)
const metrics = reactive({
  receivedFps: 0, effectiveInferenceFps: 0, resultAgeSeconds: null,
  skippedFrames: 0, skippedBusy: 0, skippedStale: 0,
})
const starting = ref(false)
const stopping = ref(false)
const enableInferenceAtStart = ref(true)
const inferenceOn = ref(false)
const sampleFps = ref(0.2)
const togglingInference = ref(false)

const sessionActive = computed(() =>
  !!session.value && ACTIVE_STATUSES.includes(session.value.status)
)

async function handleStart() {
  starting.value = true
  try {
    const data = await startLiveSession(selectedSourceId.value, {
      enableInference: enableInferenceAtStart.value,
      sampleFps: sampleFps.value,
      stream: streamChoice.value,
    })
    activeSession.value = data
    session.value = data
    inferenceOn.value = !!data.inferenceEnabled
    sampleFps.value = data.sampleFps || 0.2
    results.value = []
    nextCursor.value = null
    hasMore.value = false
    selectedResult.value = null
    startPolling()
    await refreshPreviewTicket()
    ElMessage.success('采集会话已启动')
    reportSessionChange()
  } catch (e) {
    ElMessage.error('启动失败: ' + (e.message || '未知错误'))
  } finally {
    starting.value = false
  }
}

async function handleStop() {
  stopping.value = true
  try {
    await stopLiveSession(activeSession.value.id)
    ElMessage.success('采集已停止')
    resetSessionState()
    reportSessionChange()
  } catch (e) {
    ElMessage.error('停止失败: ' + (e.message || '未知错误'))
  } finally {
    stopping.value = false
  }
}

async function handleToggleInference(enabled) {
  togglingInference.value = true
  try {
    const data = await updateLiveSessionInference(activeSession.value.id, { enabled })
    Object.assign(session.value, data)
    ElMessage.success(enabled ? '推理已开启' : '推理已暂停')
  } catch (e) {
    inferenceOn.value = !enabled
    ElMessage.error('操作失败: ' + (e.message || '未知错误'))
  } finally {
    togglingInference.value = false
  }
}

async function handleSampleFpsChange(fps) {
  try {
    await updateLiveSessionInference(activeSession.value.id, {
      enabled: inferenceOn.value, sampleFps: fps,
    })
  } catch (e) {
    ElMessage.error('采样率修改失败: ' + (e.message || '未知错误'))
  }
}

function resetSessionState() {
  stopPolling()
  clearPreview()
  activeSession.value = null
  session.value = null
  selectedResult.value = null
  results.value = []
  nextCursor.value = null
  hasMore.value = false
  resultsTotal.value = 0
}

/* ---------- polling ---------- */
let pollTimer = null

function startPolling() {
  stopPolling()
  pollTimer = window.setInterval(async () => {
    if (!activeSession.value) return
    try {
      const data = await getLiveSession(activeSession.value.id)
      session.value = data
      Object.assign(metrics, data.metrics || {})
      if (!ACTIVE_STATUSES.includes(data.status)) {
        // Session ended (failed/stopped) on the backend side.
        if (data.status === 'failed' && data.lastError) {
          ElMessage.warning(`采集会话失败: ${data.lastError}`)
        }
        resetSessionState()
        reportSessionChange()
        return
      }
      await refreshResultsIfIdle()
    } catch { /* transient */ }
  }, 2000)
}

/* ---------- results ---------- */
const results = ref([])
const resultsTotal = ref(0)
const nextCursor = ref(null)
const hasMore = ref(false)
const loadingMore = ref(false)
const selectedResult = ref(null)
const selectedHazards = ref([])
let lastResultCount = 0

async function refreshResultsIfIdle() {
  if (!activeSession.value) return
  try {
    // Always pull the newest page and prepend unseen rows, so loaded older
    // pages survive while the timeline stays live.
    const data = await getLiveSessionResults(activeSession.value.id, { limit: 20 })
    const rows = data.rows || []
    const known = new Set(results.value.map(r => r.id))
    const fresh = rows.filter(r => !known.has(r.id))
    if (fresh.length) {
      results.value = [...fresh, ...results.value]
    }
    resultsTotal.value = data.total || 0
    if (!nextCursor.value) {
      hasMore.value = !!data.meta?.hasMore
      nextCursor.value = data.meta?.nextCursor ?? null
    }
  } catch { /* transient */ }
}

async function fetchResults(cursor) {
  try {
    const data = await getLiveSessionResults(activeSession.value.id, {
      cursor: cursor ?? undefined, limit: 20,
    })
    if (cursor) {
      results.value = [...results.value, ...(data.rows || [])]
    } else {
      results.value = data.rows || []
    }
    resultsTotal.value = data.total || 0
    hasMore.value = !!data.meta?.hasMore
    nextCursor.value = data.meta?.nextCursor ?? null
  } catch { /* transient */ }
}

async function loadMoreResults() {
  if (!hasMore.value || loadingMore.value) return
  loadingMore.value = true
  await fetchResults(nextCursor.value)
  loadingMore.value = false
}

async function selectResult(r) {
  selectedResult.value = r
  selectedHazards.value = []
  if (!r.inferenceTaskId || r.status !== 'completed') return
  try {
    const hz = await getTaskHazards(r.inferenceTaskId)
    selectedHazards.value = hz.workerResults || []
  } catch { /* ignore */ }
}

function resultTagType(r) {
  return { completed: 'success', failed: 'danger', cancelled: 'info', pending: '', running: '' }[r.status] || 'info'
}
function resultText(r) {
  return { completed: '完成', failed: '失败', cancelled: '已取消', pending: '排队中', running: '推理中' }[r.status] || r.status
}

/* ---------- preview ---------- */
const previewSrc = ref('')
const previewHint = ref('正在连接视频流…')
let ticketTimer = null
let ticketExpiresAt = 0

async function refreshPreviewTicket() {
  if (!activeSession.value || !sessionActive.value) return
  try {
    const data = await getLivePreviewTicket(activeSession.value.id)
    previewSrc.value = livePreviewUrl(activeSession.value.id, data.ticket)
    ticketExpiresAt = Date.now() + (data.expiresInSeconds || 300) * 1000
    previewHint.value = '等待视频帧…'
    scheduleTicketRefresh()
  } catch (e) {
    previewHint.value = '预览凭证获取失败: ' + (e.message || '未知错误')
  }
}

function scheduleTicketRefresh() {
  if (ticketTimer) window.clearTimeout(ticketTimer)
  const ttlMs = Math.max(30, ticketExpiresAt - Date.now()) - 30_000
  ticketTimer = window.setTimeout(async () => {
    if (activeSession.value && sessionActive.value) {
      await refreshPreviewTicket()
    }
  }, ttlMs)
}

function clearPreview() {
  previewSrc.value = ''
  previewHint.value = '采集未运行'
  if (ticketTimer) {
    window.clearTimeout(ticketTimer)
    ticketTimer = null
  }
}

function onPreviewError() {
  // Ticket may have expired or the stream dropped; re-issue once.
  if (activeSession.value && sessionActive.value) {
    refreshPreviewTicket()
  } else {
    previewHint.value = '预览流已断开'
  }
}

/* ---------- helpers ---------- */
function statusText(status) {
  return {
    connecting: '连接中', streaming: '采集中', reconnecting: '重连中',
    stopping: '停止中', stopped: '已停止', failed: '失败',
  }[status] || status || '-'
}
function statusTagType(status) {
  return {
    connecting: 'info', streaming: 'success', reconnecting: 'warning',
    stopping: 'info', stopped: 'info', failed: 'danger',
  }[status] || 'info'
}
function fmtFps(v) {
  return v == null ? '-' : Number(v).toFixed(2)
}

/* ---------- lifecycle ---------- */
async function adoptActiveSession() {
  try {
    const res = await getLiveSessions({ status: 'active', pageNum: 1, pageSize: 1 })
    const row = (res.rows || [])[0]
    if (row) {
      activeSession.value = row
      session.value = row
      Object.assign(metrics, row.metrics || {})
      selectedSourceId.value = row.sourceId
      inferenceOn.value = !!row.inferenceEnabled
      sampleFps.value = row.sampleFps || 0.2
      startPolling()
      await refreshPreviewTicket()
      await fetchResults(null)
      reportSessionChange()
    }
  } catch { /* ignore */ }
}

onMounted(async () => {
  await loadSources()
  await adoptActiveSession()
})

onBeforeUnmount(() => {
  stopPolling()
  clearPreview()
})

watch(sessionActive, (active) => {
  if (!active && previewSrc.value) clearPreview()
})
</script>

<style scoped>
.live-capture-panel {
  display: flex;
  flex-direction: column;
  gap: 14px;
  min-width: 0;
}

.live-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.lt-left { display: flex; gap: 10px; align-items: center; }
.source-select { width: 260px; }
.stream-select { width: 110px; }
.opt-url {
  float: right;
  font-size: 11px;
  color: var(--tech-text-faint);
  margin-left: 12px;
}

.lt-right { display: flex; gap: 10px; align-items: center; }
.session-ctl {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 4px 12px;
  border: 1px solid var(--tech-border-faint);
  border-radius: 6px;
}
.ctl-label { font-size: 13px; color: var(--tech-text-secondary); }
.fps-select { width: 100px; }

.start-options {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}
.opt-hint { font-size: 12px; color: var(--tech-text-faint); }

.live-status-strip {
  display: flex;
  align-items: center;
  gap: 18px;
  flex-wrap: wrap;
  padding: 10px 14px;
  background: rgba(6, 21, 37, 0.5);
  border: 1px solid var(--tech-border-faint);
  border-radius: 8px;
  font-size: 13px;
  color: var(--tech-text-primary);
}
.ss-item { display: inline-flex; align-items: center; gap: 6px; }
.ss-label { color: var(--tech-text-faint); font-size: 12px; }
.ss-warn { color: #f59e0b; }
.ss-error {
  color: #ff5c68;
  max-width: 320px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.live-body {
  display: grid;
  grid-template-columns: minmax(0, 1.1fr) minmax(0, 1fr);
  gap: 16px;
  align-items: start;
}

.pane-title {
  font-weight: 600;
  font-size: 14px;
  color: var(--tech-text-primary);
  margin-bottom: 10px;
  display: flex;
  align-items: center;
  gap: 8px;
}
.pane-hint { font-size: 12px; font-weight: 400; color: var(--tech-text-faint); }

.preview-box {
  background: rgba(2, 10, 20, 0.9);
  border: 1px solid var(--tech-border-faint);
  border-radius: 8px;
  overflow: hidden;
  aspect-ratio: 16 / 9;
  display: flex;
  align-items: center;
  justify-content: center;
}
.preview-box img { width: 100%; height: 100%; object-fit: contain; display: block; }
.preview-placeholder {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
  color: var(--tech-text-faint);
  font-size: 13px;
}
.preview-placeholder p { margin: 0; }

.results-split {
  display: grid;
  grid-template-columns: 220px minmax(0, 1fr);
  gap: 12px;
}

.results-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  max-height: 460px;
  overflow-y: auto;
  padding-right: 4px;
}
.results-empty {
  color: var(--tech-text-faint);
  font-size: 13px;
  text-align: center;
  padding: 30px 0;
}

.result-row {
  display: flex;
  gap: 8px;
  align-items: center;
  padding: 6px;
  border: 1px solid var(--tech-border-faint);
  border-radius: 6px;
  cursor: pointer;
  transition: border-color 0.15s;
}
.result-row:hover { border-color: var(--cyan-500); }
.result-row.active { border-color: var(--cyan-500); background: rgba(25, 200, 255, 0.06); }

.rr-thumb {
  width: 64px;
  height: 40px;
  object-fit: cover;
  border-radius: 4px;
  background: rgba(6, 21, 37, 0.6);
  flex-shrink: 0;
}
.rr-thumb-empty { display: inline-block; }

.rr-meta { display: flex; flex-direction: column; gap: 4px; min-width: 0; }
.rr-line1 {
  font-size: 11px;
  color: var(--tech-text-secondary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.result-detail {
  border: 1px solid var(--tech-border-faint);
  border-radius: 8px;
  padding: 12px;
  max-height: 460px;
  overflow-y: auto;
}
.rd-head {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  color: var(--tech-text-secondary);
  margin-bottom: 10px;
}
.rd-image {
  border-radius: 6px;
  overflow: hidden;
  margin-bottom: 12px;
  background: rgba(2, 10, 20, 0.9);
}
.rd-image img { width: 100%; display: block; }

/* source dialog */
.sd-toolbar {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 12px;
}
.sd-search { width: 220px; }
.sd-url { font-size: 12px; word-break: break-all; }
.sd-none { color: var(--tech-text-faint); }
.form-hint { margin-left: 10px; font-size: 12px; color: var(--tech-text-faint); }
</style>