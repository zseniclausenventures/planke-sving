"""Bygger Word-filen: malens stiler, topptekst, bunntekst og logo, med nytt innhold."""

import copy
import io
import logging
import re

import docx
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from .maldok import (UTKAST_TITTEL, Maldokument, celler, celletekst, er_fet, har_bilde, har_sideskift, rader,
                     tekst)
from .referat import AKSJONSLISTE, Referat

log = logging.getLogger("planke-sving")

AKSJONSFELT = [
    ("nummer", "Nr.", 7), ("aksjon", "Aksjon", 37), ("ansvarlig", "Ansvarlig", 15),
    ("frist", "Frist", 13), ("opprinnelig_dato", "Opprinnelig dato", 14), ("status", "Status", 14),
]
_UGYLDIG_XML = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")


# ---------- avsnitt ----------

def _rpr(p, fet: bool):
    """Skriftformatet fra malavsnittet, helst fra et tekststykke med samme fethet."""
    kandidater = [r for r in p.iter(qn("w:r")) if any((t.text or "").strip() for t in r.iter(qn("w:t")))]
    like = [r for r in kandidater if er_fet(r) == fet]
    kilde = (like or kandidater or [None])[0]
    rpr = kilde.find(qn("w:rPr")) if kilde is not None else None
    if rpr is None and not kandidater:
        # Tomt avsnitt: formatet ligger på avsnittsmerket.
        rpr = p.find(qn("w:pPr") + "/" + qn("w:rPr"))
    ny = OxmlElement("w:rPr")
    for c in (rpr if rpr is not None else ()):
        if c.tag not in (qn("w:ins"), qn("w:del"), qn("w:rPrChange")):
            ny.append(copy.deepcopy(c))
    b = ny.find(qn("w:b"))
    if fet and not (b is not None and b.get(qn("w:val")) not in ("0", "false", "off")):
        if b is not None:
            ny.remove(b)
        b = OxmlElement("w:b")
        # w:b skal stå etter rStyle og rFonts for at Word skal godta filen.
        plass = sum(1 for c in ny if c.tag in (qn("w:rStyle"), qn("w:rFonts")))
        ny.insert(plass, b)
    elif not fet and b is not None and er_fet(kilde) and not like:
        ny.remove(b)
    return ny


def _run(t: str, rpr):
    r = OxmlElement("w:r")
    if len(rpr):
        r.append(copy.deepcopy(rpr))
    for bit in re.split(r"(\t|\n)", _UGYLDIG_XML.sub("", t)):
        if bit == "\t":
            r.append(OxmlElement("w:tab"))
        elif bit == "\n":
            r.append(OxmlElement("w:br"))
        elif bit:
            e = OxmlElement("w:t")
            e.text = bit
            e.set(qn("xml:space"), "preserve")
            r.append(e)
    return r


def nytt_avsnitt(malen, innhold: str):
    """Et avsnitt som ser ut som malavsnittet, med ny tekst. Bilder og sideskift i malen beholdes."""
    p = OxmlElement("w:p")
    ppr = malen.find(qn("w:pPr"))
    if ppr is not None:
        ppr = copy.deepcopy(ppr)
        for tag in ("w:sectPr", "w:pPrChange"):
            for e in ppr.findall(qn(tag)):
                ppr.remove(e)
        p.append(ppr)
    if har_bilde(malen) or har_sideskift(malen):
        for r in malen.iter(qn("w:r")):
            if har_bilde(r) or har_sideskift(r):
                r = copy.deepcopy(r)
                for t in r.findall(qn("w:t")):
                    r.remove(t)
                p.append(r)
    # Er hele malavsnittet fett, for eksempel en tabelloverskrift, gjelder det også ny tekst uten merking.
    biter_i_mal = [er_fet(r) for r in malen.iter(qn("w:r")) if any((t.text or "").strip() for t in r.iter(qn("w:t")))]
    if "**" not in innhold and innhold.strip() and biter_i_mal and all(biter_i_mal):
        innhold = f"**{innhold}**"
    for i, bit in enumerate(innhold.split("**")):
        if bit:
            p.append(_run(bit, _rpr(malen, fet=i % 2 == 1)))
    return p


