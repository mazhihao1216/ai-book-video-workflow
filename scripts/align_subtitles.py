#!/usr/bin/env python3
"""Prepare width-safe punctuation-free Chinese captions and align them to final audio."""

from __future__ import annotations

import argparse
import json
import re
import unicodedata
from dataclasses import asdict, dataclass
from pathlib import Path


SENTENCE_BOUNDARY_RE = re.compile(r"[。！？!?；;\n]+")
SOFT_BOUNDARY_RE = re.compile(r"[，,：:、…]+")
SEMANTIC_MARKERS = (
    "而是", "但是", "所以", "因为", "如果", "当你", "当", "才能", "就会",
    "却能", "却", "也会", "也", "让", "把", "从", "在", "用", "与其", "不如",
)


@dataclass
class Caption:
    text: str
    start: float
    end: float
    width_px: float


def display_chars(text: str) -> str:
    chars: list[str] = []
    for char in re.sub(r"\s+", "", text):
        category = unicodedata.category(char)
        if category.startswith("P") or char in "…—–·•":
            continue
        chars.append(char)
    return "".join(chars)


def alignment_chars(text: str) -> list[str]:
    return [char for char in display_chars(text) if char.isalnum()]


class TextMeasurer:
    def __init__(self, font_size: int, font_path: str | None = None):
        self.font_size = font_size
        self.font = None
        try:
            from PIL import ImageFont

            candidates = [
                font_path,
                "/System/Library/Fonts/PingFang.ttc",
                "/System/Library/Fonts/STHeiti Light.ttc",
                "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
            ]
            for candidate in candidates:
                if candidate and Path(candidate).exists():
                    self.font = ImageFont.truetype(candidate, font_size)
                    break
        except ImportError:
            self.font = None

    def width(self, text: str) -> float:
        if self.font is not None:
            return float(self.font.getlength(text))
        total = 0.0
        for char in text:
            total += self.font_size if unicodedata.east_asian_width(char) in "WFA" else self.font_size * 0.58
        return total


def largest_fitting_prefix(text: str, measurer: TextMeasurer, max_width: float) -> int:
    lo, hi = 1, len(text)
    best = 0
    while lo <= hi:
        mid = (lo + hi) // 2
        if measurer.width(text[:mid]) <= max_width:
            best = mid
            lo = mid + 1
        else:
            hi = mid - 1
    return best


def semantic_breaks(text: str) -> list[int]:
    breaks: set[int] = set()
    for marker in SEMANTIC_MARKERS:
        start = 0
        while True:
            index = text.find(marker, start)
            if index < 0:
                break
            if index >= 2:
                breaks.add(index)
            after = index + len(marker)
            if 2 <= after <= len(text) - 2:
                breaks.add(after)
            start = index + 1
    return sorted(breaks)


def split_to_width(text: str, measurer: TextMeasurer, max_width: float) -> list[str]:
    result: list[str] = []
    remaining = text
    while remaining:
        if measurer.width(remaining) <= max_width:
            result.append(remaining)
            break
        hard_limit = largest_fitting_prefix(remaining, measurer, max_width)
        if hard_limit <= 0:
            raise ValueError(f"No character fits within max width {max_width}px")
        candidates = [point for point in semantic_breaks(remaining) if 2 <= point <= hard_limit]
        lower_bound = max(2, int(hard_limit * 0.58))
        natural = [point for point in candidates if point >= lower_bound]
        cut = max(natural) if natural else hard_limit
        result.append(remaining[:cut])
        remaining = remaining[cut:]
    if len(result) >= 2 and len(result[-1]) == 1 and len(result[-2]) >= 3:
        result[-1] = result[-2][-1] + result[-1]
        result[-2] = result[-2][:-1]
    return result


