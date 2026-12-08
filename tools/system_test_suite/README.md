# SceneDemo 系统测试脚本

实现“论文三页测试方案”的F01–F12功能用例、522张图像的危险报警统计、并发1/2/4/8性能测试、30 min持续运行、3次冷启动和论文曲线导出。脚本通过真实HTTP接口运行，不使用 `mock-save`、标注框注入或伪造预测。

本工具不安装MySQL/Redis/Nginx、不部署服务、不清空数据库，也不会自动修复发现的产品缺陷。**测试会上传图像并创建数千个任务，请使用你已手动配置的独立测试数据库与测试实例。** 旧exp2及策略派生标签的结果只作功能/速度或诊断，不冒充新划分独立精度。

## 1 文件放置与依赖

把本目录放到 `scenedemo/tools/system_test_suite/`，此前的数据包解压为例如 `~/test_data/scenedemo_testset_522/`。两者分开，测量输出不能放进冻结数据包。

本工具目录仅含测试程序；新的Conda测试总包另外包含data测试图像和docs文档，不重复包含业务代码或权重。请先按总包的README_新机测试入口.md确认SCENE_ROOT、TEST_DATA并复制工具。使用给定Conda环境，包内文件可在本目录用 `sha256sum -c MANIFEST.sha256` 校验。

```bash
# 先按总包入口设置真实的SCENE_ROOT和TEST_DATA；不要直接使用原部署文档的示例路径
: "${SCENE_ROOT:?请先设置真实项目根目录}"
: "${TEST_DATA:?请先设置测试图像目录}"
export TEST_TOOL="$SCENE_ROOT/tools/system_test_suite/run_tests.py"
export PYTHON=/home/yuning/miniconda3/envs/scenedemo/bin/python
export PATH=/home/yuning/miniconda3/envs/scenedemo/bin:$PATH
"$PYTHON" -m pip install -c "$SCENE_ROOT/deploy/linux/constraints.txt" -r "$SCENE_ROOT/tools/system_test_suite/requirements-tests.txt"

export SCENE_TEST_USERNAME=admin
read -rsp '测试账号密码: ' SCENE_TEST_PASSWORD
export SCENE_TEST_PASSWORD
printf '\n'
```

也可设置 `SCENE_TEST_TOKEN` 复用有效Bearer令牌，密码和令牌均不写入日志或运行元数据。不要将它们拼在URL中。示例默认经过本机Nginx的 `http://127.0.0.1:8080`；直接后端端口也可明确指定。

## 2 可选的精确阶段计时

已有接口的阶段时间存在秒级精度和起止更新时机限制，不适合直接计算模型耗时。工具可在**测试后端**的Gunicorn配置中加载 `profile_gunicorn.py`，仅为真实推理增加单调时钟计时、GPU同步和实际设备记录；不改模型或标签、不新增对外端点。

手动停止原测试后端，然后在原Gunicorn命令增加 `--config`，例如：

```bash
cd "$SCENE_ROOT/backend"
python -m gunicorn --workers 1 --worker-class gthread --threads 8 \
  --bind 127.0.0.1:5000 --timeout 900 --graceful-timeout 30 \
  --config "$SCENE_ROOT/tools/system_test_suite/profile_gunicorn.py" \
  --access-logfile - --error-logfile - wsgi:app
```

使用systemd时手动修改测试实例的ExecStart并按原部署说明重新加载。不要再启动第二套占用5000端口的进程。NER仍按原方式独立运行，本配置只加到主后端。卸载测试插桩时去掉该选项并重启测试后端。

插桩会给任务结果添加 `_system_test_profile`，包含排队、各模型阶段耗时和实际设备。`server_total_s` 到最后完成提交之前，**不替代客户端完整结果可见时延**。GPU同步带来测试开销，应记录是否启用，不能混合两种模式的结果。

不加载插桩也能测HTTP完整时延；阶段耗时会留空，脚本不会从错误的旧字段推测数值。GPU正式协议标记还要求观察到服务器三个视觉模块确实使用CUDA；没有该证据的曲线会标为部分协议，不等于测量数据是假的。

## 3 先检查环境与数据

```bash
python "$TEST_TOOL" preflight --dataset "$TEST_DATA" \
  --base-url http://127.0.0.1:8080 --project "$SCENE_ROOT" \
  --output ~/test_runs/preflight --non-interactive
```

检查564项数据文件哈希、522张图像/1,963个风险参考/47个忽略工人、登录和健康接口；采集本地环境、运行配置和四个视觉checkpoint的SHA256。`--project` 必须指向实际服务该URL的工程，不能指向另一份副本。工具不会读取项目 `.env` 中的密码。

GPU部署还应先执行项目原有的 `python deploy/linux/preflight.py`，确认真实CUDA、NMS与ROIAlign算子可执行。仅有 `nvidia-smi` 不能证明PyTorch算子正常。

输出目录必须为空或不存在。只有准确性命令支持受校验的 `--resume`。`--no-weight-hash`、`--skip-dataset-hash` 是显式调试选项，会在元数据记录，不建议正式实验使用。

## 4 执行功能用例

