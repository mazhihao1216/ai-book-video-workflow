# 演示与复现指南

## 当前状态

仓库尚未附经核验可公开的真实成片。本页为操作指南，不是完整流程已成功运行的证明。[内容模板](../examples/content_package.template.json)仅描述结构，含占位文字，不可直接作为真实书评运行。

2026-12-14 已执行现有 35 项单元测试并通过；未执行真实研究接口、VoxCPM 合成和完整视频渲染。测试使用临时数据，不验证某本书的研究结论或实际成片质量。

## 从输入到输出

先按 [README](../README.md)配置模型、字体、私有素材和接口凭据，通过预检。之后：

1. 选择实际阅读过、可获取研究资料的书，执行 start，保存返回的 run_dir。

2. 阅读保存的 research/research.json，填写并审核原创 content_package.json。

3. 调用 advance 获取旁白、分镜提示词与字幕分段。

4. 启动一次配音；提供每个分镜对应图片；填写逐行英文翻译。

5. 导入图片、保存翻译，调用 status 和 advance 汇合并渲染。

6. 检查交付校验结果，并实际观看成片，核对文字、声音、画面、字幕和授权。

以下路径须替换为实际值，后续始终使用同一任务目录：

```bash
python scripts/book_video.py start --book "实际书名" --author "实际作者"
# 按保存的研究资料填写 run_dir/content_package.json 后继续。
python scripts/book_video.py advance --run-dir "/absolute/path/to/run"
python scripts/book_video.py audio --run-dir "/absolute/path/to/run"
python scripts/book_video.py assets --run-dir "/absolute/path/to/run" \
  --input "/absolute/path/to/01.jpg" --input "/absolute/path/to/02.jpg" \
  --input "/absolute/path/to/03.jpg" --input "/absolute/path/to/04.jpg"
# 先依据 subtitle_chunks.txt 填写对应英文翻译，每行一条。
python scripts/book_video.py translations --run-dir "/absolute/path/to/run" \
  --input captions/translation_lines.txt
python scripts/book_video.py status --run-dir "/absolute/path/to/run"
python scripts/book_video.py advance --run-dir "/absolute/path/to/run"
```

配音、图片和翻译可独立准备；顺序展示命令不代表必须互相等待。完整字段约束和恢复步骤见 README。

## 补充真实公开案例

取得授权后，在 examples/demo-001/ 等独立目录加入：

| 材料 | 要求 |
| --- | --- |
| README.md | 实际书名、制作日期、代码提交、设备、依赖版本、操作与限制 |
| content_package.json | 实际审核过的原创文案、分镜和封面短句 |
| cover.png | 真实封面 |
| final.mp4 或公开播放链接 | 实际流程生成的视频；大文件可用 Release 附件或外部托管 |
| delivery_verification.redacted.json | 真实校验结果，去除个人路径及账号，不得伪造通过 |
| asset-rights.csv | 按[授权模板](../examples/asset-rights.template.csv)记录素材来源与范围 |

不必公开私人参考声音或音乐原文件；只有允许再分发时才能附带。不得上传密钥、完整私有配置、系统字体、原始研究响应或个人信息。

成片就绪后在 README 链接案例，并更新本页状态。耗时、成本和测试结果只写真实测量数据，未测量则注明未测量。