def _fyll_celle(tc, innhold: str):
    malavsnitt = tc.findall(qn("w:p"))
    for e in list(tc):
        if e.tag != qn("w:tcPr"):
            tc.remove(e)
    linjer = innhold.split("\n") if innhold else [""]
    for i, linje in enumerate(linjer):
        m = malavsnitt[min(i, len(malavsnitt) - 1)] if malavsnitt else OxmlElement("w:p")
        tc.append(nytt_avsnitt(m, linje))


def ny_tabell(malen, nye_rader):
    tbl = copy.deepcopy(malen)
    malrader = rader(tbl)
    for tr in malrader:
        tr.getparent().remove(tr)
    for rad in nye_rader:
        tr = copy.deepcopy(malrader[min(max(rad.mal_rad, 0), len(malrader) - 1)])
        tcs = celler(tr)
        verdier = list(rad.celler)
        if len(verdier) > len(tcs):
            log.warning("Tabellrad med for mange celler: slår sammen de siste")
            verdier = verdier[:len(tcs) - 1] + [" ".join(v for v in verdier[len(tcs) - 1:] if v)]
        for tc, v in zip(tcs, verdier + [""] * (len(tcs) - len(verdier))):
            _fyll_celle(tc, v)
        tbl.append(tr)
    return tbl


# ---------- egne tabeller: gjennomgangsboks og aksjonsliste ----------

def _kanter(tag: str, farge: str, bredde: int, sider):
    e = OxmlElement(tag)
    for s in sider:
        k = OxmlElement(f"w:{s}")
        for n, v in (("val", "single"), ("sz", str(bredde)), ("space", "0"), ("color", farge)):
            k.set(qn(f"w:{n}"), v)
        e.append(k)
    return e


def _tekstbredde(dok) -> int:
    s = dok.sections[-1]
    try:
        return int((s.page_width - s.left_margin - s.right_margin) / 635)
    except TypeError:
        return 9070


def _tabell(bredder: list[int], kanter):
    tbl, pr = OxmlElement("w:tbl"), OxmlElement("w:tblPr")
    w = OxmlElement("w:tblW")
    w.set(qn("w:w"), str(sum(bredder)))
    w.set(qn("w:type"), "dxa")
    lay = OxmlElement("w:tblLayout")
    lay.set(qn("w:type"), "fixed")
    marg = OxmlElement("w:tblCellMar")
    for side, v in (("top", 50), ("left", 100), ("bottom", 50), ("right", 100)):
        m = OxmlElement(f"w:{side}")
        m.set(qn("w:w"), str(v))
        m.set(qn("w:type"), "dxa")
        marg.append(m)
    pr.extend([w, kanter, lay, marg])
    grid = OxmlElement("w:tblGrid")
    for b in bredder:
        g = OxmlElement("w:gridCol")
        g.set(qn("w:w"), str(b))
        grid.append(g)
    tbl.extend([pr, grid])
    return tbl


def _celle(bredde: int, avsnitt, fyll: str | None = None):
    tc, pr, w = OxmlElement("w:tc"), OxmlElement("w:tcPr"), OxmlElement("w:tcW")
    w.set(qn("w:w"), str(bredde))
    w.set(qn("w:type"), "dxa")
    pr.append(w)
    if fyll:
        s = OxmlElement("w:shd")
        for n, v in (("val", "clear"), ("color", "auto"), ("fill", fyll)):
            s.set(qn(f"w:{n}"), v)
        pr.append(s)
    tc.append(pr)
    tc.extend(avsnitt)
    return tc


