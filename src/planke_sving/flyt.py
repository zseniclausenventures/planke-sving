"""Hele flyten for ett opptak, og overvåkingen av opptaksmappen."""

import logging
import time
from pathlib import Path

from . import opptak, protokoller, referat, transkripsjon, varsel, word
from .config import Config, hjem, skriv_trygt
from .referat import KostnadFeil, Referat
from .tilstand import FEILET, FERDIG, FRA_FOR, IKKE_MOTE, Tilstand, enelaas

log = logging.getLogger("planke-sving")

SVEIP = 15          # sekunder mellom hver gang opptaksmappen leses
VENT_DRIVE = 60     # sekunder mellom hvert forsøk når protokollmappen mangler
VENT_FEIL = 300     # sekunder før et mislykket opptak prøves igjen
MELD_BORTE = 900    # sekunder opptaksmappen kan være borte før det varsles. Drive bruker litt tid etter pålogging.


class ProtokollmappeBorte(RuntimeError):
    """Google Drive er ikke startet. Går over av seg selv og teller ikke som et mislykket forsøk."""


def _midlertidig(e: Exception) -> bool:
    import anthropic
    return isinstance(e, (anthropic.APIConnectionError, anthropic.RateLimitError, anthropic.InternalServerError))


def _nytteloes_aa_gjenta(e: Exception) -> bool:
    import anthropic
    return isinstance(e, (KostnadFeil, anthropic.AuthenticationError, anthropic.PermissionDeniedError))


def _protokollmappe(cfg: Config) -> Path:
    mappe = cfg.protokoller()
    if mappe is None:
        raise ProtokollmappeBorte("Fant ikke protokollmappen. Er Google Drive startet?")
    return mappe


def lag_protokoll(cfg: Config, lydfil: Path, id_: str, tilstand: Tilstand, tving: bool = False, klient=None) -> Path | None:
    """Fra lydfil til ferdig utkast. Returnerer None når opptaket ikke er et styremøte."""
    dato = opptak.opptaksdato(lydfil)
    data = transkripsjon.transkriber(cfg, lydfil, id_)
    transkripsjon.lagre_tekst(data, lydfil, cfg.transkripsjoner())

    if not tving:
        ja, hvorfor = referat.ligner_styremote(data, cfg.min_minutter)
        if not ja:
            tilstand.sett(id_, lydfil.name, IKKE_MOTE, grunn=hvorfor)
            varsel.vis("Ikke behandlet som styremøte",
                       f"{lydfil.name}: {hvorfor}. Ingenting er sendt. Bruk «Kjør nå» hvis det er feil.",
                       cfg.transkripsjoner())
            return None

    historikk = protokoller.les(_protokollmappe(cfg), cfg.antall_protokoller)
    # Svaret fra Claude lagres, så en feil etterpå ikke koster et nytt kall.
    lager = hjem() / "referater" / f"{id_}.json"
    if lager.exists():
        ref = Referat.model_validate_json(lager.read_text(encoding="utf-8"))
    else:
        ref = referat.skriv(cfg, data, historikk, dato, lydfil.name, klient)
        lager.parent.mkdir(parents=True, exist_ok=True)
        skriv_trygt(lager, referat.som_json(ref))
    if not ref.er_styremote and not (tving and ref.blokker):
        tilstand.sett(id_, lydfil.name, IKKE_MOTE, grunn="Claude vurderte at dette ikke er et styremøte")
        varsel.vis("Ikke behandlet som styremøte", f"{lydfil.name} ser ikke ut til å være et styremøte.")
        return None

    funn = referat.kontroller(ref, data, historikk, dato)
    sti = protokoller.lagre_nytt(_protokollmappe(cfg), dato, word.bygg(historikk.mal, ref, funn))
    tilstand.sett(id_, lydfil.name, FERDIG, protokoll=sti.name)
    lager.unlink(missing_ok=True)
    transkripsjon.glem(id_)
    varsel.vis("Utkast til styreprotokoll er klart", sti.name, sti)
    return sti


def behandle(cfg: Config, lydfil: Path, tilstand: Tilstand, tving: bool = False, klient=None) -> float | None:
    """Behandler ett opptak. Returnerer sekunder til neste forsøk, eller None når opptaket er avsluttet."""
    id_ = opptak.fil_id(lydfil)
    log.info("Behandler %s", lydfil.name)
    try:
        lag_protokoll(cfg, lydfil, id_, tilstand, tving, klient)
        return None
    except ProtokollmappeBorte as e:
        if tilstand.post(id_).get("status") != "venter_paa_drive":
            tilstand.sett(id_, lydfil.name, "venter_paa_drive")
            varsel.vis("Venter på Google Drive", f"{e} Prøver igjen hvert minutt.")
        return VENT_DRIVE
    except Exception as e:
        log.exception("Feil under behandling av %s", lydfil.name)
        if _midlertidig(e):
            if tilstand.post(id_).get("status") != "venter_paa_nett":
                tilstand.sett(id_, lydfil.name, "venter_paa_nett", feil=str(e)[:500])
                varsel.vis("Får ikke kontakt med Claude", f"{lydfil.name} prøves igjen om fem minutter.")
            return VENT_FEIL
        gi_opp = tilstand.feil(id_, lydfil.name, str(e))
        if _nytteloes_aa_gjenta(e) and not gi_opp:
            tilstand.sett(id_, lydfil.name, FEILET)
            gi_opp = True
        etter = "Bruk «Kjør nå» for å prøve igjen." if gi_opp else "Prøver igjen om fem minutter."
        varsel.vis("Protokollen ble ikke laget", f"{lydfil.name}: {str(e)[:160]} {etter}", hjem() / "logs")
        return None if gi_opp else VENT_FEIL


