"""Enkel mal som brukes når protokollmappen bare har PDF-er. Innhold og oppbygning hentes da fra PDF-ene."""

from pathlib import Path

import docx
from docx.shared import Cm, Pt


def lag(sti: Path) -> Path:
    d = docx.Document()
    n = d.styles["Normal"]
    n.font.name, n.font.size = "Aptos", Pt(12)
    n.paragraph_format.space_after = Pt(8)
    s = d.sections[0]
    s.page_width, s.page_height = Cm(21), Cm(29.7)
    s.left_margin = s.right_margin = s.top_margin = s.bottom_margin = Cm(2.5)

    def avsnitt(tekst, fet=False, strek=False, pt=None, stil=None):
        r = d.add_paragraph(style=stil).add_run(tekst)
        r.bold, r.underline = fet or None, strek or None
        if pt:
            r.font.size = Pt(pt)

    avsnitt("Tittel på protokollen", fet=True, pt=18)
    avsnitt("Undertittel", fet=True)
    d.add_paragraph()
    avsnitt("Overskrift", fet=True, strek=True)
    avsnitt("Vanlig tekst")
    avsnitt("Punkt i en liste", stil="List Bullet")
    sti.parent.mkdir(parents=True, exist_ok=True)
    d.save(str(sti))
    return sti
