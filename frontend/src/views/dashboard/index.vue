<template>
  <div class="cockpit-page">
    <!-- Metric row -->
    <div class="metric-row">
      <MetricCard :value="stats.ruleVersionCount || 0" label="规则发布版本" tone="cyan" clickable @click="$router.push('/rules/source')" />
      <MetricCard :value="stats.videoTasks || 0" label="视频推理任务" tone="cyan" clickable @click="$router.push('/inference/video')" />
      <MetricCard :value="stats.imageTasks || 0" label="图像推理任务" tone="cyan" clickable @click="$router.push('/inference/pipeline')" />
      <MetricCard :value="stats.highRiskWarnings || 0" label="高风险预警" tone="danger" clickable @click="$router.push('/detection/result')" />
      <MetricCard :value="stats.totalHazardResults || 0" label="累计行为判定" tone="success" />
      <MetricCard :value="stats.activeModels || 0" label="在线模型" tone="cyan" />
    </div>

    <!-- Main grid -->
    <div class="cockpit-grid">
      <!-- Center: closed-loop pipeline -->
      <TechPanel title="系统业务闭环" class="panel-loop">
        <template #status>
          <StatusBadge tone="cyan" v-if="stats.ruleActiveVersion">规则版本 {{ stats.ruleActiveVersion }}</StatusBadge>
        </template>
        <div class="loop-wrap">
          <div class="loop-row">
            <template v-for="(stage, i) in pipelineStages.slice(0, 5)" :key="stage.name">
              <div class="loop-node" :class="{ 'loop-node-danger': stage.danger }">
                <div class="ln-icon">
                  <el-icon :size="24"><component :is="stage.icon" /></el-icon>
                </div>
                <div class="ln-name">{{ stage.name }}</div>
                <div class="ln-sub">{{ stage.sub }}</div>
              </div>
              <div v-if="i < 4" class="loop-arrow">
                <span class="la-head">▶</span>
              </div>
            </template>
          </div>
          <div class="loop-connector">
            <span class="lc-line" />
            <span class="lc-down">▼</span>
            <span class="lc-line" />
          </div>
          <div class="loop-row">
            <template v-for="(stage, i) in pipelineStages.slice(5)" :key="stage.name">
              <div class="loop-node" :class="{ 'loop-node-danger': stage.danger }">
                <div class="ln-icon">
                  <el-icon :size="24"><component :is="stage.icon" /></el-icon>
                </div>
                <div class="ln-name">{{ stage.name }}</div>
                <div class="ln-sub">{{ stage.sub }}</div>
              </div>
              <div v-if="i < 4" class="loop-arrow">
                <span class="la-head">▶</span>
              </div>
            </template>
          </div>
        </div>
        <div class="loop-caption">
          <span class="cap-item"><span class="dot dot-cyan" />知识链：规范文本 → 结构化规则</span>
          <span class="cap-item"><span class="dot dot-blue" />场景链：图像/视频 → 场景图</span>
          <span class="cap-item"><span class="dot dot-green" />推理链：规则 × 场景 → 可追溯预警</span>
        </div>
      </TechPanel>

      <!-- Right: risk distribution -->
      <TechPanel title="风险等级分布" class="panel-risk">
        <template #status><StatusBadge tone="info">行为判定</StatusBadge></template>
        <div ref="riskChartRef" class="chart-box" />
      </TechPanel>

      <!-- Bottom left: recent tasks -->
      <TechPanel title="最近推理任务" class="panel-tasks">
        <template #status>
          <StatusBadge tone="success" v-if="!stats.runningTasks">空闲</StatusBadge>
          <StatusBadge tone="warning" v-else>{{ stats.runningTasks }} 个执行中</StatusBadge>
        </template>
        <el-table :data="recentTasks" size="small" class="dark-table" v-loading="loading">
          <el-table-column prop="id" label="ID" width="55" />
          <el-table-column label="类型" width="80">
            <template #default="{ row }">
              <StatusBadge :tone="row.pipelineType === 'video_pipeline' ? 'warning' : 'cyan'">
                {{ row.pipelineType === 'video_pipeline' ? '视频' : '图像' }}
              </StatusBadge>
            </template>
          </el-table-column>
          <el-table-column prop="taskName" label="任务名称" min-width="180" show-overflow-tooltip />
          <el-table-column label="状态" width="100">
            <template #default="{ row }">
              <StatusBadge :tone="row.status === 'completed' ? 'success' : row.status === 'failed' ? 'danger' : 'warning'">
                {{ statusText(row.status) }}
              </StatusBadge>
            </template>
          </el-table-column>
          <el-table-column prop="createTime" label="创建时间" width="150" />
        </el-table>
      </TechPanel>

      <!-- Bottom right: env status -->
      <TechPanel title="系统运行状态" class="panel-env">
        <div class="env-grid">
          <div class="env-item">
            <span class="env-label">规范文档</span>
            <span class="env-value mono">{{ stats.totalImages ?? '-' }} 份图像资产</span>
          </div>
          <div class="env-item">
            <span class="env-label">视频资产</span>
            <span class="env-value mono">{{ stats.totalVideos ?? '-' }}</span>
          </div>
          <div class="env-item">
            <span class="env-label">已完成任务</span>
            <span class="env-value mono">{{ stats.completedTasks ?? '-' }}</span>
          </div>
          <div class="env-item">
            <span class="env-label">失败任务</span>
            <span class="env-value mono" :class="{ 'text-danger': (stats.failedTasks || 0) > 0 }">{{ stats.failedTasks ?? '-' }}</span>
          </div>
          <div class="env-item">
            <span class="env-label">规则版本数</span>
            <span class="env-value mono">{{ stats.ruleVersionCount ?? '-' }}</span>
          </div>
          <div class="env-item">
            <span class="env-label">安全/不安全帧</span>
            <span class="env-value mono">{{ stats.safeImages ?? 0 }} / <span class="text-warn">{{ stats.unsafeImages ?? 0 }}</span></span>
          </div>
        </div>
        <div class="env-links">
          <el-button size="small" @click="$router.push('/rules/source')">规则抽取</el-button>
          <el-button size="small" @click="$router.push('/inference/video')">视频推理</el-button>
          <el-button size="small" @click="$router.push('/detection/result')">预警追溯</el-button>
          <el-button size="small" @click="$router.push('/screen')">监控大屏</el-button>
        </div>
      </TechPanel>
    </div>
  </div>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import * as echarts from 'echarts'
