import sqlite3
import uuid
import json
from datetime import datetime

DB_PATH = "discharge_care.db"

def _to_text(value):
    """將 AI 可能回傳的 list 或 dict 自動轉成好閱讀的條列純文字，避免 SQLite 報錯"""
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "\n".join(f"• {item}" if not isinstance(item, (dict, list)) else f"• {json.dumps(item, ensure_ascii=False)}" for item in value)
    if isinstance(value, dict):
        return "\n".join(f"{k}：{v}" for k, v in value.items())
    return str(value)

def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute('''
        CREATE TABLE IF NOT EXISTS care_records (
            record_id TEXT PRIMARY KEY,
            patient_category TEXT,
            extra_needs TEXT,
            raw_text TEXT,
            medications TEXT,
            diet_lifestyle TEXT,
            wound_care TEXT,
            followup_warnings TEXT,
            is_approved INTEGER DEFAULT 0,
            created_at TEXT
        )
    ''')
    conn.commit()
    conn.close()

def save_draft_record(category, extra_needs, raw_text, parsed_dict):
    record_id = str(uuid.uuid4())[:8].upper()  # 產生8碼專屬代碼供QR Code與查詢使用
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute('''
        INSERT INTO care_records 
        (record_id, patient_category, extra_needs, raw_text, medications, diet_lifestyle, wound_care, followup_warnings, is_approved, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
    ''', (
        record_id,
        category,
        extra_needs,
        raw_text,
        _to_text(parsed_dict.get("medications", "")),
        _to_text(parsed_dict.get("diet_lifestyle", "")),
        _to_text(parsed_dict.get("wound_care", "")),
        _to_text(parsed_dict.get("followup_warnings", "")),
        datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    ))
    conn.commit()
    conn.close()
    return record_id

def approve_and_update_record(record_id, med, diet, wound, followup):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute('''
        UPDATE care_records
        SET medications = ?, diet_lifestyle = ?, wound_care = ?, followup_warnings = ?, is_approved = 1
        WHERE record_id = ?
    ''', (med, diet, wound, followup, record_id))
    conn.commit()
    conn.close()

def get_approved_record(record_id):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute('SELECT * FROM care_records WHERE record_id = ? AND is_approved = 1', (record_id.strip().upper(),))
    row = c.fetchone()
    conn.close()
    return row