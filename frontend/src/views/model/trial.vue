<template>
  <div class="trial-page model-workspace">
    <header class="page-heading">
      <div>
        <router-link to="/model/registry" class="back-link">返回模型注册</router-link>
        <h1>模型试跑<span v-if="model"> · {{ model.name }}</span></h1>
      </div>
      <el-tag v-if="model" effect="plain">v{{ model.version }}</el-tag>
    </header>

    <el-alert v-if="!loading && !model" type="warning" :closable="false" title="未找到模型记录" />
    <template v-if="model">
      <el-alert v-if="!ready" type="info" :closable="false"
        :title="model.readinessMessage || '模型运行接口尚未就绪，完成部署预检后可试跑。'" />
      <CrossCameraAssociation v-if="type?.trial === 'association'" mode="trial" :model="model" />
      <el-card v-else-if="type?.trial === 'image'" shadow="never">
        <template #header>
          <div class="trial-controls">
            <strong>单图检测</strong>
            <el-button type="primary" :disabled="!ready || !file || !canRun" :loading="running" @click="run">开始检测</el-button>
          </div>
        </template>
        <div class="trial-grid">
          <div>
            <el-upload accept="image/*" :auto-upload="false" :show-file-list="false"
              :disabled="running" :on-change="chooseFile" drag>
              <span>点击或拖入施工图像</span>
            </el-upload>
            <div v-if="preview" class="preview">
              <img :src="preview" alt="待检测图片" @load="readSize" />
              <span v-for="(item, i) in visibleBoxes" :key="i" class="box" :style="item.style">
                <span>{{ label(item.result) }}</span>
              </span>
            </div>
          </div>
          <el-table :data="results || []" :empty-text="results ? '未检测到目标' : '检测结果将在此显示'" stripe>
            <el-table-column label="类别" min-width="120">
              <template #default="{ row }">{{ label(row) }}</template>
            </el-table-column>
            <el-table-column label="置信度" width="100">
              <template #default="{ row }">{{ formatScore(row.score ?? row.confidence) }}</template>
            </el-table-column>
            <el-table-column label="来源" min-width="130">
              <template #default="{ row }">{{ row.sourceModel || model.name }}</template>
            </el-table-column>
          </el-table>
        </div>
      </el-card>
    </template>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { detectWithModel, getModel } from '@/api/model'
import { getModelType, YOLO_DETECTION } from '@/config/modelCatalog'
import { useUserStore } from '@/store/user'
import CrossCameraAssociation from '@/views/inference/components/CrossCameraAssociation.vue'

const route = useRoute()
const userStore = useUserStore()
const model = ref(null)
const loading = ref(true)
const running = ref(false)
const file = ref(null)
const preview = ref('')
const size = ref({ width: 0, height: 0 })
const results = ref(null)
let modelRequest = 0

const type = computed(() => getModelType(model.value?.serviceType))
const ready = computed(() => model.value?.serviceType === YOLO_DETECTION || model.value?.readiness === 'ready')
const canRun = computed(() => model.value?.serviceType === YOLO_DETECTION ||
  ['admin', 'inspector'].some((role) => role === userStore.userInfo?.role || userStore.roles.includes(role)))
const visibleBoxes = computed(() => (results.value || []).flatMap((result) => {
  const { width, height } = size.value
  if (!width || !height || !Array.isArray(result.bbox) || result.bbox.length !== 4) return []
  const [x1, y1, x2, y2] = result.bbox
  if (![x1, y1, x2, y2].every(Number.isFinite)) return []
  return [{ result, style: {
    left: (100 * x1 / width) + '%', top: (100 * y1 / height) + '%',
    width: (100 * (x2 - x1) / width) + '%', height: (100 * (y2 - y1) / height) + '%',
  } }]
}))

function resetFile() {
  if (preview.value) URL.revokeObjectURL(preview.value)
  file.value = null
  preview.value = ''
  results.value = null
  size.value = { width: 0, height: 0 }
}
function chooseFile(entry) {
  resetFile()
  file.value = entry.raw
  preview.value = URL.createObjectURL(entry.raw)
}
function readSize(event) {
  size.value = { width: event.target.naturalWidth, height: event.target.naturalHeight }
}
function label(row) {
  const name = row.label || row.labelName
  return ({ helmet: '安全帽', vest: '安全背心' })[name] || name || '—'
}
function formatScore(score) {
  return Number.isFinite(score) ? (score * 100).toFixed(2) + '%' : '—'
}
async function run() {
  if (!ready.value || !canRun.value || !file.value || running.value) return
  running.value = true
  const current = modelRequest
  try {
    const response = await detectWithModel(model.value.id, file.value)
    if (current === modelRequest) results.value = response.detections || []
  } catch {
    if (current === modelRequest) results.value = null
  } finally {
    if (current === modelRequest) running.value = false
  }
}

watch(() => route.params.id, async (id) => {
  const current = ++modelRequest
  loading.value = true
  running.value = false
  model.value = null
  resetFile()
  if (!userStore.userInfo) userStore.getUserInfo().catch(() => {})
  try {
    const record = await getModel(id)
    if (current === modelRequest) model.value = record
  } catch {
    // An unavailable record is shown in the page.
  } finally {
    if (current === modelRequest) loading.value = false
  }
}, { immediate: true })
onBeforeUnmount(() => { modelRequest += 1; resetFile() })
</script>

<style scoped>
.trial-page { display: grid; gap: 14px; }
.page-heading, .trial-controls { display: flex; justify-content: space-between; align-items: center; gap: 12px; }
.page-heading h1 { margin: 3px 0 0; font-size: 23px; }
.back-link { font-size: 12px; color: var(--color-primary); }
.trial-grid { display: grid; grid-template-columns: minmax(0, 1.2fr) minmax(0, 1fr); gap: 16px; }
.preview { position: relative; margin-top: 12px; overflow: hidden; }
.preview img { display: block; width: 100%; }
.box { position: absolute; border: 2px solid var(--cyan-400); color: var(--color-text-inverse); }
.box span { position: absolute; left: -2px; bottom: 100%; white-space: nowrap; background: var(--cyan-400); padding: 0 4px; font-size: 12px; }
@media (max-width: 800px) { .trial-grid { grid-template-columns: 1fr; } }
</style>
