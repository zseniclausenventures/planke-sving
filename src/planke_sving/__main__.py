"""Kommandoer: overvak, kjor [lydfil ...], aapne, status, oppsett <opptaksmappe> <protokollmappe>, nokkel, har-nokkel."""

import logging
import logging.handlers
import os
import sys
import time
from pathlib import Path

from . import __version__, config, flyt, varsel
from .tilstand import OpptattFeil, Tilstand, enelaas


def sett_opp_logg() -> logging.Logger:
    mappe = config.hjem() / "logs"
    mappe.mkdir(parents=True, exist_ok=True)
    fil = logging.handlers.RotatingFileHandler(
        mappe / "planke-sving.log", maxBytes=2_000_000, backupCount=5, encoding="utf-8")
    fil.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    log = logging.getLogger("planke-sving")
    log.setLevel(logging.INFO)
    log.handlers = [fil]
    if sys.stderr is not None:  # None under pythonw
        log.addHandler(logging.StreamHandler())
    return log


def overvak(log) -> int:
    try:
        with enelaas("overvaking.lock"):
            cfg = config.les()
            log.info("planke-sving %s overvåker %s", __version__, cfg.opptak())
            o, meldt = flyt.Overvaaking(cfg), None
            while True:
                try:
                    o.sveip()
                    meldt = None
                except OpptattFeil:
                    pass
                except Exception as e:  # overvåkingen skal overleve alt, for eksempel at mappen er borte en stund
                    if str(e) != meldt:
                        log.exception("Feil i overvåkingen")
                        varsel.vis("planke-sving har et problem", str(e)[:200], config.hjem() / "logs")
                        meldt = str(e)
                time.sleep(flyt.SVEIP)
    except OpptattFeil:
        log.info("Overvåkingen kjører allerede.")
        return 0


def nokkel() -> int:
    """Leser nøkkelen fra stdin eller skjult inntasting, og lagrer den i Windows Credential Manager."""
    import getpass

    import keyring
    verdi = (getpass.getpass("Anthropic-nøkkel (vises ikke): ") if sys.stdin.isatty() else sys.stdin.readline())
    verdi = verdi.strip().lstrip("\ufeff")
    if not verdi.startswith("sk-ant-"):
        print("Dette ligner ikke en Anthropic-nøkkel (skal starte med sk-ant-).")
        return 1
    if feil := prov_nokkel(verdi):
        print(feil)
        return 1
    keyring.set_password("planke-sving", "anthropic", verdi)
    print("Nøkkelen virker og er lagret.")
    return 0


def prov_nokkel(verdi: str) -> str:
    """Tom streng når nøkkelen virker. Telling av tokens er gratis."""
    import anthropic
    modell = config.les().modell if (config.hjem() / "config.json").exists() else config.Config("", "").modell
    try:
        anthropic.Anthropic(api_key=verdi).messages.count_tokens(
            model=modell, messages=[{"role": "user", "content": "hei"}])
    except (anthropic.AuthenticationError, anthropic.PermissionDeniedError):
        return "Anthropic godtok ikke nøkkelen. Kopier den på nytt."
    except anthropic.APIConnectionError:
        return "Fikk ikke kontakt med Anthropic. Sjekk nettet og prøv igjen."
    return ""


def har_nokkel() -> int:
    import keyring
    return 0 if keyring.get_password("planke-sving", "anthropic") else 1


def oppsett(opptaksmappe: str, protokollmappe: str) -> int:
    """Lagrer mappene. Andre innstillinger beholdes. Bare første gang merkes gamle opptak som ferdige."""
    fil = config.hjem() / "config.json"
    forste = not fil.exists()
    cfg = config.Config(opptaksmappe, protokollmappe) if forste else config.les()
    cfg.opptaksmappe, cfg.protokollmappe = opptaksmappe, protokollmappe
    if not cfg.opptak().is_dir():
        print(f"Finner ikke opptaksmappen {opptaksmappe}")
        return 1
    if forste:
        # Før config lagres: avbrytes installasjonen her, må neste forsøk fortsatt regnes som det første.
        print(f"{flyt.merk_gamle(cfg)} gamle opptak blir ikke behandlet.")
    config.skriv(cfg)
    return 0


def aapne() -> int:
    mappe = config.les().protokoller()
    if mappe is None:
        varsel.vis("Finner ikke protokollmappen", "Er Google Drive startet? Vent litt og prøv igjen.")
        return 1
    if sys.platform == "win32":
        os.startfile(mappe)
    return 0


def main() -> int:
    kommando, *resten = sys.argv[1:] or ["status"]
    log = sett_opp_logg()
    try:
        if kommando == "overvak":
            return overvak(log)
        if kommando == "kjor":
            flyt.kjor_naa(config.les(), [Path(a) for a in resten])
        elif kommando == "aapne":
            return aapne()
        elif kommando == "oppsett" and len(resten) == 2:
            return oppsett(*resten)
        elif kommando == "nokkel":
            return nokkel()
        elif kommando == "har-nokkel":
            return har_nokkel()
        elif kommando == "status":
            for p in Tilstand().data.values():
                print(f"{p['tid']}  {p['status']:<16} {p['fil']}  {p.get('protokoll') or p.get('feil') or ''}")
        else:
            print(__doc__)
            return 2
        return 0
    except OpptattFeil as e:
        varsel.vis("planke-sving er opptatt", f"{e} Prøv igjen senere.")
        return 1
    except Exception as e:
        log.exception("Kommandoen %s feilet", kommando)
        varsel.vis("planke-sving feilet", str(e)[:200], config.hjem() / "logs")
        return 1


if __name__ == "__main__":
    sys.exit(main())
