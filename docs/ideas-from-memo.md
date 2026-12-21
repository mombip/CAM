# CAM: pomysły na usprawnienia z memo

Notatka z 2026-12-21 (kolejne pomysły dopisywane w sekcji 5), po przeniesieniu UI z CAM do memo (`memo ui`, memo 0.4.0). Opisuje cztery rzeczy z CAM, których memo celowo nie wzięło, sposób, w jaki memo prowadzi tagi i linki, i co z tego warto przenieść do CAM.

Liczby pochodzą z jednego prawdziwego vaultu memo (324 notatki). Nazwy tagów są przykładami schematu, nie słownikiem do skopiowania.

---

## 1. Celowo pominięte w memo: co jest w CAM, dlaczego nie, co poprawić

### 1.1 Tryb w tle UI (`--daemon`, `status`, `stop`)

**W CAM** (`cam_ui.py`):
- `--daemon` uruchamia serwer jako osobny proces. Na Windows nie miga przy tym okno konsoli (`CREATE_NO_WINDOW`), a na Linux/macOS proces dostaje własną sesję (`start_new_session`).
- Stan zapisuje w `state_dir/ui_service.json` (pid, port, url, vault).
- Kolejne uruchomienie sprawdza `/api/health`. Jeśli odpowiada serwis `cam-ui` na tym samym vaultcie, otwiera tylko przeglądarkę.

**W memo:** `memo ui` działa na pierwszym planie, a gdy port jest zajęty, bierze następny wolny (do 20 kolejnych). W tle wystarczy `memo ui &`.

**Dlaczego pominięte:** około 150 linii kodu (plik stanu, sprawdzanie stanu serwisu, osobne odłączanie procesu dla Windows i POSIX) dla wygody, którą daje już powłoka.

**Do poprawy w CAM:**
- Porównanie `service == "cam-ui"` jest dobre. U mnie port 8788 zajmuje inny serwis i też odpowiada na `/api/health`, więc bez tego porównania CAM wziąłby go za swój.
- `stop` wysyła SIGTERM do pid z pliku stanu bez sprawdzenia, czy to wciąż CAM. Pid mógł zostać użyty ponownie przez inny proces. Przed `kill` warto sprawdzić `/api/health` i porównać pid.
- `/api/note` przetwarza cały vault przy każdym kliknięciu (`_parse_note_edges`). W memo trwa to ok. 0,05 s na 320 notatek, ale przy tysiącach notatek warto trzymać pamięć podręczną z kluczem `(mtime_ns, size)` dla każdego pliku. memo robi tak w serwerze MCP.
- D3 ładuje się z CDN (jsdelivr), więc bez internetu UI nie działa. Opcja: dołączyć `d3.min.js` (ok. 280 KB) jako plik statyczny albo dać przełącznik.

### 1.2 Automatyczny commit przy każdym zapisie (`CAM_GIT_AUTOCOMMIT`, `CAM_GIT_AUTOPUSH`)

**W CAM:** każde `cam_save` i `cam_handoff` robi lokalny commit. Opcjonalnie wypycha go w tle, i jest `cam_git.py sync` (commit, pull --rebase, push).

**W memo:** `save` nigdy nie commituje. Commitują tylko `memo cleanup` i `memo organize`, każde jako jeden commit z punktem kontrolnym:
- cleanup ma `--accept` i `--reject`;
- organize cofa się przez `git revert HEAD`.

Zmiany z `save` commituje użytkownik albo następny cleanup.

**Dlaczego pominięte:**
- Kilku agentów zapisuje równolegle i walczy wtedy o `.git/index.lock`. Commit nieudany przez blokadę jest gubiony po cichu albo spowalnia zapis.
- Historia zapełnia się setkami jednolinijkowych commitów, co utrudnia przeglądanie zmian po sprzątaniu vaultu.
- `git add -A` przy zapisie wciąga ręczne edycje z Obsidiana do commita agenta.

**Do poprawy w CAM:**
- Commitować tylko zapisany plik: `git commit -- <plik>` zamiast dodawania wszystkiego.
- Brać blokadę vaultu wokół operacji git (memo ma `vault.lock()`: `fcntl.flock` na samym folderze vaultu, bez dodatkowego pliku).
- Łączyć commity: jeden na sesję (w hooku `Stop`) albo co N minut, zamiast jednego na zapis.
- Zostawić autopush domyślnie wyłączony, tak jak jest.

