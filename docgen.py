"""
docgen.py

Builds a polished .docx from the agent's structured output using
python-docx. Kept separate from agent.py so the "planning/execution"
logic and the "presentation" logic don't get tangled together.
"""

import os
from datetime import date
from docx import Document
from docx.shared import Pt, Inches, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT

ACCENT_COLOR = RGBColor(0x1F, 0x4E, 0x79)


def _style_heading(paragraph, size=16, color=ACCENT_COLOR, bold=True):
    for run in paragraph.runs:
        run.font.size = Pt(size)
        run.font.color.rgb = color
        run.font.bold = bold


def build_docx(
    output_dir: str,
    filename: str,
    title: str,
    document_type: str,
    assumptions: list,
    sections: list,
    tables: list,
) -> str:
    """
    sections: list of {"heading": str, "body": str}
    tables:   list of {"heading": str, "columns": [str], "rows": [[str,...]]}
    """
    os.makedirs(output_dir, exist_ok=True)
    doc = Document()

    # --- Title page ---
    title_p = doc.add_paragraph()
    title_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = title_p.add_run(title)
    run.font.size = Pt(28)
    run.font.bold = True
    run.font.color.rgb = ACCENT_COLOR

    subtitle_p = doc.add_paragraph()
    subtitle_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    sub_run = subtitle_p.add_run(document_type.title())
    sub_run.font.size = Pt(14)
    sub_run.font.italic = True

    date_p = doc.add_paragraph()
    date_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    date_p.add_run(f"Generated on {date.today().strftime('%B %d, %Y')}").font.size = Pt(11)

    doc.add_page_break()

    # --- Assumptions (only shown if the agent had to infer missing info) ---
    if assumptions:
        h = doc.add_heading("Assumptions Made by the Agent", level=1)
        _style_heading(h)
        doc.add_paragraph(
            "The original request was ambiguous or incomplete in places. "
            "To proceed autonomously, the agent made the following reasonable assumptions:"
        )
        for a in assumptions:
            doc.add_paragraph(a, style="List Bullet")
        doc.add_paragraph()

    # --- Content sections ---
    for section in sections:
        h = doc.add_heading(section["heading"], level=1)
        _style_heading(h)
        body = section.get("body", "")
        for para in body.split("\n"):
            if para.strip():
                doc.add_paragraph(para.strip())

    # --- Tables ---
    for tbl in tables:
        h = doc.add_heading(tbl["heading"], level=2)
        _style_heading(h, size=14)
        columns = tbl["columns"]
        rows = tbl["rows"]
        table = doc.add_table(rows=1, cols=len(columns))
        table.style = "Light Grid Accent 1"
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        hdr_cells = table.rows[0].cells
        for i, col in enumerate(columns):
            hdr_cells[i].text = str(col)
            for p in hdr_cells[i].paragraphs:
                for r in p.runs:
                    r.font.bold = True
        for row in rows:
            cells = table.add_row().cells
            for i, val in enumerate(row):
                cells[i].text = str(val)
        doc.add_paragraph()

    # --- Footer note ---
    doc.add_paragraph()
    footer = doc.add_paragraph()
    footer_run = footer.add_run(
        "This document was generated autonomously by an AI agent. "
        "Mock data was used where real data was not available."
    )
    footer_run.font.size = Pt(9)
    footer_run.font.italic = True

    path = os.path.join(output_dir, filename)
    doc.save(path)
    return path