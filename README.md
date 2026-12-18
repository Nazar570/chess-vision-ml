# Czytelnia szachowa

## Uruchomienie lokalne

Backend uruchom z katalogu `backend`. Wymaga Pythona 3.11 lub nowszego, środowiska `.venv` i pakietów z `backend/requirements.txt`.

```bash
cd backend
env BACKEND_PORT=8029 BACKEND_RELOAD=false ../.venv/bin/python run.py
```

Uruchom frontend w drugim terminalu z katalogu repozytorium. Instalacja zależności wymaga Node.js 22.13 lub nowszego.

```bash
cd frontend
npm ci
python3 -m http.server 5589 --bind 127.0.0.1
```

Otwórz czytelnię. Bez parametru `backend` strona używa ostatnio wybranego adresu lub domyślnie portu 8001. Dla zakładek używaj tego samego adresu frontendu i profilu przeglądarki. [Czytelnia na porcie 5589](http://127.0.0.1:5589/?backend=http://127.0.0.1:8029)

## Czytanie i komentarz

- Wczytaj PDF z warstwą tekstową lub eksport JSON z rozdziałami. Numery stron w czytniku odnoszą się do pliku PDF.
- **Spis treści** korzysta z zakładek PDF-u lub linków w jego spisie treści. **Strony książki** obejmują także wstępy i tekst bez ruchów, a **Partie i pozycje** prowadzą do odtworzonych linii. Kliknięcie ruchu lub diagramu na stronie ustawia planszę.
- **Oryginalny PDF** otwiera tę samą stronę w podglądzie. Czytelnia przechowuje ostatni import wraz z PDF-em w przeglądarce, żeby można było wrócić po odświeżeniu.
- Przy imporcie PDF możesz zaznaczyć **Przygotuj skrót komentarza**. Oryginał otwiera się od razu. Skrót standardowy powstaje w tle i pomija wyłącznie zatwierdzone fragmenty prozy. Widok możesz zmienić podczas oczekiwania. Lokalny model ustawisz zmiennymi `USE_LOCAL_LLM=true`, `OLLAMA_BASE_URL` i `OLLAMA_MODEL` (domyślnie `gemma3:4b`). Gemini włączysz przez `USE_LOCAL_LLM=false` i `GEMINI_API_KEY`. Model główny to `GEMINI_MODEL` (domyślnie `gemini-3.5-flash-lite`), a zapasowe to `GEMINI_FALLBACK_MODELS` (domyślnie `gemini-3.1-flash-lite`). Gemini odczytuje też strony bez warstwy tekstowej.

## Zakładki i trening

- Wybierz ruch albo diagram i kliknij **Dodaj zakładkę**. Sekcja **Zakładki** pozwala otworzyć pozycję, zagrać, zmienić nazwę lub usunąć wpis. Po odświeżeniu czytelnia przywraca gałąź, kartę i profil, jeśli zapisała książkę w IndexedDB. Bez tej kopii zakładka otwiera samodzielną pozycję. Wczytanie zgodnego PDF-u lub eksportu JSON ponownie udostępnia drzewo i tekst.
- **Zagraj z tej pozycji** otwiera ustawienia strony i poziomu. Przy nieustalonej stronie na ruchu wybierz ją osobno. W partii możesz klikać pola, przeciągać figury lub użyć strzałek i Entera. **Podpowiedź** zaznacza ruch i podaje go w SAN. **Od nowa** przywraca pozycję startową.
- Backend weryfikuje pełny FEN oraz legalność ruchów. Jeżeli legalna ścieżka rozdziału prowadzi do zapisanego FEN-u, jest uwzględniana przy powtórzeniach. Dla samodzielnego diagramu lub pozycji po umownym pasie w komentarzu historia powtórzeń zaczyna się od pozycji startowej.
- Suwak rozmiaru planszy działa w czytaniu i treningu. Ustawienie jest zapamiętane w przeglądarce.

## Stockfish

Domyślnie backend szuka pliku `backend/models/stockfish-19/stockfish-linux-x86-64-universal`, następnie `stockfish` w `PATH` i `/usr/games/stockfish`. Zmienna `STOCKFISH_PATH` wskazuje konkretny plik wykonywalny. Katalog `backend/models/` jest ignorowany przez Git.

Dla Linux x86-64 poniższe polecenia pobierają i weryfikują oficjalny Stockfish 19. Uruchom je z katalogu repozytorium.

```bash
sf_tmp_dir=$(mktemp -d)
curl -fL 'https://github.com/official-stockfish/Stockfish/releases/download/sf_19/stockfish-linux-x86-64-universal.tar.gz' -o "$sf_tmp_dir/stockfish-19.tar.gz"
printf '%s  %s\n' '9defc0d4e55d49c65a6d042f3e571a39fcea499ade6dbe741b53b8c65e03611f' "$sf_tmp_dir/stockfish-19.tar.gz" | sha256sum -c - &&
  tar -xzf "$sf_tmp_dir/stockfish-19.tar.gz" -C "$sf_tmp_dir" stockfish/stockfish-linux-x86-64-universal stockfish/Copying.txt &&
  install -D -m 755 "$sf_tmp_dir/stockfish/stockfish-linux-x86-64-universal" backend/models/stockfish-19/stockfish-linux-x86-64-universal &&
  install -m 644 "$sf_tmp_dir/stockfish/Copying.txt" backend/models/stockfish-19/Copying.txt
```

Poziomy wynikają z zakresu `UCI_Elo` zgłaszanego przez silnik. Stockfish 19 używa tu 1320, 1788, 2255, 2722 i 3190 Elo UCI. To wartości kalibracji producenta. Gra ma budżet 0,5 s na ruch. Podpowiedzi działają na pełnej sile z budżetem 0,25 s lub 1,5 s. Każde zadanie używa świeżego procesu z 1 wątkiem i 16 MiB tablicy haszującej. Backend wykonuje jedno zadanie silnika jednocześnie. Przy niedostępnym silniku można nadal czytać książki i używać zakładek. [Oficjalne wydanie i suma](https://github.com/official-stockfish/Stockfish/releases/expanded_assets/sf_19) · [Kalibracja Elo UCI](https://official-stockfish.github.io/docs/stockfish-wiki/Stockfish-FAQ.html#how-do-skill-level-and-uci_elo-work)

## Testy

- Backend w katalogu `backend` — `../.venv/bin/python -m pytest -q tests`.
- Frontend w katalogu `frontend` — `npm ci`, następnie `npm test`.

Testy gry używają kontrolowanej atrapy UCI i działają bez pobierania lub instalowania silnika.

Zestaw figur to rastrowa wersja figur Cburnetta dystrybuowana z chessboard.js. [Figury na Wikimedia Commons](https://commons.wikimedia.org/wiki/Category:SVG_chess_pieces/Standard_transparent) · [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/)
