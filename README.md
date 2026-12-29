# Utgiftskollen · Dyfors Ekonomi

Utgiftskollen är en Streamlit-app för att hålla koll på gemensamma månadsutgifter. Jimmy och sambon kan lägga in räkningar, markera vad som är betalt och se vem som ska swisha vem.

Kodrepot kan vara publikt. Själva utgifterna ska ligga i ett separat **privat** datarepo, och appen skyddas med lösenord.

## Funktioner

- Lösenordsskyddad inloggning
- Lägg till månadsutgifter med kategori, belopp, betalare, fördelning och beskrivning
- Markera utgifter som betalda eller obetalda direkt i listan
- Redigera, filtrera och ta bort utgifter
- Kopiera fasta utgifter till en ny månad med ett klick
- Månadsöversikt med total, betalt, obetalt och avräkning
- Sammanställning över flera månader och CSV-export
- Namnbyte och justerbar standardfördelning, till exempel efter inkomst

Avräkningen räknas på utgifter som är markerade som **betalda**. Obetalda räkningar syns i översikten men påverkar inte swish-beloppet förrän de är lagda.

## Köra lokalt

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

Öppna sedan [http://localhost:8501](http://localhost:8501).

Som standard krävs lösenord även lokalt. Det säkra standardläget är att appen **inte** öppnas förrän `APP_PASSWORD` finns. För lokal utveckling utan lösenord, sätt uttryckligen:

```toml
DEV_NO_PASSWORD = true
```

i `.streamlit/secrets.toml`, eller exportera `DEV_NO_PASSWORD=true`. Sätt aldrig den flaggan i molnet.

Utan GitHub-hemligheter sparas data lokalt i `data/expenses.json`. Filen skapas vid behov och är ignorerad av git.

## 1. Skapa ett privat datarepo

1. Skapa ett nytt **privat** repo, till exempel `Dymarkowski/Bogfors-ekonomi-data`.
2. Lägg gärna till en README så att branchen `main` finns.
3. Utgiftsfilen behöver inte finnas från början. Appen behandlar saknad fil eller tomt repo som tom data och skapar `expenses.json` vid första sparningen.

## 2. Skapa en token som bara når datarepot

1. Öppna GitHub → **Settings** → **Developer settings** → **Personal access tokens** → **Fine-grained tokens**.
2. Ge token åtkomst **endast** till `Dymarkowski/Bogfors-ekonomi-data`.
3. Sätt **Contents: Read and write**.
4. Kopiera token. Lägg den aldrig i kodrepot.

## 3. Gör kodrepot publikt och deploya en publik app

1. Gör `Dymarkowski/Bogfors-ekonomi` publikt på GitHub.
2. Gå till [share.streamlit.io](https://share.streamlit.io) och skapa en **publik** app från det repot.
3. Sätt **Main file path** till `app.py`.
4. Streamlit Community Cloud har tillfälligt filsystem. Lokal data försvinner när appen somnar, så GitHub-lagring mot det privata datarepot måste vara påslagen.

## 4. Klistra in secrets

I Streamlit Community Cloud: appen → **Settings** → **Secrets**:

```toml
APP_PASSWORD = "ett-starkt-gemensamt-losenord"
GITHUB_TOKEN = "github_pat_..."
GITHUB_REPO = "Dymarkowski/Bogfors-ekonomi-data"
GITHUB_BRANCH = "main"
GITHUB_DATA_PATH = "expenses.json"
```

- `APP_PASSWORD` krävs. Saknas det visar appen bara en installationsruta, inte utgifterna.
- `GITHUB_REPO` ska vara det **privata datarepot**, inte kodrepot.
- `GITHUB_BRANCH` är valfri och blir `main` om den saknas.
- `GITHUB_DATA_PATH` är valfri och blir `expenses.json` om den saknas.

Lokalt kan samma värden läggas i `.streamlit/secrets.toml`. Den filen är gitignorerad. En mall finns i `.streamlit/secrets.toml.example`.

## 5. Dela med sambon

Skicka appens publika URL och lösenordet till Viktoria. Standardnamnen är redan Jimmy och Viktoria, och de kan ändras under **Inställningar**.

Efter fem felaktiga lösenord väntar appen en kort stund innan nya försök tillåts. **Logga ut** finns under **Inställningar**.

## Tester

```bash
pip install pytest
pytest -q
```

Testerna täcker fördelning, avräkning, kopiering av fasta utgifter, lösenordskontroll och lagring mot saknad fil eller separat datarepo.
