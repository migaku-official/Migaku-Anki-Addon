# Architecture

This document describes the major runtime boundaries in the Migaku Anki add-on and how note-type card assets move from this repository into Anki. It focuses on the parts contributors need to understand before changing card presentation or behavior.

## Repository map

| Path | Responsibility |
| --- | --- |
| `src/__init__.py` | Add-on initialization and Anki hook registration |
| `src/migaku_connection/` | HTTP and WebSocket integration with other Migaku clients |
| `src/note_type_mgr.py` | Creates, updates, and identifies Migaku note types |
| `src/note_fields.py` | Finds Migaku note types, including users' copies, and names the fields that were added to them later |
| `src/note_fields_dialog.py` | Decides which fields the user can add to note types they already have, and asks before adding them, once this computer is in step with AnkiWeb. Source, Frequency and Frequency Rank wait for a browser extension that fills them |
| `src/schema_change.py` | Makes a change that needs a full sync: syncs, changes a copy of the collection, uploads it and puts it in the collection's place, so no review on AnkiWeb is lost |
| `src/message_box.py` | Migaku's own question and message windows |
| `src/card-styles/` | Shared card CSS and compatibility inputs |
| `src/languages/` | Language definitions and language-specific card assets |
| `src/editor/` | Anki editor integration |
| `src/menu/` | Add-on menu actions and supporting UI |
| `src/lib/` | Dependencies bundled with the add-on |
| `dev/card-preview/` | Development-only card rendering and live-preview tooling |
| `tools/card-styles.js` | Compiles shared CSS plus language fonts into shipped stylesheets |
| `tests/` | Node-based regression tests for parsers and card tooling |

Production code is loaded directly from `src/` by Anki. The `dev/` and `tests/` directories are development infrastructure and are not part of card execution inside Anki.

## Runtime overview

Anki loads the add-on through `src/__init__.py`. Initialization registers hooks and connects the add-on's feature modules to Anki. The connection layer exposes handlers used by Migaku clients, while feature modules operate on Anki notes, cards, editors, and reviewer state.

The main integration entry point for external Migaku clients is `MigakuConnection` in `src/migaku_connection/__init__.py`. Its handlers include the `/anki-connect` WebSocket endpoint used by the Migaku Extension.

The server listens on the first free port of 44432, 34432 and 24432 (`PORTS` in `src/util.py`), and Migaku's clients have to look on the same ones. It listens on `127.0.0.1` only and answers only this computer and Migaku's own clients, because every route reads or writes the user's collection. `src/migaku_connection/request_guard.py` holds the rule: the `Host` header has to name this computer, and a browser request has to come from the Migaku extension, Migaku's web app or a page served from this computer. Every HTTP handler and the WebSocket apply it before their own code runs. A development build of the extension is added through `extra_browser_extension_ids` in the add-on config.

The server runs on its own thread. `/anki-decks`, `/anki-reviewed-cards` and `/anki-review-days` read the collection on Anki's main thread through `src/migaku_connection/main_thread.py`, so their reads never run alongside the main thread's own collection work. Their queries live in `src/review_data.py` and, for the days studied, `src/review_days.py`, which take the collection as a parameter and are tested against real collections from Anki's Python package in `tests/anki/`. The contract clients build against is in `docs/WORD_STATUS_ROUTES.md`. `/anki-add-note` writes a note Migaku rendered on the main thread in the same way, from `src/add_note.py`, and its contract is in `docs/ADD_NOTE_ROUTE.md`. `src/field_rules.py` holds the user's Field Settings rules, which that route applies to cards made with the browser extension. `/create` applies them too, and `/receive` does not. `src/card_notes.py` holds the rule for which note a card already has and which decks a note is in, and `/anki-card-notes` answers both for many cards at once.

`/anki-find-notes`, `/anki-fill-note` and `/anki-open-notes` find the notes a word already has, fill one of them and show them in Anki's Browse window. `src/existing_notes.py` finds and fills them, through the same fill code as `/anki-add-note`, and `src/migaku_connection/existing_notes_handlers.py` opens the window. Their contract is in `docs/EXISTING_NOTE_ROUTES.md`.