### 1.3 Wyszukiwanie semantyczne QMD (`@tobilu/qmd` na `localhost:8181`)

**W CAM:** `cam_search` i `cam_recall.py` pytają QMD przez HTTP MCP. Trafienia wektorowe są doklejane do BM25F z premią `3 / (rank + 2)`, a `cam_save` w tle wywołuje `qmd update`.

**W memo:** tylko BM25F, ale strojone na prawdziwych pytaniach:
- wagi pól: name i aliases 3, description 2, keywords 0,5, tags 0,5, body 1;
- dodatkowa premia za trafienie w nazwie notatki;
- sekcje `## Details`, `## Links` i `## History` nie są punktowane;
- pole `aliases` na synonimy i słowa w innym języku;
- miękki próg dla pytań wielowyrazowych i rezygnacja z wyniku przy słabym trafieniu („no match”);
- opcjonalne `--model`: model dokłada słowa wyszukiwania i wybiera kolejność z puli kandydatów.

Wynik na 34 pytaniach: właściwa notatka na 1. miejscu w 31/34 (było 20/34).

**Dlaczego pominięte:** QMD wymaga Node, globalnej paczki npm, demona i indeksu wektorowego. Każde wyszukiwanie przy wyłączonym QMD czeka na timeout połączenia.

**Do poprawy w CAM:**
- Krótki timeout (ok. 150 ms) i zapamiętanie na minutę, że QMD nie działa (plik w `state_dir`), żeby nie płacić za timeout przy każdym zapytaniu.
- Pole `aliases` jako tani zamiennik wyszukiwania semantycznego dla synonimów i drugiego języka.
- Własny zestaw pytań kontrolnych (pytanie i oczekiwana notatka), żeby mierzyć hit@1 i hit@3 przed i po każdej zmianie wag. Bez tego nie wiadomo, czy fuzja z QMD w ogóle pomaga.
- Rozważyć rezygnację z wyniku: przy pytaniu spoza vaultu lepiej zwrócić „no match” niż 6 słabych trafień, które agent przeczyta.

### 1.4 Hook `Stop` przypominający o zapisie po edycji kodu

**W CAM:**
- `PostToolUse` na narzędziach zapisu (`Edit`, `Write`, `MultiEdit`, `NotebookEdit`; w agy `write_file` i `edit_file`) zostawia znacznik „brudny” dla sesji.
- `Stop` zużywa znacznik i raz prosi agenta o `cam_save` / `cam_handoff`, chyba że w tej turze już był zapis albo działa `stop_hook_active`.

**W memo:** tylko reguła w `SessionStart` („po każdej pracy zapisz 0-3 notatki”) i krótsza w `SubagentStart`.

**Dlaczego pominięte:**
- Każde przypomnienie to dodatkowa tura modelu, czyli tokeny i czas.
- `Stop` odpala się po każdej turze, nie po zadaniu, więc przy długim zadaniu przypomnienie przychodzi w połowie pracy, a notatka zapisana w połowie bywa nieaktualna przed końcem.

**Do poprawy w CAM:**
- Przypominać dopiero przy progu: N zmienionych plików albo M minut od pierwszej edycji, a nie przy każdej edycji.
- W treści przypomnienia podać, co zapisać i w jakiej formie (jedna linia: fakt, decyzja, pułapka z przyczyną), żeby agent nie pisał raportu.
- Zmierzyć, ile zapisów wynika z przypomnienia, a ile agent robi sam. Jeśli różnica jest mała, przypomnienie kosztuje więcej, niż daje.

---

## 2. Uwagi do UI CAM wyniesione z przenoszenia

- **Tag Flow:** kolumna notatek jest wyższa niż panel. memo pokazuje najwyżej 60 najbardziej połączonych notatek z przefiltrowanego zestawu, a otwarta notatka jest zawsze wśród nich. W CAM przyda się to samo albo przewijanie kolumny.
- **Matrix:** jeden szeroki tag (u mnie `claude-import` na 258 z 324 notatek) barwi prawie całą siatkę. Pomoże pomijanie tagów obecnych na więcej niż ok. 30% notatek albo ważenie przez idf.
- **Edge Bundle:** podpisy zachodzą na siebie przy setkach notatek. W memo rozmiar czcionki maleje z liczbą notatek.
- **Nazwy projektów** w lewej kolumnie Tag Flow bywają ucięte.
- **Wybór tagów:** przy ok. 300 tagach lista działa (22 widoczne, 40 przy wpisywaniu). Pomogłoby grupowanie podpowiedzi po rodzinie tagu (`tool-…`, `pitfall-…`).
- **Kolory krawędzi:** w CAM są trzy rodzaje (frontmatter, wikilink, both), a memo ma ich osiem (sekcja 4). Gdyby CAM dostał typowane linki, UI z memo pokazuje, jak je pokolorować: każdy rodzaj ma własny kolor, styl linii i grot.

