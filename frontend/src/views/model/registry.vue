<template>
  <div class="model-page model-workspace">
    <header class="page-heading">
      <div>
        <h1>模型注册</h1>
        <p>查看全链路使用的模型，注册和试跑独立模型。</p>
      </div>
      <el-button type="primary" @click="openCreate()">
        <el-icon><Plus /></el-icon> 注册模型
      </el-button>
    </header>

    <el-card shadow="never" class="pipeline-card">
      <template #header>
        <div class="toolbar">
          <div class="section-title">
            <el-tag effect="plain">组合模型</el-tag>
            <h2>{{ fullPipeline.name }}</h2>
          </div>
          <div class="pipeline-actions">
            <router-link class="text-link" to="/inference/pipeline">图像推理</router-link>
            <router-link class="text-link" to="/inference/video">视频推理</router-link>
            <el-button size="small" @click="openPipelineConfig">配置组合</el-button>
          </div>
        </div>
      </template>
      <ol class="pipeline-stages">
        <li v-for="(stage, index) in pipelineStages" :key="stage.key" class="pipeline-stage">
          <span class="stage-index">{{ index + 1 }}</span>
          <div class="stage-info">
            <strong>{{ stage.label }}</strong>
            <div>{{ stage.models.join(' · ') }}</div>
            <small v-if="stage.enhancementType" class="enhancement-label">
              {{ pipelineEnhancementLabel }}
            </small>
          </div>
        </li>
      </ol>
    </el-card>

    <div class="capability-grid">
      <el-card v-for="type in enhancementTypes" :key="type.value" shadow="never" class="capability-card">
        <div class="toolbar">
          <div>
            <h2>{{ type.label }}</h2>
            <p>{{ type.placement }}</p>
          </div>
          <el-button size="small" plain @click="openCreate(type.value)">
            {{ supports(type.value) ? '注册版本' : '配置草稿' }}
          </el-button>
        </div>
      </el-card>
    </div>

    <el-card shadow="never" class="registry-card">
      <template #header>
        <div class="toolbar">
          <h2>已注册模型</h2>
          <div v-if="metadata.filtering" class="filter-controls">
            <el-select popper-class="model-workspace-popper" v-model="serviceFilter" clearable placeholder="全部类型" @change="changeFilter">
              <el-option v-for="type in modelFilters" :key="type.value" :label="type.label" :value="type.value" />
            </el-select>
            <el-select popper-class="model-workspace-popper" v-model="statusFilter" clearable placeholder="全部状态" @change="changeFilter">
              <el-option label="已启用" value="active" />
              <el-option label="已归档" value="archived" />
            </el-select>
          </div>
        </div>
      </template>
      <el-table :data="list" stripe v-loading="loading" :empty-text="listError ? '模型列表加载失败' : '暂无注册模型'">
        <el-table-column prop="id" label="ID" width="60" />
        <el-table-column label="模型与版本" min-width="190">
          <template #default="{ row }">
            <strong>{{ row.name }}</strong>
            <small class="row-meta">
              {{ isPipelineModel(row.serviceType) && row.version === 'runtime' ? '部署配置' : 'v' + row.version }}<template v-if="row.metricsJson?.mAP50 != null"> · mAP50 {{ (row.metricsJson.mAP50 * 100).toFixed(2) }}%</template>
            </small>
          </template>
        </el-table-column>
        <el-table-column label="接入位置" min-width="185">
          <template #default="{ row }">
            {{ getModelType(row.serviceType)?.placement || row.serviceType }}
            <small class="row-meta">{{ getModelType(row.serviceType)?.label || '独立模型' }}<template v-if="row.configJson?.confidenceThreshold != null"> · 阈值 {{ row.configJson.confidenceThreshold }}</template></small>
          </template>
        </el-table-column>
        <el-table-column label="部署引用 / 运行方式" min-width="200" show-overflow-tooltip>
          <template #default="{ row }">
            <code class="mono">{{ row.checkpointPath }}</code>
            <small class="row-meta">{{ runtimeLabels[row.runtimeType] || row.runtimeType || '—' }}</small>
          </template>
        </el-table-column>
        <el-table-column label="状态" min-width="157">
          <template #default="{ row }">
            <div class="status-tags">
              <el-tag v-if="isPipelineModel(row.serviceType)" size="small" effect="plain">
                {{ row.status === 'active' ? '全链路已配置' : '已归档' }}
              </el-tag>
              <el-tag v-else size="small" :type="row.status === 'active' ? 'success' : 'info'">
                {{ row.status === 'active' ? '已启用' : '已归档' }}
              </el-tag>
              <el-tooltip v-if="isEnhancement(row.serviceType)" :content="row.readinessMessage || '以部署预检为准'">
                <el-tag size="small" effect="plain" :type="row.readiness === 'ready' ? 'success' : 'warning'">
                  {{ row.readiness === 'ready' ? '就绪' : row.readiness === 'unavailable' ? '未就绪' : '待接入' }}
                </el-tag>
              </el-tooltip>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="操作" min-width="207">
          <template #default="{ row }">
            <el-tooltip v-if="isPipelineModel(row.serviceType)" :content="row.configJson?.runtimeConfigKey || '全链路运行配置'">
              <span class="row-meta">运行配置管理</span>
            </el-tooltip>
            <template v-else-if="isEnhancement(row.serviceType)">
              <el-button size="small" link type="primary"
                @click="openTrial(row)">试跑</el-button>
              <el-button size="small" link type="primary" :disabled="!canManage(row.serviceType)" @click="openEdit(row)">编辑</el-button>
              <el-button v-if="row.status === 'active'" size="small" link type="warning"
                :disabled="!canManage(row.serviceType)" @click="changeActive(row, false)">停用</el-button>
              <el-button v-else size="small" link type="success"
                :disabled="!canManage(row.serviceType) || row.readiness !== 'ready'" @click="changeActive(row, true)">启用</el-button>
            </template>
            <template v-else>
              <el-button size="small" link type="warning"
                :disabled="row.serviceType !== YOLO_DETECTION" @click="openDetect(row)">快速检测</el-button>
              <el-button size="small" link type="success" :disabled="row.status === 'active'" @click="changeActive(row, true)">激活</el-button>
              <el-button size="small" link type="primary" @click="openEdit(row)">编辑</el-button>
              <el-button size="small" link type="danger" @click="handleDelete(row)">删除</el-button>
            </template>
          </template>
        </el-table-column>
      </el-table>
      <div v-if="listError" class="registry-retry">
        <el-button size="small" @click="fetchList">重新加载</el-button>
      </div>
      <el-pagination v-else class="registry-pagination" v-model:current-page="pageNum"
        :page-size="pageSize" :total="total" layout="total, prev, pager, next" @current-change="fetchList" />
    </el-card>

    <el-dialog v-model="showPipeline" title="配置全链路推理" width="min(560px, 94vw)">
      <p class="form-note">目标检测可绑定一个已部署的 PPE 版本。场景图与危险推理由当前运行环境提供。</p>
      <el-form label-position="top">
        <el-form-item v-if="pipelineWritable && isAdmin" label="安全帽与背心检测来源">
          <el-select popper-class="model-workspace-popper" v-model="pipelineSelection" style="width:100%">
            <el-option label="使用原有 STW-YOLO" :value="0" />
            <el-option v-for="model in pipelineMeta.ppeOptions || []" :key="model.id"
              :label="model.name + ' v' + model.version" :value="model.id" />
          </el-select>
        </el-form-item>
        <template v-else>
          <el-alert type="info" :closable="false" title="此处保存到当前浏览器，正式推理仍使用服务端配置。" />
          <el-form-item label="安全帽与背心检测来源（草稿）">
            <el-select popper-class="model-workspace-popper" v-model="pipelineDraft.mode" style="width:100%">
              <el-option label="使用原有 STW-YOLO" value="baseline" />
              <el-option label="使用轻量 PPE 模型" value="enhanced" />
            </el-select>
          </el-form-item>
          <el-form-item v-if="pipelineDraft.mode === 'enhanced'" label="部署引用">
            <el-input v-model.trim="pipelineDraft.artifactRef" placeholder="artifact:ppe-v1" maxlength="512" />
          </el-form-item>
        </template>
      </el-form>
      <template #footer>
        <el-button @click="showPipeline = false">取消</el-button>
        <el-button type="primary" :loading="savingPipeline" @click="savePipeline">
          {{ pipelineWritable && isAdmin ? '应用配置' : '保存草稿' }}
        </el-button>
      </template>
    </el-dialog>

    <!-- Register/Edit Dialog -->
    <el-dialog
      v-model="showDialog"
       :title="editId ? '编辑模型' : '注册模型'"
      width="min(620px, 94vw)" destroy-on-close
    >
      <el-form ref="formRef" :model="form" :rules="rules" label-width="110px" label-position="left">
        <el-form-item label="模型类型" prop="serviceType">
          <el-select popper-class="model-workspace-popper" v-model="form.serviceType" :disabled="Boolean(editId)" @change="selectType">
            <el-option v-for="type in modelTypes" :key="type.value" :label="type.label" :value="type.value" />
          </el-select>
        </el-form-item>
        <el-alert v-if="enhancedForm && !canManage(form.serviceType)" class="draft-notice" type="info" :closable="false"
          title="增强模型配置将保存为当前浏览器的草稿。" />
        <el-form-item v-if="enhancedForm" label="运行方式">
          <el-select popper-class="model-workspace-popper" v-model="form.runtimeType" :disabled="Boolean(editId)">
            <el-option v-for="runtime in selectedType.runtimeTypes" :key="runtime"
              :value="runtime" :label="runtimeLabels[runtime]" />
          </el-select>
        </el-form-item>
        <el-row :gutter="16">
          <el-col :span="14">
            <el-form-item label="模型名称" prop="name">
              <el-input v-model.trim="form.name" maxlength="128" />
            </el-form-item>
          </el-col>
          <el-col :span="10">
            <el-form-item label="版本" prop="version">
              <el-input v-model.trim="form.version" maxlength="32" placeholder="1.0.0" :disabled="enhancedForm && Boolean(editId)" />
            </el-form-item>
          </el-col>
        </el-row>
        <el-form-item :label="selectedType?.checkpointLabel || 'Checkpoint 路径'" prop="checkpointPath">
          <el-input v-model.trim="form.checkpointPath" maxlength="512" :placeholder="selectedType?.placeholder" :disabled="enhancedForm && Boolean(editId)" />
        </el-form-item>

        <template v-if="enhancedForm">
          <el-form-item v-for="field in selectedType.fields" :key="field.key" :label="field.label">
            <el-input-number v-if="field.type === 'probability'" v-model="enhancedConfig[field.key]"
              :min="0" :max="1" :step="0.01" :precision="4" :disabled="Boolean(editId)" />
            <el-input v-else v-model.trim="enhancedConfig[field.key]" :maxlength="field.key === 'description' ? 512 : 64"
              :disabled="Boolean(editId) && field.key !== 'description'" />
          </el-form-item>
        </template>
        <template v-else>
          <el-divider content-position="left">检测参数</el-divider>

        <el-row :gutter="16">
          <el-col :span="12">
            <el-form-item label="置信度阈值">
              <el-slider v-model="cfg.confidenceThreshold" :min="0.05" :max="0.95" :step="0.05" show-input />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="IOU 阈值">
              <el-slider v-model="cfg.iouThreshold" :min="0.1" :max="0.9" :step="0.05" show-input />
            </el-form-item>
          </el-col>
        </el-row>
        <el-form-item label="输入尺寸">
          <el-select popper-class="model-workspace-popper" v-model="cfg.imageSize" style="width:140px">
            <el-option :value="320" label="320" />
            <el-option :value="640" label="640" />
            <el-option :value="1280" label="1280" />
          </el-select>
        </el-form-item>
        <el-form-item label="检测类别">
          <el-select popper-class="model-workspace-popper" v-model="cfg.classNames" multiple filterable allow-create
            placeholder="输入类别名后回车添加" style="width:100%">
            <el-option label="helmet" value="helmet" />
            <el-option label="person" value="person" />
            <el-option label="vest" value="vest" />
            <el-option label="glove" value="glove" />
          </el-select>
        </el-form-item>

        <el-divider content-position="left">评估指标</el-divider>

        <el-row :gutter="16">
          <el-col :span="12">
            <el-form-item label="mAP50">
              <el-input-number v-model="mtr.mAP50" :min="0" :max="1" :step="0.001" :precision="4" style="width:100%" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="mAP50-95">
              <el-input-number v-model="mtr.mAP50_95" :min="0" :max="1" :step="0.001" :precision="4" style="width:100%" />
            </el-form-item>
          </el-col>
        </el-row>
        <el-row :gutter="16">
          <el-col :span="12">
            <el-form-item label="Precision">
              <el-input-number v-model="mtr.precision" :min="0" :max="1" :step="0.001" :precision="4" style="width:100%" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="Recall">
              <el-input-number v-model="mtr.recall" :min="0" :max="1" :step="0.001" :precision="4" style="width:100%" />
            </el-form-item>
          </el-col>
        </el-row>
        </template>
      </el-form>
      <template #footer>
        <el-button @click="showDialog = false">取消</el-button>
        <el-button type="primary" @click="handleSave" :loading="saving">
          {{ editId ? '保存' : enhancedForm && !canManage(form.serviceType) ? '保存草稿' : '注册' }}
        </el-button>
      </template>
    </el-dialog>

    <!-- Quick Detect Dialog -->
    <el-dialog
      v-model="showDetect"
      :title="`快速检测 — ${detectModel?.name || ''}`"
      width="min(820px, 94vw)" destroy-on-close @closed="clearDetectPreview"
    >
      <div class="detect-layout">
        <div class="detect-left">
          <el-upload
            class="detect-uploader"
            :auto-upload="false" :show-file-list="false"
            :on-change="handleDetectFile" accept="image/*" drag
          >
            <img v-if="detectPreview" :src="detectPreview" class="detect-preview" />
            <div v-else class="detect-placeholder">
              <el-icon :size="40"><UploadFilled /></el-icon>
              <p>拖拽或点击上传图片</p>
            </div>
          </el-upload>
          <el-button type="primary" :disabled="!detectFile" :loading="detecting"
            style="width:100%;margin-top:12px" @click="runDetect">
            <el-icon><VideoPlay /></el-icon> 开始检测
          </el-button>
        </div>
        <div class="detect-right">
          <div v-if="!detectResults" class="detect-empty">
            <el-icon :size="36"><PictureFilled /></el-icon>
            <p>上传图片后点击检测</p>
          </div>
          <div v-else-if="!detectResults.length" class="detect-empty">
            <el-icon :size="36"><CircleCheckFilled /></el-icon>
            <p>未检测到目标</p>
          </div>
          <div v-else class="detect-list">
            <div class="detect-summary">
              检测到 <strong>{{ detectResults.length }}</strong> 个目标
            </div>
            <div v-for="(d, i) in detectResults" :key="i" class="detect-item">
              <span class="detect-idx">{{ i + 1 }}</span>
              <el-tag size="small" :type="d.labelName === 'helmet' ? 'success' : d.labelName === 'person' ? 'warning' : 'info'">
                {{ d.labelName }}
              </el-tag>
              <code class="mono bbox">{{ fmtBbox(d.bbox) }}</code>
              <span class="detect-conf">{{ (d.confidence * 100).toFixed(2) }}%</span>
            </div>
          </div>
        </div>
      </div>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, ref, reactive, onMounted, onBeforeUnmount } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Plus, VideoPlay, UploadFilled, PictureFilled, CircleCheckFilled } from '@element-plus/icons-vue'
