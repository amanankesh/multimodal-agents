from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass
from typing import Tuple, Optional, BinaryIO

from fastapi.responses import StreamingResponse

from .utils import content_disposition_attachment


@dataclass
class LocalArtifactRecord:
    artifact_id: str
    path: str
    filename: str
    content_type: str
    created: int


class LocalArtifactStore:
    def __init__(self, base_dir: str, ttl_hours: int, logger):
        self.base_dir = base_dir
        self.ttl_sec = max(1, ttl_hours) * 3600
        self.log = logger
        os.makedirs(self.base_dir, exist_ok=True)

    def _meta_path(self, artifact_id: str) -> str:
        # Store manifests in a hidden .meta folder to avoid cluttering main output dir
        meta_dir = os.path.join(self.base_dir, ".meta")
        os.makedirs(meta_dir, exist_ok=True)
        return os.path.join(meta_dir, f"{artifact_id}.json")

    def cleanup(self) -> None:
        # best-effort cleanup on each generate
        now = int(time.time())
        meta_dir = os.path.join(self.base_dir, ".meta")
        if not os.path.exists(meta_dir):
            return
        for fn in os.listdir(meta_dir):
            if not fn.endswith(".json"):
                continue
            p = os.path.join(meta_dir, fn)
            try:
                with open(p, "r", encoding="utf-8") as f:
                    meta = json.load(f)
                created = int(meta.get("created", now))
                if now - created > self.ttl_sec:
                    data_path = meta.get("path")
                    if data_path and os.path.exists(data_path):
                        os.remove(data_path)
                    os.remove(p)
            except Exception:
                continue

    def put(self, artifact_id: str, filename: str, content_type: str, data: bytes) -> LocalArtifactRecord:
        self.cleanup()
        created = int(time.time())
        data_path = os.path.join(self.base_dir, f"{artifact_id}-{filename}")

        with open(data_path, "wb") as f:
            f.write(data)

        rec = LocalArtifactRecord(
            artifact_id=artifact_id,
            path=data_path,
            filename=filename,
            content_type=content_type,
            created=created,
        )

        with open(self._meta_path(artifact_id), "w", encoding="utf-8") as f:
            json.dump(rec.__dict__, f)

        return rec

    def get(self, artifact_id: str) -> LocalArtifactRecord:
        with open(self._meta_path(artifact_id), "r", encoding="utf-8") as f:
            meta = json.load(f)
        return LocalArtifactRecord(**meta)

    def download_response(self, artifact_id: str) -> StreamingResponse:
        rec = self.get(artifact_id)
        if not os.path.exists(rec.path):
            raise FileNotFoundError(artifact_id)

        def file_iter():
            with open(rec.path, "rb") as f:
                while True:
                    chunk = f.read(1024 * 1024)
                    if not chunk:
                        break
                    yield chunk

        headers = {
            "Content-Disposition": content_disposition_attachment(rec.filename),
            "X-Content-Type-Options": "nosniff",
        }
        return StreamingResponse(file_iter(), media_type=rec.content_type, headers=headers)
