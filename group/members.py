"""그룹 멤버. 각 멤버는 reply(system, messages) -> str 하나만 제공한다."""
from __future__ import annotations

import os

import requests

MUSE_URL = "https://api.meta.ai/v1/chat/completions"
MAX_TOKENS = 16_000  # 두 모델 모두 추론 토큰이 여기에 포함된다


class MemberError(RuntimeError):
    """멤버가 답하지 못함. 이미 오간 대화는 저장돼 있어 이어서 실행할 수 있다."""


class Claude:
    name = "Claude"

    def __init__(self):
        import anthropic
        self._sdk = anthropic
        self.model = os.environ.get("CLAUDE_MODEL") or "claude-opus-5-6"
        self.client = anthropic.Anthropic()
        c = self.client
        if not (c.api_key or c.auth_token or getattr(c, "credentials", None)):
            raise MemberError("Claude 인증이 없습니다. .env 에 ANTHROPIC_API_KEY 를 넣으세요.")

    def reply(self, system: str, messages: list[dict]) -> str:
        try:
            r = self.client.beta.messages.create(
                model=self.model,
                max_tokens=MAX_TOKENS,
                system=system,
                messages=messages,
                output_config={"effort": "medium"},
                cache_control={"type": "ephemeral"},
                # 안전 분류기가 거절하면 같은 호출 안에서 대체 모델이 답한다
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            )
        except self._sdk.AuthenticationError as e:
            raise MemberError("Claude 인증 실패: ANTHROPIC_API_KEY 를 확인하세요.") from e
        except self._sdk.RateLimitError as e:
            raise MemberError("Claude 사용 한도 초과: 잠시 뒤 이어서 실행하세요.") from e
        except self._sdk.APIStatusError as e:
            raise MemberError(f"Claude API 오류 ({e.status_code}): {e.message}") from e
        except self._sdk.APIConnectionError as e:
            raise MemberError(f"Claude 연결 실패: {e}") from e
        text = "".join(b.text for b in r.content if b.type == "text").strip()
        if r.stop_reason != "end_turn" or not text:
            raise MemberError(f"Claude 가 답을 끝내지 못했습니다 (stop_reason={r.stop_reason}).")
        return text


class Muse:
    name = "Muse"

    def __init__(self):
        self.model = os.environ.get("MUSE_MODEL") or "muse-spark-1.3"
        self.key = os.environ.get("MODEL_API_KEY", "").strip()
        if not self.key:
            raise MemberError("Muse 인증이 없습니다. https://dev.meta.ai 에서 키를 만들어 "
                              ".env 에 MODEL_API_KEY 로 넣으세요.")

    def reply(self, system: str, messages: list[dict]) -> str:
        try:
            r = requests.post(
                MUSE_URL,
                headers={"Authorization": f"Bearer {self.key}"},
                json={
                    "model": self.model,
                    "messages": [{"role": "developer", "content": system}, *messages],
                    "max_completion_tokens": MAX_TOKENS,
                    "reasoning_effort": "medium",
                },
                timeout=(10, 300),
            )
        except requests.RequestException as e:
            raise MemberError(f"Muse 연결 실패: {e}") from e
        if not r.ok:
            raise MemberError(f"Muse API 오류 ({r.status_code}): {r.text[:300]}")
        try:
            choice = r.json()["choices"][0]
            text = (choice["message"].get("content") or "").strip()
        except (ValueError, KeyError, IndexError) as e:
            raise MemberError(f"Muse 응답 형식이 예상과 다릅니다: {r.text[:300]}") from e
        if choice.get("finish_reason") != "stop" or not text:
            raise MemberError(f"Muse 가 답을 끝내지 못했습니다 (finish_reason={choice.get('finish_reason')}).")
        return text