```bash
python "$TEST_TOOL" functional --dataset "$TEST_DATA" \
  --base-url http://127.0.0.1:8080 --project "$SCENE_ROOT" \
  --output ~/test_runs/functional --non-interactive
```

一次执行F01–F12。也可用 `--cases F01 F02 F03 F07` 选择子集。`--overload-requests 16` 是F12默认突发数；该项只在测试实例运行。正式步骤和判定见 `测试用例.md`。

结果为 `passed`、`failed`、`blocked`，分别表示通过、观察到缺陷、条件不足未充分观测。模型没有检出足够对象而无法观察几何分支时，F05会blocked，不会伪造通过。F06检查结构和标签枚举，不要求六张示例必然全部预测正确。

`functional_results.json`/`summary.json` 保存判定；`evidence/` 保存坏图错误、过载对账和报告文件；`predictions/` 保存真实输出。同一图像在本次用例间复用已完成预测，减少重复模型加载，不用于性能统计。

## 5 危险报警统计

未完成人工复核时只能显式运行参考诊断：

```bash
python "$TEST_TOOL" accuracy --dataset "$TEST_DATA" \
  --base-url http://127.0.0.1:8080 --project "$SCENE_ROOT" \
  --reference-only --output ~/test_runs/accuracy_reference --non-interactive
```

正式标注使用数据包的2,010行 `annotations/worker_review_template.jsonl` 另存新文件，逐行填写审核人和 `decision`：

- `confirm`：确认已有参考标签；可不重复填写reviewed字段。不能用于原先无风险标签的47人。
- `correct`：填写 `reviewed_risk_level` 和 `reviewed_major_label`，safe与六类标签必须一致。
- `exclude`：填写 `exclude_reason`，评分时进入忽略范围。47人若暂不补标，应逐人明确排除。

工具校验全部2,010个唯一ID、原图与原框、审核人和结论，不接受未完成的空模板。此入口只修订风险标签，修框应另发冻结数据版本。

```bash
python "$TEST_TOOL" accuracy --dataset "$TEST_DATA" \
  --base-url http://127.0.0.1:8080 --project "$SCENE_ROOT" \
  --reviewed ~/test_data/worker_reviewed.jsonl \
  --output ~/test_runs/accuracy_reviewed --non-interactive
```

输出 `batch_metrics.csv`、`accuracy_table.md`、`worker_matches.jsonl`、六类混淆矩阵和每图预测。先对全部2,010个工人框进行最大匹配数优先、再最大总IoU的一对一匹配，默认阈值0.50。对未标注/排除者及其覆盖的未匹配预测按忽略规则处理；危险工人漏检仍计FN；背景和重复工人的危险报警计FP。

精确率为 $P=TP/(TP+FP)$，漏检率为 $MR=FN/(TP+FN)$；总计先汇总计数再算百分比。安全工人漏检不会被伪计为TN。报警以 `predMajorLabel != safe` 为准，不额外套报告页面独有的置信度筛选。六类准确率和宏F1仅针对有效匹配且有分类输出的人，并单独说明覆盖率，不能称为端到端准确率。

`--limit 2` 可先验证少量图像，输出明确标为非全量。原生参考标签和人工复核结果互斥，不能同时传 `--reference-only` 和 `--reviewed`。

也可用 `--image-ids train_000050` 检查指定的缺标工人场景；不能同时使用 `--limit`，不能重复图像ID或引入测试集外图像。

续测命令应复用原输出目录并加 `--resume`；工具校验数据、URL、运行配置、参考版本及权重哈希，优先读取真实预测缓存。对已经失败的图像如确需重新推理，额外使用 `--retry-failed`，原请求日志保留；不会暗中重试掩盖失败。若服务运行配置或权重已变，请新建运行目录。

## 6 并发性能

必须在**目标5060 Ti服务器本机**执行，使用回环URL和实际 `--project`；否则会采集到客户端机器的GPU信息。脚本默认不允许把CPU调试当成正式GPU实验。

```bash
python "$TEST_TOOL" performance --dataset "$TEST_DATA" \
  --base-url http://127.0.0.1:8080 --project "$SCENE_ROOT" \
  --output ~/test_runs/performance --database-fixture-id mysql_test_snapshot_v1 \
  --non-interactive
```

默认完整522张、每档3轮、并发1/2/4/8、每档30次预热，共6,264次正式提交，另有120次预热。图像先上传，正式计时不含上传。线程维持指定在途数，一个任务到达终态才补下一个。

完成时延从提交开始到完整结果可查询；默认100 ms轮询，记录观察误差和轮询次数。确认超时或网络异常是否留下服务器任务后才继续；无法对账时停止后续负载。HTTP 200携带JSON `code=429` 计拒绝，不计成功。吞吐时间窗口包括必要的排空对账，不通过忽略慢任务抬高吞吐。

每轮分别计算均值和P95；均值曲线和P95曲线的点分别为3轮对应统计量的平均值，误差棒为3轮最小至最大值，不是置信区间。失败/拒绝数同时保留。