import {
  getModelList, registerModel, updateModel, activateModel, deactivateModel, deleteModel, configurePipeline, detectWithModel,
} from '@/api/model'
import {
  YOLO_DETECTION, fullPipeline, isEnhancement, isPipelineModel, modelTypes, pipelineModelTypes, getModelType, runtimeLabels,
} from '@/config/modelCatalog'
import { useUserStore } from '@/store/user'

const router = useRouter()
const userStore = useUserStore()
const isAdmin = computed(() => userStore.userInfo?.role === 'admin' || userStore.roles.includes('admin'))
const enhancementTypes = modelTypes.filter((type) => type.fields)
const modelFilters = [...modelTypes, ...pipelineModelTypes]
const loading = ref(false)
const list = ref([])
const listError = ref(false)
const total = ref(0)
const pageNum = ref(1)
const pageSize = 10
const metadata = ref({})
const serviceFilter = ref('')
const statusFilter = ref('')
let listRequest = 0

const showDialog = ref(false)
const editId = ref(0)
const editingRecord = ref(null)
const saving = ref(false)
const formRef = ref(null)
const form = reactive({ name: '', version: '1.0.0', checkpointPath: '', serviceType: YOLO_DETECTION, runtimeType: 'local_python' })
const cfg = reactive({ confidenceThreshold: 0.5, iouThreshold: 0.45, imageSize: 640, classNames: [] })
const mtr = reactive({ mAP50: null, mAP50_95: null, precision: null, recall: null })
const enhancedConfig = reactive({})
const selectedType = computed(() => getModelType(form.serviceType))
const enhancedForm = computed(() => Boolean(selectedType.value?.fields))
const artifactPattern = /^artifact:[A-Za-z0-9][A-Za-z0-9._-]*$/
const rules = {
  name: [{ required: true, message: '请输入模型名称', trigger: 'blur' }],
  checkpointPath: [{ required: true, message: '请输入部署引用或权重路径', trigger: 'blur' }],
  version: [{ required: true, message: '请输入版本号', trigger: 'blur' }],
}

