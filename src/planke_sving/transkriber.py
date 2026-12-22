"""Transkriberer ett opptak på maskinen, med talerskille.

Kjøres med Snippmasters Python (~/.klippverk/venv) som en egen prosess:

    python transkriber.py <lydfil> <ut.json> [--sprak no]

Filen er derfor frittstående: bare standardbiblioteket og pakkene Snippmaster alt har installert.
Modellvalg og lydbehandling følger Snippmaster (NB-Whisper via faster-whisper, pyannote community-1).
Ingenting av lyden eller teksten sendes noe sted. Nettet brukes bare til å hente modeller første gang.
"""

import argparse
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

KLIPPVERK = os.path.join(os.path.expanduser("~"), ".klippverk")
NB_REPO = "NbAiLab/nb-whisper-large"
TALERMODELL = "pyannote/speaker-diarization-community-1"
# Fjerner rumling, løfter svak tale og hindrer klipping. Samme filter som Snippmaster.
LYDFILTER = "highpass=f=70,dynaudnorm=f=200:g=11:p=0.9:m=40,alimiter=limit=0.95"


def logg(*deler):
    print(time.strftime("%H:%M:%S"), *deler, flush=True)


def forbered_miljo():
    os.environ["PYANNOTE_METRICS_ENABLED"] = "0"
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    os.environ["DO_NOT_TRACK"] = "1"
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    if not os.environ.get("HF_TOKEN"):
        try:
            with open(os.path.join(KLIPPVERK, "hf_token"), encoding="utf-8-sig") as f:
                if token := f.read().strip():
                    os.environ["HF_TOKEN"] = token
        except OSError:
            pass
    stier = [os.path.join(KLIPPVERK, "bin")]
    if sys.platform == "win32":
        pakker = os.path.join(sys.prefix, "Lib", "site-packages")
        dll = glob.glob(os.path.join(pakker, "nvidia", "*", "bin")) + [os.path.join(pakker, "torch", "lib")]
        for d in dll:
            if os.path.isdir(d):
                os.add_dll_directory(d)
        stier += dll + [os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "WinGet", "Links")]
    os.environ["PATH"] = os.pathsep.join(stier + [os.environ.get("PATH", "")])


def ffmpeg_verktoy():
    ff, fp = shutil.which("ffmpeg"), shutil.which("ffprobe")
    if ff and fp:
        return ff, fp
    from static_ffmpeg import run
    return run.get_or_fetch_platform_executables_else_raise()


# ---------- lyd ----------

def antall_lydspor(ffprobe, sti):
    r = subprocess.run([ffprobe, "-v", "error", "-select_streams", "a", "-show_entries", "stream=index",
                        "-of", "json", sti], capture_output=True, text=True, encoding="utf-8", errors="replace")
    try:
        return len(json.loads(r.stdout).get("streams", []))
    except ValueError:
        return 0


