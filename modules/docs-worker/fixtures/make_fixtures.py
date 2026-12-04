"""Regenerate the simulated fixture documents: `python fixtures/make_fixtures.py`.

All content is invented (source: sim). The PDFs are written by hand so no PDF library is needed.
"""

from __future__ import annotations

from pathlib import Path

HERE = Path(__file__).parent

VET_REPORT_PAGES = [
    [
        "SIMULATED VET REPORT (source: sim)",
        "Cow 0412, visit on 2026-11-28.",
        "Rumen fill low, temperature 39.6 C. Suspected mild ketosis.",
        "Treatment: propylene glycol 300 ml for 3 days.",
    ],
    [
        "Follow-up on 2026-12-01.",
        "Appetite back to normal. Milk yield recovering.",
        "Next check in 7 days.",
    ],
]

LAB_RESULT_AR = """تقرير مخبري محاكى (source: sim)

البقرة 0412، عينة حليب بتاريخ 2026-11-29.
عدد الخلايا الجسدية: 180 ألف خلية لكل مل.

النتيجة: ضمن المعدل الطبيعي، لا يوجد التهاب ضرع.
"""


def _escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def make_pdf(pages: list[list[str]]) -> bytes:
    """A minimal valid PDF: one Helvetica text stream per page (empty list = blank page)."""
    n = len(pages)
    page_ids = [4 + 2 * i for i in range(n)]
    objects: list[bytes] = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{' '.join(f'{p} 0 R' for p in page_ids)}] /Count {n} >>".encode(),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    for i, lines in enumerate(pages):
        content = "BT /F1 12 Tf 72 720 Td 16 TL\n"
        content += "".join(f"({_escape(line)}) Tj T*\n" for line in lines) + "ET"
        data = content.encode("latin-1") if lines else b""
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {page_ids[i] + 1} 0 R >>".encode()
        )
        objects.append(b"<< /Length %d >>\nstream\n" % len(data) + data + b"\nendstream")

    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for num, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % num + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % off for off in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objects) + 1,
        xref,
    )
    return bytes(out)


def main() -> None:
    (HERE / "vet_report_sim.pdf").write_bytes(make_pdf(VET_REPORT_PAGES))
    (HERE / "blank_scan_sim.pdf").write_bytes(make_pdf([[]]))
    (HERE / "lab_result_ar_sim.txt").write_bytes(LAB_RESULT_AR.encode("utf-8"))


if __name__ == "__main__":
    main()