const showPipeline = ref(false)
const savingPipeline = ref(false)
const pipelineSelection = ref(0)
const pipelineDraft = reactive({ mode: 'baseline', artifactRef: '' })
const pipelineMeta = computed(() => metadata.value.pipelines?.[fullPipeline.id])
const pipelineWritable = computed(() => pipelineMeta.value?.configurable === true)
const pipelineStages = computed(() => {
  const reportedStages = pipelineMeta.value?.stages
  if (!Array.isArray(reportedStages) || !reportedStages.length) return fullPipeline.stages
  return reportedStages.map((stage) => ({
    ...stage, enhancementType: fullPipeline.stages.find(({ key }) => key === stage.key)?.enhancementType,
  }))
})
const pipelineEnhancementLabel = computed(() => {
  if (!pipelineMeta.value) return '安全帽与背心增强 · 待后端配置'
  const model = pipelineMeta.value.activePpeModel
  return model ? '当前 PPE · ' + model.name + ' v' + model.version : '当前 PPE · 原有 STW-YOLO'
})

const showDetect = ref(false)
const detectModel = ref(null)
const detectFile = ref(null)
const detectPreview = ref('')
const detectResults = ref(null)
const detecting = ref(false)

function supports(serviceType) {
  return metadata.value.registrationServiceTypes?.includes(serviceType) === true
}

