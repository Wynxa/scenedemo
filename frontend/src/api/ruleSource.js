import request from './request'

/** GET /api/rule-source/status */
export function getRuleSourceStatus() {
  return request.get('/rule-source/status')
}

/** GET /api/rule-source/llm-config */
export function getLlmConfig() {
  return request.get('/rule-source/llm-config')
}

/** POST /api/rule-source/llm-config */
export function saveLlmConfig(data) {
  return request.post('/rule-source/llm-config', data)
}

/** POST /api/rule-source/llm-config/test */
export function testLlmConfig(data) {
  return request.post('/rule-source/llm-config/test', data)
}

/** POST /api/rule-source/upload-document (multipart) */
export function uploadDocument(formData) {
  return request.post('/rule-source/upload-document', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
    timeout: 120000,
  })
}

/** POST /api/rule-source/qwen-extract */
export function qwenExtract(data) {
  return request.post('/rule-source/qwen-extract', data, { timeout: 120000 })
}

/** POST /api/rule-source/qwen-preannotate */
export function qwenPreannotate(data) {
  return request.post('/rule-source/qwen-preannotate', data, { timeout: 120000 })
}

/** POST /api/rule-source/ner */
export function runNer(data) {
  return request.post('/rule-source/ner', data, { timeout: 180000 })
}

/** POST /api/rule-source/ner-batch — document-level batch NER */
export function runNerBatch(data) {
  return request.post('/rule-source/ner-batch', data, { timeout: 600000 })
}

/** POST /api/rule-source/compose-batch — document-level rule compilation */
export function composeBatch(data) {
  return request.post('/rule-source/compose-batch', data)
}

/** POST /api/rule-source/compose — returns {suggestion, context, executable, ...} */
export function composeRule(data) {
  return request.post('/rule-source/compose', data)
}

/** POST /api/rule-source/preview */
export function previewPolicy(data) {
  return request.post('/rule-source/preview', data)
}

/** POST /api/rule-source/validate */
export function validatePolicy(data) {
  return request.post('/rule-source/validate', data)
}

/** POST /api/rule-source/publish */
export function publishPolicy(data) {
  return request.post('/rule-source/publish', data, { timeout: 180000 })
}

/** GET /api/rule-source/active */
export function getActivePolicy() {
  return request.get('/rule-source/active')
}

/** GET /api/rule-source/versions */
export function getVersions() {
  return request.get('/rule-source/versions')
}

/** POST /api/rule-source/rollback/:name */
export function rollbackVersion(name) {
  return request.post(`/rule-source/rollback/${name}`)
}
