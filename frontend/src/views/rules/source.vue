<template>
  <div class="rule-source-page">
    <el-steps :active="stepActive" align-center finish-status="success" class="page-steps">
      <el-step title="上传规范文档" description="PDF / TXT / DOCX，自动切分全部条款" />
      <el-step title="批量要素识别" description="Candidate-Path 逐条款抽取实体" />
      <el-step title="文档级规则组织" description="全部条款编译为规则草稿并审阅调整" />
      <el-step title="预览与发布" description="整份规范 JSON → 校验 → 冒烟 → 原子发布" />
    </el-steps>

    <!-- Step 0: upload -->
    <el-card v-if="step === 0" shadow="never">
      <template #header><span class="card-title">规范文档</span></template>
      <div class="upload-row">
        <el-upload
          class="doc-uploader" drag
          accept=".pdf,.txt,.md,.docx"
          :auto-upload="false" :show-file-list="false"
          :on-change="handleFileSelect"
        >
          <div class="upload-placeholder">
            <el-icon :size="40"><Document /></el-icon>
            <p>拖拽或点击上传施工规范文档</p>
            <p class="hint">支持 pdf / txt / md / docx；扫描页自动 OCR；整份规范逐条款处理</p>
          </div>
        </el-upload>

        <div class="side-panel">
          <div class="panel-title">服务状态</div>
          <div class="status-list">
            <div class="status-item">
              <span>大模型（Qwen/OCR）</span>
              <el-tag size="small" :type="status.qwen_configured ? 'success' : 'info'"
                style="cursor:pointer" @click="openLlmDialog">
                {{ status.qwen_configured ? (status.qwen_source === 'database' ? '已配置(数据库)' : '已配置(环境变量)') : '未配置' }}
              </el-tag>
            </div>
            <div class="status-item">
              <span>要素抽取服务</span>
              <el-tag size="small" :type="nerOk ? 'success' : 'danger'">
                {{ nerOk ? '运行中' : '未启动' }}
              </el-tag>
            </div>
            <div class="status-item">
              <span>活动规则版本</span>
              <span class="mono sha">{{ status.active_sha256?.slice(0, 10) || '-' }}</span>
            </div>
            <div class="status-item">
              <el-button size="small" type="primary" plain @click="openLlmDialog">
                <el-icon><Setting /></el-icon>大模型配置
              </el-button>
            </div>
          </div>
          <el-divider />
          <div class="panel-title">历史版本</div>
          <div v-if="!versions.length" class="muted">暂无历史版本</div>
          <div v-for="v in versions" :key="v.name" class="version-item">
            <span class="mono">{{ v.name }}</span>
            <el-button size="small" link type="primary" @click="doRollback(v.name)">回滚</el-button>
          </div>
        </div>
      </div>

      <template v-if="docInfo">
        <el-divider content-position="left">
          条款列表（{{ docInfo.clauseCount }} 条
          <template v-if="docInfo.scannedPages > 0">，{{ docInfo.scannedPages }} 个扫描页{{ docInfo.ocrUsed ? `已 OCR ${docInfo.ocrUsed}` : '未 OCR' }}</template>
          ）
        </el-divider>
        <el-table :data="docInfo.clauses" size="small" max-height="360" @selection-change="onClauseSelect" ref="clauseTableRef">
          <el-table-column type="selection" width="45" :selectable="() => !batchRunning" />
          <el-table-column prop="clause_path" label="条款号" width="110" />
          <el-table-column prop="text" label="条款文本" min-width="400" show-overflow-tooltip />
          <el-table-column prop="page_no" label="页" width="60" />
        </el-table>
        <div class="step-actions">
          <el-button type="primary" size="large" :loading="batchRunning"
            :disabled="!docInfo || !selectedClauses.length"
            @click="doBatchNer">
            {{ batchRunning ? `批量识别中… ${batchProgress.done}/${batchProgress.total}` : `对选中 ${selectedClauses.length} 条执行批量要素识别` }}
          </el-button>
          <el-button size="large" :disabled="batchRunning" @click="selectAllClauses">全选</el-button>
        </div>
        <el-progress v-if="batchRunning" :percentage="batchProgress.percent" :stroke-width="10" style="margin-top:12px" />
      </template>
    </el-card>

    <!-- Step 1: batch NER results -->
    <el-card v-else-if="step === 1" shadow="never">
      <template #header>
        <div class="card-header-row">
          <span class="card-title">批量要素识别结果（{{ batchResults.length }} 条）</span>
          <el-button size="small" @click="step = 0">返回文档</el-button>
        </div>
      </template>

      <el-table :data="batchResults" size="small" class="fill-table">
        <el-table-column type="expand">
          <template #default="{ row }">
            <div class="expand-body">
              <div class="clause-text small">{{ row.text }}</div>
              <div class="entity-tags">
                <el-tag v-for="(e, i) in row.entities" :key="i" size="small"
                  :type="entityTagType(e.type)" effect="dark" class="entity-tag">
                  {{ e.type }}:{{ e.text }}
                </el-tag>
              </div>
            </div>
          </template>
        </el-table-column>
        <el-table-column prop="clausePath" label="条款号" width="110" />
        <el-table-column prop="text" label="条款文本" min-width="360" show-overflow-tooltip />
        <el-table-column label="实体数" width="90">
          <template #default="{ row }">{{ row.entities.length }}</template>
        </el-table-column>
        <el-table-column label="实体类型" min-width="200">
          <template #default="{ row }">
            <el-tag v-for="t in entityTypesOf(row)" :key="t" size="small" :type="entityTagType(t)" effect="plain" style="margin-right:4px">{{ t }}</el-tag>
          </template>
        </el-table-column>
      </el-table>

      <div class="step-actions">
        <el-button type="primary" size="large" :loading="composing" @click="doComposeBatch">
          下一步：文档级规则组织
        </el-button>
      </div>
    </el-card>

    <!-- Step 2: document-level compose & review -->
    <el-card v-else-if="step === 2" shadow="never">
      <template #header>
        <div class="card-header-row">
          <span class="card-title">文档级规则组织（{{ docPolicy?.meta?.description }}）</span>
          <el-button size="small" @click="step = 1">上一步</el-button>
        </div>
      </template>

      <el-alert type="info" :closable="false" style="margin-bottom:12px"
        :title="`按上下文归并：${compiledCount} 条可执行草稿归入各上下文（PPE 取并集），与活动规则合并；${inexecutableCount} 条语义完整但视觉侧不可执行，仅入知识库`" />

      <div class="review-grid">
        <div class="review-left">
          <div class="sub-title">可执行草稿（按上下文归并）</div>
          <div v-for="(entry, cid) in compiledByContext" :key="cid" class="review-card">
            <div class="wc-head">
              <el-tag type="warning" effect="dark">{{ cid }}</el-tag>
              <span class="muted">{{ entry.count }} 条条款归入 · PPE 并集</span>
            </div>
            <div class="review-fields">
              <div class="rf-row">
                <span class="rf-label">优先级</span>
                <el-input-number v-model="docPolicy.contexts.find(c => c.context_id === cid).priority" :min="0" :max="1000" size="small" />
              </div>
              <div class="rf-row">
                <span class="rf-label">匹配模式</span>
                <el-radio-group v-model="docPolicy.contexts.find(c => c.context_id === cid).match_mode" size="small">
                  <el-radio-button value="any">any</el-radio-button>
                  <el-radio-button value="all">all</el-radio-button>
                  <el-radio-button value="default">default</el-radio-button>
                </el-radio-group>
              </div>
              <div class="rf-row">
                <span class="rf-label">触发关系</span>
                <div>
                  <div v-for="(t, i) in docPolicy.contexts.find(c => c.context_id === cid).trigger_relations" :key="i" class="trigger-row">
                    <el-select v-model="t.predicate" size="small" style="width:140px">
                      <el-option v-for="p in predicates" :key="p" :label="p" :value="p" />
                    </el-select>
                    <el-select v-model="t.object_name" size="small" style="width:180px">
                      <el-option v-for="o in objects" :key="o" :label="o" :value="o" />
                    </el-select>
                    <el-button size="small" text type="danger" @click="docPolicy.contexts.find(c => c.context_id === cid).trigger_relations.splice(i, 1)">删</el-button>
                  </div>
                  <el-button size="small" text type="primary"
                    @click="docPolicy.contexts.find(c => c.context_id === cid).trigger_relations.push({ predicate: 'operating', object_name: 'excavator' })">
                    + 添加
                  </el-button>
                </div>
              </div>
              <div class="rf-row">
                <span class="rf-label">必需 PPE</span>
                <el-checkbox-group v-model="docPolicy.contexts.find(c => c.context_id === cid).required_ppe" size="small">
                  <el-checkbox v-for="p in ppeList" :key="p" :value="p">{{ p }}</el-checkbox>
                </el-checkbox-group>
              </div>
            </div>
            <el-collapse class="src-collapse">
              <el-collapse-item title="来源条款">
                <div v-for="(s, i) in entry.sources" :key="i" class="src-item">
                  <el-tag size="small" effect="plain">{{ s.clausePath || '未编号' }}</el-tag>
                  <span class="muted">{{ s.text.slice(0, 80) }}</span>
                </div>
              </el-collapse-item>
            </el-collapse>
          </div>
        </div>

        <div class="review-right">
          <div class="sub-title">不可执行（仅知识库）</div>
          <div v-if="!inexecutableList.length" class="muted">无</div>
          <div v-for="(e, i) in inexecutableList" :key="i" class="review-card small">
            <el-tag size="small" type="info" effect="plain">{{ e.clausePath || '未编号' }}</el-tag>
            <div class="muted">{{ e.inexecutableReason }}</div>
            <div class="clause-text tiny">{{ e.text.slice(0, 100) }}</div>
          </div>
        </div>
      </div>

      <div class="step-actions">
        <el-button type="primary" size="large" @click="doPreviewDoc">预览整份规范 JSON</el-button>
      </div>
    </el-card>

    <!-- Step 3: preview & publish -->
    <el-card v-else shadow="never">
      <template #header>
        <div class="card-header-row">
          <span class="card-title">整份规范 JSON 预览与发布</span>
          <el-button size="small" @click="step = 2">上一步</el-button>
        </div>
      </template>

      <div v-if="validation" class="validation-panel">
        <el-alert v-if="validation.valid" type="success" :closable="false" title="校验通过" />
        <el-alert v-for="e in validation.errors" :key="e" type="error" :closable="false" :title="e" />
        <el-alert v-for="w in validation.warnings" :key="w" type="warning" :closable="false" :title="w" />
      </div>

      <pre class="json-box tall">{{ JSON.stringify(docPolicy, null, 2) }}</pre>

      <div class="step-actions">
        <el-button type="primary" size="large" :loading="publishing" :disabled="validation && !validation.valid" @click="doPublish">
          校验并发布整份规范规则（原子替换 + 冒烟测试）
        </el-button>
      </div>

      <el-result v-if="publishResult" :icon="publishResult.published ? 'success' : 'warning'"
        :title="publishResult.published ? '发布成功，规则已生效' : '发布被拦截'"
        :sub-title="publishResult.published
          ? `sha256: ${publishResult.publish?.sha256?.slice(0, 16)}… · 冒烟 ${publishResult.smoke?.caseCount} 例全过 · 缓存已清除${publishResult.mirror_error ? ' · MySQL 镜像失败: ' + publishResult.mirror_error : ''}`
          : publishResult.smoke?.failures?.join('; ') || validation?.errors?.join('; ')">
        <template #extra>
          <el-button type="primary" @click="resetAll">处理下一份规范</el-button>
        </template>
      </el-result>
    </el-card>

    <!-- LLM provider config dialog -->
    <el-dialog v-model="llmDialogVisible" title="大模型配置" width="560px">
      <el-alert type="info" :closable="false" style="margin-bottom:14px"
        title="API Key 加密存储于数据库，任何接口不会返回明文；留空表示沿用已保存的密钥" />
      <el-form label-width="100px">
        <el-form-item label="配置名称">
          <el-input v-model="llmForm.name" placeholder="如 SiliconFlow" />
        </el-form-item>
        <el-form-item label="Base URL">
          <el-input v-model="llmForm.baseUrl" placeholder="https://api.siliconflow.cn/v1/chat/completions" />
        </el-form-item>
        <el-form-item label="模型名称">
          <el-input v-model="llmForm.model" placeholder="deepseek-ai/DeepSeek-V4-Flash" />
        </el-form-item>
        <el-form-item label="API Key">
          <el-input v-model="llmForm.apiKey" type="password" show-password
            :placeholder="llmExisting?.hasKey ? `已保存（${llmExisting.keyMask}），留空则不修改` : 'sk-...'" />
        </el-form-item>
        <el-form-item v-if="llmExisting?.hasKey" label="密钥指纹">
          <span class="mono muted">MD5 {{ llmExisting.keyFingerprint?.slice(0, 12) }}…（用于核对，不含明文）</span>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="llmDialogVisible = false">取消</el-button>
        <el-button :loading="llmTesting" @click="doTestLlm">测试连通</el-button>
        <el-button type="primary" :loading="llmSaving" @click="doSaveLlm">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Document, Setting } from '@element-plus/icons-vue'
