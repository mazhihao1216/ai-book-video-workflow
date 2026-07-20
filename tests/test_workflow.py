from __future__ import annotations

import json
import fcntl
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from workflow_state import cache_hit, store_cache, update_progress
from align_subtitles import prepare_chunks
from book_video import research_failure_payload
from research_weread import api, compact_highlights, compact_reviews, select_book


class WorkflowStateTests(unittest.TestCase):
    def test_cache_requires_matching_inputs_and_outputs(self):
        with tempfile.TemporaryDirectory() as temp:
            run = Path(temp)
            source, output = run / "source", run / "output"
            source.write_text("a")
            output.write_text("done")
            store_cache(run, "stage", [source], [output])
            self.assertTrue(cache_hit(run, "stage", [source], [output]))
            source.write_text("b")
            self.assertFalse(cache_hit(run, "stage", [source], [output]))
            source.write_text("a")
            output.unlink()
            self.assertFalse(cache_hit(run, "stage", [source], [output]))

    def test_progress_is_structured(self):
        with tempfile.TemporaryDirectory() as temp:
            run = Path(temp)
            update_progress(run, completed="one", current="two", cache_hit=True, error=None)
            data = json.loads((run / "notes" / "run_progress.json").read_text())
            self.assertEqual(data["current_stage"], "two")
            self.assertTrue(data["cache_hit"])
            self.assertIn("updated_at", data)


