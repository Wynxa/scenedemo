<template>
  <div class="report-detail" v-loading="loading">
    <!-- Header -->
    <div class="report-header">
      <el-page-header @back="$router.back()">
        <template #content>
          <span class="header-title">评估报告 #{{ reportId }}</span>
        </template>
      </el-page-header>
      <div class="header-meta" v-if="report">
        <span>生成时间：{{ report.createTime }}</span>
        <el-tag v-if="task" :type="task.status === 'completed' ? 'success' : 'info'" size="small">
          {{ task.status === 'completed' ? '已完成' : task.status }}
        </el-tag>
      </div>
    </div>

    <template v-if="report && task">
      <!-- Stats Overview -->
      <el-row :gutter="16" class="stats-row">
        <el-col :span="6">
          <div class="stat-card">
            <div class="stat-value">{{ totalWorkers }}</div>
            <div class="stat-label">总检测工人</div>
          </div>
        </el-col>
        <el-col :span="6">
          <div class="stat-card unsafe">
            <div class="stat-value">{{ unsafeCount }}</div>
            <div class="stat-label">不安全行为</div>
          </div>
        </el-col>
        <el-col :span="6">
          <div class="stat-card">
            <div class="stat-value">{{ unsafeRate }}%</div>
            <div class="stat-label">不安全率</div>
          </div>
        </el-col>
        <el-col :span="6">
          <div class="stat-card risk">
            <div class="stat-value">{{ highestRisk || '无' }}</div>
            <div class="stat-label">最高风险类别</div>
          </div>
        </el-col>
      </el-row>

      <!-- Row 1: images (left, wide) + scene graph (right, side by side) -->
      <div class="detail-row-grid">
        <el-card shadow="never" class="section-card">
          <template #header><h3>图像检测结果</h3></template>
          <div class="image-pair">
            <div class="image-panel">
              <h4 class="panel-title">原图</h4>
              <img v-if="imageUrl" :src="imageUrl" class="scene-image" />
              <el-empty v-else description="无图像" :image-size="80" />
            </div>
            <div class="image-panel">
              <h4 class="panel-title">检测标注</h4>
              <div class="annotation-viewport" v-if="imageUrl">
                <img :src="imageUrl" class="scene-image" ref="detImgRef" @load="onDetImgLoad" />
                <svg v-if="imgLoaded" class="bbox-overlay" :viewBox="`0 0 ${imgW} ${imgH}`">
                  <g v-for="(obj, idx) in workerObjects" :key="idx">
                    <rect
                      :x="obj.bbox[0]" :y="obj.bbox[1]"
                      :width="obj.bbox[2] - obj.bbox[0]"
                      :height="obj.bbox[3] - obj.bbox[1]"
                      :fill="workerFill(idx)"
                      :stroke="workerStroke(idx)"
                      stroke-width="2"
                    />
                    <text
                      :x="obj.bbox[0] + 4"
                      :y="obj.bbox[1] - 6"
                      :fill="workerStroke(idx)"
                      font-size="12" font-weight="bold"
                    >
                      W{{ idx + 1 }}
                    </text>
                  </g>
                </svg>
              </div>
              <el-empty v-else description="无图像" :image-size="80" />
            </div>
          </div>
        </el-card>

        <el-card shadow="never" class="section-card">
          <template #header><h3>场景图</h3></template>
          <SceneGraphView
            v-if="objects.length"
            :objects="objects"
            :relations="relations"
            :hazards="hazards"
            :image-width="imgW || 800"
            :image-height="imgH || 600"
            :image-url="imageUrl"
          />
          <el-empty v-else description="无场景图数据" :image-size="60" />
        </el-card>
      </div>

      <!-- Section 3: Hazard Assessment -->
      <el-card shadow="never" class="section-card hazard-section">
        <template #header><h3>风险研判结果</h3></template>
        <HazardResultsPanel v-if="hazards.length" :worker-results="hazards" />
        <el-empty v-else description="无风险研判数据" :image-size="60" />
      </el-card>

      <!-- Section 4: Conclusion -->
      <el-card shadow="never" class="section-card conclusion-card">
        <template #header><h3>综合结论</h3></template>
        <div class="conclusion-body">
          <div class="conclusion-status" :class="{ unsafe: summary?.hasUnsafeBehavior }">
            <el-icon :size="28">
              <CircleCheckFilled v-if="!summary?.hasUnsafeBehavior" />
              <WarningFilled v-else />
            </el-icon>
            <span class="conclusion-text">
              {{ summary?.hasUnsafeBehavior ? '该施工现场存在不安全行为，需要立即整改' : '该施工现场未发现明显不安全行为' }}
            </span>
          </div>

          <el-descriptions :column="2" border class="conclusion-details" v-if="summary">
            <el-descriptions-item label="不安全工人数">
              {{ summary.unsafeWorkerCount ?? 0 }}
            </el-descriptions-item>
            <el-descriptions-item label="最高风险类别">
              <el-tag type="danger" size="small">{{ summary.highestRiskCategory || '无' }}</el-tag>
            </el-descriptions-item>
            <el-descriptions-item label="最高风险评分">
              {{ ((summary.highestRiskScore ?? 0) * 100).toFixed(2) }}%
            </el-descriptions-item>
            <el-descriptions-item label="任务流水线">
              {{ pipelineLabel(task.pipelineType) }}
            </el-descriptions-item>
          </el-descriptions>

          <div class="ppe-summary" v-if="ppeAlerts.length">
            <h4>PPE 缺失汇总</h4>
            <el-tag v-for="(alert, i) in ppeAlerts" :key="i" type="danger" effect="dark" style="margin:4px">
              {{ alert }}
            </el-tag>
          </div>
        </div>
      </el-card>
    </template>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import { CircleCheckFilled, WarningFilled } from '@element-plus/icons-vue'