function canManage(serviceType) {
  return isAdmin.value && supports(serviceType)
}

function draftKey(name) {
  return 'scenedemo:model-draft:' + (userStore.userInfo?.userId || 'local') + ':' + name
}

function readDraft(name) {
  try {
    return JSON.parse(localStorage.getItem(draftKey(name)) || 'null')
  } catch {
    return null
  }
}

function saveDraft(name, value) {
  try {
    localStorage.setItem(draftKey(name), JSON.stringify(value))
    return true
  } catch {
    ElMessage.error('当前浏览器无法保存草稿')
    return false
  }
}

async function fetchList() {
  const requestId = ++listRequest
  loading.value = true
  listError.value = false
  const params = { pageNum: pageNum.value, pageSize }
  if (metadata.value.filtering && serviceFilter.value) params.serviceType = serviceFilter.value
  if (metadata.value.filtering && statusFilter.value) params.status = statusFilter.value
  try {
    const res = await getModelList(params)
    if (requestId !== listRequest) return
    list.value = res.rows || []
    total.value = res.total || 0
    metadata.value = res.meta || {}
  } catch {
    if (requestId === listRequest) listError.value = true
  } finally {
    if (requestId === listRequest) loading.value = false
  }
}

function changeFilter() {
  pageNum.value = 1
  fetchList()
}