class ScriptTests(unittest.TestCase):
    def test_start_surfaces_retryable_research_recovery(self):
        run = Path("/tmp/book-run")
        child = {
            "ok": False,
            "state": "research-retryable",
            "error": "proxy refused",
            "retryable": True,
            "next_action": 'python scripts/book_video.py research --run-dir "/tmp/book-run"',
        }
        error = subprocess.CalledProcessError(2, ["research"], stderr=json.dumps(child))
        payload = research_failure_payload(error, run)
        self.assertEqual(payload["state"], "research-retryable")
        self.assertTrue(payload["retryable"])
        self.assertEqual(payload["run_dir"], str(run))
        self.assertIn("book_video.py research", payload["next_action"])

    def test_default_narration_length_is_short_for_stable_synthesis(self):
        config = json.loads((SCRIPTS.parent / "config" / "defaults.example.json").read_text())
        content = config["content"]
        self.assertEqual(content["narration_body_min_chars"], 80)
        self.assertEqual(content["narration_body_max_chars"], 140)

    def test_caption_chunker_keeps_short_comma_sentence_intact(self):
        class FixedWidth:
            @staticmethod
            def width(text):
                return len(text) * 100

        chunks = prepare_chunks("大学里，遇见你。", FixedWidth(), 900)
        self.assertEqual(chunks, ["大学里遇见你"])

    def test_caption_chunker_uses_comma_only_when_sentence_is_too_wide(self):
        class FixedWidth:
            @staticmethod
            def width(text):
                return len(text) * 100

        chunks = prepare_chunks("第一段文字，第二段文字。", FixedWidth(), 600)
        self.assertEqual(chunks, ["第一段文字", "第二段文字"])

    def test_caption_chunker_does_not_leave_single_character_orphans(self):
        class FixedWidth:
            @staticmethod
            def width(text):
                return len(text) * 100

        chunks = prepare_chunks("呼唤那个愿意和你一起走向明天的人。", FixedWidth(), 900)
        self.assertTrue(all(len(chunk) >= 2 for chunk in chunks))
        self.assertEqual("".join(chunks), "呼唤那个愿意和你一起走向明天的人")
        self.assertTrue(all(FixedWidth.width(chunk) <= 900 for chunk in chunks))

    def test_weread_research_selection_and_compaction_are_deterministic(self):
        candidates = [
            {"bookId": "old", "title": "三体", "author": "刘慈欣", "newRatingCount": 10},
            {"bookId": "popular", "title": "三体", "author": "刘慈欣", "newRatingCount": 999},
            {"bookId": "wrong", "title": "三体全集", "author": "其他作者", "newRatingCount": 5000},
        ]
        selected, method = select_book(candidates, "《三体》", "刘慈欣")
        self.assertEqual(selected["bookId"], "popular")
        self.assertEqual(method, "exact-title-author")
        highlights = compact_highlights({"items": [
            {"markText": "低热度", "totalCount": 2}, {"markText": "高热度", "totalCount": 20},
        ]}, 1)
        self.assertEqual(highlights[0]["text"], "高热度")
        reviews = compact_reviews({"reviews": [{"review": {"review": {"content": "读者点评", "star": 100}}}]}, 1)
        self.assertEqual(reviews[0]["content"], "读者点评")

    def test_weread_request_falls_back_to_proxy_free_direct_connection(self):
        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

            @staticmethod
            def read():
                return b'{"data":{"route":"direct"}}'

        class SystemOpener:
            @staticmethod
            def open(*_, **__):
                raise urllib.error.URLError(ConnectionRefusedError("proxy refused"))

        class DirectOpener:
            @staticmethod
            def open(*_, **__):
                return Response()

        built_handlers = []

        def build_opener(*handlers):
            built_handlers.append(handlers)
            return SystemOpener() if len(built_handlers) == 1 else DirectOpener()

        config = {
            "gateway": "https://example.invalid/gateway",
            "skill_version": "test",
            "request_timeout_seconds": 1,
            "request_attempts": 3,
            "retry_backoff_seconds": 0,
            "direct_fallback": True,
        }
        with patch("research_weread.urllib.request.build_opener", side_effect=build_opener):
            payload = api(config, "secret", "/store/search", keyword="test")

        self.assertEqual(payload, {"route": "direct"})
        self.assertEqual(len(built_handlers), 2)
        self.assertEqual(built_handlers[1][0].proxies, {})

    def test_final_orchestrator_is_a_join_gate_not_a_serial_preparer(self):
        source = (SCRIPTS / "run_end_to_end.py").read_text()
        self.assertIn('state": "awaiting-branches"', source)
        self.assertNotIn('run_audio_stages.py', source)
        self.assertNotIn('awaiting-caption-translations', source)
        self.assertNotIn('awaiting-user-assets', source)
        self.assertIn("orchestrator.lock", source)

    def test_orchestrator_rejects_duplicate_live_process(self):
        with tempfile.TemporaryDirectory() as temp:
            run = Path(temp)
            (run / "notes").mkdir()
            with (run / "notes" / "orchestrator.lock").open("a+") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                result = subprocess.run([
                    sys.executable, str(SCRIPTS / "run_end_to_end.py"), "--run-dir", str(run),
                ], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)["state"], "already-running")

    def test_audio_pipeline_is_deterministic_and_recovery_safe(self):
        source = (SCRIPTS / "run_audio_stages.py").read_text()
        generator = (SCRIPTS / "generate_narration.py").read_text()
        self.assertIn('SKILL_SCRIPTS / "generate_narration.py"', source)
        self.assertIn('SKILL_SCRIPTS / "process_audio.py"', source)
        self.assertGreaterEqual(source.count("save_cache(cache_path, cache)"), 4)
        self.assertIn("audio.lock", source)
        self.assertIn("LOCK_EX | fcntl.LOCK_NB", source)
        self.assertIn('local_files_only=params["local_files_only"]', generator)
        self.assertIn('prompt_wav_path=str(prompt)', generator)
        self.assertIn("prompt_text=prompt_text", generator)
        self.assertIn('seed = int(params["seed"])', generator)

    def test_approved_book_review_voice_is_the_fixed_combined_mode_preset(self):
        config = json.loads((SCRIPTS.parent / "config" / "defaults.example.json").read_text())
        self.assertEqual(config["reference_wav"], "voice_reference.wav")
        self.assertEqual(config["prompt_wav"], "voice_prompt.wav")
        self.assertEqual(config["voxcpm"]["cfg_value"], 2.0)
        self.assertEqual(config["voxcpm"]["inference_timesteps"], 10)
        self.assertEqual(config["voxcpm"]["seed"], 42)
        self.assertIn("voice_prompt.wav", config["prompt_text"])

    def test_prompt_conditioning_text_is_never_spliced_into_narration(self):
        generator = (SCRIPTS / "generate_narration.py").read_text()
        audio_stages = (SCRIPTS / "run_audio_stages.py").read_text()
        self.assertNotIn("prompt_text + text", generator)
        self.assertNotIn("text + prompt_text", generator)
        self.assertNotIn('config["prompt_text"] +', audio_stages)

    def test_audio_mix_prioritizes_clear_voice_without_ducking(self):
        config = json.loads((SCRIPTS.parent / "config" / "defaults.example.json").read_text())
        audio = config["audio"]
        processor = (SCRIPTS / "process_audio.py").read_text()
        self.assertEqual(audio["mix_mode"], "static_bed")
        self.assertEqual(audio["bgm_gain_db"], 0.0)
        self.assertEqual(audio["bgm_filter"], "anull")
        self.assertIn("highpass=f=70", audio["voice_filter"])
        self.assertIn("aecho=0.7:0.14:34:0.06", audio["voice_filter"])
        self.assertIn("loudnorm=I=-16:TP=-1.5:LRA=8", audio["voice_filter"])
        self.assertEqual(audio["limiter_limit"], 0.944)
        self.assertEqual(audio["mix_output_gain_db"], -1.5)
        self.assertIn('audio.get("bgm_filter", "anull")', processor)
        self.assertIn('float(audio["bgm_gain_db"])', processor)
        self.assertIn('float(audio.get("mix_output_gain_db", 0.0))', processor)
        self.assertNotIn("integrated_lufs", processor)
        self.assertIn("pan=stereo|c0=c0|c1=c0", processor)
        self.assertNotIn("sidechaincompress", processor)
        self.assertNotIn("atempo", processor)

    def test_default_bgm_uses_independent_crossfade_loop_inputs(self):
        config = json.loads((SCRIPTS.parent / "config" / "defaults.example.json").read_text())
        preparer = (SCRIPTS / "prepare_bgm.py").read_text()
        self.assertEqual(config["bgm"], "bgm.mp3")
        self.assertIn('inputs = [value for _ in range(copies)', preparer)
        self.assertNotIn("asplit", preparer)
        self.assertIn('"mode": "continuous"', preparer)
        self.assertIn('"mode": "crossfade-loop"', preparer)

    def test_voxcpm_releases_accelerator_memory_before_unlocking(self):
        source = (SCRIPTS / "generate_narration.py").read_text()
        self.assertIn("def release_accelerator_memory", source)
        self.assertIn("gc.collect()", source)
        self.assertIn("torch.cuda.empty_cache()", source)
        self.assertIn("mps.empty_cache()", source)
        lock_start = source.index('with lock_path.open("a+") as lock:')
        cleanup = source.index("released = release_accelerator_memory()")
        result = source.index("print(json.dumps({")
        self.assertLess(lock_start, cleanup)
        self.assertLess(cleanup, result)
        self.assertIn('"resources_released": released', source)

    def test_skill_requires_patient_single_process_voxcpm_wait(self):
        skill = (SCRIPTS.parent / "SKILL.md").read_text()
        self.assertIn("keep that process attached", skill)
        self.assertIn("slow progress or a missing WAV", skill)
        self.assertIn("wait silently", skill)
        self.assertIn("no workflow timeout", skill.lower())

    def test_download_and_candidate_flows_are_removed(self):
        for name in ("fetch_images.py", "start_visual_branch.py", "scene_candidates.py", "material_source.py"):
            self.assertFalse((SCRIPTS / name).exists(), name)
        skill = (SCRIPTS.parent / "SKILL.md").read_text()
        self.assertIn("provide one image per prompt", skill)
        self.assertIn("Never search, download, generate, choose, or confirm images", skill)

    def test_storyboard_reports_multiple_image_failures(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            board = root / "storyboard.json"
            chunks = root / "chunks.txt"
            chunks.write_text("a\nb\nc\nd\n")
            board.write_text(json.dumps({"visual_bible": "x", "scenes": [
                {"id": "s1", "purpose": "one", "caption_start": 0, "caption_end": 0, "asset": "missing1.jpg", "source_type": "user-provided", "source_url": "local-1", "license": "provided by user"},
                {"id": "s2", "purpose": "two", "caption_start": 1, "caption_end": 1, "asset": "missing2.jpg", "source_type": "user-provided", "source_url": "local-2", "license": "provided by user"},
                {"id": "s3", "purpose": "three", "caption_start": 2, "caption_end": 2, "asset": "missing3.jpg", "source_type": "user-provided", "source_url": "local-3", "license": "provided by user"},
                {"id": "s4", "purpose": "four", "caption_start": 3, "caption_end": 3, "asset": "missing4.jpg", "source_type": "user-provided", "source_url": "local", "license": "provided by user"},
            ]}))
            result = subprocess.run([sys.executable, str(SCRIPTS / "validate_storyboard.py"), str(board), "--chunks", str(chunks)], capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            combined = result.stdout + result.stderr
            self.assertIn("missing1.jpg", combined)
            self.assertIn("missing2.jpg", combined)

    def test_generated_template_has_no_css_filter_or_blur(self):
        source = (SCRIPTS / "build_composition.py").read_text()
        self.assertNotIn("filter:", source)
        self.assertNotIn("blur(", source)
        self.assertIn(".shade", source)

    def test_book_metadata_declares_intentional_shade_occlusion(self):
        source = (SCRIPTS / "build_composition.py").read_text()
        self.assertIn('scene-book-title" data-layout-allow-overlap data-layout-allow-occlusion', source)
        self.assertIn('data-layout-allow-occlusion>{author}/ 著</span>', source)
        self.assertIn('data-layout-allow-occlusion>书评</span>', source)

    def test_hyperframes_commands_are_non_interactive_and_report_stages(self):
        orchestrator = (SCRIPTS / "run_end_to_end.py").read_text()
        preflight = (SCRIPTS / "preflight.py").read_text()
        for source in (orchestrator, preflight):
            self.assertIn('HYPERFRAMES = ("npx", "--yes", "hyperframes")', source)
            self.assertIn("stdin=subprocess.DEVNULL", source)
            self.assertNotIn('["npx", "hyperframes"', source)
        self.assertIn('"state": "stage-start"', orchestrator)
        self.assertIn('"state": "stage-complete"', orchestrator)

    def test_generated_template_has_creator_handle_and_livelier_captions(self):
        source = (SCRIPTS / "build_composition.py").read_text()
        config = json.loads((SCRIPTS.parent / "config" / "defaults.example.json").read_text())
        self.assertEqual(config["brand"]["handle"], "")
        self.assertIn("creator-handle", source)
        self.assertIn('brand.get("handle") or ""', source)
        self.assertNotIn("BOOK REVIEW", source)
        self.assertIn("zh_font_stack", source)
        self.assertIn("back.out(1.55)", source)

    def test_cover_is_designed_for_small_feed_thumbnails(self):
        source = (SCRIPTS / "generate_cover.py").read_text()
        self.assertIn("TITLE_FONT_START = 72", source)
        self.assertIn("HOOK_FONT_START = 60", source)
        self.assertIn("HOOK_FONT_MIN = 48", source)
        self.assertIn("centered(560, title", source)
        self.assertIn("centered(915, hook", source)
        self.assertNotIn("rounded_rectangle", source)
        self.assertNotIn("centered_lines", source)

    def test_render_uses_fixed_supported_contract(self):
        source = (SCRIPTS / "run_end_to_end.py").read_text()
        self.assertIn('"--resolution", video["resolution"]', source)
        self.assertIn('"--quality", video["render_quality"]', source)
        self.assertNotIn('"--width"', source)
        self.assertNotIn('"--height"', source)
        self.assertIn('item.get("codec_type") == "video"', source)
        self.assertIn('item.get("codec_type") == "audio"', source)
        self.assertIn('run / "notes" / "effective_config.json"', source)
        self.assertIn('run / "storyboard" / "storyboard.json"', source)

    def test_materialize_writes_publish_copy_and_cover_brief(self):
        with tempfile.TemporaryDirectory() as temp:
            run = Path(temp)
            for folder in ("notes", "storyboard", "captions", "research", "render"):
                (run / folder).mkdir()
            config = {"content": {"narration_body_min_chars": 3, "narration_body_max_chars": 50,
                                  "scene_count_min": 4, "scene_count_max": 6, "visual_prompt_min_chars": 20,
                                  "caption_translations_required": False}}
            (run / "notes" / "effective_config.json").write_text(json.dumps(config))
            (run / "research" / "research.json").write_text(json.dumps({
                "book": {"title": "致我们终将逝去的青春"},
                "representative_highlights": ["成长与告别"],
                "recurring_review_feedback": ["青春遗憾"],
            }, ensure_ascii=False))
            package = {
                "narration_body": "固定旁白内容",
                "publish_copy": "有些青春不是为了得到答案，而是教会我们怎样告别。《致我们终将逝去的青春》写尽成长里的遗憾与清醒。#读书 #书评 #青春文学",
                "cover_hook": "后来我们都有了答案",
                "scenes": [{"meaning": "scene", "image_prompt": "一段足够具体且超过二十个字符的竖版图片生成提示词"}] * 6,
            }
            (run / "content_package.json").write_text(json.dumps(package, ensure_ascii=False))
            result = subprocess.run([sys.executable, str(SCRIPTS / "materialize_content.py"), "--run-dir", str(run)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("后来我们都有了答案", (run / "storyboard" / "cover_brief.json").read_text())
            self.assertIn("#读书", (run / "render" / "publish_copy.txt").read_text())
            self.assertEqual(len(json.loads((run / "storyboard" / "creative_brief.json").read_text())["scenes"]), 6)

    def test_materialize_compact_package_reuses_saved_research(self):
        with tempfile.TemporaryDirectory() as temp:
            run = Path(temp)
            for folder in ("notes", "storyboard", "captions", "research", "render"):
                (run / folder).mkdir()
            config = {"content": {"narration_body_min_chars": 3, "narration_body_max_chars": 50,
                                  "scene_count": 4, "visual_prompt_min_chars": 20,
                                  "caption_translations_required": False}}
            (run / "notes" / "effective_config.json").write_text(json.dumps(config))
            evidence = {"book": {"title": "测试书"}, "representative_highlights": ["划线"],
                        "recurring_review_feedback": ["主题"], "facts": ["事实"]}
            (run / "research" / "research.json").write_text(json.dumps(evidence, ensure_ascii=False))
            package = {
                "angle": "一个聚焦角度", "narration_body": "固定旁白内容",
                "publish_copy": "这是一段用于发布视频的完整读书文案，分享书里的核心感受，也给正在阅读的人一点思考。#读书 #书评 #阅读",
                "cover_hook": "读完以后终于明白",
                "scenes": [{"meaning": "scene", "image_prompt": "一段足够具体且超过二十个字符的竖版图片生成提示词"}] * 4,
            }
            (run / "content_package.json").write_text(json.dumps(package, ensure_ascii=False))
            result = subprocess.run([sys.executable, str(SCRIPTS / "materialize_content.py"), "--run-dir", str(run)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            saved = json.loads((run / "research" / "research.json").read_text())
            self.assertEqual(saved["facts"], ["事实"])
            self.assertEqual(saved["angle"], "一个聚焦角度")

    def test_caption_translation_script_materializes_plain_lines(self):
        with tempfile.TemporaryDirectory() as temp:
            run = Path(temp)
            (run / "notes").mkdir()
            (run / "captions").mkdir()
            (run / "notes" / "effective_config.json").write_text(json.dumps({
                "fixed_chinese_font": "/Library/Fonts/Arial Unicode.ttf",
                "captions": {"font_size": 60, "safe_width": 900},
            }))
            (run / "narration_approved.txt").write_text("第一句。第二句。")
            prepared = subprocess.run([
                sys.executable, str(SCRIPTS / "caption_translations.py"), "--run-dir", str(run), "prepare",
            ], capture_output=True, text=True)
            self.assertEqual(prepared.returncode, 0, prepared.stderr)
            self.assertEqual(json.loads(prepared.stdout)["chunks"], ["第一句", "第二句"])
            source = run / "translations.txt"
            source.write_text("First line\nSecond line\n")
            result = subprocess.run([
                sys.executable, str(SCRIPTS / "caption_translations.py"), "--run-dir", str(run),
                "save", "--input", str(source),
            ], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads((run / "captions" / "caption_translations.json").read_text()), ["First line", "Second line"])

    def test_workflow_status_returns_parallel_next_actions(self):
        with tempfile.TemporaryDirectory() as temp:
            run = Path(temp)
            (run / "notes").mkdir()
            result = subprocess.run([
                sys.executable, str(SCRIPTS / "workflow_status.py"), "--run-dir", str(run),
            ], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["state"], "research")
            self.assertEqual(set(payload), {"state", "next_actions"})

    def test_workflow_status_preserves_retryable_research_run(self):
        with tempfile.TemporaryDirectory() as temp:
            run = Path(temp)
            (run / "notes").mkdir()
            command = f'python scripts/book_video.py research --run-dir "{run}"'
            (run / "notes" / "run_progress.json").write_text(json.dumps({
                "current_stage": "research-failed",
                "failed_at_stage": "weread-search",
                "error": "proxy refused",
                "retryable": True,
                "recovery_command": command,
            }))
            result = subprocess.run([
                sys.executable, str(SCRIPTS / "workflow_status.py"), "--run-dir", str(run),
            ], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["state"], "research-retryable")
            self.assertEqual(payload["next_actions"], [command])
            self.assertNotIn("start", payload["next_actions"][0])

    def test_user_assets_are_normalized_and_manifested(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as temp:
            run = Path(temp)
            for folder in ("notes", "storyboard", "captions", "assets", "assets/user"):
                (run / folder).mkdir(parents=True, exist_ok=True)
            (run / "notes" / "effective_config.json").write_text(json.dumps({
                "video": {"width": 1080, "height": 1920},
            }))
            scenes = [{"meaning": f"scene {index}"} for index in range(6)]
            (run / "storyboard" / "creative_brief.json").write_text(json.dumps({"angle": "x", "scenes": scenes}))
            for index in range(6):
                Image.new("RGB", (1200, 1600), (20 + index, 30, 40)).save(run / "assets" / "user" / f"{index}.jpg")
            result = subprocess.run([
                sys.executable, str(SCRIPTS / "import_user_assets.py"), "--run-dir", str(run),
            ], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            manifest = json.loads((run / "storyboard" / "visual_assets.json").read_text())
            self.assertEqual(len(manifest["scenes"]), 6)
            with Image.open(run / "assets" / "scene_01.jpg") as image:
                self.assertEqual(image.size, (1080, 1920))

    def test_advance_returns_all_independent_preparation_inputs(self):
        with tempfile.TemporaryDirectory() as temp:
            run = Path(temp)
            for folder in ("notes", "storyboard", "captions", "assets", "assets/user", "research", "render"):
                (run / folder).mkdir(parents=True, exist_ok=True)
            (run / "notes" / "effective_config.json").write_text(json.dumps({
                "fixed_chinese_font": "/Library/Fonts/Arial Unicode.ttf",
                "content": {"narration_body_min_chars": 3, "narration_body_max_chars": 50,
                            "scene_count_min": 4, "scene_count_max": 6, "visual_prompt_min_chars": 20,
                            "caption_translations_required": False},
                "captions": {"font_size": 60, "safe_width": 900},
            }))
            (run / "research" / "research.json").write_text(json.dumps({
                "book": {"title": "测试书"}, "representative_highlights": ["划线"],
                "reader_reviews": [{"content": "点评"}], "recurring_review_feedback": [],
            }, ensure_ascii=False))
            package = {
                "angle": "角度", "review_themes": ["主题"], "narration_body": "先给用户的旁白",
                "publish_copy": "这是一段用于发布视频的完整读书文案，分享书里的核心感受，也给正在阅读的人一点思考。#读书 #书评 #阅读",
                "cover_hook": "读完以后终于明白",
                "scenes": [{"meaning": f"scene {index}", "image_prompt": "一段足够具体且超过二十个字符的竖版图片生成提示词"} for index in range(4)],
            }
            (run / "content_package.json").write_text(json.dumps(package, ensure_ascii=False))
            result = subprocess.run([
                sys.executable, str(SCRIPTS / "book_video.py"), "advance", "--run-dir", str(run),
            ], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["state"], "parallel-preparation")
            self.assertEqual(payload["narration"], "先给用户的旁白")
            self.assertEqual(len(payload["image_prompts"]), 4)
            self.assertEqual(payload["caption_chunks"], ["先给用户的旁白"])
            self.assertEqual(set(payload["branches"]), {"audio", "visuals", "translations"})
            self.assertFalse((run / "audio" / "narration_raw_full_once.wav").exists())

    def test_public_audio_branch_is_independent(self):
        source = (SCRIPTS / "book_video.py").read_text()
        self.assertIn('("research", "status", "advance", "audio")', source)
        self.assertIn('elif args.command == "audio"', source)
        advance_section = source[source.index('if args.command == "advance"'):source.index('elif args.command == "research"')]
        self.assertNotIn('invoke("run_audio_stages.py"', advance_section)

    def test_materialize_rejects_missing_fixed_translations(self):
        with tempfile.TemporaryDirectory() as temp:
            run = Path(temp)
            (run / "notes").mkdir()
            (run / "storyboard").mkdir()
            (run / "captions").mkdir()
            config = {
                "content": {
                    "narration_body_min_chars": 3,
                    "narration_body_max_chars": 20,
                    "scene_count": 4,
                    "visual_prompt_min_chars": 20,
                    "caption_translations_required": True,
                }
            }
            (run / "notes" / "effective_config.json").write_text(json.dumps(config))
            package = {
                "narration_body": "固定旁白内容",
                "publish_copy": "这是一段用于发布视频的完整读书文案，分享书里的核心感受，也给正在阅读的人一点思考。#读书 #书评 #阅读",
                "cover_hook": "读完以后终于明白",
                "scenes": [{"meaning": "scene", "image_prompt": "一段足够具体且超过二十个字符的竖版图片生成提示词"}] * 4,
            }
            (run / "content_package.json").write_text(json.dumps(package))
            result = subprocess.run(
                [sys.executable, str(SCRIPTS / "materialize_content.py"), "--run-dir", str(run)],
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("caption_translations is required", result.stderr)


if __name__ == "__main__":
    unittest.main()
