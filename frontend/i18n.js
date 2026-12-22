'use strict';

const LANGUAGE_KEY = 'chessReaderLanguage';
const languages = ['pl', 'en'];

const english = {
  'Język': 'Language',
  'Wyciszenie ruchów': 'Mute move sounds',
  'Polski': 'Polish',
  'English': 'English',
  'Otwórz książkę': 'Open book',
  'Książka PDF lub eksport JSON': 'PDF book or JSON export',
  'Przygotuj skrót komentarza': 'Prepare condensed commentary',
  'Wczytaj książkę': 'Load book',
  'Zapisz książkę w bibliotece': 'Save book to library',
  'Biblioteka': 'Library',
  'Brak książek w bibliotece.': 'The library is empty.',
  'Ta książka jest już w bibliotece.': 'This book is already in your library.',
  'Otwórz z biblioteki': 'Open from library',
  'Książka zapisana w bibliotece.': 'Book saved to the library.',
  'Usunąć książkę „{name}” z biblioteki?': 'Remove “{name}” from the library?',
  'Książka usunięta z biblioteki.': 'Book removed from the library.',
  'Nie udało się usunąć książki z biblioteki.': 'Could not remove the book from the library.',
  'Nie udało się otworzyć książki z biblioteki.': 'Could not open the book from the library.',
  'Nie można odczytać biblioteki z pamięci przeglądarki.': 'Cannot read the library from browser storage.',
  'Brak miejsca w pamięci przeglądarki. Nie zapisano książki w bibliotece.':
    'Browser storage is full. The book was not saved to the library.',
  'Nie udało się zapisać książki w bibliotece. Sprawdź dostęp do pamięci przeglądarki.':
    'Could not save the book to the library. Check access to browser storage.',
  'Brak miejsca w pamięci przeglądarki. Nie zapisano skrótu komentarza.':
    'Browser storage is full. The condensed commentary was not saved.',
  'Nie udało się zapisać skrótu komentarza w bibliotece.':
    'Could not save the condensed commentary to the library.',
  'Zakładki': 'Bookmarks',
  'Brak zapisanych pozycji. Zakładkę dodasz przy planszy.': 'No saved positions yet. Add a bookmark next to the board.',
  'Odczytuję strony i układam drzewo ruchów…': 'Reading pages and building the move tree…',
  'Otwórz swoją książkę szachową': 'Open your chess book',
  'Wybierz PDF lub zapisany rozdział JSON, by odtwarzać ruchy na planszy.':
    'Choose a PDF or a saved JSON chapter to replay its moves on the board.',
  'Wybierz książkę': 'Choose a book',
  'Oryginalny PDF': 'Original PDF',
  'Spis treści': 'Contents',
  'Spis treści książki': 'Book contents',
  'Partie i pozycje': 'Games and positions',
  'Szukaj partii, pozycji lub strony': 'Find a game, position or page',
  'Brak pasujących partii i pozycji.': 'No matching games or positions.',
  'Pokaż planszę': 'Show board',
  'Wróć do tekstu': 'Back to text',
  'Otwórz pozycję na stronie {page}': 'Open position on page {page}',
  'Pozycja z książki': 'Position from the book',
  'Pozycja na planszy': 'Position on the board',
  'Rozmiar planszy': 'Board size',
  'Przeciągnij, aby zmienić rozmiar planszy': 'Drag to resize the board',
  'Analiza Stockfish': 'Stockfish analysis',
  'Strona na ruchu': 'Side to move',
  'Wybierz stronę': 'Choose a side',
  'Białe': 'White',
  'Czarne': 'Black',
  'Promocja pionka': 'Pawn promotion',
  'Wróć do pozycji z książki': 'Back to the book position',
  'Początek linii': 'Start of line',
  'Poprzedni ruch': 'Previous move',
  'Poprzedni ruch (←)': 'Previous move (←)',
  'Następny ruch': 'Next move',
  'Następny ruch (→)': 'Next move (→)',
  'Koniec linii': 'End of line',
  'Obróć planszę': 'Flip board',
  'Warianty': 'Variations',
  'Zagraj z tej pozycji': 'Play from this position',
  'Przećwicz': 'Practise',
  'Ćwiczenie pamięciowe': 'Memory exercise',
  'Rozpocznij': 'Start',
  'Ruch książki…': 'Playing the book move…',
  'Umowny pas w książce…': 'Skipping a turn as shown in the book…',
  'Inny ruch niż w książce. Spróbuj ponownie.': 'That differs from the book move. Try again.',
  'Linia ukończona.': 'Line completed.',
  'Brak dalszych ruchów w tej linii.': 'There are no further moves in this line.',
  'Dalszy ruch w tej linii jest niedostępny.': 'The next move in this line is unavailable.',
  'Pozycja z książki jest niedostępna. Wczytaj książkę zapisaną w zakładce.': 'The book position is unavailable. Reopen the book for this bookmark.',
  'Dodaj zakładkę': 'Add bookmark',
  'Pozycja FEN': 'FEN position',
  'Komentarz i zapis': 'Commentary and notation',
  'Wariant': 'Variation',
  'Wróć do linii głównej': 'Back to the main line',
  'Komentarz autora': 'Author’s commentary',
  'Komentarz': 'Commentary',
  'Oryginał': 'Original',
  'Skrót standardowy': 'Condensed',
  'Suchy skrót': 'Terse',
  'Widok rozdziału': 'Chapter view',
  'Tekst książki': 'Book text',
  'Tekst wybranej partii': 'Text of the selected game',
  'Drzewo ruchów': 'Move tree',
  'Nieodczytane': 'Unresolved',
  'Poprzednia strona': 'Previous page',
  'Strona PDF': 'PDF page',
  'Przejdź': 'Go',
  'Następna strona': 'Next page',
  'Szczegóły odczytu': 'Reading details',
  'Lista diagramów': 'Diagram list',
  'Szachownica': 'Chessboard',
  'Sterowanie planszą': 'Board controls',
  'Wstecz': 'Back',
  'Dalej': 'Forward',
  'Twój kolor': 'Your colour',
  'Wybierz kolor': 'Choose a colour',
  'Poziom przeciwnika': 'Opponent level',
  'Zagraj': 'Play',
  'Sprawdź silnik ponownie': 'Check the engine again',
  'Ponów próbę': 'Try again',
  'Od nowa': 'Restart',
  'Zgłoś remis': 'Claim a draw',
  'Profil podpowiedzi': 'Hint profile',
  'Szybka': 'Quick',
  'Dokładna': 'Thorough',
  'Podpowiedź': 'Hint',
  'Zapis partii': 'Game record',
  'Ruchy w zapisie SAN': 'Moves in SAN',
  'Otwórz w nowej karcie': 'Open in a new tab',
  'Zamknij': 'Close',
  'Poprzednia strona oryginału': 'Previous page of the original',
  'Strona': 'Page',
  'Następna strona oryginału': 'Next page of the original',
  'Powiększenie PDF-u': 'PDF zoom',
  'Dopasuj': 'Fit',
  'Strona oryginalnego PDF-u': 'Page of the original PDF',

  '(pas)': '(pass)',
  's. {page}': 'p. {page}',
  'Partia': 'Game',
  'Od diagramu': 'From a diagram',
  'Pozycja': 'Position',
  'ruchy: {count}': 'moves: {count}',
  '{count} nieodczytane': '{count} unresolved',
  'Od pierwszego ruchu': 'From the first move',
  'Początek od diagramu': 'Starts from a diagram',
  '{placed}/{total} ruchów odtworzonych': '{placed}/{total} moves reconstructed',
  'Ruchy pominięte w drzewie znajdziesz na karcie Nieodczytane':
    'Moves left out of the tree are listed on the Unresolved tab',
  '{confirmed}/{total} diagramów potwierdzonych': '{confirmed}/{total} diagrams confirmed',
  'Diagramy odpowiadają pozycjom z drzewa': 'The diagrams match positions in the tree',
  '{count} po korekcie': '{count} corrected',
  'Jednoznaczna korekta błędu druku': 'Unambiguous correction of a misprint',
  'Strona na ruchu nieustalona': 'Side to move unknown',
  'Autor nie wskazuje strony na ruchu': 'The author does not say whose move it is',
  'Przerwa w zapisie': 'Gap in the notation',
  'Wydrukowano {printed} · odczytano {read}': 'Printed {printed} · read as {read}',
  'Poza drzewem · {reason}': 'Outside the tree · {reason}',
  'brak zgodnej pozycji': 'no matching position',
  'Diagram · s. {page}': 'Diagram · p. {page}',
  'Diagram poglądowy': 'Illustrative diagram',
  'Pozycja początkowa rozdziału': 'Starting position of the chapter',
  'Pozycja zgodna z zapisem': 'Position matches the notation',
  'Diagram samodzielny': 'Standalone diagram',
  'Nie odczytano tekstu na tej stronie.': 'No text was read on this page.',
  'Brak tekstu przy tej pozycji.': 'No text for this position.',
  'Strona PDF {page}': 'PDF page {page}',
  'Brak ruchów. Rozdział zawiera samodzielny diagram.': 'No moves. This chapter holds a standalone diagram.',
  'Wszystkie ruchy tego rozdziału udało się odtworzyć.': 'Every move in this chapter was reconstructed.',
  'Diagram': 'Diagram',
  'Samodzielny diagram autora.': 'The author’s standalone diagram.',
  'Pozycja początkowa': 'Starting position',
  'Linia główna': 'Main line',
  'Groźba': 'Threat',
  'Po umownym pasie widać groźbę': 'A null move shows the threat',
  'W druku: {move}': 'Printed: {move}',
  'Jednoznaczna korekta druku': 'Unambiguous misprint correction',
  'Diagram zgodny z pozycją': 'Diagram matches the position',
  'Przed pierwszym ruchem': 'Before the first move',
  'Z komentarza do {move}': 'From the note to {move}',
  'Fragment pominięty w skrócie': 'Passage left out of the condensed version',
  'Autor nie komentuje tego ruchu.': 'The author does not comment on this move.',
  'Własna linia · {move}': 'Own line · {move}',
  'Ruch czarnych': 'Black to move',
  'Ruch białych': 'White to move',
  'Upłynął czas oczekiwania na odpowiedź.': 'The request timed out.',
  'od początku': 'from the start',
  'po {move}': 'after {move}',
  'groźba: {line}': 'threat: {line}',
  'Diagram {index} · s. {page}': 'Diagram {index} · p. {page}',
  'Zgodny z zapisem': 'Matches the notation',
  'Bez potwierdzenia zapisem': 'Not confirmed by the notation',
  'Brak FEN': 'No FEN',
  'Strony: {count}': 'Pages: {count}',
  'Partie: {count}': 'Games: {count}',
  'Diagramy poglądowe: {count}': 'Illustrative diagrams: {count}',
  '{count} wywołań modelu ({backend})': '{count} model calls ({backend})',
  'Odczyt bez modelu językowego': 'Read without a language model',
  'Plik nie zawiera rozdziałów książki.': 'The file contains no book chapters.',
  'Nieprawidłowe dane o odczycie książki.': 'Invalid book reading data.',
  'Nieprawidłowy spis treści lub dane stron książki.': 'Invalid table of contents or page data.',
  'Niepełny rozdział w pliku.': 'Incomplete chapter in the file.',
  'Brak pozycji początkowej.': 'Missing starting position.',
  'Nieprawidłowa pozycja w drzewie.': 'Invalid position in the tree.',
  'Brak ruchu w gałęzi rozdziału.': 'Missing move in a chapter branch.',
  'Drzewo rozdziału jest niespójne.': 'The chapter tree is inconsistent.',
  'Nieprawidłowy diagram w rozdziale.': 'Invalid diagram in the chapter.',
  'Powstaje skrót. Możesz czytać oryginał.': 'The condensed version is being prepared. You can read the original meanwhile.',
  'Skrót niedostępny. Wyświetlam oryginał.': 'Condensed version unavailable. Showing the original.',
  'Niektóre fragmenty zachowały treść skrótu standardowego z powodu błędu skracania.':
    'Some passages kept the condensed text because shortening failed.',
  'Niektóre fragmenty zachowały oryginał z powodu błędu skracania.':
    'Some passages kept the original because shortening failed.',
  'Treść oryginalna odpowiada temu profilowi.': 'The original text already matches this profile.',
  'Treść odpowiada skrótowi standardowemu.': 'The text matches the condensed version.',
  'Brak połączenia z API pod adresem {base} ({error}). Sprawdź adres API w parametrze ?backend.':
    'Cannot reach the API at {base} ({error}). Check the API address in the ?backend parameter.',
  'API zwróciło HTTP {status}': 'The API returned HTTP {status}',
  'Nieczytelna odpowiedź API.': 'Unreadable API response.',
  'Plik nie zawiera rozpoznanych ruchów ani pozycji.': 'The file contains no recognised moves or positions.',
  'Błąd importu · {message}': 'Import error · {message}',
  'Nie udało się otworzyć zapisanego rozdziału.': 'Could not open the saved chapter.',

  'Nie można połączyć się z lokalnym backendem.': 'Cannot connect to the local backend.',
  'Backend zwrócił nieprawidłową odpowiedź ({status}).': 'The backend returned an invalid response ({status}).',
  'Gra z tej pozycji jest zakończona · {reason} ({result}).': 'The game is already over in this position · {reason} ({result}).',
  'Sprawdzam lokalny silnik…': 'Checking the local engine…',
  'Sprawdzam pozycję…': 'Checking the position…',
  'Stockfish myśli…': 'Stockfish is thinking…',
  'Sprawdzam ruch…': 'Checking the move…',
  'Przeglądasz partię · Możesz zagrać od tej pozycji': 'Reviewing the game · You can play on from this position',
  'Przeglądasz partię': 'Reviewing the game',
  '(na żądanie)': '(claimed)',
  'Twój ruch': 'Your move',
  'Ruch silnika': 'Engine’s move',
  'szach': 'check',
  'Gra od pozycji': 'Play from a position',
  'Partia ze Stockfishem': 'Game against Stockfish',
  'Zapisana pozycja': 'Saved position',
  '← Powrót do książki': '← Back to the book',
  '← Powrót do zakładek': '← Back to bookmarks',
  '← Powrót do zapisanej pozycji': '← Back to the saved position',
  '{label} (ok. {elo} Elo UCI)': '{label} (about {elo} UCI Elo)',
  'Zgłoś remis · {claim}': 'Claim a draw · {claim}',
  'Anuluj podpowiedź': 'Cancel hint',
  'Schowaj podpowiedź': 'Hide hint',
  'Stockfish szuka podpowiedzi…': 'Stockfish is looking for a hint…',
  'Podpowiedź {san} · {from} → {to}': 'Hint {san} · {from} → {to}',
  'Pozycja {ply} z {total}': 'Position {ply} of {total}',

  'Baza książek jest zajęta.': 'The book database is busy.',
  'Zakładka zawiera pozycję. Aby odzyskać tekst, wczytaj tę samą książkę.':
    'The bookmark keeps the position. Load the same book to get its text back.',
  'Dane zakładek są uszkodzone.': 'Bookmark data is corrupted.',
  'Nie można odczytać zakładek z pamięci przeglądarki.': 'Cannot read bookmarks from browser storage.',
  'Nie można zapisać zakładek. Sprawdź dostęp i wolne miejsce w pamięci przeglądarki.':
    'Cannot save bookmarks. Check access to browser storage and free space.',
  '✓ Zakładka zapisana': '✓ Bookmark saved',
  'Otwórz': 'Open',
  'Zmień nazwę': 'Rename',
  'Usuń': 'Delete',
  'Usunąć zakładkę „{name}”?': 'Delete the bookmark “{name}”?',
  'Zakładka usunięta.': 'Bookmark deleted.',
  'Nazwa zakładki': 'Bookmark name',
  'Zapisz nazwę': 'Save name',
  'Nazwa zakładki zapisana.': 'Bookmark name saved.',
  'Anuluj': 'Cancel',
  'Zakładka zapisana.': 'Bookmark saved.',

  'Białe mają przewagę': 'White is better',
  'Czarne mają przewagę': 'Black is better',
  'Równa pozycja': 'Equal position',
  '{result}, ocena białych {score}': '{result}, evaluation for White {score}',
  'Mat dla białych w {moves}': 'Mate for White in {moves}',
  'Mat dla czarnych w {moves}': 'Mate for Black in {moves}',
  'Głębokość {depth}': 'Depth {depth}',
  'Stockfish szuka pierwszego wyniku…': 'Stockfish is looking for a first result…',
  'Analiza czeka na silnik…': 'Analysis is waiting for the engine…',
  'Upłynął czas oczekiwania na analizę.': 'The analysis timed out.',

  'Wczytuję stronę…': 'Loading page…',
  'Oryginalna strona PDF {page}': 'Original PDF page {page}',
  'Podgląd tej strony jest niedostępny. Spróbuj otworzyć PDF w nowej karcie.':
    'Preview of this page is unavailable. Try opening the PDF in a new tab.',

  'pion': 'pawn',
  'skoczek': 'knight',
  'goniec': 'bishop',
  'wieża': 'rook',
  'hetman': 'queen',
  'król': 'king',
  'białe': 'white',
  'czarne': 'black',
  'puste': 'empty',
  'legalny cel': 'legal target',
  'Wybierz figurę do promocji': 'Choose a piece to promote to',
};

