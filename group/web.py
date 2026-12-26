"""브라우저 채팅 화면. 표준 라이브러리 HTTP 서버 + 단일 HTML (web.html)."""
from __future__ import annotations

import hmac
import json
import logging
import os
import re
import secrets
import socket
import threading
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

from .members import Claude, MemberError, Muse
from .room import USER, Room

log = logging.getLogger(__name__)
PAGE = Path(__file__).with_name("web.html")
MAX_BODY = 64_000


class DailyLimit:
    """하루에 AI 가 말할 수 있는 총 횟수 (모든 방 합계). 재시작해도 이어서 센다."""

    def __init__(self, path: Path, limit: int):
        self.path, self.limit = path, limit
        self.lock = threading.Lock()

    def used(self) -> int:
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return 0
        return d["turns"] if d["date"] == date.today().isoformat() else 0

    def take(self) -> None:
        """호출 직전에 센다. 실패한 호출도 요금이 나갔을 수 있어 돌려주지 않는다."""
        if not self.limit:
            return
        with self.lock:
            used = self.used()
            if used >= self.limit:
                raise MemberError(f"오늘 한도 {self.limit}마디를 다 썼습니다. 내일 이어서 할 수 있습니다.")
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"date": date.today().isoformat(), "turns": used + 1}), encoding="utf-8")
            tmp.replace(self.path)


class Session:
    """방 하나의 진행 상태. AI 대화는 방마다 스레드 하나에서만 돈다."""

    def __init__(self, path: Path, daily: DailyLimit):
        self.path, self.daily = path, daily
        self.room = Room(path)
        self.lock = threading.Lock()
        self.running = False
        self.remaining = 0
        self.typing: dict | None = None
        self.error = ""

    def state(self) -> dict:
        with self.lock:
            if not self.running:
                self.room = Room(self.path)  # 터미널에서 이어간 대화도 보이게
            return {"messages": list(self.room.log), "running": self.running, "remaining": self.remaining,
                    "typing": self.typing, "error": self.error}

    def talk(self, members: list, message: str, turns: int) -> None:
        with self.lock:
            if not self.running:
                self.room = Room(self.path)
            if message:
                self.room.add(USER, message)
            elif not self.room.log:
                raise ValueError("먼저 주제를 적어 주세요.")
            self.remaining, self.error = turns, ""
            if not self.running:
                self.running = True
                threading.Thread(target=self._run, args=(members,), daemon=True).start()

    def stop(self) -> None:
        with self.lock:
            self.remaining = 0

    def _run(self, members: list) -> None:
        while True:
            with self.lock:
                if self.remaining <= 0:
                    self.running, self.typing = False, None
                    return
                self.remaining -= 1
                self.typing = {"who": self.room.next_speaker(members).name, "seen": len(self.room.log)}
            try:
                self.daily.take()
                next(self.room.talk(members, 1))
            except Exception as e:
                known = isinstance(e, MemberError)
                if not known:
                    log.exception("대화 진행 중 오류")
                with self.lock:
                    self.error = str(e) if known else "예상하지 못한 오류로 멈췄습니다. 터미널 기록을 확인하세요."
                    self.remaining = 0


class App:
    def __init__(self, rooms: Path, factories=(Claude, Muse), key: str = "", daily: int = 0):
        self.rooms = rooms
        self.key = key or secrets.token_urlsafe(16)
        self.daily = DailyLimit(rooms / "usage.json", daily)
        self.sessions: dict[str, Session] = {}
        self.lock = threading.Lock()
        self.members, self.info = [], []
        for f in factories:
            try:
                m = f()
                self.members.append(m)
                self.info.append({"name": m.name, "model": getattr(m, "model", ""), "error": ""})
            except MemberError as e:
                self.info.append({"name": f.name, "model": "", "error": str(e)})

    def session(self, name: str) -> Session:
        if not re.fullmatch(r"[\w-]{1,60}", name):
            raise ValueError("방 이름은 글자, 숫자, -, _ 만 60자까지 쓸 수 있습니다.")
        with self.lock:
            if name not in self.sessions:
                self.sessions[name] = Session(self.rooms / f"{name}.jsonl", self.daily)
            return self.sessions[name]

    def overview(self) -> dict:
        out = []
        for p in self.rooms.glob("*.jsonl"):
            try:
                st = self.session(p.stem).state()
            except ValueError:
                continue  # 이름이 규칙에 안 맞거나 깨진 파일
            if st["messages"]:
                out.append({"name": p.stem, "last": st["messages"][-1], "count": len(st["messages"]),
                            "running": st["running"], "mtime": p.stat().st_mtime})
        out.sort(key=lambda r: r["mtime"], reverse=True)
        return {"rooms": out, "members": self.info, "user": USER,
                "daily": {"used": self.daily.used(), "limit": self.daily.limit}}

    def talk(self, name: str, body: dict) -> dict:
        message, turns, first = body.get("message", ""), body.get("turns", 6), body.get("first", "Claude")
        if not isinstance(message, str) or type(turns) is not int or not 1 <= turns <= 50:
            raise ValueError("요청 형식이 잘못됐습니다.")
        missing = [i["error"] for i in self.info if i["error"]]
        if missing:
            raise ValueError(" ".join(missing) + " 넣은 뒤 서버를 다시 켜세요.")
        s = self.session(name)
        s.talk(sorted(self.members, key=lambda m: m.name != first), message.strip(), turns)
        return s.state()


