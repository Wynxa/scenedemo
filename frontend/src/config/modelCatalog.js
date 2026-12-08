export const YOLO_DETECTION = 'yolo_detection'
export const PPE_DETECTION = 'ppe_detection'
export const CROSS_CAMERA_ASSOCIATION = 'cross_camera_association'
export const FULL_PIPELINE = 'full_pipeline'

export const runtimeLabels = {
  local_python: '进程内 Python',
  http_service: '独立服务',
}

export const modelTypes = [
  {
    value: YOLO_DETECTION,
    label: 'YOLO 检测',
    placement: '独立目标检测',
    runtimeTypes: ['local_python'],
    checkpointLabel: 'Checkpoint 路径',
    placeholder: 'checkpoints/helmet_yolo.pt',
    trial: 'image',
  },
  {
    value: PPE_DETECTION,
    label: '安全帽与背心检测',
    placement: '场景图 / 视频 · 目标检测',
    runtimeTypes: ['local_python', 'http_service'],
    checkpointLabel: '部署引用',
    placeholder: 'artifact:ppe-v1',
    fields: [
      { key: 'description', label: '说明', type: 'text' },
      { key: 'scoreThreshold', label: '置信度阈值', type: 'probability' },
    ],
    trial: 'image',
  },
  {
    value: CROSS_CAMERA_ASSOCIATION,
    label: '跨摄像头关联',
    placement: '视频链路 · 跨摄像头关联',
    runtimeTypes: ['http_service', 'local_python'],
    checkpointLabel: '部署引用',
    placeholder: 'artifact:vep-ga-v1',
    fields: [
      { key: 'description', label: '说明', type: 'text' },
      { key: 'defaultMethod', label: '默认分配方法', type: 'text' },
    ],
    trial: 'association',
  },
]

export const pipelineModelTypes = [
  { value: 'pipeline_stw_ppe', label: 'STW-YOLO', placement: '全链路 · 目标检测' },
  { value: 'pipeline_yolo_general', label: '通用 YOLO', placement: '全链路 · 目标检测' },
  { value: 'pipeline_scene_graph', label: 'HTCL 场景图模型', placement: '全链路 · 场景图构建' },
  { value: 'pipeline_hazard_reasoning', label: '双编码器危险推理模型', placement: '全链路 · 危险推理' },
]

export function isPipelineModel(serviceType) {
  return pipelineModelTypes.some((type) => type.value === serviceType)
}

export const fullPipeline = {
  id: FULL_PIPELINE,
  name: '全链路推理',
  stages: [
    {
      key: 'detector',
      label: '目标检测',
      models: ['STW-YOLO', '通用 YOLO'],
      enhancementType: PPE_DETECTION,
    },
    { key: 'scene_graph', label: '场景图构建', models: ['HTCL 场景图模型'] },
    { key: 'reasoning', label: '危险推理', models: ['双编码器危险推理模型'] },
  ],
}

export function getModelType(serviceType) {
  return modelTypes.find((type) => type.value === serviceType) ||
    pipelineModelTypes.find((type) => type.value === serviceType)
}

export function isEnhancement(serviceType) {
  return Boolean(getModelType(serviceType)?.fields)
}


export function describeDetectionSource(row) {
  const branch = { stw_ppe: 'STW-YOLO', yolo_general: '通用 YOLO' }[row.sourceBranch]
  const name = branch || row.sourceModel || row.sourceBranch
  if (!name) return '—'
  const version = row.extraJson?.modelVersion
  return version ? name + ' v' + version : name
}
