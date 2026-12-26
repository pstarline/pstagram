"""채팅 화면 서버. 가짜 멤버로 실제 HTTP 를 주고받는다."""
import json
import threading
import time
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from urllib.parse import quote

import pytest

from group.members import MemberError
from group.room import USER, Room
from group.web import App, handler, serve


def fake(who, gate=None, fail=None):
    class F:
        name, model = who, "fake"

        def reply(self, system, messages):
            if gate:
                assert gate.wait(5)
            if fail and fail.pop("on", None):
                raise MemberError("키 만료")
            return f"{who}: {messages[-1]['content'][-20:]}"
    return F


@pytest.fixture
def start(tmp_path):
    servers = []

    def go(*factories, **kw):
        app = App(tmp_path, factories, **kw)
        srv = ThreadingHTTPServer(("127.0.0.1", 0), handler(app))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        servers.append(srv)

        def call(path, body=None, key=app.key):
            req = urllib.request.Request(f"http://127.0.0.1:{srv.server_port}{path}", headers={"X-Key": key},
                                         data=None if body is None else json.dumps(body).encode())
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            try:
                with opener.open(req, timeout=5) as r:
                    return r.status, r.read()
            except urllib.error.HTTPError as e:
                return e.code, e.read()
        return call
    yield go
    for s in servers:
        s.shutdown()
        s.server_close()


def idle(call, path):
    for _ in range(250):
        st = json.loads(call(path)[1])
        if not st["running"]:
            return st
        time.sleep(0.02)
    raise AssertionError("대화가 끝나지 않음")


def test_talk_then_listed_and_saved(start, tmp_path):
    call = start(fake("Claude"), fake("Muse"))
    url = "/api/rooms/" + quote("릴스")
    assert call(url + "/talk", {"message": "안녕", "turns": 3, "first": "Muse"})[0] == 200
    st = idle(call, url)
    assert [m["who"] for m in st["messages"]] == [USER, "Muse", "Claude", "Muse"]
    assert [m["seen"] for m in st["messages"][1:]] == [1, 2, 3]
    assert len(Room(tmp_path / "릴스.jsonl").log) == 4
    rooms = json.loads(call("/api/rooms")[1])["rooms"]
    assert rooms[0]["name"] == "릴스" and rooms[0]["count"] == 4


def test_interject_and_stop_while_running(start):
    gate = threading.Event()
    call = start(fake("Claude", gate), fake("Muse", gate))
    call("/api/rooms/a/talk", {"message": "하나", "turns": 6})
    st = json.loads(call("/api/rooms/a/talk", {"message": "둘", "turns": 6})[1])
    assert st["running"] and [m["text"] for m in st["messages"]] == ["하나", "둘"]
    call("/api/rooms/a/stop", {})
    gate.set()
    st = idle(call, "/api/rooms/a")
    assert len(st["messages"]) <= 3 and st["messages"][1]["who"] == USER


def test_failure_is_shown_and_retry_continues(start):
    call = start(fake("Claude"), fake("Muse", fail={"on": True}))
    call("/api/rooms/a/talk", {"message": "안녕", "turns": 2})
    st = idle(call, "/api/rooms/a")
    assert st["error"] == "키 만료" and [m["who"] for m in st["messages"]] == [USER, "Claude"]
    call("/api/rooms/a/talk", {"message": "", "turns": 1})
    st = idle(call, "/api/rooms/a")
    assert not st["error"] and st["messages"][-1]["who"] == "Muse"


def test_rejects_bad_requests(start, tmp_path):
    call = start(fake("Claude"), fake("Muse"))
    assert call("/")[0] == 200
    assert call("/api/rooms", key="x")[0] == 403
    assert call("/api/rooms/a/talk", {"message": "m"}, key="")[0] == 403
    for path, body in [("/api/rooms/..%2Fx/talk", {"message": "m"}), ("/api/rooms/a/talk", {"message": ""}),
                       ("/api/rooms/a/talk", {"message": "m", "turns": 51}), ("/api/rooms/a/talk", [])]:
        assert call(path, body)[0] == 400
    assert list(tmp_path.iterdir()) == []


def test_missing_key_refuses_without_saving(start, tmp_path):
    class NoKey:
        name = "Muse"

        def __init__(self):
            raise MemberError("MODEL_API_KEY 없음")
    call = start(fake("Claude"), NoKey)
    code, body = call("/api/rooms/a/talk", {"message": "안녕"})
    assert code == 400 and "MODEL_API_KEY" in json.loads(body)["error"]
    assert list(tmp_path.iterdir()) == []


def test_daily_limit_survives_restart_and_resets(start, tmp_path):
    for expected in (3, 3):  # 두 번째는 서버를 새로 켠 상황
        call = start(fake("Claude"), fake("Muse"), daily=2)
        call("/api/rooms/a/talk", {"message": "" if (tmp_path / "a.jsonl").exists() else "안녕", "turns": 6})
        st = idle(call, "/api/rooms/a")
        assert len(st["messages"]) == expected and "오늘 한도" in st["error"]
    assert json.loads(call("/api/rooms")[1])["daily"] == {"used": 2, "limit": 2}
    (tmp_path / "usage.json").write_text('{"date": "2000-01-01", "turns": 2}')
    call("/api/rooms/a/talk", {"message": "", "turns": 1})
    assert len(idle(call, "/api/rooms/a")["messages"]) == 4


@pytest.mark.parametrize("name,value", [("GROUP_WEB_KEY", "short"), ("GROUP_DAILY_TURNS", "-1")])
def test_bad_server_settings_refuse_to_start(monkeypatch, tmp_path, name, value):
    monkeypatch.setenv(name, value)
    with pytest.raises(SystemExit, match=name):
        serve(tmp_path, 0, False)