function selectType(type) {
  const cached = isEnhancement(type) ? readDraft(type) : null
  const definition = getModelType(type)
  Object.assign(form, {
    serviceType: type,
    name: cached?.name || '',
    version: cached?.version || '1.0.0',
    checkpointPath: cached?.checkpointPath || '',
    runtimeType: cached?.runtimeType || definition?.runtimeTypes[0] || 'local_python',
  })
  Object.keys(enhancedConfig).forEach((key) => delete enhancedConfig[key])
  Object.assign(enhancedConfig, cached?.configJson || {})
  formRef.value?.clearValidate()
}

function openCreate(type = YOLO_DETECTION) {
  editId.value = 0
  editingRecord.value = null
  Object.assign(cfg, { confidenceThreshold: 0.5, iouThreshold: 0.45, imageSize: 640, classNames: [] })
  Object.assign(mtr, { mAP50: null, mAP50_95: null, precision: null, recall: null })
  selectType(type)
  showDialog.value = true
}

function openEdit(row) {
  editId.value = row.id
  editingRecord.value = row
  const config = row.configJson || {}
  const metrics = row.metricsJson || {}
  Object.assign(form, {
    name: row.name, version: row.version, checkpointPath: row.checkpointPath,
    serviceType: row.serviceType, runtimeType: row.runtimeType || 'local_python',
  })
  Object.assign(cfg, {
    confidenceThreshold: config.confidenceThreshold ?? 0.5, iouThreshold: config.iouThreshold ?? 0.45,
    imageSize: config.imageSize ?? 640, classNames: [...(config.classNames || [])],
  })
  Object.assign(mtr, { mAP50: metrics.mAP50 ?? null, mAP50_95: metrics.mAP50_95 ?? null, precision: metrics.precision ?? null, recall: metrics.recall ?? null })
  Object.keys(enhancedConfig).forEach((key) => delete enhancedConfig[key])
  Object.assign(enhancedConfig, config)
  showDialog.value = true
}

