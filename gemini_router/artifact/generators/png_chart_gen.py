from __future__ import annotations

import io
import matplotlib.pyplot as plt

from ..schemas import PngChartSpec


def generate_png_chart(spec: PngChartSpec) -> bytes:
    fig = plt.figure()
    ax = fig.add_subplot(111)

    if spec.chart_type == "bar":
        ax.bar(spec.x, spec.y)
    else:
        ax.plot(spec.x, spec.y)

    ax.set_title(spec.title)
    if spec.x_label:
        ax.set_xlabel(spec.x_label)
    if spec.y_label:
        ax.set_ylabel(spec.y_label)

    buf = io.BytesIO()
    fig.savefig(buf, format="png", bbox_inches="tight")
    plt.close(fig)
    return buf.getvalue()
