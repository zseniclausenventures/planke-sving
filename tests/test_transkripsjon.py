import json
import os
import sys

import pytest

from planke_sving import transkriber as t
from planke_sving import transkripsjon as tr
from planke_sving.config import Config


def ord_(tekst, start=0.0, steg=0.5):
    return [{"s": start + i * steg, "e": start + (i + 1) * steg, "t": " " + w} for i, w in enumerate(tekst.split())]


def test_talere_nummereres_etter_hvem_som_kommer_foerst():
    w = ord_("en to tre fire")
    t.sett_talere(w, [(0, 1, "SPEAKER_07"), (1, 2, "SPEAKER_00")])
    assert [x["taler"] for x in w] == ["Taler 1", "Taler 1", "Taler 2", "Taler 2"]


def test_ord_utenfor_alle_turer_arver_forrige_taler():
    w = ord_("en", 0) + ord_("to", 30)
    t.sett_talere(w, [(0, 1, "A"), (100, 101, "B")])
    assert [x["taler"] for x in w] == ["Taler 1", "Taler 1"]


def test_langt_opptak_mister_ikke_talere_underveis():
    turer = [(i * 2.0, i * 2.0 + 2, "AB"[i % 2]) for i in range(2000)]
    w = [{"s": i * 2.0 + 0.5, "e": i * 2.0 + 1.0, "t": " x"} for i in range(2000)]
    t.sett_talere(w, turer)
    assert all(x["taler"] == f"Taler {i % 2 + 1}" for i, x in enumerate(w))


def test_avsnitt_deles_ved_ny_taler_og_beholder_all_tekst():
    w = t.sett_talere(ord_("Hei alle. Vi er her."), [(0, 1, "A"), (1, 9, "B")])
    a = t.lag_avsnitt(w)
    assert [(x["taler"], x["t"]) for x in a] == [("Taler 1", "Hei alle."), ("Taler 2", "Vi er her.")]


def test_uten_talerskille_blir_alt_taler_1():
    assert {x["taler"] for x in t.lag_avsnitt(t.sett_talere(ord_("a b c"), []))} == {"Taler 1"}


DATA = {"varighet": 3725.0, "avsnitt": [{"s": 3661.0, "e": 3700, "taler": "Taler 2", "t": "Æ, ø og å."}]}


def test_tekstfil_har_tid_taler_og_norske_tegn(tmp_path):
    f = tr.lagre_tekst(DATA, tmp_path / "Møte.m4a", tmp_path / "Transkripsjoner")
    assert f.name == "Møte.txt"
    assert "[01:01:01] Taler 2: Æ, ø og å." in f.read_text(encoding="utf-8-sig")


def test_tekstfil_overskriver_aldri_en_annens(tmp_path):
    a = tr.lagre_tekst(DATA, tmp_path / "x.m4a", tmp_path)
    assert tr.lagre_tekst(DATA, tmp_path / "x.m4a", tmp_path) == a
    b = tr.lagre_tekst({**DATA, "varighet": 1}, tmp_path / "x.m4a", tmp_path)
    assert b.name == "x_2.txt" and "01:02:05" in a.read_text(encoding="utf-8")


def test_transkribering_gjenbrukes_og_feil_meldes(tmp_path, monkeypatch, eget_hjem):
    c = Config("x", "y", transkriber_python=sys.executable)
    falsk = tmp_path / "transkriber.py"
    falsk.write_text("import sys, json\nopen(sys.argv[2],'w').write(json.dumps({'n': sys.argv[1]}))\n", encoding="utf-8")
    monkeypatch.setattr(tr, "__file__", str(tmp_path / "x.py"))
    assert tr.transkriber(c, tmp_path / "å.m4a", "id1") == {"n": str(tmp_path / "å.m4a")}
    falsk.write_text("raise SystemExit('ødelagt opptak')", encoding="utf-8")
    assert tr.transkriber(c, tmp_path / "annet", "id1")["n"].endswith("å.m4a")
    with pytest.raises(RuntimeError, match="ødelagt opptak"):
        tr.transkriber(c, tmp_path / "b.m4a", "id2")


def test_mangler_snippmaster(tmp_path):
    with pytest.raises(RuntimeError, match="Snippmaster"):
        tr.transkriber(Config("x", "y", transkriber_python=str(tmp_path / "nei")), tmp_path / "a", "id")


def test_mellomlager_ryddes(eget_hjem):
    m = eget_hjem / "transkripsjoner"
    m.mkdir(parents=True)
    for n in ("ferdig", "gammel", "ny"):
        (m / f"{n}.json").write_text("{}", encoding="utf-8")
    os.utime(m / "gammel.json", (1, 1))
    tr.glem("ferdig"), tr.glem("finnes-ikke"), tr.rydd_gamle()
    assert [f.name for f in m.iterdir()] == ["ny.json"]
