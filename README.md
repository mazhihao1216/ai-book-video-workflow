# AI Book Video Workflow｜中文书评视频工作流

A reusable Codex skill for Chinese vertical book-review videos, with local voice synthesis, bilingual captions, and delivery verification.

面向中文读书内容创作者与开发者，将书籍资料、原创旁白、4–6 张用户图片、配音、字幕、渲染及交付校验串成可恢复的制作流程。默认输出 1080×1920、30fps 视频、封面及发布文案。

## 功能和适用范围

- 从配置的微信读书接口保存研究资料，由创作者或 Codex 编写并审核书评。

- 使用本地 VoxCPM 参考音色和提示音频合成旁白，FFmpeg 混入背景音乐。

- 对齐中文字幕，导入逐行英文翻译，以 HyperFrames 和 GSAP 生成视频。

- 使用缓存、进程锁和状态命令恢复任务，校验最终交付文件。

这是需要本地配置的创作工具。创作者仍须审核文字、提供图片和英文翻译，并准备有权使用的声音、音乐与字体。项目不自动生成或搜索图片。

**当前公开仓库未附可播放成片。**[演示指南](docs/DEMO.md)提供操作步骤及公开案例的材料要求，不代表已完成端到端演示。

## 环境与依赖

建议使用 Python 3.11 独立环境；代码使用 Python 3.10+ 语法。当前流程偏向 macOS，默认语音设备为 Apple Silicon 的 `mps`；可配置 `cuda` 或 `cpu`，但不表示所有设备均已端到端验证。进程锁依赖 POSIX `fcntl`，原生 Windows 不能直接运行。

