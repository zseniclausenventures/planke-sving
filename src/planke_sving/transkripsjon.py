"""Starter transkriberingen i Snippmasters Python-miljø og lagrer resultatet."""

import contextlib
import json
import logging
import os
import subprocess
import sys
import time
from pathlib import Path

from .config import Config, hjem, skriv_trygt

log = logging.getLogger("planke-sving")


def snippmaster_python(cfg: Config) -> Path:
    if cfg.transkriber_python:
        return Path(os.path.expandvars(cfg.transkriber_python)).expanduser()
    venv = Path.home() / ".klippverk" / "venv"
    return venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


@contextlib.contextmanager
def hold_vaaken():
    """Hindrer at Windows går i dvale mens et opptak behandles."""
    if sys.platform != "win32":
        yield
        return
    import ctypes
    FORTSETT, SYSTEM = 0x80000000, 0x00000001
    ctypes.windll.kernel32.SetThreadExecutionState(FORTSETT | SYSTEM)
    try:
        yield
    finally:
        ctypes.windll.kernel32.SetThreadExecutionState(FORTSETT)


def transkriber(cfg: Config, lydfil: Path, id_: str) -> dict:
    """Transkripsjonen som dict. Er opptaket alt transkribert, brukes den lagrede."""
    lager = hjem() / "transkripsjoner" / f"{id_}.json"
    if not lager.exists():
        python = snippmaster_python(cfg)
        if not python.exists():
            raise RuntimeError(f"Fant ikke Snippmasters Python-miljø: {python}. Åpne Snippmaster og fullfør oppsettet.")
        lager.parent.mkdir(parents=True, exist_ok=True)
        flagg = 0
        if sys.platform == "win32":
            # Uten konsollvindu, og med lav prioritet så maskinen kan brukes imens.
            flagg = subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS
        siste = []
        with hold_vaaken(), subprocess.Popen(
            [str(python), str(Path(__file__).with_name("transkriber.py")), str(lydfil), str(lager),
             "--sprak", cfg.sprak],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace", creationflags=flagg,
            env={**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"},
        ) as p:
            for linje in p.stdout:
                if linje := linje.strip():
                    log.info("transkribering: %s", linje)
                    siste = [*siste[-4:], linje]
        if p.returncode != 0 or not lager.exists():
            raise RuntimeError("Transkriberingen feilet: " + (" | ".join(siste)[-400:] or f"kode {p.returncode}"))
    return json.loads(lager.read_text(encoding="utf-8"))


def glem(id_: str) -> None:
    """Sletter mellomlageret for ett opptak når protokollen er ferdig. Tekstfilen i opptaksmappen blir liggende."""
    (hjem() / "transkripsjoner" / f"{id_}.json").unlink(missing_ok=True)


def rydd_gamle(dager: float = 14) -> None:
    """Mellomlagrede transkripsjoner, også av private opptak, skal ikke bli liggende skjult på maskinen."""
    grense = time.time() - dager * 86400
    for f in (hjem() / "transkripsjoner").glob("*.json"):
        if f.stat().st_mtime < grense:
            f.unlink(missing_ok=True)


def klokke(sekunder: float) -> str:
    s = int(sekunder)
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


def som_tekst(data: dict) -> str:
    return "\n".join(f"[{klokke(a['s'])}] {a['taler']}: {a['t']}" for a in data["avsnitt"])


def lagre_tekst(data: dict, lydfil: Path, mappe: Path) -> Path:
    """Lagrer transkripsjonen som .txt. Samme opptak skriver over sin egen fil, aldri en annens."""
    mappe.mkdir(parents=True, exist_ok=True)
    tekst = f"Transkripsjon av {lydfil.name}\nVarighet {klokke(data['varighet'])}\n\n{som_tekst(data)}\n"
    n = 1
    while True:
        sti = mappe / (lydfil.stem + (f"_{n}" if n > 1 else "") + ".txt")
        if not sti.exists():
            # BOM: da viser også eldre Windows-programmer æ, ø og å riktig.
            skriv_trygt(sti, "\ufeff" + tekst)
            return sti
        if sti.read_text(encoding="utf-8", errors="replace") == "\ufeff" + tekst:
            return sti
        n += 1
