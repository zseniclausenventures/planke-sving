import datetime as dt
import io
from types import SimpleNamespace

import docx
import pytest
from docx.oxml.ns import qn
from eksempel import DATO, TRANSKRIPSJON, lag_mal, lag_svar

from planke_sving import protokoller, referat, word
from planke_sving.config import Config
from planke_sving.maldok import Maldokument


@pytest.fixture
def mal(tmp_path):
    return Maldokument(lag_mal(tmp_path / "2026.10.08_Styrereferat.docx"))


def aapne(data):
    return docx.Document(io.BytesIO(data))


# ---------- lese malen ----------

def test_malen_beskrives_med_blokker_stil_og_fet(mal):
    b = mal.beskrivelse()
    assert "P2 [Normal] **Tid:**\t08.10.2026 kl. 18.00-19.00" in b
    assert "P5 [Heading 1] Sak 41/26" in b
    assert "rad 1: 14 | Tette lekkasje i kjeller | Ola Hansen" in b
    assert "Protokoll 9/2026 - side" in b
    assert "[List Bullet" in b


def test_apne_aksjoner_leses_fra_malen(mal):
    assert [n for n, _ in mal.apne_aksjoner()] == ["14", "15"]


def test_ikke_ferdig_er_fortsatt_aapen(tmp_path):
    m = Maldokument(lag_mal(tmp_path / "a.docx", aksjonsstatus=("Ikke ferdig", "Lukket", "Fullført")))
    assert [n for n, _ in m.apne_aksjoner()] == ["14"]


# ---------- velge protokoller ----------

def test_nyeste_foerst_og_hoeyeste_revisjon(tmp_path):
    for n in ("2026.09.10_Styrereferat.docx", "2026.10.08_Styrereferat.docx", "2026.10.08_Styrereferat_rev1.docx",
              "2026.10.08_Styrereferat_rev1.pdf", "~$26.10.08_Styrereferat.docx", "2026.10.09_Budsjett.docx", "Styrereferat.docx"):
        (tmp_path / n).write_bytes(b"")
    assert [p.name for p in protokoller.finn(tmp_path)] == [
        "2026.10.08_Styrereferat_rev1.docx", "2026.10.08_Styrereferat_rev1.pdf",
        "2026.10.08_Styrereferat.docx", "2026.09.10_Styrereferat.docx"]


def test_les_tar_en_per_moete_og_melder_oedelagte(tmp_path):
    for m in range(1, 9):
        lag_mal(tmp_path / f"2026.0{m}.05_Styrereferat.docx", dato=f"05.0{m}.2026")
    lag_mal(tmp_path / "2026.08.05_Styrereferat_rev1.docx", dato="05.08.2026")
    (tmp_path / "2026.09.05_Styrereferat.docx").write_bytes(b"skrot")
    h = protokoller.les(tmp_path, 5)
    assert [p.dato.month for p in h.protokoller] == [8, 7, 6, 5, 4]
    assert h.mal.sti.name == "2026.08.05_Styrereferat_rev1.docx"
    assert "2026.09.05" in h.merknader[0]


def test_utkast_brukes_ikke_men_meldes(tmp_path, mal):
    utkast = word.bygg(mal, lag_svar(), [])
    (tmp_path / "2026.11.05_Styrereferat.docx").write_bytes(utkast)
    h = protokoller.les(tmp_path, 5)
    assert h.mal.sti.name == "2026.10.08_Styrereferat.docx"
    assert any("2026.11.05_Styrereferat.docx er fortsatt merket som utkast" in m for m in h.merknader)


def test_tom_protokollmappe_stopper(tmp_path):
    with pytest.raises(RuntimeError, match="protokoller"):
        protokoller.les(tmp_path, 5)


def test_bare_pdf_gir_standardmal(tmp_path, monkeypatch):
    (tmp_path / "2026.11.03_Styrereferat.pdf").write_bytes(b"x")
    monkeypatch.setattr(protokoller, "les_pdf", lambda sti: "Referat av styremøte")
    h = protokoller.les(tmp_path, 5)
    assert "[Normal, fet, understreket] Overskrift" in h.mal.beskrivelse()
    assert "standardform" in h.merknader[0]
    s = lag_svar()
    s.blokker = [s.blokker[5].model_copy(update={"mal": "P4"})]
    p = aapne(word.bygg(h.mal, s, [])).paragraphs
    r = next(x for x in p if x.text.startswith("Sak 43/26")).runs[0]
    assert r.bold and r.underline
    assert any("nye numre" in f for f in referat.kontroller(s, TRANSKRIPSJON, h, DATO))


