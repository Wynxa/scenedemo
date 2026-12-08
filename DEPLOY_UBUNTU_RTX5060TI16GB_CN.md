# SceneDemo 手动部署说明：Ubuntu / RTX 5060 Ti 16GB

更新日期：2026-12-01。本说明按依赖逐项安装、配置和验证，由你手动执行，不依赖一键部署脚本。**这份手动版说明取代原压缩包内的旧部署说明；原 10.2GB 代码和权重包继续使用，无需重传。**

以下以 Ubuntu 24.04、Python 3.12、Linux x86_64、RTX 5060 Ti 16GB 为例。Ubuntu 22.04 的 Python 3.10 也在本项目的部署版本范围内；支持 Python 3.10–3.12。其他 Linux 发行版需换成对应包管理器及服务配置路径。

## 1. 需要准备的依赖

| 依赖 | 作用 | 本文配置 | 检查方式 |
| --- | --- | --- | --- |
| NVIDIA 驱动 | 让 Linux/PyTorch 使用显卡 | 选择支持 RTX 5060 Ti 的驱动 | `nvidia-smi` |
| Python、venv、pip | 后端和算法运行环境 | Python 3.10–3.12，项目独立 `.venv` | `python --version`、`which python` |
| PyTorch、torchvision | 检测、场景图和危险推理 | 2.10.0 / 0.25.0，cu128 | GPU 算子自检 |
| Python 应用依赖 | Flask、数据库连接、算法、文档和报告 | `backend/requirements.txt` 与约束文件 | `python -m pip check` |
| MySQL Server | 用户、任务、模型注册、规则来源等业务数据 | 本机 `127.0.0.1:3306`，数据库 `scene_behavior` | 应用账号执行 SQL |
| Redis Server | Celery 的 broker/result backend | 本机 `127.0.0.1:6379`，DB 0 | `redis-cli ping` 返回 `PONG` |
| Gunicorn、simple-websocket | Flask 生产服务及 Socket.IO | 后端 1 worker，8 个线程，端口 5000 | `/api/health` |
| 独立 NER 服务 | 本地规则实体提取 | 1 worker，2 个线程，CPU，端口 5100 | `/health` 中 `model_loaded: true` |
| Nginx | 前端静态文件、API/上传/Socket.IO 代理 | 对外端口 8080 | `nginx -t`、浏览器访问 |
| libGL、GLib | OpenCV 运行时共享库 | `libgl1`、`libglib2.0-0` | 无共享库缺失错误 |
| 外部大模型 API（按功能需要） | 大模型条款整理、扫描页/图片 OCR | 页面配置 API URL、模型及 Key | 页面连接测试、扫描文件实测 |

项目已包含前端 `dist`，直接部署不需要 Node.js；所有本地模型、tokenizer、词典和 GloVe 已在大包内。Python 包名 `redis`、`PyMySQL` 是客户端库，**安装这些 Python 包不会安装 Redis Server 或 MySQL Server**。

建议内存至少 32GB、磁盘空余至少 60GB。首次安装系统及 Python 依赖需要联网。本机已完成 Windows CPU 模型及业务链路验收；目标 Linux/5060 Ti 的驱动、CUDA 和 MySQL 连接需按本文验证。

## 2. 解压项目，确定路径

将压缩包和同名 `.sha256` 放在同一目录，先校验再解压。首次部署示例：

```bash
sha256sum -c scenedemo_linux_5060ti_20261201.tar.gz.sha256
mkdir -p ~/apps
tar -xzf scenedemo_linux_5060ti_20261201.tar.gz -C ~/apps
cd ~/apps/scenedemo
sha256sum -c MANIFEST.sha256
```

如果已经解压完成，直接进入现有项目目录，不必重复覆盖。本文默认路径是 `~/apps/scenedemo`。后续命令使用：

```bash
export SCENE_ROOT="$HOME/apps/scenedemo"
cd "$SCENE_ROOT"
```

新开终端时重新设置 `SCENE_ROOT`，或把命令中的路径改成实际位置。用普通用户运行应用；安装系统包、编辑 `/etc` 和管理系统服务的命令才使用 `sudo`。

