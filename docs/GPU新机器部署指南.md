# SceneDemo：GPU 新机器非 Docker 部署指南

本指南采用“前端静态构建 + Nginx 反向代理 + Flask 后端 + MySQL/Redis”的部署形式，不使用 Docker。Nginx 是统一访问入口；Flask、MySQL、Redis 和模型推理仍需分别运行。

## 1. 新机器需要准备的环境

| 类别 | 必需环境 | 建议或要求 |
|---|---|---|
| 操作系统 | Windows 10/11 64 位，或 Linux | Windows 部署可直接使用 `deploy/nginx/nginx.windows.conf.example`。 |
| GPU 驱动 | NVIDIA 驱动 | 执行 `nvidia-smi` 能识别显卡和驱动。 |
| Python | Python 3.10 或 3.11 | 建议 Conda 单独创建 `scenedemo` 环境；不要直接使用系统 Python。 |
| 深度学习运行时 | CUDA 版 PyTorch 与 torchvision | 必须与 NVIDIA 驱动兼容；先通过 PyTorch 官方安装选择器安装，再安装项目其余依赖。 |
| Node.js | Node.js 18+，推荐 LTS 20 | 用于 `npm ci` 与 `npm run build`。 |
| 数据库 | MySQL 8 | 创建 `scene_behavior` 数据库，字符集使用 `utf8mb4`。 |
| 消息队列 | Redis 7+ | 生产模式中供 Celery 使用。Windows 可使用 WSL2 中的 Redis 或兼容 Redis 服务。 |
| Web 服务 | Nginx | 用于托管 `frontend/dist`、代理 API/WebSocket/上传文件。 |
| 工具 | Git、PowerShell 或终端 | 用于拉取代码与执行启动命令。 |

> GPU 显存建议按实际模型验证。三段模型在同一 Python 进程中保持热加载，显存不足时应先降低检测输入尺寸、保持单推理工作线程，或改为分服务部署。

## 2. 需要从旧机器额外复制的文件

以下文件均被 Git 忽略，克隆代码后必须从模型归档或旧机器复制到**同样的相对路径**。

| 目标位置 | 内容 |
|---|---|
| `weight/stw/best.pt` | STW-YOLO PPE 检测权重。 |
| `weight/yolo/best.pt` | 通用 YOLO 场景主体检测权重。 |
| `backend/resources/scene_graph/r3_shared_4k/` | 新 R3 的 model_final.pth、config.yml 与 geometry_patch.json，三者须一起迁移。 |
| `backend/resources/scene_graph/glove.6B.300d.pt` | 场景图词向量资源。 |
| `backend/resources/scene_graph/VG-SGG-with-attri.h5` | 场景图数据资源。 |
| `backend/resources/hazard_reasoning/best_model.pt` | 危险行为推理模型权重。 |
| `backend/resources/hf_models/bert-base-uncased/` | 本地 BERT 配置和 tokenizer 目录；双编码器 checkpoint 已包含其骨干参数，可离线回填，不要求额外下载独立 BERT 权重。 |
| `backend/instance/algorithm_runtime.json` | 可复制现有文件，或从示例重新生成后改为 GPU 配置。 |
| `backend/.env` | 仅在希望沿用旧机数据库与密钥配置时复制；不应提交 Git。 |

如需保留历史业务数据，还应迁移 MySQL 数据库备份；如仅需干净部署，则由系统首次启动时自动创建表和默认账户。

## 3. 推荐部署目录

```text
E:/Deploy/scenedemo/
├─ frontend/
│  └─ dist/                         # npm run build 的产物，由 Nginx 托管
├─ backend/
│  ├─ uploads/                      # 上传图像，建议定期备份
│  ├─ checkpoints/                  # 后续训练或注册的额外模型
│  ├─ instance/algorithm_runtime.json
│  └─ resources/                    # 场景图、危险推理、BERT 资源
├─ weight/
│  ├─ stw/best.pt
│  └─ yolo/best.pt
└─ deploy/nginx/nginx.windows.conf.example
```

## 4. 部署步骤（Windows GPU 机器）

### 4.1 拉取代码并创建 Python 环境

```powershell
git clone https://github.com/Wynxa/scenedemo.git E:/Deploy/scenedemo
cd E:/Deploy/scenedemo
conda create -n scenedemo python=3.11 -y
conda activate scenedemo
```

先根据新机器 `nvidia-smi` 显示的驱动版本，在 PyTorch 官方安装页面选择与之兼容的 Windows、Pip、CUDA 版本并安装 `torch` 和 `torchvision`。验证命令：