async function handleSave() {
  if (saving.value || !await formRef.value.validate().catch(() => false)) return
  const payload = { ...form, name: form.name.trim(), version: form.version.trim(), checkpointPath: form.checkpointPath.trim() }
  if (!payload.name || !payload.version || !payload.checkpointPath) {
    ElMessage.warning('请填写模型名称、版本与部署位置')
    return
  }

  if (enhancedForm.value) {
    if (!artifactPattern.test(payload.checkpointPath)) {
      ElMessage.warning('部署引用格式应为 artifact:版本引用')
      return
    }
    payload.configJson = Object.fromEntries(selectedType.value.fields.map(({ key }) => [key, enhancedConfig[key]])
      .filter(([, value]) => value !== undefined && value !== null && value !== ''))
    if (!canManage(form.serviceType)) {
      if (saveDraft(form.serviceType, payload)) {
        showDialog.value = false
        ElMessage.success('配置草稿已保存')
      }
      return
    }
  } else {
    payload.configJson = { ...editingRecord.value?.configJson, ...cfg }
    payload.metricsJson = { ...editingRecord.value?.metricsJson, ...mtr }
  }
  saving.value = true
  try {
    if (editId.value) {
      const updated = enhancedForm.value
        ? { name: payload.name, configJson: { ...editingRecord.value.configJson, description: enhancedConfig.description || '' } }
        : payload
      await updateModel(editId.value, updated)
    } else {
      await registerModel(payload)
    }
    ElMessage.success(editId.value ? '模型已更新' : '模型注册成功')
    showDialog.value = false
    await fetchList()
  } catch {
    // The request wrapper displays the backend message.
  } finally {
    saving.value = false
  }
}

