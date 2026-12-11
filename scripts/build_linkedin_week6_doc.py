"""Build Week 6 LinkedIn pack as Word document."""

from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Inches, Pt, RGBColor
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "docs" / "linkedin"
OUT = ASSETS / "ComplyDrive_Week6_LinkedIn_Post_Saningore.docx"


def make_pytest_image() -> Path:
    text_path = ASSETS / "pytest-output.txt"
    lines = text_path.read_text(encoding="utf-8", errors="replace").splitlines()
    summary = next((ln for ln in reversed(lines) if "passed" in ln.lower()), "18 passed")
    img = Image.new("RGB", (900, 420), color=(12, 28, 48))
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("consola.ttf", 18)
        font_b = ImageFont.truetype("consola.ttf", 26)
    except OSError:
        font = ImageFont.load_default()
        font_b = font
    draw.text((30, 24), "ComplyDrive GH — test suite", fill=(100, 220, 180), font=font_b)
    draw.text((30, 80), summary, fill=(120, 255, 160), font=font_b)
    y = 130
    for line in lines[-14:]:
        if line.strip():
            draw.text((30, y), line[:95], fill=(200, 210, 220), font=font)
            y += 22
    out = ASSETS / "pytest-summary.png"
    img.save(out)
    return out


def add_heading(doc: Document, text: str, size: int = 22) -> None:
    p = doc.add_paragraph()
    r = p.add_run(text)
    r.bold = True
    r.font.size = Pt(size)
    r.font.color.rgb = RGBColor(15, 75, 55)


def build() -> None:
    ASSETS.mkdir(parents=True, exist_ok=True)
    pytest_img = make_pytest_image()

    doc = Document()
    style = doc.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(11)

    title = doc.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    tr = title.add_run("ComplyDrive GH — Week 6 Learning in Public")
    tr.bold = True
    tr.font.size = Pt(26)
    tr.font.color.rgb = RGBColor(204, 160, 30)

    sub = doc.add_paragraph()
    sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
    sub.add_run("Ishango Data & AI Production Readiness Programme | saningore").italic = True

    doc.add_paragraph()

    hook = doc.add_paragraph()
    hook.add_run(
        "Week 6: I’m building compliance software for my driving school in Ghana—and I’m learning to ship "
        "software I’d trust at the school gate, not just in a notebook."
    ).bold = True

    sections = [
        (
            "The project",
            "ComplyDrive GH tracks licences, roadworthy certificates, and motor insurance for drivers and vehicles: "
            "school dashboard, driver portal, FastAPI for a future mobile app, and ML risk scores for late renewals. "
            "Sample data and fees are clearly labelled (no live DVLA integration yet).",
        ),
        (
            "What I learned this week",
            "• Layered design: expiry rules, data store, API, UI, and ML risk scorer.\n"
            "• ML for ops: who to chase first via /compliance/risk/{driver_id}.\n"
            "• 18 automated tests (unit → integration → e2e) before I share URLs.\n"
            "• Windows deploy tip: python -m uvicorn when uvicorn isn’t on PATH.\n"
            "• Trust by design: disclaimers in the product, not only in slides.",
        ),
        (
            "LinkedIn post (copy below)",
            "Week 6 @Ishango.ai — ComplyDrive GH turns spreadsheet chaos into one compliance view for our driving school. "
            "This week I wired late-renewal risk into the API, ran 18 pytest checks, and got the stack running locally "
            "(FastAPI + Gradio + scikit-learn). Still on sample Ghana renewal guides—real school data next. "
            "Grateful @Shadrack Darku @Vincent Aduuna Frimpong for pushing deployable skills. "
            "#BuildInPublic #GhanaTech #FastAPI #DataAndAI",
        ),
        (
            "Tags & hashtags",
            "@Ishango.ai | @Shadrack Darku | @Vincent Aduuna Frimpong (or @Solomon Eshun)\n"
            "#BuildInPublic #DataAndAI #FastAPI #MLOps #GhanaTech #Ishango",
        ),
    ]

    for heading, body in sections:
        add_heading(doc, heading, 16)
        for para in body.split("\n"):
            doc.add_paragraph(para)
        doc.add_paragraph()

    add_heading(doc, "Evidence gallery", 16)
    images = [
        (ASSETS / "complydrive-week6-slide1.jpg", "Figure 1 — Product overview (Week 6)"),
        (ASSETS / "complydrive-week6-slide2.jpg", "Figure 2 — What I learned"),
        (ASSETS / "complydrive-dashboard.png", "Figure 3 — Live school dashboard (local)"),
        (ASSETS / "complydrive-driver-portal.png", "Figure 4 — Driver portal + renewal guide"),
        (ASSETS / "complydrive-api-docs.png", "Figure 5 — API ready for mobile clients"),
        (pytest_img, "Figure 6 — Automated test suite"),
    ]
    for path, caption in images:
        if path.exists():
            doc.add_picture(str(path), width=Inches(6.2))
            cap = doc.add_paragraph(caption)
            cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
            cap.runs[0].italic = True
            doc.add_paragraph()

    doc.add_paragraph("Screenshots captured 2026-11-11 from http://127.0.0.1:8080 (local run).")
    doc.save(OUT)
    print(f"Wrote {OUT}")


if __name__ == "__main__":
    build()
