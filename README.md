# ChessForest

Lokalny czytnik książek szachowych w PDF. Możesz czytać tekst obok planszy, odtwarzać partie i warianty, zapisywać pozycje oraz ćwiczyć ruchy z książki lub grać ze Stockfishem. Czytnik otwiera też zapisane opracowania w formacie JSON projektu.

## Uruchomienie lokalne

Potrzebujesz Pythona 3.11 lub nowszego, Node.js 22 (co najmniej 22.13) lub 24 oraz npm. W katalogu repozytorium utwórz środowisko Pythona i zainstaluj zależności backendu.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.txt
cd backend
BACKEND_RELOAD=false ../.venv/bin/python run.py
```

W drugim terminalu przejdź z katalogu repozytorium do `frontend`.

```bash
cd frontend
npm ci
npm run serve
```

Otwórz [ChessForest](http://127.0.0.1:5589/?backend=http://127.0.0.1:8001). Backend domyślnie działa pod `127.0.0.1:8001`. Jeśli ustawisz inny `BACKEND_PORT`, podaj go w parametrze `backend` w adresie czytnika. Bez parametru czytnik używa zapamiętanego adresu lub wartości domyślnej.

## Czytanie i nawigacja

- W menu **Otwórz książkę** wybierz PDF lub JSON zapisany w formacie ChessForest. Najlepiej działają PDF-y z warstwą tekstową. Import obejmuje do 500 stron. Wagi `backend/models/chess_piece_model.pth` umożliwiają rozpoznawanie diagramów rastrowych. Bez nich parser nadal odczytuje tekst i może rozpoznawać diagramy z czcionek szachowych.
- **Spis treści** korzysta z zakładek lub odsyłaczy w PDF-ie. Strony PDF-u obejmują też wstępy i tekst bez ruchów. W menu **Partie i pozycje** wyszukasz po tytule lub numerze strony PDF-u.
- Kliknij ruch lub diagram w tekście, żeby ustawić planszę. Strzałki i przyciski pod planszą prowadzą po wybranej linii i przełączają widok stron na stronę ruchu. Możesz wejść w wariant i wrócić do linii głównej. Bierki możesz też przesuwać samodzielnie: strzałki cofają i przywracają wtedy Twoje ruchy, aż wybierzesz **Wróć do pozycji z książki**. Gdy książka nie wskazuje strony na ruchu, domyślnie zaczynają białe i możesz to zmienić pod planszą. Przycisk **Otwórz pozycję na stronie …** pozwala przejść do miejsca w tekście także z innych zakładek.
- **Oryginalny PDF** otwiera bieżącą stronę pliku z własną nawigacją i powiększeniem. Zakładka **Nieodczytane** pokazuje ruchy, których parser nie przypisał do drzewa. Komentarz do pozycji znajduje się pod tekstem.
- Na małym ekranie użyj **Pokaż planszę** i **Wróć do tekstu**. Uchwyt pod planszą zmienia jej rozmiar i zapamiętuje ustawienie. Kliknięcie logo **ChessForest** wraca z treningu do czytnika.
- Przycisk głośnika w nagłówku wycisza dźwięki ruchów we wszystkich trybach. Przeglądarka zapamiętuje ustawienie.

## Biblioteka i zakładki

- Przy imporcie zaznacz **Zapisz książkę w bibliotece**, żeby zachować opracowanie i oryginalny PDF. Plik o tej samej zawartości można otworzyć z biblioteki bez ponownego importu. Po odświeżeniu czytnik otwiera ostatnią książkę, o ile zapisał ją w przeglądarce. Dla każdej książki pamięta osobno ostatnio otwartą stronę PDF. W tej samej karcie wraca też ten sam widok: pozycja, własne ruchy, rozpoczęta partia lub ćwiczenie.
- **Dodaj zakładkę** zapisuje pozycję i jej miejsce w książce. Zakładkę można otworzyć, nazwać lub usunąć. Gdy kopia książki jest dostępna, otwarcie zakładki przywraca pozycję w drzewie wraz z widokiem tekstu. W pozostałych przypadkach dostaniesz samą planszę. Wczytanie tej samej książki ponownie udostępnia drzewo.
- **Przećwicz** przy zakładce uruchamia ćwiczenie od zapisanej pozycji. Wybierz kolor, odtwarzaj jego ruchy, a aplikacja zagra odpowiedzi z książki. Możesz podejrzeć oczekiwany ruch lub zacząć od nowa. Ćwiczenie wymaga dostępnej kontynuacji z książki i działającego backendu do sprawdzania legalności ruchów.
- Książki i ostatni import są zapisane lokalnie w IndexedDB, a lista zakładek w `localStorage`. Używaj tego samego adresu frontendu i profilu przeglądarki, żeby wrócić do swoich danych.

## Gra od pozycji

**Zagraj z tej pozycji** otwiera wybór koloru i poziomu przeciwnika. Przy diagramie z nieustaloną stroną na ruchu wybierz ją osobno. Na planszy możesz klikać pola, przeciągać figury lub użyć strzałek i Entera. W trakcie partii możesz przejrzeć ruchy, poprosić o podpowiedź i rozpocząć ponownie od pozycji startowej.

Backend sprawdza FEN i legalność ruchów. Historia z książki jest uwzględniana przy powtórzeniach, jeżeli prowadzi legalnie do wybranej pozycji. Dla samodzielnego diagramu lub pozycji po umownym pasie historia zaczyna się od pozycji startowej.

## Skróty komentarza i skany

Przy imporcie PDF-u opcja **Przygotuj skrót komentarza** uruchamia przygotowanie dwóch skrótów w tle. Oryginał można czytać od razu. Profil komentarza wybierzesz w widoku tekstu wybranej partii.

Ustawienia backendu możesz zmienić w `.env`, korzystając z `.env.example`. Domyślny lokalny model komentarza to `gemma3:4b` w Ollamie. Jego adres i nazwę ustawisz przez `OLLAMA_BASE_URL` i `OLLAMA_MODEL`. Aby użyć Gemini, ustaw `USE_LOCAL_LLM=false` i podaj `GEMINI_API_KEY`. Modele ustawisz przez `GEMINI_MODEL` i `GEMINI_FALLBACK_MODELS`. Gemini może też transkrybować strony bez warstwy tekstowej, gdy włączone jest `LLM_VISION_TRANSCRIBE`. Transkrypcja przez lokalną Ollamę wymaga dodatkowo `OLLAMA_VISION_TRANSCRIBE=true` i modelu obsługującego obrazy.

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

Analiza Stockfish w czytelniku, ćwiczeniu pamięciowym i partii pokazuje do trzech propozycji ruchu. Kończy się po osiągnięciu głębokości 24 lub po wyczerpaniu budżetu 9,5 s na wyszukiwanie. Backend daje analizie 10 s od uruchomienia silnika.

Przeciwnik w partii gra po osiągnięciu głębokości 24 lub po wyczerpaniu czasu. Poziomy 1–5 mają odpowiednio 0,35 s, 0,60 s, 0,80 s, 7,5 s i 9,5 s na wyszukiwanie. Poziomy 1–4 korzystają z ograniczenia `UCI_Elo` zależnego od wersji silnika (1320, 1788, 2255 i 2722 w Stockfishu 19). Poziom 5 gra na pełnej sile w wyznaczonym czasie. [Oficjalne wydanie i suma](https://github.com/official-stockfish/Stockfish/releases/expanded_assets/sf_19) · [Kalibracja Elo UCI](https://official-stockfish.github.io/docs/stockfish-wiki/Stockfish-FAQ.html#how-do-skill-level-and-uci_elo-work)

Podpowiedzi w partii działają na pełnej sile z budżetem 0,25 s lub 1,5 s. Każde zadanie używa świeżego procesu z jednym wątkiem i 16 MiB tablicy haszującej. Backend wykonuje jedno zadanie silnika jednocześnie. Przy niedostępnym silniku można nadal czytać książki i używać zakładek.

## Testy

Z katalogu repozytorium zainstaluj zależności testowe i uruchom oba zestawy.

```bash
.venv/bin/python -m pip install pytest httpx
(cd backend && ../.venv/bin/python -m pytest -q)
npm --prefix frontend test
```

Testy gry używają kontrolowanej atrapy UCI. Część testów odczytu PDF-u uruchamia się, gdy odpowiednie książki testowe są dostępne lokalnie.

Zestaw figur to rastrowa wersja figur Cburnetta dystrybuowana z chessboard.js. [Figury na Wikimedia Commons](https://commons.wikimedia.org/wiki/Category:SVG_chess_pieces/Standard_transparent) · [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/)

Dźwięki ruchów to podglądy MP3 HQ nagrań el_boss z zestawu Chess Puzzle Blitz SFX. [Piece Placement](https://freesound.org/people/el_boss/sounds/546119/) · [Piece Capture](https://freesound.org/people/el_boss/sounds/546120/) · [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/)
