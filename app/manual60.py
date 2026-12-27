"""Illustrated checkpoints for the studio's B1 primitives. No inferred mating faces."""

import io
from . import assembly, craft


def diagram(part):
    from PIL import Image, ImageDraw

    # Static documents use the normal operating palette. No transient alarm state
    # or live controls are embedded in a saved assembly report.
    background, ink, accent = "#030B14", "#E1F2FF", "#4FD6FF"
    image = Image.new("RGB", (960, 448), background)
    pen = ImageDraw.Draw(image)
    w, d, h = assembly.dimensions(part)
    scale = min(640 / w, 320 / d)
    for i in range(0, 960, 32):
        pen.line((i, 0, i, 448), fill="#0A1B2A")
    for j in range(0, 448, 32):
        pen.line((0, j, 960, j), fill="#0A1B2A")

    def bounds(x, y, a, b):
        return (
            round(480 + (x - a / 2) * scale),
            round(210 - (y + b / 2) * scale),
            round(480 + (x + a / 2) * scale),
            round(210 - (y - b / 2) * scale),
        )

    shape = pen.rectangle if part["shape"] == "box" else pen.ellipse
    shape(bounds(0, 0, w, d), fill="#254D68", outline=accent, width=3)
    for hole in part["holes"]:
        x, y, r = hole["x"], hole["y"], hole["diameter"]
        pen.ellipse(bounds(x, y, r, r), fill=background, outline=accent, width=3)
        a, b, _, _ = bounds(x, y, 0, 0)
        pen.line((a - 5, b, a + 5, b), fill=ink, width=2)
        pen.line((a, b - 5, a, b + 5), fill=ink, width=2)
    a, b, c, e = bounds(0, 0, w, d)
    pen.line((a, 389, c, 389), fill=ink, width=2)
    pen.line((128, b, 128, e), fill=ink, width=2)
    for x in (a, c):
        pen.line((x, 383, x, 395), fill=ink, width=2)
    for y in (b, e):
        pen.line((122, y, 134, y), fill=ink, width=2)
    pen.text((480, 414), f"X  {w:g} mm", anchor="mm", fill=ink, font_size=22)
    pen.text((65, 210), f"Y  {d:g}", anchor="mm", fill=ink, font_size=19)
    pen.text((875, 210), f"Z  {h:g}", anchor="mm", fill=ink, font_size=19)
    stream = io.BytesIO()
    image.save(stream, format="PNG")
    stream.seek(0)
    return stream


def illustrated(raw, spec):
    from docx import Document
    from docx.shared import Inches

    doc = Document(io.BytesIO(raw))
    for n, part in enumerate(spec["parts"], 1):
        doc.add_page_break()
        doc.add_heading(f"Montageprüfung {n:02d} · " + part["name"], 1)
        doc.add_paragraph(
            "Lokale Draufsicht in mm · Grundkörper und Bohrungen. Zusätze, Ausschnitte und Drehungen sind in der Skizze ausgeblendet."
        )
        doc.add_picture(diagram(part), width=Inches(5.8))
        doc.add_heading("Vor dem Zusammenbau", 2)
        doc.add_paragraph(
            "1. Grundmaße mit dem Istteil abgleichen. Positionen der "
            + str(len(part["holes"]))
            + " dargestellten Bohrungen gegen die Teileliste prüfen."
        )
        doc.add_paragraph(
            f"2. Bezugspunkt XYZ {part['at']} und Drehung {part['rotate']}° im Zusammenbau kontrollieren."
        )
        doc.add_paragraph(
            "3. Anbauteile, Freigängigkeit, Verbindungsmittel und Toleranzen am vollständigen Modell prüfen. Abweichungen vor der Montage klären."
        )
        doc.add_paragraph("Geprüft von _____________________    Datum __________")
    out = io.BytesIO()
    doc.save(out)
    data = out.getvalue()
    craft.validate_package(data, "docx")
    return data
