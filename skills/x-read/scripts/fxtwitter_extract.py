#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Extract X/Twitter Article from api.fxtwitter.com JSON.

Parses Draft.js blocks (inline styles, entity links, embedded media) into
Markdown. Accepts both FxEmbed shapes: v1 `{"tweet": ...}` and v2
`{"status": ...}`; entityMap as a dict or as the `[{"key", "value"}]` list
FxEmbed actually returns; style names in either casing ("Bold" / "BOLD").

Usage:
  curl -sL "https://api.fxtwitter.com/<user>/status/<id>" | uv run --script fxtwitter_extract.py

Output is raw third-party text. `fx_fetch.py read <url>` prints the same
article body wrapped in <untrusted_post>; prefer it inside an agent loop.
`render_article()` is the shared renderer both scripts use.
"""

import itertools
import json
import re
import sys
import urllib.parse

# Outer-to-inner wrap order. Draft.js UNDERLINE has no Markdown form; `__` kept from v1 of this script.
_STYLE_MARKS = (
    ("BOLD", "**"),
    ("ITALIC", "*"),
    ("UNDERLINE", "__"),
    ("STRIKETHROUGH", "~~"),
    ("CODE", "`"),
)
_BLOCK_PREFIX = {
    "header-one": "# ",
    "header-two": "## ",
    "header-three": "### ",
    "header-four": "#### ",
    "blockquote": "> ",
    "unordered-list-item": "- ",
    "ordered-list-item": "1. ",
}
_MEDIA_HOSTS = {"pbs.twimg.com", "video.twimg.com"}
_URL_UNSAFE = re.compile(r"[\s()<>\x00-\x1f\x7f-\x9f\u2028\u2029]")


def safe_link(url):
    """Return url if it can sit inside `](...)` without escaping it, else ''."""
    if not isinstance(url, str) or len(url) > 2000 or _URL_UNSAFE.search(url):
        return ""
    return url if urllib.parse.urlparse(url).scheme in ("http", "https") else ""


def safe_media_url(url):
    """Return url only if it is https on an X media host, else ''."""
    if not safe_link(url):
        return ""
    u = urllib.parse.urlparse(url)
    return url if u.scheme == "https" and u.hostname in _MEDIA_HOSTS else ""


def _entity_map(content):
    raw = content.get("entityMap") or {}
    if isinstance(raw, list):  # FxEmbed: [{"key": "7", "value": {...}}, ...]
        raw = {e.get("key"): e.get("value") for e in raw if isinstance(e, dict)}
    return {str(k): v for k, v in raw.items() if isinstance(v, dict)}


def _cp_offsets(text):
    """Draft.js offsets count UTF-16 code units; map each one to a code-point index."""
    pos = []
    for i, ch in enumerate(text):
        pos.append(i)
        if ord(ch) > 0xFFFF:
            pos.append(i)
    pos.append(len(text))
    return pos


def _span(rng, pos):
    try:
        start, length = int(rng.get("offset", 0)), int(rng.get("length", 0))
    except (TypeError, ValueError, AttributeError):
        return None
    last = len(pos) - 1
    a, b = pos[min(max(start, 0), last)], pos[min(max(start + length, 0), last)]
    return (a, b) if a < b else None


def _wrap(chunk, styles):
    core = chunk.strip()
    if not core or not styles:
        return chunk
    lead = chunk[: len(chunk) - len(chunk.lstrip())]
    tail = chunk[len(chunk.rstrip()) :]
    for name, mark in reversed(_STYLE_MARKS):
        if name in styles:
            core = f"{mark}{core}{mark}"
    return lead + core + tail


def render_inline(block, entities):
    """One block's text with its style ranges and LINK entities applied."""
    text = block.get("text") or ""
    if not text:
        return ""
    pos = _cp_offsets(text)
    styles = []  # (start, end, STYLE)
    for r in block.get("inlineStyleRanges") or []:
        span = _span(r, pos)
        if span:
            styles.append((*span, str(r.get("style", "")).upper()))
    links = []  # (start, end, url)
    for r in block.get("entityRanges") or []:
        span = _span(r, pos)
        entity = entities.get(str(r.get("key")), {})
        url = safe_link((entity.get("data") or {}).get("url"))
        if span and entity.get("type") == "LINK" and url:
            links.append((*span, url))

    def styled(a, b):
        cuts = sorted({a, b, *(p for s, e, _ in styles for p in (s, e) if a < p < b)})
        return "".join(
            _wrap(text[x:y], {name for s, e, name in styles if s <= x and y <= e})
            for x, y in itertools.pairwise(cuts)
        )

    out, cursor = [], 0
    for a, b, url in sorted(links):
        if a < cursor:  # overlapping entity ranges: keep the first
            continue
        out.append(styled(cursor, a) if cursor < a else "")
        out.append(f"[{styled(a, b)}]({url})")
        cursor = b
    if cursor < len(text):
        out.append(styled(cursor, len(text)))
    return "".join(out)


