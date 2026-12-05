"""Generated clips history."""

from __future__ import annotations

import json
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path


@dataclass
class HistoryItem:
    id: str
    text: str
    voice_id: str | None
    voice_name: str
    language: str
    engine: str
    file: str
    duration: float
    created_at: float = field(default_factory=time.time)
    params: dict = field(default_factory=dict)
    elapsed: float = 0.0  # seconds it took to generate


class History:
    def __init__(self, root: Path, max_items: int = 500):
        self.root = root / "history"
        self.root.mkdir(parents=True, exist_ok=True)
        self.index = self.root / "index.json"
        self.max_items = max_items
        self._lock = threading.Lock()
        self._items: list[HistoryItem] = self._load()

    def _load(self) -> list[HistoryItem]:
        if not self.index.exists():
            return []
        try:
            return [HistoryItem(**x) for x in json.loads(self.index.read_text("utf-8"))]
        except Exception:
            return []

    def _flush(self) -> None:
        self.index.write_text(json.dumps([asdict(i) for i in self._items], ensure_ascii=False, indent=1), "utf-8")

    def new_path(self, fmt: str) -> tuple[str, Path]:
        item_id = time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
        return item_id, self.root / f"{item_id}.{fmt}"

    def add(self, item: HistoryItem) -> HistoryItem:
        with self._lock:
            self._items.insert(0, item)
            for old in self._items[self.max_items :]:
                (self.root / old.file).unlink(missing_ok=True)
            self._items = self._items[: self.max_items]
            self._flush()
        return item

    def list(self) -> list[HistoryItem]:
        with self._lock:
            return list(self._items)

    def get(self, item_id: str) -> HistoryItem:
        with self._lock:
            for i in self._items:
                if i.id == item_id:
                    return i
        raise KeyError(item_id)

    def path(self, item: HistoryItem) -> Path:
        return self.root / item.file

    def delete(self, item_id: str) -> None:
        with self._lock:
            keep = []
            for i in self._items:
                if i.id == item_id:
                    (self.root / i.file).unlink(missing_ok=True)
                else:
                    keep.append(i)
            self._items = keep
            self._flush()
