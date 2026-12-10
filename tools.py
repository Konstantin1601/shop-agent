import sqlite3
import os
from datetime import date

DB_PATH = os.path.join("data", "shop.db")
TODAY = date(2026, 12, 15)

def get_db_connection():
    # подключаемся к базе
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def _ensure_pending_table():
    # создаем таблицу для заявок на возврат, если ее нет
    with get_db_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS pending_refunds (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_id TEXT NOT NULL,
                customer_id INTEGER NOT NULL,
                amount INTEGER NOT NULL,
                reason TEXT,
                status TEXT NOT NULL CHECK (status IN ('pending', 'confirmed', 'rejected')),
                created_at TEXT NOT NULL,
                resolved_at TEXT)""")

        conn.commit()

_ensure_pending_table()

def find_customer_by_email(email: str):
    # ищем покупателя по email
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT id, name FROM customers WHERE email = ?", (email.strip().lower(),))
        row = cursor.fetchone()
        return dict(row) if row else None

def get_customer_orders(email: str):
    # получаем все заказы покупателя
    customer = find_customer_by_email(email)
    if not customer:
        return {"error": "Покупатель с таким email не найден."}
    
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT o.id as order_id, c.title as course_title, o.amount, o.status, 
                   o.created_at, o.progress_pct, c.start_date
            FROM orders o
            JOIN courses c ON o.course_id = c.id
            WHERE o.customer_id = ?
            ORDER BY o.created_at DESC
        """, (customer['id'],))
        orders = [dict(row) for row in cursor.fetchall()]
        
    return {"customer_name": customer['name'], "orders": orders}

