#!/usr/bin/env python3
"""Offline tests for Freehand conversation-recall (stdlib unittest only)."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "freehand"))

import recall  # noqa: E402


def make_session(home, sid, title="测试会话", cwd="/tmp/project", created="2026-12-30T10:00:00+0800",
                 journal=None, transcript=None, outputs=None, trash=False):
    base = home / ("trash" if trash else "sessions") / sid
    base.mkdir(parents=True, exist_ok=True)
    meta = {"id": sid, "cwd": cwd, "project": None, "created": created, "interactive": True}
    if title is not None:
        meta["title"] = title
    (base / "session.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    log = base / "log"
    log.mkdir(exist_ok=True)
    (log / "outputs").mkdir(exist_ok=True)
    for name, text in (outputs or {}).items():
        (log / "outputs" / name).write_text(text, encoding="utf-8")
    if journal is not None:
        lines = []
        for event in journal:
            lines.append(event if isinstance(event, str) else json.dumps(event, ensure_ascii=False))
        (log / "journal.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    if transcript is not None:
        (base / "transcript.json").write_text(json.dumps(transcript, ensure_ascii=False), encoding="utf-8")
    return base


class ExtractionTests(unittest.TestCase):
    def test_journal_covers_full_history_and_rewind(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            d = make_session(home, "s1", outputs={"t001.txt": "$ ls\nfile_a.txt\nsecret_output_marker\n"})
            journal = [
                {"ts": 1, "kind": "user", "text": "<context>\n<environment>cwd: x</environment>\n</context>\n\n帮我做高质量视频"},
                {"ts": 1.1, "kind": "reasoning", "text": "思考标记：先看目录"},
                {"ts": 1.2, "kind": "tool_call", "tool": "bash", "args": json.dumps({"command": "ls -la", "description": "List files"})},
                {"ts": 1.3, "kind": "tool_result", "tool": "bash", "exit_code": 0,
                 "output": "C:\\tmp\\x\\log\\outputs\\t001.txt"},
                {"ts": 2, "kind": "assistant", "text": "先做一个视频工作流脚本"},
                {"ts": 3, "kind": "user", "text": "补充：需要字幕"},
                {"ts": 4, "kind": "rewind", "users": 1},
                {"ts": 5, "kind": "user", "text": "再改成竖屏"},
                {"ts": 6, "kind": "assistant", "text": "好的，改成竖屏尺寸"},
                {"ts": 7, "kind": "user", "text": "[harness] turn 2 | context 100 tokens"},
                "not valid json",
            ]
            # fix the output path to the real file
            journal[3]["output"] = str(d / "log" / "outputs" / "t001.txt")
            (d / "log" / "journal.jsonl").write_text(
                "\n".join(e if isinstance(e, str) else json.dumps(e, ensure_ascii=False) for e in journal) + "\n",
                encoding="utf-8")
            messages = recall.extract_from_journal(d / "log" / "journal.jsonl", d)
            self.assertEqual([m["role"] for m in messages],
                             ["user", "thinking", "tool", "output", "assistant", "user", "assistant"])
            self.assertEqual(messages[0]["text"], "帮我做高质量视频")
            self.assertEqual(messages[1]["text"], "思考标记：先看目录")
            self.assertIn("ls -la", messages[2]["text"])
            self.assertIn("secret_output_marker", messages[3]["text"])
            self.assertEqual(messages[4]["text"], "先做一个视频工作流脚本")
            self.assertEqual(messages[5]["text"], "再改成竖屏")
            self.assertNotIn("补充：需要字幕", [m["text"] for m in messages])
            self.assertTrue(all("这里不应该" not in m["text"] for m in messages))

    def test_transcript_fallback_shapes(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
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
            d = make_session(home, "t1", transcript=transcript)
            messages = recall.extract_from_transcript(d / "transcript.json")
            texts = [m["text"] for m in messages]
            roles = [m["role"] for m in messages]
            self.assertIn("查找历史对话", texts)
            self.assertIn("想想怎么办", texts)
            self.assertIn("这是回答", texts)
            self.assertIn("纯文本回答", texts)
            self.assertTrue(any("bash: ls" in t for t in texts))
            self.assertIn("tool result secret", texts)
            self.assertIn("继续", texts)
            # tool results are part of the process history now, so they are indexed too
            self.assertIn("tool secret 2", texts)
            self.assertIn("thinking", roles)
            self.assertIn("output", roles)


class SearchTests(unittest.TestCase):
    def _search(self, home, query, **kwargs):
        sessions, _, _ = recall.build_index(home, use_cache=False)
        return recall.search_sessions(sessions, query, **kwargs)

    def test_search_reaches_thinking_tools_and_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            d = make_session(home, "proc", title="过程会话", outputs={"t1.txt": "unique_output_token 出现了\n"})
            journal = [
                {"ts": 1, "kind": "user", "text": "帮我检查环境"},
                {"ts": 2, "kind": "reasoning", "text": "需要查找 unique_thinking_token 的信息"},
                {"ts": 3, "kind": "tool_call", "tool": "bash", "args": json.dumps({"command": "grep unique_command_token -r ."})},
                {"ts": 4, "kind": "tool_result", "tool": "bash", "output": str(d / "log" / "outputs" / "t1.txt")},
                {"ts": 5, "kind": "assistant", "text": "检查完成"},
            ]
            (d / "log" / "journal.jsonl").write_text(
                "\n".join(json.dumps(e, ensure_ascii=False) for e in journal) + "\n", encoding="utf-8")
            for token, role in (("unique_thinking_token", "thinking"), ("unique_command_token", "tool"),
                                ("unique_output_token", "output")):
                data = self._search(home, token)
                self.assertEqual(len(data["results"]), 1, token)
                result = data["results"][0]
                self.assertEqual(result["id"], "proc")
                self.assertEqual(role, result["snippets"][0]["role"])
                self.assertIn(role, result["kinds"])
                self.assertIn(token, result["snippets"][0]["text"])
                self.assertTrue(result["snippets"][0]["highlights"])

    def test_chinese_fuzzy_ranking_and_weak_match_rejection(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            make_session(home, "a", title="视频工作流", journal=[
                {"ts": 1, "kind": "user", "text": "我想做高质量视频工作流，自动剪辑"},
                {"ts": 2, "kind": "assistant", "text": "好的，先整理素材清单再生成脚本"},
            ])
            make_session(home, "b", title="会议纪要", journal=[
                {"ts": 1, "kind": "user", "text": "视频会议稳定性测试记录"},
                {"ts": 2, "kind": "assistant", "text": "延迟数据已经整理好了"},
            ])
            make_session(home, "c", title="周报", journal=[{"ts": 1, "kind": "user", "text": "本周完成周报整理"}])
            data = self._search(home, "高质量视频")
            ids = [r["id"] for r in data["results"]]
            self.assertIn("a", ids)
            self.assertNotIn("b", ids)
            self.assertNotIn("c", ids)
            self.assertTrue(any("高质量视频" in s["text"] for s in data["results"][0]["snippets"]))

            data2 = self._search(home, "视频会议稳定性")
            self.assertEqual(data2["results"][0]["id"], "b")
            self.assertNotIn("a", [r["id"] for r in data2["results"]])

            data3 = self._search(home, "我想找之前那个做视频的对话")
            self.assertIn("a", [r["id"] for r in data3["results"]])

    def test_english_query_and_no_match(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            make_session(home, "d", title="Deployment checklist", journal=[
                {"ts": 1, "kind": "user", "text": "please prepare the kubernetes rollout checklist"},
                {"ts": 2, "kind": "assistant", "text": "Here is the rollout checklist step by step"},
            ])
            make_session(home, "e", title="Misc notes", journal=[{"ts": 1, "kind": "user", "text": "kubernetes notes about ingress"}])
            data = self._search(home, "deployment checklist")
            self.assertEqual(data["results"][0]["id"], "d")
            data2 = self._search(home, "kubernetes")
            self.assertEqual({r["id"] for r in data2["results"]}, {"d", "e"})
            self.assertEqual(self._search(home, "quantum entanglement")["results"], [])


class IndexTests(unittest.TestCase):
    def test_cache_incremental_refresh_and_corrupt_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            d = make_session(home, "c1", title="缓存测试", journal=[{"ts": 1, "kind": "user", "text": "alpha notes"}])
            sessions, changed, path = recall.build_index(home)
            self.assertTrue(changed)
            self.assertTrue(path.is_file())
            _, changed2, _ = recall.build_index(home)
            self.assertFalse(changed2)
            with open(d / "log" / "journal.jsonl", "a", encoding="utf-8") as stream:
                stream.write(json.dumps({"ts": 2, "kind": "reasoning", "text": "omega thinking"}, ensure_ascii=False) + "\n")
                stream.write(json.dumps({"ts": 3, "kind": "assistant", "text": "omega handled"}, ensure_ascii=False) + "\n")
            sessions3, changed3, _ = recall.build_index(home)
            self.assertTrue(changed3)
            roles = [(m["role"], m["text"]) for m in sessions3["sessions/c1"]["messages"]]
            self.assertIn(("thinking", "omega thinking"), roles)
            self.assertIn(("assistant", "omega handled"), roles)
            path.write_text("{not json", encoding="utf-8")
            sessions4, changed4, _ = recall.build_index(home)
            self.assertTrue(changed4)
            self.assertEqual(len(sessions4["sessions/c1"]["messages"]), 3)

    def test_title_fallback_and_trash_opt_in(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            long_text = "这是一个没有标题的会话内容" + "很长" * 40
            make_session(home, "notitle", title=None, journal=[{"ts": 1, "kind": "user", "text": long_text}])
            make_session(home, "gone", title="已删除会话", trash=True,
                         journal=[{"ts": 1, "kind": "user", "text": "trash unique keyword"}])
            sessions, _, _ = recall.build_index(home)
            entry = sessions["sessions/notitle"]
            self.assertTrue(entry["title"].startswith("这是一个没有标题的会话内容"))
            self.assertLessEqual(len(entry["title"]), 61)
            self.assertNotIn("trash/gone", sessions)
            sessions_t, _, _ = recall.build_index(home, include_trash=True)
            self.assertIn("trash/gone", sessions_t)


if __name__ == "__main__":
    unittest.main()
