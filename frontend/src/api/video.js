import request from './request'

/** POST /api/video/upload */
export function uploadVideo(formData) {
  return request.post('/video/upload', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
    timeout: 300000,
  })
}

/** GET /api/video/list */
export function getVideoList(params) {
  return request.get('/video/list', { params })
}

/** GET /api/video/:id */
export function getVideo(id) {
  return request.get(`/video/${id}`)
}

/** GET /api/video/:id/sampling-plan?sampleFps= */
export function getSamplingPlan(id, sampleFps) {
  return request.get(`/video/${id}/sampling-plan`, { params: { sampleFps } })
}

/** POST /api/video/:id/extract { sampleFps } */
export function extractFrames(id, data) {
  return request.post(`/video/${id}/extract`, data)
}

/** GET /api/video/:id/frames */
export function getVideoFrames(id) {
  return request.get(`/video/${id}/frames`)
}

/** POST /api/video/:id/infer { frameIds? } */
export function inferVideo(id, data = {}) {
  return request.post(`/video/${id}/infer`, data)
}

/** GET /api/video/:id/status */
export function getVideoStatus(id) {
  return request.get(`/video/${id}/status`)
}

/** GET /api/video/:id/worker-report */
export function getWorkerReport(id) {
  return request.get(`/video/${id}/worker-report`)
}
