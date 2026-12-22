"""Den ekte SDK-en mot en falsk tjener: kontrollerer hva som faktisk sendes, og at strømmen leses riktig."""

import datetime as dt
import json

import anthropic
import httpx2
import pytest
from eksempel import DATO, TRANSKRIPSJON, lag_mal, lag_svar

from planke_sving import protokoller, referat
from planke_sving.config import Config
from planke_sving.maldok import Maldokument


def sse(tekst, stopp):
    hendelser = [
        ("message_start", {"message": {"id": "m", "type": "message", "role": "assistant", "content": [],
                                       "model": "claude-sonnet-5-6", "stop_reason": None, "stop_sequence": None,
                                       "usage": {"input_tokens": 1000, "output_tokens": 1}}}),
        ("content_block_start", {"index": 0, "content_block": {"type": "text", "text": ""}}),
        ("content_block_delta", {"index": 0, "delta": {"type": "text_delta", "text": tekst}}),
        ("content_block_stop", {"index": 0}),
        ("message_delta", {"delta": {"stop_reason": stopp, "stop_sequence": None}, "usage": {"output_tokens": 500}}),
        ("message_stop", {}),
    ]
    return "".join(f"event: {n}\ndata: {json.dumps({'type': n, **d})}\n\n" for n, d in hendelser)


@pytest.fixture
def kjor(tmp_path):
    mal = Maldokument(lag_mal(tmp_path / "2026.10.08_Styrereferat.docx"))
    hist = protokoller.Historikk([protokoller.Protokoll(mal.sti, dt.date(2026, 10, 8), mal.ren_tekst())], mal, [])

    def _kjor(*svar):
        sett, ko = [], list(svar)

        def tjener(req):
            sett.append((req.url.path, dict(req.headers), json.loads(req.content)))
            if req.url.path.endswith("count_tokens"):
                return httpx2.Response(200, json={"input_tokens": 1000})
            return httpx2.Response(200, headers={"content-type": "text/event-stream"}, text=sse(*ko.pop(0)))
        klient = anthropic.Anthropic(api_key="test", http_client=anthropic.DefaultHttpxClient(
            transport=httpx2.MockTransport(tjener)))
        return referat.skriv(Config("x", "y"), TRANSKRIPSJON, hist, DATO, "m", klient), sett
    return _kjor


def test_foresporselen_er_riktig_og_svaret_leses(kjor):
    svar = lag_svar()
    ref, sett = kjor((referat.som_json(svar), "end_turn"))
    assert ref == svar
    _, hoder, k = sett[1]
    assert k["model"] == "claude-sonnet-5-6" and k["stream"] is True and k["fallbacks"] == "default"
    assert "server-side-fallback-2026-07-01" in hoder["anthropic-beta"]
    f = k["output_config"]
    assert f["effort"] == "medium" and f["format"]["type"] == "json_schema"
    assert not {"temperature", "thinking", "tool_choice"} & k.keys()

    def objekter(s):
        if isinstance(s, dict):
            if s.get("type") == "object":
                yield s
            for v in s.values():
                yield from objekter(v)
        elif isinstance(s, list):
            for v in s:
                yield from objekter(v)
    alle = list(objekter(f["format"]["schema"]))
    assert len(alle) == 6
    assert all(o["additionalProperties"] is False and set(o["required"]) == set(o["properties"]) for o in alle)


def test_avkuttet_svar_gir_nytt_forsoek(kjor):
    ref, sett = kjor(('{"er_styremote": tr', "max_tokens"), (referat.som_json(lag_svar()), "end_turn"))
    assert ref.er_styremote and len(sett) == 3
