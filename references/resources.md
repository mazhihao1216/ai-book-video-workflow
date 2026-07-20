# Private Local Resources

The public skill intentionally does not ship voice samples or music. Run `scripts/configure.py` once to copy licensed local media into the ignored `resources/` directory and generate `config/defaults.json`.

## Resource table

| File | Role | Required | Replaceable | Notes |
| --- | --- | --- | --- | --- |
| `resources/voice_reference.wav` | VoxCPM reference voice | Yes | Yes | Use only audio you have permission to synthesize from. |
| `resources/voice_prompt.wav` | VoxCPM continuation prompt | Yes | Yes, together with its exact `prompt_text` | The transcript must match the spoken audio exactly. |
| `resources/bgm.<ext>` | BGM source | Yes | Yes | Use music whose license permits this video and distribution channel. |

## What each file means

- `voice_reference.wav` is the configured reference for every new run.
- `voice_prompt.wav` and the exact `prompt_text` in `config/defaults.json` are a matched pair. Pass them through VoxCPM's prompt arguments; never add the prompt text to narration.
- The configured BGM starts at `0.0s` and loops with independent FFmpeg inputs plus crossfades until it covers the complete final duration. Do not use `asplit` branches as loop copies.

## Use rules

- Prefer the configured private files over project-local duplicates.
- Change the reference voice or BGM only when the user explicitly asks to revise the preset.
- Treat the configured resources as read-only during normal use.
- Never commit, publish, or share them unless their licenses explicitly permit redistribution.
