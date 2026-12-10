import json
import os
import time
import sqlite3
from datetime import datetime, timezone

TRACE_DIR = "traces"
TRACE_DB = os.path.join("data", "traces.db")
JSONL_FILE = os.path.join(TRACE_DIR, "traces.jsonl")

def _ensure_storage():
    # создаем папку и таблицу, если их нет
    os.makedirs(TRACE_DIR, exist_ok=True)
    with sqlite3.connect(TRACE_DB) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS traces (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id TEXT NOT NULL,
                step INTEGER NOT NULL,
                event TEXT NOT NULL,
                tool_name TEXT,
                tool_args TEXT,
                tool_result TEXT,
                duration_ms INTEGER,
                prompt_tokens INTEGER,
                completion_tokens INTEGER,
                created_at TEXT NOT NULL)""")

        conn.execute("CREATE INDEX IF NOT EXISTS idx_run_id ON traces(run_id)")
        conn.commit()

def _approx_tokens(text: str) -> int:
    # примерно считаем токены (1 токен - 3 символа)
    if not text:
        return 0
    return max(1, len(text) // 3)

class TraceRecorder:
    def __init__(self, run_id: str = None):
        self.run_id = run_id or datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f")
        self.records = []
        _ensure_storage()

    def _now(self):
        return datetime.now(timezone.utc).isoformat()

    def llm_call(self, step: int, messages: list, response: dict, duration_ms: int):
        prompt_text = " ".join(str(m.get("content", "")) for m in messages if isinstance(m, dict))
        completion_text = str(response.get("content", "")) if isinstance(response, dict) else ""
        self.records.append({
            "run_id": self.run_id,
            "step": step,
            "event": "llm_call",
            "tool_name": None,
            "tool_args": None,
            "tool_result": None,
            "duration_ms": duration_ms,
            "prompt_tokens": _approx_tokens(prompt_text),
            "completion_tokens": _approx_tokens(completion_text),
            "created_at": self._now()})

    def tool_call(self, step: int, name: str, args: dict, result, duration_ms: int):
        self.records.append({
            "run_id": self.run_id,
            "step": step,
            "event": "tool_call",
            "tool_name": name,
            "tool_args": json.dumps(args, ensure_ascii=False),
            "tool_result": json.dumps(result, ensure_ascii=False, default=str),
            "duration_ms": duration_ms,
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "created_at": self._now()})

    def final(self, answer: str, duration_ms: int):
        self.records.append({
            "run_id": self.run_id,
            "step": -1,
            "event": "final",
            "tool_name": None,
            "tool_args": None,
            "tool_result": answer,
            "duration_ms": 0,
            "prompt_tokens": 0,
            "completion_tokens": _approx_tokens(answer),
            "created_at": self._now()})

    def flush(self):
        if not self.records:
            return
        
        # пишем в jsonl
        with open(JSONL_FILE, "a", encoding="utf-8") as f:
            for rec in self.records:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                
        # пишем в базу
        with sqlite3.connect(TRACE_DB) as conn:
            conn.executemany("""
                INSERT INTO traces (run_id, step, event, tool_name, tool_args, tool_result,
                                    duration_ms, prompt_tokens, completion_tokens, created_at)
                VALUES (:run_id, :step, :event, :tool_name, :tool_args, :tool_result,
                        :duration_ms, :prompt_tokens, :completion_tokens, :created_at)
            """, self.records)
            conn.commit()
            
        self.records.clear()