import {
  Cpu, DataLine, Document, List, Picture, Share, Warning, WarningFilled,
} from '@element-plus/icons-vue'
import { getDashboardStats } from '@/api/dashboard'
import TechPanel from '@/components/tech/TechPanel.vue'
import MetricCard from '@/components/tech/MetricCard.vue'
import StatusBadge from '@/components/tech/StatusBadge.vue'

const loading = ref(true)
const stats = ref({})
const riskChartRef = ref(null)
let riskChart = null

const pipelineStages = [
  { name: '规范文档', sub: 'PDF / 扫描件', icon: Document },
  { name: '文本解析', sub: '文字层 + OCR', icon: Document },
  { name: '要素抽取', sub: 'Candidate-Path', icon: Share },
  { name: '规则 JSON', sub: '9 类上下文', icon: List },
  { name: '规则发布', sub: '校验+冒烟', icon: List },
  { name: '图像/视频', sub: '抽帧采样', icon: Picture },
  { name: '目标检测', sub: 'YOLO', icon: Cpu },
  { name: '场景图生成', sub: '关系推理', icon: Share },
  { name: '危险推理', sub: '规则驱动', icon: Warning },
  { name: '可追溯预警', sub: '证据链', icon: WarningFilled, danger: true },
]

const recentTasks = computed(() => (stats.value.recentTasks || []).slice(0, 8))

