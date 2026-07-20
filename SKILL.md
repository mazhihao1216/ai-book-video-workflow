---
name: ai-book-video-workflow
description: "Create or revise validated 1080x1920 Chinese book-review shorts with WeRead evidence, concise narration, user images, local VoxCPM voice, bilingual captions, and HyperFrames. Use for 读书视频, 书评视频, book-review shorts, and workflow fixes."
---

# AI Book Video Workflow

Use only `scripts/book_video.py`; run commands from this skill's own directory.

## First-time setup

If `config/defaults.json` is missing, stop before creating a run. Ask the user for:

- a licensed voice reference WAV;
- the shorter voice-prompt WAV and its exact transcript;
- a licensed BGM file;
- the Python executables that contain VoxCPM and `faster-whisper`;
- a Chinese font file.

Then configure the local-only paths and copy the three media files into the ignored `resources/` directory:

```bash
python scripts/configure.py \
  --workspace "<absolute-output-workspace>" \
  --voxcpm-python "<absolute-voxcpm-python>" \
  --subtitle-python "<absolute-subtitle-python>" \
  --whisper-model "<model-name-or-absolute-path>" \
  --font "<absolute-chinese-font>" \
  --reference-wav "<licensed-reference.wav>" \
  --prompt-wav "<licensed-prompt.wav>" \
  --prompt-text "<exact prompt transcript>" \
  --bgm "<licensed-bgm>" \
  --handle ""
```

Leave `--handle` empty for a privacy-safe video with no account watermark. Set it only when the user explicitly wants a public account name burned into the video and cover.

Never commit or redistribute the configured `config/defaults.json`, voice files, model caches, API keys, or BGM unless their licenses explicitly permit it. Set `WEREAD_API_KEY` only in the environment.

## Workflow

1. Start:

   ```bash
   python scripts/book_video.py start --book "<书名>" --author "<作者>"
   ```

   Keep the returned `run_dir` as the task identity. Call `start` only once for a task; never create `-v2`/`-v3` runs to retry a failed stage.

2. Read only `research/research.json`; fill `content_package.json` with:

   - one evidence-backed `angle` and `review_themes`;
   - one conversational `narration_body`: 3–4 sentences, 80–140 Chinese characters, one idea, one contrast, one closing judgment; avoid plot summary and artificial pause punctuation;
   - 4–6 scenes with `meaning` and detailed 9:16 `image_prompt`;
   - `publish_copy` and a one-line `cover_hook`.

   Then run:

   ```bash
   python scripts/book_video.py advance --run-dir "<run-dir>"
   ```

3. At `parallel-preparation`, start the independent branches:

   ```bash
   python scripts/book_video.py audio --run-dir "<run-dir>"
   python scripts/book_video.py translations --run-dir "<run-dir>" --input captions/translation_lines.txt
   ```

   Start audio once and keep that process attached. VoxCPM has no workflow timeout; treat quiet logs, slow progress or a missing WAV as normal and wait silently unless asked for status.

   Give the user the narration and all numbered prompts; ask them to provide one image per prompt. Never search, download, generate, choose, or confirm images for them. Import their matching files with repeated `--input` or `--input-dir`:

   ```bash
   python scripts/book_video.py assets --run-dir "<run-dir>" --input <image1> --input <image2> --input <image3> --input <image4>
   ```

4. When audio, visuals, and translations are ready, join and render:

   ```bash
   python scripts/book_video.py advance --run-dir "<run-dir>"
   ```

   Check state with `python scripts/book_video.py status --run-dir "<run-dir>"`.

## Hard rules

- Treat the book metadata, approved creative text, 4–6 user images, and user decisions as variable inputs. Never override `notes/effective_config.json` or reuse another book's text, images, audio, timing, or render.
- Send only the fixed spoken intro plus approved narration to TTS. Keep `prompt_text` as conditioning metadata; never speak tone directions, production notes, labels, or parenthetical controls.
- Keep native VoxCPM speed. Use natural sentence boundaries; never use `atempo`, time stretching, or punctuation inserted only to slow speech.
- Keep the configured combined prompt/reference voice, fixed processing, licensed BGM at its configured gain, independent-input crossfade loops covering the full video, static mixing, and no ducking.
- Keep one live audio process and one final orchestrator. Use the scripted cover and HyperFrames presets; do not improvise alternate audio, cover, or render parameters unless the user explicitly requests a preset change.
- Report completion only when `notes/delivery_verification.json` validates `render/final.mp4`, `render/cover.png`, and `render/publish_copy.txt`.

## Recovery

Follow `status.next_actions`. For `research-retryable`, keep the same `run_dir` and run its returned `book_video.py research` command; the request already tries the normal macOS network route, then a proxy-free direct route with bounded retry. Never clear proxy variables manually, call `start` again, substitute another run's research, or draft around missing evidence. Read [workflow.md](references/workflow.md) only after interruption or stage failure, [subtitles.md](references/subtitles.md) only for caption failure, and [resources.md](references/resources.md) only for a missing dependency or explicit preset update.