import { getReport } from '@/api/report'
import SceneGraphView from '@/views/inference/components/SceneGraphView.vue'
import HazardResultsPanel from '@/views/inference/components/HazardResultsPanel.vue'

const route = useRoute()
const reportId = computed(() => route.params.id)
const loading = ref(false)
const report = ref(null)
const task = ref(null)
const image = ref(null)
const objects = ref([])
const relations = ref([])
const hazards = ref([])
const summary = ref(null)

const detImgRef = ref(null)
const imgW = ref(800)
const imgH = ref(600)
const imgLoaded = ref(false)

const imageUrl = computed(() => {
  if (image.value?.filePath) return `/uploads/${image.value.filePath}`
  return null
})

const workerObjects = computed(() =>
  objects.value.filter(o => o.labelName && /worker|person|工人|人员/i.test(o.labelName))
)

const totalWorkers = computed(() => workerObjects.value.length)
const unsafeCount = computed(() =>
  hazards.value.filter(h => h.unsafeBehaviorCategory && h.unsafeBehaviorCategory !== 'safe').length
)
const unsafeRate = computed(() =>
  totalWorkers.value ? Math.round((unsafeCount.value / totalWorkers.value) * 100) : 0
)
const highestRisk = computed(() => summary.value?.highestRiskCategory || null)

const ppeAlerts = computed(() => {
  const alerts = []
  for (const h of hazards.value) {
    const missing = h.missingPpeJson || []
    for (const item of missing) {
      const msg = `工人缺失: ${item}`
      if (!alerts.includes(msg)) alerts.push(msg)
    }
  }
  return alerts
})

function pipelineLabel(t) {
  const map = { full_pipeline: '全流程推理', scene_graph_only: '场景图推理', reasoning_only: '风险推理', detector_only: '目标检测' }
  return map[t] || t
}

function workerFill(idx) {
  const h = hazards.value[idx]
  if (h && h.unsafeBehaviorCategory && h.unsafeBehaviorCategory !== 'safe') return 'rgba(245,108,108,0.2)'
  return 'rgba(103,194,58,0.15)'
}

function workerStroke(idx) {
  const h = hazards.value[idx]
  if (h && h.unsafeBehaviorCategory && h.unsafeBehaviorCategory !== 'safe') return '#f56c6c'
  return '#67c23a'
}

function onDetImgLoad() {
  const img = detImgRef.value
  if (img) {
    imgW.value = img.naturalWidth || 800
    imgH.value = img.naturalHeight || 600
    imgLoaded.value = true
  }
}

onMounted(async () => {
  loading.value = true
  try {
    const data = await getReport(reportId.value)
    report.value = data.report
    task.value = data.task
    image.value = data.image
    objects.value = data.objects || []
    relations.value = data.relations || []
    hazards.value = data.hazards || []
    summary.value = data.summary
  } finally {
    loading.value = false
  }
})
</script>

<style scoped>
.report-detail {
  width: 100%;
  margin: 0;
  padding-bottom: 0;
  display: flex;
  flex-direction: column;
  min-height: 100%;
}

.report-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 16px;
}

.header-title {
  font-size: 18px;
  font-weight: 700;
  color: var(--tech-text-primary);
}