const serverMessages = [
  [/^Only PDF files are supported\.$/, 'Obsługiwane są tylko pliki PDF.', 'Only PDF files are supported.'],
  [/^Could not analyse this PDF \((\w+)\)\. Is it a valid, unencrypted PDF\?$/,
    'Nie udało się przeanalizować tego PDF-u ($1). Czy to poprawny, niezaszyfrowany plik PDF?',
    'Could not analyse this PDF ($1). Is it a valid, unencrypted PDF?'],

  [/^Move repair unavailable: (.*)$/s, 'Naprawa ruchów niedostępna: $1', 'Move repair unavailable: $1'],
  [/^(\d+) page\(s\) have no text layer and LLM transcription (.+): only their diagrams were read\.$/s,
    'Strony bez warstwy tekstowej: $1. Odczyt tekstu przez model językowy $2, więc odczytano tylko diagramy.',
    '$1 page(s) have no text layer and LLM transcription $2: only their diagrams were read.'],
  [/^Only the first (\d+) of (\d+) scanned pages were transcribed \(LLM_MAX_VISION_PAGES\)\.$/,
    'Odczytano tylko pierwsze $1 z $2 zeskanowanych stron (LLM_MAX_VISION_PAGES).',
    'Only the first $1 of $2 scanned pages were transcribed (LLM_MAX_VISION_PAGES).'],
  [/^Page (\d+) could not be transcribed: (.*)$/s, 'Nie udało się odczytać strony $1: $2', 'Page $1 could not be transcribed: $2'],
  [/^Page (\d+): the LLM transcription was discarded \((.*)\); its text was not read from the image\.$/s,
    'Strona $1: odczyt modelu językowego odrzucono ($2). Tekstu nie odczytano z obrazu.',
    'Page $1: the LLM transcription was discarded ($2); its text was not read from the image.'],
  [/^Page (\d+): the transcription shows (\d+) diagram\(s\), the image model found (\d+); text next to a diagram may be attached to the wrong one\.$/,
    'Strona $1: odczyt pokazuje diagramy: $2, a model obrazu znalazł: $3. Tekst przy diagramie może być przypisany do niewłaściwego.',
    'Page $1: the transcription shows $2 diagram(s), the image model found $3; text next to a diagram may be attached to the wrong one.'],
  [/^Page\(s\) (.+) are scans: their text was read from the page image by (.+) and could not be checked against a text layer\.$/,
    'Strony $1 to skany. Ich tekst odczytał z obrazu model $2 i nie dało się go sprawdzić z warstwą tekstową.',
    'Page(s) $1 are scans: their text was read from the page image by $2 and could not be checked against a text layer.'],
  [/^Only the first (\d+) of (\d+) pages were processed\.$/,
    'Przetworzono tylko pierwsze $1 z $2 stron.', 'Only the first $1 of $2 pages were processed.'],
  [/^(\d+) page\(s\) are scans with an OCR text layer and LLM transcription (.+): moves were read from the OCR text, which has no bold main line and may garble pieces\.$/s,
    'Skany z warstwą tekstową OCR: $1. Odczyt tekstu przez model językowy $2, więc ruchy odczytano z tekstu OCR, który nie wyróżnia linii głównej pogrubieniem i może przekręcać figury.',
    '$1 page(s) are scans with an OCR text layer and LLM transcription $2: moves were read from the OCR text, which has no bold main line and may garble pieces.'],
  [/^is off$/, 'jest wyłączony', 'is off'],
  [/^is not done with a local Ollama model by default \(small vision models invent page text; use Gemini, or set OLLAMA_VISION_TRANSCRIBE=true to try\)$/,
    'nie jest domyślnie wykonywany lokalnym modelem Ollama (małe modele wizyjne zmyślają tekst strony; użyj Gemini albo ustaw OLLAMA_VISION_TRANSCRIBE=true)',
    'is not done with a local Ollama model by default (small vision models invent page text; use Gemini, or set OLLAMA_VISION_TRANSCRIBE=true to try)'],
  [/^it shows no diagram where the page has (\d+)$/, 'nie pokazuje żadnego diagramu, choć strona ma ich $1',
    'it shows no diagram where the page has $1'],
  [/^it shows (\d+) diagrams where the page has (\d+)$/, 'pokazuje diagramy: $1, choć strona ma ich $2',
    'it shows $1 diagrams where the page has $2'],
  [/^only (\d+) of the (\d+) diagrams it locates are where the page has one$/,
    'tylko $1 z $2 wskazanych diagramów leży tam, gdzie strona ma diagram',
    'only $1 of the $2 diagrams it locates are where the page has one'],
  [/^only (\d+%) of its words occur in the page's OCR text$/, 'tylko $1 jego słów występuje w tekście OCR strony',
    'only $1 of its words occur in the page\'s OCR text'],
  [/^Commentary job expired or unknown\.$/, 'Zadanie skrótu wygasło albo jest nieznane.',
    'Commentary job expired or unknown.'],
  [/^GEMINI_API_KEY is not set$/, 'Nie ustawiono GEMINI_API_KEY', 'GEMINI_API_KEY is not set'],
  [/^GEMINI_RECORD_DB is required when imposing a request ceiling$/,
    'Przy limicie zapytań wymagany jest GEMINI_RECORD_DB',
    'GEMINI_RECORD_DB is required when imposing a request ceiling'],
  [/^Gemini \((.+?)\) returned an empty answer$/, 'Gemini ($1) zwrócił pustą odpowiedź',
    'Gemini ($1) returned an empty answer'],
  [/^All Gemini models are resting after quota or overload errors$/,
    'Wszystkie modele Gemini odpoczywają po przekroczeniu limitu lub przeciążeniu',
    'All Gemini models are resting after quota or overload errors'],
  [/^All Gemini models failed: (.*)$/s, 'Żaden model Gemini nie odpowiedział: $1', 'All Gemini models failed: $1'],
  [/^Gemini gave no answer within the request deadline: (.*)$/s,
    'Gemini nie odpowiedział w wyznaczonym czasie: $1', 'Gemini gave no answer within the request deadline: $1'],
  [/^Gemini request expired while waiting for the shared queue$/,
    'Zapytanie do Gemini wygasło w kolejce', 'Gemini request expired while waiting for the shared queue'],
  [/^Gemini request ceiling reached$/, 'Osiągnięto limit zapytań do Gemini', 'Gemini request ceiling reached'],
  [/^Ollama returned an unreadable answer$/, 'Ollama zwróciła nieczytelną odpowiedź', 'Ollama returned an unreadable answer'],
  [/^Ollama \((.+?)\) failed: (.*)$/s, 'Ollama ($1) nie odpowiedziała: $2', 'Ollama ($1) failed: $2'],

  [/^follows a move that could not be placed$/, 'następuje po ruchu, którego nie udało się odtworzyć',
    'follows a move that could not be placed'],
  [/^no position to play this move from$/, 'brak pozycji, od której można zagrać ten ruch',
    'no position to play this move from'],
  [/^illegal in the position reached by the preceding move$/, 'nielegalny w pozycji po poprzednim ruchu',
    'illegal in the position reached by the preceding move'],
  [/^no position in this game where the move is legal at this move number$/,
    'w tej partii nie ma pozycji, w której ruch byłby legalny przy tym numerze posunięcia',
    'no position in this game where the move is legal at this move number'],
  [/^The book jumps from move (\d+) to the diagram on page (\d+) \(move (\d+)\); the moves in between are not printed\.$/,
    'Książka przeskakuje od ruchu $1 do diagramu na s. $2 (ruch $3). Ruchy pomiędzy nie są wydrukowane.',
    'The book jumps from move $1 to the diagram on page $2 (move $3); the moves in between are not printed.'],

  [/^Stockfish jest niedostępny\. Sprawdź instalację lub STOCKFISH_PATH\.$/,
    'Stockfish jest niedostępny. Sprawdź instalację lub STOCKFISH_PATH.',
    'Stockfish is unavailable. Check the installation or STOCKFISH_PATH.'],
  [/^Stockfish jest zajęty\.$/, 'Stockfish jest zajęty.', 'Stockfish is busy.'],
  [/^Stockfish jest zajęty\. Ponów próbę\.$/, 'Stockfish jest zajęty. Ponów próbę.', 'Stockfish is busy. Try again.'],
  [/^Skonfigurowany program nie zgłasza się jako Stockfish\.$/,
    'Skonfigurowany program nie zgłasza się jako Stockfish.',
    'The configured program does not identify itself as Stockfish.'],
  [/^Stockfish przekroczył limit czasu\. Ponów próbę\.$/,
    'Stockfish przekroczył limit czasu. Ponów próbę.', 'Stockfish timed out. Try again.'],
  [/^Nie udało się wykonać zadania w Stockfishu\. Ponów próbę\.$/,
    'Nie udało się wykonać zadania w Stockfishu. Ponów próbę.', 'Stockfish could not complete the task. Try again.'],
  [/^Stockfish nie zakończył pracy w wyznaczonym czasie\.$/,
    'Stockfish nie zakończył pracy w wyznaczonym czasie.', 'Stockfish did not finish in time.'],
  [/^Ta wersja Stockfisha nie obsługuje pięciu poziomów UCI Elo\.$/,
    'Ta wersja Stockfisha nie obsługuje pięciu poziomów UCI Elo.',
    'This Stockfish version does not support five UCI Elo levels.'],
  [/^Stockfish nie zwrócił legalnej sugestii\.$/, 'Stockfish nie zwrócił legalnej sugestii.',
    'Stockfish returned no legal suggestion.'],
  [/^Stockfish zwrócił nielegalny ruch\. Ponów próbę\.$/, 'Stockfish zwrócił nielegalny ruch. Ponów próbę.',
    'Stockfish returned an illegal move. Try again.'],
  [/^Nie można rozpocząć gry\. Nieprawidłowa pozycja FEN\. (.*)$/s,
    'Nie można rozpocząć gry. Nieprawidłowa pozycja FEN. $1', 'Cannot start the game. Invalid FEN position. $1'],
  [/^Pozycja nie zawiera sześciu pól FEN\.$/, 'Pozycja nie zawiera sześciu pól FEN.',
    'The position does not have six FEN fields.'],
  [/^Na planszy musi być po jednym królu każdego koloru\.$/, 'Na planszy musi być po jednym królu każdego koloru.',
    'The board must have exactly one king of each colour.'],
  [/^Prawa do roszady są sprzeczne z ustawieniem figur\.$/, 'Prawa do roszady są sprzeczne z ustawieniem figur.',
    'The castling rights contradict the piece placement.'],
  [/^Pole bicia w przelocie jest nieprawidłowe\.$/, 'Pole bicia w przelocie jest nieprawidłowe.',
    'The en passant square is invalid.'],
  [/^Ustawienie figur lub wskazana strona na ruchu są nieprawidłowe\.$/,
    'Ustawienie figur lub wskazana strona na ruchu są nieprawidłowe.',
    'The piece placement or the side to move is invalid.'],
  [/^Partia jest zakończona\.$/, 'Partia jest zakończona.', 'The game is over.'],
  [/^Ten ruch jest nielegalny w bieżącej pozycji\.$/, 'Ten ruch jest nielegalny w bieżącej pozycji.',
    'This move is illegal in the current position.'],
  [/^W tej pozycji nie ma podstawy do zgłoszenia remisu\.$/, 'W tej pozycji nie ma podstawy do zgłoszenia remisu.',
    'There are no grounds to claim a draw in this position.'],
  [/^Wybierz ruch albo zgłoszenie remisu\.$/, 'Wybierz ruch albo zgłoszenie remisu.', 'Choose a move or a draw claim.'],
  [/^Mat$/, 'Mat', 'Checkmate'],
  [/^Pat$/, 'Pat', 'Stalemate'],
  [/^Niewystarczający materiał$/, 'Niewystarczający materiał', 'Insufficient material'],
  [/^Reguła 75 posunięć$/, 'Reguła 75 posunięć', '75-move rule'],
  [/^Pięciokrotne powtórzenie pozycji$/, 'Pięciokrotne powtórzenie pozycji', 'Fivefold repetition'],
  [/^Reguła 50 posunięć$/, 'Reguła 50 posunięć', '50-move rule'],
  [/^Trzykrotne powtórzenie pozycji$/, 'Trzykrotne powtórzenie pozycji', 'Threefold repetition'],
  [/^Łatwy$/, 'Łatwy', 'Easy'],
  [/^Średnio łatwy$/, 'Średnio łatwy', 'Fairly easy'],
  [/^Średni$/, 'Średni', 'Medium'],
  [/^Mocny$/, 'Mocny', 'Strong'],
  [/^Bardzo mocny$/, 'Bardzo mocny', 'Very strong'],
];

