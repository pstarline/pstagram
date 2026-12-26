"""Muse 와 Claude 의 그룹 채팅.

  python -m group talk "주제"                 # 새 대화 (기본 방 main, 6마디)
  python -m group talk "내 의견은..."          # 같은 방에 끼어들고 이어서 대화
  python -m group talk                       # 말 없이 이어서 대화
  python -m group talk "주제" --room 릴스 --turns 10 --first muse
  python -m group show [--room 릴스]          # 지난 대화 보기
  python -m group web [--lan]                # 브라우저 채팅 화면 (--lan: 같은 와이파이의 휴대폰에서도)
"""
from __future__ import annotations

import argparse
import re

from dotenv import load_dotenv

from reels.config import ROOT

from .members import Claude, MemberError, Muse
from .room import USER, Room

ROOMS = ROOT / "output" / "groups"  # output/ 은 git 에 올라가지 않는다


def room_name(s: str) -> str:
    if not re.fullmatch(r"[\w-]+", s):
        raise argparse.ArgumentTypeError("방 이름은 글자, 숫자, -, _ 만 쓸 수 있습니다.")
    return s


def turn_count(s: str) -> int:
    if not s.isdecimal() or not 1 <= int(s) <= 50:
        raise argparse.ArgumentTypeError("1~50 사이 숫자여야 합니다.")
    return int(s)


def show(msg: dict) -> None:
    print(f"\n[{msg['who']}]\n{msg['text']}", flush=True)


def main(argv=None):
    p = argparse.ArgumentParser(prog="group", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("talk")
    t.add_argument("message", nargs="?", default="")
    t.add_argument("--turns", type=turn_count, default=6, help="AI 가 말하는 총 횟수 (1~50, 기본 6)")
    t.add_argument("--first", choices=["claude", "muse"], default="claude", help="새 방에서 먼저 말할 쪽")
    s = sub.add_parser("show")
    for x in (t, s):
        x.add_argument("--room", type=room_name, default="main")
    w = sub.add_parser("web")
    w.add_argument("--port", type=int, default=8000)
    w.add_argument("--lan", action="store_true", help="같은 네트워크의 다른 기기에서도 접속 허용")
    args = p.parse_args(argv)

    if args.cmd == "web":
        from .web import serve
        load_dotenv(ROOT / ".env")
        serve(ROOMS, args.port, args.lan)
        return

    room = Room(ROOMS / f"{args.room}.jsonl")
    if args.cmd == "show":
        if not room.log:
            raise SystemExit(f"'{args.room}' 방에 대화가 없습니다.")
        for m in room.log:
            show(m)
        return

    message = args.message.strip()
    if not message and not room.log:
        raise SystemExit('새 방입니다. 주제를 적어 주세요: python -m group talk "주제"')
    load_dotenv(ROOT / ".env")
    try:
        members = [Claude(), Muse()]  # 한쪽 키만 있으면 비용이 나가기 전에 멈춘다
    except MemberError as e:
        raise SystemExit(str(e))
    if args.first == "muse":
        members.reverse()
    try:
        if message:
            show(room.add(USER, message))
        for m in room.talk(members, args.turns):
            show(m)
    except MemberError as e:
        raise SystemExit(f"\n{e}\n지금까지의 대화는 저장됩니다. 해결 후 `python -m group talk --room {args.room}` 로 이어가세요.")
    except KeyboardInterrupt:
        raise SystemExit("\n멈췄습니다. 지금까지의 대화는 저장됐습니다.")


if __name__ == "__main__":
    main()
