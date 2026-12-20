"""Instagram Graph API (Facebook 로그인 방식) 로 릴스 게시.

흐름: 컨테이너 생성(upload_type=resumable) → rupload.facebook.com 에 로컬 파일 업로드
     → status_code 가 FINISHED 될 때까지 대기 → media_publish
"""
from __future__ import annotations

import logging
import time
from pathlib import Path

import requests

log = logging.getLogger(__name__)


class InstagramUploader:
    def __init__(self, ig_user_id: str, token: str, version: str = "v25.0"):
        self.uid = ig_user_id
        self.token = token
        self.base = f"https://graph.facebook.com/{version}"

    def _check(self, r: requests.Response, what: str) -> dict:
        try:
            data = r.json()
        except ValueError:
            data = {"raw": r.text[:500]}
        if r.status_code >= 400 or "error" in data:
            raise RuntimeError(f"Instagram {what} 실패 {r.status_code}: {data}")
        return data

    def create_container(self, caption: str, share_to_feed: bool = True, ai_label: bool = True,
                         thumb_offset_ms: int | None = None) -> tuple[str, str]:
        params = {
            "media_type": "REELS",
            "upload_type": "resumable",
            "caption": caption,
            "share_to_feed": "true" if share_to_feed else "false",
            "access_token": self.token,
        }
        if ai_label:
            params["is_ai_generated"] = "true"
        if thumb_offset_ms is not None:
            params["thumb_offset"] = str(thumb_offset_ms)
        data = self._check(requests.post(f"{self.base}/{self.uid}/media", data=params, timeout=60),
                           "컨테이너 생성")
        return data["id"], data["uri"]

    def upload_file(self, uri: str, path: Path) -> None:
        size = path.stat().st_size
        with open(path, "rb") as f:
            r = requests.post(uri, data=f, timeout=600, headers={
                "Authorization": f"OAuth {self.token}",
                "offset": "0",
                "file_size": str(size),
            })
        self._check(r, "파일 업로드")

    def wait_ready(self, container_id: str, timeout: int = 600, every: int = 15) -> None:
        deadline = time.time() + timeout
        while time.time() < deadline:
            r = requests.get(f"{self.base}/{container_id}",
                             params={"fields": "status_code,status", "access_token": self.token}, timeout=30)
            data = self._check(r, "상태 조회")
            code = data.get("status_code")
            log.info("컨테이너 상태: %s", code)
            if code == "FINISHED":
                return
            if code in ("ERROR", "EXPIRED"):
                raise RuntimeError(f"인스타 처리 실패: {data}")
            time.sleep(every)
        raise TimeoutError("인스타 영상 처리 대기 시간 초과")

    def publish(self, container_id: str) -> str:
        data = self._check(requests.post(f"{self.base}/{self.uid}/media_publish",
                                         data={"creation_id": container_id, "access_token": self.token},
                                         timeout=60), "게시")
        return data["id"]

    def permalink(self, media_id: str) -> str:
        r = requests.get(f"{self.base}/{media_id}",
                         params={"fields": "permalink", "access_token": self.token}, timeout=30)
        return r.json().get("permalink", "") if r.ok else ""

    def publishing_quota(self) -> dict:
        r = requests.get(f"{self.base}/{self.uid}/content_publishing_limit",
                         params={"fields": "quota_usage,config", "access_token": self.token}, timeout=30)
        return self._check(r, "게시 한도 조회")

    def post_reel(self, path: Path, caption: str, share_to_feed: bool = True, ai_label: bool = True) -> dict:
        cid, uri = self.create_container(caption, share_to_feed, ai_label)
        log.info("컨테이너 %s 생성, 업로드 중 (%.1f MB)", cid, path.stat().st_size / 1e6)
        self.upload_file(uri, path)
        self.wait_ready(cid)
        media_id = self.publish(cid)
        return {"media_id": media_id, "permalink": self.permalink(media_id)}


def from_config(cfg) -> InstagramUploader:
    cfg.require("ig_user_id", "ig_access_token")
    return InstagramUploader(cfg.ig_user_id, cfg.ig_access_token, cfg.graph_version)
