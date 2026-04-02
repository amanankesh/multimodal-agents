# # from __future__ import annotations

# # import asyncio
# # import uuid
# # from typing import Optional

# # from fastapi.responses import StreamingResponse

# # from .schemas import (
# #     ArtifactType, ArtifactGenerateResponse, ArtifactMetadata,
# #     PdfSpec, DocxSpec, XlsxSpec, PptxSpec, PngChartSpec
# # )
# # from .spec_builder import SpecBuilder
# # from .generators.pdf_gen import generate_pdf
# # from .generators.docx_gen import generate_docx
# # from .generators.xlsx_gen import generate_xlsx
# # from .generators.pptx_gen import generate_pptx
# # from .generators.png_chart_gen import generate_png_chart


# # _CONTENT = {
# #     ArtifactType.pdf:  ("application/pdf", ".pdf"),
# #     ArtifactType.docx: ("application/vnd.openxmlformats-officedocument.wordprocessingml.document", ".docx"),
# #     ArtifactType.xlsx: ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", ".xlsx"),
# #     ArtifactType.pptx: ("application/vnd.openxmlformats-officedocument.presentationml.presentation", ".pptx"),
# #     ArtifactType.png_chart: ("image/png", ".png"),
# # }


# # class ArtifactService:
# #     def __init__(
# #         self,
# #         store,
# #         spec_builder: SpecBuilder,
# #         public_base_url: str,
# #         max_mb: int,
# #         timeout_sec: int,
# #         logger,
# #     ):
# #         self.store = store
# #         self.spec_builder = spec_builder
# #         self.public_base_url = (public_base_url or "").rstrip("/")
# #         self.max_bytes = max_mb * 1024 * 1024
# #         self.timeout_sec = timeout_sec
# #         self.log = logger

# #     def _mk_url(self, artifact_id: str) -> str:
# #         path = f"/v1/artifacts/{artifact_id}"
# #         return f"{self.public_base_url}{path}" if self.public_base_url else path

# #     def _filename(self, atype: ArtifactType, meta: Optional[ArtifactMetadata]) -> str:
# #         _, ext = _CONTENT[atype]
# #         if meta and meta.filename:
# #             return meta.filename
# #         title = (meta.title if meta and meta.title else "artifact").strip()
# #         safe = "".join(ch if ch.isalnum() or ch in ("-", "_") else "-" for ch in title).strip("-")
# #         safe = safe[:60] if safe else "artifact"
# #         return f"{safe}{ext}"

# #     async def generate(self, atype: ArtifactType, prompt: str, meta: Optional[ArtifactMetadata]) -> ArtifactGenerateResponse:
# #         artifact_id = uuid.uuid4().hex
# #         content_type, _ = _CONTENT[atype]
# #         filename = self._filename(atype, meta)

# #         async def _do():
# #             # 1) build strict spec
# #             spec = await self.spec_builder.build(atype, prompt, title_hint=(meta.title if meta else None))

# #             # 2) generate bytes
# #             if atype == ArtifactType.pdf:
# #                 data = generate_pdf(spec)  # PdfSpec
# #             elif atype == ArtifactType.docx:
# #                 data = generate_docx(spec)
# #             elif atype == ArtifactType.xlsx:
# #                 data = generate_xlsx(spec)
# #             elif atype == ArtifactType.pptx:
# #                 data = generate_pptx(spec)
# #             elif atype == ArtifactType.png_chart:
# #                 data = generate_png_chart(spec)
# #             else:
# #                 raise ValueError(f"Unsupported type: {atype}")

# #             if len(data) > self.max_bytes:
# #                 raise ValueError(f"Artifact too large: {len(data)} bytes (limit={self.max_bytes})")

# #             # 3) store + return
# #             self.store.put(artifact_id=artifact_id, filename=filename, content_type=content_type, data=data)
# #             return ArtifactGenerateResponse(
# #                 artifact_id=artifact_id,
# #                 type=atype,
# #                 filename=filename,
# #                 content_type=content_type,
# #                 download_url=self._mk_url(artifact_id),
# #             )

# #         try:
# #             return await asyncio.wait_for(_do(), timeout=self.timeout_sec)
# #         except asyncio.TimeoutError:
# #             raise ValueError(f"Artifact generation timed out after {self.timeout_sec}s")

# #     def download_response(self, artifact_id: str) -> StreamingResponse:
# #         return self.store.download_response(artifact_id)





# ################################################
# # artifact/service.py

# from __future__ import annotations

# import io
# import os
# import uuid
# from dataclasses import dataclass
# from typing import Optional, Tuple

# from artifact.schemas import ArtifactGenerateRequest, ArtifactGenerateResponse, ArtifactType

