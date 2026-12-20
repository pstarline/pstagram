"""환경 변수(.env)에서 설정을 읽는다."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def _bool(name: str, default: bool) -> bool:
    v = _env(name)
    if not v:
        return default
    return v.lower() in ("1", "true", "yes", "on")


@dataclass
class Config:
    # 유료 API 키
    apify_token: str = ""
    openai_api_key: str = ""
    elevenlabs_api_key: str = ""
    elevenlabs_voice_id: str = ""
    # 무료 API 키
    pexels_api_key: str = ""
    # Instagram Graph API (Facebook 로그인 방식)
    ig_user_id: str = ""
    ig_access_token: str = ""
    graph_version: str = "v25.0"
    ig_ai_label: bool = True
    ig_share_to_feed: bool = True

    # 모델
    openai_model: str = "gpt-5.4-mini"
    transcribe_model: str = "whisper-1"
    elevenlabs_model: str = "eleven_multilingual_v2"

    # 렌더링
    font_name: str = "Noto Sans CJK KR"
    font_dir: str = ""
    music_dir: Path = ROOT / "assets" / "music"
    music_volume: float = 0.12

    # 동작
    language: str = "ko"
    output_dir: Path = ROOT / "output"
    state_path: Path = ROOT / "data" / "state.json"
    sources_path: Path = ROOT / "config" / "sources.json"
    sources: dict = field(default_factory=dict)

    @classmethod
    def load(cls) -> "Config":
        load_dotenv(ROOT / ".env")
        c = cls(
            apify_token=_env("APIFY_TOKEN"),
            openai_api_key=_env("OPENAI_API_KEY"),
            elevenlabs_api_key=_env("ELEVENLABS_API_KEY"),
            elevenlabs_voice_id=_env("ELEVENLABS_VOICE_ID"),
            pexels_api_key=_env("PEXELS_API_KEY"),
            ig_user_id=_env("IG_USER_ID"),
            ig_access_token=_env("IG_ACCESS_TOKEN"),
            graph_version=_env("GRAPH_API_VERSION", "v25.0"),
            ig_ai_label=_bool("IG_AI_LABEL", True),
            ig_share_to_feed=_bool("IG_SHARE_TO_FEED", True),
            openai_model=_env("OPENAI_MODEL", "gpt-5.4-mini"),
            transcribe_model=_env("TRANSCRIBE_MODEL", "whisper-1"),
            elevenlabs_model=_env("ELEVENLABS_MODEL", "eleven_multilingual_v2"),
            font_name=_env("FONT_NAME", "Noto Sans CJK KR"),
            font_dir=_env("FONT_DIR"),
            music_volume=float(_env("MUSIC_VOLUME", "0.12")),
            language=_env("REEL_LANGUAGE", "ko"),
        )
        sp = Path(_env("SOURCES_PATH") or c.sources_path)
        c.sources_path = sp
        if sp.exists():
            c.sources = json.loads(sp.read_text(encoding="utf-8"))
        return c

    def require(self, *names: str) -> None:
        missing = [n for n in names if not getattr(self, n)]
        if missing:
            env_names = ", ".join(n.upper() for n in missing)
            raise SystemExit(f"필수 설정이 비어 있습니다: {env_names} (.env 또는 환경 변수에 넣어주세요)")
