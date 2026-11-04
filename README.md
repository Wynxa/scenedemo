# SceneDemo — 智慧施工高危行为预警系统

施工安全全链路演示系统：规范文本抽取结构化规则 → 图像/视频现场感知 → 规则驱动的高危行为推理 → 可追溯预警。

> 本仓库只包含应用代码与算法源码。模型权重、生成数据、日志与本地数据库均被 `.gitignore` 排除，需按下文从权重归档中恢复。

---

## 1. 环境要求

| 项 | 要求 | 说明 |
| --- | --- | --- |
| 操作系统 | Windows 10/11 或 Linux | 开发环境为 Windows |
| Python | 3.10+（原环境 3.13） | 建议使用独立的 conda/venv 环境（原环境名 `cssmx`） |
| Node.js | 18+，含 npm | 前端构建与开发服务器 |
| MySQL | 8.x | 需先创建空库 `scene_behavior` |
| GPU（可选） | 与驱动匹配的 CUDA 版 PyTorch | CPU 也可运行，但场景图阶段明显更慢（单图约数分钟） |
| 磁盘 | 预留 ≥ 10 GB | 权重约 5.4 GB（其中场景图模型 3.6 GB） |

主要 Python 依赖（见 `backend/requirements.txt`）：

```
Flask>=3.0, Flask-SQLAlchemy, Flask-Migrate, Flask-SocketIO
PyMySQL, cryptography, PyJWT
torch>=2.4, torchvision, transformers>=5.0, timm, einops, yacs
ultralytics（YOLO 检测）, opencv-python
pypdf, PyMuPDF（PDF 文本层与扫描页渲染）
requests, Pillow, openpyxl, reportlab
```

---

## 2. 项目结构

```text
scenedemo/
├─ backend/                          # Flask 主后端（端口 5000）
│  ├─ app/
│  │  ├─ api/                        # 11 个接口蓝图，共 83 条 REST 接口
│  │  ├─ models/                     # SQLAlchemy 数据模型（19 张表）
│  │  ├─ services/                   # 业务服务：解析、规则编译发布、任务编排、算法适配
│  │  ├─ tasks/  · utils/            # 后台任务与通用工具
│  │  └─ __init__.py                 # 应用工厂，注册蓝图与数据库引导
│  ├─ algorithms/                    # 4 个算法服务
│  │  ├─ detector_service/           #   目标检测（YOLO，进程内调用）
│  │  ├─ scene_graph_service/        #   场景图关系识别（进程内调用）
│  │  ├─ hazard_reasoning_service/   #   危险推理（进程内调用）
│  │  └─ rule_extraction_service/    #   规范要素抽取（独立 HTTP 服务，端口 5100）
│  ├─ resources/
│  │  ├─ hazard_reasoning/           # 推理权重、原型清单、规则目录（active/versions/drafts/schemas）
│  │  ├─ scene_graph/                # 关系模型权重、GloVe 词向量、VG 字典
│  │  ├─ hf_models/                  # 本地 BERT（离线加载）
│  │  └─ rule_engine/                # 规则模板、上下文目录、视觉词表、回归用例
│  ├─ instance/                      # 运行时配置（algorithm_runtime.json）与本地数据库
│  ├─ uploads/                       # 上传的图像 / 视频 / 规范文档（运行时生成）
│  ├─ migrations/                    # Flask-Migrate 迁移目录
│  ├─ requirements.txt · run.py · wsgi.py · init_db.py
│  └─ .env.example                   # 环境变量模板
├─ frontend/                         # Vue 3 + Element Plus（开发端口 80，代理到 5000）
│  └─ src/{api, views, components, router, store, styles}
├─ weight/                           # 检测模型权重（stw / yolo）
├─ deploy/                           # Nginx / Cloudflare Tunnel 部署示例
├─ docs/                             # 设计文档、论文写作草稿、ER 图源文件
├─ tools/                            # 辅助脚本
├─ docker-compose.yml
└─ README.md
```

---

## 3. 模型权重清单与放置路径

所有权重均**不入库**。路径以 `backend/instance/algorithm_runtime.json` 为准，其中 `__PROJECT_ROOT__` 指仓库根目录，`__BACKEND_ROOT__` 指 `backend/`。

### 3.1 目标检测（YOLO）

| 文件放置路径 | 约大小 | 用途 |
| --- | ---: | --- |
| `weight/stw/best.pt` | 11 MB | 防护用品检测（helmet / gloves / vest） |
| `weight/yolo/best.pt` | 61 MB | 通用场景检测（worker / excavator / scaffold / rebar_zone） |

### 3.2 场景图关系识别

