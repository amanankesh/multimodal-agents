# from __future__ import annotations

# import json
# import time
# from dataclasses import dataclass
# from typing import Iterator

# from fastapi.responses import StreamingResponse
# from google.cloud import storage


# @dataclass
# class GcsArtifactRecord:
#     artifact_id: str
#     bucket: str
#     object_name: str
#     meta_object_name: str
#     filename: str
#     content_type: str
#     created: int


# class GcsArtifactStore:
#     def __init__(self, bucket: str, logger):
#         self.bucket_name = bucket
#         self.log = logger
#         self.client = storage.Client()

#     def put(self, artifact_id: str, filename: str, content_type: str, data: bytes) -> GcsArtifactRecord:
#         created = int(time.time())
#         bucket = self.client.bucket(self.bucket_name)

#         object_name = f"artifacts/{artifact_id}/{filename}"
#         meta_object_name = f"artifacts/{artifact_id}/manifest.json"

#         blob = bucket.blob(object_name)
#         blob.upload_from_string(data, content_type=content_type)

#         rec = GcsArtifactRecord(
#             artifact_id=artifact_id,
#             bucket=self.bucket_name,
#             object_name=object_name,
#             meta_object_name=meta_object_name,
#             filename=filename,
#             content_type=content_type,
#             created=created,
#         )

#         bucket.blob(meta_object_name).upload_from_string(
#             json.dumps(rec.__dict__),
#             content_type="application/json",
#         )

#         return rec

#     def get(self, artifact_id: str) -> GcsArtifactRecord:
#         bucket = self.client.bucket(self.bucket_name)
#         meta_blob = bucket.blob(f"artifacts/{artifact_id}/manifest.json")
#         meta = json.loads(meta_blob.download_as_text())
#         return GcsArtifactRecord(**meta)

#     def download_response(self, artifact_id: str) -> StreamingResponse:
#         rec = self.get(artifact_id)
#         bucket = self.client.bucket(self.bucket_name)
#         blob = bucket.blob(rec.object_name)

#         # blob.open gives a file-like object
#         fh = blob.open("rb")

#         def file_iter():
#             while True:
#                 chunk = fh.read(1024 * 1024)
#                 if not chunk:
#                     break
#                 yield chunk

#         headers = {"Content-Disposition": f'attachment; filename="{rec.filename}"'}
#         return StreamingResponse(file_iter(), media_type=rec.content_type, headers=headers)



#####################
# artifact/storage_gcs.py
from __future__ import annotations

import json
import time
from dataclasses import dataclass

from fastapi.responses import StreamingResponse
from google.cloud import storage

from .utils import content_disposition_attachment


@dataclass
class GcsArtifactRecord:
    artifact_id: str
    bucket: str
    object_name: str
    meta_object_name: str
    filename: str
    content_type: str
    created: int


class GCSArtifactStore:
    """
    GCS store compatible with LocalArtifactStore interface:
      - put(artifact_id, filename, content_type, data)
      - get(artifact_id) -> GcsArtifactRecord
      - download_response(artifact_id) -> StreamingResponse
    """
    name = "gcs"

    def __init__(self, bucket: str, prefix: str = "artifacts/"):
        self.bucket_name = bucket
        self.prefix = prefix if prefix.endswith("/") else prefix + "/"
        self.client = storage.Client()
        self.bucket = self.client.bucket(self.bucket_name)

    def _object_name(self, artifact_id: str, filename: str) -> str:
        return f"{self.prefix}{artifact_id}/{filename}"

    def _meta_name(self, artifact_id: str) -> str:
        return f"{self.prefix}{artifact_id}/manifest.json"

    def put(self, artifact_id: str, filename: str, content_type: str, data: bytes) -> GcsArtifactRecord:
        created = int(time.time())
        object_name = self._object_name(artifact_id, filename)
        meta_object_name = self._meta_name(artifact_id)

        blob = self.bucket.blob(object_name)
        blob.upload_from_string(data, content_type=content_type)

        rec = GcsArtifactRecord(
            artifact_id=artifact_id,
            bucket=self.bucket_name,
            object_name=object_name,
            meta_object_name=meta_object_name,
            filename=filename,
            content_type=content_type,
            created=created,
        )

        self.bucket.blob(meta_object_name).upload_from_string(
            json.dumps(rec.__dict__),
            content_type="application/json",
        )

        return rec

    def get(self, artifact_id: str) -> GcsArtifactRecord:
        meta_blob = self.bucket.blob(self._meta_name(artifact_id))
        if not meta_blob.exists():
            raise FileNotFoundError(artifact_id)
        meta = json.loads(meta_blob.download_as_text())
        return GcsArtifactRecord(**meta)

    def download_response(self, artifact_id: str) -> StreamingResponse:
        rec = self.get(artifact_id)
        blob = self.bucket.blob(rec.object_name)
        if not blob.exists():
            raise FileNotFoundError(artifact_id)

        fh = blob.open("rb")

        def file_iter():
            try:
                while True:
                    chunk = fh.read(1024 * 1024)
                    if not chunk:
                        break
                    yield chunk
            finally:
                fh.close()

        headers = {
            "Content-Disposition": content_disposition_attachment(rec.filename),
            "X-Content-Type-Options": "nosniff",
        }
        return StreamingResponse(file_iter(), media_type=rec.content_type, headers=headers)


# Backward-compatible alias (service/routes import this name)
GcsArtifactStore = GCSArtifactStore