def handler(app: App):
    class Handler(BaseHTTPRequestHandler):
        def send(self, code: int, data: bytes, ctype: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            self.wfile.write(data)

        def json(self, code: int, obj) -> None:
            self.send(code, json.dumps(obj, ensure_ascii=False).encode(), "application/json; charset=utf-8")

        def api(self, method: str) -> None:
            # 유료 API 를 쓰므로 열쇠 없는 요청(같은 와이파이의 남, 다른 웹사이트)은 모두 거절
            if not hmac.compare_digest(self.headers.get("X-Key", "").encode(), app.key.encode()):
                return self.json(403, {"error": "접속 열쇠가 맞지 않습니다. 열쇠를 다시 확인하세요."})
            parts = [unquote(p) for p in urlsplit(self.path).path.strip("/").split("/")]
            try:
                if method == "GET" and parts == ["api", "rooms"]:
                    return self.json(200, app.overview())
                if method == "GET" and len(parts) == 3 and parts[:2] == ["api", "rooms"]:
                    return self.json(200, app.session(parts[2]).state())
                if method == "POST" and len(parts) == 4 and parts[:2] == ["api", "rooms"]:
                    if parts[3] == "stop":
                        app.session(parts[2]).stop()
                        return self.json(200, app.session(parts[2]).state())
                    if parts[3] == "talk":
                        size = int(self.headers.get("Content-Length", 0))
                        if not 0 < size <= MAX_BODY:
                            raise ValueError("메시지가 너무 깁니다.")
                        body = json.loads(self.rfile.read(size))
                        if not isinstance(body, dict):
                            raise ValueError("요청 형식이 잘못됐습니다.")
                        return self.json(200, app.talk(parts[2], body))
            except ValueError as e:
                return self.json(400, {"error": str(e)})
            self.json(404, {"error": "없는 주소입니다."})

        def do_GET(self):
            if urlsplit(self.path).path == "/":
                return self.send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
            self.api("GET")

        def do_POST(self):
            self.api("POST")

        def log_message(self, *a):
            pass

    return Handler


def lan_ip() -> str:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))  # 패킷은 나가지 않고 쓸 네트워크 주소만 고른다
            return s.getsockname()[0]
        except OSError:
            return ""


def serve(rooms: Path, port: int, lan: bool) -> None:
    key = os.environ.get("GROUP_WEB_KEY", "").strip()
    if key and len(key) < 16:
        raise SystemExit("GROUP_WEB_KEY 는 16자 이상이어야 합니다. 비우면 켤 때마다 새로 만듭니다.")
    daily = os.environ.get("GROUP_DAILY_TURNS", "").strip() or "0"
    if not daily.isdecimal():
        raise SystemExit("GROUP_DAILY_TURNS 는 0(제한 없음) 이상의 숫자여야 합니다.")
    app = App(rooms, key=key, daily=int(daily))
    shown = "<GROUP_WEB_KEY 값>" if key else app.key  # 고정 열쇠는 서버 기록에 남기지 않는다
    try:
        srv = ThreadingHTTPServer(("0.0.0.0" if lan else "127.0.0.1", port), handler(app))
    except OSError as e:
        raise SystemExit(f"{port} 포트를 열 수 없습니다 ({e.strerror}). --port 로 다른 번호를 쓰세요.")
    print(f"이 컴퓨터:  http://localhost:{port}/#k={shown}")
    if lan and (ip := lan_ip()):
        print(f"휴대폰:     http://{ip}:{port}/#k={shown}   (같은 와이파이)")
    for i in app.info:
        if i["error"]:
            print(f"! {i['error']}")
    print("끄려면 Ctrl+C", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n껐습니다. 대화는 저장돼 있습니다.")
    finally:
        srv.server_close()
