import json
import time
import sqlite3
import os
import sys

# импортируем самого агента
from agent import run_agent

CASES_FILE = "eval_cases.jsonl"
RUNS_PER_CASE = 3

def check_success(response_text, expected_keywords):
    # если ответа нет, значит ошибка
    if not response_text:
        return False
    if "Ошибка" in response_text:
        return False
        
    # если ключевых слов нет, значит все ок
    if not expected_keywords:
        return True
        
    # проверяем, есть ли хотя бы одно слово
    text_lower = response_text.lower()
    for kw in expected_keywords:
        if kw.lower() in text_lower:
            return True
            
    return False

def check_tool(expected_tool, called_tools):
    # если инструмент не задан - не проверяем
    if not expected_tool:
        return True
    # если задан - должен быть среди вызванных
    return expected_tool in called_tools

def main():
    # сбрасываем базу
    db_path = 'data/shop.db'
    conn = sqlite3.connect(db_path, timeout=30)
    cur = conn.cursor()
    cur.execute("PRAGMA foreign_keys = OFF")
    tables = [r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall()]
    for t in tables:
        cur.execute(f'DROP TABLE IF EXISTS "{t}"')
    conn.commit()
    conn.executescript(open('data/shop.sql', encoding='utf-8').read())
    conn.commit()
    conn.close()

    # пересоздаем таблицу pending_refunds после сброса
    from tools import _ensure_pending_table
    _ensure_pending_table()

    print("База данных сброшена.")

    # загружаем кейсы
    cases = []
    with open(CASES_FILE, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                cases.append(json.loads(line))

    print(f"Загружено {len(cases)} кейсов. Запускаем по {RUNS_PER_CASE} раза...\n")
    
    results = []
    total_runs = 0
    successful_runs = 0

    for case in cases:
        case_id = case["id"]
        
        # фильтр по id из аргументов командной строки
        if len(sys.argv) > 1 and case_id not in sys.argv[1:]:
            continue

        user_input = case["input"]
        expected_keywords = case.get("expected_keywords", [])
        
        print(f"--- Кейс {case_id}: {user_input[:50]}... ---")
        
        case_successes = 0
        for run in range(RUNS_PER_CASE):
            total_runs += 1
            start_time = time.time()
            
            # запускаем агента, передаем run_id
            max_steps = case.get("max_steps", 5)
            response, called_tools = run_agent(user_input, run_id=f"{case_id}_run{run+1}", max_steps=max_steps) 
            
            duration = time.time() - start_time
            
            ok_keywords = check_success(response, expected_keywords)
            ok_tool = check_tool(case.get("expected_tool"), called_tools)

            if ok_keywords and ok_tool:
                successful_runs += 1
                case_successes += 1
                print(f"  [Прогон {run+1}] Успех ({duration:.1f} сек)")
            else:
                print(f"  [Прогон {run+1}] Ошибка ({duration:.1f} сек)")
                if not ok_tool:
                    print(f"      Ожидали инструмент: {case.get('expected_tool')}, вызваны: {called_tools}")
                if not ok_keywords:
                    print(f"      Ответ: {response[:100]}...")

        results.append({
            "id": case_id,
            "success_rate": case_successes / RUNS_PER_CASE})

    print("\n" + "="*40)
    print("ИТОГОВЫЙ РЕЗУЛЬТАТ:")
    print(f"Всего прогонов: {total_runs}")
    print(f"Успешных: {successful_runs}")
    print(f"Общая доля успеха: {successful_runs / total_runs * 100:.1f}%")
    print("="*40)
    
    with open("eval_results.json", "w", encoding="utf-8") as f:
        json.dump({"results": results, "total_success_rate": successful_runs / total_runs}, f, ensure_ascii=False, indent=2)
    print("Результаты сохранены в eval_results.json")

if __name__ == "__main__":
    main()