`/anki-note-types` installs a language's Migaku note type on request for a client's first card, from `src/anki_note_types.py`, and its contract is in `docs/NOTE_TYPE_ROUTE.md`.

Over the WebSocket, the extension reports whether its card creator uses Migaku's own Anki settings with a `Migaku-Card-Creator-Mode` message, `{"msg": "Migaku-Card-Creator-Mode", "data": {"usesMigakuSettings": true}}`, when it connects and whenever the mode changes. The add-on keeps the last report of the browser it uses in its config as `last_card_creator_mode`, and an extension that sends none within 10 seconds of connecting counts as an older one. `src/migaku_connection/card_creator_mode.py` holds the rule, and the Migaku menu and the page with the steps to a first card read it.

Several browsers can be connected at once, and `src/migaku_connection/browsers.py` decides which one the add-on's requests go to: the one the user chose, or the one that connected last while none was chosen or the chosen one is closed. A request belongs to the browser it was sent to and fails when that one closes. The Browser Extension page (`src/browser_choice.py`), in the setup guide and in Settings/Help, shows the connected browsers and lets the user choose. An extension sends its browser's name with `{"msg": "Migaku-Browser", "data": {"name": "Brave"}}` when it connects. Without that message only Edge and Opera are known, from their User-Agent, and the others have no name. The choice is kept in the config as `browser`, by name.

Ephemeral media and conversion files are stored in a process-scoped directory under the operating system's temporary location, not inside the installed add-on directory. This keeps active audio files from preventing Anki from replacing the add-on during an update. Each media conversion uses an isolated operation workspace so concurrent submissions cannot overwrite or delete one another's files. The temporary-storage boundary recreates its process directory if the operating system removes it while Anki is still running.

## Note-type asset pipeline

Every supported language owns a card asset directory:

```text
src/languages/<language>/card/
├── front.html
├── back.html
├── fonts.css
├── styles.css (generated)
├── support.html
└── support.css
```

Font defaults originate in the adjacent `migaku-front-end` component library. `tools/import-card-fonts.js` reads its canonical `_variables.scss` mapping, converts the matching hosted `@font-face` declarations to offline `cardFont` declarations, validates each WOFF2 file, namespaces it for Anki's collection-global media store, and writes it to `src/card-fonts/`. That folder holds every font file once, and a language's cards use the ones its `fonts.css` names, so languages with the same font share its files.

The production flow is:

```text
migaku-front-end language fonts
          |
          v
tools/import-card-fonts.js
          |
          +--> language fonts.css + src/card-fonts/*.woff2
          |
src/card-styles/global.css
          |
          v
tools/card-styles.js
          |
          v
generated language styles.css + language card source files
          |
          v
src/note_type_mgr.py
          |
          +--> front.html   -> Anki template qfmt
          +--> back.html    -> Anki template afmt
          +--> styles.css   -> Anki note-type CSS
          +--> support.*    -> language support injected into the template/CSS
          +--> card-fonts/* -> Anki collection media
          |
          v
Anki reviewer and previewer
```

`nt_update()` is the main synchronization boundary. For reserved base note types such as `Migaku Japanese`, it ensures required fields exist, resets the standard front/back templates from the repository, replaces the main stylesheet, appends language support, and copies the language's card fonts into the collection's media.

Custom note types are cloned from a base note type. Their user-controlled template content is preserved where possible, while language support can still be reapplied. This distinction matters: changing repository card assets immediately changes newly installed or updated base note types, but does not imply that every customized note type will become visually identical.

