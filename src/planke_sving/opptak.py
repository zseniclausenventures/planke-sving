"""Finner lydfiler, venter til de er ferdig kopiert, og leser datoen for opptaket."""

import datetime as dt
import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

LYDFORMATER = {
    ".m4a", ".mp3", ".wav", ".aac", ".flac", ".ogg", ".oga", ".opus", ".wma",
    ".aif", ".aiff", ".amr", ".caf", ".3gp", ".3ga", ".mp4", ".m4b", ".webm",
}


@dataclass(frozen=True)
class Avtrykk:
    storrelse: int
    endret_ns: int


def finn_lydfiler(mappe: Path) -> list[Path]:
    """Lydfiler rett i opptaksmappen, eldste først. Undermapper (Transkripsjoner) leses ikke."""
    filer = [
        p for p in mappe.iterdir()
        if p.suffix.lower() in LYDFORMATER and not p.name.startswith((".", "~")) and p.is_file()
    ]
    return sorted(filer, key=lambda p: (p.stat().st_mtime, p.name))


def avtrykk(sti: Path) -> Avtrykk:
    s = sti.stat()
    return Avtrykk(s.st_size, s.st_mtime_ns)


def lesbar(sti: Path) -> bool:
    """Windows nekter å åpne en fil som fortsatt skrives av et annet program."""
    try:
        with open(sti, "rb") as f:
            return bool(f.read(1))
    except OSError:
        return False


class Stabilitet:
    """En fil er ferdig kopiert når størrelse og tid har stått stille i `sekunder`."""

    def __init__(self, sekunder: float = 30.0):
        self.sekunder = sekunder
        self._sett: dict[str, tuple[Avtrykk, float]] = {}

    def er_stabil(self, sti: Path, naa: float) -> bool:
        try:
            a = avtrykk(sti)
        except OSError:
            self._sett.pop(str(sti), None)
            return False
        forrige = self._sett.get(str(sti))
        if forrige is None or forrige[0] != a:
            self._sett[str(sti)] = (a, naa)
            return False
        return a.storrelse > 0 and naa - forrige[1] >= self.sekunder and lesbar(sti)


def fil_id(sti: Path, bit: int = 1024 * 1024) -> str:
    """Kjenner igjen samme opptak selv om filen får nytt navn: størrelse pluss første og siste megabyte."""
    storrelse = sti.stat().st_size
    h = hashlib.sha256(str(storrelse).encode())
    with open(sti, "rb") as f:
        h.update(f.read(bit))
        if storrelse > bit:
            f.seek(max(bit, storrelse - bit))
            h.update(f.read(bit))
    return h.hexdigest()[:24]


# 2026-11-05, 2026.11.05, 2026_11_05 og 20261105
_AAAA = re.compile(r"(?<!\d)(20\d\d)([-._ ]?)(\d\d)\2(\d\d)(?!\d)")
# Samsung Taleopptaker: «Opptak 261105_180312» (ååmmdd_ttmmss)
_AA = re.compile(r"(?<!\d)(\d\d)(\d\d)(\d\d)_\d{6}(?!\d)")
# 05.11.2026
_DDMM = re.compile(r"(?<!\d)(\d{1,2})[-._](\d{1,2})[-._](20\d\d)(?!\d)")


def _dato(aar: int, mnd: int, dag: int) -> dt.date | None:
    try:
        return dt.date(aar, mnd, dag)
    except ValueError:
        return None


def dato_i_navn(navn: str) -> dt.date | None:
    for m in _DDMM.finditer(navn):
        if d := _dato(int(m[3]), int(m[2]), int(m[1])):
            return d
    for m in _AAAA.finditer(navn):
        if d := _dato(int(m[1]), int(m[3]), int(m[4])):
            return d
    # 20261105_180312 har fire siffer i årstallet: ta de åtte første.
    for m in re.finditer(r"(?<!\d)(20\d\d)(\d\d)(\d\d)(?=[_-]\d{4,6}(?!\d))", navn):
        if d := _dato(int(m[1]), int(m[2]), int(m[3])):
            return d
    for m in _AA.finditer(navn):
        if d := _dato(2000 + int(m[1]), int(m[2]), int(m[3])):
            return d
    return None


def opptaksdato(sti: Path, idag: dt.date | None = None) -> dt.date:
    """Dato fra filnavnet, ellers fildatoen, ellers dagens dato."""
    idag = idag or dt.date.today()
    if (d := dato_i_navn(sti.stem)) and d <= idag:
        return d
    try:
        d = dt.date.fromtimestamp(sti.stat().st_mtime)
        if dt.date(2000, 1, 1) <= d <= idag:
            return d
    except (OSError, ValueError, OverflowError):
        pass
    return idag
