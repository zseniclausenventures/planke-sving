"""Innstillinger. Alt som er særegent for én maskin eller ett styre, ligger i config.json, aldri i koden."""

import json
import os
import re
from dataclasses import asdict, dataclass, fields
from pathlib import Path

# Google Drive for desktop heter «Min disk» på norsk og «My Drive» på engelsk.
DRIVE_NAVN = ("Min disk", "My Drive")


def hjem() -> Path:
    """Appens egen mappe. PLANKE_SVING_HJEM brukes av testene."""
    return Path(os.environ.get("PLANKE_SVING_HJEM") or Path.home() / ".planke-sving")


@dataclass
class Config:
    opptaksmappe: str
    protokollmappe: str
    modell: str = "claude-sonnet-5-6"
    innsats: str = "medium"
    antall_protokoller: int = 5
    # Tak per protokoll i dollar. Er anslaget høyere, stopper appen og varsler.
    maks_kostnad_usd: float = 2.0
    # Pris i dollar per million tokens (claude-sonnet-5-6, desember 2026). Endres sammen med modellen.
    pris_inn: float = 2.0
    pris_ut: float = 10.0
    # Kortere opptak enn dette regnes ikke som et styremøte.
    min_minutter: float = 5.0
    sprak: str = "no"
    # Tomt betyr Snippmasters eget miljø i ~/.klippverk/venv.
    transkriber_python: str = ""

    def kostnad(self, tokens_inn: int, tokens_ut: int) -> float:
        return (tokens_inn * self.pris_inn + tokens_ut * self.pris_ut) / 1e6

    def opptak(self) -> Path:
        """Opptaksmappen. Den kan ligge i Google Drive, og finnes da ikke før Drive er startet."""
        return _forste_som_finnes(self.opptaksmappe) or Path(os.path.expandvars(self.opptaksmappe)).expanduser()

    def transkripsjoner(self) -> Path:
        return self.opptak() / "Transkripsjoner"

    def protokoller(self) -> Path | None:
        """Protokollmappen, eller None når Google Drive ikke er startet."""
        return _forste_som_finnes(self.protokollmappe)


def _forste_som_finnes(mappe: str) -> Path | None:
    for kandidat in drive_varianter(os.path.expandvars(mappe)):
        sti = Path(kandidat).expanduser()
        try:
            if sti.is_dir():
                return sti
        except OSError:
            continue
    return None


def drive_varianter(sti: str) -> list[str]:
    """Stien slik den står, og deretter med det andre navnet på Drive-roten."""
    ut = [sti]
    for navn in DRIVE_NAVN:
        for annet in DRIVE_NAVN:
            if navn == annet:
                continue
            ny = re.sub(
                r"(^|[\\/])" + re.escape(navn) + r"(?=[\\/]|$)",
                lambda m, annet=annet: m.group(1) + annet,
                sti,
                count=1,
            )
            if ny not in ut:
                ut.append(ny)
    return ut


def les(sti: Path | None = None) -> Config:
    sti = sti or hjem() / "config.json"
    # utf-8-sig: PowerShell 5 skriver gjerne BOM først i filen.
    data = json.loads(sti.read_text(encoding="utf-8-sig"))
    kjente = {f.name for f in fields(Config)}
    return Config(**{k: v for k, v in data.items() if k in kjente})


def skriv(cfg: Config, sti: Path | None = None) -> Path:
    sti = sti or hjem() / "config.json"
    sti.parent.mkdir(parents=True, exist_ok=True)
    skriv_trygt(sti, json.dumps(asdict(cfg), ensure_ascii=False, indent=2) + "\n")
    return sti


def skriv_trygt(sti: Path, tekst: str) -> None:
    """Skriver hele filen eller ingenting, så et strømbrudd aldri etterlater en halv fil."""
    tmp = sti.with_name(sti.name + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(tekst)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, sti)
