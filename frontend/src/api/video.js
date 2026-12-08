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

const associationPath = '/video/association'

export function getTrackletSets(videoId) {
  return request.get(associationPath + '/tracklet-sets', { params: { videoId, pageSize: 100 } })
}
export function importTrackletSet(videoId, file) {
  const data = new FormData()
  data.append('videoId', videoId)
  data.append('file', file)
  return request.post(associationPath + '/tracklet-sets', data)
}
export function createAssociationTask(data) {
  return request.post(associationPath + '/tasks', data)
}
export function getAssociationTasks(params) {
  return request.get(associationPath + '/tasks', { params })
}
export function getAssociationTask(id) {
  return request.get(associationPath + '/tasks/' + id)
}
export function getAssociationWindows(id, pageNum) {
  return request.get(associationPath + '/tasks/' + id + '/windows', { params: { pageNum, pageSize: 20 } })
}
function associationWindowPath(id, windowKey) {
  return associationPath + '/tasks/' + id + '/windows/' + encodeURIComponent(windowKey)
}
export function getAssociationWindow(id, windowKey) {
  return request.get(associationWindowPath(id, windowKey))
}
export function getAssociationObservations(id, windowKey, nodeId, pageNum) {
  return request.get(associationWindowPath(id, windowKey) + '/nodes/' + encodeURIComponent(nodeId) + '/observations',
    { params: { pageNum, pageSize: 500 } })
}
export function getAssociationEvidence(id, windowKey, nodeAId, nodeBId) {
  return request.get(associationWindowPath(id, windowKey) + '/evidence', { params: { nodeAId, nodeBId } })
}
export function getAssociationEvents(id, windowKey, slot, pageNum) {
  return request.get(associationWindowPath(id, windowKey) + '/events', { params: { slot, pageNum, pageSize: 20 } })
}
