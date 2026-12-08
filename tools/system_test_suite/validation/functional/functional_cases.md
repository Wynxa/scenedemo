# 本机真实功能测试结果

| 编号 | 用例 | 结果 | 失败原因 |
| --- | --- | --- | --- |
| F01 | 未登录访问 | passed |  |
| F02 | 图像上传与查询 | passed |  |
| F03 | 完整推理链路 | passed |  |
| F04 | 检测输出与框坐标 | passed |  |
| F05 | R3关系与几何分支 | passed |  |
| F06 | 六类状态与安全负例 | passed |  |
| F07 | 报告一致性 | passed |  |
| F08 | 视频抽帧 | passed |  |
| F09 | 视频选帧 | passed |  |
| F10 | 视频续跑与忙状态 | passed |  |
| F11 | 错误文件输入 | failed | AssertionError: [{'file': 'functional/truncated_from_test_image.jpg', 'defect': 'invalid file upload accepted', 'width': 0}] |
| F12 | 队列过载 | failed | AssertionError: Queue rejected 8 calls but left 8 pending database tasks |
