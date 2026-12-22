import os
import subprocess
import sys

import anthropic
import docx
import httpx2
import pytest
from eksempel import TRANSKRIPSJON, lag_mal, lag_svar

from planke_sving import flyt, referat, transkripsjon, varsel
from planke_sving.config import Config, les, skriv
from planke_sving.tilstand import FEILET, FERDIG, IKKE_MOTE, Tilstand, enelaas

PRIVAT = {**TRANSKRIPSJON, "avsnitt": [{"s": 0, "e": 9, "taler": "Taler 1", "t": "Hei, dette er en privat samtale."}]}


class Klokke:
    t = 0.0

    def __call__(self):
        return self.t


@pytest.fixture
def rigg(tmp_path, monkeypatch):
    """Midlertidige mapper, falsk transkribering og falsk Claude. Alt annet er ekte."""
    class R:
        opptak = tmp_path / "Mobilopptak"
        drive = tmp_path / "Min disk" / "Møtereferater"
        tale = TRANSKRIPSJON
        claude_feil = None
        varsler, kall, spurt = [], [], []
        klokke = Klokke()

        def nytt(self, navn="Opptak 261105_180012.m4a", innhold=b"lyd"):
            f = self.opptak / navn
            f.write_bytes(innhold)
            return f

        def tikk(self, sekunder=31):
            self.klokke.t += sekunder
            return self.o.sveip()

        def protokoller(self):
            return sorted(p.name for p in self.drive.iterdir())

    r = R()
    r.varsler, r.kall, r.spurt = [], [], []
    r.opptak.mkdir()
    r.drive.mkdir(parents=True)
    lag_mal(r.drive / "2026.10.08_Styrereferat.docx")
    r.cfg = Config(str(r.opptak), str(r.drive))
    r.o = flyt.Overvaaking(r.cfg, 30, r.klokke)

    def claude(cfg, data, hist, dato, kilde, klient=None):
        r.kall.append(kilde)
        if r.claude_feil:
            raise r.claude_feil
        return lag_svar()

    monkeypatch.setattr(transkripsjon, "transkriber", lambda cfg, f, id_: r.tale)
    monkeypatch.setattr(referat, "skriv", claude)
    monkeypatch.setattr(varsel, "vis", lambda tittel, tekst, aapne="", **k: r.varsler.append(f"{tittel}: {tekst}"))
    monkeypatch.setattr(varsel, "spor", lambda tittel, tekst: r.spurt.append(tekst) or r.svar)
    r.svar = False
    return r


def test_nytt_opptak_gir_ett_utkast(rigg):
    rigg.nytt()
    assert rigg.tikk() == 0          # ikke stabil ennå
    assert rigg.tikk() == 1
    assert rigg.protokoller() == ["2026.10.08_Styrereferat.docx", "2026.11.05_Styrereferat.docx"]
    assert (rigg.opptak / "Transkripsjoner" / "Opptak 261105_180012.txt").exists()
    assert docx.Document(str(rigg.drive / "2026.11.05_Styrereferat.docx")).tables[0].cell(0, 0).text.startswith("UTKAST")
    assert "2026.11.05_Styrereferat.docx" in rigg.varsler[-1]
    assert rigg.tikk() == rigg.tikk() == 0 and len(rigg.kall) == 1


def test_opptaket_kan_slettes_etterpaa(rigg):
    f = rigg.nytt()
    rigg.tikk(), rigg.tikk()
    f.unlink()
    assert rigg.tikk() == 0 and len(rigg.protokoller()) == 2 and len(rigg.varsler) == 1
    rigg.nytt()                                      # samme opptak lagt inn igjen
    rigg.tikk(), rigg.tikk()
    assert len(rigg.kall) == 1


def test_omstart_og_navnebytte_gir_ikke_ny_protokoll(rigg):
    f = rigg.nytt()
    rigg.tikk(), rigg.tikk()
    f.rename(f.with_name("Styremøte november.m4a"))
    rigg.o = flyt.Overvaaking(rigg.cfg, 30, rigg.klokke)
    rigg.tikk(), rigg.tikk()
    assert len(rigg.kall) == 1


def test_eksisterende_protokoll_overskrives_aldri(rigg):
    (rigg.drive / "2026.11.05_Styrereferat.docx").write_bytes(b"min egen")
    rigg.nytt()
    rigg.tikk(), rigg.tikk()
    assert (rigg.drive / "2026.11.05_Styrereferat.docx").read_bytes() == b"min egen"
    assert "2026.11.05_Styrereferat_2.docx" in rigg.protokoller()