def split_overlong_sentence(text: str, measurer: TextMeasurer, max_width: float) -> list[str]:
    """Keep normal comma clauses together; use soft punctuation only when the
    whole sentence is too wide for one caption."""
    clean = display_chars(text)
    if not clean:
        return []
    if measurer.width(clean) <= max_width:
        return [clean]

    parts = [display_chars(part) for part in SOFT_BOUNDARY_RE.split(text)]
    parts = [part for part in parts if part]
    if len(parts) <= 1:
        return split_to_width(clean, measurer, max_width)

    result: list[str] = []
    current = ""
    for part in parts:
        candidate = current + part
        if candidate and measurer.width(candidate) <= max_width:
            current = candidate
            continue
        if current:
            result.append(current)
            current = ""
        if measurer.width(part) <= max_width:
            current = part
            continue
        split = split_to_width(part, measurer, max_width)
        result.extend(split[:-1])
        current = split[-1]
    if current:
        result.append(current)
    return result


def prepare_chunks(text: str, measurer: TextMeasurer, max_width: float) -> list[str]:
    chunks: list[str] = []
    for sentence in SENTENCE_BOUNDARY_RE.split(text):
        chunks.extend(split_overlong_sentence(sentence, measurer, max_width))
    expected = "".join(alignment_chars(text))
    actual = "".join(alignment_chars("".join(chunks)))
    if actual != expected:
        raise ValueError("Prepared captions do not preserve the approved narration characters")
    return chunks


