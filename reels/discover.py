"""Apify 스크레이퍼로 해외 바이럴 숏폼(TikTok / Instagram Reels)을 찾는다."""
from __future__ import annotations

import logging
from dataclasses import asdict, dataclass
from datetime import datetime, timezone

import requests

log = logging.getLogger(__name__)

APIFY_BASE = "https://api.apify.com/v2"


@dataclass
class Candidate:
    id: str
    platform: str
    url: str
    video_url: str
    caption: str
    views: int
    likes: int
    comments: int
    shares: int
    duration: float
    created_at: str  # ISO 8601 UTC, 예: "2026-12-01T08:30:00+00:00" (모르면 "")

    @property
    def engagement_rate(self) -> float:
        if self.views <= 0:
            return 0.0
        return (self.likes + self.comments * 2 + self.shares * 3) / self.views

    @property
    def score(self) -> float:
        # 조회수 기반 + 참여율 가중. 저장/공유가 많을수록 "따라 만들 가치"가 높다.
        return self.views * (1 + 10 * min(self.engagement_rate, 0.5))

    def to_dict(self) -> dict:
        d = asdict(self)
        d["score"] = round(self.score)
        d["engagement_rate"] = round(self.engagement_rate, 4)
        return d


def run_actor(actor: str, actor_input: dict, token: str, timeout: int = 300) -> list[dict]:
    """Apify 액터를 동기 실행하고 데이터셋 아이템을 돌려준다."""
    actor_path = actor.replace("/", "~")
    url = f"{APIFY_BASE}/acts/{actor_path}/run-sync-get-dataset-items"
    log.info("Apify 실행: %s", actor)
    r = requests.post(
        url,
        params={"timeout": timeout},
        headers={"Authorization": f"Bearer {token}"},
        json=actor_input,
        timeout=timeout + 60,
    )
    if r.status_code >= 400:
        raise RuntimeError(f"Apify {actor} 실패 {r.status_code}: {r.text[:500]}")
    data = r.json()
    return data if isinstance(data, list) else []


def _first(d: dict, *keys, default=None):
    for k in keys:
        cur = d
        ok = True
        for part in k.split("."):
            if isinstance(cur, dict) and part in cur and cur[part] not in (None, ""):
                cur = cur[part]
            else:
                ok = False
                break
        if ok:
            return cur
    return default


def _int(v) -> int:
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return 0


def _iso(v) -> str:
    if v in (None, ""):
        return ""
    if isinstance(v, (int, float)):
        return datetime.fromtimestamp(v, tz=timezone.utc).isoformat()
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00")).astimezone(timezone.utc).isoformat()
    except ValueError:
        return ""


def normalize(item: dict) -> Candidate | None:
    """TikTok(clockworks) / Instagram(apify) 스크레이퍼 출력을 공통 형태로 바꾼다."""
    if item.get("error") or item.get("errorDescription"):
        return None
    url = _first(item, "webVideoUrl", "url", "postUrl", default="")
    if not url:
        return None
    platform = "tiktok" if "tiktok.com" in url else "instagram" if "instagram.com" in url else "other"
    media_urls = item.get("mediaUrls") or []
    video_url = _first(item, "videoUrl", "video_url", default="") or (media_urls[0] if media_urls else "")
    if platform == "instagram" and not (video_url or item.get("type") in ("Video", "Reel", "clips")
                                        or item.get("productType") == "clips"):
        return None  # 이미지 게시물 제외
    return Candidate(
        id=str(_first(item, "id", "shortCode", "shortcode", default=url)),
        platform=platform,
        url=url,
        video_url=video_url,
        caption=str(_first(item, "text", "caption", "desc", default="")),
        views=_int(_first(item, "playCount", "videoPlayCount", "videoViewCount", "viewCount", "plays", default=0)),
        likes=_int(_first(item, "diggCount", "likesCount", "likeCount", default=0)),
        comments=_int(_first(item, "commentCount", "commentsCount", default=0)),
        shares=_int(_first(item, "shareCount", "sharesCount", "reshareCount", default=0)),
        duration=float(_first(item, "videoMeta.duration", "videoDuration", "duration", default=0) or 0),
        created_at=_iso(_first(item, "createTimeISO", "timestamp", "takenAt", "createTime", default="")),
    )


def rank(cands: list[Candidate], filters: dict, used_ids: set[str], now: datetime | None = None) -> list[Candidate]:
    now = now or datetime.now(timezone.utc)
    min_views = int(filters.get("min_views", 0))
    max_dur = float(filters.get("max_duration", 90))
    min_dur = float(filters.get("min_duration", 5))
    max_age = filters.get("max_age_days")
    seen: set[str] = set()
    out = []
    for c in cands:
        key = f"{c.platform}:{c.id}"
        if key in used_ids or key in seen:
            continue
        seen.add(key)
        if c.views < min_views:
            continue
        if c.duration and not (min_dur <= c.duration <= max_dur):
            continue
        if max_age and c.created_at:
            age = (now - datetime.fromisoformat(c.created_at)).days
            if age > int(max_age):
                continue
        out.append(c)
    return sorted(out, key=lambda c: c.score, reverse=True)


def discover(cfg, used_ids: set[str]) -> list[Candidate]:
    cfg.require("apify_token")
    sources = cfg.sources.get("sources", [])
    if not sources:
        raise SystemExit(f"{cfg.sources_path} 에 sources 가 없습니다.")
    cands: list[Candidate] = []
    for src in sources:
        if src.get("enabled", True) is False:
            continue
        try:
            items = run_actor(src["actor"], src.get("input", {}), cfg.apify_token)
        except Exception as e:  # 한 소스가 실패해도 나머지는 계속
            log.warning("소스 실패 (%s): %s", src.get("actor"), e)
            continue
        for it in items:
            c = normalize(it)
            if c:
                cands.append(c)
        log.info("%s → %d개", src["actor"], len(items))
    return rank(cands, cfg.sources.get("filters", {}), used_ids)
