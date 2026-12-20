from datetime import timezone
from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import LongTable, Paragraph, SimpleDocTemplate, TableStyle


def evidence_index(case_id, files):
    output = BytesIO()
    ink = colors.HexColor("#182d29")
    green = colors.HexColor("#145c4c")
    title = ParagraphStyle("Title", fontName="Helvetica-Bold", fontSize=23, leading=27, textColor=ink, spaceAfter=9)
    summary = ParagraphStyle("Summary", fontName="Helvetica", fontSize=10, leading=14, textColor=ink, spaceAfter=17)
    body = ParagraphStyle("Entry", fontName="Helvetica", fontSize=9, leading=13, textColor=ink)
    header = ParagraphStyle("Header", parent=body, fontName="Helvetica-Bold", textColor=colors.white)
    hash_style = ParagraphStyle("Digest", parent=body, fontName="Courier", fontSize=8)
    rows = [[Paragraph(label, header) for label in ("File name", "Uploaded (UTC)", "SHA-256")]]
    for item in files:
        timestamp = item["uploaded_at"].astimezone(timezone.utc).isoformat(timespec="seconds")
        rows.append([
            Paragraph(escape(item["name"]), body),
            Paragraph(timestamp, body),
            Paragraph(item["sha256"], hash_style),
        ])
    if not files:
        rows.append([Paragraph("No evidence uploaded.", body), "", ""])
    table = LongTable(rows, colWidths=[237, 164, 330], repeatRows=1, hAlign="LEFT")
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), green),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#edf5ef")]),
        ("LINEBELOW", (0, 1), (-1, -1), 0.4, colors.HexColor("#cddfd3")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
        ("LEFTPADDING", (0, 0), (-1, -1), 9),
    ]))

    def footer(canvas, document):
        canvas.setFillColor(green)
        canvas.setFont("Helvetica", 8)
        canvas.drawString(48, 29, "FINTRACE · Evidence index")
        canvas.drawRightString(793, 29, f"Page {document.page}")

    document = SimpleDocTemplate(
        output, pagesize=landscape(A4), leftMargin=48, rightMargin=48,
        topMargin=43, bottomMargin=46, title="FINTRACE Evidence Index",
    )
    document.build([
        Paragraph("Evidence index", title),
        Paragraph(f"Case {case_id} · {len(files)} {'file' if len(files) == 1 else 'files'}", summary),
        table,
    ], onFirstPage=footer, onLaterPages=footer)
    return output.getvalue()
