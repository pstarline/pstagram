"""환경 변수(.env)에서 설정을 읽는다. 외부 API 키는 인스타 게시용(공식 Graph API)뿐, Pexels 는 선택."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


@dataclass
class Config:
    # Instagram Graph API (Facebook 로그인 방식, 공식 게시 API)
    ig_user_id: str = ""
    ig_access_token: str = ""
    graph_version: str = "v25.0"
    # 선택: Pexels 무료 스톡 (없으면 내 클립 폴더 → 로컬 생성 배경)
    pexels_api_key: str = ""

    font_name: str = "Noto Sans CJK KR"
    font_dir: str = ""
    music_dir: Path = ROOT / "assets" / "music"
    music_volume: float = 0.12
    output_dir: Path = ROOT / "output"
    state_path: Path = ROOT / "data" / "state.json"

    @classmethod
    def load(cls) -> "Config":
        load_dotenv(ROOT / ".env")
        return cls(
            ig_user_id=_env("IG_USER_ID"),
            ig_access_token=_env("IG_ACCESS_TOKEN"),
            graph_version=_env("GRAPH_API_VERSION", "v25.0"),
            pexels_api_key=_env("PEXELS_API_KEY"),
            font_name=_env("FONT_NAME", "Noto Sans CJK KR"),
            font_dir=_env("FONT_DIR"),
            music_volume=float(_env("MUSIC_VOLUME", "0.12")),
        )

    def require(self, *names: str) -> None:
        missing = [n for n in names if not getattr(self, n)]
        if missing:
            raise SystemExit(f"필수 설정이 비어 있습니다: {', '.join(n.upper() for n in missing)}")
