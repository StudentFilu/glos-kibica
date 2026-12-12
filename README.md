# Głos Trybun vs Głos Kanapy + Tętno Meczu

Aplikacja hackathonowa działająca w 100% lokalnie w pamięci (zero baz danych, zero zewnętrznych zależności npm/pip) na Pythonie 3.14+.

## Uruchomienie

```bash
python3 app.py
```

Domyślnie serwer startuje pod adresem `http://0.0.0.0:8080` (możesz zmienić port przez `PORT=8090 python3 app.py`).

## Widoki

- `/live` — ekran transmisji / telebimu + panel sterowania demo (`28'`, `45'`, `84'`), przycisk `+500 kibiców`, wykres na żywo (`% głosów` i średnie `BPM`), sponsorowany moduł **Strefa Napięcia**, **komentarz AI** (1 zdanie kontrastujące emocje stadionu i decyzje kanapy) oraz automatyczne **kody QR**.
- `/stadion` — widok mobile-first dla kibica na stadionie (wybór 1 z 2 impulsów taktycznych, wybór sektora, opcjonalna symulacja pulsu BPM z opaski sportowej).
- `/kanapa` — widok mobile-first dla widza przed ekranem (wybór impulsu, wybór miasta oraz miejsca: dom vs bar/strefa kibica, opcjonalny puls BPM).
- `/` — strona startowa z szybkim przejściem do wszystkich 3 widoków.

## Podłączenie zewnętrznego API asystenta AI (opcjonalne)

Moduł komentarza AI działa od razu w trybie lokalnym. Aby podpiąć zewnętrzne API LLM, użyj zmiennych środowiskowych przed uruchomieniem lub kliknij przycisk **⚙ API AI** bezpośrednio na `/live`:

```bash
# OpenAI / kompatybilne API:
export OPENAI_API_KEY="sk-..."
export OPENAI_MODEL="gpt-4o-mini"

# lub Google Gemini API:
export GEMINI_API_KEY="AIza..."
export GEMINI_MODEL="gemini-2.5-flash"
```

## Testy

```bash
python3 -m unittest discover -s tests -v
```