def _enkelt_avsnitt(t: str, fet=False, farge=None, halvpunkt=None, innrykk=False):
    p, ppr = OxmlElement("w:p"), OxmlElement("w:pPr")
    sp = OxmlElement("w:spacing")
    for n, v in (("before", "0"), ("after", "60"), ("line", "240"), ("lineRule", "auto")):
        sp.set(qn(f"w:{n}"), v)
    ppr.append(sp)
    if innrykk:
        ind = OxmlElement("w:ind")
        ind.set(qn("w:left"), "284")
        ind.set(qn("w:hanging"), "284")
        ppr.append(ind)
    p.append(ppr)
    rpr = OxmlElement("w:rPr")
    if fet:
        rpr.append(OxmlElement("w:b"))
    if farge:
        c = OxmlElement("w:color")
        c.set(qn("w:val"), farge)
        rpr.append(c)
    if halvpunkt:
        for tag in ("w:sz", "w:szCs"):
            s = OxmlElement(tag)
            s.set(qn("w:val"), str(halvpunkt))
            rpr.append(s)
    p.append(_run(t, rpr))
    return p


def gjennomgangsboks(punkter: list[str], bredde: int):
    avsnitt = [
        _enkelt_avsnitt("UTKAST", fet=True, farge="B42318", halvpunkt=36),
        _enkelt_avsnitt(UTKAST_TITTEL, fet=True, halvpunkt=24),
    ]
    if punkter:
        avsnitt += [_enkelt_avsnitt("•\t" + t, halvpunkt=20, innrykk=True) for t in punkter]
    else:
        avsnitt.append(_enkelt_avsnitt("Ingen uklare punkter ble funnet. Les likevel gjennom hele protokollen.", halvpunkt=20))
    avsnitt.append(_enkelt_avsnitt(
        "Laget automatisk fra lydopptak. Slett hele denne boksen når protokollen er rettet og godkjent. "
        "Først da brukes den som grunnlag for neste protokoll.", farge="595959", halvpunkt=18))
    tbl = _tabell([bredde], _kanter("w:tblBorders", "B42318", 12, ("top", "left", "bottom", "right")))
    tr = OxmlElement("w:tr")
    tr.append(_celle(bredde, avsnitt, "FEF3F2"))
    tbl.append(tr)
    return tbl