def test_lagrer_aldri_over_en_annen_fil(tmp_path):
    navn = [protokoller.lagre_nytt(tmp_path, DATO, x).name for x in (b"1", b"2", b"3")]
    assert navn == ["2026.11.05_Styrereferat.docx", "2026.11.05_Styrereferat_2.docx", "2026.11.05_Styrereferat_3.docx"]
    assert (tmp_path / navn[0]).read_bytes() == b"1"


# ---------- Word-filen ----------

def test_word_beholder_mal_og_bytter_innhold(mal):
    foer = mal.sti.read_bytes()
    d = aapne(word.bygg(mal, lag_svar(), ["Kontrollfunn"]))
    assert mal.sti.read_bytes() == foer
    t = {p.text: p for p in d.paragraphs}
    assert t["Protokoll fra styremøte 10/2026"].style.name == "Title"
    assert t["Sak 43/26 Maling av oppganger"].style.name == "Heading 1"
    vedtak = t["Vedtak: Tilbudet fra Malermester Vik godtas. Pris < 100 000 & fast."]
    assert [(r.text, bool(r.bold)) for r in vedtak.runs][0] == ("Vedtak: ", True)
    assert not vedtak.runs[1].bold
    assert not any("Lekkasje i kjeller" in x or "41/26" in x for x in t)
    topp, bunn = d.sections[0].header, d.sections[0].footer
    assert "Møte 05.11.2026" in topp.paragraphs[0].text
    assert topp._element.findall(".//" + qn("w:drawing"))
    assert "Protokoll 10/2026" in bunn.paragraphs[0].text
    assert "PAGE" in "".join(e.text for e in bunn._element.iter(qn("w:instrText")))


def test_utkastboksen_ligger_oeverst(mal):
    d = aapne(word.bygg(mal, lag_svar(), ["Kontrollfunn"]))
    foerste = d.element.body[0]
    assert foerste.tag == qn("w:tbl")
    tekst = d.tables[0].cell(0, 0).text
    assert tekst.startswith("UTKAST\nTil gjennomgang før godkjenning")
    assert "85 000" in tekst and "Kontrollfunn" in tekst


def test_tabeller_faar_nye_rader_med_malens_format(mal):
    d = aapne(word.bygg(mal, lag_svar(), []))
    deltakere, aksjoner = d.tables[1], d.tables[2]
    assert [c.text for c in deltakere.rows[2].cells] == ["Per Dahl", "Styremedlem", "Forfall"]
    assert len(deltakere.rows) == 3 and deltakere.style.name == "Table Grid"
    assert deltakere.cell(0, 0).paragraphs[0].runs[0].bold and not deltakere.cell(1, 0).paragraphs[0].runs[0].bold
    assert [c.text for c in aksjoner.rows[0].cells] == ["Nr.", "Aksjon", "Ansvarlig", "Frist", "Opprinnelig dato", "Status"]
    assert [r.cells[0].text for r in aksjoner.rows[1:]] == ["14", "15", "16"]
    assert aksjoner.cell(1, 3).text == ""
    assert "D9E8F0" in aksjoner._tbl.xml and aksjoner.style.name == "Table Grid"


def test_aksjonslisten_kommer_med_selv_om_claude_glemmer_den(mal):
    s = lag_svar()
    s.blokker = [x for x in s.blokker if x.mal != "AKSJONSLISTE"]
    assert aapne(word.bygg(mal, s, [])).tables[-1].cell(3, 1).text == "Bestille maler"


def test_ukjent_malblokk_mister_ikke_tekst(mal):
    s = lag_svar()
    s.blokker[6].mal = "P999"
    assert "Styret har mottatt to tilbud." in [p.text for p in aapne(word.bygg(mal, s, [])).paragraphs]


# ---------- kontroll av svaret ----------

def test_kontroll_finner_mangler(mal):
    h = protokoller.Historikk([protokoller.Protokoll(mal.sti, dt.date(2026, 10, 8), "")], mal, [])
    assert referat.kontroller(lag_svar(), TRANSKRIPSJON, h, DATO) == []
    s = lag_svar(motedato="2026-11-06")
    s.vedtak[0].sitat = "styret vedtok enstemmig å selge huset"
    s.aksjoner = [s.aksjoner[0], s.aksjoner[0]]
    funn = " ".join(referat.kontroller(s, {**TRANSKRIPSJON, "talerfeil": "x"}, h, DATO))
    for ventet in ("Talerskillet", "06.11.2026", "kunne ikke spores", "14 er brukt flere", "aksjon 15 fra forrige"):
        assert ventet in funn


