# planke-sving

Legg et lydopptak av styremøtet i en mappe på Windows-maskinen. Da kommer et utkast til referat i Word av seg selv, i samme form som de tidligere referatene.

Utkastet må alltid leses, rettes og godkjennes av et menneske.

## Installere

1. [Snippmaster](https://github.com/zseniclausenventures/snippmaster) må være installert og startet minst én gang. Appen bruker talemodellene derfra.
2. Google Drive må være startet, og en Anthropic-nøkkel må ligge klar.
3. Åpne PowerShell fra Start-menyen, lim inn dette og trykk Enter:

```powershell
irm https://raw.githubusercontent.com/zseniclausenventures/planke-sving/main/scripts/install-windows.ps1 | iex
```

Den samme kommandoen oppdaterer appen. Mapper, nøkkel og loggen over behandlede opptak beholdes.

Opptak som alt ligger i mappen når appen installeres første gang, blir ikke behandlet.

### Rett fra mobilen

Lag en mappe som heter `Møteopptak` i Google Drive, og kjør kommandoen over én gang til. Da overvåker appen den mappen i stedet. Etter møtet deler du opptaket fra mobilen til Google Drive og velger `Møteopptak`. Laptopen lager referatet neste gang den er på.

Ligger mappen inne i en mappe som er delt med andre, kan de høre opptaket og lese transkripsjonen.

### Velge andre mapper

Denne åpner to vinduer der du velger mappen for opptak og mappen for referater. Utkastene lagres i samme mappe som de tidligere referatene, fordi appen bruker dem som mal og henter åpne aksjoner derfra.

```powershell
$env:PLANKE_SVING_VELG=1; irm https://raw.githubusercontent.com/zseniclausenventures/planke-sving/main/scripts/install-windows.ps1 | iex
```

## Bruke

1. **Legg opptaket i opptaksmappen.** Resten går av seg selv i bakgrunnen. Maskinen må være på, og et langt møte kan ta flere timer.
2. **Et varsel sier fra når utkastet er klart.** Det ligger i referatmappen som `ÅÅÅÅ.MM.DD_Styrereferat.docx`.
3. **Les den røde boksen øverst først.** Der står alt som er uklart.
4. **Slett boksen når referatet er rettet og godkjent.** Først da brukes det som mal, og aksjonene følger med til neste møte.

På skrivebordet ligger to snarveier:

- **planke-sving** åpner referatmappen.
- **planke-sving - Kjør nå** behandler nye opptak med en gang, og prøver de som feilet på nytt. Du kan også dra en lydfil og slippe den på snarveien, for eksempel et gammelt opptak.

Si gjerne dato, sted, navn og vedtak tydelig i møtet. Det gir et bedre utkast.

## Personvern

- **Appen sender aldri lyden noe sted.** Transkriberingen skjer lokalt. Ligger opptaksmappen i Google Drive eller en annen skytjeneste, lagres lyden og transkripsjonen også der.
- **Teksten fra styremøter sendes til Claude API** (Anthropic), sammen med de fem siste referatene. Si fra til deltakerne at møtet tas opp og behandles slik.
- **Opptak som ikke ligner et styremøte, sendes ikke.** De blir bare transkribert på maskinen. «Kjør nå» spør om hvert enkelt.
- **Opptaket kan slettes når referatet er godkjent.** Tekstversjonen ligger i undermappen `Transkripsjoner` til du sletter den.
- Nøkkelen ligger i Windows Credential Manager.

## Innstillinger

`%USERPROFILE%\.planke-sving\config.json`:

| Felt | Betydning |
|---|---|
| `opptaksmappe`, `protokollmappe` | Mappene. «Min disk» og «My Drive» virker begge |
| `maks_kostnad_usd` | Tak per protokoll. Appen stopper og varsler heller enn å gå over |
| `min_minutter` | Kortere opptak regnes ikke som et møte |
| `antall_protokoller` | Hvor mange tidligere referater som sendes med |

Forbruk per protokoll står i `logs\forbruk.csv`, og feil i `logs\planke-sving.log`.

## Avinstallere

```powershell
Unregister-ScheduledTask planke-sving -Confirm:$false
```

Slett deretter `%USERPROFILE%\.planke-sving`, de to snarveiene og `planke-sving` i Windows Credential Manager. Referater og opptak røres ikke.

## Utvikling

```bash
git config core.hooksPath .githooks
uv run pytest
```

Repoet skal aldri inneholde nøkler, lydfiler, transkripsjoner eller referater. Sperren over stopper dem lokalt, og GitHub Actions sjekker på nytt.

Lisens: MIT.