| 依赖 | 用途与准备 |
| --- | --- |
| Python、Pillow | 主工作流和图片处理；主环境安装 Pillow |
| VoxCPM、PyTorch、NumPy、SoundFile | 本地语音环境；按 [VoxCPM 上游指南](https://github.com/OpenBMB/VoxCPM)安装兼容组合，默认模型为 `openbmb/VoxCPM2` |
| faster-whisper、Pillow | 字幕环境；安装 `faster-whisper Pillow` |
| FFmpeg、ffprobe | 音视频处理，需加入 PATH；[下载](https://ffmpeg.org/download.html) |
| Node.js、npm/npx、HyperFrames | 渲染；脚本调用 `npx --yes hyperframes`，首次可能联网下载 |
| 中文字体、参考 WAV、提示 WAV、音乐 | 用户自备；提示 WAV 必须有逐字对应的转录 |
| 微信读书接口凭据 | 通过环境变量 `WEREAD_API_KEY` 提供；项目不提供凭据或访问资格 |

依赖版本尚未完整锁定，请记录成功安装的版本组合。外部接口、模型下载和计算资源可能产生独立成本，本仓库不包含服务订阅或额度。

## 安装

```bash
git clone https://github.com/mazhihao1216/ai-book-video-workflow.git
cd ai-book-video-workflow
python3 -m venv .venv
source .venv/bin/activate
python -m pip install Pillow
python scripts/book_video.py --help
```

另行准备语音环境，以及装有 `faster-whisper Pillow` 的字幕环境。所有工作流命令均从仓库根目录执行。通过 Codex 使用时，让 Codex 阅读 [SKILL.md](SKILL.md) 并遵循其操作流程。

## 配置

替换下方绝对路径。提示文字必须与提示音频实际语音一致：

```bash
python scripts/configure.py \
  --workspace "/absolute/path/to/BookVideo" \
  --voxcpm-python "/absolute/path/to/voxcpm-python" \
  --subtitle-python "/absolute/path/to/subtitle-python" \
  --whisper-model "base" \
  --font "/absolute/path/to/chinese-font.ttf" \
  --reference-wav "/absolute/path/to/licensed-reference.wav" \
  --prompt-wav "/absolute/path/to/licensed-prompt.wav" \
  --prompt-text "提示音频中实际说出的完整文字" \
  --bgm "/absolute/path/to/licensed-bgm.mp3" \
  --device mps \
  --handle ""
```

生成的 `config/defaults.json` 和复制到 `resources/` 的私有素材应保持本地。留空 handle 表示不添加账号水印。非 Apple 设备请选择合适的 device。

默认仅使用本地语音模型，首次需要下载时可在配置命令增加 `--allow-model-download`。**当前预检要求 voxcpm_cache 目录存在，而配置脚本只写入该路径。**首次运行前，请按生成配置中的路径创建缓存目录并准备模型；允许下载不代表模型已下载完成。

通过系统环境或私密输入设置 `WEREAD_API_KEY`，不要把实际密钥写进代码、截图、Issue 或公开命令。它是配置中微信读书网关的凭据，不是 OpenAI API 密钥。之后运行：

```bash
python scripts/preflight.py --refresh
```

## 制作流程

### 1. 创建任务

```bash
python scripts/book_video.py start --book "实际书名" --author "实际作者"
```

保存返回的 `run_dir`，同一任务只调用一次 start。阅读任务中的 `research/research.json`，按[内容模板](examples/content_package.template.json)填写并审核 `content_package.json`：

- angle、review_themes：从本次资料中提炼，不能复制占位文字或虚构来源。

- narration_body：80–140 字符，3–4 句；固定开场由后续配音流程另行加入。

- scenes：4–6 个，每个包括 meaning 和至少 20 字符的 image_prompt。

- publish_copy：50–300 字符。

- cover_hook：6–20 字符、单行。

```bash
python scripts/book_video.py advance --run-dir "/absolute/path/to/run"
```

### 2. 准备三个独立分支

到达 parallel-preparation 后，启动一次配音并保留原进程，避免因等待较久重复运行：

```bash
python scripts/book_video.py audio --run-dir "/absolute/path/to/run"
```

按输出分镜提供对应图片；4 个场景示例：

```bash
python scripts/book_video.py assets --run-dir "/absolute/path/to/run" \
  --input "/absolute/path/to/01.jpg" --input "/absolute/path/to/02.jpg" \
  --input "/absolute/path/to/03.jpg" --input "/absolute/path/to/04.jpg"
```

查看任务中的 `captions/subtitle_chunks.txt`，在 `captions/translation_lines.txt` 填写逐行对应的英文翻译，不留空行：

```bash
python scripts/book_video.py translations --run-dir "/absolute/path/to/run" \
  --input captions/translation_lines.txt
```

当前公开命令的汇合逻辑要求翻译分支就绪，即使示例配置 caption_translations_required 为 false，也需要完成此步骤。

### 3. 渲染并检查

```bash
python scripts/book_video.py status --run-dir "/absolute/path/to/run"
python scripts/book_video.py advance --run-dir "/absolute/path/to/run"
```

| 文件（相对任务目录） | 内容 |
| --- | --- |
| render/final.mp4 | 成片 |
| render/cover.png | 封面 |
| render/publish_copy.txt | 发布文案 |
| notes/delivery_verification.json | 交付校验结果 |

校验通过后仍须实际观看成片，检查内容、声音、字幕和素材权限。失败先运行 status，按 next_actions 恢复，不重复 start。详见[恢复流程](references/workflow.md)、[字幕说明](references/subtitles.md)、[私有资源](references/resources.md)。

## 测试与参与

```bash
python -m pip install Pillow
python -m unittest discover -s tests -v
```

单元测试无需模型、真实接口凭据或完整渲染，部分测试使用 macOS 字体路径。测试通过不等于真实接口、配音与渲染通过。

欢迎提交[问题或试用反馈](https://github.com/mazhihao1216/ai-book-video-workflow/issues/new/choose)。参见[贡献指南](CONTRIBUTING.md)、[更新记录](CHANGELOG.md)、[维护计划](docs/ROADMAP.md)。维护者：[@mazhihao1216](https://github.com/mazhihao1216)。目前未承诺固定响应时限。

## 许可证

本项目自身原创代码和文档采用 [MIT License](LICENSE)，允许使用、修改及商业使用，须保留版权和许可声明。第三方代码、模型及素材适用各自条款，详见[第三方与素材声明](THIRD_PARTY_NOTICES.md)。
