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

## Avvik fra ~/.claude/stack.md (godkjent av eieren 22.12.2026)
- Python-bakgrunnsjobb i stedet for web/Tauri: appen har ikke eget grensesnitt og må gjenbruke Snippmasters Python-miljø.
- Python 3.12, samme som Snippmaster.
- Nøkkel i Windows Credential Manager, ikke Doppler. Logg lokalt, ikke Sentry: innholdet er et privat styres.
- Offentlig repo, så `irm | iex` virker.

## Konvensjoner
- Norsk bokmål i grensesnitt og kommentarer. Ingen emojier.
- Snippmaster endres aldri herfra, heller ikke Python-miljøet dens.
- Test: `uv run pytest`.
- Update CLAUDE.md if data models, new features, or architecture changed.