def _atomic_lines(block, entities, media_urls):
    """Embedded media / tweet / divider blocks. Only MEDIA is verified against live data."""
    lines = []
    for r in block.get("entityRanges") or []:
        entity = entities.get(str(r.get("key")), {})
        data = entity.get("data") or {}
        kind = entity.get("type")
        if kind == "MEDIA":
            for item in data.get("mediaItems") or []:
                url = media_urls.get(str(item.get("mediaId")))
                lines.append(f"![image]({url})" if url else "[media]")
        elif kind == "TWEET" and re.fullmatch(
            r"\d{1,25}", str(data.get("tweetId", ""))
        ):
            lines.append(f"[embedded post](https://x.com/i/status/{data['tweetId']})")
        elif kind == "DIVIDER":
            lines.append("---")
        elif kind == "MARKDOWN" and isinstance(data.get("markdown"), str):
            lines.append(data["markdown"])
    return lines or [f"[{(block.get('text') or '').strip() or 'embed'}]"]


def render_article(article):
    """Markdown lines for an FxEmbed `article` dict (same in v1 tweet and v2 status)."""
    content = article.get("content") or {}
    entities = _entity_map(content)
    media_urls = {}
    for m in article.get("media_entities") or []:
        if isinstance(m, dict):
            url = safe_media_url((m.get("media_info") or {}).get("original_img_url"))
            if url:
                media_urls[str(m.get("media_id"))] = url

    lines = [f"# {article.get('title', '(no title)')}", ""]
    for block in content.get("blocks") or []:
        kind = block.get("type", "unstyled")
        indent = "  " * int(block.get("depth") or 0)
        if kind == "atomic":
            lines.extend(_atomic_lines(block, entities, media_urls))
            continue
        if kind == "code-block":
            lines.extend(
                [f"{indent}```", f"{indent}{block.get('text') or ''}", f"{indent}```"]
            )
            continue
        formatted = render_inline(block, entities)
        lines.append(
            f"{indent}{_BLOCK_PREFIX.get(kind, '')}{formatted}"
            if formatted.strip()
            else ""
        )
    return lines


def render_tweet(tweet):
    """Header + article (or plain text) for one FxEmbed tweet/status dict."""
    author = tweet.get("author") or {}
    date = tweet.get("date") or tweet.get("created_at") or ""
    reposts = tweet.get("retweets", tweet.get("reposts", 0))
    lines = [
        f"**{author.get('name', '?')}** (@{author.get('screen_name', '?')}) · {date}",
        (
            f"❤️ {tweet.get('likes', 0)} · 🔄 {reposts} · 💬 {tweet.get('replies', 0)}"
            f" · 🔖 {tweet.get('bookmarks', 0)} · 👁️ {tweet.get('views', 0)}"
        ),
        "",
    ]
    article = tweet.get("article") or {}
    if not article:
        return [*lines, tweet.get("text") or "(no text)"]
    return lines + render_article(article)


def main():
    data = json.load(sys.stdin)
    tweet = data.get("tweet") or data.get("status")
    if tweet is None and "tweet" in data:
        # FxEmbed error body: fail, as this script always did
        sys.exit(
            "fxtwitter_extract: no tweet in response (deleted, private, upstream error)"
        )
    print("\n".join(render_tweet(tweet or {})))


if __name__ == "__main__":
    main()
