"""Dakie Agent-zee local server: http://localhost:4747 (binds to 127.0.0.1 only)."""
from __future__ import annotations

import base64
import json
import mimetypes
import os
import re
import subprocess
import sys
import threading
import time
import traceback
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import agents  # noqa: E402
import approvals  # noqa: E402
import kodah  # noqa: E402
import notify  # noqa: E402
import pipeline  # noqa: E402
import research  # noqa: E402
import scheduler  # noqa: E402
from store import (APP, DATA, PROJECTS, activity, bus, now, ph_now, read_json, recent_activity,  # noqa: E402
                   save_secrets, save_settings, secrets, settings, today_stats)

PORT = int(os.environ.get("AGENTZEE_PORT", "4747"))
WEB = APP / "web"
ASSETS = DATA / "assets"
ASSETS.mkdir(exist_ok=True)
ALLOWED_HOSTS = {f"localhost:{PORT}", f"127.0.0.1:{PORT}"}
_pub_cache = {"t": 0, "v": ""}


def publish_status() -> str:
    if time.time() - _pub_cache["t"] > 300:
        try:
            r = subprocess.run([pipeline.DAKIE_BIN, "publish", "status"], capture_output=True, text=True, timeout=60)
            _pub_cache.update(t=time.time(), v=(r.stdout + r.stderr).strip())
        except Exception as e:  # noqa: BLE001
            _pub_cache.update(t=time.time(), v=f"(couldn't read: {e})")
    return _pub_cache["v"]


def engine_info() -> dict:
    """The connected dakie-clips engine (the sister repo the agents drive)."""
    from store import SKILL
    info = {"repo": "dakie-clips", "path": str(SKILL), "installed": (SKILL / "SKILL.md").exists(), "commit": None}
    try:
        info["commit"] = subprocess.run(["git", "-C", str(SKILL), "log", "-1", "--format=%h %s"],
                                        capture_output=True, text=True, timeout=10).stdout.strip()
    except Exception:  # noqa: BLE001
        pass
    return info


def state() -> dict:
    s = settings()
    sec = secrets()
    return {
        "agents": agents.roster(), "settings": s, "now": now(), "ph": ph_now().isoformat(),
        "approvals": approvals.listing("pending"), "jobs": pipeline.jobs()[-60:], "workflow": pipeline.workflow(),
        "stage_labels": pipeline.STAGE_LABEL, "stages": pipeline.STAGES,
        "activity": recent_activity(120), "today": scheduler.summary(), "stats": today_stats(),
        "claude": agents.claude_status(), "kodah": kodah.sessions(), "engine": engine_info(),
        "secrets_set": {k: bool(sec.get(k)) for k in ("telegram_token", "telegram_chat_id", "whatsapp_token",
                                                      "whatsapp_phone_id", "whatsapp_to")},
    }


