# Width-Safe Audio-Aligned Captions

## Sources of truth

- Full spoken wording: `narration_full.txt`
- Displayed body wording: `narration_approved.txt`
- The fixed introduction `今天分享的是《书名》。` is spoken but never captioned.
- Timing: faster-whisper word timestamps from `final_mix_bgm_up.wav`
- Layout: 1080x1920 portrait, 900px Chinese safe width

Never display ASR-recognized wording. Use ASR only to locate the approved body characters in time.

## Segmentation

1. Normalize whitespace without changing body characters.
2. Split at sentence and clause punctuation.
3. Remove display punctuation, including quotation and book-title marks.
4. Measure every chunk with the intended font and size.
5. Split lines over 900px at a semantic marker, then at the largest fitting character boundary if needed.
6. Verify concatenated display chunks equal `narration_approved.txt` after punctuation and whitespace removal.

Do not shrink Chinese captions below the mobile readability target to rescue a long line.

## Defaults

- canvas: 1080x1920
- Chinese safe width: 900px
- Chinese size: 56px
- English safe width: 860px
- English size: 24-28px
- one Chinese line plus one concise English line

## Alignment

1. Transcribe the final mix in Chinese with word timestamps.
2. Expand words into timestamped alphanumeric characters.
3. Align approved body characters globally to observed characters.
4. Assign each caption its first and last mapped times.
5. Add small visual padding without overlapping neighbors.
6. Fail below 80% mapped coverage.

The introduction may precede the first mapped body caption by several seconds; this is expected.

## Release checks

- one caption group visible at a time
- no punctuation in displayed Chinese
- `white-space: nowrap`
- Chinese width at most 900px
- no background box
- bottom offset around 620px
- no caption during the final two-second tail
- `hyperframes check . --at-transitions --strict` passes