import {
  composeBatch, getRuleSourceStatus, getVersions,
  publishPolicy, rollbackVersion, runNerBatch, saveLlmConfig, testLlmConfig, uploadDocument, validatePolicy,
} from '@/api/ruleSource'

const step = ref(0)
const stepActive = computed(() => (step.value === 3 && publishResult.value?.published ? 4 : step.value))
const status = reactive({ qwen_configured: false, qwen_source: 'none', active_sha256: null })
const versions = ref([])
const nerOk = ref(false)

const docInfo = ref(null)
const clauseTableRef = ref(null)
const selectedClauses = ref([])
const batchRunning = ref(false)
const batchProgress = reactive({ done: 0, total: 0, percent: 0 })
const batchResults = ref([])

const composing = ref(false)
const docPolicy = ref(null)
const compiledByContext = ref({})
const compiledCount = ref(0)
const inexecutableList = ref([])
const inexecutableCount = ref(0)
const validation = ref(null)
const publishing = ref(false)
const publishResult = ref(null)

const predicates = ['operating', 'next_to', 'using', 'near', 'standing_on']
const objects = ['excavator', 'unprotected_edge', 'tools', 'rebar_zone', 'scaffold', 'bricklaying_zone']
const ppeList = ['helmet', 'vest', 'gloves']

