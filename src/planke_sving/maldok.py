"""Leser en protokoll i Word som en liste med nummererte blokker (P1, P2, T1 ...).

Den nyeste .docx-protokollen er både innholdsmal og formatmal. Claude ser blokkene med nummer og velger
hvilken blokk hvert nye avsnitt skal ligne på. Koden kopierer så formatet fra akkurat den blokken.
Da følger skrift, nummerering, innrykk og tabeller med, uten at koden vet noe om styrets mal på forhånd.
"""

import re
from pathlib import Path

import docx
from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph

# Kolonner i en aksjonstabell, i den rekkefølgen de prøves mot hver overskrift.
KOLONNER = {
    "nummer": r"^(nr|nummer|#|id|aksjonsnr|aksjonsnummer)\b\.?|^#$",
    "opprinnelig_dato": r"dato|opprettet",
    "frist": r"frist",
    "ansvarlig": r"ansvar",
    "status": r"status",
    "aksjon": r"aksjon|tiltak|oppgave|beskrivelse",
}
LUKKET = r"\b(ferdig|fullført|lukket|utført|avsluttet|ok|utgår)\b"
UTKAST_TITTEL = "Til gjennomgang før godkjenning"


def _tekstdeler(p):
    """(run-element, tekst) for synlig tekst i et avsnitt, også inne i lenker og innsatt tekst."""
    for r in p.iter(qn("w:r")):
        # Tekstbokser er egne avsnitt inne i avsnittet, og hører ikke med her.
        if any(a.tag == qn("w:txbxContent") and p in a.iterancestors() for a in r.iterancestors()):
            continue
        biter = []
        for c in r:
            if c.tag == qn("w:t"):
                biter.append(c.text or "")
            elif c.tag == qn("w:tab"):
                biter.append("\t")
            elif c.tag in (qn("w:br"), qn("w:cr")) and c.get(qn("w:type")) not in ("page", "column"):
                biter.append("\n")
        yield r, "".join(biter)


def er_fet(r) -> bool:
    b = r.find(qn("w:rPr") + "/" + qn("w:b"))
    return b is not None and b.get(qn("w:val")) not in ("0", "false", "off")


def tekst(p, fet: bool = False) -> str:
    """Teksten i et w:p. Med fet=True merkes fet skrift som **slik**."""
    ut, i_fet = [], False
    for r, t in _tekstdeler(p):
        if not t:
            continue
        if fet and t.strip() and er_fet(r) != i_fet:
            ut.append("**")
            i_fet = not i_fet
        ut.append(t)
    if i_fet:
        ut.append("**")
    return "".join(ut)


def har_bilde(p) -> bool:
    return any(True for _ in p.iter(qn("w:drawing"), qn("w:pict"), qn("w:object")))


def har_sideskift(p) -> bool:
    return any(b.get(qn("w:type")) == "page" for b in p.iter(qn("w:br")))


def _flat(element):
    """Avsnitt og tabeller i rekkefølge, også de som ligger i innholdskontroller."""
    for c in element:
        if c.tag in (qn("w:p"), qn("w:tbl")):
            yield c
        elif c.tag == qn("w:sdt"):
            innhold = c.find(qn("w:sdtContent"))
            if innhold is not None:
                yield from _flat(innhold)


def rader(tbl):
    return tbl.findall(qn("w:tr"))


def celler(tr):
    ut = []
    for c in tr:
        if c.tag == qn("w:tc"):
            ut.append(c)
        elif c.tag == qn("w:sdt"):
            ut += c.findall(qn("w:sdtContent") + "/" + qn("w:tc"))
    return ut


def celletekst(tc, fet: bool = False) -> str:
    return "\n".join(tekst(p, fet) for p in tc.iter(qn("w:p"))).strip()