def test_drive_ikke_startet_proever_hvert_minutt_uten_aa_mase(rigg):
    borte = rigg.drive.parent.with_name("borte")
    rigg.nytt()
    rigg.drive.parent.rename(borte)
    rigg.tikk(), rigg.tikk()
    for _ in range(10):
        rigg.tikk(61)
    assert len(rigg.varsler) == 1 and "Google Drive" in rigg.varsler[0] and not rigg.kall
    borte.rename(borte.with_name("My Drive"))       # kommer tilbake med engelsk navn
    rigg.tikk(61)
    assert (rigg.drive.parent.with_name("My Drive") / "Møtereferater" / "2026.11.05_Styrereferat.docx").exists()


def test_opptak_i_drive_venter_stille_til_drive_er_klar(rigg):
    rot = rigg.drive.parent
    (rot / "Møteopptak").mkdir()
    rigg.cfg.opptaksmappe = str(rot / "Møteopptak")
    (rot / "Møteopptak" / "Opptak 261105_180012.m4a").write_bytes(b"lyd")
    borte = rot.with_name("borte")
    rot.rename(borte)
    for _ in range(5):
        rigg.tikk(60)
    assert not rigg.varsler                         # vanlig ventetid etter pålogging
    for _ in range(30):
        rigg.tikk(60)
    assert len(rigg.varsler) == 1 and "opptaksmappen" in rigg.varsler[0]
    borte.rename(borte.with_name("My Drive"))
    rigg.tikk(), rigg.tikk()
    ny = borte.with_name("My Drive")
    assert (ny / "Møtereferater" / "2026.11.05_Styrereferat.docx").exists()
    assert (ny / "Møteopptak" / "Transkripsjoner" / "Opptak 261105_180012.txt").exists()


def test_fil_som_ikke_er_lastet_ned_stopper_ikke_de_andre(rigg, monkeypatch):
    from planke_sving import opptak
    rigg.nytt("Opptak 261104_180012.m4a", b"sky")
    rigg.nytt()
    ekte = opptak.fil_id
    monkeypatch.setattr(opptak, "fil_id", lambda f: (_ for _ in ()).throw(OSError("sky")) if "261104" in f.name else ekte(f))
    rigg.tikk(), rigg.tikk()
    assert len(rigg.kall) == 1


def test_private_opptak_sendes_aldri(rigg):
    rigg.tale = PRIVAT
    rigg.nytt()
    rigg.tikk(), rigg.tikk(), rigg.tikk()
    assert not rigg.kall and len(rigg.protokoller()) == 1
    assert [p["status"] for p in Tilstand().data.values()] == [IKKE_MOTE]


def test_kjor_naa_spoer_foer_private_opptak_sendes(rigg):
    rigg.tale = PRIVAT
    rigg.nytt()
    rigg.tikk(), rigg.tikk()
    flyt.kjor_naa(rigg.cfg, [], 0.01)
    assert len(rigg.spurt) == 1 and not rigg.kall
    rigg.svar = True
    flyt.kjor_naa(rigg.cfg, [], 0.01)
    assert len(rigg.kall) == 1 and len(rigg.protokoller()) == 2


def test_kjor_naa_med_fil_tar_ogsaa_gamle_opptak(rigg):
    f = rigg.nytt()
    assert flyt.merk_gamle(rigg.cfg) == 1
    rigg.tikk(), rigg.tikk()
    assert flyt.kjor_naa(rigg.cfg, [], 0.01) == 0 and not rigg.kall
    assert flyt.kjor_naa(rigg.cfg, [f], 0.01) == 1 and len(rigg.kall) == 1


def test_gir_opp_etter_tre_forsoek_og_kan_proeves_igjen(rigg):
    rigg.claude_feil = RuntimeError("noe gikk galt")
    rigg.nytt()
    rigg.tikk()
    for _ in range(6):
        rigg.tikk(301)
    assert len(rigg.kall) == 3 and "Kjør nå" in rigg.varsler[-1]
    rigg.claude_feil = None
    flyt.kjor_naa(rigg.cfg, [], 0.01)
    assert [p["status"] for p in Tilstand().data.values()] == [FERDIG]