function entityTagType(type) {
  return {
    SUBJECT: 'warning', CONSTRAINT: 'danger', ACTION: 'primary',
    OBJECT: 'success', SCENE: 'info', TARGET: '', TEMP_EXCEPTION: 'info',
  }[type] || 'info'
}
function entityTypesOf(row) {
  return [...new Set(row.entities.map(e => e.type))]
}

async function refreshStatus() {
  try {
    const data = await getRuleSourceStatus()
    Object.assign(status, {
      qwen_configured: data.qwen_configured,
      qwen_source: data.qwen_source,
      active_sha256: data.active_sha256,
    })
    nerOk.value = data.ner_service?.status === 'ok'
    const v = await getVersions()
    versions.value = v || []
  } catch { /* ignore */ }
}
onMounted(refreshStatus)

async function handleFileSelect(file) {
  const formData = new FormData()
  formData.append('file', file.raw)
  try {
    const data = await uploadDocument(formData)
    docInfo.value = data
    batchResults.value = []
    if (data.scannedPages > 0) {
      if (data.ocrUsed > 0) {
        ElMessage.success(`解析完成：${data.clauseCount} 条条款（${data.ocrUsed} 个扫描页已 OCR）`)
      } else {
        ElMessage.warning(`检测到 ${data.scannedPages} 个扫描页但未完成 OCR——请先配置大模型 Key 且模型支持视觉(VL)`)
      }
    } else {
      ElMessage.success(`解析完成：${data.clauseCount} 条条款`)
    }
  } catch (e) {
    ElMessage.error('解析失败: ' + (e.message || '未知错误'))
  }
}

