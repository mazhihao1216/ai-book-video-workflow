#!/usr/bin/env python3
"""Fetch and compact the fixed WeRead evidence chain for one book-video run."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.request
from pathlib import Path

from workflow_state import atomic_json, update_progress


TRANSIENT_HTTP_CODES = {407, 408, 425, 429, 500, 502, 503, 504}


class WeReadRequestError(RuntimeError):
    """A request failure whose retryability is safe to expose to the workflow."""

    def __init__(self, message: str, *, retryable: bool) -> None:
        super().__init__(message)
        self.retryable = retryable


def normalize(value: object) -> str:
    text = unicodedata.normalize("NFKC", str(value or "")).lower()
    return re.sub(r"[\s《》〈〉「」『』【】\[\]（）()·:：,，.。_-]+", "", text)


def unwrap(payload: dict) -> dict:
    if isinstance(payload.get("data"), dict):
        return payload["data"]
    return payload


def request_routes(config: dict) -> list[tuple[str, urllib.request.OpenerDirector]]:
    routes = [("system-network", urllib.request.build_opener())]
    if config.get("direct_fallback", True):
        # ProxyHandler({}) is required on macOS: clearing proxy environment
        # variables does not bypass proxies loaded from System Configuration.
        routes.append(("proxy-free-direct", urllib.request.build_opener(urllib.request.ProxyHandler({}))))
    return routes


def api(config: dict, api_key: str, api_name: str, **params: object) -> dict:
    body = {"api_name": api_name, **params, "skill_version": config["skill_version"]}
    encoded = json.dumps(body, ensure_ascii=False).encode("utf-8")
    routes = request_routes(config)
    attempts = max(len(routes), int(config.get("request_attempts", 3)))
    backoff = max(0.0, float(config.get("retry_backoff_seconds", 0.5)))
    last_error: WeReadRequestError | None = None

    for attempt in range(attempts):
        route_name, opener = routes[min(attempt, len(routes) - 1)]
        request = urllib.request.Request(
            config["gateway"],
            data=encoded,
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            method="POST",
        )
        try:
            with opener.open(request, timeout=float(config["request_timeout_seconds"])) as response:
                payload = json.loads(response.read().decode("utf-8"))
            break
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", errors="replace")[:500]
            retryable = error.code in TRANSIENT_HTTP_CODES
            last_error = WeReadRequestError(
                f"WeRead {api_name} via {route_name} HTTP {error.code}: {detail}",
                retryable=retryable,
            )
            if not retryable:
                raise last_error from error
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as error:
            last_error = WeReadRequestError(
                f"WeRead {api_name} via {route_name} transport failed: {error}",
                retryable=True,
            )

        if attempt + 1 < attempts:
            next_route = routes[min(attempt + 1, len(routes) - 1)][0]
            if next_route == route_name and backoff:
                time.sleep(backoff * (attempt + 1))
    else:
        raise last_error or WeReadRequestError(
            f"WeRead {api_name} request failed without a response", retryable=True
        )

    upgrade = payload.get("upgrade_info") or unwrap(payload).get("upgrade_info")
    if upgrade:
        raise RuntimeError(str(upgrade.get("message") if isinstance(upgrade, dict) else upgrade))
    errcode = payload.get("errcode")
    if errcode not in (None, 0):
        raise RuntimeError(f"WeRead {api_name} error {errcode}: {payload.get('errmsg') or payload.get('message') or ''}")
    return unwrap(payload)


def flatten_books(search: dict) -> list[dict]:
    books: list[dict] = []
    for group in search.get("results") or []:
        for item in group.get("books") or []:
            info = item.get("bookInfo") or item.get("book") or {}
            if info.get("bookId"):
                books.append({**info, **{key: item.get(key) for key in ("readingCount", "newRating", "newRatingCount")}})
    return books


def select_book(candidates: list[dict], title: str, author: str) -> tuple[dict, str]:
    wanted_title, wanted_author = normalize(title), normalize(author)
    ranked: list[tuple[int, int, int, dict]] = []
    for candidate in candidates:
        actual_title = normalize(candidate.get("title"))
        actual_author = normalize(candidate.get("author"))
        exact_title = actual_title == wanted_title
        compatible_title = exact_title or wanted_title in actual_title or actual_title in wanted_title
        author_match = not wanted_author or wanted_author in actual_author or actual_author in wanted_author
        if not compatible_title or not author_match:
            continue
        score = (100 if exact_title else 50) + (40 if wanted_author and actual_author == wanted_author else 20 if wanted_author else 0)
        ranked.append((score, int(candidate.get("newRatingCount") or 0), int(candidate.get("readingCount") or 0), candidate))
    if not ranked:
        summary = [{"title": item.get("title"), "author": item.get("author"), "bookId": item.get("bookId")} for item in candidates[:8]]
        raise ValueError(f"no deterministic WeRead match for {title}/{author}: {json.dumps(summary, ensure_ascii=False)}")
    ranked.sort(key=lambda item: (item[0], item[1], item[2]), reverse=True)
    selected = ranked[0][3]
    method = "exact-title-author" if ranked[0][0] >= 140 else "compatible-title-author"
    return selected, method


def compact_highlights(payload: dict, limit: int) -> list[dict]:
    chapters = {str(item.get("chapterUid")): item.get("title") for item in payload.get("chapters") or []}
    items = sorted(payload.get("items") or [], key=lambda item: int(item.get("totalCount") or 0), reverse=True)
    result = []
    for item in items:
        text = str(item.get("markText") or "").strip()
        if text:
            result.append({"text": text, "bookmark_count": int(item.get("totalCount") or 0), "chapter": chapters.get(str(item.get("chapterUid")), "")})
        if len(result) >= limit:
            break
    return result


def compact_reviews(payload: dict, limit: int) -> list[dict]:
    result = []
    for item in payload.get("reviews") or []:
        outer = item.get("review") or {}
        review = outer.get("review") if isinstance(outer.get("review"), dict) else outer
        content = str(review.get("content") or "").strip()
        if not content:
            continue
        author = review.get("author") or {}
        result.append({"content": content[:600], "star": review.get("star"), "reader": author.get("name", "")})
        if len(result) >= limit:
            break
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", type=Path, default=Path.cwd())
    args = parser.parse_args()
    run = args.run_dir.resolve()
    stage = "weread-search"
    recovery_command = f'python scripts/book_video.py research --run-dir "{run}"'
    try:
        api_key = os.environ.get("WEREAD_API_KEY", "").strip()
        if not api_key:
            raise RuntimeError("WEREAD_API_KEY is not set")
        config = json.loads((run / "notes" / "effective_config.json").read_text(encoding="utf-8"))
        weread = config["weread"]
        manifest = json.loads((run / "notes" / "run_manifest.json").read_text(encoding="utf-8"))
        title = manifest["book"]["title"]
        author = manifest["book"].get("author", "")

        update_progress(run, current=stage, error=None, failed_at_stage=None, retryable=False, recovery_command=None)
        search = api(weread, api_key, "/store/search", keyword=title, scope=10)
        selected, method = select_book(flatten_books(search), title, author)
        book_id = str(selected["bookId"])
        stage = "weread-evidence"
        update_progress(run, current=stage, error=None)
        info = api(weread, api_key, "/book/info", bookId=book_id)
        highlights_raw = api(weread, api_key, "/book/bestbookmarks", bookId=book_id, chapterUid=0, synckey=0)
        reviews_raw = api(
            weread, api_key, "/review/list", bookId=book_id, reviewListType=0,
            count=int(weread["review_request_count"]), maxIdx=0, synckey=0,
        )
        highlights = compact_highlights(highlights_raw, int(weread["highlight_limit"]))
        reviews = compact_reviews(reviews_raw, int(weread["review_limit"]))
        if not highlights or not reviews:
            raise RuntimeError(f"insufficient WeRead evidence: highlights={len(highlights)}, reviews={len(reviews)}")
        book = {
            key: info.get(key, selected.get(key))
            for key in ("bookId", "title", "author", "translator", "intro", "category", "publisher", "publishTime", "isbn", "wordCount", "newRating", "newRatingCount", "deepLink")
            if info.get(key, selected.get(key)) not in (None, "")
        }
        research = {
            "source": "WeRead",
            "book": book,
            "facts": [{key: book[key]} for key in ("category", "publisher", "publishTime", "isbn", "wordCount", "newRating") if key in book],
            "representative_highlights": highlights,
            "reader_reviews": reviews,
            "recurring_review_feedback": [],
            "source_receipt": {"bookId": book_id, "selection_method": method, "skill_version": weread["skill_version"]},
        }
        atomic_json(run / "research" / "research.json", research)
        package_path = run / "content_package.json"
        if not package_path.exists():
            atomic_json(package_path, {
                "angle": "",
                "review_themes": [],
                "narration_body": "",
                "scenes": [],
                "publish_copy": "",
                "cover_hook": "",
            })
        update_progress(
            run, completed="research-evidence", current="content-creation", error=None,
            failed_at_stage=None, retryable=False, recovery_command=None,
        )
        print(json.dumps({"ok": True, "book": {"bookId": book_id, "title": book.get("title"), "author": book.get("author")}, "highlights": len(highlights), "reviews": len(reviews), "output": str(run / "research" / "research.json")}, ensure_ascii=False))
    except Exception as error:
        retryable = isinstance(error, WeReadRequestError) and error.retryable
        update_progress(
            run, current="research-failed", error=str(error), failed_at_stage=stage,
            retryable=retryable, recovery_command=recovery_command if retryable else None,
        )
        print(json.dumps({
            "ok": False,
            "state": "research-retryable" if retryable else "research-failed",
            "error": str(error),
            "retryable": retryable,
            "next_action": recovery_command if retryable else "inspect the research error",
        }, ensure_ascii=False), file=sys.stderr)
        raise SystemExit(2 if retryable else 1)


if __name__ == "__main__":
    main()