---

## 3. Jak memo prowadzi tagi

### 3.1 Zasady

- **Gdzie:** `tags:` w front matter, małymi literami, w kebab-case.
- **Przy zapisie:** `memo save` daje 1-5 tagów; wybiera je model ze `save_prompt.md`, a bez modelu reguły.
- **Typ notatki to nie tag:** typ jest folderem (`instructions/`, `project/`, `reference/`, `fix/`, `howto/`, `fact/`, `archive/`). Zmiana nazwy notatki nie zmienia jej typu (w CAM typ jest prefiksem id: `arch-`, `dec-`, `con-`, `bug-`, `dom-`).
- **Słownik tagów:** `memo organize --tags vocab.json`, gdzie słownik to `{"tag": "co oznacza"}`. Wpis `"tool-*"` oznacza rodzinę `tool-<nazwa>`. Model przypisuje każdej notatce tagi tylko ze słownika i nie usuwa istniejących.
- **Pełne `memo organize`:**
  - model buduje mapę tematów i modułów;
  - tworzy słownik 40-80 tagów obszarów i rodzajów;
  - potem, moduł po module, każda notatka dostaje 2-5 tagów ze słownika i typowane linki;
  - całość to jeden commit.
- **Kolejne przejścia tagowania:** robione na żądanie („otaguj pamięć związaną z X”), każde z małym słownikiem jednego obszaru. Tak powstały rodziny `tool-*`, `pitfall-*`, `method-*`, `module-*`, `service-*`, `skill-*` i kilka rodzin dziedzinowych.
- **Użycie w wyszukiwaniu:**
  - `memo recall --tag T` (można powtórzyć; działa jako AND) to filtr dokładny;
  - w punktacji BM25F tagi ważą 0,5, czyli mało, bo są szerokie;
  - notatki z tagiem `skill-registry` są poza wynikami, chyba że pytanie dotyczy skilli.
- **Porządki:** `memo cleanup` może zmieniać tagi (`tags` jest w `SET_KEYS`): scalić je, zmienić nazwę albo dodać.

### 3.2 Schemat nazw: rodzina-nazwa

Tag jest albo pojedynczym słowem obszaru lub rodzaju (`pitfall`, `decision`, `convention`), albo `rodzina-nazwa`, gdzie rodzina mówi, czym jest rzecz. Docelowy zestaw to 13 rodzin: część już jest w vaultcie, część to propozycja.

| Rodzina | Co oznacza | Przykłady | W vaultcie (tagi / użycia) |
| :--- | :--- | :--- | :--- |
| `tool-` | narzędzie, CLI, biblioteka | tool-git, tool-uv, tool-kubectl, tool-playwright, tool-pytest | 84 / 410 |
| `service-` | usługa zewnętrzna | service-s3, service-jira, service-gitlab, service-kubernetes | 9 / 145 |
| `module-` | własny moduł lub repo | module-auth, module-billing, module-utils | 6 / 171 |
| `app-` | własna aplikacja | app-dashboard, app-admin-cli | 4 / 28 |
| `coding-` | technika i styl kodu | coding-error-handling, coding-typing, coding-logging, coding-tests | nowa |
| `skill-` | skill agenta | skill-registry, skill-deploy, skill-code-review | 19 / 58 |
| `pitfall-` | rodzaj pułapki | pitfall-tool, pitfall-environment, pitfall-deployment, pitfall-data, pitfall-performance, pitfall-agent, pitfall-method | 7 / 214 (i samo `pitfall`: 156) |
| `method-` | metoda lub algorytm | method-bm25, method-svd, method-kalman | 9 / 93 |
| `idea-` | pomysł jeszcze niewdrożony, propozycja | idea-tag-pruning, idea-hub-notes | nowa |
| `practise-` | dobra praktyka, sposób pracy | practise-tdd, practise-code-review, practise-small-commits | nowa (dziś ogólne `way-of-working`: 139) |
| `constraint-` | ograniczenie, którego trzeba pilnować | constraint-offline, constraint-gpu-memory, constraint-read-only | nowa |
| `rule-` | stała reguła lub życzenie użytkownika | rule-no-coauthor-trailer, rule-commit-style, rule-reply-language | nowa (dziś ogólne `user-preference`: 72) |
| `git-` | praca z gitem: commity, gałęzie, historia | git-commits, git-branching, git-history-rewrite | 1 / 21 (`git-commits`) |

