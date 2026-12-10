import sys
import sqlite3
import json

DB = "data/traces.db"

def main(limit_runs=5):
    # достаем последние прогоны
    with sqlite3.connect(DB) as conn:
        conn.row_factory = sqlite3.Row
        runs = conn.execute("""
            SELECT run_id, MIN(created_at) AS started, COUNT(*) AS events,
                   SUM(prompt_tokens) AS in_tok, SUM(completion_tokens) AS out_tok,
                   SUM(duration_ms) AS total_ms
            FROM traces GROUP BY run_id ORDER BY started DESC LIMIT ?
        """, (limit_runs,)).fetchall()

        for r in runs:
            print("=" * 50)
            print(f"run_id: {r['run_id']}")
            print(f"  событий: {r['events']}, токенов: in={r['in_tok']} out={r['out_tok']}, суммарно {r['total_ms']} ms")
            
            # берем шаги этого прогона
            steps = conn.execute("""
                SELECT step, event, tool_name, tool_args, tool_result, duration_ms
                FROM traces WHERE run_id = ? ORDER BY id
            """, (r["run_id"],)).fetchall()
            
            for s in steps:
                if s["event"] == "tool_call":
                    print(f"  step {s['step']}: TOOL {s['tool_name']} ({s['duration_ms']} ms) args={s['tool_args']}")
                elif s["event"] == "llm_call":
                    print(f"  step {s['step']}: LLM ({s['duration_ms']} ms)")
                elif s["event"] == "final":
                    print(f"  final: {s['tool_result'][:100]}")

if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 5
    main(n)