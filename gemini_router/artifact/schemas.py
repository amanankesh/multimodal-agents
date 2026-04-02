# from __future__ import annotations

# from enum import Enum
# from typing import Any, Dict, List, Optional,Literal
# from pydantic import BaseModel, Field


# # class ArtifactType(str, Enum):
# #     pdf = "pdf"
# #     docx = "docx"
# #     xlsx = "xlsx"
# #     pptx = "pptx"
# #     png_chart = "png_chart"


# # class ArtifactMetadata(BaseModel):
# #     title: Optional[str] = None
# #     filename: Optional[str] = None


# # class ArtifactGenerateRequest(BaseModel):
# #     type: ArtifactType
# #     prompt: str = Field(min_length=1)
# #     metadata: Optional[ArtifactMetadata] = None

# ArtifactType = Literal["pdf", "docx", "xlsx", "pptx", "png_chart"]

# class ArtifactMetadata(BaseModel):
#     filename: Optional[str] = None
#     title: Optional[str] = None
#     extra: Dict[str, Any] = Field(default_factory=dict)

# class ArtifactGenerateRequest(BaseModel):
#     type: ArtifactType
#     prompt: str
#     metadata: Optional[ArtifactMetadata] = None


# class ArtifactGenerateResponse(BaseModel):
#     artifact_id: str
#     type: ArtifactType
#     filename: str
#     content_type: str
#     download_url: str


# # -------- Specs (strict JSON targets) --------

# class PdfSpec(BaseModel):
#     title: str
#     bullets: List[str] = Field(default_factory=list)


# class DocxSpec(BaseModel):
#     title: str
#     sections: List[Dict[str, Any]] = Field(default_factory=list)
#     # sections: [{"heading":"...", "bullets":[...]}]


# class XlsxSpec(BaseModel):
#     sheet_name: str = "Sheet1"
#     columns: List[str]
#     rows: List[List[Any]]


# class PptxSlide(BaseModel):
#     title: str
#     bullets: List[str] = Field(default_factory=list)


# class PptxSpec(BaseModel):
#     title: str
#     slides: List[PptxSlide]


# class PngChartSpec(BaseModel):
#     title: str
#     x: List[Any]
#     y: List[float]
#     chart_type: str = "line"   # "line" | "bar"
#     x_label: str = ""
#     y_label: str = ""



################################################################
# artifact/schemas.py
from __future__ import annotations

from enum import Enum
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class ArtifactType(str, Enum):
    pdf = "pdf"
    docx = "docx"
    xlsx = "xlsx"
    pptx = "pptx"
    png = "png"
    png_chart = "png_chart"


class ArtifactMetadata(BaseModel):
    title: Optional[str] = None
    filename: Optional[str] = None
    extra: Dict[str, Any] = Field(default_factory=dict)


class ArtifactGenerateRequest(BaseModel):
    type: ArtifactType
    prompt: str = Field(min_length=1)
    metadata: Optional[ArtifactMetadata] = None


class ArtifactGenerateResponse(BaseModel):
    artifact_id: str
    type: ArtifactType
    filename: str
    content_type: str
    download_url: str
    local_path: Optional[str] = None


# -------- Specs --------
class PdfSpec(BaseModel):
    title: str
    bullets: List[str] = Field(default_factory=list)


class DocxSpec(BaseModel):
    title: str
    sections: List[Dict[str, Any]] = Field(default_factory=list)


class XlsxSpec(BaseModel):
    sheet_name: str = "Sheet1"
    columns: List[str]
    rows: List[List[Any]]


class PptxSlide(BaseModel):
    title: str
    bullets: List[str] = Field(default_factory=list)


class PptxSpec(BaseModel):
    title: str
    slides: List[PptxSlide]


class PngChartSpec(BaseModel):
    title: str
    x: List[Any]
    y: List[float]
    chart_type: str = "line"
    x_label: str = ""
    y_label: str = ""


class PngSpec(BaseModel):
    title: str
    subtitle: str = ""
    sections: List[Dict[str, Any]] = Field(default_factory=list)
    footer: str = ""