`note-types/migaku-note-types.json` holds every base note type as `nt_update()` installs it: its id, the fields in order, the `Standard` template, the CSS, and the card media with each file's path and SHA-256. Other Migaku apps that write Anki notes, such as Memory's .apkg export, copy it, and the card media it lists, at a pinned commit of this repository, because a note type that differs from the installed one makes Anki ask for a full sync. Each language has a fixed note type id, `note_type_id` in `src/languages/__init__.py`, which `install()` uses whenever no other note type has it, so notes from the add-on and from an export share one note type. `tools/export_note_types.py` writes it by running the install on an empty collection, and `tests/anki/note_type_export_test.py` fails in CI when a change to the card files or the install leaves it out of date, so every change to them commits the file again.

## Card behavior contract

Card functionality is distributed across several asset types:

| Asset | Intended responsibility | Cosmetic-only policy |
| --- | --- | --- |
| `front.html` | Front-side field selection, conditionals, structure, and classes | Protected; do not change |
| `back.html` | Back-side field selection, conditionals, structure, and classes | Protected; do not change |
| `support.html` | Language-specific browser-side behavior | Protected; do not change |
| `src/card-styles/global.css` | Shared layout and visual presentation | Primary cosmetic surface |
| `fonts.css` | Language-specific font declarations | Edit only for font configuration |
| `styles.css` | Generated production note-type CSS | Do not edit directly |
| `support.css` | Presentation required by language support features | Editable with extra care |
| `src/card-fonts/` | The font files the languages' `fonts.css` name | Filenames and references are contractual |

The contract tests hash every shipped `front.html`, `back.html`, and `support.html`. A cosmetic change should never require updating those hashes.

The modern card uplift establishes an explicitly reviewed functional baseline in
addition to its visual changes:

- Front templates use field-presence sections around the selected Sentence or
  Target Word. An empty selected text field therefore produces no empty editable
  container.
- Back templates reveal Translation through a one-time local disclosure without
  changing note data.
- Back templates expose the four existing card types through independent
  text/audio and sentence/vocabulary switches. Each switch change continues to
  persist through the existing `update_card_type` command.
- Managed base note types use collision-resistant WOFF2 media names generated by
  the font importer instead of the legacy `_NotoSerif*.ttf` names.
- Japanese cards count numbers, percent signs and letters of any script as part
  of the word a reading stands over. Punctuation and line breaks end a word.
- Japanese cards leave out only the spaces that separate two Japanese words, or
  a mark such as `?` from the Japanese words around it, as older syntax does.
  `remove_syntax` in `src/languages/ja/__init__.py` has the same rule for the text
  of a field, and `tests/fixtures/japanese-syntax.json` tests both.
- The box of a word opens above or below it, or beside it when neither fits.
  Above or below, it moves sideways to stay inside the card, 8 px from its edges
  where that fits, with its arrow at the word. When a word continues on the next
  line, its box is at the first line. A closed box takes no part in the layout,
  because an invisible one can still make the page scroll. Opening a box never
  moves the text.
- The part of speech in the box of a word stays on one line, also when the word is
  shorter. Pronunciations wrap between them or before a stress mark.

These behaviors and media references are intentional contract state, not
accidental cosmetic drift. The approved hashes in
`dev/card-preview/template-contract.json` lock this reviewed baseline for future
changes.

An explicitly authorized behavior change may update a protected template and its
approved hash. The current back template owns two local disclosure interactions:
translation is revealed once without changing note data, and the card-type form
is revealed beneath a persistent Change card type/Dismiss button before its
existing `pycmd` update command can run. Its independent content and audio
switches map to the four existing sentence, vocabulary, audio-sentence, and
audio-vocabulary states. Both interactions remain production template behavior;
the development lab only supplies its no-op `pycmd` bridge so the same controls
can be exercised safely.

Anki can evaluate successive back templates in one reviewer WebView context, so
the back-card script must be re-entrant: per-card bindings are scoped to each
evaluation instead of becoming global lexical declarations. The card-document
regression test executes successive card scripts in one persistent VM context.

`support.css` is CSS, but some of its selectors may control the presentation of interactive language support such as readings or popups. Treat it as behavior-adjacent: visual changes are allowed, but visibility, hit targets, and state selectors must remain functional.