| 文件放置路径 | 约大小 | 用途 |
| --- | ---: | --- |
| `backend/resources/scene_graph/model_0006000.pth` | 3.6 GB | 关系识别主权重 |
| `backend/resources/scene_graph/glove.6B.300d.pt` | 466 MB | 词向量（预处理缓存） |
| `backend/resources/scene_graph/VG-SGG-with-attri.h5` | 5 MB | 关系类别字典与标注数据 |
| `backend/resources/scene_graph/VG-SGG-dicts-with-attri.json` | < 1 MB | 类别 / 谓词字典（随仓库或随权重归档） |
| `backend/resources/scene_graph/image_data.json` | < 1 MB | 图像元数据占位（随仓库） |

### 3.3 危险推理（双编码器）

| 文件放置路径 | 约大小 | 用途 |
| --- | ---: | --- |
| `backend/resources/hazard_reasoning/best_model.pt` | 422 MB | 危险推理模型权重 |
| `backend/resources/hazard_reasoning/rule_prototypes_v1.json` | 27 KB | 安全/危险原型清单（**随仓库提供**） |
| `backend/resources/hazard_reasoning/rules/active/hazard_context_policies.json` | 5 KB | 生效规则集（**随仓库提供**，发布后原地更新） |
| `backend/resources/hf_models/bert-base-uncased/` | ~4 MB | BERT 配置与词表（**随仓库提供**，权重由上面的 checkpoint 回填） |

### 3.4 规范要素抽取（独立服务，端口 5100）

| 文件放置路径 | 约大小 | 用途 |
| --- | ---: | --- |
| `backend/algorithms/rule_extraction_service/artifacts/best.pt` | 422 MB | Candidate-Path 要素抽取权重（seed-2026，Dev F1 0.871） |
| `backend/algorithms/rule_extraction_service/artifacts/bert_config/pytorch_model.bin` | 392 MB | 中文 BERT 骨干权重 |
| `backend/algorithms/rule_extraction_service/artifacts/bert_config/config.json` | < 1 MB | **随仓库提供** |
| `backend/algorithms/rule_extraction_service/artifacts/tokenizer/` | < 1 MB | **随仓库提供**（vocab.txt 等） |
| `backend/algorithms/rule_extraction_service/artifacts/lexicon_cache/word_vocab.pkl` | 0.1 MB | 词表缓存（**随权重归档**，pickle 依赖类路径 `processors.vocab`） |
| `backend/algorithms/rule_extraction_service/artifacts/lexicon_cache/trie_tree.pkl` | 5.3 MB | 词典树缓存（**随权重归档**，依赖类路径 `processors.trie_tree`） |

**校验值**：`best.pt` 的 SHA-256 应为
`9E535CB14EEF810CC8681A701DEBC77A98E473A9CCEB07E01BF5E790E99A431E`
（与 `artifacts/README.md` 一致，加载后可通过 `GET /v1/model-info` 核对）。

### 3.5 权重恢复速查

```powershell
# 在仓库根目录执行，源路径换成你的权重归档位置
Copy-Item <ARCHIVE>\stw\best.pt                 weight\stw\best.pt
Copy-Item <ARCHIVE>\yolo\best.pt                weight\yolo\best.pt
Copy-Item <ARCHIVE>\scene_graph\*               backend\resources\scene_graph\ -Recurse
Copy-Item <ARCHIVE>\hazard_reasoning\best_model.pt backend\resources\hazard_reasoning\best_model.pt
Copy-Item <ARCHIVE>\candidate_path\best.pt      backend\algorithms\rule_extraction_service\artifacts\best.pt
Copy-Item <ARCHIVE>\candidate_path\pytorch_model.bin backend\algorithms\rule_extraction_service\artifacts\bert_config\pytorch_model.bin
Copy-Item <ARCHIVE>\candidate_path\*.pkl        backend\algorithms\rule_extraction_service\artifacts\lexicon_cache\
```

---

## 4. 部署步骤

### 4.1 数据库

```sql
CREATE DATABASE scene_behavior CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
```

### 4.2 环境变量

复制 `backend/.env.example` 为 `backend/.env` 并填写（`.env` 已被忽略，切勿提交）：

```ini
DATABASE_URL=mysql+pymysql://USER:PASSWORD@127.0.0.1:3306/scene_behavior
SECRET_KEY=<长随机串>
JWT_SECRET_KEY=<另一长随机串>
INFERENCE_WORKERS=1
INFERENCE_QUEUE_SIZE=8
FLASK_ENV=development
```

程序不自动读取 `.env`，需在启动前注入到 shell 环境（PowerShell 示例）：

