"""Offline tests for conversation recall across a session's full history."""
from __future__ import annotations

import json
from urllib.parse import quote

import pytest

from freehand import recall


def session_dir(home, sid, *, title="Session", journal=None, transcript=None, outputs=None, trash=False):
    base = home / ("trash" if trash else "sessions") / sid
    base.mkdir(parents=True, exist_ok=True)
    meta = {"id": sid, "cwd": "/tmp/project", "project": None, "created": "2026-12-30T10:00:00+0800",
            "interactive": True}
    if title is not None:
        meta["title"] = title
    (base / "session.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    log = base / "log"
    log.mkdir(exist_ok=True)
    (log / "outputs").mkdir(exist_ok=True)
    for name, text in (outputs or {}).items():
        (log / "outputs" / name).write_text(text, encoding="utf-8")
    if journal is not None:
        (log / "journal.jsonl").write_text(
            "\n".join(json.dumps(e, ensure_ascii=False) for e in journal) + "\n", encoding="utf-8")
    if transcript is not None:
        (base / "transcript.json").write_text(json.dumps(transcript, ensure_ascii=False), encoding="utf-8")
    return base


def write_journal(base, events):
    (base / "log" / "journal.jsonl").write_text(
        "\n".join(json.dumps(e, ensure_ascii=False) for e in events) + "\n", encoding="utf-8")


def test_journal_indexes_full_history_and_applies_rewinds(tmp_path):
    base = session_dir(tmp_path, "s1", outputs={"t001.txt": "$ ls\nfile_a.txt\nsecret_output_marker\n"})
    events = [
        {"ts": 1, "kind": "user", "text": "<context>\n<environment>cwd: x</environment>\n</context>\n\n帮我做高质量视频"},
        {"ts": 1.1, "kind": "reasoning", "text": "思考标记：先看目录"},
        {"ts": 1.2, "kind": "tool_call", "tool": "bash", "args": json.dumps({"command": "ls -la", "description": "List files"})},
        {"ts": 1.3, "kind": "tool_result", "tool": "bash", "exit_code": 0, "output": str(base / "log" / "outputs" / "t001.txt")},
        {"ts": 2, "kind": "assistant", "text": "先做一个视频工作流脚本"},
        {"ts": 3, "kind": "user", "text": "补充：需要字幕"},
        {"ts": 4, "kind": "rewind", "users": 1},
        {"ts": 5, "kind": "user", "text": "再改成竖屏"},
        {"ts": 6, "kind": "assistant", "text": "好的，改成竖屏尺寸"},
        {"ts": 7, "kind": "user", "text": "[harness] turn 2 | context 100 tokens"},
    ]
    write_journal(base, events)
    messages = recall.extract_from_journal(base / "log" / "journal.jsonl", base)
    assert [m["role"] for m in messages] == ["user", "thinking", "tool", "output", "assistant", "user", "assistant"]
    assert messages[0]["text"] == "帮我做高质量视频"
    assert messages[1]["text"] == "思考标记：先看目录"
    assert "ls -la" in messages[2]["text"]
    assert "secret_output_marker" in messages[3]["text"]
    assert messages[4]["text"] == "先做一个视频工作流脚本"
    assert messages[5]["text"] == "再改成竖屏"
    assert "补充：需要字幕" not in [m["text"] for m in messages]


def test_transcript_fallback_reads_text_thinking_tools_and_output(tmp_path):
    transcript = {"items": [
        {"role": "user", "content": "<context>\n<environment>cwd: x</environment>\n</context>\n\n查找历史对话"},
        {"role": "user", "content": "[harness] turn 1 | context 100 tokens"},
        {"role": "assistant", "reasoning_content": "想想怎么办",
         "content": [{"type": "text", "text": "这是回答"},
                     {"type": "tool_use", "id": "t1", "name": "bash", "input": {"command": "ls"}}]},
        {"role": "tool", "content": "tool result secret"},
        {"role": "user", "content": [{"type": "tool_result", "content": "tool secret 2"},
                                     {"type": "text", "text": "继续"}]},
        {"role": "assistant", "content": "纯文本回答"},
    ]}
    base = session_dir(tmp_path, "t1", transcript=transcript)
    messages = recall.extract_from_transcript(base / "transcript.json")
    texts = [m["text"] for m in messages]
    roles = [m["role"] for m in messages]
    assert "查找历史对话" in texts
    assert "想想怎么办" in texts and "thinking" in roles
    assert "这是回答" in texts and "纯文本回答" in texts
    assert any("bash: ls" in t for t in texts)
    assert "tool result secret" in texts and "tool secret 2" in texts
    assert "继续" in texts


def test_search_reaches_thinking_tools_and_output(tmp_path):
    base = session_dir(tmp_path, "proc", title="过程会话", outputs={"t1.txt": "unique_output_token 出现了\n"})
    write_journal(base, [
        {"ts": 1, "kind": "user", "text": "帮我检查环境"},
        {"ts": 2, "kind": "reasoning", "text": "需要查找 unique_thinking_token 的信息"},
        {"ts": 3, "kind": "tool_call", "tool": "bash", "args": json.dumps({"command": "grep unique_command_token -r ."})},
        {"ts": 4, "kind": "tool_result", "tool": "bash", "output": str(base / "log" / "outputs" / "t1.txt")},
        {"ts": 5, "kind": "assistant", "text": "检查完成"},
    ])
    for token, role in (("unique_thinking_token", "thinking"), ("unique_command_token", "tool"),
                        ("unique_output_token", "output")):
        data = recall.search(tmp_path, token)
        assert len(data["results"]) == 1, token
        result = data["results"][0]
        assert result["id"] == "proc"
        assert result["snippets"][0]["role"] == role
        assert role in result["kinds"]
        assert token in result["snippets"][0]["text"]
        assert result["snippets"][0]["highlights"]


def test_chinese_fuzzy_ranking_and_weak_match_rejection(tmp_path):
    session_dir(tmp_path, "a", title="视频工作流", journal=[
        {"ts": 1, "kind": "user", "text": "我想做高质量视频工作流，自动剪辑"},
        {"ts": 2, "kind": "assistant", "text": "好的，先整理素材清单再生成脚本"},
    ])
    session_dir(tmp_path, "b", title="会议纪要", journal=[
        {"ts": 1, "kind": "user", "text": "视频会议稳定性测试记录"},
        {"ts": 2, "kind": "assistant", "text": "延迟数据已经整理好了"},
    ])
    session_dir(tmp_path, "c", title="周报", journal=[{"ts": 1, "kind": "user", "text": "本周完成周报整理"}])

    data = recall.search(tmp_path, "高质量视频")
    ids = [r["id"] for r in data["results"]]
    assert "a" in ids and "b" not in ids and "c" not in ids
    assert any("高质量视频" in s["text"] for s in data["results"][0]["snippets"])

    data2 = recall.search(tmp_path, "视频会议稳定性")
    assert data2["results"][0]["id"] == "b"
    assert "a" not in [r["id"] for r in data2["results"]]

    data3 = recall.search(tmp_path, "我想找之前那个做视频的对话")
    assert "a" in [r["id"] for r in data3["results"]]


def test_english_query_and_no_match(tmp_path):
    session_dir(tmp_path, "d", title="Deployment checklist", journal=[
        {"ts": 1, "kind": "user", "text": "please prepare the kubernetes rollout checklist"},
        {"ts": 2, "kind": "assistant", "text": "Here is the rollout checklist step by step"},
    ])
    session_dir(tmp_path, "e", title="Misc notes", journal=[
        {"ts": 1, "kind": "user", "text": "kubernetes notes about ingress"},
    ])
    assert recall.search(tmp_path, "deployment checklist")["results"][0]["id"] == "d"
    assert {r["id"] for r in recall.search(tmp_path, "kubernetes")["results"]} == {"d", "e"}
    assert recall.search(tmp_path, "quantum entanglement")["results"] == []


def test_cache_refreshes_on_change_and_recovers_from_corruption(tmp_path):
    base = session_dir(tmp_path, "c1", title="缓存测试", journal=[{"ts": 1, "kind": "user", "text": "alpha notes"}])
    sessions, changed, path = recall.build_index(tmp_path)
    assert changed and path.is_file()
    _, changed2, _ = recall.build_index(tmp_path)
    assert not changed2

    with (base / "log" / "journal.jsonl").open("a", encoding="utf-8") as stream:
        stream.write(json.dumps({"ts": 2, "kind": "reasoning", "text": "omega thinking"}, ensure_ascii=False) + "\n")
        stream.write(json.dumps({"ts": 3, "kind": "assistant", "text": "omega handled"}, ensure_ascii=False) + "\n")
    sessions3, changed3, _ = recall.build_index(tmp_path)
    assert changed3
    roles = [(m["role"], m["text"]) for m in sessions3["sessions/c1"]["messages"]]
    assert ("thinking", "omega thinking") in roles and ("assistant", "omega handled") in roles

    path.write_text("{not json", encoding="utf-8")
    sessions4, changed4, _ = recall.build_index(tmp_path)
    assert changed4 and len(sessions4["sessions/c1"]["messages"]) == 3


def test_title_fallback_and_trash_opt_in(tmp_path):
    long_text = "这是一个没有标题的会话内容" + "很长" * 40
    session_dir(tmp_path, "notitle", title=None, journal=[{"ts": 1, "kind": "user", "text": long_text}])
    session_dir(tmp_path, "gone", title="已删除会话", trash=True,
               journal=[{"ts": 1, "kind": "user", "text": "trash unique keyword"}])
    sessions, _, _ = recall.build_index(tmp_path)
    entry = sessions["sessions/notitle"]
    assert entry["title"].startswith("这是一个没有标题的会话内容")
    assert len(entry["title"]) <= 61
    assert "trash/gone" not in sessions
    sessions_t, _, _ = recall.build_index(tmp_path, include_trash=True)
    assert "trash/gone" in sessions_t


def test_recall_endpoint_is_authenticated_and_returns_ranked_results(tmp_path, monkeypatch):
    # test_server lives in the repository's tests/ directory; without the checkout this part is skipped.
    Client = pytest.importorskip("test_server").Client

    monkeypatch.setenv("FREEHAND_HOME", str(tmp_path))
    output = tmp_path / "sessions" / "a" / "log" / "outputs" / "t1.txt"
    base = session_dir(tmp_path, "a", title="视频工作流", journal=[
        {"ts": 1, "kind": "user", "text": "我想做高质量视频工作流"},
        {"ts": 2, "kind": "tool_call", "tool": "bash", "args": json.dumps({"command": "ffmpeg -i in.mp4 out.mp4"})},
        {"ts": 3, "kind": "tool_result", "tool": "bash", "exit_code": 0, "output": str(output)},
    ])
    (base / "log" / "outputs" / "t1.txt").write_text("frames extracted\n", encoding="utf-8")

    client = Client(tmp_path / "launch-project")
    try:
        status, body = client.request("/api/recall?q=" + quote("高质量视频"))
        assert status == 200
        assert body["query"] == "高质量视频"
        assert body["totalMatches"] == 1
        hit = body["results"][0]
        assert hit["id"] == "a" and hit["title"] == "视频工作流"
        assert hit["snippets"][0]["role"] == "user"

        status, body = client.request("/api/recall?q=" + quote("ffmpeg"))
        assert status == 200 and body["results"][0]["snippets"][0]["role"] == "tool"

        status, body = client.request("/api/recall?q=")
        assert status == 200 and body["results"] == [] and body["totalMatches"] == 0

        status, body = client.request("/api/recall?q=" + quote("高质量视频"), token=False)
        assert status == 403
    finally:
        client.close()
