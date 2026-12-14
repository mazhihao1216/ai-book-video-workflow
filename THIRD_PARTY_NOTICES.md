# 第三方代码、模型与素材

根目录 MIT 许可仅覆盖项目自身原创代码与文档，不重新授权以下组件和外部素材。

## 随仓库分发的 GSAP

路径：`assets/vendor/gsap.min.js`；文件头标识版本为 3.14.2。

- Copyright 2025, GreenSock. All rights reserved.

- 作者：Jack Doyle / GreenSock

- 上游：https://gsap.com/

- 文件头指定条款：https://gsap.com/standard-license

保留该文件原有版权和许可声明。它不适用本项目 MIT 许可，使用和重新分发需遵守其适用条款。

## 外部依赖

| 组件 | 用途 | 授权核对入口 |
| --- | --- | --- |
| VoxCPM | 语音合成代码 | [上游仓库及 LICENSE](https://github.com/OpenBMB/VoxCPM) |
| openbmb/VoxCPM2 | 默认模型权重 | [模型卡及权重条款](https://huggingface.co/openbmb/VoxCPM2)；代码许可不自动覆盖权重 |
| faster-whisper 与 Whisper 模型 | 字幕对齐 | [上游仓库](https://github.com/SYSTRAN/faster-whisper)及实际模型卡 |
| Pillow、PyTorch、NumPy、SoundFile | 图像、计算与音频 | 各实际安装版本的 LICENSE 及依赖声明 |
| FFmpeg / ffprobe | 音视频处理 | [FFmpeg 许可](https://ffmpeg.org/legal.html)，具体取决于构建 |
| HyperFrames、Node.js/npm | 渲染与工具执行 | 所安装版本的软件包 LICENSE 及适用条款 |
| 微信读书接口 | 研究资料 | 服务提供方的接口访问和内容使用条款 |

本次文档更新未新增分发这些外部依赖或模型。尚未锁定完整依赖版本，记录可复现环境时应同时记录对应许可。

## 素材边界

- 参考声音和提示音频：需有录音使用及语音合成授权，模型许可不能替代说话人授权。

- 音乐：核对配乐、发布平台、商业使用及原文件再分发范围。

- 字体：核对视频/封面输出、嵌入及字体文件再分发权限。

- 图片：核对原始来源、生成服务条款及公开发布权限。

- 书籍资料：书摘、封面、读者评论和接口响应不属于项目原创代码许可范围；演示优先使用原创分析。

密钥、私有配置、声音样本、音乐、模型缓存及个人路径保持本地。公开成片不等于允许再分发原始素材。[素材授权模板](examples/asset-rights.template.csv)仅供填写真实记录，不能替代授权。
