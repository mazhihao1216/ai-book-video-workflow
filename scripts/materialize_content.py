#!/usr/bin/env python3
"""Validate one compact content package and materialize deterministic run inputs."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from workflow_state import update_progress


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", type=Path, default=Path.cwd())
    parser.add_argument("--package", type=Path, default=Path("content_package.json"))
    args = parser.parse_args()
    run = args.run_dir.resolve()
    package_path = args.package if args.package.is_absolute() else run / args.package
    data = json.loads(package_path.read_text(encoding="utf-8"))
    config = json.loads((run / "notes" / "effective_config.json").read_text(encoding="utf-8"))
    content = config["content"]
    body = str(data.get("narration_body") or "").strip()
    scenes = data.get("scenes") or []
    translations = data.get("caption_translations") or []
    publish_copy = str(data.get("publish_copy") or "").strip()
    cover_hook = str(data.get("cover_hook") or "").strip()
    review_themes = [str(value).strip() for value in (data.get("review_themes") or []) if str(value).strip()]
    minimum = content["narration_body_min_chars"]
    maximum = content["narration_body_max_chars"]
    if not minimum <= len(body) <= maximum:
        raise ValueError(f"narration_body must contain {minimum}-{maximum} Chinese characters")
    scene_minimum = int(content.get("scene_count_min", content.get("scene_count", 4)))
    scene_maximum = int(content.get("scene_count_max", content.get("scene_count", 6)))
    if not scene_minimum <= len(scenes) <= scene_maximum:
        raise ValueError(f"content package must contain {scene_minimum}-{scene_maximum} scenes")
    prompt_minimum = int(content["visual_prompt_min_chars"])
    if any(not scene.get("meaning") or len(str(scene.get("image_prompt") or "").strip()) < prompt_minimum for scene in scenes):
        raise ValueError(f"every scene needs meaning and an image_prompt of at least {prompt_minimum} characters")
    if content["caption_translations_required"] and not translations:
        raise ValueError("caption_translations is required by the fixed workflow")
    if any(not str(value).strip() for value in translations):
        raise ValueError("caption translations cannot contain blank values")
    if not 50 <= len(publish_copy) <= 300:
        raise ValueError("publish_copy must contain 50-300 Chinese characters")
    if not 6 <= len(cover_hook) <= 20 or "\n" in cover_hook:
        raise ValueError("cover_hook must contain 6-20 characters on one line")
    (run / "narration_approved.txt").write_text(body + "\n", encoding="utf-8")
    brief = {"angle": str(data.get("angle") or "").strip(), "scenes": [{"order": index + 1, "meaning": scene["meaning"], "image_prompt": str(scene["image_prompt"]).strip()} for index, scene in enumerate(scenes)]}
    (run / "storyboard" / "creative_brief.json").write_text(json.dumps(brief, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    research_path = run / "research" / "research.json"
    embedded_research = any(key in data for key in ("book", "facts", "representative_highlights", "recurring_review_feedback"))
    if embedded_research:
        research = {
            "book": data.get("book") or {},
            "facts": data.get("facts") or [],
            "representative_highlights": data.get("representative_highlights") or [],
            "recurring_review_feedback": data.get("recurring_review_feedback") or [],
        }
    elif research_path.exists():
        research = json.loads(research_path.read_text(encoding="utf-8"))
    else:
        raise ValueError("research/research.json must exist before materializing compact content")
    if not research.get("book") or not research.get("representative_highlights"):
        raise ValueError("research.json needs book and representative_highlights")
    if not (research.get("reader_reviews") or research.get("recurring_review_feedback")):
        raise ValueError("research.json needs reader_reviews or recurring_review_feedback")
    if review_themes:
        research["recurring_review_feedback"] = review_themes
    if not research.get("recurring_review_feedback"):
        raise ValueError("content_package.json needs review_themes distilled from saved reader_reviews")
    research["angle"] = brief["angle"]
    research_path.write_text(json.dumps(research, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if translations:
        (run / "captions" / "caption_translations.json").write_text(json.dumps(translations, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (run / "render" / "publish_copy.txt").write_text(publish_copy + "\n", encoding="utf-8")
    cover_brief = {"hook": cover_hook}
    (run / "storyboard" / "cover_brief.json").write_text(json.dumps(cover_brief, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    update_progress(run, current_stage="parallel-preparation", paused_for_user=False, material_source="user-provided", error=None)
    print(json.dumps({"ok": True, "run_dir": str(run), "scenes": len(scenes), "translations": len(translations), "publish_copy": True, "cover_brief": True, "next_stage": "parallel-preparation"}, ensure_ascii=False))


if __name__ == "__main__":
    main()