function openPipelineConfig() {
  pipelineSelection.value = pipelineMeta.value?.activePpeModel?.id ?? 0
  Object.assign(pipelineDraft, { mode: 'baseline', artifactRef: '' }, readDraft(fullPipeline.id) || {})
  showPipeline.value = true
}

async function savePipeline() {
  if (!pipelineWritable.value || !isAdmin.value) {
    if (pipelineDraft.mode === 'enhanced' && !artifactPattern.test(pipelineDraft.artifactRef)) {
      ElMessage.warning('请填写有效的部署引用')
      return
    }
    if (saveDraft(fullPipeline.id, { ...pipelineDraft })) {
      ElMessage.success('组合配置草稿已保存')
      showPipeline.value = false
    }
    return
  }
  savingPipeline.value = true
  try {
    await configurePipeline(fullPipeline.id, { ppeModelId: pipelineSelection.value || null })
    showPipeline.value = false
    await fetchList()
    ElMessage.success('组合配置已更新')
  } catch {
    // The request wrapper displays the backend message.
  } finally {
    savingPipeline.value = false
  }
}

async function changeActive(row, enabled) {
  if (isEnhancement(row.serviceType) && !canManage(row.serviceType)) return
  try {
    await (enabled ? activateModel(row.id) : deactivateModel(row.id))
    ElMessage.success(enabled ? '模型已启用' : '模型已停用')
    await fetchList()
  } catch {
    // The request wrapper displays the backend message.
  }
}

async function handleDelete(row) {
  try {
    await ElMessageBox.confirm('确定删除「' + row.name + '」？', '删除模型', { type: 'warning' })
    await deleteModel(row.id)
    if (list.value.length === 1 && pageNum.value > 1) pageNum.value -= 1
    ElMessage.success('模型已删除')
    await fetchList()
  } catch {
    // Cancel leaves the record in place.
  }
}

function openTrial(row) {
  router.push({ name: 'ModelTrial', params: { id: row.id } })
}

function clearDetectPreview() {
  if (detectPreview.value) URL.revokeObjectURL(detectPreview.value)
  detectPreview.value = ''
}

function openDetect(row) {
  clearDetectPreview()
  detectModel.value = row
  detectFile.value = null
  detectResults.value = null
  showDetect.value = true
}

function handleDetectFile(file) {
  clearDetectPreview()
  detectFile.value = file.raw
  detectPreview.value = URL.createObjectURL(file.raw)
  detectResults.value = null
}

async function runDetect() {
  if (!detectFile.value || !detectModel.value || detecting.value) return
  detecting.value = true
  try {
    const res = await detectWithModel(detectModel.value.id, detectFile.value)
    detectResults.value = res.detections || []
  } catch {
    detectResults.value = null
  } finally {
    detecting.value = false
  }
}

function fmtBbox(box) {
  return Array.isArray(box) ? box.map((value) => Math.round(value)).join(', ') : '—'
}

