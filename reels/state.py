"""이미 사용한 원본 / 게시 이력 (data/state.json)."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path


class State:
    def __init__(self, path: Path):
        self.path = path
        self.data = {"used_sources": [], "posts": []}
        if path.exists():
            self.data.update(json.loads(path.read_text(encoding="utf-8")))

    @property
    def used_ids(self) -> set[str]:
        return set(self.data["used_sources"])

    def mark_used(self, key: str) -> None:
        if key not in self.data["used_sources"]:
            self.data["used_sources"].append(key)

    def add_post(self, source_key: str, source_url: str, result: dict, out_dir: str) -> None:
        self.data["posts"].append({
            "posted_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "source": source_key,
            "source_url": source_url,
            "media_id": result.get("media_id", ""),
            "permalink": result.get("permalink", ""),
            "output": out_dir,
        })

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