@pytest.mark.parametrize("tekst, varighet, ja", [
    (" ".join(a["t"] for a in TRANSKRIPSJON["avsnitt"]), 1800, True),
    (" ".join(a["t"] for a in TRANSKRIPSJON["avsnitt"]), 60, False),
    ("Hei mamma, jeg var hos legen i dag. Saken er at jeg må ta en prøve.", 1800, False),
    ("Hei, dette er styremøte. Er innkalling og agenda godkjent? Neste møte er i januar, og medlemmene må få beskjed.", 1800, True),
    ("Styret på jobben er rart. Skriver du referat fra den saken?", 1800, False),
])
def test_private_opptak_stoppes_foer_sending(tekst, varighet, ja):
    d = {"varighet": varighet, "avsnitt": [{"t": tekst}]}
    assert referat.ligner_styremote(d, 5)[0] is ja


# ---------- kallet, med falsk klient ----------

class FalskKlient:
    def __init__(self, *svar, inn=50_000):
        self.svar, self.inn, self.kall = list(svar), inn, []
        self.messages = SimpleNamespace(count_tokens=lambda **k: SimpleNamespace(input_tokens=inn))
        self.beta = SimpleNamespace(messages=SimpleNamespace(stream=self._stream))

    def _stream(self, **k):
        self.kall.append(k)
        stopp, ref = self.svar.pop(0)
        melding = SimpleNamespace(stop_reason=stopp, parsed_output=ref, model=k["model"], usage=SimpleNamespace(
            input_tokens=self.inn, output_tokens=9000, cache_creation_input_tokens=None, cache_read_input_tokens=0))

        class Strom:
            def __enter__(self):
                return SimpleNamespace(get_final_message=lambda: melding)

            def __exit__(self, *a):
                return False
        return Strom()


def _hist(mal):
    return protokoller.Historikk([protokoller.Protokoll(mal.sti, dt.date(2026, 10, 8), mal.ren_tekst())], mal, [])


def test_kall_bruker_riktig_modell_og_logger_forbruk(mal, eget_hjem):
    k = FalskKlient(("end_turn", lag_svar()))
    referat.skriv(Config("x", "y"), TRANSKRIPSJON, _hist(mal), DATO, "m.m4a", k)
    assert k.kall[0]["model"] == "claude-sonnet-5-6"
    assert k.kall[0]["output_format"] is referat.Referat
    innhold = k.kall[0]["messages"][0]["content"]
    assert "[00:00:21] Taler 1: Styret vedtar" in innhold and 'nyeste="ja"' in innhold and "05.11.2026" in innhold
    linjer = (eget_hjem / "logs" / "forbruk.csv").read_text(encoding="utf-8-sig").splitlines()
    assert ";50000;9000;0.1900;" in linjer[1]


def test_ett_nytt_forsok_ved_ugyldig_skjema(mal):
    k = FalskKlient(("schema_enforcement_failed", None), ("end_turn", lag_svar()))
    assert referat.skriv(Config("x", "y"), TRANSKRIPSJON, _hist(mal), DATO, "m", k).er_styremote
    k = FalskKlient(*[("max_tokens", None)] * 2)
    with pytest.raises(RuntimeError, match="to forsøk"):
        referat.skriv(Config("x", "y"), TRANSKRIPSJON, _hist(mal), DATO, "m", k)


def test_kostnadstaket_stopper_foer_kallet(mal):
    k = FalskKlient(inn=50_000)
    with pytest.raises(referat.KostnadFeil):
        referat.skriv(Config("x", "y", maks_kostnad_usd=0.15), TRANSKRIPSJON, _hist(mal), DATO, "m", k)
    assert not k.kall


def test_taket_kan_aldri_sprenges_av_ett_kall(mal):
    c = Config("x", "y", maks_kostnad_usd=0.5)
    k = FalskKlient(("end_turn", lag_svar()))
    referat.skriv(c, TRANSKRIPSJON, _hist(mal), DATO, "m", k)
    assert c.kostnad(50_000, k.kall[0]["max_tokens"]) <= 0.5