Card media installation is additive. `nt_update()` copies the fonts
the current language's `fonts.css` names but does not delete collection media, because customized
note types may retain CSS references to legacy filenames. Upgraded collections
can therefore keep serving legacy custom note types while managed base note
types move to the namespaced WOFF2 assets. New migrations must preserve that
compatibility rule unless they include an explicit custom-note-type migration.

## Card Front-end Lab

The Card Front-end Lab is an isolated development surface under
`dev/card-preview/`. It reads production templates and generated production
stylesheets directly; there is no copied preview template.

```text
global.css ---- language fonts.css ---- legacy-variants.json
     \                 |                 /
      +---------- card-styles.js -------+
                         |
                         v
          src/languages/*/card/styles.css
                         |
                         v
card-document.js ---- fixtures.js ---- dev/card-preview/media/
          |                |
          +------> template-engine.js
                           |
                           v
                    preview HTML document
                           |
                           v
                      server.js iframe
```

The components have narrow responsibilities:

| Component | Responsibility |
| --- | --- |
| `template-engine.js` | Resolves Anki-style field substitutions and section conditionals needed by the fixtures |
| `fixtures.js` | Supplies language-specific syntax profiles, fixed regression media references, content fixtures, and an independent text/audio-front state |
| `card-document.js` | Reads real card assets, applies lab field-presence overrides, and produces a standalone preview document |
| `server.js` | Compiles stale styles, then serves the lab UI, preview route, production media, lab-only fixture media, and live-reload events |
| `template-contract.js` | Verifies protected template files against approved hashes |
| `template-contract.json` | Stores the language list and approved template hashes |
| `tools/card-styles.js` | Produces deterministic per-language `styles.css` files from shared and language inputs |

The preview renderer is intentionally not a complete Anki emulator. It provides the DOM and visual states needed for CSS work, but final validation must still happen in Anki because the reviewer, scheduler, WebView, audio replacement, and platform integrations belong to Anki.
When the selected front field is empty, `card-document.js` adds a preview-only
diagnostic at the normal front-field position. Its subtitle names the selected
card type and the missing Sentence, Target Word, Sentence Audio, or Word Audio
field. It does not alter the production card template.

## Development dependency direction

Development tooling may depend on production card files:

```text
tools/card-styles -> src/card-styles
tools/card-styles -> src/languages/*/card
dev/card-preview -> tools/card-styles
dev/card-preview -> src/languages/*/card
tests            -> dev/card-preview
tests            -> tools/card-styles
tests            -> src/languages/*/card
```

Production code must not depend on `dev/` or `tests/`. This keeps the preview lab removable and prevents Node-only infrastructure from leaking into the Anki runtime.

## Regression layers

The card workflow is protected at six seams:

1. Style compilation: every card language has font input, deterministic output, and current generated CSS.
2. Template engine behavior: field substitution and nested conditionals.
3. Template contract: all shipped functional HTML files match approved hashes.
4. Document rendering: real front/back files, CSS, support assets, and fixtures compose successfully.
5. HTTP workflow: the lab shell, preview route, and live style rebuild expose valid development states and errors.
6. Browser layout: when Chrome or Chromium is available, the rendered lab checks hover stability, mobile control visibility, native Japanese reading layout, and WebKit fallback markup selection.

The existing syntax-parser suite remains part of the same top-level test command.

## Architectural rules for cosmetic changes

- Keep production HTML and JavaScript unchanged.
- Use existing card classes as the styling API.
- Make shared CSS and language font compiler inputs the source of truth.
- Keep generated production stylesheets current.
- Do not add a second set of preview-only styles.
- Exercise light, Anki dark, and AnkiDroid dark themes.
- Exercise both normal content and pathological overflow content.
- Keep media references compatible with Anki collection media.
- Run the complete regression suite before committing.
- Validate the final result inside desktop Anki and AnkiDroid.

For the operating workflow, see [Card Front-end Development](CARD_FRONTEND_DEVELOPMENT.md).
