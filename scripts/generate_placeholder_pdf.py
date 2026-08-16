"""Generate a placeholder Bewerbungsmappe PDF for local testing."""

from __future__ import annotations

from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT / "attachments" / "Bewerbungsmappe_Le_Do.pdf"


def main() -> None:
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)

    pdf = canvas.Canvas(str(OUTPUT), pagesize=A4)
    width, height = A4

    pdf.setTitle("Bewerbungsmappe – Toan Le & Quyen Do (Platzhalter)")
    pdf.setAuthor("Toan Le und Quyen Do")

    pdf.setFont("Helvetica-Bold", 18)
    pdf.drawString(72, height - 72, "Bewerbungsmappe (Platzhalter)")

    pdf.setFont("Helvetica", 12)
    lines = [
        "Toan Le und Quyen Do",
        "",
        "Dies ist eine automatisch erzeugte Platzhalter-PDF.",
        "Bitte durch die echte Bewerbungsmappe ersetzen:",
        str(OUTPUT),
        "",
        "Enthaltene Unterlagen (Beispiel):",
        "  - Anschreiben",
        "  - Mieterselbstauskunft",
        "  - Gehaltsnachweise",
        "  - Schufa-BonitaetsCheck",
    ]
    y = height - 120
    for line in lines:
        pdf.drawString(72, y, line)
        y -= 18

    pdf.showPage()
    pdf.save()
    print(f"Wrote {OUTPUT}")


if __name__ == "__main__":
    main()