Granica między `tool-git` a `git-*`: `tool-git` to fakty o samym narzędziu (wersja, flaga, błąd), a `git-*` to sposób pracy z repozytorium.

Rodziny dziedzinowe zależą od vaultu i zostają obok tych 13; w przykładowym vaultcie np. `imaging-` (12 / 176), `experiment-` (4 / 120), `model-` (7 / 58), `s3-` (7 / 38).

Pojedyncze słowa obszaru lub rodzaju (najczęstsze): pitfall (156), feedback (102), implementation (78), tools (60), procedure (48), permission (42), skills (41), experiments (35), status (30), reporting (29), testing (27), convention (27), decision (22), measurement (16), setting (12), i18n (12).

Szerokie znaczniki przekrojowe: way-of-working (139), project-location (102), our-modules (83), user-preference (72), data-pipelines (52), image-processing (48), release-chain (25), ci-cd (22), git-commits (21).

Liczby: 324 notatki, 303 tagi, średnio 13,2 tagu na notatkę, 2 notatki bez tagów.

### 3.3 Czego nauczył mnie ten vault (dla CAM)

- **Tag pochodzenia psuje wyszukiwanie i UI.** `claude-import` jest na 258 z 324 notatek i niczego nie rozróżnia. Pochodzenie powinno siedzieć w osobnym kluczu (`source: claude-import`), nie w tagach.
- **Tagi bez rodziny dublują tagi z rodziną.** `s3` i `service-s3`, `<aplikacja>` / `tool-<aplikacja>` / `app-<aplikacja>`, `<biblioteka>` i `tool-<biblioteka>`, `pitfall` i `pitfall-*`. Rodziny warto ustalić od początku, a walidator powinien zgłaszać pojedynczy tag, gdy istnieje `rodzina-ten-sam`.
- **Tagi użyte raz to szum** (87 z 303 tagów). Np. klucz zadania (`abc-123`) pasuje do `keywords`, nie do tagów. Walidator mógłby zgłaszać tagi użyte raz, starsze niż 30 dni.
- **Zbyt szerokie tagi** (way-of-working 139, project-location 102) przydają się tylko jako filtr. W punktacji wyszukiwania powinny ważyć mało, a ważenie idf robi to samo.
- **Typ jako folder, nie jako prefiks id.** Nazwa notatki może się zmienić, typ nie, i odwrotnie. `archive/` trzyma zastąpione notatki poza zwykłym wyszukiwaniem (`--old` je dołącza).
- **Słownik zamiast wolnych tagów przy masowym tagowaniu.** Model z listą `{"tag": "co oznacza"}` taguje spójnie, a bez listy wymyśla synonimy.

---

## 4. Jak memo prowadzi linki

### 4.1 Rodzaje

- **Rodzic** (`parent: "[[main-note]]"` w front matter) i lista `## Details` w notatce głównej. Długi temat to krótka notatka główna plus notatki szczegółowe. 301 krawędzi.
- **Typowane linki** w sekcji `## Links`, jeden na linię: `- <rodzaj>: [[nazwa]] — dlaczego`. Rodzaje:
  - `supersedes` / `superseded-by`: nowa wersja faktu, a stara notatka dostaje `status: superseded`;
  - `solves`: poprawka rozwiązuje problem;
  - `causes`: jedno powoduje drugie;
  - `depends-on`: temat lub moduł zależy od innego;
  - `related`: inne powiązanie.
- **`[[nazwa]]` w tekście głównym:** UI pokazuje je jako osobny rodzaj krawędzi, ale wyszukiwanie po nich nie przechodzi.

Na 843 krawędzie w moim vaultcie przypada: related 342, parent 301, wikilink 131, depends-on 59, supersedes 5, superseded-by 4, solves 1.

### 4.2 Kto i jak je tworzy

