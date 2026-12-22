"""Syntetisk protokollmal og svar. Alle navn, saker og beløp er oppdiktet."""

import datetime as dt
import struct
import zlib
from io import BytesIO

import docx
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

from planke_sving.referat import Aksjon, Blokk, Erstatning, Rad, Referat, Vedtak

DATO = dt.date(2026, 11, 5)


def png(b=120, h=40, farge=(20, 90, 130)):
    def bit(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    raa = b"".join(b"\0" + bytes(farge) * b for _ in range(h))
    return BytesIO(b"\x89PNG\r\n\x1a\n" + bit(b"IHDR", struct.pack(">IIBBBBB", b, h, 8, 2, 0, 0, 0))
                   + bit(b"IDAT", zlib.compress(raa)) + bit(b"IEND", b""))


def _felt(p, kode):
    for type_, tekst in (("begin", None), (None, kode), ("end", None)):
        r = p.add_run()._r
        if type_:
            e = OxmlElement("w:fldChar")
            e.set(qn("w:fldCharType"), type_)
        else:
            e = OxmlElement("w:instrText")
            e.text = tekst
        r.append(e)


def _skygge(celle, fyll):
    s = OxmlElement("w:shd")
    for n, v in (("val", "clear"), ("color", "auto"), ("fill", fyll)):
        s.set(qn(f"w:{n}"), v)
    celle._tc.get_or_add_tcPr().append(s)


def lag_mal(sti, dato="08.10.2026", nr="9/2026", aksjonsstatus=("Åpen", "Åpen", "Ferdig"), aksjonstabell=True):
    d = docx.Document()
    d.styles["Normal"].font.name = "Calibri"
    d.styles["Normal"].font.size = Pt(11)
    s = d.sections[0]
    s.left_margin = s.right_margin = Cm(2.2)
    topp = s.header.paragraphs[0]
    topp.add_run().add_picture(png(), width=Cm(3))
    topp.add_run("\tSameiet Eksempelgården\tMøte ")
    topp.add_run(dato[:5])           # datoen er delt i to biter, slik Word ofte gjør
    topp.add_run(dato[5:])
    bunn = s.footer.paragraphs[0]
    bunn.add_run(f"Protokoll {nr} - side ")
    _felt(bunn, "PAGE")
    t = d.add_heading(f"Protokoll fra styremøte {nr}", 0)
    t.runs[0].font.color.rgb = RGBColor(20, 90, 130)
    for navn, verdi in (("Tid:", f"{dato} kl. 18.00-19.00"), ("Sted:", "Fellesrommet")):
        p = d.add_paragraph()
        p.add_run(navn).bold = True
        p.add_run("\t" + verdi)
    tab = d.add_table(5, 3, style="Table Grid")
    for i, r in enumerate([("Navn", "Rolle", "Til stede"), ("Kari Nordmann", "Styreleder", "Ja"),
                           ("Ola Hansen", "Styremedlem", "Ja"), ("Lise Berg", "Styremedlem", "Ja"),
                           ("Per Dahl", "Styremedlem", "Ja")]):
        for j, v in enumerate(r):
            c = tab.cell(i, j)
            c.paragraphs[0].add_run(v).bold = i == 0
            if i == 0:
                _skygge(c, "D9E8F0")
    d.add_paragraph()
    d.add_heading("Sak 41/26 Godkjenning av innkalling og saksliste", 1)
    d.add_paragraph("Ingen merknader.")
    p = d.add_paragraph()
    p.add_run("Vedtak: ").bold = True
    p.add_run("Innkalling og saksliste godkjennes.")
    d.add_heading("Sak 42/26 Lekkasje i kjeller", 1)
    d.add_paragraph("Det er oppdaget en lekkasje ved vaskerommet.")
    d.add_paragraph("Innhente rørlegger", style="List Bullet")
    if aksjonstabell:
        d.add_heading("Aksjonsliste", 1)
        a = d.add_table(4, 6, style="Table Grid")
        rader = [("Nr.", "Aksjon", "Ansvarlig", "Frist", "Dato", "Status"),
                 ("14", "Tette lekkasje i kjeller", "Ola Hansen", "", "08.10.2026", aksjonsstatus[0]),
                 ("15", "Bestille nye nøkler til sykkelbod", "Lise Berg", "", "10.09.2026", aksjonsstatus[1]),
                 ("13", "Bytte lyspære i trapp", "Per Dahl", "", "10.09.2026", aksjonsstatus[2])]
        for i, r in enumerate(rader):
            for j, v in enumerate(r):
                kjoring = a.cell(i, j).paragraphs[0].add_run(v)
                kjoring.bold, kjoring.font.size = i == 0, Pt(9)
                if i == 0:
                    _skygge(a.cell(i, j), "D9E8F0")
    p = d.add_paragraph("\n______________________\nKari Nordmann, styreleder")
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    d.save(str(sti))
    return sti


TRANSKRIPSJON = {
    "varighet": 1800.0, "talerfeil": None, "talere": ["Taler 1", "Taler 2"], "modell": "test",
    "avsnitt": [
        {"s": 0, "e": 20, "taler": "Taler 1", "t": "Velkommen til styremøte. Jeg heter Kari Nordmann og er styreleder. "
         "Per Dahl har forfall, men styret er beslutningsdyktig. Er innkalling og saksliste i orden?"},
        {"s": 21, "e": 60, "taler": "Taler 1", "t": "Styret vedtar å godta tilbudet fra Malermester Vik på 85 000 kroner."},
        {"s": 61, "e": 70, "taler": "Taler 2", "t": "Lekkasjen er tettet, den saken er ferdig."},
    ],
}


def b(mal, tekst="", rader=()):
    return Blokk(mal=mal, tekst=tekst, rader=[Rad(mal_rad=m, celler=list(c)) for m, *c in rader])


def lag_svar(**endringer):
    data = dict(
        er_styremote=True, motedato="2026-11-05",
        til_gjennomgang=["Beløpet 85 000 kroner er hørt fra opptaket (00:00:21). Sjekk mot tilbudet."],
        blokker=[
            b("P1", "Protokoll fra styremøte 10/2026"), b("P2", "**Tid:**\t05.11.2026 kl. 18.00-18.45"),
            b("P3", "**Sted:**\tFellesrommet"),
            b("T1", rader=[(0, "Navn", "Rolle", "Til stede"), (1, "Kari Nordmann", "Styreleder", "Ja"),
                           (1, "Per Dahl", "Styremedlem", "Forfall")]),
            b("P4"), b("P5", "Sak 43/26 Maling av oppganger"), b("P6", "Styret har mottatt to tilbud."),
            b("P7", "**Vedtak: **Tilbudet fra Malermester Vik godtas. Pris < 100 000 & fast."),
            b("P11", "Aksjonsliste"), b("AKSJONSLISTE"),
            b("P12", "\n______________________\nKari Nordmann, styreleder"),
        ],
        vedtak=[Vedtak(sak="Maling", ordlyd="Tilbudet godtas",
                       sitat="styret vedtar å godta tilbudet fra Malermester Vik")],
        aksjoner=[
            Aksjon(nummer="14", aksjon="Tette lekkasje i kjeller", ansvarlig="Ola Hansen", frist="",
                   opprinnelig_dato="08.10.2026", status="Ferdig"),
            Aksjon(nummer="15", aksjon="Bestille nye nøkler til sykkelbod", ansvarlig="Lise Berg", frist="",
                   opprinnelig_dato="10.09.2026", status="Åpen"),
            Aksjon(nummer="16", aksjon="Bestille maler", ansvarlig="Lise Berg", frist="15.11.2026",
                   opprinnelig_dato="05.11.2026", status="Åpen")],
        topptekst_erstatninger=[Erstatning(fra="08.10.2026", til="05.11.2026"),
                                Erstatning(fra="9/2026", til="10/2026")])
    return Referat(**{**data, **endringer})