```powershell
$env:DATABASE_URL='mysql+pymysql://root:你的密码@127.0.0.1:3306/scene_behavior'
$env:SECRET_KEY='...'; $env:JWT_SECRET_KEY='...'
```

**大模型（Qwen / OCR）配置**：不需要写进环境变量。启动后在「规则库管理 → 规则来源 → 大模型配置」中填写 Base URL、模型名与 API Key；Key 以 Fernet 密文存入 `llm_provider` 表，任何接口只返回掩码与 MD5 指纹。若需环境变量兜底，可用 `QWEN_API_KEY` / `QWEN_BASE_URL` / `QWEN_MODEL` / `QWEN_VISION_MODEL`。

### 4.3 运行时配置

```powershell
Copy-Item backend\instance\algorithm_runtime.example.json backend\instance\algorithm_runtime.json
```

按需把所有 `"device": "cpu"` 改为 `"cuda"`（GPU 部署）。该文件中的 `rule_extraction_service` 字段须与要素抽取服务地址一致（默认 `http://127.0.0.1:5100`）。

### 4.4 安装依赖

```powershell
cd backend;  python -m pip install -r requirements.txt
cd ..\frontend;  npm ci
```

### 4.5 启动（三个进程）

```powershell
# ① 要素抽取服务（5100）——需先加载 422 MB 权重，首次约 20 秒
cd backend\algorithms\rule_extraction_service
python -m app.api

# ② 主后端（5000）——启动时自动建表与种子数据
cd backend
python run.py

# ③ 前端（80）
cd frontend
npm run dev -- --host 0.0.0.0
```

访问 `http://localhost`。三个服务的健康检查：`http://127.0.0.1:5000/api/health`、`http://127.0.0.1:5100/health`。

> 顺序建议：先起 5100，再起 5000，最后前端。主后端不依赖 5100 启动，但「规则抽取」页面的要素识别按钮需要 5100 在线。

---

## 5. 功能与页面

| 菜单 | 页面 | 主要能力 |
| --- | --- | --- |
| 系统首页 | 驾驶舱 | 指标卡、业务闭环流程、风险分布、最近任务与运行状态 |
| 场景图推理 | 推理流水线 | 单图上传 → 检测 → 场景图 → 危险推理 → 结果联动 |
| 场景图推理 | 视频链路推理 | 视频上传、采样抽帧、逐帧推理、帧回放与工人级风险报告 |
| 规则库管理 | 规则来源 | 规范上传/OCR → 批量要素抽取 → 文档级规则组织 → 校验发布与回滚 |
| 规则库管理 | 危险规则库 | 生效规则的数据库镜像 CRUD 与 JSON 导入导出 |
| 资源管理 | 图像数据集 / 模型注册 / 检测任务 / 检测结果 / 评估报告 | 数据与模型管理、结果查询、报告导出 |
| 顶栏 | 监控大屏 | 全屏驾驶舱：现场原图 / 检测标注 / 场景图（可拖拽缩放）/ 研判结论 |

---

## 6. 常见问题

| 现象 | 原因与处理 |
| --- | --- |
| 启动报 `Access denied for user` | 未注入 `DATABASE_URL`，或密码错误 |
| `HazardRuntimePathsConfig got an unexpected keyword argument` | 运行时配置里有多余字段且服务版本过旧；当前版本已容错，更新代码即可 |
| 危险推理阶段失败 | 优先检查 `best_model.pt` 是否存在、`context_policy` 指向的文件是否存在 |
| 规则发布后推理结果未变化 | 发布器已清缓存；若把推理拆成独立进程，需重启该进程 |
| PDF 解析出 0 条条款 | 扫描版且未配置大模型 Key（OCR 依赖视觉模型）；或条款编号不符合"数字.数字"格式 |
| 场景图阶段极慢 | CPU 推理 3.6 GB 模型属正常，单图数分钟；建议 GPU 部署 |
| 页面样式错乱/表格白底 | 浏览器缓存，`Ctrl+Shift+R` 强刷 |

---

## 7. Git 与权重约定

- `.gitignore` 已排除：`*.pt`、`*.pth`、`*.bin`、`*.pkl`、`backend/uploads/`、`backend/instance/algorithm_runtime.json`、`backend/algorithms/rule_extraction_service/artifacts/{best.pt,bert_config/pytorch_model.bin,lexicon_cache/*.pkl}`、`.env`。
- 首次克隆后必须按第 3 节恢复权重，否则检测/场景图/推理/要素抽取均无法运行。
- 规则集、原型清单、模板与词表（JSON/YAML）**随仓库版本管理**，属于可复现的配置资产。
