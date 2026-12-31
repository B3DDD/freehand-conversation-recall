"""Full-text recall across past Freehand sessions: local, read-only, no model calls.

The web interface (`/api/recall`) calls into this module.  It indexes the whole
conversation history: the person's messages, the model's replies, its reasoning
(thinking), the commands it ran, and their output.  Rewound turns are removed.
The journal (`log/journal.jsonl`) is authoritative; `transcript.json` is a
fallback.  A derived index is cached under
``$FREEHAND_HOME/storages/conversation-recall/index.v1.json`` and rebuilt
incrementally from file sizes and mtimes.
"""
from __future__ import annotations

import datetime as _dt
import json
import math
import os
import re
import time
import unicodedata
from pathlib import Path
from typing import Any, Iterator

EXTRACT_VERSION = 2
CACHE_SCHEMA = 2
MAX_QUERY_CHARS = 200
DEFAULT_LIMIT = 30
MAX_LIMIT = 200
DEFAULT_THRESHOLD = 0.32
SNIPPET_LENGTH = 176
MAX_SNIPPETS_PER_RESULT = 3
MAX_OUTPUT_CHARS = 24000        # per tool output stored in the index
MAX_REASONING_CHARS = 8000      # per reasoning block stored in the index

ZERO_WIDTH_RE = re.compile("[\u200b-\u200d\u2060\ufeff]")
WHITESPACE_RE = re.compile(r"\s+")
HAN_RUN_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]+")
WORD_RUN_RE = re.compile(r"[^\W_]+", re.UNICODE)

_CN_STOP_PHRASES = [
    "帮我找一下", "帮我找", "帮我搜", "帮我查", "帮我", "我想找", "我想", "我要", "想要",
    "我找", "找一下", "查一下", "搜一下", "找找", "麻烦", "协助",
    "对话记录", "聊天记录", "对话", "聊天", "记录", "内容", "东西", "事情", "问题",
    "这个", "那个", "这些", "那些", "一个", "一下", "之前", "以前", "刚才", "过去", "曾经",
    "关于", "有关", "对于", "里面", "之中", "如何", "怎么", "怎样", "什么", "为什么",
    "哪些", "哪里", "哪个", "有没有", "是否", "可以", "能不能",
]
_CN_STOP_CHARS = set("的地得了着过吗呢吧啊呀哦和与及或我你他她它这那")
_EN_STOP_WORDS = {
    "a", "an", "the", "and", "or", "of", "to", "for", "in", "on", "with", "about", "how", "what",
    "where", "which", "who", "please", "find", "search", "my", "me", "i", "we", "our", "that", "this",
}
_EN_STOP_RE = re.compile(r"\b(?:" + "|".join(sorted(_EN_STOP_WORDS, key=len, reverse=True)) + r")\b")


# --------------------------------------------------------------------------- text helpers

def normalize_text(value: Any) -> str:
    s = "" if value is None else str(value)
    s = unicodedata.normalize("NFKC", s).lower()
    s = ZERO_WIDTH_RE.sub("", s)
    return WHITESPACE_RE.sub(" ", s).strip()


def compact_text(normalized: str) -> str:
    out = []
    for ch in normalized:
        if ch.isspace():
            continue
        cat = unicodedata.category(ch)
        if cat[0] in ("P", "S"):
            continue
        out.append(ch)
    return "".join(out)