function onClauseSelect(rows) {
  selectedClauses.value = rows.map((_, i) => docInfo.value.clauses.indexOf(_)).filter(i => i >= 0)
  // selection-change gives row objects; map by identity
  selectedClauses.value = rows.map(r => docInfo.value.clauses.indexOf(r)).filter(i => i >= 0)
}

function selectAllClauses() {
  if (!clauseTableRef.value) return
  docInfo.value.clauses.forEach((_, i) => clauseTableRef.value.toggleRowSelection(docInfo.value.clauses[i], true))
}

async function doBatchNer() {
  batchRunning.value = true
  batchProgress.total = selectedClauses.value.length || docInfo.value.clauseCount
  batchProgress.done = 0
  batchProgress.percent = 0
  try {
    const data = await composeBatchNer()
    batchResults.value = data.results
    step.value = 1
    ElMessage.success(`批量识别完成：${data.total} 成功 / ${data.errorCount} 失败`)
  } catch (e) {
    ElMessage.error('批量识别失败: ' + (e.message || '未知错误'))
  } finally {
    batchRunning.value = false
  }
}

async function composeBatchNer() {
  // Use the batch API; progress bar simulates by chunked timer.
  const timer = setInterval(() => {
    batchProgress.done = Math.min(batchProgress.done + 1, batchProgress.total - 1)
    batchProgress.percent = Math.round(batchProgress.done * 100 / Math.max(batchProgress.total, 1))
  }, 800)
  try {
    const data = await runNerBatch({
      sessionId: docInfo.value.sessionId,
      clauseIndexes: selectedClauses.value.length ? selectedClauses.value : null,
    })
    return data
  } finally {
    clearInterval(timer)
    batchProgress.done = batchProgress.total
    batchProgress.percent = 100
  }
}