## 3. 安装系统软件和显卡驱动

### 3.1 系统软件

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip \
    mysql-server mysql-client redis-server redis-tools nginx \
    libgl1 libglib2.0-0 curl ca-certificates openssl

python3 --version
mysql --version
redis-server --version
nginx -v
```

这里是 Ubuntu 系统仓库的安装方式，无需另外添加 Redis/MySQL 第三方仓库。本项目没有要求安装 RabbitMQ、Elasticsearch 或 MongoDB。

### 3.2 NVIDIA 驱动

先检查：

```bash
nvidia-smi
```

如果正常显示 RTX 5060 Ti，可继续。否则先通过 Ubuntu“附加驱动”或 Ubuntu 官方驱动安装方式选择支持本显卡的驱动，按提示完成 Secure Boot/MOK 等实际需要的操作并重启，再检查 `nvidia-smi`。不要直接复制旧机器的 Python 环境。[Ubuntu 驱动说明](https://ubuntu.com/server/docs/how-to/graphics/install-nvidia-drivers/)。

RTX 5060 Ti 的计算能力为 12.0；本文使用支持 Blackwell 的 cu128 PyTorch 构建。系统驱动和 Python 中的 CUDA 运行库是两部分；本项目使用预构建 PyTorch/torchvision，不需要另行编译自定义 CUDA 扩展。[NVIDIA GPU 列表](https://developer.nvidia.com/cuda/gpus)、[PyTorch Blackwell 支持说明](https://pytorch.org/blog/pytorch-2-7/)。

## 4. 手动配置 MySQL

### 4.1 启动服务

```bash
sudo systemctl enable --now mysql
systemctl is-active mysql
sudo mysql -u root
```

`is-active` 应输出 `active`。Ubuntu 新装 MySQL 默认通常通过本机 socket 验证管理账号，所以使用 `sudo mysql -u root` 进入；这不意味着应用可以用空密码通过 TCP 登录 root。[Ubuntu MySQL 安装与账号说明](https://ubuntu.com/server/docs/how-to/databases/install-mysql/)。

### 4.2 创建业务库和专用账号

在 MySQL 提示符中逐条执行。把两处 `REPLACE_WITH_YOUR_DB_PASSWORD` 替换为你自己的同一个密码，后面 `.env` 中也使用这个密码。

```sql
CREATE DATABASE IF NOT EXISTS scene_behavior
  CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;

CREATE USER 'scenedemo'@'localhost'
  IDENTIFIED BY 'REPLACE_WITH_YOUR_DB_PASSWORD';
CREATE USER 'scenedemo'@'127.0.0.1'
  IDENTIFIED BY 'REPLACE_WITH_YOUR_DB_PASSWORD';

GRANT ALL PRIVILEGES ON scene_behavior.* TO 'scenedemo'@'localhost';
GRANT ALL PRIVILEGES ON scene_behavior.* TO 'scenedemo'@'127.0.0.1';

SHOW GRANTS FOR 'scenedemo'@'localhost';
EXIT;
```

账号仅授权 `scene_behavior` 库，应用不使用 root。两个 host 账号用于兼容本地连接的主机匹配方式。`CREATE USER` 和 `GRANT` 会立即生效，无需再执行 `FLUSH PRIVILEGES`。已有同名账号时复用其现有密码和授权，不要为重跑说明而删除业务数据库。[MySQL 账号与授权说明](https://dev.mysql.com/doc/refman/8.0/en/creating-accounts.html)。

建议选用足够长的密码。若密码包含 `@`、`:`、`/`、`#`、`%` 等字符，在数据库 URL 中必须进行 URL 编码；SQL 和命令行登录仍使用原密码。可在本机用下面的命令交互生成编码，密码不会写入命令行参数：

```bash
python3 -c 'import getpass; from urllib.parse import quote; print(quote(getpass.getpass("MySQL password: "), safe=""))'
```

### 4.3 验证应用账号与监听地址

```bash
mysql -h 127.0.0.1 -P 3306 -u scenedemo -p scene_behavior \
    -e "SELECT DATABASE(), CURRENT_USER(), VERSION();"
sudo ss -ltnp | grep ':3306'
```

