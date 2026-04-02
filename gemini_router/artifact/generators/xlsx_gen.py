from __future__ import annotations

import io
from openpyxl import Workbook

from ..schemas import XlsxSpec


def generate_xlsx(spec: XlsxSpec) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = spec.sheet_name[:31]

    ws.append([str(c) for c in spec.columns])
    for r in spec.rows[:5000]:
        ws.append(list(r))

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
