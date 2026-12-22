# planke-sving

Lager utkast til styreprotokoll fra et lydopptak, på en vanlig Windows-laptop.

Under bygging. Installasjonsskriptet er ikke klart ennå.

## Slik virker det

1. Et nytt opptak legges i opptaksmappen.
2. Opptaket transkriberes på maskinen, med talerskille. Lyden sendes aldri noe sted.
3. Ligner det et styremøte, sendes transkripsjonen og de siste protokollene til Claude API.
4. Et utkast i Word lagres i protokollmappen, med samme utseende som forrige protokoll.

Utkastet må alltid leses og godkjennes av et menneske.

## Hva repoet aldri inneholder

Nøkler, lydfiler, transkripsjoner eller protokoller. `.githooks/pre-commit` stopper dem lokalt, og GitHub Actions sjekker på nytt.
Slå på sperren etter kloning:

```bash
git config core.hooksPath .githooks
```

Lisens: MIT.