def clean_query_words(normalized: str) -> str:
    if not normalized:
        return normalized
    s = re.sub(r"(?:那次|这次|上次|下次)(?=的|那个|这个)", " ", normalized)
    for phrase in sorted(_CN_STOP_PHRASES, key=len, reverse=True):
        if phrase in s:
            s = s.replace(phrase, " ")
    s = _EN_STOP_RE.sub(" ", s)
    s = WHITESPACE_RE.sub(" ", s).strip()
    s = "".join(" " if ch in _CN_STOP_CHARS else ch for ch in s)
    s = WHITESPACE_RE.sub(" ", s).strip()
    protected = ("做法", "做人", "做事", "做梦", "做工", "作业", "作文", "作用", "想法", "想象",
                 "想到", "想要", "要点", "要素", "要求", "重要", "请求", "请教", "帮助", "帮忙", "找寻")
    pieces = []
    for run in re.split(r"(\s+)", s):
        if run.strip() and HAN_RUN_RE.fullmatch(run) and len(run) > 1 and run[0] in "做弄搞找请帮想要" \
                and not run.startswith(protected):
            run = run[1:]
        pieces.append(run)
    return WHITESPACE_RE.sub(" ", "".join(pieces)).strip()


def build_query(raw_query: str) -> dict[str, Any]:
    raw_normalized = normalize_text(raw_query)
    exceeded = len(raw_normalized) > MAX_QUERY_CHARS
    normalized = raw_normalized[:MAX_QUERY_CHARS]
    cleaned = clean_query_words(normalized)
    if cleaned:
        normalized = cleaned
    compact = compact_text(normalized)

    features: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()

    def add(kind: str, text: str, base: float) -> None:
        if not text:
            return
        key = (kind, text)
        if key in seen:
            return
        seen.add(key)
        features.append({"kind": kind, "text": text, "base": base})

    for run in HAN_RUN_RE.findall(normalized):
        if len(run) == 1:
            add("char", run, 0.8)
        else:
            for i in range(len(run) - 1):
                add("bigram", run[i:i + 2], 1.0)

    non_han = HAN_RUN_RE.sub(" ", normalized)
    for word in WORD_RUN_RE.findall(non_han):
        if len(word) == 1:
            add("char", word, 0.8)
        else:
            add("word", word, 1.0)
            if len(word) >= 4:
                for i in range(len(word) - 2):
                    add("gram3", word[i:i + 3], 0.35)

    if not features and compact:
        for ch in compact:
            add("char", ch, 0.7)

    chars: list[str] = []
    for ch in compact:
        if ch not in chars:
            chars.append(ch)

    return {
        "original": str(raw_query or "").strip(),
        "normalized": normalized,
        "compact": compact,
        "chars": chars,
        "features": features,
        "truncated": exceeded,
    }


def count_character_coverage(chars: list[str], haystack: str) -> float:
    if not chars:
        return 0.0
    return sum(1 for ch in chars if ch in haystack) / len(chars)


def count_ordered(chars: list[str], compact_haystack: str) -> float:
    if not chars:
        return 0.0
    position = 0
    matched = 0
    for ch in chars:
        index = compact_haystack.find(ch, position)
        if index < 0:
            continue
        matched += 1
        position = index + len(ch)
    return matched / len(chars)


# --------------------------------------------------------------------------- session extraction

def _strip_context_prefix(text: str) -> str:
    if text.startswith("<context>"):
        if "</context>" in text:
            return text.split("</context>", 1)[1].strip()
        return ""
    return text.strip()


def _clip(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit]


def _tool_call_text(ev: dict[str, Any]) -> str:
    tool = str(ev.get("tool") or "tool").strip() or "tool"
    raw = ev.get("args") or ""
    args: Any = None
    if isinstance(raw, str):
        try:
            args = json.loads(raw) if raw.strip() else None
        except ValueError:
            args = None
    elif isinstance(raw, dict):
        args = raw
    parts: list[str] = []
    if isinstance(args, dict):
        desc = args.get("description")
        if isinstance(desc, str) and desc.strip():
            parts.append(desc.strip())
        cmd = args.get("command")
        if isinstance(cmd, str) and cmd.strip():
            parts.append(cmd.strip())
        else:
            rest = {k: v for k, v in args.items() if k != "description"}
            if rest:
                parts.append(json.dumps(rest, ensure_ascii=False))
    elif isinstance(raw, str) and raw.strip():
        parts.append(raw.strip())
    body = "\n".join(parts).strip()
    return (tool + ": " + body) if body else tool