def merk_gamle(cfg: Config) -> int:
    """Kjøres ved installasjon: opptak som alt ligger i mappen, skal ikke behandles."""
    t, n = Tilstand(), 0
    for f in opptak.finn_lydfiler(cfg.opptak()):
        id_ = opptak.fil_id(f)
        if not t.post(id_):
            t.sett(id_, f.name, FRA_FOR)
            n += 1
    return n


class Overvaaking:
    def __init__(self, cfg: Config, stabil_sekunder: float = 30, klokke=time.monotonic, klient=None):
        self.cfg, self.klokke, self.klient = cfg, klokke, klient
        self.stabil = opptak.Stabilitet(stabil_sekunder)
        self.neste: dict[str, float] = {}
        self.id_er: dict[tuple, str] = {}
        transkripsjon.rydd_gamle()
        self.borte_siden: float | None = None
        self.borte_meldt = False

    def _id(self, f: Path) -> str:
        """fil_id leser filen, så svaret huskes så lenge filen er uendret."""
        nokkel = (str(f), opptak.avtrykk(f))
        if nokkel not in self.id_er:
            self.id_er[nokkel] = opptak.fil_id(f)
        return self.id_er[nokkel]

    def _mappe(self) -> Path | None:
        mappe = self.cfg.opptak()
        if mappe.is_dir():
            self.borte_siden, self.borte_meldt = None, False
            return mappe
        if self.borte_siden is None:
            self.borte_siden = self.klokke()
            log.info("Venter på opptaksmappen %s", mappe)
        elif not self.borte_meldt and self.klokke() - self.borte_siden >= MELD_BORTE:
            self.borte_meldt = True
            varsel.vis("Finner ikke opptaksmappen", "Er Google Drive startet? Nye opptak behandles når mappen er tilbake.")
        return None

    def sveip(self) -> int:
        n = 0
        if (mappe := self._mappe()) is None:
            return 0
        for f in opptak.finn_lydfiler(mappe):
            if not self.stabil.er_stabil(f, self.klokke()):
                continue
            try:
                id_ = self._id(f)
            except OSError as e:  # filen ligger i skyen og kunne ikke lastes ned akkurat nå
                log.warning("Kunne ikke lese %s ennå: %s", f.name, e)
                continue
            if self.neste.get(id_, 0) > self.klokke():
                continue
            with enelaas():
                # Leses på nytt inne i låsen: «Kjør nå» kan ha tatt opptaket i mellomtiden.
                tilstand = Tilstand()
                if tilstand.er_avsluttet(id_):
                    continue
                vent = behandle(self.cfg, f, tilstand, klient=self.klient)
                n += 1
            if vent is not None:
                self.neste[id_] = self.klokke() + vent
        return n


def kjor_naa(cfg: Config, filer: list[Path], stabil_sekunder: float = 5) -> int:
    """Behandler det som gjenstår med en gang. Filer som slippes på snarveien, behandles uansett status."""
    with enelaas():
        tilstand, stabil, n = Tilstand(), opptak.Stabilitet(stabil_sekunder), 0
        liste = filer or opptak.finn_lydfiler(cfg.opptak())
        for f in liste:
            stabil.er_stabil(f, time.monotonic())
        venter = False
        for f in liste:
            id_ = opptak.fil_id(f)
            if not filer and not tilstand.kan_kjores_manuelt(id_):
                continue
            if not venter:
                time.sleep(stabil_sekunder + 0.1)
                venter = True
            if not stabil.er_stabil(f, time.monotonic()):
                varsel.vis("Opptaket er ikke ferdig kopiert", f.name)
                continue
            tving = bool(filer)
            if not filer and tilstand.post(id_).get("status") == IKKE_MOTE:
                # Private opptak skal aldri sendes fordi noen trykket på en snarvei. Spør om hvert enkelt.
                if not varsel.spor("planke-sving", f"«{f.name}» ligner ikke et styremøte.\n\n"
                                   "Skal transkripsjonen likevel sendes til Claude for å lage protokoll?"):
                    continue
                tving = True
            varsel.vis("Lager protokoll", f"{f.name}. Dette kan ta lang tid.")
            behandle(cfg, f, tilstand, tving=tving)
            n += 1
    if not n:
        varsel.vis("Ingenting å gjøre", "Alle opptak er behandlet.")
    return n