def srt_timestamp(seconds: float) -> str:
    ms_total = max(0, round(seconds * 1000))
    hours, rem = divmod(ms_total, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{ms:03d}"


def flatten_timed_chars(segments: list) -> tuple[list[str], list[tuple[float, float]]]:
    chars: list[str] = []
    times: list[tuple[float, float]] = []
    for segment in segments:
        for word in segment.words or []:
            token_chars = alignment_chars(word.word)
            if not token_chars or word.start is None or word.end is None:
                continue
            duration = max(0.001, word.end - word.start)
            for index, char in enumerate(token_chars):
                chars.append(char)
                times.append((
                    word.start + duration * index / len(token_chars),
                    word.start + duration * (index + 1) / len(token_chars),
                ))
    return chars, times


def align_sequences(reference: list[str], observed: list[str]) -> list[int | None]:
    n, m = len(reference), len(observed)
    gap_cost, substitution_cost = 1.0, 0.72
    dp = [[0.0] * (m + 1) for _ in range(n + 1)]
    back = [[""] * (m + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        dp[i][0], back[i][0] = i * gap_cost, "up"
    for j in range(1, m + 1):
        dp[0][j], back[0][j] = j * gap_cost, "left"
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            diagonal = dp[i - 1][j - 1] + (0.0 if reference[i - 1] == observed[j - 1] else substitution_cost)
            up = dp[i - 1][j] + gap_cost
            left = dp[i][j - 1] + gap_cost
            best = min(diagonal, up, left)
            dp[i][j] = best
            back[i][j] = "diag" if best == diagonal else ("up" if best == up else "left")
    mapping: list[int | None] = [None] * n
    i, j = n, m
    while i or j:
        direction = back[i][j]
        if direction == "diag":
            mapping[i - 1] = j - 1
            i -= 1
            j -= 1
        elif direction == "up":
            i -= 1
        else:
            j -= 1
    return mapping


def align_chunks(chunks: list[str], segments: list, duration: float, measurer: TextMeasurer) -> tuple[list[Caption], float]:
    reference = alignment_chars("".join(chunks))
    observed, observed_times = flatten_timed_chars(segments)
    if not observed:
        raise RuntimeError("Whisper returned no word timestamps")
    mapping = align_sequences(reference, observed)
    coverage = sum(index is not None for index in mapping) / max(1, len(reference))
    if coverage < 0.80:
        raise RuntimeError(f"Alignment coverage too low: {coverage:.1%}")
    aligned: list[Caption] = []
    cursor = 0
    for chunk in chunks:
        count = len(alignment_chars(chunk))
        mapped = [index for index in mapping[cursor:cursor + count] if index is not None]
        cursor += count
        if not mapped:
            raise RuntimeError(f"No timestamp mapping for caption: {chunk}")
        start = max(0.0, observed_times[mapped[0]][0] - 0.08)
        end = min(duration, observed_times[mapped[-1]][1] + 0.14)
        aligned.append(Caption(chunk, start, end, round(measurer.width(chunk), 2)))
    for index in range(len(aligned) - 1):
        aligned[index].end = min(aligned[index].end, aligned[index + 1].start - 0.04)
    for item in aligned:
        item.start, item.end = round(item.start, 3), round(item.end, 3)
    return aligned, coverage


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--text", required=True, type=Path)
    parser.add_argument("--chunks", default=Path("subtitle_chunks.txt"), type=Path)
    parser.add_argument("--audio", type=Path)
    parser.add_argument("--model", type=Path)
    parser.add_argument("--raw-json", default=Path("subtitle_whisper_raw.json"), type=Path)
    parser.add_argument("--aligned-json", default=Path("subtitle_aligned.json"), type=Path)
    parser.add_argument("--srt", default=Path("subtitle_aligned.srt"), type=Path)
    parser.add_argument("--language", default="zh")
    parser.add_argument("--compute-type", default="int8")
    parser.add_argument("--max-width", default=900.0, type=float)
    parser.add_argument("--font-size", default=56, type=int)
    parser.add_argument("--font-path")
    parser.add_argument("--prepare-only", action="store_true")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    approved = args.text.read_text(encoding="utf-8").strip()
    measurer = TextMeasurer(args.font_size, args.font_path)
    prepared = prepare_chunks(approved, measurer, args.max_width)

    if args.chunks.exists() and not args.prepare_only:
        existing = [display_chars(line) for line in args.chunks.read_text(encoding="utf-8").splitlines()]
        existing = [line for line in existing if line]
        if "".join(alignment_chars("".join(existing))) != "".join(alignment_chars(approved)):
            raise ValueError("Existing subtitle chunks do not match approved narration")
        chunks = existing
        for chunk in chunks:
            if measurer.width(chunk) > args.max_width:
                raise ValueError(f"Existing caption exceeds {args.max_width}px: {chunk}")
    else:
        chunks = prepared
        args.chunks.write_text("\n".join(chunks) + "\n", encoding="utf-8")

    print("[caption preflight]")
    for index, chunk in enumerate(chunks):
        width = measurer.width(chunk)
        if width > args.max_width:
            raise ValueError(f"Caption {index} exceeds {args.max_width}px: {width:.1f}px")
        print(f"{index:02d} {width:7.1f}px  {chunk}")
    print(f"[saved] {args.chunks.resolve()}")

    if args.prepare_only:
        return
    if not args.audio or not args.model:
        raise ValueError("--audio and --model are required unless --prepare-only is used")

    from faster_whisper import WhisperModel

    model = WhisperModel(str(args.model), device="cpu", compute_type=args.compute_type)
    segments_iter, info = model.transcribe(
        str(args.audio), language=args.language, beam_size=5, vad_filter=False, word_timestamps=True
    )
    segments = list(segments_iter)
    raw = {
        "language": info.language,
        "language_probability": info.language_probability,
        "duration": info.duration,
        "segments": [
            {
                "id": segment.id,
                "start": segment.start,
                "end": segment.end,
                "text": segment.text,
                "words": [
                    {"start": word.start, "end": word.end, "word": word.word, "probability": word.probability}
                    for word in (segment.words or [])
                ],
            }
            for segment in segments
        ],
    }
    args.raw_json.write_text(json.dumps(raw, ensure_ascii=False, indent=2), encoding="utf-8")

    aligned, coverage = align_chunks(chunks, segments, info.duration, measurer)
    args.aligned_json.write_text(
        json.dumps([asdict(item) for item in aligned], ensure_ascii=False, indent=2), encoding="utf-8"
    )
    blocks = [
        f"{index}\n{srt_timestamp(item.start)} --> {srt_timestamp(item.end)}\n{item.text}\n"
        for index, item in enumerate(aligned, 1)
    ]
    args.srt.write_text("\n".join(blocks), encoding="utf-8")
    print(f"[whisper] duration={info.duration:.3f}s coverage={coverage:.1%}")
    for item in aligned:
        print(f"{item.start:6.2f} -> {item.end:6.2f} {item.width_px:7.1f}px  {item.text}")
    print(f"[saved] {args.aligned_json.resolve()}")
    print(f"[saved] {args.srt.resolve()}")


if __name__ == "__main__":
    main()