const generatedTitles = [
  [/^Position (\d+)$/, 'Pozycja $1', 'Position $1'],
  [/^Position – page (\d+), diagram (\d+)$/, 'Pozycja · s. $1, diagram $2', 'Position · p. $1, diagram $2'],
  [/^Game – page (\d+)$/, 'Partia · s. $1', 'Game · p. $1'],
];

let language = (() => {
  try {
    const stored = localStorage.getItem(LANGUAGE_KEY);
    return languages.includes(stored) ? stored : 'pl';
  } catch {
    return 'pl';
  }
})();

function t(text, values = {}) {
  const template = language === 'en' ? english[text] ?? text : text;
  return template.replace(/\{(\w+)\}/g, (match, key) => Object.hasOwn(values, key) ? values[key] : match);
}

function translateWith(table, text) {
  if (typeof text !== 'string') return text;
  for (const [pattern, pl, en] of table) {
    const match = text.match(pattern);
    if (match) {
      return (language === 'en' ? en : pl).replace(/\$(\d)/g, (_, index) => translateWith(table, match[index]));
    }
  }
  return text;
}

function serverText(message) {
  return translateWith(serverMessages, message);
}

function generatedTitle(title) {
  return translateWith(generatedTitles, title);
}

function numberLocale() {
  return language === 'en' ? 'en-GB' : 'pl-PL';
}

