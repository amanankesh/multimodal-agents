# # artifact/routes.py

# from __future__ import annotations

# import os
# from typing import Optional

# from fastapi import APIRouter, FastAPI, HTTPException
# from fastapi.responses import StreamingResponse

# from artifact.schemas import (
#     ArtifactGenerateRequest,
#     ArtifactGenerateResponse,
# )
# from artifact.storage_local import LocalArtifactStore
# from artifact.storage_gcs import GCSArtifactStore
# from artifact.service import ArtifactService


# def build_store():
#     """
#     Choose storage backend based on env.
#     ARTIFACT_STORAGE=local|gcs
#     """
#     storage = os.getenv("ARTIFACT_STORAGE", "local").lower().strip()

#     if storage == "gcs":
#         bucket = os.getenv("GCS_BUCKET")
#         if not bucket:
#             raise ValueError("GCS_BUCKET is required when ARTIFACT_STORAGE=gcs")

#         prefix = os.getenv("GCS_PREFIX", "artifacts/")

#         # If your GCSArtifactStore also needs a project or credentials settings,
#         # add them here as args.
#         return GCSArtifactStore(bucket=bucket, prefix=prefix)

#     # default: local
#     root_dir = os.getenv("ARTIFACT_LOCAL_DIR", "/tmp/artifacts")
#     return LocalArtifactStore(root_dir=root_dir)


# def init_artifact_routes(app: FastAPI) -> None:
#     """
#     Registers artifact routes onto the FastAPI app.
#     This pattern matches your current usage: from artifact.routes import init_artifact_routes
#     """
#     router = APIRouter(tags=["Artifacts"])

#     # Build store and service once at startup
#     store = build_store()
#     service = ArtifactService(store=store)

#     @router.post(
#         "/v1/artifacts/generate",
#         response_model=ArtifactGenerateResponse,
#         summary="Artifacts Generate",
#         description="Direct artifact generation (no chat). Useful for swagger testing OR UI flows where you want a dedicated call.",
#     )
#     async def generate_artifact(req: ArtifactGenerateRequest) -> ArtifactGenerateResponse:
#         """
#         IMPORTANT: req is a Pydantic model.
#         This prevents: `'dict' object has no attribute 'filename'`
#         because req.metadata is parsed into a metadata model.
#         """
#         try:
#             return await service.generate(req)
#         except Exception as e:
#             # Keep this visible during dev
#             raise HTTPException(status_code=500, detail=str(e))

#     @router.get(
#         "/v1/artifacts/{artifact_id}",
#         summary="Artifacts Download",
#         description="Download the artifact bytes. For local store: reads from /tmp/artifacts. For GCS store: streams from GCS object.",
#     )
#     async def download_artifact(artifact_id: str):
#         """
#         Returns raw bytes as a streamed response.
#         """
#         try:
#             obj = await service.open(artifact_id)
#             # obj should contain: (stream/file-like), content_type, filename(optional)
#             # Implemented in service/store.
#             stream = obj.stream
#             content_type = obj.content_type or "application/octet-stream"
#             filename: Optional[str] = getattr(obj, "filename", None)

#             headers = {}
#             if filename:
#                 headers["Content-Disposition"] = f'attachment; filename="{filename}"'

#             return StreamingResponse(stream, media_type=content_type, headers=headers)

#         except FileNotFoundError:
#             raise HTTPException(status_code=404, detail="Artifact not found")
#         except Exception as e:
#             raise HTTPException(status_code=500, detail=str(e))

#     app.include_router(router)





######################################

# artifact/routes.py
from __future__ import annotations

import asyncio
import os
import logging
from typing import Optional

from fastapi import APIRouter, FastAPI, HTTPException
from fastapi.responses import StreamingResponse

from .schemas import ArtifactGenerateRequest, ArtifactGenerateResponse
from .service import ArtifactService
from .spec_builder import SpecBuilder
from .storage_local import LocalArtifactStore
from .storage_gcs import GcsArtifactStore

from google import genai


def _build_genai_client() -> genai.Client:
    # Minimal client builder (Vertex ADC mode)
    # If you use public Gemini API key mode, extend this.
    project = os.getenv("GOOGLE_CLOUD_PROJECT", "")
    location = os.getenv("GOOGLE_CLOUD_LOCATION", "global")
    return genai.Client(vertexai=True, project=project, location=location)


def build_store(logger: logging.Logger):
    # If a bucket is configured, default to GCS unless explicitly overridden.
    bucket_env = os.getenv("ARTIFACT_GCS_BUCKET") or os.getenv("GCS_BUCKET")
    storage = os.getenv("ARTIFACT_STORAGE", "gcs" if bucket_env else "local").lower().strip()

    if storage == "gcs":
        bucket = bucket_env
        if not bucket:
            raise ValueError("ARTIFACT_GCS_BUCKET (or GCS_BUCKET) is required when ARTIFACT_STORAGE=gcs")
        prefix = os.getenv("ARTIFACT_GCS_PREFIX", "artifacts/")
        return GcsArtifactStore(bucket=bucket, prefix=prefix)

    home = os.path.expanduser("~")
    default_local_dir = os.path.join(home, "Downloads", "gemini_artifacts")
    base_dir = os.getenv("ARTIFACT_LOCAL_DIR", default_local_dir)
    ttl_hours = int(os.getenv("ARTIFACT_TTL_HOURS", "72"))
    return LocalArtifactStore(base_dir=base_dir, ttl_hours=ttl_hours, logger=logger)


def init_artifact_routes(app: FastAPI) -> None:
    logger = logging.getLogger("artifact.routes")
    router = APIRouter(tags=["Artifacts"])

    # Build service once
    store = build_store(logger)

    model_decider = os.getenv("MODEL_DECIDER", "gemini-3-flash-preview")
    session_only = os.getenv("ARTIFACTS_SESSION_ONLY", "true").lower() == "true"
    spec_builder = SpecBuilder(
        client_provider=_build_genai_client,
        model_decider=model_decider,
        logger=logger,
        session_only=session_only,
    )

    public_base_url = os.getenv("ARTIFACT_PUBLIC_BASE_URL", "")
    max_mb = int(os.getenv("ARTIFACT_MAX_MB", "20"))
    timeout_sec = int(os.getenv("ARTIFACT_TIMEOUT_SEC", "35"))
    local_mirror_dir = os.getenv("ARTIFACT_LOCAL_MIRROR_DIR", store.base_dir if hasattr(store, "base_dir") else "")

    service = ArtifactService(
        store=store,
        spec_builder=spec_builder,
        public_base_url=public_base_url,
        max_mb=max_mb,
        timeout_sec=timeout_sec,
        local_mirror_dir=local_mirror_dir,
        logger=logger,
    )
    app.state.artifact_service = service

    @router.post(
        "/v1/artifacts/generate",
        response_model=ArtifactGenerateResponse,
        summary="Artifacts Generate",
    )
    async def generate_artifact(req: ArtifactGenerateRequest) -> ArtifactGenerateResponse:
        try:
            return await service.generate(req)
        except Exception as e:
            raise HTTPException(status_code=500, detail=str(e))

    @router.get("/v1/artifacts/{artifact_id}", summary="Artifacts Download")
    async def download_artifact(artifact_id: str) -> StreamingResponse:
        try:
            return await asyncio.to_thread(service.download_response, artifact_id)
        except FileNotFoundError:
            raise HTTPException(status_code=404, detail="Artifact not found")
        except Exception as e:
            raise HTTPException(status_code=500, detail=str(e))

    app.include_router(router)