onMounted(() => {
  if (!userStore.userInfo) userStore.getUserInfo().catch(() => {})
  fetchList()
})
onBeforeUnmount(clearDetectPreview)
</script>


<style scoped>
.mono { font-family: var(--font-mono); font-size: 12px; color: var(--tech-text-primary); }

.detect-layout { display: grid; grid-template-columns: 360px 1fr; gap: 20px; }
.detect-preview { max-width: 100%; max-height: 280px; object-fit: contain; border-radius: 4px; }
.detect-placeholder { display: flex; flex-direction: column; align-items: center; gap: 10px; color: var(--tech-text-faint); padding: 30px 0; font-size: 13px; }
.detect-right { border: 1px solid var(--tech-border-faint); border-radius: 8px; padding: 12px; overflow-y: auto; max-height: 400px; min-height: 200px; }
.detect-empty { display: flex; flex-direction: column; align-items: center; gap: 8px; padding: 50px 0; color: var(--tech-text-faint); font-size: 13px; }
.detect-summary { font-size: 13px; color: var(--tech-text-secondary); margin-bottom: 10px; padding-bottom: 8px; border-bottom: 1px solid #f1f5f9; }
.detect-summary strong { color: #ff6b35; font-size: 16px; font-family: 'JetBrains Mono', monospace; }
.detect-item { display: flex; align-items: center; gap: 10px; padding: 6px 0; font-size: 13px; }
.detect-idx { width: 22px; height: 22px; display: flex; align-items: center; justify-content: center; background: rgba(6, 21, 37, 0.6); border-radius: 50%; font-size: 11px; font-weight: 600; color: var(--tech-text-secondary); font-family: 'JetBrains Mono', monospace; }
.detect-conf { font-size: 12px; font-weight: 600; color: #22c55e; font-family: 'JetBrains Mono', monospace; margin-left: auto; }
.bbox { font-size: 11px; }
.model-page { display: grid; gap: 15px; }
.page-heading, .toolbar { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 12px; }
.page-heading h1, .section-title h2, .toolbar h2 { margin: 0; }
.page-heading h1 { font-size: 26px; line-height: 1.3; }
.page-heading p, .capability-card p, .form-note { margin: 5px 0 0; color: var(--tech-text-secondary); font-size: 13px; }
.section-title, .pipeline-actions, .status-tags, .filter-controls { display: flex; align-items: center; flex-wrap: wrap; gap: 10px; }
.section-title h2, .toolbar h2 { font-size: 16px; }
.text-link { color: var(--color-primary); font-size: 13px; text-decoration: none; }
.text-link:hover { text-decoration: underline; }
.pipeline-stages, .capability-grid { display: grid; gap: 12px; }
.pipeline-stages { grid-template-columns: repeat(3, minmax(0, 1fr)); margin: 0; padding: 0; list-style: none; }
.capability-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
.pipeline-stage { display: flex; align-items: flex-start; gap: 11px; padding: 13px; border: 1px solid var(--tech-border-faint); border-radius: 6px; background: var(--color-primary-bg); }
.stage-index { display: grid; place-items: center; width: 25px; height: 25px; flex: none; border: 1px solid var(--tech-border); border-radius: 50%; color: var(--color-primary); font-family: var(--font-mono); }
.stage-info div, .row-meta { display: block; margin-top: 4px; color: var(--tech-text-secondary); font-size: 12px; }
.enhancement-label { display: block; margin-top: 6px; color: var(--color-primary); }
.filter-controls .el-select { width: 144px; }
.registry-pagination, .registry-retry { margin-top: 14px; display: flex; justify-content: flex-end; }
.form-note { margin: 0 0 14px; }
.draft-notice { margin-bottom: 14px; }
@media (max-width: 850px) {
  .pipeline-stages, .capability-grid { grid-template-columns: 1fr; }
  .detect-layout { grid-template-columns: 1fr; }
}
</style>
