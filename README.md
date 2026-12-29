# Utgiftskollen · Dyfors Ekonomi

Utgiftskollen hjälper Jimmy och Viktoria att dela månadens räkningar och hålla koll på små gemensamma köp. Kodrepot kan vara publikt. Själva beloppen ligger i ett separat **privat** datarepo, och appen skyddas med lösenord.

## Så fungerar appen

- **Hem** visar månadens räkningar, saknade belopp och avräkningen.
- Återkommande poster är antingen **Fast** (till exempel hyra) eller **Rörlig** (till exempel el). De hanteras under **Mer → Poster**.
- En ny månad skapas med knappen **Skapa [månad]**. Fasta poster får sitt standardbelopp. Rörliga poster skapas utan belopp och markeras med **Belopp saknas**.
- Alla månadsräkningar delas med samma globala fördelning, som standard 50/50. Varje person betalar sina egna räkningar. Den som har betalat mindre än sin andel swishar mellanskillnaden. Betald-status är en checklista och styr inte swish-beloppet.
- Avräkningen visas som preliminär tills alla belopp är ifyllda.
- **Delade köp** fungerar som en enkel Splitwise-lista med eget löpande saldo och knappen **Gör upp**. Det saldot blandas inte med månadens räkningar.
- **Historik** visar månadsutveckling, kategorier och CSV-export.

## Migrering av äldre data

När appen läser en äldre fil flyttas datan till schemaversion 2:

- Utgifter markerade som **fast utgift** blir fasta månadsräkningar och läggs till i listan över återkommande poster.
- Övriga engångsutgifter blir **delade köp**, med datum satt till den första dagen i den gamla månaden.
- Gamla fördelningar per post sparas, så tidigare 100-procentsfördelningar fortsätter att gälla.
- Personer lagras med stabila id:n, `person1` och `person2`.

Originalposterna sparas också kvar som `legacy_expenses`.

## Köra lokalt

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

Som standard krävs lösenord även lokalt. För lokal utveckling utan lösenord, sätt `DEV_NO_PASSWORD = true`. Sätt aldrig den flaggan i molnet.

Utan GitHub-hemligheter sparas data lokalt i `data/expenses.json`. Filen är ignorerad av git.

## Publicering

1. Skapa ett privat datarepo, till exempel `Dymarkowski/Bogfors-ekonomi-data`, gärna med en README så att `main` finns.
2. Skapa en fine-grained token med åtkomst **endast** till datarepot och behörigheten **Contents: Read and write**.
3. Gör kodrepot `Dymarkowski/Bogfors-ekonomi` publikt och deploya en publik app på Streamlit Community Cloud med `app.py`.
4. Klistra in secrets:

```toml
APP_PASSWORD = "ett-starkt-gemensamt-losenord"
GITHUB_TOKEN = "github_pat_..."
GITHUB_REPO = "Dymarkowski/Bogfors-ekonomi-data"
GITHUB_BRANCH = "main"
GITHUB_DATA_PATH = "expenses.json"
```

5. Dela appens URL och lösenordet med Viktoria.

## Tester

```bash
pip install pytest
pytest -q
```
