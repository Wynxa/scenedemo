# SceneDemo部署补充：yuning的Conda环境

本补充优先替代原部署文档中的Python环境及服务启动路径。环境已由Conda管理，固定解释器为 `/home/yuning/miniconda3/envs/scenedemo/bin/python`。系统驱动为580.178.04；沿用项目指定的torch 2.10.0、torchvision 0.25.0、cu128。不需要新建 `.venv`。本文只给出手动操作，不执行一键安装或部署。

## 1 核实两个独立路径

Python环境路径和项目路径是两件事。先设置解释器：

```bash
export PYTHON=/home/yuning/miniconda3/envs/scenedemo/bin/python
export PATH=/home/yuning/miniconda3/envs/scenedemo/bin:$PATH
"$PYTHON" --version
"$PYTHON" -c 'import sys; print(sys.executable); assert (3,10) <= sys.version_info[:2] <= (3,12)'
```

项目根目录必须直接包含 `backend`、`deploy`、`frontend` 和 `weight`。根据你之前终端的位置，先检查：

```bash
ls /home/yuning/scenedemo_linux_5060ti_20261201
```

若这一层直接包含backend，使用：

```bash
export SCENE_ROOT=/home/yuning/scenedemo_linux_5060ti_20261201
```

若这一层只有解压出来的scenedemo文件夹，使用：

```bash
export SCENE_ROOT=/home/yuning/scenedemo_linux_5060ti_20261201/scenedemo
```

只选正确的一条，再确认：

```bash
test -f "$SCENE_ROOT/backend/requirements.txt" && echo '项目路径正确'
test -f "$SCENE_ROOT/deploy/linux/constraints.txt" && echo '部署约束存在'
cd "$SCENE_ROOT"
```

新终端需要重新设置PYTHON、PATH和SCENE_ROOT；也可以每次写完整解释器路径。激活Conda环境的终端中可用python，但生产服务建议始终写绝对路径。

## 2 原部署文档需要改哪些位置

| 位置 | 改法 |
| --- | --- |
| 第6节创建/激活 `.venv` | 跳过这两步，使用上面的Conda解释器 |
| 所有pip安装、Python诊断和测试 | 使用 `"$PYTHON" -m pip ...`、`"$PYTHON" 文件.py ...` |
| 第7节数据库初始化 | 把 `$SCENE_ROOT/.venv/bin/python` 改成Conda解释器 |
| 第8节后端和NER前台启动 | 两个Gunicorn命令均使用同一个Conda解释器 |
| 第10节两个systemd的ExecStart | 使用 `/home/yuning/miniconda3/envs/scenedemo/bin/python -m gunicorn ...` |
| 两个systemd的User | 填 `yuning` |
| 两个systemd的WorkingDirectory、EnvironmentFile及NER的config | 填真实项目根目录对应的绝对路径 |
| Nginx、MySQL和Redis | 不因Conda改变；依然按原文档分别手动安装、配置和验证 |

原包中的install.sh会创建 `.venv`，本次不用它；也不需要运行旧的一键管理入口。环境切换不要求修改业务Python代码或权重文件。

## 3 在Conda环境中手动安装依赖

在已确认的项目根目录执行；已经成功安装相同版本时，无需反复安装。

```bash
cd "$SCENE_ROOT"
"$PYTHON" -m pip install --upgrade pip wheel setuptools
"$PYTHON" -m pip install torch==2.10.0 torchvision==0.25.0 \
  --index-url https://download.pytorch.org/whl/cu128
"$PYTHON" -m pip install -c deploy/linux/constraints.txt \
  -r backend/requirements.txt gunicorn simple-websocket
"$PYTHON" -m pip check
"$PYTHON" deploy/linux/preflight.py
```

GPU自检应为gpu_validated=true、ok=true，并实际通过matmul、NMS和ROIAlign。torch.version.cuda显示12.8是预期值，不要求与nvidia-smi的13.0一致。系统Python中安装的包不会自动进入这个Conda环境。

测试工具的依赖也装进同一个环境。把工具按测试入口文档复制到项目后执行：

```bash
"$PYTHON" -m pip install -c "$SCENE_ROOT/deploy/linux/constraints.txt" \
  -r "$SCENE_ROOT/tools/system_test_suite/requirements-tests.txt"
"$PYTHON" -m pip check
```

## 4 项目配置与数据库初始化

仍需手动编辑backend/.env：DATABASE_URL、REDIS_URL、SECRET_KEY、JWT_SECRET_KEY和RULE_EXTRACTION_URL沿用原部署文档。测试应使用独立测试库及账号，并预先创建和授权。Conda不安装MySQL/Redis/Nginx服务器，也不改变这些连接地址。

检查backend/instance/algorithm_runtime.json：detector、scene_graph、hazard_reasoning的runtime_config.device均应为cuda。NER建议保持RULE_EXTRACTION_DEVICE=cpu。保留所有 `__PROJECT_ROOT__` 和 `__BACKEND_ROOT__` 路径占位符，它们由程序解析，不要改成Python环境目录。

配置并核实数据库后初始化：

```bash
cd "$SCENE_ROOT/backend"
"$PYTHON" -c "from app import create_app; app = create_app('production'); print('Database bootstrap OK')"
```

