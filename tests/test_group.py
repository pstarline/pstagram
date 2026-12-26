"""그룹 채팅. 로컬 가짜 서버로 실제 HTTP 요청까지 확인한다 (외부 API 없음)."""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from group import __main__ as cli
from group import members
from group.room import USER, Room


class Fake:
    def __init__(self, name):
        self.name, self.seen = name, []

    def reply(self, system, messages):
        self.seen.append(messages)
        return f"[{self.name}] {self.name}{len(self.seen)}"


def test_turns_alternate_and_resume(tmp_path):
    path = tmp_path / "r.jsonl"
    a, b = Fake("Claude"), Fake("Muse")
    room = Room(path)
    room.add(USER, "주제")
    assert [m["who"] for m in room.talk([a, b], 3)] == ["Claude", "Muse", "Claude"]
    assert room.log[1]["text"] == "Claude1"  # 스스로 붙인 이름표는 제거
    room = Room(path)  # 다시 열어도 마지막 AI 다음 차례부터
    room.add(USER, "끼어들기")
    assert [m["who"] for m in room.talk([a, b], 1)] == ["Muse"]
    assert b.seen[-1] == [
        {"role": "user", "content": f"[{USER}] 주제\n\n[Claude] Claude1"},
        {"role": "assistant", "content": "Muse1"},
        {"role": "user", "content": f"[Claude] Claude2\n\n[{USER}] 끼어들기"},
    ]


@pytest.fixture
def server(monkeypatch, tmp_path):
    pytest.importorskip("anthropic")
    calls, muse = [], {"status": 200, "finish": "stop"}

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            calls.append((self.path, dict(self.headers), body))
            code = 200
            if "chat/completions" in self.path:
                code = muse["status"]
                out = {"choices": [{"message": {"content": "뮤즈 답"}, "finish_reason": muse["finish"]}]}
            else:
                out = {"id": "m", "type": "message", "role": "assistant", "model": body["model"],
                       "content": [{"type": "thinking", "thinking": "", "signature": "s"},
                                   {"type": "text", "text": "클로드 답"}],
                       "stop_reason": "end_turn", "stop_sequence": None,
                       "usage": {"input_tokens": 1, "output_tokens": 1}}
            data = json.dumps(out).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_port}"
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setenv("ANTHROPIC_BASE_URL", url)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-claude")
    monkeypatch.setenv("MODEL_API_KEY", "test-muse")
    monkeypatch.delenv("CLAUDE_MODEL", raising=False)
    monkeypatch.delenv("MUSE_MODEL", raising=False)
    monkeypatch.setattr(members, "MUSE_URL", url + "/v1/chat/completions")
    monkeypatch.setattr(cli, "ROOMS", tmp_path)
    monkeypatch.setattr(cli, "load_dotenv", lambda *_: None)
    yield calls, muse
    srv.shutdown()
    srv.server_close()


def test_cli_sends_each_model_the_others_words(server, capsys):
    calls, _ = server
    cli.main(["talk", "안녕", "--turns", "3"])
    (cp, ch, cb), (mp, mh, mb), (_, _, cb2) = calls
    assert cp.startswith("/v1/messages") and mp == "/v1/chat/completions"
    assert mh["Authorization"] == "Bearer test-muse"
    assert "test-muse" not in str(ch) and "test-claude" not in str(mh)
    assert cb["model"] == "claude-opus-5-6" and cb["fallbacks"] == "default"
    assert mb["model"] == "muse-spark-1.3" and mb["messages"][0]["role"] == "developer"
    assert "[Claude] 클로드 답" in mb["messages"][1]["content"]
    assert cb2["messages"][-1] == {"role": "user", "content": "[Muse] 뮤즈 답"}
    assert "뮤즈 답" in capsys.readouterr().out


@pytest.mark.parametrize("bad", [{"status": 500}, {"finish": "length"}])
def test_failure_keeps_transcript_and_resumes(server, tmp_path, bad):
    _, muse = server
    good = dict(muse)
    muse.update(bad)
    with pytest.raises(SystemExit, match="Muse"):
        cli.main(["talk", "안녕"])
    assert [m["who"] for m in Room(tmp_path / "main.jsonl").log] == [USER, "Claude"]
    muse.update(good)
    cli.main(["talk", "--turns", "1"])
    assert Room(tmp_path / "main.jsonl").log[-1]["who"] == "Muse"


@pytest.mark.parametrize("key", ["MODEL_API_KEY", "ANTHROPIC_API_KEY"])
def test_missing_key_stops_before_any_call(server, monkeypatch, tmp_path, key):
    calls, _ = server
    monkeypatch.delenv(key)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))  # 저장된 로그인 프로필을 읽지 않게
    with pytest.raises(SystemExit, match=key):
        cli.main(["talk", "안녕"])
    assert calls == [] and not (tmp_path / "main.jsonl").exists()


@pytest.mark.parametrize("name", ["../x", "a/b", ""])
def test_room_name_cannot_escape(name):
    with pytest.raises(SystemExit):
        cli.main(["show", "--room", name])
