"""Messages to the owner: macOS notifications, Telegram (two-way) and WhatsApp Cloud API (one-way)."""
from __future__ import annotations

import json
import subprocess
import threading
import time
import urllib.parse
import urllib.request

from store import activity, secrets, settings

_handlers = {"decide": None, "status": None}


def _post(url: str, payload: dict, headers: dict | None = None, timeout=20) -> dict:
    req = urllib.request.Request(url, data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json", **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read() or b"{}")


def mac(title: str, text: str):
    script = f'display notification {json.dumps(text[:200])} with title {json.dumps(title[:60])}'
    try:
        subprocess.Popen(["osascript", "-e", script], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        pass


def telegram(text: str, approval_id: str | None = None) -> bool:
    s = secrets()
    tok, chat = s.get("telegram_token"), s.get("telegram_chat_id")
    if not (tok and chat):
        return False
    payload = {"chat_id": chat, "text": text[:4000], "disable_web_page_preview": True}
    if approval_id:
        payload["reply_markup"] = {"inline_keyboard": [[
            {"text": "✅ Approve", "callback_data": f"a:{approval_id}"},
            {"text": "❌ Reject", "callback_data": f"r:{approval_id}"}]]}
    try:
        _post(f"https://api.telegram.org/bot{tok}/sendMessage", payload)
        return True
    except Exception as e:  # noqa: BLE001
        activity("dakie", f"Telegram message failed: {str(e)[:120]}", kind="error")
        return False


def whatsapp(text: str) -> bool:
    s = secrets()
    tok, pid, to = s.get("whatsapp_token"), s.get("whatsapp_phone_id"), s.get("whatsapp_to")
    if not (tok and pid and to):
        return False
    try:
        _post(f"https://graph.facebook.com/v21.0/{pid}/messages",
              {"messaging_product": "whatsapp", "to": to, "type": "text", "text": {"body": text[:4000]}},
              headers={"Authorization": f"Bearer {tok}"})
        return True
    except Exception as e:  # noqa: BLE001
        activity("dakie", f"WhatsApp message failed: {str(e)[:160]}", kind="error")
        return False


def send(title: str, text: str, approval_id: str | None = None) -> dict:
    n = settings()["notify"]
    sent = {}
    if n.get("mac"):
        mac(title, text)
        sent["mac"] = True
    body = f"🟡 {title}\n\n{text}"
    if approval_id:
        body += f"\n\nApproval ID: {approval_id}\nReply /approve {approval_id} or /reject {approval_id} <reason>"
    if n.get("telegram"):
        sent["telegram"] = telegram(body, approval_id)
    if n.get("whatsapp"):
        sent["whatsapp"] = whatsapp(body + ("\n(Approve it in Agent-zee: http://localhost:4747)" if approval_id else ""))
    return sent


# ---------------------------------------------------------------- Telegram inbound (approvals from the phone)
def _tg_loop():
    offset = 0
    while True:
        s = secrets()
        tok, chat = s.get("telegram_token"), str(s.get("telegram_chat_id", ""))
        if not (tok and chat and settings()["notify"].get("telegram")):
            time.sleep(15)
            continue
        try:
            url = f"https://api.telegram.org/bot{tok}/getUpdates?timeout=25&offset={offset}"
            with urllib.request.urlopen(url, timeout=35) as r:
                data = json.loads(r.read())
            for u in data.get("result", []):
                offset = u["update_id"] + 1
                _handle_update(tok, chat, u)
        except Exception:  # noqa: BLE001
            time.sleep(10)


def _handle_update(tok: str, chat: str, u: dict):
    decide = _handlers["decide"]
    if "callback_query" in u:
        cq = u["callback_query"]
        if str(cq.get("message", {}).get("chat", {}).get("id")) != chat:
            return
        act, _, aid = cq.get("data", "").partition(":")
        msg = _apply(decide, aid, "approved" if act == "a" else "rejected", "via Telegram")
        try:
            _post(f"https://api.telegram.org/bot{tok}/answerCallbackQuery",
                  {"callback_query_id": cq["id"], "text": msg[:190]})
        except Exception:  # noqa: BLE001
            pass
        telegram(msg)
        return
    m = u.get("message") or {}
    if str(m.get("chat", {}).get("id")) != chat:
        return                                    # only the owner's chat may approve anything
    text = (m.get("text") or "").strip()
    parts = text.split(maxsplit=2)
    if not parts:
        return
    cmd = parts[0].lower().split("@")[0]
    if cmd in ("/approve", "/reject") and len(parts) >= 2:
        note = parts[2] if len(parts) > 2 else "via Telegram"
        telegram(_apply(decide, parts[1], "approved" if cmd == "/approve" else "rejected", note))
    elif cmd == "/status" and _handlers["status"]:
        telegram(_handlers["status"]())
    elif cmd in ("/start", "/help"):
        telegram("Dakie Agent-zee bot.\n/status – today so far\n/approve <id>\n/reject <id> <reason>")


def _apply(decide, aid: str, decision: str, note: str) -> str:
    if not decide:
        return "Agent-zee is starting, try again in a minute."
    try:
        a = decide(aid.strip(), decision, by="owner", note=note)
        return f"{'✅ Approved' if decision == 'approved' else '❌ Rejected'}: {a['title']}"
    except Exception as e:  # noqa: BLE001
        return f"Couldn't do that: {e}"


def start(decide_fn, status_fn):
    _handlers.update(decide=decide_fn, status=status_fn)
    threading.Thread(target=_tg_loop, daemon=True, name="telegram").start()


def telegram_find_chat_id() -> str | None:
    """After the owner sends any message to their bot, read the chat id from getUpdates."""
    tok = secrets().get("telegram_token")
    if not tok:
        return None
    with urllib.request.urlopen(f"https://api.telegram.org/bot{tok}/getUpdates", timeout=20) as r:
        data = json.loads(r.read())
    for u in reversed(data.get("result", [])):
        chat = (u.get("message") or {}).get("chat", {})
        if chat.get("id"):
            return str(chat["id"])
    return None