async function doComposeBatch() {
  composing.value = true
  try {
    const data = await composeBatch({ sessionId: docInfo.value.sessionId })
    docPolicy.value = data.policy
    compiledCount.value = data.compiledCount
    inexecutableCount.value = data.inexecutableCount
    inexecutableList.value = data.inexecutable

    // Group compiled entries by context for review UI.
    const grouped = {}
    for (const entry of data.compiled) {
      const cid = entry.contextId
      grouped[cid] = grouped[cid] || { count: 0, sources: [] }
      grouped[cid].count += 1
      grouped[cid].sources.push({ clausePath: entry.clausePath, text: entry.text })
    }
    compiledByContext.value = grouped
    step.value = 2
  } catch (e) {
    ElMessage.error('文档级组织失败: ' + (e.message || '未知错误'))
  } finally {
    composing.value = false
  }
}

async function doPreviewDoc() {
  try {
    const data = await validatePolicy({ policy: docPolicy.value })
    validation.value = data
    step.value = 3
  } catch (e) {
    ElMessage.error('校验失败: ' + (e.message || '未知错误'))
  }
}

async function doPublish() {
  publishing.value = true
  try {
    publishResult.value = await publishPolicy({
      policy: docPolicy.value,
      note: `document: ${docInfo.value?.fileName}`,
    })
    if (publishResult.value.published) {
      ElMessage.success('整份规范规则已发布生效')
      refreshStatus()
    } else {
      ElMessage.warning('发布被拦截，请查看原因')
    }
  } catch (e) {
    ElMessage.error('发布失败: ' + (e.message || '未知错误'))
  } finally {
    publishing.value = false
  }
}