const BEHAVIOR_LABELS = {
  climbing_scaffold_frame: '攀爬脚手架', leaning_out: '身体探出',
  standing_on_guardrail: '站立护栏', throwing_material: '抛掷物料',
  leaning_outside_platform: '平台外探身', crossing_guardrail: '翻越护栏',
  working_outside_guardrail: '护栏外作业', climbing_cross_brace: '攀爬交叉支撑',
  unsafe_step_off: '不安全下步', missing_step: '踏空',
  unstable_posture: '不稳定姿势', throwing_objects: '抛物行为',
  general_work: '一般作业', rebar_work: '钢筋作业',
  mechanical_operation: '机械操作', excavation_proximity: '开挖临近',
  scaffold_work: '脚手架作业', safe: '安全', unknown: '未知',
}

function statusText(s) {
  return { pending: '等待中', running: '执行中', completed: '已完成', failed: '失败' }[s] || s
}

async function fetchStats() {
  loading.value = true
  try {
    stats.value = await getDashboardStats()
    await nextTick()
    renderRiskChart()
  } catch { /* keep defaults */ } finally {
    loading.value = false
  }
}

function renderRiskChart() {
  if (!riskChartRef.value) return
  if (!riskChart) {
    riskChart = echarts.init(riskChartRef.value)
  }
  const raw = (stats.value.hazardDistribution || []).filter(d => d.name && d.name !== 'safe')
  const data = raw.slice(0, 8).map(d => ({
    name: BEHAVIOR_LABELS[d.name] || d.name,
    value: d.value,
  }))
  riskChart.setOption({
    backgroundColor: 'transparent',
    grid: { left: 8, right: 30, top: 6, bottom: 0, containLabel: true },
    xAxis: {
      type: 'value',
      axisLabel: { color: '#a9cfe3', fontSize: 12 },
      splitLine: { lineStyle: { color: 'rgba(40,190,255,0.1)' } },
    },
    yAxis: {
      type: 'category',
      data: data.map(d => d.name).reverse(),
      axisLabel: { color: '#c2e2f2', fontSize: 12 },
      axisLine: { lineStyle: { color: 'rgba(40,190,255,0.3)' } },
    },
    tooltip: {
      backgroundColor: '#0c304e', borderColor: 'rgba(40,190,255,0.45)',
      textStyle: { color: '#eaf8ff', fontSize: 11 },
    },
    series: [{
      type: 'bar',
      data: data.map(d => d.value).reverse(),
      barWidth: 12,
      itemStyle: {
        borderRadius: [0, 2, 2, 0],
        color: new echarts.graphic.LinearGradient(0, 0, 1, 0, [
          { offset: 0, color: '#2d8cff' },
          { offset: 1, color: '#49e6ff' },
        ]),
      },
      label: { show: true, position: 'right', color: '#49e6ff', fontSize: 12, fontFamily: 'Consolas' },
    }],
  }, true)
}

function handleResize() {
  riskChart?.resize()
}

onMounted(() => {
  fetchStats()
  window.addEventListener('resize', handleResize)
})
onBeforeUnmount(() => {
  window.removeEventListener('resize', handleResize)
  riskChart?.dispose()
  riskChart = null
})
</script>

<style scoped>
.cockpit-page {
  display: flex;
  flex-direction: column;
  gap: 14px;
  flex: 1;
  min-height: 0;
}

.metric-row {
  display: grid;
  grid-template-columns: repeat(6, minmax(0, 1fr));
  gap: 12px;
  flex-shrink: 0;
}

.cockpit-grid {
  flex: 1;
  display: grid;
  grid-template-columns: 1fr 380px;
  grid-template-rows: minmax(280px, 1fr) minmax(260px, auto);
  grid-template-areas:
    'loop risk'
    'tasks env';
  gap: 14px;
}

.panel-loop { grid-area: loop; }
.panel-risk { grid-area: risk; }
.panel-tasks { grid-area: tasks; }
.panel-env { grid-area: env; }

/* Loop pipeline: two rows, S-shaped flow */
.loop-wrap {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 14px 10px 6px;
  flex: 1;
  justify-content: center;
}