def _tool_output_text(ev: dict[str, Any], session_dir: Path) -> str:
    text = ""
    out = ev.get("output")
    if isinstance(out, str) and out.strip():
        p = Path(out)
        if not p.is_absolute():
            p = session_dir / p
        try:
            text = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            text = ""
        # A bash output file starts with "$ command\n"; keep only the output.
        if text.startswith("$ "):
            nl = text.find("\n")
            if nl >= 0:
                text = text[nl + 1:]
    if not text:
        inline = ev.get("text")
        if isinstance(inline, str):
            text = inline
    return _clip(text.strip(), MAX_OUTPUT_CHARS)


def extract_from_journal(path: Path, session_dir: Path | None = None) -> list[dict[str, Any]]:
    """Visible history from log/journal.jsonl: user, assistant, thinking, tool calls and outputs."""
    session_dir = session_dir or Path(path).parent.parent
    entries: list[dict[str, Any]] = []
    starts: list[int] = []
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as stream:
            for raw in stream:
                raw = raw.strip()
                if not raw:
                    continue
                try:
                    ev = json.loads(raw)
                except ValueError:
                    continue
                if not isinstance(ev, dict):
                    continue
                kind = ev.get("kind")
                if kind == "user":
                    if not ev.get("queued") and not ev.get("context_only"):
                        starts.append(len(entries))
                    entries.append({
                        "role": "context" if ev.get("context_only") else "user",
                        "text": _strip_context_prefix(str(ev.get("text") or "")),
                        "time": float(ev.get("ts") or 0),
                    })
                elif kind == "assistant":
                    text = str(ev.get("text") or "").strip()
                    if text:
                        entries.append({"role": "assistant", "text": text, "time": float(ev.get("ts") or 0)})
                elif kind == "reasoning":
                    text = str(ev.get("text") or "").strip()
                    if text:
                        entries.append({"role": "thinking", "text": _clip(text, MAX_REASONING_CHARS),
                                        "time": float(ev.get("ts") or 0)})
                elif kind == "tool_call":
                    entries.append({"role": "tool", "text": _tool_call_text(ev), "time": float(ev.get("ts") or 0)})
                elif kind == "tool_result":
                    text = _tool_output_text(ev, session_dir)
                    if text:
                        entries.append({"role": "output", "text": text, "time": float(ev.get("ts") or 0)})
                elif kind == "rewind":
                    count = max(0, int(ev.get("users") or 0))
                    if count < len(starts):
                        del entries[starts[count]:]
                        del starts[count:]
    except OSError:
        return []
    messages: list[dict[str, Any]] = []
    seq = 0
    for entry in entries:
        text = entry["text"]
        if not text or text.startswith("[harness]"):
            continue
        messages.append({"role": entry["role"], "seq": seq, "time": entry["time"], "text": text})
        seq += 1
    return messages


def _block_texts(content: Any) -> list[tuple[str, str]]:
    """(role-hint, text) parts from a transcript content field (string or block list)."""
    if isinstance(content, str):
        return [("text", content)]
    if not isinstance(content, list):
        return []
    parts: list[tuple[str, str]] = []
    for block in content:
        if not isinstance(block, dict):
            continue
        btype = block.get("type")
        text = block.get("text")
        if btype in ("tool_use", "function_call"):
            name = str(block.get("name") or "tool")
            inp = block.get("input") or block.get("arguments") or {}
            if isinstance(inp, dict):
                desc = inp.get("description")
                cmd = inp.get("command")
                body = (str(desc).strip() if isinstance(desc, str) and desc.strip() else "")
                if isinstance(cmd, str) and cmd.strip():
                    body = (body + "\n" + cmd.strip()).strip()
                if not body:
                    body = json.dumps(inp, ensure_ascii=False)
            else:
                body = str(inp)
            parts.append(("tool", (name + ": " + body) if body else name))
        elif btype in ("tool_result", "function_call_output"):
            inner = block.get("content")
            texts = []
            if isinstance(inner, str):
                texts.append(inner)
            elif isinstance(inner, list):
                for c in inner:
                    if isinstance(c, dict) and isinstance(c.get("text"), str):
                        texts.append(c["text"])
            if texts:
                parts.append(("output", "\n".join(texts)))
        elif btype in ("image", "input_image"):
            continue
        elif isinstance(text, str):
            parts.append(("text", text))
    return parts


