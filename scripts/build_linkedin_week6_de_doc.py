"""Week 6 LinkedIn pack — Lectures 6 & 7 (Data Engineering) + ComplyDrive."""

from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Inches, Pt, RGBColor

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "docs" / "linkedin"
OUT = ASSETS / "ComplyDrive_Week6_Lectures6-7_LinkedIn.docx"

POST = """Week 6 — Lectures 6 & 7 turned my driving-school side project into a data engineering problem (not just an API demo).

In Ishango’s Data & AI Production Readiness Programme we covered Lecture 6 (what DE is, the lifecycle, warehouse vs lake vs lakehouse, cloud & IaC) and Lecture 7 (OLTP vs OLAP, ingestion batch vs streaming, modeling, serving data for ML).

That reframed ComplyDrive GH — compliance for licences, roadworthy & insurance at my school in Ghana:

↳ Source — CSV “system of record” (drivers, vehicles, renewal history)
↳ Ingest/Store — load into a pandas-backed store (batch; honest MVP)
↳ Transform — normalize dates, compute OK / due soon / overdue; enrich renewal features for ML
↳ Serve — FastAPI + Gradio for admins & drivers; risk scores for “who to chase first”
↳ Quality — 18 automated tests before I share a URL

The lecture line that stuck: data only creates value when it’s served for something useful. My dashboard isn’t decoration — it’s the serve layer for operations.

Hard truth this week: on Windows, uvicorn wasn’t on PATH. python -m uvicorn was my reminder that production habits show up in small commands.

Grateful to @Ishango.ai @Shadrack Darku @Vincent Aduuna Frimpong @Oliver Angélil — Lecture 8 (Dagster) is next on my list for this same dataset.

Question: When renewals live in WhatsApp threads, what’s your lightest-weight “source system” before a real database?

#DataEngineering #BuildInPublic #GhanaTech #FastAPI #MLOps #Ishango"""


def build() -> None:
    ASSETS.mkdir(parents=True, exist_ok=True)
    doc = Document()
    style = doc.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(11)

    t = doc.add_paragraph()
    t.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = t.add_run("Week 6 — Data Engineering (Lectures 6 & 7) × ComplyDrive GH")
    r.bold = True
    r.font.size = Pt(24)
    r.font.color.rgb = RGBColor(15, 75, 55)

    doc.add_paragraph("LinkedIn post + carousel evidence | saningore").alignment = WD_ALIGN_PARAGRAPH.CENTER
    doc.add_paragraph()

    h = doc.add_paragraph()
    h.add_run("POST (copy to LinkedIn)").bold = True
    for para in POST.split("\n\n"):
        doc.add_paragraph(para)
    doc.add_paragraph()

    h2 = doc.add_paragraph()
    h2.add_run("Carousel order (9 slides)").bold = True
    items = [
        "linkedin-week6-de-lifecycle.jpg — DE lifecycle on your project",
        "linkedin-week6-lecture-bridge.jpg — Lectures 6–7 ↔ ComplyDrive",
        "complydrive-week6-slide1.jpg — product overview",
        "complydrive-dashboard.png — live overdue dashboard",
        "complydrive-driver-portal.png — driver portal",
        "complydrive-api-docs.png — API (mobile-ready)",
        "pytest-summary.png — 18 tests passed",
        "complydrive-week6-slide2.jpg — what you learned",
    ]
    for i in items:
        doc.add_paragraph(i, style="List Bullet")

    doc.add_paragraph()
    h3 = doc.add_paragraph()
    h3.add_run("Gallery").bold = True
    figures = [
        (ASSETS / "linkedin-week6-de-lifecycle.jpg", "Fig 1 — DE lifecycle (ComplyDrive)"),
        (ASSETS / "linkedin-week6-lecture-bridge.jpg", "Fig 2 — Lecture 6 & 7 bridge"),
        (ASSETS / "complydrive-dashboard.png", "Fig 3 — School dashboard (local)"),
        (ASSETS / "complydrive-driver-portal.png", "Fig 4 — Driver portal"),
        (ASSETS / "complydrive-api-docs.png", "Fig 5 — API docs"),
        (ASSETS / "pytest-summary.png", "Fig 6 — Test suite"),
    ]
    for path, cap in figures:
        if path.exists():
            doc.add_picture(str(path), width=Inches(6.2))
            p = doc.add_paragraph(cap)
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.runs[0].italic = True
            doc.add_paragraph()

    doc.add_paragraph(
        "Inspired by learn-in-public patterns from Daniel Nte Daniel, Pedro Coutinho, "
        "Cleavestone Adungo, Kofi Opoku (Ghana), Eliud Koto (Ishango/AIMS), Abhinav Singh, "
        "AVNISH TYAGI, Ama Baduwa Baidoo, Valencia Neema, and Dinesh Appala: "
        "hook → specific tools → one honest failure → outcome → question."
    )
    doc.save(OUT)
    print(OUT)


if __name__ == "__main__":
    build()