def get_order_status(email: str, order_id: str):
    # получаем статус конкретного заказа
    customer = find_customer_by_email(email)
    if not customer:
        return {"error": "Покупатель с таким email не найден."}
        
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT o.id as order_id, c.title as course_title, o.amount, o.status, 
                   o.created_at, o.progress_pct, c.start_date
            FROM orders o
            JOIN courses c ON o.course_id = c.id
            WHERE o.id = ? AND o.customer_id = ?
        """, (order_id, customer['id']))
        row = cursor.fetchone()
        
        if not row:
            return {"error": f"Заказ {order_id} не найден или не принадлежит этому покупателю."}
        return dict(row)

def _refund_allowed(order):
    # проверяем, можно ли сделать возврат
    start = date.fromisoformat(order["start_date"])
    paid = date.fromisoformat(order["created_at"])
    progress = order["progress_pct"]

    if start > TODAY:
        return True, "курс еще не начался, полный возврат"
    if paid >= date(2026, 12, 1) and progress < 30:
        return True, "оплачен 1 декабря 2026 или позже и пройдено меньше 30%"
    return False, f"возврат не положен: курс начался {start}, оплата {paid}, прогресс {progress}%"

def propose_refund(email: str, order_id: str, reason: str = "не указана"):
    # первый шаг возврата, создаем заявку
    customer = find_customer_by_email(email)
    if not customer:
        return {"error": "Покупатель с таким email не найден."}

    order = get_order_status(email, order_id)
    if "error" in order:
        return order

    if order["status"] == "refunded":
        return {"error": "По этому заказу уже был оформлен возврат."}
    if order["status"] == "cancelled":
        return {"error": "Заказ отменен, возвращать нечего."}

    allowed, why = _refund_allowed(order)
    if not allowed:
        return {"error": why}

    with get_db_connection() as conn:
        cur = conn.cursor()
        cur.execute("SELECT id FROM pending_refunds WHERE order_id=? AND status='pending'", (order_id,))
        if cur.fetchone():
            return {"error": f"По заказу {order_id} уже есть заявка на возврат, ожидает подтверждения."}

        cur.execute("""
            INSERT INTO pending_refunds (order_id, customer_id, amount, reason, status, created_at)
            VALUES (?, ?, ?, ?, 'pending', DATE('now'))
        """, (order_id, customer["id"], order["amount"], reason))
        conn.commit()
        pending_id = cur.lastrowid

    return {
        "pending_id": pending_id,
        "order_id": order_id,
        "amount": order["amount"],
        "rule_applied": why,
        "message": f"Заявка на возврат {order['amount']} руб. по заказу {order_id} создана и ожидает подтверждения. Основание: {why}. Спроси у пользователя явное подтверждение (да)."}

def confirm_refund(email: str, order_id: str):
    # второй шаг, делаем возврат
    customer = find_customer_by_email(email)
    if not customer:
        return {"error": "Покупатель с таким email не найден."}

    with get_db_connection() as conn:
        cur = conn.cursor()
        cur.execute("""
            SELECT * FROM pending_refunds
            WHERE order_id=? AND customer_id=? AND status='pending'
        """, (order_id, customer["id"]))
        pending = cur.fetchone()
        if not pending:
            return {"error": f"Нет активной заявки на возврат по заказу {order_id}. Сначала propose_refund."}

        try:
            cur.execute("""
                INSERT INTO refunds (order_id, amount, created_at, reason)
                VALUES (?, ?, DATE('now'), ?)
            """, (order_id, pending["amount"], pending["reason"]))
            cur.execute("UPDATE orders SET status='refunded' WHERE id=?", (order_id,))
            cur.execute("UPDATE pending_refunds SET status='confirmed', resolved_at=DATE('now') WHERE id=?", (pending["id"],))
            conn.commit()
        except Exception as e:
            conn.rollback()
            return {"error": f"Ошибка при оформлении возврата: {e}"}

    return {
        "success": True,
        "message": f"Возврат {pending['amount']} руб. по заказу {order_id} оформлен. Деньги придут на карту за 5-10 рабочих дней."}

def reject_refund(email: str, order_id: str):
    # отменяем заявку на возврат
    customer = find_customer_by_email(email)
    if not customer:
        return {"error": "Покупатель с таким email не найден."}

    with get_db_connection() as conn:
        cur = conn.cursor()
        cur.execute("""
            UPDATE pending_refunds SET status='rejected', resolved_at=DATE('now')
            WHERE order_id=? AND customer_id=? AND status='pending'
        """, (order_id, customer["id"]))
        if cur.rowcount == 0:
            return {"error": "Нет активной заявки на возврат."}
        conn.commit()

    return {"success": True, "message": f"Заявка на возврат по заказу {order_id} отменена."}

TOOLS_SCHEMA = [
    {
        "type": "function",
        "function": {
            "name": "get_customer_orders",
            "description": "Показать все заказы и курсы покупателя по его email.",
            "parameters": {
                "type": "object",
                "properties": {"email": {"type": "string", "description": "Email покупателя"}},
                "required": ["email"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "get_order_status",
            "description": "Узнать статус, стоимость и прогресс конкретного заказа по его ID (например, A-102).",
            "parameters": {
                "type": "object",
                "properties": {
                    "email": {"type": "string", "description": "Email покупателя"},
                    "order_id": {"type": "string", "description": "Номер заказа, например A-102"}
                },
                "required": ["email", "order_id"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "propose_refund",
            "description": "Шаг 1 возврата. Проверяет правила и создает заявку. Деньги НЕ возвращает.",
            "parameters": {
                "type": "object",
                "properties": {
                    "email": {"type": "string", "description": "Email покупателя"},
                    "order_id": {"type": "string", "description": "Номер заказа"},
                    "reason": {"type": "string", "description": "Причина возврата"}
                },
                "required": ["email", "order_id"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "confirm_refund",
            "description": "Шаг 2 возврата. Выполняет возврат. Вызывать только после явного 'да' от пользователя.",
            "parameters": {
                "type": "object",
                "properties": {
                    "email": {"type": "string", "description": "Email покупателя"},
                    "order_id": {"type": "string", "description": "Номер заказа"}
                },
                "required": ["email", "order_id"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "reject_refund",
            "description": "Отменяет заявку на возврат, если пользователь передумал.",
            "parameters": {
                "type": "object",
                "properties": {
                    "email": {"type": "string", "description": "Email покупателя"},
                    "order_id": {"type": "string", "description": "Номер заказа"}
                },
                "required": ["email", "order_id"]
            }
        }
    }
]

AVAILABLE_FUNCTIONS = {
    "get_customer_orders": get_customer_orders,
    "get_order_status": get_order_status,
    "propose_refund": propose_refund,
    "confirm_refund": confirm_refund,
    "reject_refund": reject_refund}