.header-meta {
  display: flex;
  align-items: center;
  gap: 12px;
  font-size: 13px;
  color: var(--tech-text-secondary);
}

.stats-row {
  margin-bottom: 16px;
}

.stat-card {
  background: transparent;
  border: 1px solid var(--tech-border-faint);
  border-radius: 8px;
  padding: 20px;
  text-align: center;
}

.stat-card.unsafe {
  border-left: 4px solid #f56c6c;
}

.stat-card.risk {
  border-left: 4px solid #e6a23c;
}

.stat-value {
  font-size: 28px;
  font-weight: 700;
  font-family: 'JetBrains Mono', monospace;
  color: var(--tech-text-primary);
}

.stat-card.unsafe .stat-value {
  color: #f56c6c;
}

.stat-card.risk .stat-value {
  color: #e6a23c;
}

.stat-label {
  font-size: 12px;
  color: var(--tech-text-secondary);
  margin-top: 4px;
}

.section-card {
  margin-bottom: 16px;
}

/* Row 1: 图像(宽) + 场景图(并列)，一屏内完整展示 */
.detail-row-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.45fr) minmax(0, 1fr);
  gap: 16px;
  align-items: stretch;
  flex: 0 0 auto;
  height: 38vh;
  min-height: 260px;
}
.detail-row-grid > .section-card { display: flex; flex-direction: column; }
.detail-row-grid > .section-card > :deep(.el-card__body) { flex: 1; display: flex; flex-direction: column; min-height: 0; }
.detail-row-grid > .section-card:nth-child(1) > :deep(.el-card__body) { justify-content: center; }
.detail-row-grid > .section-card {
  margin-bottom: 16px;
  min-width: 0;
}

/* 原图与检测标注并排，图像更大 */
.image-pair {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
}
.image-pair .image-panel {
  min-width: 0;
}
.image-pair .scene-image {
  max-height: 100%;
  height: 100%;
  object-fit: contain;
  background: rgba(4, 16, 29, 0.6);
}
.image-pair {
  flex: 1;
  min-height: 0;
}
.image-pair .image-panel {
  display: flex;
  flex-direction: column;
  min-height: 0;
}
.image-pair .annotation-viewport {
  flex: 1;
  min-height: 0;
  display: flex;
  align-items: center;
  justify-content: center;
}
.image-pair .annotation-viewport .scene-image {
  max-height: 100%;
}

/* 场景图占满右侧卡片可用高度 */
.detail-row-grid .section-card :deep(.el-card__body) {
  min-height: 0;
}
.detail-row-grid .scene-graph-view,
.detail-row-grid .graph-layout {
  min-height: 0;
}
.detail-row-grid .graph-canvas {
  max-height: 100%;
  height: 100%;
}
.detail-row-grid .scene-graph-view {
  height: 100%;
  display: flex;
  flex-direction: column;
}
.detail-row-grid .graph-layout {
  flex: 1;
}

/* 综合结论进一步压缩 */
.report-detail :deep(.conclusion-card) { margin-bottom: 0 !important; }
.report-detail :deep(.conclusion-card .conclusion-status) { padding: 8px 14px !important; }

/* 综合结论明细：深色主题 + 紧凑 */
.report-detail :deep(.conclusion-details) {
  margin-top: 6px;
}
.report-detail :deep(.conclusion-details .el-descriptions__body),
.report-detail :deep(.conclusion-details .el-descriptions__table) {
  background: transparent !important;
}
.report-detail :deep(.conclusion-details .el-descriptions__label.el-descriptions__cell) {
  background: rgba(6, 21, 37, 0.55) !important;
  color: var(--tech-text-secondary) !important;
  border-color: var(--tech-border-faint) !important;
}
.report-detail :deep(.conclusion-details .el-descriptions__content.el-descriptions__cell) {
  background: rgba(10, 39, 65, 0.35) !important;
  color: var(--tech-text-primary) !important;
  border-color: var(--tech-border-faint) !important;
}
.report-detail :deep(.conclusion-details .el-descriptions__cell) {
  padding: 6px 10px !important;
  font-size: 12px;
}
.report-detail :deep(.ppe-summary) { margin-top: 8px; }
.report-detail :deep(.ppe-summary h4) { margin: 0 0 4px; font-size: 12px; color: var(--tech-text-secondary); }

/* 综合结论：保证文字完整显示 */
.report-detail :deep(.conclusion-card) {
  flex-shrink: 0;
  min-height: 108px;
}
.report-detail :deep(.conclusion-card .el-card__body) {
  min-height: 72px;
}

