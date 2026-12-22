import datetime as dt
import os
import subprocess
import sys

import pytest

from planke_sving import config, opptak
from planke_sving.tilstand import FERDIG, FRA_FOR, IKKE_MOTE, OpptattFeil, Tilstand, enelaas

IDAG = dt.date(2026, 12, 22)


@pytest.mark.parametrize("navn, ventet", [
    ("Opptak 261105_180312", dt.date(2026, 11, 5)),
    ("Voice 20261105_180312", dt.date(2026, 11, 5)),
    ("Styremøte 2026-11-05", dt.date(2026, 11, 5)),
    ("2026.11.05 styremøte", dt.date(2026, 11, 5)),
    ("Styremøte 5.11.2026", dt.date(2026, 11, 5)),
    ("Styremøte 05.11.2026", dt.date(2026, 11, 5)),
    ("20261105", dt.date(2026, 11, 5)),
    ("Opptak 001", None),
    ("Telefon 99887766", None),
    ("2026-13-45", None),
])
def test_dato_i_navn(navn, ventet):
    assert opptak.dato_i_navn(navn) == ventet


def test_opptaksdato_faller_tilbake_til_fildato(tmp_path):
    f = tmp_path / "Opptak 001.m4a"
    f.write_bytes(b"x")
    t = dt.datetime(2026, 10, 3, 19, 0).timestamp()
    os.utime(f, (t, t))
    assert opptak.opptaksdato(f, IDAG) == dt.date(2026, 10, 3)


def test_dato_fram_i_tid_brukes_ikke(tmp_path):
    f = tmp_path / "Opptak 2027-05-01.m4a"
    f.write_bytes(b"x")
    os.utime(f, (dt.datetime(2030, 1, 1).timestamp(),) * 2)
    assert opptak.opptaksdato(f, IDAG) == IDAG


def test_finner_bare_lyd_rett_i_mappen(tmp_path):
    for n in ("a.m4a", "B.MP3", "notat.docx", ".skjult.m4a"):
        (tmp_path / n).write_bytes(b"x")
    (tmp_path / "Transkripsjoner").mkdir()
    (tmp_path / "Transkripsjoner" / "c.m4a").write_bytes(b"x")
    assert {p.name for p in opptak.finn_lydfiler(tmp_path)} == {"a.m4a", "B.MP3"}


def test_stabil_forst_naar_filen_har_staatt_stille(tmp_path):
    f = tmp_path / "a.m4a"
    f.write_bytes(b"1")
    s = opptak.Stabilitet(30)
    assert not s.er_stabil(f, 0)
    f.write_bytes(b"12")
    assert not s.er_stabil(f, 31)
    assert not s.er_stabil(f, 60)
    assert s.er_stabil(f, 61)


def test_tom_fil_er_aldri_stabil(tmp_path):
    f = tmp_path / "a.m4a"
    f.touch()
    s = opptak.Stabilitet(1)
    s.er_stabil(f, 0)
    assert not s.er_stabil(f, 100)


def test_fil_id_taaler_navnebytte_men_skiller_innhold(tmp_path):
    a, b, c = (tmp_path / n for n in "abc")
    a.write_bytes(b"x" * 3_000_000)
    b.write_bytes(b"x" * 3_000_000)
    c.write_bytes(b"x" * 2_999_999 + b"y")
    assert opptak.fil_id(a) == opptak.fil_id(b) != opptak.fil_id(c)


def test_tilstand_overlever_omstart_og_gir_opp_etter_tre():
    t = Tilstand()
    t.sett("1", "a.m4a", FERDIG)
    assert Tilstand().er_avsluttet("1")
    assert not t.feil("2", "b.m4a", "x") and not t.er_avsluttet("2")
    assert not t.feil("2", "b.m4a", "x")
    assert t.feil("2", "b.m4a", "x") and t.er_avsluttet("2")
    assert t.kan_kjores_manuelt("2")


def test_kjor_naa_tar_ikke_med_ferdige_eller_gamle():
    t = Tilstand()
    for i, s in enumerate((FERDIG, FRA_FOR, IKKE_MOTE)):
        t.sett(str(i), "f", s)
    assert [t.kan_kjores_manuelt(str(i)) for i in range(3)] == [False, False, True]


def test_skadet_logg_stopper(eget_hjem):
    eget_hjem.mkdir()
    (eget_hjem / "behandlet.json").write_text("{halv", encoding="utf-8")
    with pytest.raises(RuntimeError, match="skadet"):
        Tilstand()


def test_laasen_holder_mot_en_annen_prosess():
    kode = "from planke_sving.tilstand import enelaas\nwith enelaas(): pass"
    with enelaas():
        r = subprocess.run([sys.executable, "-c", kode], capture_output=True, text=True)
        assert "OpptattFeil" in r.stderr
    assert subprocess.run([sys.executable, "-c", kode]).returncode == 0


@pytest.mark.parametrize("satt, finnes", [("Min disk", "My Drive"), ("My Drive", "Min disk"), ("Min disk", "Min disk")])
def test_begge_navn_paa_drive(tmp_path, satt, finnes):
    ekte = tmp_path / finnes / "Styret" / "Møtereferater"
    ekte.mkdir(parents=True)
    c = config.Config("x", str(tmp_path / satt / "Styret" / "Møtereferater"))
    assert c.protokoller() == ekte


def test_windows_sti_faar_begge_varianter():
    assert config.drive_varianter(r"G:\Min disk\Styret") == [r"G:\Min disk\Styret", r"G:\My Drive\Styret"]


def test_protokollmappe_borte_gir_none(tmp_path):
    assert config.Config("x", str(tmp_path / "Min disk" / "nei")).protokoller() is None


def test_config_med_bom_og_ukjente_felt(eget_hjem):
    config.skriv(config.Config("Ø", "Å", maks_kostnad_usd=1))
    f = eget_hjem / "config.json"
    f.write_text("\ufeff" + f.read_text(encoding="utf-8").replace("{", '{"nytt": 1,', 1), encoding="utf-8")
    c = config.les()
    assert (c.opptaksmappe, c.protokollmappe, c.maks_kostnad_usd) == ("Ø", "Å", 1)