class Maldokument:
    def __init__(self, sti: Path):
        self.sti = Path(sti)
        self.dok = docx.Document(str(sti))
        self.blokker: dict[str, object] = {}
        p = t = 0
        for e in _flat(self.dok.element.body):
            if e.tag == qn("w:p"):
                p += 1
                self.blokker[f"P{p}"] = e
            else:
                t += 1
                self.blokker[f"T{t}"] = e

    def _stil(self, p) -> str:
        stil = Paragraph(p, self.dok).style
        return stil.name if stil is not None else "Normal"

    def _utseende(self, p) -> list[str]:
        """Manuell formatering. Mange protokoller bruker bare «Normal», og da er dette det eneste som skiller en
        overskrift fra vanlig tekst."""
        biter = [r for r, t in _tekstdeler(p) if t.strip()]
        if not biter:
            return []
        ut = []
        if all(er_fet(r) for r in biter):
            ut.append("fet")
        for navn, tag in (("kursiv", "w:i"), ("understreket", "w:u")):
            e = biter[0].find(qn("w:rPr") + "/" + qn(tag))
            if e is not None and e.get(qn("w:val")) not in ("0", "false", "off", "none"):
                ut.append(navn)
        sz = biter[0].find(qn("w:rPr") + "/" + qn("w:sz"))
        if sz is not None:
            ut.append(f"{int(sz.get(qn('w:val'))) / 2:g} pt")
        jc = p.find(qn("w:pPr") + "/" + qn("w:jc"))
        if jc is not None and jc.get(qn("w:val")) in ("center", "right"):
            ut.append("midtstilt" if jc.get(qn("w:val")) == "center" else "høyrestilt")
        return ut

    def topp_og_bunn(self):
        """Avsnitt i alle topptekster og bunntekster som finnes i dokumentet, hver bare én gang."""
        sett = []
        for s in self.dok.sections:
            for del_ in (s.header, s.footer, s.first_page_header, s.first_page_footer,
                         s.even_page_header, s.even_page_footer):
                if del_.is_linked_to_previous or any(del_._element is x for x in sett):
                    continue
                sett.append(del_._element)
                yield from del_._element.iter(qn("w:p"))

    def beskrivelse(self) -> str:
        """Dokumentet slik Claude skal se det, med blokknummer, stil og **fet** skrift."""
        ut = []
        topp = [t for p in self.topp_og_bunn() if (t := tekst(p).strip())]
        if topp:
            ut += ["Topptekst og bunntekst:", *("  " + t for t in topp), ""]
        for id_, e in self.blokker.items():
            if e.tag == qn("w:p"):
                merker = [self._stil(e)]
                if e.find(qn("w:pPr") + "/" + qn("w:numPr")) is not None:
                    merker.append("automatisk nummer/punkt")
                if har_bilde(e):
                    merker.append("bilde")
                if har_sideskift(e):
                    merker.append("sideskift")
                merker += self._utseende(e)
                ut.append(f"{id_} [{', '.join(merker)}] {tekst(e, 'fet' not in merker)}".rstrip())
            else:
                ut.append(f"{id_} [tabell]")
                for i, tr in enumerate(rader(e)):
                    ut.append(f"  rad {i}: " + " | ".join(
                        celletekst(tc, True).replace("\n", " / ") for tc in celler(tr)))
        return "\n".join(ut)

    def ren_tekst(self) -> str:
        ut = []
        for e in self.blokker.values():
            if e.tag == qn("w:p"):
                ut.append(tekst(e))
            else:
                ut += [" | ".join(celletekst(tc).replace("\n", " / ") for tc in celler(tr)) for tr in rader(e)]
        return re.sub(r"\n{3,}", "\n\n", "\n".join(ut)).strip()

    def er_utkast(self) -> bool:
        return UTKAST_TITTEL.lower() in self.ren_tekst().lower()

    def aksjonstabell(self):
        """(tabell, kolonnenummer) for aksjonslisten i malen, ellers None. Den siste som passer, vinner."""
        treff = None
        for e in self.blokker.values():
            if e.tag != qn("w:tbl") or len(rader(e)) < 1:
                continue
            hode = [celletekst(tc).lower() for tc in celler(rader(e)[0])]
            kol = {}
            for i, h in enumerate(hode):
                for felt, monster in KOLONNER.items():
                    if felt not in kol and re.search(monster, h):
                        kol[felt] = i
                        break
            if "nummer" in kol and "aksjon" in kol and ("ansvarlig" in kol or "status" in kol):
                treff = (e, kol)
        return treff

    def apne_aksjoner(self) -> list[tuple[str, str]]:
        if not (t := self.aksjonstabell()):
            return []
        tbl, kol = t
        ut = []
        for tr in rader(tbl)[1:]:
            c = [celletekst(tc) for tc in celler(tr)]
            if len(c) <= max(kol.values()) or not c[kol["nummer"]] or not c[kol["aksjon"]]:
                continue
            status = c[kol["status"]] if "status" in kol else ""
            if re.search(LUKKET, status, re.I) and not re.search(r"\bikke\b", status, re.I):
                continue
            ut.append((c[kol["nummer"]], c[kol["aksjon"]]))
        return ut