/* 风险研判结果限高，内部滚动，把空间让给图像与场景图 */
.report-detail :deep(.section-card.hazard-section) {
  max-height: 22vh;
  overflow: hidden;
}
.report-detail :deep(.section-card.hazard-section .el-card__body) {
  max-height: calc(22vh - 36px);
  overflow-y: auto;
}

/* 全局纵向压缩，保证一屏完整展示 */
.report-detail { padding-top: 4px; }
.report-detail :deep(.stats-row) { margin-bottom: 10px !important; }
.report-detail :deep(.stat-card) { padding: 10px 12px !important; }
.report-detail :deep(.stat-value) { font-size: 20px !important; line-height: 1.2; }
.report-detail :deep(.stat-label) { font-size: 11px !important; margin-top: 2px; }
.report-detail :deep(.section-card) { margin-bottom: 10px !important; }
.report-detail :deep(.section-card .el-card__header) { padding: 8px 14px !important; }
.report-detail :deep(.section-card .el-card__body) { padding: 10px 14px !important; }
.report-detail :deep(.report-header) { margin-bottom: 8px !important; }

/* 风险研判结果：紧凑横向排布，一屏可见 */
.report-detail :deep(.hazard-results-panel) { padding: 0; }
.report-detail :deep(.hazard-grid) {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
  gap: 10px;
}
.report-detail :deep(.hazard-card) { padding: 10px 12px; }
.report-detail :deep(.hazard-card .hc-body) { gap: 4px; }
.report-detail :deep(.hazard-card .hc-field) {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 2px 0;
  font-size: 12px;
}
.report-detail :deep(.hazard-card .field-label) { flex-shrink: 0; }
.report-detail :deep(.hazard-card .el-progress) { width: 90px !important; }
.report-detail :deep(.hazard-card .ppe-section) { margin-top: 4px; }
.report-detail :deep(.hazard-card .ppe-title) { font-size: 12px; margin-bottom: 2px; }
.report-detail :deep(.hazard-card .ppe-tags) { gap: 4px; flex-wrap: wrap; }
.report-detail :deep(.hazard-card .scene-text) {
  font-size: 11px;
  max-height: 34px;
  overflow: hidden;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
}

/* 综合结论紧凑 */
.report-detail :deep(.conclusion-card .el-card__body) { padding: 10px 16px; }
.report-detail :deep(.conclusion-body) { padding: 0; }

@media (max-width: 1400px) {
  .detail-row-grid {
    grid-template-columns: 1fr;
  }
  .image-pair .scene-image,
  .image-pair .annotation-viewport .scene-image,
  .detail-row-grid .graph-canvas {
    max-height: 22vh;
  }
}

.section-card h3 {
  margin: 0;
  font-size: 15px;
  color: var(--tech-text-primary);
}

.image-panel {
  text-align: center;
}

.panel-title {
  margin: 0 0 8px 0;
  font-size: 13px;
  color: var(--tech-text-secondary);
  font-weight: 500;
}

.scene-image {
  width: 100%;
  border-radius: 4px;
  display: block;
}

.annotation-viewport {
  position: relative;
  width: 100%;
}

.bbox-overlay {
  position: absolute;
  top: 0;
  left: 0;
  width: 100%;
  height: 100%;
  pointer-events: none;
}

.conclusion-body {
  padding: 8px 0;
}

.conclusion-status {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 14px 18px;
  border-radius: 6px;
  background: rgba(33, 214, 163, 0.10);
  border: 1px solid rgba(33, 214, 163, 0.45);
  margin-bottom: 10px;
  min-height: 64px;
}
.conclusion-status.unsafe {
  background: rgba(255, 92, 104, 0.10);
  border-color: rgba(255, 92, 104, 0.5);
}
.conclusion-status .conclusion-text {
  font-size: 15px;
  font-weight: 600;
  color: var(--tech-text-primary);
  line-height: 1.5;
}

.conclusion-status.unsafe {
  background: #fef2f2;
  border-color: #fecaca;
}

.conclusion-status .el-icon {
  color: #22c55e;
}

.conclusion-status.unsafe .el-icon {
  color: #ef4444;
}

.conclusion-text {
  font-size: 16px;
  font-weight: 600;
  color: #166534;
}

.conclusion-status.unsafe .conclusion-text {
  color: #991b1b;
}

.conclusion-details {
  margin-bottom: 16px;
}

.ppe-summary {
  margin-top: 12px;
}

.ppe-summary h4 {
  margin: 0 0 8px 0;
  font-size: 14px;
  color: var(--tech-text-secondary);
}
</style>