async function doRollback(name) {
  try {
    await ElMessageBox.confirm(`确认回滚到 ${name}？当前活动规则将被替换。`, '回滚确认', { type: 'warning' })
    await rollbackVersion(name)
    ElMessage.success('已回滚')
    refreshStatus()
  } catch { /* cancelled */ }
}

function resetAll() {
  step.value = 0
  docInfo.value = null
  batchResults.value = []
  docPolicy.value = null
  compiledByContext.value = {}
  validation.value = null
  publishResult.value = null
  refreshStatus()
}

/* ---------- LLM config ---------- */
const llmDialogVisible = ref(false)
const llmExisting = ref(null)
const llmForm = reactive({ name: '', baseUrl: '', model: '', apiKey: '' })
const llmSaving = ref(false)
const llmTesting = ref(false)

async function openLlmDialog() {
  llmDialogVisible.value = true
  try {
    const data = await getLlmConfig()
    llmExisting.value = data.provider
    if (data.provider) {
      llmForm.name = data.provider.name
      llmForm.baseUrl = data.provider.baseUrl
      llmForm.model = data.provider.model
      llmForm.apiKey = ''
    } else {
      llmForm.name = 'SiliconFlow'
      llmForm.baseUrl = 'https://api.siliconflow.cn/v1/chat/completions'
      llmForm.model = 'deepseek-ai/DeepSeek-V4-Flash'
      llmForm.apiKey = ''
    }
  } catch { /* ignore */ }
}

async function doSaveLlm() {
  llmSaving.value = true
  try {
    await saveLlmConfig({ ...llmForm })
    ElMessage.success('大模型配置已保存（密钥已加密）')
    llmDialogVisible.value = false
    refreshStatus()
  } catch (e) {
    ElMessage.error('保存失败: ' + (e.message || '未知错误'))
  } finally {
    llmSaving.value = false
  }
}

async function doTestLlm() {
  llmTesting.value = true
  try {
    const data = await testLlmConfig({ ...llmForm })
    if (data.ok) {
      ElMessage.success(`连通成功（${data.model}）`)
    } else {
      ElMessage.error('连通失败: ' + data.error)
    }
  } catch (e) {
    ElMessage.error('测试失败: ' + (e.message || '未知错误'))
  } finally {
    llmTesting.value = false
  }
}
</script>

<style scoped>
.rule-source-page {
  display: flex;
  flex-direction: column;
  gap: 16px;
  min-height: 100%;
}

/* 让当前步骤卡片撑满剩余高度，内部区域自适应 */
.rule-source-page :deep(.el-card) {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
}
.rule-source-page :deep(.el-card__body) {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
}
.rule-source-page :deep(.el-card__body > .upload-row),
.rule-source-page :deep(.el-card__body > .analysis-row),
.rule-source-page :deep(.el-card__body > .review-grid) {
  flex: 1;
  min-height: 0;
}
.rule-source-page :deep(.upload-row .doc-uploader :deep(.el-upload-dragger)),
.rule-source-page :deep(.upload-row .el-upload-dragger) {
  height: 100%;
  display: flex;
  align-items: center;
  justify-content: center;
}

.page-steps {
  background: transparent;
  border-radius: 8px;
  padding: 18px 8px 12px;
  border: 1px solid var(--tech-border-faint);
}

.card-title {
  font-weight: 600;
  font-size: 15px;
  color: var(--tech-text-primary);
}

