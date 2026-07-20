#!/usr/bin/env python3
"""Build the approved data-driven HyperFrames composition without model-authored HTML."""

from __future__ import annotations

import argparse
import html
import json
import os
import subprocess
from pathlib import Path


VIDEO_SUFFIXES = {".mp4", ".mov", ".m4v", ".webm", ".mkv"}
CSS_GENERIC_FAMILIES = {"serif", "sans-serif", "monospace", "cursive", "fantasy", "system-ui"}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", type=Path, default=Path.cwd())
    return parser.parse_args()


def media_duration(path: Path) -> float:
    result = subprocess.run([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=nw=1:nk=1", str(path),
    ], check=True, capture_output=True, text=True)
    return float(result.stdout.strip())


def translations(path: Path, captions: list[dict]) -> list[str]:
    if not path.exists():
        raise FileNotFoundError(f"English translations missing: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, list):
        values = [item if isinstance(item, str) else item.get("en", item.get("translation", "")) for item in data]
    elif isinstance(data, dict):
        values = [data.get(item["text"], "") for item in captions]
    else:
        raise ValueError("caption_translations.json must be a list or text-to-translation object")
    if len(values) != len(captions) or any(not str(value).strip() for value in values):
        raise ValueError("English translations must contain one non-empty item per aligned caption")
    return [str(value).strip() for value in values]


def css_font_stack(fonts: list[str]) -> str:
    values: list[str] = []
    for font in fonts:
        font = str(font).strip()
        if not font:
            continue
        values.append(font if font in CSS_GENERIC_FAMILIES else json.dumps(font, ensure_ascii=False))
    if not values:
        raise ValueError("fixed Chinese font stack must not be empty")
    return ",".join(values)


def resolve_asset(run: Path, board_path: Path, value: str) -> Path:
    source = Path(value)
    candidates = [source] if source.is_absolute() else [board_path.parent / source, run / source]
    for candidate in candidates:
        if candidate.exists():
            return candidate.resolve()
    raise FileNotFoundError(f"scene asset not found: {value}")


def main() -> None:
    run = parse_args().run_dir.resolve()
    manifest = json.loads((run / "notes" / "run_manifest.json").read_text(encoding="utf-8"))
    config = json.loads((run / "notes" / "effective_config.json").read_text(encoding="utf-8"))
    captions_config = config["captions"]
    fixed_family = str(config["fixed_chinese_font_family"])
    zh_font_stack = css_font_stack([fixed_family])
    brand = config.get("brand", {})
    brand_handle = html.escape(str(brand.get("handle") or "").strip())
    brand_bottom = int(brand.get("bottom_offset", 132))
    brand_font_size = int(brand.get("font_size", 30))
    board_path = run / "storyboard" / "storyboard.json"
    board = json.loads(board_path.read_text(encoding="utf-8"))
    captions = json.loads((run / "captions" / "subtitle_aligned.json").read_text(encoding="utf-8"))
    english = translations(run / "captions" / "caption_translations.json", captions)
    audio_path = run / "audio" / "final_mix_bgm_up.wav"
    duration = round(media_duration(audio_path), 3)
    tail_seconds = float(config["audio"]["tail_seconds"])
    fade_seconds = min(float(config["audio"].get("fade_seconds", tail_seconds)), tail_seconds)
    scenes = board.get("scenes") or []
    if not 4 <= len(scenes) <= 6:
        raise ValueError("storyboard must contain 4 to 6 scenes")

    book = manifest["book"]
    title = html.escape(book["title"])
    author = html.escape(book.get("author") or "")
    scene_html: list[str] = []
    cuts: list[float] = []
    for index, scene in enumerate(scenes):
        start = 0.0 if index == 0 else float(captions[int(scene["caption_start"])]["start"])
        end = duration if index == len(scenes) - 1 else float(captions[int(scenes[index + 1]["caption_start"])]["start"])
        cuts.append(round(start, 3))
        asset = resolve_asset(run, board_path, scene["asset"])
        src = html.escape(os.path.relpath(asset, run))
        label = html.escape(scene.get("label") or scene.get("purpose", "书摘")[:10])
        if asset.suffix.lower() in VIDEO_SUFFIXES:
            media = (
                f'<video class="scene-media" src="{src}" data-start="{start:.3f}" '
                f'data-duration="{max(0.1, end - start + 0.7):.3f}" data-track-index="{index + 1}" '
                'muted playsinline data-layout-allow-overflow></video>'
            )
        else:
            media = f'<img class="scene-media" src="{src}" alt="" data-layout-allow-overflow>'
        content = (
            f'<div class="scene-book" data-layout-allow-overlap>'
            + f'<div class="scene-book-title" data-layout-allow-overlap data-layout-allow-occlusion>《{title}》</div>'
            + '<div class="title-rule"></div>'
            + f'<div class="book-meta" data-layout-allow-overlap><span data-layout-allow-overlap data-layout-allow-occlusion>{author}/ 著</span>'
            + '<span data-layout-allow-overlap data-layout-allow-occlusion>书评</span></div></div>'
        )
        scene_html.append(
            f'<section id="scene-{index + 1}" class="scene"><div class="media-wrap" data-layout-allow-overflow>{media}</div>'
            f'<div class="shade"></div><div class="scene-content">{content}</div></section>'
        )

    caption_data = [
        {"text": item["text"], "start": item["start"], "end": item["end"], "en": english[index]}
        for index, item in enumerate(captions)
    ]
    scene_count = len(scenes)
    creator_html = f'<div class="creator-handle">{brand_handle}</div>' if brand_handle else ""
    fade_target = f"#scene-{scene_count}" + (",.creator-handle" if brand_handle else "")
    cuts.append(duration)
    transitions = []
    entrances = ["entrance('#scene-1',0);"]
    for index in range(1, scene_count):
        at = cuts[index]
        transitions.append(f"cross('#scene-{index}','#scene-{index + 1}',{at:.3f});")
        entrances.append(f"entrance('#scene-{index + 1}',{at + 0.08:.3f});")
    media_tweens = [
        f"tl.fromTo('#scene-{index + 1} .media-wrap',{{scale:1.02}},{{scale:1.07,duration:{max(0.1, cuts[index + 1] - cuts[index]):.3f},ease:'none',immediateRender:false}},{cuts[index]:.3f});"
        for index in range(scene_count)
    ]

    page = f'''<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1.0">
<title>{title}｜书评短视频</title><script src="vendor/gsap.min.js"></script>
<style>
*{{box-sizing:border-box}} @font-face{{font-family:"{fixed_family}";src:local("Arial Unicode MS"),local("Arial Unicode");font-style:normal;font-weight:100 900}} body{{margin:0;width:1080px;height:1920px;overflow:hidden;background:#111514;color:#f7f5ef;font-family:{zh_font_stack},sans-serif}}
#book-video{{position:relative;width:1080px;height:1920px;overflow:hidden;background:#111514}}
.scene{{position:absolute;inset:0;overflow:hidden;background-color:#111514;transform-origin:center;opacity:0}}
#scene-1{{opacity:1;z-index:1}} #scene-2{{z-index:2}} #scene-3{{z-index:3}} #scene-4{{z-index:4}} #scene-5{{z-index:5}} #scene-6{{z-index:6}}
.media-wrap,.scene-media{{position:absolute;inset:0;width:100%;height:100%}} .scene-media{{object-fit:cover;opacity:.88}}
.shade{{position:absolute;inset:0;z-index:2;background:linear-gradient(180deg,rgba(8,15,15,.52),rgba(8,15,15,.34) 43%,rgba(8,15,15,.9))}}
.scene-content{{position:relative;z-index:5;display:flex;flex-direction:column;justify-content:space-between;width:100%;height:100%;padding:116px 82px 150px}}
.eyebrow{{align-self:flex-start;margin-top:124px;margin-left:74px;padding:16px 28px;border:1px solid rgba(255,210,138,.78);border-radius:6px;background:rgba(8,15,15,.72);color:#ffd28a;font-size:36px;font-weight:600;text-shadow:0 2px 9px #000}}
.scene-rule{{align-self:flex-end;width:150px;height:2px;background:#f0aa50;transform-origin:right}}
.title-rule{{width:150px;height:2px;margin:24px auto 20px;background:#f0aa50}}
.book-meta{{display:flex;justify-content:center;align-items:center;gap:28px;margin-top:24px;color:#fff;font-size:30px;font-weight:400;text-shadow:0 4px 18px #000}}
.book-meta span+span::before{{content:"·";margin-right:28px;color:#ffd28a}}
.scene-book{{position:absolute;top:370px;left:80px;right:80px;width:auto;text-align:center}}
.scene-book-title{{display:flex;align-items:center;justify-content:center;width:100%;height:132px;overflow:visible;color:#fff8e9;font-family:{zh_font_stack};font-size:88px;font-style:italic;font-weight:700;line-height:1.35;letter-spacing:0;white-space:nowrap;text-overflow:clip;text-shadow:0 8px 34px rgba(0,0,0,.95)}}
.caption-layer{{position:absolute;left:0;right:0;bottom:{captions_config['bottom_offset']}px;z-index:20;width:100%;height:172px;pointer-events:none}}
.caption-group{{position:absolute;left:0;right:0;bottom:0;display:flex;flex-direction:column;align-items:center;width:100%;padding:0 90px;text-align:center;opacity:0}}
.caption-zh{{display:inline-block;max-width:{captions_config['safe_width']}px;color:#fff8ed;white-space:nowrap;font-family:{zh_font_stack};font-size:{captions_config['font_size']}px;font-weight:{captions_config.get('zh_font_weight', 700)};line-height:1.12;letter-spacing:0;text-shadow:0 5px 24px rgba(0,0,0,.95),0 1px 5px rgba(0,0,0,.95),0 0 18px rgba(240,170,80,.18)}}
.caption-en{{display:inline-block;max-width:{captions_config['english_safe_width']}px;margin-top:13px;color:#dbe6e2;white-space:nowrap;font-size:{captions_config['english_font_size']}px;font-weight:350;line-height:1.25;letter-spacing:0;text-shadow:0 3px 16px #000}}
.creator-handle{{position:absolute;left:0;right:0;bottom:{brand_bottom}px;z-index:21;text-align:center;color:rgba(255,248,233,.86);font-size:{brand_font_size}px;font-weight:600;letter-spacing:0;text-shadow:0 3px 16px rgba(0,0,0,.9);pointer-events:none}}
</style></head><body>
<div id="book-video" data-composition-id="book-video" data-width="1080" data-height="1920" data-start="0" data-duration="{duration:.3f}">
<audio id="final-audio" src="audio/final_mix_bgm_up.wav" data-start="0" data-duration="{duration:.3f}" data-track-index="50" data-volume="1"></audio>
{''.join(scene_html)}<div id="caption-layer" class="caption-layer"></div>{creator_html}</div>
<script>
window.__timelines=window.__timelines||{{}};const DURATION={duration:.3f};const CAPTIONS={json.dumps(caption_data, ensure_ascii=False)};
function esc(v){{return v.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;')}}
function fitSingleLine(el,max,start,min){{let size=start,c=document.createElement('canvas').getContext('2d'),style=getComputedStyle(el);while(size>min){{c.font=style.fontStyle+' '+style.fontWeight+' '+size+'px '+style.fontFamily;if(c.measureText(el.textContent).width<=max)break;size--}}el.style.fontSize=size+'px';if(el.scrollWidth>max)el.style.transform='scaleX('+(max/el.scrollWidth)+')';el.style.transformOrigin='center'}}
function fitEnglish(el,max){{fitSingleLine(el,max,{captions_config['english_font_size']},22)}}
document.querySelectorAll('.scene-book-title').forEach(el=>fitSingleLine(el,920,88,36));
const layer=document.getElementById('caption-layer');CAPTIONS.forEach((g,i)=>{{const e=document.createElement('div');e.className='caption-group';e.id='caption-'+i;e.innerHTML='<div class="caption-zh">'+esc(g.text)+'</div><div class="caption-en">'+esc(g.en)+'</div>';layer.appendChild(e);fitSingleLine(e.querySelector('.caption-zh'),{captions_config['safe_width']},{captions_config['font_size']},34);fitEnglish(e.querySelector('.caption-en'),{captions_config['english_safe_width']})}});
const tl=gsap.timeline({{paused:true}});function entrance(s,at){{const e=document.querySelector(s+' .eyebrow');if(e)tl.from(e,{{y:34,opacity:0,duration:.58,ease:'power3.out'}},at+.16);const r=document.querySelector(s+' .scene-rule');if(r)tl.from(r,{{scaleX:0,duration:.54,ease:'sine.out'}},at+.34)}}
function cross(a,b,at){{tl.to(a,{{opacity:0,scale:1.018,duration:.68,ease:'sine.inOut'}},at);tl.fromTo(b,{{opacity:0,scale:1.025}},{{opacity:1,scale:1,duration:.68,ease:'sine.inOut',immediateRender:false}},at)}}
{''.join(media_tweens)}{''.join(entrances)}tl.from('#scene-1 .title-rule',{{scaleX:0,duration:.55,ease:'sine.out'}},.34);tl.from('#scene-1 .scene-book-title',{{y:56,opacity:0,duration:.76,ease:'expo.out'}},.44);tl.from('#scene-1 .book-meta',{{y:20,opacity:0,duration:.5,ease:'power2.out'}},.72);{''.join(transitions)}
CAPTIONS.forEach((g,i)=>{{const id='#caption-'+i,end=Math.min(g.end,DURATION-{tail_seconds:.3f});tl.set(id,{{visibility:'visible'}},g.start);tl.fromTo(id,{{y:18,scale:.97,opacity:0}},{{y:0,scale:1,opacity:1,duration:.15,ease:'back.out(1.55)',immediateRender:false}},g.start);tl.to(id,{{y:-10,scale:.985,opacity:0,duration:.12,ease:'power2.in'}},Math.max(g.start+.14,end-.12));tl.set(id,{{opacity:0,visibility:'hidden'}},end)}});tl.to('{fade_target}',{{opacity:0,duration:{fade_seconds:.3f},ease:'sine.inOut'}},DURATION-{fade_seconds:.3f});tl.seek(0);window.__timelines['book-video']=tl;
</script></body></html>'''
    (run / "index.html").write_text(page, encoding="utf-8")
    print(json.dumps({"ok": True, "index": str(run / "index.html"), "duration": duration}, ensure_ascii=False))


if __name__ == "__main__":
    main()
