# gieniu

Konwersacyjny analityk danych CSV (Mistral Agents SDK). Agent przyjmuje link do pliku CSV w Google Drive i odpowiada po polsku na pytania o dane, obliczane wyłącznie stałymi narzędziami — bez sandboxa i bez wykonywania kodu na życzenie użytkownika.

## Jak działa

- Konektor `google_drive_mcp` (w imieniu użytkownika sesji) wyszukuje i odczytuje plik CSV.
- Cztery narzędzia w `main.py` wykonują całą pracę na danych: `load_csv`, `describe_columns`, `filter_rows`, `group_aggregate`.
- Sesja jest trwała: kolejne pytania korzystają z wczytanego pliku i historii rozmowy.
- `builtins` są ograniczone do minimum: konektor Drive wymaga `programmatic_tool_calling` (`run_typescript` + `search_tool_functions`), które instrukcje agenta ograniczają do wywołań narzędzi Drive. Wszystkie obliczenia na danych robią wyłącznie cztery narzędzia CSV.

## Testy

```bash
uv run python -m unittest discover -s tests -t . -v
```

## Uruchomienie i wdrożenie

```bash
uv run agents info     # podgląd konfiguracji agenta
uv run agents chat     # czat lokalny (wymaga MISTRAL_API_KEY)
uv run agents deploy   # wdrożenie zarządzane z wypushowanego commita
```

Wymaga połączenia Google Drive i GitHub na koncie Mistral Studio oraz repozytorium na github.com z zainstalowaną Mistral GitHub App.