```powershell
python -c "import torch; print(torch.__version__); print(torch.cuda.is_available()); print(torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'CUDA unavailable')"
```

输出必须显示 `True` 和实际显卡名称。随后安装项目其余依赖：

```powershell
python -m pip install -r backend/requirements.txt
```

若 `requirements.txt` 再次覆盖了已安装的 CUDA 版 PyTorch，则重新按官方选择器安装对应的 GPU 版 `torch` 与 `torchvision`，并再次验证 CUDA 可用性。

### 4.2 放置模型与配置 GPU 运行时

将第 2 节列出的权重和资源复制到对应位置，然后执行：

```powershell
Copy-Item backend/instance/algorithm_runtime.example.json backend/instance/algorithm_runtime.json
```

编辑 `backend/instance/algorithm_runtime.json`，将以下三个字段统一修改为：

```json
"device": "cuda"
```

分别位于 `detector.runtime_config`、`scene_graph.runtime_config` 和 `hazard_reasoning.runtime_config` 中。路径中已有的 `__PROJECT_ROOT__` 与 `__BACKEND_ROOT__` 占位符无需替换。

### 4.3 配置 MySQL、Redis 与后端环境变量

创建数据库：

```sql
CREATE DATABASE scene_behavior CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
```

在 PowerShell 中设置生产配置；密码与密钥请替换为真实值：

```powershell
$env:FLASK_ENV = 'production'
$env:DATABASE_URL = 'mysql+pymysql://<用户名>:<密码>@127.0.0.1:3306/scene_behavior'
$env:REDIS_URL = 'redis://127.0.0.1:6379/0'
$env:SECRET_KEY = '<随机长密钥>'
$env:JWT_SECRET_KEY = '<另一随机长密钥>'
$env:INFERENCE_WORKERS = '1'
$env:INFERENCE_QUEUE_SIZE = '8'
```

生产使用时应把这些变量写入 Windows 服务、计划任务或受保护的部署脚本，不要写入 Git。

### 4.4 构建前端并启动后端

```powershell
cd E:/Deploy/scenedemo/frontend
npm ci
npm run build

cd ../backend
python run.py
```

启动后先访问 `http://127.0.0.1:5000/api/health`，预期得到 `{"status":"ok"}`。首次启动会初始化数据表和默认账户。

### 4.5 配置并启动 Nginx

1. 复制 `deploy/nginx/nginx.windows.conf.example` 到 Nginx 安装目录的 `conf/nginx.conf`。
2. 将其中 `root E:/Deploy/scenedemo/frontend/dist;` 改为实际路径。
3. 在 Nginx 安装目录执行：

```powershell
.\nginx.exe -t
.\nginx.exe
```

之后通过 `http://<服务器IP>/` 访问系统。对配置进行修改后执行：

```powershell
.\nginx.exe -s reload
```

## 5. 启动顺序与验收

```text
MySQL → Redis → Flask 后端（GPU）→ Nginx → 浏览器访问
```

| 验收项 | 验证方式 | 预期结果 |
|---|---|---|
| GPU 环境 | `torch.cuda.is_available()` | 返回 `True`。 |
| 后端健康检查 | `http://127.0.0.1:5000/api/health` | 返回 `status: ok`。 |
| Nginx 静态站点 | `http://127.0.0.1/` | 出现登录页。 |
| Nginx API 代理 | `http://127.0.0.1/api/health` | 返回 `status: ok`。 |
| 权重可用性 | 创建一张图像的完整推理任务 | 三个阶段均完成，且任务状态为 `completed`。 |

## 6. 当前项目的部署边界

1. Nginx 只负责静态文件与反向代理，不负责启动 Flask、Redis、MySQL 或模型。
2. `python run.py` 是当前可直接启动 Socket.IO 的方式；正式长期运行时建议将其配置为 Windows 服务或计划任务，确保重启后自动恢复。
3. 训练任务当前为占位模拟流程；GPU 部署的主要价值在于完整推理链路，而不是当前训练任务页面。
4. 生产环境中应将 Flask 仅绑定到 `127.0.0.1:5000`，由 Nginx 对外开放 80/443 端口，并在防火墙中限制数据库和 Redis 的外部访问。


部署完成后执行仓库根目录的 `python tools/verify_deployment.py --hash`。规则抽取还需要 `backend/algorithms/rule_extraction_service/artifacts/` 下的 best.pt、bert_config/pytorch_model.bin、tokenizer 和 lexicon_cache；仅迁移视觉权重不能运行规则抽取。完整接口验收命令见 README 的“新 R3 部署验收”。