.card-header-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.upload-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 340px;
  gap: 20px;
  flex: 1;
  min-height: 0;
}
.upload-row :deep(.el-upload-dragger) {
  height: 100%;
  min-height: 320px;
  display: flex;
  align-items: center;
  justify-content: center;
}
.upload-row .side-panel {
  display: flex;
  flex-direction: column;
  min-height: 0;
}
.upload-row .side-panel .history-list {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
}

.doc-uploader { width: 100%; }

.upload-placeholder {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
  color: var(--tech-text-faint);
  padding: 46px 0;
}

.upload-placeholder p { margin: 0; font-size: 14px; }
.hint { font-size: 12px !important; color: var(--tech-text-faint); }

.side-panel {
  border-left: 1px solid var(--tech-border-faint);
  padding-left: 20px;
}

.panel-title {
  font-weight: 600;
  font-size: 14px;
  color: var(--tech-text-primary);
  margin-bottom: 10px;
}

.status-list { display: flex; flex-direction: column; gap: 8px; }

.status-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 13px;
  color: var(--tech-text-secondary);
}

.mono { font-family: 'JetBrains Mono', monospace; font-size: 12px; }
.sha { color: var(--tech-text-secondary); }
.muted { color: var(--tech-text-secondary); font-size: 12px; }

.version-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 6px 0;
  border-bottom: 1px dashed var(--tech-border-faint);
  font-size: 12px;
}

.clause-text {
  background: rgba(6, 21, 37, 0.5);
  border: 1px solid var(--tech-border-faint);
  border-radius: 8px;
  padding: 12px 14px;
  font-size: 14px;
  line-height: 1.7;
  color: var(--tech-text-primary);
}

.clause-text.small { font-size: 13px; padding: 8px 10px; margin-bottom: 8px; }
.clause-text.tiny { font-size: 12px; padding: 6px 8px; margin-top: 6px; }

.expand-body { padding: 8px 20px; }
.entity-tags { margin-top: 6px; }
.entity-tag { margin: 0 2px; }

.step-actions {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  margin-top: 16px;
  padding-top: 14px;
  border-top: 1px solid var(--tech-border-faint);
  flex-shrink: 0;
}

.review-grid {
  display: grid;
  grid-template-columns: 1fr 300px;
  gap: 16px;
  align-items: start;
}

.review-left, .review-right {
  display: flex;
  flex-direction: column;
  gap: 10px;
  flex: 1;
  min-height: 0;
  overflow-y: auto;
}

.sub-title { font-weight: 600; font-size: 13px; color: var(--tech-text-secondary); }

.review-card {
  border: 1px solid var(--tech-border-faint);
  border-radius: 8px;
  padding: 12px 14px;
}

.review-card.small { padding: 10px 12px; }

.wc-head { display: flex; align-items: center; gap: 8px; margin-bottom: 10px; }
.review-fields { display: flex; flex-direction: column; gap: 8px; }
.rf-row { display: flex; align-items: flex-start; gap: 10px; }
.rf-label { width: 66px; font-size: 12px; color: var(--tech-text-secondary); padding-top: 4px; flex-shrink: 0; }
.trigger-row { display: flex; gap: 6px; margin-bottom: 4px; align-items: center; }
.src-collapse { margin-top: 8px; }
.src-item { display: flex; gap: 8px; align-items: flex-start; padding: 4px 0; font-size: 12px; }

.validation-panel { display: flex; flex-direction: column; gap: 8px; margin-bottom: 12px; }

.json-box {
  background: rgba(4, 16, 29, 0.92);
  color: #9fd8ef;
  border-radius: 8px;
  padding: 12px 14px;
  font-size: 12px;
  max-height: 300px;
  overflow: auto;
}

.json-box.tall { max-height: 420px; }
</style>

<style scoped>
.fill-table {
  flex: 1;
  min-height: 0;
}
.rule-source-page :deep(.el-card__body > .el-table.fill-table) {
  flex: 1;
}
</style>