# # Your generators (based on your repo structure / screenshots)
# from artifact.generators.pdf_gen import generate_pdf
# from artifact.generators.docx_gen import generate_docx
# from artifact.generators.xlsx_gen import generate_xlsx
# from artifact.generators.pptx_gen import generate_pptx
# from artifact.generators.png_chart_gen import generate_png_chart


# @dataclass
# class OpenResult:
#     stream: io.BytesIO
#     content_type: str
#     filename: Optional[str] = None


# _CONTENT = {
#     ArtifactType.pdf: ("application/pdf", ".pdf"),
#     ArtifactType.docx: ("application/vnd.openxmlformats-officedocument.wordprocessingml.document", ".docx"),
#     ArtifactType.xlsx: ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", ".xlsx"),
#     ArtifactType.pptx: ("application/vnd.openxmlformats-officedocument.presentationml.presentation", ".pptx"),
#     ArtifactType.png_chart: ("image/png", ".png"),
# }


# class ArtifactService:
#     """
#     Service that:
#     1) takes a prompt
#     2) generates a file (pdf/docx/xlsx/pptx/png)
#     3) stores it (local or gcs)
#     4) returns a stable download URL: /v1/artifacts/{artifact_id}
#     """

#     def __init__(self, store, public_base_url: Optional[str] = None):
#         """
#         store: LocalArtifactStore or GCSArtifactStore (must implement save() and open()).
#         public_base_url:
#           - If None, uses relative /v1/artifacts/{id}
#           - If set, returns absolute link like https://host/v1/artifacts/{id}
#         """
#         self.store = store
#         self.public_base_url = public_base_url

#     async def generate(self, req: ArtifactGenerateRequest) -> ArtifactGenerateResponse:
#         artifact_type = req.type

#         if artifact_type not in _CONTENT:
#             raise ValueError(f"Unsupported artifact type: {artifact_type}")

#         content_type, ext = _CONTENT[artifact_type]

#         # filename selection: metadata.filename > fallback
#         filename = req.metadata.filename or f"artifact{ext}"
#         if not filename.lower().endswith(ext):
#             # enforce correct extension
#             filename = f"{os.path.splitext(filename)[0]}{ext}"

#         # Create ID
#         artifact_id = uuid.uuid4().hex

#         # === Generate bytes ===
#         # IMPORTANT:
#         # Your current generators might accept different inputs.
#         # The simplest stable pattern is: generator(prompt, title?) -> bytes
#         title = req.metadata.title

#         data = await self._generate_bytes(artifact_type, req.prompt, title=title, generation=req.generation)

#         # === Save ===
#         await self.store.save(
#             artifact_id=artifact_id,
#             filename=filename,
#             content_type=content_type,
#             data=data,
#         )

#         # Always serve download via our API (works for private bucket)
#         download_url = self._download_url(artifact_id)

#         return ArtifactGenerateResponse(
#             artifact_id=artifact_id,
#             type=artifact_type,
#             filename=filename,
#             content_type=content_type,
#             download_url=download_url,
#             storage=getattr(self.store, "name", "unknown"),
#             size_bytes=len(data),
#         )

#     async def open(self, artifact_id: str) -> OpenResult:
#         """
#         Called by GET /v1/artifacts/{artifact_id}
#         Must return a file-like stream + content-type + filename
#         """
#         filename, content_type, data = await self.store.open(artifact_id)
#         return OpenResult(stream=io.BytesIO(data), content_type=content_type, filename=filename)

#     def _download_url(self, artifact_id: str) -> str:
#         path = f"/v1/artifacts/{artifact_id}"
#         if self.public_base_url:
#             return f"{self.public_base_url.rstrip('/')}{path}"
#         return path

#     async def _generate_bytes(self, artifact_type: ArtifactType, prompt: str, title: Optional[str], generation=None) -> bytes:
#         """
#         If your generators are synchronous, keep them sync.
#         If any generator is async, just await it.
#         """
#         if artifact_type == ArtifactType.pdf:
#             # generate_pdf should return bytes
#             return generate_pdf(prompt=prompt, title=title)

#         if artifact_type == ArtifactType.docx:
#             return generate_docx(prompt=prompt, title=title)

#         if artifact_type == ArtifactType.xlsx:
#             return generate_xlsx(prompt=prompt, title=title)

#         if artifact_type == ArtifactType.pptx:
#             return generate_pptx(prompt=prompt, title=title)

#         if artifact_type == ArtifactType.png_chart:
#             return generate_png_chart(prompt=prompt, title=title)

#         raise ValueError(f"Unsupported artifact type: {artifact_type}")





###########################################
# artifact/service.py
from __future__ import annotations

import asyncio
import uuid
import logging
from dataclasses import dataclass
from typing import Optional, Tuple, Dict

from fastapi.responses import StreamingResponse

from .schemas import (
    ArtifactType,
    ArtifactMetadata,
    ArtifactGenerateRequest,
    ArtifactGenerateResponse,
)
from .spec_builder import SpecBuilder
from .storage_local import LocalArtifactStore
from .storage_gcs import GcsArtifactStore