.loop-row {
  display: flex;
  align-items: stretch;
  gap: 6px;
}

.loop-node {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 5px;
  padding: 16px 8px;
  border: 1px solid var(--tech-border-faint);
  border-radius: var(--radius-md);
  background: rgba(6, 21, 37, 0.55);
  transition: all var(--transition-fast);
}
.loop-node:hover {
  border-color: var(--tech-border);
  box-shadow: var(--glow-cyan-soft);
  transform: translateY(-2px);
}
.loop-node-danger {
  border-color: rgba(255, 92, 104, 0.5);
  background: rgba(255, 92, 104, 0.07);
}
.loop-node-danger:hover {
  box-shadow: 0 0 12px rgba(255, 92, 104, 0.25);
}
.ln-icon { color: var(--cyan-400); }
.loop-node-danger .ln-icon { color: var(--red-tech); }
.ln-name {
  font-size: 14px;
  font-weight: 600;
  color: var(--tech-text-primary);
  white-space: nowrap;
}
.ln-sub {
  font-size: 12px;
  color: var(--tech-text-secondary);
  font-family: var(--font-mono);
  white-space: nowrap;
}

.loop-arrow {
  display: flex;
  align-items: center;
  align-self: center;
}
.la-head {
  font-size: 12px;
  color: var(--cyan-500);
  text-shadow: 0 0 6px rgba(25, 200, 255, 0.6);
}

.loop-connector {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 0;
  height: 22px;
}
.lc-line {
  width: 40%;
  height: 1px;
  background: linear-gradient(90deg, transparent, var(--tech-border));
}
.lc-down {
  color: var(--cyan-500);
  font-size: 11px;
  margin: 0 2px;
  text-shadow: 0 0 6px rgba(25, 200, 255, 0.6);
}

.loop-caption {
  display: flex;
  gap: 22px;
  justify-content: center;
  padding: 8px 0 4px;
  border-top: 1px dashed var(--tech-border-faint);
  margin-top: 8px;
  font-size: 12px;
  color: var(--tech-text-secondary);
}
.cap-item { display: inline-flex; align-items: center; gap: 6px; font-size: 13px; color: var(--tech-text-primary); }
.dot { width: 8px; height: 8px; border-radius: 50%; }
.dot-cyan { background: var(--cyan-400); box-shadow: 0 0 5px rgba(25,200,255,0.7); }
.dot-blue { background: var(--blue-500); box-shadow: 0 0 5px rgba(45,140,255,0.7); }
.dot-green { background: var(--green-tech); box-shadow: 0 0 5px rgba(33,214,163,0.7); }

.chart-box {
  height: 100%;
  min-height: 220px;
  width: 100%;
}

.panel-risk { display: flex; flex-direction: column; }
.panel-risk :deep(.tech-panel-body) { flex: 1; min-height: 0; display: flex; flex-direction: column; }

.panel-tasks { display: flex; flex-direction: column; }
.panel-env { display: flex; flex-direction: column; }

.text-danger { color: var(--red-tech) !important; }
.text-warn { color: var(--amber-tech); }

/* Env status */
.env-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 10px;
}
.env-item {
  display: flex;
  flex-direction: column;
  gap: 3px;
  padding: 10px 12px;
  background: rgba(6, 21, 37, 0.5);
  border: 1px solid var(--tech-border-faint);
  border-radius: var(--radius-md);
}
.env-label { font-size: 12px; color: var(--tech-text-secondary); }
.env-value { font-size: 15px; font-weight: 600; color: var(--tech-text-primary); }

.env-links {
  display: flex;
  gap: 8px;
  margin-top: 12px;
}
.env-links .el-button { flex: 1; }

@media (max-width: 1366px) {
  .metric-row { grid-template-columns: repeat(3, 1fr); }
  .cockpit-grid {
    grid-template-columns: 1fr;
    grid-template-areas: 'loop' 'risk' 'tasks' 'env';
  }
}
</style>