def extract_from_transcript(path: Path) -> list[dict[str, Any]]:
    """Fallback: visible history from transcript.json when no journal is available."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8", errors="replace"))
    except (OSError, ValueError):
        return []
    items = data.get("items") if isinstance(data, dict) else data
    if not isinstance(items, list):
        return []
    messages: list[dict[str, Any]] = []
    seq = 0

    def push(role: str, text: str, item: dict[str, Any]) -> None:
        nonlocal seq
        text = text.strip()
        if role in ("thinking", "tool", "output"):
            text = _clip(text, MAX_REASONING_CHARS if role == "thinking" else MAX_OUTPUT_CHARS)
        if not text or text.startswith("[harness]"):
            return
        try:
            ts = float(item.get("ts") or item.get("time") or 0)
        except (TypeError, ValueError):
            ts = 0.0
        messages.append({"role": role, "seq": seq, "time": ts, "text": text})
        seq += 1

    for item in items:
        if not isinstance(item, dict):
            continue
        role = item.get("role")
        if role == "user":
            for kind, text in _block_texts(item.get("content")):
                if kind == "text":
                    push("user", _strip_context_prefix(text), item)
                elif kind == "output":
                    push("output", text, item)
                elif kind == "tool":
                    push("tool", text, item)
        elif role == "assistant":
            reasoning = item.get("reasoning_content")
            if isinstance(reasoning, str) and reasoning.strip():
                push("thinking", reasoning, item)
            for kind, text in _block_texts(item.get("content")):
                if kind == "text":
                    push("assistant", text, item)
                elif kind == "tool":
                    push("tool", text, item)
                elif kind == "output":
                    push("output", text, item)
            for call in item.get("tool_calls") or []:
                if isinstance(call, dict):
                    fn = call.get("function") or {}
                    name = str(fn.get("name") or call.get("name") or "tool")
                    args = fn.get("arguments") if isinstance(fn, dict) else call.get("arguments")
                    push("tool", (name + ": " + str(args or "")).strip(), item)
        elif role == "tool":
            for kind, text in _block_texts(item.get("content")):
                push("output", text, item)
        elif role == "system":
            continue
    return messages


def _parse_iso(value: Any) -> float | None:
    if not isinstance(value, str) or not value.strip():
        return None
    s = value.strip()
    for fmt in ("%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%S.%f%z", "%Y-%m-%dT%H:%M:%S"):
        try:
            return _dt.datetime.strptime(s, fmt).timestamp()
        except ValueError:
            continue
    try:
        return _dt.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _session_signature(directory: Path) -> str:
    parts = []
    for rel in ("session.json", "log/journal.jsonl", "transcript.json"):
        p = directory / rel
        try:
            st = p.stat()
            parts.append(f"{rel}:{st.st_size}:{st.st_mtime_ns}")
        except OSError:
            parts.append(f"{rel}:-")
    return "|".join(parts)


def extract_session(directory: Path, trash: bool = False) -> dict[str, Any]:
    meta: dict[str, Any] = {}
    try:
        meta = json.loads((directory / "session.json").read_text(encoding="utf-8", errors="replace"))
        if not isinstance(meta, dict):
            meta = {}
    except (OSError, ValueError):
        meta = {}
    journal = directory / "log" / "journal.jsonl"
    messages = extract_from_journal(journal, directory) if journal.is_file() else []
    if not messages:
        transcript = directory / "transcript.json"
        if transcript.is_file():
            messages = extract_from_transcript(transcript)

    title = (meta.get("title") or "").strip() if isinstance(meta.get("title"), str) else ""
    if not title:
        for message in messages:
            if message["role"] == "user":
                first = WHITESPACE_RE.sub(" ", message["text"]).strip()
                if first:
                    title = first[:60] + ("…" if len(first) > 60 else "")
                    break
    if not title:
        title = "untitled"

    created_raw = meta.get("created")
    created_ts = _parse_iso(created_raw) if isinstance(created_raw, str) else None
    updated_ts = 0.0
    for rel in ("session.json", "log/journal.jsonl", "transcript.json"):
        try:
            updated_ts = max(updated_ts, (directory / rel).stat().st_mtime)
        except OSError:
            pass
    if created_ts is None:
        created_ts = updated_ts

    return {
        "extract_version": EXTRACT_VERSION,
        "signature": _session_signature(directory),
        "id": str(meta.get("id") or directory.name),
        "title": title,
        "cwd": str(meta.get("cwd") or ""),
        "project": meta.get("project"),
        "created": created_raw if isinstance(created_raw, str) else "",
        "created_ts": created_ts,
        "updated_ts": updated_ts,
        "trash": bool(trash),
        "messages": messages,
    }


# --------------------------------------------------------------------------- index & cache

def cache_file(home: Path) -> Path:
    return home / "storages" / "conversation-recall" / "index.v1.json"


def _load_cache(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    if data.get("schema") != CACHE_SCHEMA or data.get("extract_version") != EXTRACT_VERSION:
        return {}
    sessions = data.get("sessions")
    return sessions if isinstance(sessions, dict) else {}


def _save_cache(path: Path, sessions: dict[str, Any]) -> None:
    payload = {"schema": CACHE_SCHEMA, "extract_version": EXTRACT_VERSION, "built_at": time.time(), "sessions": sessions}
    tmp = path.with_name(path.name + f".{os.getpid()}.tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(tmp, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, ensure_ascii=False)
        os.replace(tmp, path)
    except OSError:
        try:
            tmp.unlink()
        except OSError:
            pass


def _iter_session_dirs(home: Path, include_trash: bool) -> Iterator[tuple[str, Path]]:
    roots = [("sessions", home / "sessions")]
    if include_trash:
        roots.append(("trash", home / "trash"))
    for label, root in roots:
        try:
            children = sorted(root.iterdir(), key=lambda p: p.name)
        except OSError:
            continue
        for d in children:
            if not d.is_dir():
                continue
            if not ((d / "session.json").is_file() or (d / "log" / "journal.jsonl").is_file()
                    or (d / "transcript.json").is_file()):
                continue
            yield label, d


def build_index(home: Path, include_trash: bool = False, use_cache: bool = True, force: bool = False
                ) -> tuple[dict[str, Any], bool, Path]:
    path = cache_file(home)
    cached = {} if (not use_cache or force) else _load_cache(path)
    sessions: dict[str, Any] = {}
    changed = False
    for label, directory in _iter_session_dirs(home, include_trash):
        key = label + "/" + directory.name
        signature = _session_signature(directory)
        entry = cached.get(key)
        if not isinstance(entry, dict) or entry.get("extract_version") != EXTRACT_VERSION \
                or entry.get("signature") != signature:
            entry = extract_session(directory, trash=(label == "trash"))
            changed = True
        sessions[key] = entry
    for key in cached:
        if key not in sessions:
            changed = True
    if use_cache and changed:
        _save_cache(path, sessions)
    return sessions, changed, path


def _epoch_to_local(ts: Any) -> str:
    if not ts:
        return ""
    try:
        return time.strftime("%Y-%m-%d %H:%M", time.localtime(float(ts)))
    except (OverflowError, ValueError, OSError):
        return ""


# --------------------------------------------------------------------------- search

def prepare_document(doc: dict[str, Any]) -> dict[str, Any]:
    parts = [doc.get("title") or ""]
    for message in doc.get("messages") or []:
        parts.append(message.get("text") or "")
    haystack = normalize_text("\n".join(parts))
    doc["_haystack"] = haystack
    doc["_compact"] = compact_text(haystack)
    doc["_title_norm"] = normalize_text(doc.get("title") or "")
    return doc


def _merge_highlights(ranges: list[list[int]]) -> list[list[int]]:
    if not ranges:
        return []
    ranges = sorted(ranges, key=lambda r: (r[0], r[1]))
    merged: list[list[int]] = []
    for start, end in ranges:
        if end <= start:
            continue
        if merged and start <= merged[-1][1]:
            if end > merged[-1][1]:
                merged[-1][1] = end
        else:
            merged.append([start, end])
    return merged


def _gather_ranges(haystack: str, terms: list[str]) -> list[list[int]]:
    ranges: list[list[int]] = []
    for term in terms:
        if not term:
            continue
        pos = 0
        seen = 0
        while seen < 24:
            index = haystack.find(term, pos)
            if index < 0:
                break
            ranges.append([index, index + len(term)])
            pos = index + max(1, len(term))
            seen += 1
    return ranges


def make_snippet(message: dict[str, Any], features: list[dict[str, Any]]) -> dict[str, Any] | None:
    display = WHITESPACE_RE.sub(" ", str(message.get("text") or "")).strip()
    if not display:
        return None
    lower = display.lower()
    center = 0
    for feature in sorted(features, key=lambda f: f.get("weight", f.get("base", 0)), reverse=True):
        idx = lower.find(feature["text"])
        if idx >= 0:
            center = idx
            break

    total = len(display)
    start = 0
    end = total
    if total > SNIPPET_LENGTH:
        start = max(0, min(total - SNIPPET_LENGTH, center - SNIPPET_LENGTH // 2))
        end = start + SNIPPET_LENGTH
    snippet = display[start:end]
    lower_snippet = snippet.lower()
    multi = [f for f in features if f["kind"] != "char"]
    terms: list[str] = []
    for f in (multi or features):
        if f["text"] not in terms:
            terms.append(f["text"])
    highlights = _merge_highlights(_gather_ranges(lower_snippet, terms))
    prefix = "…" if start > 0 else ""
    suffix = "…" if end < total else ""
    if prefix:
        highlights = [[a + len(prefix), b + len(prefix)] for a, b in highlights]
    snippet = prefix + snippet + suffix
    return {
        "role": message.get("role") or "user",
        "seq": int(message.get("seq") or 0),
        "time": float(message.get("time") or 0),
        "text": snippet,
        "highlights": highlights,
    }


def score_candidates(docs: list[dict[str, Any]], raw_query: str, threshold: float
                     ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    query = build_query(raw_query)
    if not query["compact"] or not query["features"] or not docs:
        return query, []
    prepared = [prepare_document(dict(doc)) for doc in docs]
    count = len(prepared)
    for feature in query["features"]:
        df = sum(1 for doc in prepared if feature["text"] in doc["_haystack"])
        weight = 1.0 + math.log(1.0 + (count + 1) / (df + 1))
        feature["df"] = df
        feature["weight"] = weight * feature["base"]
    total_weight = sum(f["weight"] for f in query["features"])
    if not total_weight > 0:
        return query, []

    candidates: list[dict[str, Any]] = []
    for doc in prepared:
        matched_weight = 0.0
        title_weight = 0.0
        matched_count = 0
        for feature in query["features"]:
            if feature["text"] not in doc["_haystack"]:
                continue
            matched_weight += feature["weight"]
            matched_count += 1
            if feature["text"] in doc["_title_norm"]:
                title_weight += feature["weight"]
        if matched_count == 0:
            continue
        feature_coverage = min(1.0, matched_weight / total_weight)
        char_coverage = count_character_coverage(query["chars"], doc["_haystack"])
        ordered_coverage = count_ordered(query["chars"], doc["_compact"])
        title_coverage = min(1.0, title_weight / total_weight)
        phrase_hit = 1.0 if len(query["compact"]) >= 2 and query["compact"] in doc["_compact"] else 0.0
        score = min(1.0, 0.70 * feature_coverage + 0.20 * char_coverage + 0.06 * ordered_coverage
                    + 0.06 * title_coverage + 0.12 * phrase_hit)
        accepted = phrase_hit == 1.0 or (feature_coverage >= 0.62 and char_coverage >= 0.75)
        if not accepted or score < threshold:
            continue
        candidates.append({"doc": doc, "score": score})
    candidates.sort(key=lambda c: (-c["score"], -float(c["doc"].get("updated_ts") or 0), str(c["doc"].get("id") or "")))
    return query, candidates


def build_result(doc: dict[str, Any], score: float, query: dict[str, Any]) -> dict[str, Any]:
    messages = doc.get("messages") or []
    evidence = []
    total_weight = sum(f["weight"] for f in query["features"]) or 1.0
    for message in messages:
        normalized = normalize_text(message.get("text") or "")
        if not normalized:
            continue
        weight = 0.0
        hits = 0
        for feature in query["features"]:
            if feature["text"] in normalized:
                weight += feature["weight"]
                hits += 1
        if hits == 0:
            continue
        compact = compact_text(normalized)
        coverage = min(1.0, weight / total_weight)
        char_coverage = count_character_coverage(query["chars"], normalized)
        phrase = 1.0 if len(query["compact"]) >= 2 and query["compact"] in compact else 0.0
        strength = 0.75 * coverage + 0.15 * char_coverage + 0.10 * phrase
        evidence.append({"message": message, "strength": strength})
    evidence.sort(key=lambda e: (-e["strength"], e["message"].get("seq", 0)))
    kinds: dict[str, int] = {}
    for entry in evidence:
        role = entry["message"].get("role") or "user"
        kinds[role] = kinds.get(role, 0) + 1
    chosen = [e["message"] for e in evidence[:MAX_SNIPPETS_PER_RESULT]]
    if not chosen:
        fallback = next((m for m in messages if m.get("role") == "user"), messages[0] if messages else None)
        if fallback is not None:
            chosen = [fallback]
    snippets = [s for s in (make_snippet(m, query["features"]) for m in chosen) if s]
    return {
        "id": doc.get("id") or "",
        "title": doc.get("title") or "untitled",
        "cwd": doc.get("cwd") or "",
        "project": doc.get("project"),
        "created": doc.get("created") or _epoch_to_local(doc.get("created_ts")),
        "updated": _epoch_to_local(doc.get("updated_ts")),
        "trash": bool(doc.get("trash")),
        "score": round(float(score), 4),
        "matchCount": len(evidence),
        "kinds": kinds,
        "snippets": snippets,
    }


def search_sessions(sessions: dict[str, Any], raw_query: str, limit: int = DEFAULT_LIMIT,
                    threshold: float = DEFAULT_THRESHOLD) -> dict[str, Any]:
    started = time.time()
    limit = max(1, min(MAX_LIMIT, int(limit)))
    docs = [entry for entry in sessions.values() if entry.get("messages")]
    docs.sort(key=lambda e: str(e.get("id") or ""))
    query, candidates = score_candidates(docs, raw_query, threshold)
    results = [build_result(c["doc"], c["score"], query) for c in candidates[:limit]]
    return {
        "query": query["original"],
        "normalizedQuery": query["normalized"],
        "truncated": query["truncated"],
        "limit": limit,
        "totalMatches": len(candidates),
        "tookMs": int((time.time() - started) * 1000),
        "results": results,
    }


def search(home: Path, raw_query: str, limit: int = DEFAULT_LIMIT, threshold: float = DEFAULT_THRESHOLD,
           include_trash: bool = False) -> dict[str, Any]:
    """Build/refresh the index for *home* and search it."""
    sessions, _, _ = build_index(home, include_trash=include_trash)
    return search_sessions(sessions, raw_query, limit=limit, threshold=threshold)