from .generators.pdf_gen import generate_pdf_bytes
from .generators.docx_gen import generate_docx
from .generators.xlsx_gen import generate_xlsx
from .generators.pptx_gen import generate_pptx
from .generators.png_chart_gen import generate_png_chart
from .generators.png_gen import generate_png


_CONTENT: Dict[ArtifactType, Tuple[str, str]] = {
    ArtifactType.pdf: ("application/pdf", ".pdf"),
    ArtifactType.docx: ("application/vnd.openxmlformats-officedocument.wordprocessingml.document", ".docx"),
    ArtifactType.xlsx: ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", ".xlsx"),
    ArtifactType.pptx: ("application/vnd.openxmlformats-officedocument.presentationml.presentation", ".pptx"),
    ArtifactType.png: ("image/png", ".png"),
    ArtifactType.png_chart: ("image/png", ".png"),
}


@dataclass
class OpenResult:
    stream: object  # iterator/generator yielding bytes
    content_type: str
    filename: Optional[str] = None


class ArtifactService:
    def __init__(
        self,
        *,
        store: LocalArtifactStore | GcsArtifactStore,
        spec_builder: SpecBuilder,
        public_base_url: str = "",
        max_mb: int = 20,
        timeout_sec: int = 35,
        local_mirror_dir: Optional[str] = None,  # accepted for compatibility; not used in current store
        logger: Optional[logging.Logger] = None,
    ):
        self.store = store
        self.spec_builder = spec_builder
        self.public_base_url = (public_base_url or "").rstrip("/")
        self.max_bytes = max(1, int(max_mb)) * 1024 * 1024
        self.timeout_sec = max(5, int(timeout_sec))
        self.log = logger or logging.getLogger("artifact.service")
        self.local_mirror_dir = local_mirror_dir

    def _mk_url(self, artifact_id: str) -> str:
        path = f"/v1/artifacts/{artifact_id}"
        return f"{self.public_base_url}{path}" if self.public_base_url else path

    def _safe_meta(self, meta: Optional[ArtifactMetadata] | dict) -> Optional[ArtifactMetadata]:
        if meta is None:
            return None
        if isinstance(meta, ArtifactMetadata):
            return meta
        if isinstance(meta, dict):
            return ArtifactMetadata(**meta)
        return None

    def _filename(self, atype: ArtifactType, meta: Optional[ArtifactMetadata]) -> str:
        _, ext = _CONTENT[atype]
        if meta and meta.filename:
            # ensure correct extension
            return meta.filename if meta.filename.lower().endswith(ext) else f"{meta.filename}{ext}"

        title = (meta.title if meta and meta.title else "artifact").strip()
        safe = "".join(ch if ch.isalnum() or ch in ("-", "_") else "-" for ch in title).strip("-")
        safe = safe[:60] if safe else "artifact"
        return f"{safe}{ext}"

    async def generate(self, req: ArtifactGenerateRequest) -> ArtifactGenerateResponse:
        meta = self._safe_meta(req.metadata)
        atype = req.type
        prompt = req.prompt

        artifact_id = uuid.uuid4().hex
        content_type, _ = _CONTENT[atype]
        filename = self._filename(atype, meta)

        async def _do() -> ArtifactGenerateResponse:
            spec = await self.spec_builder.build(atype, prompt, title_hint=(meta.title if meta else None))

            if atype == ArtifactType.pdf:
                data = generate_pdf_bytes(spec)
            elif atype == ArtifactType.docx:
                data = generate_docx(spec)
            elif atype == ArtifactType.xlsx:
                data = generate_xlsx(spec)
            elif atype == ArtifactType.pptx:
                data = generate_pptx(spec)
            elif atype == ArtifactType.png:
                data = generate_png(spec)
            elif atype == ArtifactType.png_chart:
                data = generate_png_chart(spec)
            else:
                raise ValueError(f"Unsupported artifact type: {atype}")

            if len(data) > self.max_bytes:
                raise ValueError(f"Artifact too large: {len(data)} bytes (limit={self.max_bytes})")

            # store.put is file/network I/O -> keep it off event loop
            await asyncio.to_thread(self.store.put, artifact_id, filename, content_type, data)

            return ArtifactGenerateResponse(
                artifact_id=artifact_id,
                type=atype,
                filename=filename,
                content_type=content_type,
                download_url=self._mk_url(artifact_id),
            )

        try:
            return await asyncio.wait_for(_do(), timeout=self.timeout_sec)
        except asyncio.TimeoutError:
            raise ValueError(f"Artifact generation timed out after {self.timeout_sec}s")

    def download_response(self, artifact_id: str) -> StreamingResponse:
        return self.store.download_response(artifact_id)
