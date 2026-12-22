# CLAUDE.md - planke-sving

Windows-app som lager utkast til styreprotokoll fra lydopptak. Kjører i bakgrunnen, uten vindu.

## Offentlig repo
- Aldri nøkler, lydfiler, transkripsjoner, protokoller, personnavn eller private stier. Eksempelfiler ligger i `samples/` (ignorert av git).
- `.githooks/pre-commit` (gitleaks + forbudte filtyper) må være på: `git config core.hooksPath .githooks`. CI gjentar sjekken.
- Tester lager egne syntetiske data. De bruker aldri `samples/`.

## Arkitektur
- `src/planke_sving/config.py`: `config.json` i `%USERPROFILE%\.planke-sving`. Prøver både «Min disk» og «My Drive».
- `opptak.py`: finner lydfiler, venter på stabil størrelse, leser dato fra navn eller fil, `fil_id` som tåler navnebytte.
- `tilstand.py`: `behandlet.json` (statuser `ferdig`, `fra_for`, `ikke_mote`, `feilet`) og låsen mellom overvåking og «Kjør nå». Skadet logg stopper appen med vilje.
- `transkriber.py`: frittstående skript som kjøres med Snippmasters Python (`~/.klippverk/venv`) som egen prosess. Importer aldri noe fra pakken her, og ikke legg til avhengigheter. Prøver talerskille på nytt uten oneDNN hvis det feiler på CPU.
- `transkripsjon.py`: starter `transkriber.py` uten vindu og med lav prioritet, holder maskinen våken, mellomlagrer i `transkripsjoner/<id>.json` (slettes når protokollen er ferdig, ellers etter 14 dager).
- `protokoller.py`: finner tidligere protokoller (nyeste dato, høyeste revisjon, én per møte), hopper over filer med gjennomgangsboksen (ikke godkjent), lagrer med `open("xb")` så ingenting kan overskrives.
- `maldok.py`: deler malen i nummererte blokker (`P1`, `T1`). Claude velger malblokk per avsnitt, `word.py` kopierer formatet derfra. Koden kjenner derfor ingen bestemt mal.
- `standardmal.py`: enkel mal som brukes når protokollmappen bare har PDF-er. Innholdet følger fortsatt PDF-ene.
- Protokollene kan være uformelle: ingen saksnumre, ingen aksjonsliste, alt i stilen «Normal» med fet og understreking for hånd. `maldok.beskrivelse()` viser derfor formateringen, og aksjoner hentes da fra løpende tekst.
- `referat.py`: lokal sjekk av om opptaket er et styremøte (før noe sendes), instruksen, skjemaet `Referat`, kallet, kostnadstak, `logs/forbruk.csv` og mekanisk kontroll av svaret (vedtak må ha ordrett sitat, åpne aksjoner må være med).
- `word.py`: bygger .docx fra malfilen. Gjennomgangsboksen øverst er også UTKAST-merket. Slettes den, regnes protokollen som godkjent.
- `flyt.py`: ett opptak fra start til slutt, `Overvaaking` (sveip hvert 15. sekund) og `kjor_naa`. Drive borte og nettbrudd teller ikke som mislykkede forsøk.
- Opptaksmappen kan ligge i Google Drive (en mappe som heter `Møteopptak`, inntil tre nivåer under `Min disk`, som installasjonen finner selv). `PLANKE_SVING_VELG=1` gir mappevalg i vindu. Er Drive ikke startet, venter overvåkingen stille i 15 minutter før den varsler.
- `varsel.py`: Windows-varsler. Tekst sendes som miljøvariabler, aldri inn i skriptet. winotify er avvist fordi den setter filnavn rett inn i PowerShell-kode.
- `__main__.py`: `overvak`, `kjor [fil ...]`, `aapne`, `status`, `oppsett <opptak> <protokoller>`, `nokkel` (prøver nøkkelen før den lagres), `har-nokkel`.
- `scripts/install-windows.ps1`: installasjon og oppdatering. Eget miljø i `.planke-sving\venv` med låste pakker (`uv sync --frozen`). Finner mappene selv og spør bare når den må. Autostart med Planlagte oppgaver, ellers Oppstart-mappen. Filen skal være UTF-8 uten BOM, for den kjøres med `irm | iex` i Windows PowerShell 5.1.
- `.github/workflows/installasjon.yml`: installerer på en ren Windows-maskin og lar bakgrunnsoppgaven behandle et opptak, med en liten talemodell og uten Claude. Kjør den før hver endring regnes som ferdig.

## Personvern
- Opptaksmappen kan ha private opptak. Bare det som ligner et styremøte, sendes til Claude. «Kjør nå» spør om hvert enkelt av de andre.
- Lyd sendes aldri. Loggen skal aldri inneholde tekst fra opptak.

## Avvik fra ~/.claude/stack.md (godkjent av eieren 22.12.2026)
- Python-bakgrunnsjobb i stedet for web/Tauri: appen har ikke eget grensesnitt og må gjenbruke Snippmasters Python-miljø.
- Python 3.12, samme som Snippmaster.
- Nøkkel i Windows Credential Manager, ikke Doppler. Logg lokalt, ikke Sentry: innholdet er et privat styres.
- Offentlig repo, så `irm | iex` virker.

## Konvensjoner
- Norsk bokmål i grensesnitt og kommentarer. Ingen emojier.
- Snippmaster endres aldri herfra, heller ikke Python-miljøet dens.
- Test: `uv run pytest`. CI kjører på Windows, og Windows-resultatet er det som teller.
- Transkribering på Mac: eget miljø `.venv-transkriber` og `PLANKE_SVING_MODELLER=.modeller`.
- `PLANKE_SVING_HJEM` flytter `.planke-sving` under testing.
- Update CLAUDE.md if data models, new features, or architecture changed.
