"""Logg over behandlede opptak. Hvert opptak behandles én gang, også etter omstart og navnebytte."""

import datetime as dt
import json
import os
from contextlib import contextmanager
from pathlib import Path

from .config import hjem, skriv_trygt

FERDIG = "ferdig"          # protokoll laget
FRA_FOR = "fra_for"        # lå i mappen da appen ble installert
IKKE_MOTE = "ikke_mote"    # transkribert, men ligner ikke et styremøte. Aldri sendt til Claude.
FEILET = "feilet"          # ga opp etter gjentatte forsøk

MAKS_FORSOK = 3


class Tilstand:
    def __init__(self, sti: Path | None = None):
        self.sti = sti or hjem() / "behandlet.json"
        self.data: dict[str, dict] = {}
        if self.sti.exists():
            try:
                self.data = json.loads(self.sti.read_text(encoding="utf-8"))
            except ValueError as e:
                # Stopp heller enn å starte med blank logg: da ville alle gamle opptak blitt behandlet på nytt.
                raise RuntimeError(f"Loggen over behandlede opptak er skadet: {self.sti}") from e

    def post(self, id_: str) -> dict:
        return self.data.get(id_, {})

    def er_avsluttet(self, id_: str) -> bool:
        return self.post(id_).get("status") in (FERDIG, FRA_FOR, IKKE_MOTE, FEILET)

    def kan_kjores_manuelt(self, id_: str) -> bool:
        """«Kjør nå» tar alt som ikke har fått protokoll, unntatt opptak fra før installasjonen."""
        return self.post(id_).get("status") not in (FERDIG, FRA_FOR)

    def sett(self, id_: str, fil: str, status: str, **ekstra) -> None:
        self.data[id_] = {
            **self.post(id_), "fil": fil, "status": status,
            "tid": dt.datetime.now().isoformat(timespec="seconds"), **ekstra,
        }
        self._lagre()

    def feil(self, id_: str, fil: str, melding: str) -> bool:
        """Teller et mislykket forsøk. Returnerer True når appen skal gi opp."""
        n = self.post(id_).get("forsok", 0) + 1
        gi_opp = n >= MAKS_FORSOK
        self.sett(id_, fil, FEILET if gi_opp else "venter", forsok=n, feil=melding[:500])
        return gi_opp

    def _lagre(self) -> None:
        self.sti.parent.mkdir(parents=True, exist_ok=True)
        skriv_trygt(self.sti, json.dumps(self.data, ensure_ascii=False, indent=2) + "\n")


class OpptattFeil(RuntimeError):
    """En annen planke-sving-prosess behandler opptak akkurat nå."""


@contextmanager
def enelaas(navn: str = "arbeid.lock"):
    """Lås mellom overvåkingen og «Kjør nå». Operativsystemet slipper den hvis prosessen dør."""
    sti = hjem() / navn
    sti.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(sti, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as e:
            raise OpptattFeil("planke-sving jobber allerede med et opptak.") from e
        yield
    finally:
        os.close(fd)
