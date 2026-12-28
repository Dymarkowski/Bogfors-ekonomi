# Utgiftskollen · Bogfors Ekonomi

Utgiftskollen är en enkel Streamlit-app för att hålla koll på gemensamma månadsutgifter. Jimmy och sambon kan lägga in räkningar, markera vad som är betalt och se vem som ska swisha vem.

Appen är byggd för två personer, med namn och fördelning som går att ändra under **Inställningar**.

## Funktioner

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

Öppna sedan adressen som Streamlit visar, oftast [http://localhost:8501](http://localhost:8501).

Utan GitHub-hemligheter sparas allt i `data/expenses.json`. Det fungerar bra på den egna datorn. I sidomenyn syns statusen **Lokal lagring**.

## Publicera privat på Streamlit Community Cloud

1. Gå till [share.streamlit.io](https://share.streamlit.io) och logga in med GitHub.
2. Välj **Create app** och peka på det här repot: `Dymarkowski/Bogfors-ekonomi`.
3. Sätt **Main file path** till `app.py`.
4. Under **Advanced settings**, välj att appen ska vara privat om kontot stödjer det.
5. Deploya appen.

Streamlit Community Cloud har ett tillfälligt filsystem. Lokal `data/expenses.json` försvinner när appen somnar eller deployas om. Därför ska GitHub-lagring vara påslagen i molnet.

## GitHub-lagring med `st.secrets`

Skapa en GitHub-token som kan läsa och skriva innehållet i det här privata repot:

1. Öppna GitHub → **Settings** → **Developer settings** → **Personal access tokens**.
2. Skapa en fine-grained token med åtkomst till `Dymarkowski/Bogfors-ekonomi`.
3. Ge behörigheten **Contents: Read and write**.
4. Kopiera token.

I Streamlit Community Cloud, öppna appen → **Settings** → **Secrets** och klistra in:

```toml
GITHUB_TOKEN = "github_pat_..."
GITHUB_REPO = "Dymarkowski/Bogfors-ekonomi"
GITHUB_BRANCH = "main"
```

`GITHUB_BRANCH` är valfri och blir `main` om den saknas.

Lokalt kan samma värden läggas i `.streamlit/secrets.toml`. Den filen ska inte checkas in.

När hemligheterna finns sparar appen varje ändring som en commit till `data/expenses.json`. Sidomenyn visar då **GitHub-lagring aktiv**. Om två personer sparar samtidigt hämtar appen den senaste filversionen och försöker igen.

## Bjuda in sambon

1. Öppna appen på Streamlit Community Cloud.
2. Gå till appens meny och välj **Settings** eller **Share**.
3. Bjud in sambon med hens e-postadress.
4. Be hen öppna inbjudan och logga in. Därefter kan ni båda lägga in utgifter i samma app.

Byt namnet **Sambo** till rätt namn under **Inställningar** när ni börjar använda appen.

## Tester

```bash
pip install pytest
pytest -q
```

Testerna täcker fördelning, avräkning, kopiering av fasta utgifter och både lokal lagring och GitHub-lagring.