命令会提示输入原始密码；应返回数据库名和账号。数据库同机部署时保留本机监听，通常可在 `/etc/mysql/mysql.conf.d/mysqld.cnf` 的 `[mysqld]` 下检查 `bind-address = 127.0.0.1`。如果修改配置，执行 `sudo systemctl restart mysql` 后重测。本机应用无需向外开放 3306。

## 5. 手动配置 Redis

```bash
sudo systemctl enable --now redis-server
systemctl is-active redis-server
redis-cli -h 127.0.0.1 -p 6379 ping
```

应分别返回 `active` 和 `PONG`。Ubuntu apt 安装的服务名通常是 `redis-server`，主配置为 `/etc/redis/redis.conf`。本机无密码方案检查这些配置：

```text
bind 127.0.0.1 ::1
protected-mode yes
port 6379
```

保留发行版默认的本机绑定形式也可以，例如可选 IPv6 地址前可能带 `-`。如 IPv6 不可用，可仅绑定 `127.0.0.1`。修改后手动执行：

```bash
sudo systemctl restart redis-server
redis-cli -h 127.0.0.1 -p 6379 ping
```

本文 `.env` 使用 `REDIS_URL=redis://127.0.0.1:6379/0`。如果你已有启用密码或 ACL 的 Redis，客户端验证及 URL 也必须使用对应凭据，密码中的特殊字符同样需要 URL 编码。Redis 只供本机服务使用，无需开放 6379。[Redis 服务管理及 PING 检查](https://redis.io/docs/latest/operate/oss_and_stack/install/archive/install-redis/install-redis-on-linux/)。

## 6. 手动安装 Python 与 CUDA 依赖

```bash
export SCENE_ROOT="$HOME/apps/scenedemo"
cd "$SCENE_ROOT"
python3 -m venv .venv
source .venv/bin/activate
python --version
which python

python -m pip install --upgrade pip wheel setuptools
python -m pip install torch==2.10.0 torchvision==0.25.0 \
    --index-url https://download.pytorch.org/whl/cu128
python -m pip install -c deploy/linux/constraints.txt \
    -r backend/requirements.txt gunicorn simple-websocket
python -m pip check
```

如果 `.venv` 已存在，直接激活并检查 Python 版本；无需删除已有环境。`which python` 应指向项目 `.venv/bin/python`。`pip check` 应返回 `No broken requirements found`。

固定组合来自 [PyTorch 官方版本安装表](https://pytorch.org/get-started/previous-versions/)。不要把 CUDA 安装命令替换成 CPU 版，也不要单独升级 torch 或 torchvision。项目约束文件还固定 Transformers、Ultralytics 等关键版本；其余 Flask、SQLAlchemy、PyMySQL、cryptography、Celery、Redis 客户端、OpenCV、文档读取和报告库由 requirements 安装。

执行 GPU 诊断工具，它只检查算子，不安装依赖或替你部署：

```bash
python deploy/linux/preflight.py
```

期望看到 RTX 5060 Ti、`capability: [12, 0]`、`gpu_validated: true`、NMS/ROIAlign/矩阵乘法检查和 `ok: true`。只看 `torch.cuda.is_available()` 还不能排除 torchvision CUDA 算子不匹配。

## 7. 手动配置项目环境和初始化表

### 7.1 创建或编辑 backend/.env

```bash
cd "$SCENE_ROOT"
mkdir -p backend/instance backend/uploads backend/checkpoints backend/engine backend/logs backend/tmp var
# 分别执行两次，生成 SECRET_KEY 和 JWT_SECRET_KEY
openssl rand -hex 32
openssl rand -hex 32
nano backend/.env
```

以下是完整模板。把密码和两个密钥占位符换成你的实际值；如已有 `.env`，先备份并保留原有密钥，只调整需要修改的项。

```dotenv
FLASK_ENV=production
DATABASE_URL=mysql+pymysql://scenedemo:REPLACE_WITH_URL_ENCODED_DB_PASSWORD@127.0.0.1:3306/scene_behavior?charset=utf8mb4
SECRET_KEY=REPLACE_WITH_FIRST_RANDOM_HEX
JWT_SECRET_KEY=REPLACE_WITH_SECOND_RANDOM_HEX
REDIS_URL=redis://127.0.0.1:6379/0

AUTO_INIT_DB=true
AUTO_SYNC_DB_COLUMNS=true
AUTO_SEED_DB=true
INFERENCE_WORKERS=1
INFERENCE_QUEUE_SIZE=8

RULE_EXTRACTION_URL=http://127.0.0.1:5100
RULE_EXTRACTION_HOST=127.0.0.1
RULE_EXTRACTION_PORT=5100
RULE_EXTRACTION_DEVICE=cpu

HF_HUB_OFFLINE=1
TRANSFORMERS_OFFLINE=1
OMP_NUM_THREADS=4
MKL_NUM_THREADS=4
```

```bash
chmod 600 backend/.env
nano backend/instance/algorithm_runtime.json
```

确认 `detector`、`scene_graph`、`hazard_reasoning` 三个部分的 `runtime_config.device` 都是 `cuda`；包内默认已经如此。规则提取通过 `.env` 的 `RULE_EXTRACTION_DEVICE=cpu` 控制，建议 16GB 显卡先保持该设置。路径中的 `__BACKEND_ROOT__`、`__PROJECT_ROOT__` 保留原样，代码会按解压位置解析。

后端会自动读取 `backend/.env`，已有 shell 环境变量优先。若你之前导出了 `DATABASE_URL` 或 `ALGORITHM_RUNTIME_CONFIG`，应核对它们是否覆盖了新配置。不要把 dotenv 文件直接当作 shell 脚本 `source`；数据库 URL 等值可能含 shell 特殊字符。

如果之前用旧说明生成了 SQLite `.env`，本节是显式切换到 MySQL。**切换连接地址不会迁移 SQLite 里的历史数据**；需要历史记录时先保留旧库，另外做数据迁移。迁移旧 MySQL 库时还需保留原 `SECRET_KEY`，否则其加密 API Key 无法解密。

### 7.2 初始化并验证业务表

```bash
cd "$SCENE_ROOT/backend"
"$SCENE_ROOT/.venv/bin/python" -c "from app import create_app; app = create_app('production'); print('Database bootstrap OK')"

mysql -h 127.0.0.1 -u scenedemo -p scene_behavior -e "SHOW TABLES;"
```

`create_app` 根据上述 AUTO 配置创建表并初始化默认账户、模型和规则，不需要手写整套建表 SQL。初始化报错时先解决数据库连接/授权，避免继续启动一个数据库不可用的后端。旧业务库先备份，再决定是否启用自动补列。

## 8. 先在两个终端手动启动应用

### 8.1 终端一：主后端，端口 5000

```bash
export SCENE_ROOT="$HOME/apps/scenedemo"
cd "$SCENE_ROOT/backend"
"$SCENE_ROOT/.venv/bin/python" -m gunicorn \
    --workers 1 --worker-class gthread --threads 8 \
    --bind 127.0.0.1:5000 --timeout 900 --graceful-timeout 30 \
    --access-logfile - --error-logfile - wsgi:app
```

主后端保持 **1 个 worker**：模型缓存、图像推理队列和部分任务状态在进程内。Socket.IO 已配置线程模式，配合 simple-websocket 使用。[Flask-SocketIO 官方部署方式](https://flask-socketio.readthedocs.io/en/latest/deployment.html)。

### 8.2 终端二：规则实体提取服务，端口 5100

```bash
export SCENE_ROOT="$HOME/apps/scenedemo"
cd "$SCENE_ROOT/backend/algorithms/rule_extraction_service"
export RULE_EXTRACTION_DEVICE=cpu
export HF_HUB_OFFLINE=1
export TRANSFORMERS_OFFLINE=1
export OMP_NUM_THREADS=4
export MKL_NUM_THREADS=4

"$SCENE_ROOT/.venv/bin/python" -m gunicorn \
    --workers 1 --worker-class gthread --threads 2 \
    --bind 127.0.0.1:5100 --timeout 900 --graceful-timeout 30 \
    --config "$SCENE_ROOT/deploy/linux/ner_gunicorn.py" \
    --access-logfile - --error-logfile - app.api:app
```

`ner_gunicorn.py` 是 Gunicorn 的模型预加载配置，不负责安装软件或修改系统。单独启动 NER 不会自动读取后端 `.env`，所以这里显式设置了它使用的设备及离线参数。

### 8.3 终端三：检查两个服务

```bash
curl http://127.0.0.1:5000/api/health
curl http://127.0.0.1:5100/health
```

后端应返回 `status: ok`；NER 冷启动可以短暂返回 `loading`，最终应为 `model_loaded: true`。等待 NER 就绪后，可真实测试：

```bash
curl -X POST http://127.0.0.1:5100/v1/rule-extraction/predict \
    -H 'Content-Type: application/json' \
    -d '{"text":"进入施工现场的作业人员必须佩戴安全帽。"}'
```

这些前台终端在运行期间需要保持打开，停止时按 Ctrl+C。先用这种方式看清日志，再配置第 10 节的后台服务。不要同时启动旧的 manage.py 服务、前台 Gunicorn 和 systemd 三套进程。

## 9. 手动配置 Nginx

### 9.1 放置前端静态文件

系统 Nginx worker 通常以 `www-data` 运行，可能无法进入权限为 700 的用户家目录。把已经构建好的前端复制到 `/var/www/scenedemo`，上传文件仍由后端代理提供：

```bash
export SCENE_ROOT="$HOME/apps/scenedemo"
sudo mkdir -p /var/www/scenedemo
sudo cp -R "$SCENE_ROOT/frontend/dist/." /var/www/scenedemo/
sudo find /var/www/scenedemo -type d -exec chmod 755 {} +
sudo find /var/www/scenedemo -type f -exec chmod 644 {} +
sudo nano /etc/nginx/sites-available/scenedemo
```

### 9.2 填写站点配置

将下面内容保存为 `/etc/nginx/sites-available/scenedemo`。`map` 位于站点文件的 server 外；Ubuntu 默认在 http 块中加载 sites-enabled，因此这里有效。

```nginx
map $http_upgrade $scenedemo_connection_upgrade {
    default upgrade;
    '' close;
}

server {
    listen 8080;
    server_name _;
    charset utf-8;
    client_max_body_size 200m;

    root /var/www/scenedemo;
    index index.html;

    location / {
        try_files $uri $uri/ /index.html;
    }

    location /api/ {
        proxy_pass http://127.0.0.1:5000;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_connect_timeout 30s;
        proxy_read_timeout 900s;
        proxy_send_timeout 900s;
    }

    location /uploads/ {
        proxy_pass http://127.0.0.1:5000;
        proxy_set_header Host $host;
        proxy_read_timeout 900s;
    }

    location /socket.io/ {
        proxy_pass http://127.0.0.1:5000;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection $scenedemo_connection_upgrade;
        proxy_buffering off;
        proxy_read_timeout 900s;
    }

    location /ws/ {
        proxy_pass http://127.0.0.1:5000;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection $scenedemo_connection_upgrade;
        proxy_read_timeout 900s;
    }
}
```

注意 `proxy_pass` 后没有增加额外的 URI 路径，保留原请求的 `/api/...`、`/uploads/...`。此站点使用 8080，不必删除系统已有的默认 80 端口站点。[Ubuntu Nginx 安装说明](https://ubuntu.com/server/docs/how-to/web-services/install-nginx/)。

### 9.3 启用、检查和访问

```bash
sudo ln -s /etc/nginx/sites-available/scenedemo /etc/nginx/sites-enabled/scenedemo
sudo nginx -t
sudo systemctl enable --now nginx
sudo systemctl reload nginx
systemctl is-active nginx
curl -I http://127.0.0.1:8080/
curl http://127.0.0.1:8080/api/health
```

若同名软链接已存在，无需再次创建。`nginx -t` 应成功，首页应返回 HTTP 200，代理健康接口应返回 `status: ok`。浏览器访问 `http://新机器IP:8080`。如系统防火墙已启用，手动允许 TCP 8080；本机访问不需要开放外部端口：

```bash
sudo ufw status
# 仅在使用 UFW 且需要远程访问时配置
sudo ufw allow 8080/tcp
```

初始账号 `admin / admin123`，首次登录后修改密码。前端修改后需要重新构建，再同步 dist 内容到 `/var/www/scenedemo`；目前直接使用包内构建好的文件即可。

## 10. 可选：手动配置 systemd 后台服务

前台检查通过后，可创建以下两个 unit。把所有 `YOUR_USER` 和路径换成实际值，路径必须是绝对路径。配置前先 Ctrl+C 停止第 8 节启动的前台进程，避免端口冲突。

`sudo nano /etc/systemd/system/scenedemo-backend.service`：

```ini
[Unit]
Description=SceneDemo backend
After=network.target mysql.service redis-server.service
Requires=mysql.service redis-server.service

[Service]
Type=simple
User=YOUR_USER
WorkingDirectory=/home/YOUR_USER/apps/scenedemo/backend
EnvironmentFile=/home/YOUR_USER/apps/scenedemo/backend/.env
Environment=PYTHONUNBUFFERED=1
ExecStart=/home/YOUR_USER/apps/scenedemo/.venv/bin/python -m gunicorn --workers 1 --worker-class gthread --threads 8 --bind 127.0.0.1:5000 --timeout 900 --graceful-timeout 30 --access-logfile - --error-logfile - wsgi:app
Restart=on-failure
RestartSec=5
TimeoutStopSec=40

[Install]
WantedBy=multi-user.target
```

`sudo nano /etc/systemd/system/scenedemo-ner.service`：

```ini
[Unit]
Description=SceneDemo rule extraction
After=network.target

[Service]
Type=simple
User=YOUR_USER
WorkingDirectory=/home/YOUR_USER/apps/scenedemo/backend/algorithms/rule_extraction_service
EnvironmentFile=/home/YOUR_USER/apps/scenedemo/backend/.env
Environment=PYTHONUNBUFFERED=1
ExecStart=/home/YOUR_USER/apps/scenedemo/.venv/bin/python -m gunicorn --workers 1 --worker-class gthread --threads 2 --bind 127.0.0.1:5100 --timeout 900 --graceful-timeout 30 --config /home/YOUR_USER/apps/scenedemo/deploy/linux/ner_gunicorn.py --access-logfile - --error-logfile - app.api:app
Restart=on-failure
RestartSec=5
TimeoutStopSec=40

[Install]
WantedBy=multi-user.target
```

保存后逐项执行：

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now scenedemo-ner
sudo systemctl enable --now scenedemo-backend
systemctl status scenedemo-backend scenedemo-ner --no-pager
sudo journalctl -u scenedemo-backend -n 100 --no-pager
sudo journalctl -u scenedemo-ner -n 100 --no-pager
```

以后修改 `.env`，执行对应服务的 `sudo systemctl restart scenedemo-backend scenedemo-ner`。普通 `.env` 内容变化无需 daemon-reload；修改 unit 文件后才需要。Nginx 配置修改后先 `sudo nginx -t`，通过后 reload。

## 11. 完整链路与外部 API 验收

依次确认：MySQL 应用账号登录成功 → Redis 返回 PONG → GPU 算子自检通过 → 后端健康 → NER 加载完成 → Nginx 首页和代理健康正常。

本地模型检查命令如下；请在应用没有同时执行推理任务时运行，避免两套模型占用资源：

```bash
export SCENE_ROOT="$HOME/apps/scenedemo"
cd "$SCENE_ROOT"
source .venv/bin/activate
python tools/verify_deployment.py --hash --image samples/example.jpg --output var/model_smoke.json
```

进一步业务回归建议先停止应用后端/NER（使用 systemd 时执行下面的 stop），运行完成后再启动。这些测试工具不负责安装软件：

```bash
sudo systemctl stop scenedemo-backend scenedemo-ner
cd "$SCENE_ROOT"
source .venv/bin/activate
python tools/verify_workflows.py --image samples/example.jpg --output-dir var/acceptance
sudo systemctl start scenedemo-ner scenedemo-backend
```

`var/acceptance/results.json` 顶层 `ok` 应为 true，覆盖图像、单独阶段、零/单目标、报告、条款提取、规则编译与发布回滚、视频选帧与续跑。这个业务回归使用独立 SQLite 测试库，**不能替代本节前面的真实 MySQL 连接和页面操作验收**。

实际页面再检查：登录 → 上传图片 → 完整推理 → 查看关系和风险 → 导出报告；视频上传 → 抽帧 → 选择部分帧 → 推理 → 剩余帧续跑；条款上传 → NER → 编译 → 发布/回滚。首次模型加载可能较慢。

大模型条款整理和扫描页/图片 OCR 还依赖外部 API。到页面的大模型配置中填写可达的 API URL、文本/视觉模型及 Key，再测试连接和扫描文件。新库没有原机器的 API 配置，压缩包也不含密钥；本地 NER、场景图和危险推理权重已包含。文本 PDF/DOCX 本地读取使用项目 Python 依赖，不需要额外安装一套本地 OCR 模型。

## 12. 包内权重与维护要点

| 链路 | 当前文件 | 说明 |
| --- | --- | --- |
| PPE 检测 | `weight/stw/best.pt` | 已有 STW 训练权重，含自定义模型代码 |
| 施工对象检测 | `weight/yolo/best.pt` | 已有检测权重 |
| 场景图 | `backend/resources/scene_graph/r3_shared_4k/model_final.pth` | R3 全方法，4000 iteration；BG gate、冲突重入、几何分支齐全，不是消融权重，也不是 30000 iteration 训练结果 |
| 危险推理 | `backend/resources/hazard_reasoning/best_model.pt` | 本机已有完整 exp2 双塔权重，尚不是新划分 dual 权重 |
| 规则提取 | `backend/algorithms/rule_extraction_service/artifacts/best.pt` | CandidatePath 完整权重，配套 BERT、tokenizer、词典、trie 齐全 |
| 语言资源 | 场景图 GloVe、危险推理 BERT 配置与 tokenizer | 已包含；危险推理 BERT 参数由双塔 checkpoint 提供 |

危险推理新划分权重记录在 `yuning-System-Product-Name:/home/yuning/aic/table8_shared_v1/runs/shared_v1/dual/best_model.pt`，本机尚未取得。现有“训练任务”功能仍是原项目的模拟流程。

历史权重也保留在大包内。tar 对内容相同的大文件使用硬链接去重；更换某个权重时，先复制新文件到同目录临时文件，再用 `mv` 替换目标，避免原地覆写同时修改其他历史副本。更换权重后重新核对其结构、配置及验收结果。

常见问题：

| 现象 | 优先检查 |
| --- | --- |
| MySQL `Access denied` | `.env` 账号/密码/URL 编码、两个本机 host 的授权、是否还被 shell 环境变量覆盖 |
| MySQL 连接被拒绝 | `systemctl status mysql`、3306 监听、是否填成其他机器 IP |
| Redis 连接被拒绝或 `NOAUTH` | 服务、端口、是否启用密码/ACL，以及 `REDIS_URL` |
| Nginx 403 | `/var/www/scenedemo/index.html` 和目录/文件读取权限 |
| Nginx 502 | 先直接访问 5000 健康接口，检查后台日志；不要靠增加 worker 数解决 |
| Nginx `address already in use` | `sudo ss -ltnp` 检查旧进程是否占用了 8080；只保留一套入口 |
| GPU `no kernel image` / torchvision NMS 不存在 | 当前 `.venv` 中 torch/torchvision 是否为成对 cu128 构建，重跑 GPU 自检 |
| NER 长时间 loading/error | 查看 NER 日志和 `/health`，核对 artifacts 文件是否完整 |
| 扫描 OCR 失败 | 外部 API 可达性、视觉模型能力、Key、额度；Redis 和 MySQL 不提供 OCR 能力 |
| 大文件上传失败 | 后端现有请求上限 100MB；Nginx 的 200MB 设置不会提高后端上限 |

需保存的运行数据包括 MySQL 业务库、`backend/.env`、`backend/uploads` 和 `backend/resources/hazard_reasoning/rules`。重启前等待正在运行的推理任务完成。本文仅更新手动配置说明，原部署包、原 SHA256、已有代码和权重不变。
