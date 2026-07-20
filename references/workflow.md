# Recovery Workflow

Read only for interruption or uncertain recovery. Use `book_video.py status`, then `book_video.py advance`; do not reconstruct state manually.

## Artifact graph

1. Scripted WeRead evidence in `research/research.json`
2. Model-authored `content_package.json`
3. Approved narration, 4–6 scene image prompts, and caption chunks
4. Three independent branches start from those approved inputs:
   - matching user-generated images imported and visually validated by `book_video.py assets`;
   - one-pass native-speed VoxCPM narration using the locally configured prompt and reference, the fixed article-style voice processing, the user's licensed BGM at its configured gain with verified full-duration crossfade looping and no ducking, and aligned Chinese captions by `book_video.py audio`;
   - one-pass English caption translations saved by `book_video.py translations`.
5. `book_video.py advance` joins the three ready branches for composition, strict checks, one render, cover, and delivery verification.

Never make the image branch wait for audio or translation. Never make audio wait for images or English translation. Never make English translation wait for audio or images.

No image search, download, candidate gallery, or model-side image selection exists. The user owns all image generation and supplies one image for each of the 4–6 prompts. The import script normalizes them to fixed 9:16 scene assets and creates the manifest.

## Long-running audio

VoxCPM has no workflow timeout. Keep the original process attached. Progress steps are non-linear and the WAV appears only after full generation returns. Slow steps, quiet logs, elapsed minutes, and a missing intermediate WAV do not justify interruption or restart. Fail only on non-zero exit, explicit exception, or a confirmed dead process.

The public `book_video.py audio` command delegates to `run_audio_stages.py`, which owns full-text assembly, fixed combined prompt-plus-reference configuration, the audio lock, one-pass synthesis, cache persistence, mixing, and alignment. Never call `generate_narration.py` directly. The fixed prompt text is conditioning metadata and must never be merged into the narration. The VoxCPM child keeps the global generation lock through WAV persistence and explicit cleanup; it deletes model/output references, runs garbage collection, clears the active CUDA/MPS cache, and releases the lock only afterward.

## Recovery rules

- Keep one final-render orchestrator; the process lock rejects duplicates. Keep only one live audio branch.
- Keep the original `run_dir` for every retry. Never call `start` twice for the same task or create a versioned run merely to recover a stage.
- A WeRead transport failure is `research-retryable`. The scripted request tries the system network route and then an explicit `ProxyHandler({})` route, which bypasses both environment and macOS System Configuration proxies. Follow the single recovery command from `status`; never hand-edit proxy variables or fabricate missing evidence.
- HyperFrames commands use non-interactive `npx --yes` with closed stdin. Never type `y` into the orchestrator; an unexpected prompt must fail fast and surface through the single failing-stage log.
- Never redo an expensive stage unless its hashed input changed.
- Use `run_fixed_stages.py` only for explicit sequential recovery.
- Read only the failing stage log on error.
- During VoxCPM, wait silently unless the user asks for status.