const staticTexts = [];

function collectStaticTexts() {
  const walker = document.createTreeWalker(document.documentElement, NodeFilter.SHOW_TEXT);
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    const key = node.nodeValue.trim();
    if (Object.hasOwn(english, key)) staticTexts.push({ node, key, template: node.nodeValue });
  }
  for (const element of document.querySelectorAll('[aria-label], [title]')) {
    for (const name of ['aria-label', 'title']) {
      const key = element.getAttribute(name);
      if (key && Object.hasOwn(english, key)) staticTexts.push({ element, name, key });
    }
  }
}

function translateStaticTexts() {
  for (const item of staticTexts) {
    if (item.node) item.node.nodeValue = item.template.replace(item.key, t(item.key));
    else item.element.setAttribute(item.name, t(item.key));
  }
  document.documentElement.lang = language;
  const trainingPanel = document.getElementById('trainingPanel');
  if (trainingPanel) trainingPanel.lang = language;
  const menu = document.getElementById('languageMenu');
  menu.querySelector('summary .flag').className = `flag flag-${language}`;
  menu.querySelector('summary .language-code').textContent = language.toUpperCase();
  for (const option of menu.querySelectorAll('[data-language]')) {
    option.setAttribute('aria-pressed', String(option.dataset.language === language));
  }
}

function setLanguage(next) {
  const menu = document.getElementById('languageMenu');
  menu.open = false;
  if (!languages.includes(next) || next === language) return;
  language = next;
  try { localStorage.setItem(LANGUAGE_KEY, language); } catch {}
  translateStaticTexts();
  for (const board of document.querySelectorAll('[data-layout]')) delete board.dataset.layout;
  document.dispatchEvent(new Event('readerlanguage'));
  menu.querySelector('summary').focus({ preventScroll: true });
}

collectStaticTexts();
translateStaticTexts();
document.getElementById('languageMenu').addEventListener('click', (event) => {
  const option = event.target.closest('[data-language]');
  if (option) setLanguage(option.dataset.language);
});
window.setLanguage = setLanguage;