def til_wav(ffmpeg, ffprobe, sti, wav):
    n = antall_lydspor(ffprobe, sti)
    if n == 0:
        raise RuntimeError("Filen har ikke noe lydspor, eller er skadet.")
    if n == 1:
        filt = ["-vn", "-af", LYDFILTER]
    else:
        # Lagdelte opptak har ett lydspor per lag.
        inn = "".join("[0:a:%d]" % i for i in range(n))
        filt = ["-filter_complex", "%samix=inputs=%d:normalize=0,%s[ut]" % (inn, n, LYDFILTER), "-map", "[ut]"]
    r = subprocess.run([ffmpeg, "-y", "-v", "error", "-i", sti] + filt +
                       ["-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", wav],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise RuntimeError("ffmpeg kunne ikke lese opptaket: " + r.stderr.strip()[-300:])


# ---------- tale til tekst ----------

def modellmappe():
    return os.environ.get("PLANKE_SVING_MODELLER") or os.path.join(KLIPPVERK, "models")


def nb_whisper():
    """NB-Whisper i faster-whisper-format. Snippmasters konverterte modell gjenbrukes når den finnes."""
    ut = os.path.join(modellmappe(), "nb-whisper-large-ct2")
    if os.path.exists(os.path.join(ut, "model.bin")):
        return ut
    logg("Henter og konverterer NB-Whisper (én gang, ca. 6 GB) ...")
    from ctranslate2.converters import TransformersConverter
    tmp = ut + ".planke-tmp"
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(os.path.dirname(ut), exist_ok=True)
    TransformersConverter(NB_REPO, copy_files=["tokenizer.json", "preprocessor_config.json"],
                          load_as_float16=True).convert(tmp, quantization="float16", force=True)
    shutil.rmtree(ut, ignore_errors=True)
    os.replace(tmp, ut)
    return ut


def transkriber(lyd, varighet, sprak):
    import ctranslate2
    from faster_whisper import WhisperModel

    # faster-whisper bruker bare fire tråder om den ikke får beskjed. Fysiske kjerner er raskest.
    traader = max(4, (os.cpu_count() or 8) // 2)
    enheter = [("cuda", "float16")] if ctranslate2.get_cuda_device_count() > 0 else []
    enheter.append(("cpu", "int8"))
    modeller = [("nb-whisper-large", nb_whisper), ("large-v3", lambda: "large-v3")]
    if sprak != "no":
        modeller.reverse()
    siste = None
    for navn, hent in modeller:
        for enhet, presisjon in enheter:
            try:
                modell = WhisperModel(hent(), device=enhet, compute_type=presisjon, cpu_threads=traader)
                logg("Transkriberer med", navn, "på", enhet)
                segmenter, _ = modell.transcribe(lyd, language=sprak, word_timestamps=True, beam_size=5,
                                                 condition_on_previous_text=False, vad_filter=True)
                ord_, neste = [], 0.05
                for s in segmenter:
                    if s.words:
                        ord_ += [{"s": float(w.start), "e": float(w.end), "t": w.word} for w in s.words]
                    else:
                        ord_.append({"s": float(s.start), "e": float(s.end), "t": " " + s.text})
                    if varighet and s.end / varighet >= neste:
                        logg("Transkribert %d %%" % (100 * s.end / varighet))
                        neste = s.end / varighet + 0.05
                return ord_, "%s (%s)" % (navn, enhet)
            except Exception as e:  # neste modell eller enhet prøves
                siste = e
                logg("Feilet:", navn, "på", enhet, "-", e)
    raise RuntimeError("Ingen talemodell virket: %s" % siste)


# ---------- talerskille ----------

def skill_talere(lyd, sr):
    import torch
    from pyannote.audio import Pipeline

    pipe = Pipeline.from_pretrained(TALERMODELL, token=os.environ.get("HF_TOKEN"))
    if pipe is None:
        raise RuntimeError("Talermodellen er låst. Godta vilkårene på Hugging Face.")
    enhet = "cuda" if torch.cuda.is_available() else "cpu"
    pipe.to(torch.device(enhet))
    logg("Skiller talere på", enhet)
    inndata = {"waveform": torch.from_numpy(lyd).unsqueeze(0), "sample_rate": sr}
    try:
        ut = pipe(inndata)
    except RuntimeError as e:
        # Noen CPU-er og PyTorch-versjoner feiler i oneDNN («could not create a primitive»). Uten er det tregere, men virker.
        logg("Talerskille feilet, prøver uten oneDNN:", e)
        torch.backends.mkldnn.enabled = False
        ut = pipe(inndata)
    ann = getattr(ut, "exclusive_speaker_diarization", None) or getattr(ut, "speaker_diarization", None) or ut
    return sorted((float(s.start), float(s.end), str(navn)) for s, _, navn in ann.itertracks(yield_label=True))


def sett_talere(ord_, turer):
    """Gir hvert ord taleren som snakket da ordet ble sagt. Talere nummereres i den rekkefølgen de kommer."""
    nummer = {}
    for _, _, navn in turer:
        nummer.setdefault(navn, "Taler %d" % (len(nummer) + 1))
    forrige = nummer[turer[0][2]] if turer else "Taler 1"
    i = 0
    for w in ord_:
        midt = (w["s"] + w["e"]) / 2
        while i < len(turer) and turer[i][1] < midt - 1.0:
            i += 1
        best, avstand = None, 1.0
        for s, e, navn in turer[i:i + 6]:
            d = 0.0 if s <= midt <= e else min(abs(midt - s), abs(midt - e))
            if d < avstand:
                best, avstand = nummer[navn], d
        w["taler"] = forrige = best or forrige
    return ord_


def lag_avsnitt(ord_, maks=60.0, pause=3.0):
    """Slår sammen ord til avsnitt. Nytt avsnitt ved ny taler, lang pause, eller setningsslutt etter ett minutt."""
    ut = []
    for w in ord_:
        if not w["t"].strip():
            continue
        a = ut[-1] if ut else None
        if (a is None or w["taler"] != a["taler"] or w["s"] - a["e"] > pause
                or (w["e"] - a["s"] > maks and a["t"].rstrip()[-1:] in ".?!")):
            ut.append({"s": w["s"], "e": w["e"], "taler": w["taler"], "t": w["t"]})
        else:
            a["e"] = w["e"]
            a["t"] += w["t"]
    for a in ut:
        a["t"] = re.sub(r"\s+", " ", a["t"]).strip()
        a["s"], a["e"] = round(a["s"], 2), round(a["e"], 2)
    return ut


# ---------- hovedløp ----------

def main():
    p = argparse.ArgumentParser()
    p.add_argument("lydfil")
    p.add_argument("ut")
    p.add_argument("--sprak", default="no")
    a = p.parse_args()

    forbered_miljo()
    import gc
    import numpy as np
    import soundfile as sf

    start = time.time()
    ffmpeg, ffprobe = ffmpeg_verktoy()
    with tempfile.TemporaryDirectory(prefix="planke-sving-", ignore_cleanup_errors=True) as tmp:
        wav = os.path.join(tmp, "lyd.wav")
        til_wav(ffmpeg, ffprobe, a.lydfil, wav)
        lyd, sr = sf.read(wav, dtype="float32")
    lyd = np.ascontiguousarray(lyd, dtype=np.float32)
    varighet = len(lyd) / sr
    logg("Opptaket er %.1f minutter" % (varighet / 60))

    ord_, modell = transkriber(lyd, varighet, a.sprak)
    gc.collect()
    tekst_ferdig = time.time()

    turer, talerfeil = [], None
    try:
        turer = skill_talere(lyd, sr)
    except Exception as e:  # teksten er fortsatt nyttig uten talere. Feilen vises i utkastet.
        talerfeil = str(e)[:400]
        logg("Talerskille feilet:", e)

    avsnitt = lag_avsnitt(sett_talere(ord_, turer))
    data = {
        "varighet": round(varighet, 1), "modell": modell, "talerfeil": talerfeil,
        "talere": sorted({x["taler"] for x in avsnitt}, key=lambda t: int(t.split()[-1])),
        "avsnitt": avsnitt,
        "sekunder": {"tekst": round(tekst_ferdig - start), "talere": round(time.time() - tekst_ferdig)},
    }
    tmp_ut = a.ut + ".tmp"
    with open(tmp_ut, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp_ut, a.ut)
    logg("Ferdig på %.1f minutter" % ((time.time() - start) / 60))


if __name__ == "__main__":
    main()
