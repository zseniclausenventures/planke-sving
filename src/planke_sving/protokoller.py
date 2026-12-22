"""Finner og leser tidligere protokoller."""

import datetime as dt
import logging
import re
from dataclasses import dataclass
from pathlib import Path

from . import standardmal
from .config import hjem
from .maldok import UTKAST_TITTEL, Maldokument
from .opptak import dato_i_navn

log = logging.getLogger("planke-sving")


@dataclass
class Protokoll:
    sti: Path
    dato: dt.date
    tekst: str


def _nokkel(sti: Path):
    """Nyeste dato først, så høyeste revisjon, og Word foran PDF av samme protokoll."""
    rev = re.search(r"[_ ]rev\.?\s*(\d+)", sti.stem, re.I)
    nr = re.search(r"referat_(\d+)$", sti.stem, re.I)
    return (dato_i_navn(sti.stem), int(rev[1]) if rev else 0, int(nr[1]) if nr else 0, sti.suffix.lower() == ".docx")


def finn(mappe: Path) -> list[Path]:
    """Alle protokoller med dato i navnet, nyeste først."""
    filer = [
        p for p in mappe.rglob("*")
        if p.suffix.lower() in (".docx", ".pdf") and not p.name.startswith(("~$", "."))
        and re.search(r"referat|protokoll", p.stem, re.I) and dato_i_navn(p.stem)
    ]
    return sorted(filer, key=_nokkel, reverse=True)


def les_pdf(sti: Path) -> str:
    from pypdf import PdfReader
    return "\n".join((s.extract_text() or "") for s in PdfReader(str(sti)).pages).strip()


@dataclass
class Historikk:
    protokoller: list[Protokoll]       # nyeste først
    mal: Maldokument                   # nyeste godkjente .docx
    merknader: list[str]               # ting leseren av utkastet må vite

    def mal_aksjoner(self) -> list[tuple[str, str]]:
        """Åpne aksjoner i forrige protokoll, når den er Word og har en gjenkjennelig aksjonstabell."""
        if not self.protokoller or self.protokoller[0].sti != self.mal.sti:
            return []
        return self.mal.apne_aksjoner()


def les(mappe: Path, antall: int) -> Historikk:
    """De nyeste protokollene, én per møtedato. Utkast som ikke er godkjent, brukes verken som mal eller kilde."""
    protokoller, mal, merknader, datoer = [], None, [], set()
    for sti in finn(mappe):
        dato = dato_i_navn(sti.stem)
        trenger_mal = mal is None and sti.suffix.lower() == ".docx"
        if (len(protokoller) >= antall or dato in datoer) and not trenger_mal:
            if mal is not None and len(protokoller) >= antall:
                break
            continue
        try:
            dok = Maldokument(sti) if sti.suffix.lower() == ".docx" else None
            innhold = dok.ren_tekst() if dok else les_pdf(sti)
        except Exception as e:  # én ødelagt fil skal ikke stoppe protokollen
            log.warning("Kunne ikke lese %s: %s", sti.name, e)
            merknader.append(f"Kunne ikke lese den tidligere protokollen {sti.name}.")
            continue
        if UTKAST_TITTEL.lower() in innhold.lower():
            merknader.append(
                f"{sti.name} er fortsatt merket som utkast og er ikke brukt. Aksjoner som bare står der, mangler her.")
            continue
        if not innhold:
            merknader.append(f"{sti.name} har ingen lesbar tekst (skannet PDF?) og er ikke brukt.")
            continue
        if dok and mal is None:
            mal = dok
        if dato not in datoer and len(protokoller) < antall:
            datoer.add(dato)
            protokoller.append(Protokoll(sti, dato, innhold))
    if not protokoller:
        raise RuntimeError("Fant ingen lesbare, godkjente protokoller i protokollmappen.")
    if mal is None:
        mal = Maldokument(standardmal.lag(hjem() / "standardmal.docx"))
        merknader.append("Ingen tidligere protokoll finnes som Word-fil, bare PDF. Utkastet har derfor en enkel standardform.")
    return Historikk(protokoller, mal, merknader)


def ledig_navn(mappe: Path, dato: dt.date) -> list[str]:
    """Navnene i den rekkefølgen de skal prøves: uten tall, så _2, _3 og så videre."""
    grunn = f"{dato:%Y.%m.%d}_Styrereferat"
    return [f"{grunn}.docx"] + [f"{grunn}_{n}.docx" for n in range(2, 1000)]


def lagre_nytt(mappe: Path, dato: dt.date, innhold: bytes) -> Path:
    """Lagrer uten å kunne overskrive: filen opprettes bare hvis navnet er ledig."""
    for navn in ledig_navn(mappe, dato):
        sti = mappe / navn
        try:
            f = open(sti, "xb")
        except FileExistsError:
            continue
        try:
            with f:
                f.write(innhold)
        except OSError:
            sti.unlink(missing_ok=True)  # vår egen halve fil, opprettet to linjer over
            raise
        return sti
    raise RuntimeError("Fant ikke et ledig filnavn.")