def test_nettbrudd_teller_ikke_og_melder_en_gang(rigg):
    rigg.claude_feil = anthropic.APIConnectionError(request=httpx2.Request("POST", "https://x"))
    rigg.nytt()
    rigg.tikk()
    for _ in range(6):
        rigg.tikk(301)
    assert len(rigg.kall) == 6 and len(rigg.varsler) == 1
    rigg.claude_feil = None
    rigg.tikk(301)
    assert len(rigg.protokoller()) == 2


def test_kostnadstak_gir_opp_med_en_gang(rigg):
    rigg.claude_feil = referat.KostnadFeil("for dyrt")
    rigg.nytt()
    rigg.tikk()
    for _ in range(3):
        rigg.tikk(301)
    assert len(rigg.kall) == 1 and [p["status"] for p in Tilstand().data.values()] == [FEILET]


def test_feil_ved_lagring_koster_ikke_et_nytt_kall(rigg, monkeypatch):
    from planke_sving import protokoller
    ekte = protokoller.lagre_nytt
    monkeypatch.setattr(protokoller, "lagre_nytt", lambda *a: (_ for _ in ()).throw(OSError("full disk")))
    rigg.nytt()
    rigg.tikk(), rigg.tikk()
    monkeypatch.setattr(protokoller, "lagre_nytt", ekte)
    rigg.tikk(301)
    assert len(rigg.kall) == 1 and len(rigg.protokoller()) == 2


def _cli(*arg, **k):
    return subprocess.run([sys.executable, "-m", "planke_sving", *arg], capture_output=True, text=True, encoding="utf-8",
                          env={**os.environ, "PYTHONUTF8": "1"}, **k)


def test_oppsett_merker_gamle_opptak_bare_foerste_gang(tmp_path, eget_hjem):
    opptak = tmp_path / "Mobil opptak æøå"
    opptak.mkdir()
    (opptak / "gammel.m4a").write_bytes(b"1")
    r = _cli("oppsett", str(opptak), r"G:\Min disk\Møtereferater")
    assert r.returncode == 0 and "1 gamle opptak" in r.stdout, r.stderr
    assert (eget_hjem / "logs" / "planke-sving.log").exists()
    fil = eget_hjem / "config.json"
    fil.write_text(fil.read_text(encoding="utf-8").replace("2.0", "3.5", 1), encoding="utf-8")
    (opptak / "ny.m4a").write_bytes(b"2")
    r = _cli("oppsett", str(opptak), r"G:\Min disk\Annet")
    assert r.returncode == 0 and "gamle" not in r.stdout
    c = les()
    assert c.maks_kostnad_usd == 3.5 and c.protokollmappe.endswith("Annet") and len(Tilstand().data) == 1


def test_oppsett_uten_opptaksmappe_feiler(tmp_path):
    assert _cli("oppsett", str(tmp_path / "nei"), "x").returncode == 1


def test_feil_noekkel_lagres_ikke():
    r = _cli("nokkel", input="passord123\n")
    assert r.returncode == 1 and "sk-ant-" in r.stdout and "passord123" not in r.stdout + r.stderr


def test_bare_en_overvaaking_om_gangen(tmp_path):
    skriv(Config(str(tmp_path), str(tmp_path)))
    with enelaas("overvaking.lock"):
        r = subprocess.run([sys.executable, "-m", "planke_sving", "overvak"], capture_output=True, timeout=30)
    assert r.returncode == 0


@pytest.mark.skipif(sys.platform != "win32", reason="Windows-varsler")
def test_varsel_taaler_farlige_filnavn(monkeypatch, tmp_path):
    stygg = 'Møte $(New-Item pwned) <b> & "x" \'y\''
    monkeypatch.chdir(tmp_path)
    xml = varsel.vis("Klart", stygg, str(tmp_path / "Møte & sak.docx"), bare_test=True)
    assert "$(New-Item pwned) &lt;b&gt; &amp;" in xml and "file:///" in xml
    assert not (tmp_path / "pwned").exists()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows Credential Manager")
def test_noekkelen_lagres_i_credential_manager():
    import keyring
    keyring.set_password("planke-sving-test", "x", "verdi")
    try:
        assert "Win" in type(keyring.get_keyring()).__name__ and keyring.get_password("planke-sving-test", "x") == "verdi"
    finally:
        keyring.delete_password("planke-sving-test", "x")
