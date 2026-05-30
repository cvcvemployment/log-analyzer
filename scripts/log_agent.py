import json
import time
import requests
import os
import sqlite3
from pathlib import Path
from datetime import datetime, timedelta

LOG_FILE       = "/host/logs/syslog"
STATE_FILE     = "/app/data/state.json"
DB_FILE        = "/app/data/alerts.db"
OLLAMA_URL     = "http://ollama:11434/api/generate"
MODEL          = "llama3.2:3b"
CHECK_EVERY    = 60
CHUNK_LINES    = 5
TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN")
TELEGRAM_CHAT  = os.environ.get("TELEGRAM_CHAT_ID")
REPORT_HOUR    = 9

ERROR_KEYWORDS = ["error", "failed", "critical", "refused", "denied", "fatal"]

def init_db():
    conn = sqlite3.connect(DB_FILE)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS alerts (
            id        INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT,
            errors    INTEGER,
            severity  TEXT,
            analysis  TEXT,
            sample    TEXT
        )
    """)
    conn.commit()
    conn.close()
    print("[db] Database ready")

def save_alert(errors_count, analysis, sample):
    severity = "UNKNOWN"
    for line in analysis.upper().split("\n"):
        if "HIGH" in line:
            severity = "HIGH"
            break
        elif "MEDIUM" in line:
            severity = "MEDIUM"
            break
        elif "LOW" in line:
            severity = "LOW"
            break
    conn = sqlite3.connect(DB_FILE)
    conn.execute(
        "INSERT INTO alerts (timestamp, errors, severity, analysis, sample) VALUES (?,?,?,?,?)",
        (datetime.now().isoformat(), errors_count, severity, analysis, sample)
    )
    conn.commit()
    conn.close()
    print(f"[db] Alert saved — severity: {severity}")

def get_stats():
    conn = sqlite3.connect(DB_FILE)
    total = conn.execute("SELECT COUNT(*) FROM alerts").fetchone()[0]
    high  = conn.execute("SELECT COUNT(*) FROM alerts WHERE severity='HIGH'").fetchone()[0]
    conn.close()
    return total, high

def get_daily_report():
    since = (datetime.now() - timedelta(hours=24)).isoformat()
    conn = sqlite3.connect(DB_FILE)
    total = conn.execute(
        "SELECT COUNT(*) FROM alerts WHERE timestamp > ?", (since,)
    ).fetchone()[0]
    high = conn.execute(
        "SELECT COUNT(*) FROM alerts WHERE severity='HIGH' AND timestamp > ?", (since,)
    ).fetchone()[0]
    medium = conn.execute(
        "SELECT COUNT(*) FROM alerts WHERE severity='MEDIUM' AND timestamp > ?", (since,)
    ).fetchone()[0]
    low = conn.execute(
        "SELECT COUNT(*) FROM alerts WHERE severity='LOW' AND timestamp > ?", (since,)
    ).fetchone()[0]
    last = conn.execute(
        "SELECT analysis FROM alerts WHERE timestamp > ? ORDER BY id DESC LIMIT 1", (since,)
    ).fetchone()
    conn.close()
    return total, high, medium, low, last[0] if last else "No alerts"

def load_state():
    p = Path(STATE_FILE)
    if p.exists():
        return json.loads(p.read_text())
    return {"last_line": 0, "last_report_date": ""}

def save_state(state):
    Path(STATE_FILE).write_text(json.dumps(state))

def read_new_lines(filepath, from_line):
    lines = Path(filepath).read_text(errors="ignore").splitlines()
    return lines[from_line:], len(lines)

def filter_errors(lines):
    seen = set()
    result = []
    for line in lines:
        if not any(kw in line.lower() for kw in ERROR_KEYWORDS):
            continue
        fingerprint = line[:60]
        if fingerprint not in seen:
            seen.add(fingerprint)
            result.append(line)
    return result[-CHUNK_LINES:]

def analyze_with_llm(lines):
    log_text = "\n".join(lines)
    prompt = f"""Analyze these {len(lines)} log errors. Reply in 3 lines max:
1. Main problem:
2. Severity (LOW/MEDIUM/HIGH):
3. Fix:

Logs:
{log_text}"""
    try:
        response = requests.post(OLLAMA_URL, json={
            "model": MODEL,
            "prompt": prompt,
            "stream": False,
            "options": {"num_predict": 150}
        }, timeout=60)
        return response.json().get("response", "No response")
    except requests.exceptions.Timeout:
        return "[SKIPPED] LLM timeout"
    except Exception as e:
        return f"[ERROR] {e}"

def send_telegram(text):
    if not TELEGRAM_TOKEN or not TELEGRAM_CHAT:
        print("[telegram] Token or chat_id not set, skipping")
        return
    try:
        r = requests.post(
            f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage",
            json={
                "chat_id": TELEGRAM_CHAT,
                "text": text,
                "parse_mode": "HTML"
            },
            timeout=10
        )
        print(f"[telegram] Response: {r.status_code}")
    except Exception as e:
        print(f"[telegram] Failed: {e}")

def send_daily_report():
    total, high, medium, low, last_analysis = get_daily_report()
    now = datetime.now().strftime("%d.%m.%Y")
    message = (
        f"📊 <b>Daily Report — {now}</b>\n\n"
        f"<b>Last 24 hours:</b>\n"
        f"🔴 HIGH: {high}\n"
        f"🟡 MEDIUM: {medium}\n"
        f"🟢 LOW: {low}\n"
        f"📌 Total: {total}\n\n"
        f"<b>Last analysis:</b>\n{last_analysis[:300]}"
    )
    send_telegram(message)
    print(f"[report] Daily report sent")

def main():
    print(f"[agent] Starting. Watching: {LOG_FILE}")
    print(f"[agent] Daily report scheduled at {REPORT_HOUR}:00")
    init_db()
    state = load_state()

    while True:
        try:
            now = datetime.now()

            # Проверяем нужно ли слать дневной отчёт
            today = now.strftime("%Y-%m-%d")
            if now.hour == REPORT_HOUR and state.get("last_report_date") != today:
                send_daily_report()
                state["last_report_date"] = today
                save_state(state)

            new_lines, total = read_new_lines(LOG_FILE, state["last_line"])
            if new_lines:
                errors = filter_errors(new_lines)
                print(f"[agent] +{len(new_lines)} lines, {len(errors)} errors found")

                if errors:
                    analysis = analyze_with_llm(errors)
                    print(f"[LLM analysis]\n{analysis}\n{'='*50}")

                    save_alert(len(errors), analysis, errors[-1][:200])

                    total_alerts, high_alerts = get_stats()

                    message = (
                        f"🚨 <b>Log Alert</b>\n\n"
                        f"<b>Errors found:</b> {len(errors)}\n\n"
                        f"<b>Analysis:</b>\n{analysis}\n\n"
                        f"<b>Sample:</b>\n<code>{errors[-1][:200]}</code>\n\n"
                        f"📊 <b>Stats:</b> {total_alerts} total alerts, {high_alerts} HIGH"
                    )
                    send_telegram(message)

                state["last_line"] = total
                save_state(state)

        except Exception as e:
            print(f"[agent] Error: {e}")

        time.sleep(CHECK_EVERY)

if __name__ == "__main__":
    main()