def aksjonstabell(ref: Referat, mal: Maldokument, bredde: int):
    """Seks faste kolonner. Skrift og farger hentes fra malens egen aksjonstabell når den finnes."""
    bredder = [bredde * p // 100 for _, _, p in AKSJONSFELT]
    kanter = _kanter("w:tblBorders", "808080", 4, ("top", "left", "bottom", "right", "insideH", "insideV"))
    tbl = _tabell(bredder, kanter)
    treff = mal.aksjonstabell()
    hode_mal = kropp_mal = fyll = None
    if treff:
        stil = treff[0].find(qn("w:tblPr") + "/" + qn("w:tblStyle"))
        if stil is not None:
            tbl.find(qn("w:tblPr")).insert(0, copy.deepcopy(stil))  # gir samme linjeavstand som malens tabeller
        malrader = rader(treff[0])
        hode = celler(malrader[0])[0]
        hode_mal = hode.find(qn("w:p"))
        shd = hode.find(qn("w:tcPr") + "/" + qn("w:shd"))
        fyll = shd.get(qn("w:fill")) if shd is not None else None
        if len(malrader) > 1:
            kropp_mal = celler(malrader[1])[min(treff[1]["aksjon"], len(celler(malrader[1])) - 1)].find(qn("w:p"))

    def rad(verdier, hoderad):
        tr = OxmlElement("w:tr")
        pr = OxmlElement("w:trPr")
        pr.append(OxmlElement("w:cantSplit"))
        if hoderad:
            pr.append(OxmlElement("w:tblHeader"))
        tr.append(pr)
        malen = hode_mal if hoderad else kropp_mal
        for b, v in zip(bredder, verdier):
            v = v.replace("**", "")
            if malen is not None:
                p = nytt_avsnitt(malen, f"**{v}**" if hoderad and v else v)
            else:
                p = _enkelt_avsnitt(v, fet=hoderad, halvpunkt=19)
            tr.append(_celle(b, [p], (fyll or "E7E6E6") if hoderad else None))
        return tr

    tbl.append(rad([navn for _, navn, _ in AKSJONSFELT], True))
    for a in ref.aksjoner:
        tbl.append(rad([getattr(a, felt) for felt, _, _ in AKSJONSFELT], False))
    if not ref.aksjoner:
        tbl.append(rad(["", "Ingen åpne aksjoner", "", "", "", ""], False))
    return tbl


# ---------- hele dokumentet ----------

def _erstatt(p, fra: str, til: str) -> bool:
    """Bytter tekst i et avsnitt uten å røre felt som sidetall, også når teksten er delt i flere biter."""
    biter = list(p.iter(qn("w:t")))
    alt = "".join(t.text or "" for t in biter)
    start = alt.find(fra)
    if not fra or start < 0:
        return False
    slutt, pos, satt = start + len(fra), 0, False
    for t in biter:
        s = t.text or ""
        a, b = max(start - pos, 0), min(slutt - pos, len(s))
        pos += len(s)
        if a < b:
            t.text = s[:a] + ("" if satt else til) + s[b:]
            t.set(qn("xml:space"), "preserve")
            satt = True
    return True


def bygg(mal: Maldokument, ref: Referat, kontrollfunn: list[str]) -> bytes:
    """Returnerer .docx-filen som bytes. Malfilen på disk røres aldri."""
    dok = docx.Document(str(mal.sti))
    body = dok.element.body
    sect = body.find(qn("w:sectPr"))
    for e in list(body):
        if e is not sect:
            body.remove(e)

    bredde = _tekstbredde(dok)
    punkter = [*ref.til_gjennomgang, *kontrollfunn]
    nye, brukt, liste_satt = [], set(), False
    for b in ref.blokker:
        kode = b.mal.strip().upper()
        if kode == AKSJONSLISTE:
            if not liste_satt:
                nye.append(aksjonstabell(ref, mal, bredde))
                liste_satt = True
            continue
        malen = mal.blokker.get(kode)
        if malen is None:
            log.warning("Ukjent malblokk %r", b.mal)
            malen = next((e for e in mal.blokker.values() if e.tag == qn("w:p") and tekst(e).strip()), None)
            if malen is None or not b.tekst:
                continue
        if malen.tag == qn("w:tbl"):
            if b.rader:
                nye.append(ny_tabell(malen, b.rader))
            elif b.tekst:
                punkter.append(f"Dette passet ikke inn i en tabell og må plasseres for hånd: {b.tekst}")
        else:
            nye.append(nytt_avsnitt(malen, b.tekst))
        brukt.add(kode)
    if not liste_satt:
        nye += [_enkelt_avsnitt("Aksjonsliste", fet=True, halvpunkt=26), aksjonstabell(ref, mal, bredde)]

    # Logoen ligger av og til øverst i selve teksten. Ble den glemt, settes den tilbake.
    logo = []
    for kode, e in mal.blokker.items():
        if e.tag == qn("w:tbl"):
            if har_bilde(e) and kode not in brukt:
                log.warning("Malen har et bilde i tabell %s som ikke er med", kode)
            break
        if har_bilde(e) and kode not in brukt:
            logo.append(nytt_avsnitt(e, ""))
        if tekst(e).strip():
            break

    ut = [gjennomgangsboks(punkter, bredde), _enkelt_avsnitt("")]
    for e in logo + nye:
        # Word slår sammen to tabeller som står rett etter hverandre.
        if e.tag == qn("w:tbl") and ut[-1].tag == qn("w:tbl"):
            ut.append(_enkelt_avsnitt(""))
        ut.append(e)
    if ut[-1].tag == qn("w:tbl"):
        ut.append(_enkelt_avsnitt(""))
    for e in ut:
        sect.addprevious(e) if sect is not None else body.append(e)

    ferdig = Maldokument.__new__(Maldokument)
    ferdig.dok = dok
    for p in ferdig.topp_og_bunn():
        for r in ref.topptekst_erstatninger:
            _erstatt(p, r.fra, r.til)
    dok.core_properties.title = "UTKAST styreprotokoll"
    dok.core_properties.revision = 1
    buf = io.BytesIO()
    dok.save(buf)
    return buf.getvalue()