## 5 两个终端前台启动

先确认没有旧服务占用5000和5100端口，再手动启动。终端一：

```bash
cd "$SCENE_ROOT/backend"
"$PYTHON" -m gunicorn --workers 1 --worker-class gthread --threads 8 \
  --bind 127.0.0.1:5000 --timeout 900 --graceful-timeout 30 \
  --access-logfile - --error-logfile - wsgi:app
```

终端二重新设置同样的PYTHON、PATH、SCENE_ROOT，再执行：

```bash
cd "$SCENE_ROOT/backend/algorithms/rule_extraction_service"
export RULE_EXTRACTION_DEVICE=cpu
export HF_HUB_OFFLINE=1
export TRANSFORMERS_OFFLINE=1
export OMP_NUM_THREADS=4
export MKL_NUM_THREADS=4
"$PYTHON" -m gunicorn --workers 1 --worker-class gthread --threads 2 \
  --bind 127.0.0.1:5100 --timeout 900 --graceful-timeout 30 \
  --config "$SCENE_ROOT/deploy/linux/ner_gunicorn.py" \
  --access-logfile - --error-logfile - app.api:app
```

第三个终端检查：

```bash
curl http://127.0.0.1:5000/api/health
curl http://127.0.0.1:5100/health
```

主后端应status=ok，NER最终应model_loaded=true。Nginx前端静态文件仍建议放 `/var/www/scenedemo`；代理仍指向127.0.0.1:5000。它不需要知道Conda解释器路径。

## 6 systemd对应修改

下面为原unit的字段替换示例，保留原有[Unit]、Restart、[Install]等设置。**将下面所有 `__SCENE_ROOT__` 手动替换成第1节确认的真实绝对路径。systemd的WorkingDirectory不能直接写shell变量 `$SCENE_ROOT`，ExecStart中也不要写 `$PYTHON`。**

`/etc/systemd/system/scenedemo-backend.service` 的[Service]部分：

```ini
[Service]
Type=simple
User=yuning
WorkingDirectory=__SCENE_ROOT__/backend
EnvironmentFile=__SCENE_ROOT__/backend/.env
Environment=PYTHONUNBUFFERED=1
Environment="PATH=/home/yuning/miniconda3/envs/scenedemo/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
ExecStart=/home/yuning/miniconda3/envs/scenedemo/bin/python -m gunicorn --workers 1 --worker-class gthread --threads 8 --bind 127.0.0.1:5000 --timeout 900 --graceful-timeout 30 --access-logfile - --error-logfile - wsgi:app
Restart=on-failure
RestartSec=5
TimeoutStopSec=40
```

`/etc/systemd/system/scenedemo-ner.service` 的[Service]部分：

```ini
[Service]
Type=simple
User=yuning
WorkingDirectory=__SCENE_ROOT__/backend/algorithms/rule_extraction_service
EnvironmentFile=__SCENE_ROOT__/backend/.env
Environment=PYTHONUNBUFFERED=1
Environment="PATH=/home/yuning/miniconda3/envs/scenedemo/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
ExecStart=/home/yuning/miniconda3/envs/scenedemo/bin/python -m gunicorn --workers 1 --worker-class gthread --threads 2 --bind 127.0.0.1:5100 --timeout 900 --graceful-timeout 30 --config __SCENE_ROOT__/deploy/linux/ner_gunicorn.py --access-logfile - --error-logfile - app.api:app
Restart=on-failure
RestartSec=5
TimeoutStopSec=40
```

按原文档配置所需离线与NER设备变量；systemd不继承你当前终端的Conda激活状态。使用绝对解释器和明确PATH即可，无需在ExecStart里执行conda activate。普通pip安装的本项目依赖不需要另设LD_LIBRARY_PATH或CUDA_HOME。

手动修改后先停止前台同端口进程，再逐条执行：

```bash
sudo systemctl daemon-reload
sudo systemctl restart scenedemo-ner scenedemo-backend
systemctl status scenedemo-backend scenedemo-ner --no-pager
sudo journalctl -u scenedemo-backend -n 100 --no-pager
sudo journalctl -u scenedemo-ner -n 100 --no-pager
```

要在GPU性能实验中确认模型实际设备并采集阶段计时，在独立测试后端的Gunicorn命令中增加 `--config __SCENE_ROOT__/tools/system_test_suite/profile_gunicorn.py`，替换真实路径后重启；NER继续使用ner_gunicorn.py。详见测试工具README，不要覆盖NER配置。

## 7 不依赖Conda终端状态的验收

```bash
/home/yuning/miniconda3/envs/scenedemo/bin/python -m pip check
/home/yuning/miniconda3/envs/scenedemo/bin/python "$SCENE_ROOT/deploy/linux/preflight.py"
curl http://127.0.0.1:8080/api/health
curl http://127.0.0.1:5100/health
systemctl show scenedemo-backend scenedemo-ner -p User -p WorkingDirectory -p ExecStart
```

核实两个ExecStart均指向给定Conda解释器，工作目录均指向同一份项目，数据库、NER和GPU检查都通过后，再按测试包入口运行。此文档是基于已知路径的配置说明，尚未远程连接新机验证实际环境。