不会自动恢复数据库快照或清任务。`round_summary.csv` 记录每轮开始的任务总数和你指定的fixture标识。若严格要求各并发条件使用相同数据库初始规模，可每档独立运行，例如 `--concurrency 1`，每档开始前手动恢复同一份**测试库**快照，然后新建运行目录；不要在生产库这样操作。

`--allow-cpu --limit 2 --rounds 1 --concurrency 1 2 --warmup 0` 仅用于脚本调试，图会带DEBUG/PARTIAL标记，不能作为论文GPU性能结果。

## 7 持续运行和资源曲线

```bash
python "$TEST_TOOL" stability --dataset "$TEST_DATA" \
  --base-url http://127.0.0.1:8080 --project "$SCENE_ROOT" \
  --output ~/test_runs/stability --duration 1800 --sample-interval 1 \
  --non-interactive
```

默认预热30次，再以并发1连续运行30 min。循环使用522张图像并记录循环编号，不把循环次数当作新增独立样本。采样原始GPU利用率、显存以及后端/NER RSS，不拿零代替缺失采样。

Gunicorn worker能按项目工作目录自动发现，也可明确传入 `--backend-pid 12345 --ner-pid 12346`。请填写实际模型worker PID，避免把无模型的master当作worker。PID不能读取、进程退出、GPU不可用都会记录；缺少NER/GPU采样时资源覆盖标记不完整。

RSS是配置PID的RSS之和，可能包含共享页面，不等于物理独占内存；进程CPU百分比在多核下可以超过100%。GPU显存日志单位MiB，绘图换成GiB。最后一个在途任务可能使实际时长超过1800 s，额外排空时间单列，原始日志保留，正文图按计划窗口显示。

## 8 冷启动

这一命令**只执行你显式提供的测试服务重启命令**，不会自行猜测或停止其他进程。冷启动指进程及模型重载，不代表清空操作系统磁盘缓存；不执行清缓存操作。

```bash
python "$TEST_TOOL" cold-start --dataset "$TEST_DATA" \
  --base-url http://127.0.0.1:8080 --project "$SCENE_ROOT" \
  --restart-command 'sudo systemctl restart scenedemo-backend' \
  --output ~/test_runs/cold_start --non-interactive
```

默认重启3次，记录从重启命令开始到健康接口恢复的时间，以及固定图像的首个完整任务耗时。数据库保留，所以提前上传的图像ID仍有效。请按实际测试unit名称填写；不支持shell管道或多命令拼接。

## 9 生成论文曲线

```bash
python "$TEST_TOOL" plot \
  --performance-run ~/test_runs/performance \
  --stability-run ~/test_runs/stability \
  --output ~/test_runs/figures
```

导出 `concurrency_curves` 和 `stability_curves` 的SVG、PDF及300 dpi PNG，尺寸按论文15 cm宽设计。并发图为平均/P95时延与吞吐量两个面板；持续运行图为GPU利用率、显存、后端/NER RSS三个面板。缺少采样时直接注明“未采集到数据”，不画虚构曲线。

可只提供一种run生成对应图。调试子集、CPU验证、未完成规定协议或服务器CUDA设备未观测到时，图保留醒目的部分协议标记。曲线数据来自真实日志，源统计另存CSV和 `chart_sources.json`。本工具不会自动把未完整、未审计结果变成正式论文结论。

## 10 中断后对账与返回码

每次POST前、拿到taskId后、结束时都会追加 `events.jsonl`。中断后先对账，再运行下一次性能实验：

```bash
python "$TEST_TOOL" reconcile --dataset "$TEST_DATA" \
  --base-url http://127.0.0.1:8080 --run ~/test_runs/performance \
  --output ~/test_runs/reconciliation --non-interactive
```

对响应丢失的POST，会按唯一任务名搜索最近最多5,000条任务；仍不能确定时标为未解决，不默认“请求未到服务器”。中断的半轮不算完整实验，不拼成正式P95；解决在途任务后，用新目录完整重跑对应档位。

退出码：0表示当前命令完成且检查未报告失败；1表示测试发现失败/blocked或未完成任务；2表示参数、配置、协议或运行异常；130表示用户中断。**退出0不等于新划分精度或完整GPU协议已通过**，还须检查summary中的范围、全量完成、人工复核及协议标记。

## 11 自检与结果位置

```bash
cd "$SCENE_ROOT/tools/system_test_suite"
python -m unittest discover -s tests -v
```

单元测试验证匹配/忽略规则、错误业务码、异步完成计时和并发上限。它们含明确的HTTP协议夹具，不代表真实模型测试通过。真实模型验证记录另见交付时的本机验证说明；5060 Ti正式性能必须由新机实测。

本次本机验证与缺陷证据见 [validation/本机验证说明.md](validation/本机验证说明.md)。F01–F12覆盖方案中的视觉主流程HTTP接口；浏览器页面操作、大模型条款整理、规则抽取和扫描OCR不在这12项自动化用例范围内，不能据此宣称这些模块也已通过。

结果仅写入指定的 `test_runs`，保留任务名及服务器ID供追踪；脚本不自动删除服务器上传文件或数据库记录。需要清理测试库时由你在备份和确认目标后手动处理。