- **`memo save`:**
  - model dostaje do 5 kandydatów (notatki najbliższe nowemu faktowi, każda z wycinkiem do 500 znaków);
  - może linkować tylko do nich, a link, który nie pasuje, jest odrzucany z komunikatem `dropped link: ...`;
  - linki idą do `links` w odpowiedzi modelu, nigdy do treści.
- **`supersedes`** zapisuje tylko link. Starej notatki nie archiwizuje automatycznie; robi to cleanup.
- **`memo organize`:** zależności `depends-on` między tematami i modułami z mapy oraz typowane linki notatek, moduł po module.
- **`memo scan`** (bez modelu) sprawdza:
  - zepsute linki;
  - sieroty (notatki bez żadnych linków);
  - hierarchię: notatka za długa (ponad 100 linii lub 8 KB, do podziału), notatka-węzeł z wieloma linkami, notatka podająca rodzica, choć nie ma jej w `## Details` tego rodzica, kilka notatek na jeden temat bez notatki głównej;
  - duplikaty (nazwy oraz treść, z progiem 0,38 dla rodzeństwa i 0,45 dla tego samego typu);
  - brakujące linki: pary z ważoną idf wspólnotą słów, `MIN_SCORE` 5. W cleanup to sprawdzenie jest domyślnie wyłączone (`--include-links` je włącza), bo dawało za dużo słabych `related`.
- **`memo cleanup`** dodaje i poprawia linki, a gdy notatka jest zastąpiona, przenosi ją do `archive/`.

### 4.3 Jak linki działają w wyszukiwaniu i odczycie

- `memo recall` po wybraniu trafień robi jeden krok po linkach: `solves`, `causes`, `depends-on`, `related` w obie strony, z etykietą powodu („solved by”, „needed by”, „related to”). Rodzic i `related` są dokładane tylko wtedy, gdy trafienia są najwyżej dwa, żeby nie zasypać wyniku. Razem najwyżej 6 linii.
- `## Details`, `## Links` i `## History` nie są punktowane: są tam nazwy innych notatek i stare wersje tekstu, a nie treść tej notatki.
- `memo_read` (MCP) idzie za `superseded-by`, więc agent czyta aktualną wersję faktu.

### 4.4 Wnioski dla CAM

- **Typowane linki zamiast płaskiej listy `links:`.** Wystarczą klucze front matter na rodzaj (`parent`, `supersedes`, `solves`, `causes`, `depends-on`, `related`) z listami `[[nazwa]]`. Obsidian pokaże je we właściwościach notatki. Linia `- rodzaj: [[x]] — dlaczego` w sekcji `## Links` ma tę zaletę, że trzyma też uzasadnienie.
- **Uzasadnienie przy każdym linku.** Bez niego sprzątanie nie odróżni linku ważnego od przypadkowego.
- **Linki tylko do kandydatów pokazanych modelowi.** Wymyślone nazwy w `[[...]]` są głównym źródłem zepsutych linków.
- **Uważać na `related`.** U mnie to 342 z 843 krawędzi, a `solves` i `causes` prawie nie występują. Prompt zapisu powinien najpierw zapytać o `solves` / `causes` / `depends-on`, a `related` dawać tylko, gdy żaden nie pasuje. Automatyczne „brakujące linki” lepiej zostawić wyłączone.
- **Hierarchia rodzic + `Details`** daje krótkie notatki główne (limit 100 linii w memo, 80 w CAM) bez gubienia szczegółów, a UI może grupować po temacie.
- **Wyszukiwanie z jednym krokiem po linkach** z limitem, żeby sąsiedzi nie wypychali lepszych trafień.

---

## 5. Kolejne pomysły (dopisywane, gdy coś trafia do memo)

- **Mniej tagów na notatkę (w analizie, 2026-12-21).** Dziś tagi są tylko dokładane: mediana ok. 11 tagów na notatkę, maksimum 47. Tylko 29% użyć tagu ma jego słowo w nazwie, opisie albo słowach kluczowych notatki, a 53% tagów notatek z rodzicem powtarza tagi rodzica. Dwa pomysły do sprawdzenia, dla memo i dla CAM:
  1. przycinanie do kilku naprawdę istotnych tagów (idf, obecność w nazwie i opisie, dziedziczenie po rodzicu, rodzina ważniejsza od pojedynczego słowa);
  2. wydzielenie treści powtarzającej się w wielu notatkach z tym samym tagiem do jednej notatki-węzła z tym tagiem; w notatkach źródłowych zostaje link do węzła zamiast tagu.