class H(BaseHTTPRequestHandler):
    server_version = "AgentZee/1.0"

    def log_message(self, fmt, *args):  # quiet
        pass

    # ------------------------------------------------ plumbing
    def _host_ok(self) -> bool:
        if self.headers.get("Host") not in ALLOWED_HOSTS:
            self.send_error(403, "Bad host")
            return False
        return True

    def _origin_ok(self) -> bool:
        o = self.headers.get("Origin")
        if o and urllib.parse.urlparse(o).netloc not in ALLOWED_HOSTS:
            self.send_error(403, "Cross-site request refused")
            return False
        return True

    def _json(self, data, code=200):
        body = json.dumps(data, ensure_ascii=False, default=str).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _body(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        if n > 60 * 1024 * 1024:
            raise ValueError("Upload too large")
        raw = self.rfile.read(n) if n else b"{}"
        return json.loads(raw or b"{}")

    def _file(self, path: Path, cache=True):
        if not path.exists() or not path.is_file():
            return self.send_error(404)
        size = path.stat().st_size
        ctype = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
        if path.suffix == ".js":
            ctype = "text/javascript"
        rng = self.headers.get("Range")
        start, end = 0, size - 1
        if rng and (m := re.match(r"bytes=(\d*)-(\d*)", rng)):
            if m[1]:
                start = int(m[1])
                end = int(m[2]) if m[2] else size - 1
            else:
                start = size - int(m[2])
            end = min(end, size - 1)
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        else:
            self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        self.send_header("Cache-Control", "max-age=3600" if cache else "no-store")
        self.end_headers()
        with open(path, "rb") as f:
            f.seek(start)
            left = end - start + 1
            while left > 0:
                chunk = f.read(min(1 << 20, left))
                if not chunk:
                    break
                try:
                    self.wfile.write(chunk)
                except (BrokenPipeError, ConnectionResetError):
                    return
                left -= len(chunk)

    @staticmethod
    def _safe(root: Path, rel: str) -> Path | None:
        p = (root / urllib.parse.unquote(rel)).resolve()
        return p if str(p).startswith(str(root.resolve())) else None

    # ------------------------------------------------ GET
    def do_GET(self):  # noqa: N802
        if not self._host_ok():
            return
        u = urllib.parse.urlparse(self.path)
        q = dict(urllib.parse.parse_qsl(u.query))
        p = u.path
        try:
            if p == "/api/events":
                return self._sse()
            if p.startswith("/api/"):
                return self._json(self._get_api(p, q))
            if p.startswith("/files/"):
                f = self._safe(PROJECTS, p[7:])
                return self._file(f, cache=False) if f else self.send_error(403)
            if p.startswith("/custom-assets/"):
                f = self._safe(ASSETS, p[15:])
                return self._file(f) if f else self.send_error(403)
            rel = "index.html" if p in ("/", "") else p.lstrip("/")
            f = self._safe(WEB, rel)
            if f and f.is_file():
                return self._file(f, cache=not rel.endswith((".html", ".js", ".css")))
            return self._file(WEB / "index.html", cache=False)       # SPA routes
        except KeyError as e:
            self._json({"error": f"Not found: {e}"}, 404)
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            self._json({"error": str(e)}, 500)

    def _get_api(self, p, q):
        if p == "/api/state":
            return state()
        if p == "/api/agents":
            return agents.roster()
        if p == "/api/brain":
            return [{k: v for k, v in d.items() if k != "path"} for d in agents.brain_docs()]
        if p == "/api/brain/doc":
            return {"id": q["id"], "content": agents.brain_read(q["id"])}
        if p == "/api/approvals":
            return approvals.listing(q.get("status"))[:200]
        if m := re.match(r"^/api/approvals/(\w+)$", p):
            a = approvals.get(m[1])
            if not a:
                raise KeyError(m[1])
            return a
        if p == "/api/jobs":
            return pipeline.jobs()
        if m := re.match(r"^/api/jobs/(\w+)/log$", p):
            f = DATA / "logs" / f"job-{m[1]}.log"
            return {"log": f.read_text()[-int(q.get("tail", 20000)):] if f.exists() else ""}
        if p == "/api/research/latest":
            return research.latest_plan() or {}
        if p == "/api/research/history":
            return research.history()
        if p == "/api/cleanup":
            return pipeline.cleanup_candidates()
        if p == "/api/kodah/sessions":
            return kodah.sessions()
        if m := re.match(r"^/api/kodah/sessions/(\w+)$", p):
            return kodah.get(m[1])
        if p == "/api/reports":
            return scheduler.reports()
        if p == "/api/summary":
            return scheduler.summary(q.get("day"))
        if p == "/api/activity":
            return recent_activity(int(q.get("limit", 300)), float(q.get("since", 0)))
        if p == "/api/settings":
            return settings()
        if p == "/api/claude/status":
            return agents.claude_status(force=bool(q.get("force")))
        if p == "/api/publish/status":
            return {"text": publish_status()}
        if p == "/api/edith":
            return pipeline.edith_progress()
        if p == "/api/poseo":
            return pipeline.poseo_progress()
        if p == "/api/projects":
            out = []
            for d in sorted(PROJECTS.iterdir(), reverse=True):
                if d.is_dir() and (d / "info.json").exists():
                    i = read_json(d / "info.json", {}) or {}
                    ok, why = pipeline.published_complete(d)
                    out.append({"name": d.name, "title": i.get("title"), "channel": i.get("channel"),
                                "clips": len(list((d / "final").glob("clip_*"))) if (d / "final").exists() else 0,
                                "published": ok, "why": why})
            return out
        raise KeyError(p)

    def _sse(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.end_headers()
        q = bus.subscribe()
        try:
            self.wfile.write(b"retry: 3000\n\n")
            self.wfile.flush()
            while True:
                try:
                    msg = q.get(timeout=20)
                    data = json.dumps(msg, ensure_ascii=False, default=str)
                    self.wfile.write(f"data: {data}\n\n".encode())
                except Exception:  # noqa: BLE001 — queue.Empty → heartbeat
                    self.wfile.write(b": ping\n\n")
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            bus.unsubscribe(q)

    # ------------------------------------------------ POST / PUT / DELETE
    def do_POST(self):  # noqa: N802
        self._write("POST")

    def do_PUT(self):  # noqa: N802
        self._write("PUT")

    def do_DELETE(self):  # noqa: N802
        self._write("DELETE")

    def _write(self, method):
        if not (self._host_ok() and self._origin_ok()):
            return
        u = urllib.parse.urlparse(self.path)
        q = dict(urllib.parse.parse_qsl(u.query))
        try:
            b = self._body() if method != "DELETE" else {}
            self._json(self._write_api(method, u.path, b, q))
        except (ValueError, PermissionError) as e:
            self._json({"error": str(e)}, 400)
        except KeyError as e:
            self._json({"error": f"Not found: {e}"}, 404)
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            self._json({"error": str(e)}, 500)

    def _write_api(self, method, p, b, q):
        # agents
        if p == "/api/agents" and method == "POST":
            b = dict(b)
            for key in ("avatar", "wave"):
                if b.get(f"{key}_data"):
                    b[key] = _save_asset(b.pop(f"{key}_data"), b.get("name", "agent") + "_" + key)
            a = agents.add_agent(b)
            for doc in b.get("docs") or []:
                agents.brain_upload(doc["filename"], doc["content"], agents=[a["id"]], category=f"{a['name']} skills")
            return a
        if m := re.match(r"^/api/agents/(\w+)$", p):
            if method == "DELETE":
                agents.remove_agent(m[1])
                return {"ok": True}
            b = dict(b)
            for key in ("avatar", "wave"):
                if b.get(f"{key}_data"):
                    url = _save_asset(b.pop(f"{key}_data"), m[1] + "_" + key)
                    agents.edit_agent(m[1], {})
                    ov = agents._overrides()
                    for c in ov["custom"]:
                        if c["id"] == m[1]:
                            c[key] = url
                    from store import write_json
                    write_json(DATA / "agents.json", ov)
            return agents.edit_agent(m[1], b)
        # brain
        if p == "/api/brain/upload":
            return agents.brain_upload(b["filename"], b["content"], b.get("agents"), b.get("category"), b.get("title"))
        if p == "/api/brain/doc" and method == "PUT":
            agents.brain_save(b["id"], b["content"], b.get("agents"))
            return {"ok": True}
        if p == "/api/brain/doc" and method == "DELETE":
            agents.brain_delete(q["id"])
            return {"ok": True}
        # approvals
        if m := re.match(r"^/api/approvals/(\w+)$", p):
            return approvals.decide(m[1], b["decision"], by="owner", note=b.get("note", ""), data=b.get("data"))
        # jobs
        if p == "/api/jobs":
            return pipeline.add_job(b["url"], {"title": b.get("title")}, approved=b.get("start", True))
        if m := re.match(r"^/api/workflow/(pause|stop|continue)$", p):
            return pipeline.set_workflow(m[1], by="owner")
        if m := re.match(r"^/api/jobs/(\w+)/(\w+)$", p):
            return pipeline.control(m[1], m[2])
        if p == "/api/research/run":
            threading.Thread(target=pipeline.run_research, daemon=True).start()
            return {"ok": True}
        if p == "/api/insights/run":
            threading.Thread(target=scheduler.lukie_insights, daemon=True).start()
            return {"ok": True}
        if p == "/api/cleanup/run":
            threading.Thread(target=pipeline.run_cleanup, daemon=True).start()
            return {"ok": True}
        # kodah
        if p == "/api/kodah/sessions":
            return kodah.new(b.get("title") or "New session")
        if m := re.match(r"^/api/kodah/sessions/(\w+)/send$", p):
            return kodah.send(m[1], b["text"], big=bool(b.get("big")))
        if m := re.match(r"^/api/kodah/sessions/(\w+)/stop$", p):
            return {"stopped": kodah.stop(m[1])}
        if (m := re.match(r"^/api/kodah/sessions/(\w+)$", p)) and method == "DELETE":
            kodah.delete(m[1])
            return {"ok": True}
        if p == "/api/change-request":
            return kodah.request_change(b["title"], b["prompt"], by=b.get("agent", "dakie"))
        # reports / meeting
        if p == "/api/reports/daily":
            return scheduler.send_daily_report()
        if p == "/api/reports/weekly":
            return scheduler.send_weekly_report()
        if p == "/api/meeting":
            return scheduler.weekly_meeting()
        # settings
        if p == "/api/settings":
            return save_settings(b)
        if p == "/api/secrets":
            save_secrets({k: v for k, v in b.items() if k in ("telegram_token", "telegram_chat_id", "whatsapp_token",
                                                              "whatsapp_phone_id", "whatsapp_to")})
            return {"ok": True}
        if p == "/api/telegram/find-chat":
            cid = notify.telegram_find_chat_id()
            if cid:
                save_secrets({"telegram_chat_id": cid})
            return {"chat_id": bool(cid)}
        if p == "/api/notify/test":
            return notify.send("Test from Dakie", "Hi boss! Agent-zee notifications work. 👋")
        if p == "/api/claude/login":
            _open_login_terminal()
            return {"ok": True}
        if p == "/api/system/restart":
            threading.Thread(target=_restart, daemon=True).start()
            return {"ok": True}
        raise KeyError(p)


def _save_asset(data_url: str, name: str) -> str:
    m = re.match(r"data:(image/(png|gif|jpeg|webp));base64,(.+)", data_url, re.S)
    if not m:
        raise ValueError("Upload a PNG, GIF, JPG or WebP image")
    raw = base64.b64decode(m[3])
    if len(raw) > 15 * 1024 * 1024:
        raise ValueError("Image is larger than 15 MB")
    fn = re.sub(r"[^a-z0-9_]", "", name.lower()) + f"_{int(time.time())}." + ("jpg" if m[2] == "jpeg" else m[2])
    (ASSETS / fn).write_bytes(raw)
    return f"/custom-assets/{fn}"


def _open_login_terminal():
    b = agents.claude_bin()
    if not b:
        raise ValueError("Claude Code CLI not found")
    cmd = f"echo 'Sign in to Claude Code for Dakie Agent-zee. Type /login if asked, then /exit when done.'; '{b}'"
    subprocess.Popen(["osascript", "-e", f'tell application "Terminal" to do script {json.dumps(cmd)}',
                      "-e", 'tell application "Terminal" to activate'])


def _stop_children():
    """Stop the running dakie command and Claude runs, so a restart never leaves a duplicate scan behind.
    The interrupted stage simply runs again on the next start (stages are idempotent)."""
    pipeline.shutdown()
    for key in list(agents.RUNNING):
        agents.stop_run(key)


def _restart():
    time.sleep(0.8)
    _stop_children()
    os.execv(sys.executable, [sys.executable, *sys.argv])


def _on_term(signum, frame):
    _stop_children()
    os._exit(0)


def main():
    import signal
    signal.signal(signal.SIGTERM, _on_term)
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), H)
    srv.daemon_threads = True
    (DATA / "server.pid").write_text(str(os.getpid()))
    agents.set_status("dakie", "working", "Supervising the team")
    for a in agents.roster():
        if a["id"] != "dakie":
            agents.set_status(a["id"], "idle", "Ready")
    for j in pipeline.jobs():                      # anything that was mid-stage resumes
        if j["status"] == "waiting" and j.get("waiting"):
            a = approvals.get(j["waiting"])
            if a and a["status"] != "pending":
                approvals.HANDLERS[a["kind"]](a)
    notify.start(approvals.decide, scheduler.status_text)
    approvals.start()                              # "I decide, Dakie after N min" timers (survive restarts)
    pipeline.start()
    scheduler.start()
    activity("dakie", "Agent-zee is open. Good to see you, boss! 👋")
    print(f"Dakie Agent-zee running on http://localhost:{PORT}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
