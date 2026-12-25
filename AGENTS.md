## Documentation

- Read `docs/ARCHITECTURE.md` before changing runtime boundaries, note-type installation, card asset delivery, or dependencies between production and development code.
- Read `docs/CARD_FRONTEND_DEVELOPMENT.md` before changing note-type card HTML, CSS, support assets, preview tooling, fixtures, or card regression tests.
- Keep those documents synchronized when the corresponding architecture or workflow changes.

## AnkiWeb description preview

- Treat `ankiweb.html` as the canonical AnkiWeb add-on description. Make all published description content changes there.
- `ankiweb-realistic-preview.html` is an adjacent development-only shell that approximates the AnkiWeb add-on page and fetches `ankiweb.html` at runtime. It must consume the canonical file; never copy the description markup into the preview.
- Serve the repository over HTTP and open `ankiweb-realistic-preview.html` to review description changes. Opening the preview directly from the filesystem will prevent it from fetching `ankiweb.html`.
- Change `ankiweb-realistic-preview.html` only when the preview shell itself needs to better match AnkiWeb.

## Supported Anki version

- The add-on is tested with the Anki range in `src/supported_versions.py`, `TESTED_FROM` to `TESTED_UNTIL`, currently 23.12.1 to 26.11. On a newer Anki the add-on still runs and tells the user which versions are tested. On an older one it may not load.
- CI loads the add-on in the first and last release of each Python version Anki bundles within the range (`.github/workflows/test.yml`), and a weekly run tries the newest release and beta (`.github/workflows/anki-weekly.yml`) and opens an issue when it fails. The same weekly run imports the global hotkeys' keyboard library on macOS under the newest Anki's Python, because the bundled pyobjc builds in `src/lib/macos_*` load only in the Python version they were built for (`src/sys_libraries.py`).
- Supporting a newer Anki is a green weekly run on it, a change to `TESTED_UNTIL`, and the same version as the newest entry of the CI matrix in `.github/workflows/test.yml`. Raising `TESTED_FROM` changes the matrix's oldest entry the same way. `tests/ci_matrix_test.py` fails when the matrix and the range disagree.
- Before add-on update or versioning work, ask the developer running the session whether the tested range should change.
- AnkiWeb's compatibility setting for the add-on has the range's first version as its minimum and no maximum, so users on an older Anki keep the last add-on release that was tested there, and users on a newer Anki get the add-on and its message. AnkiWeb does not read the code; whoever uploads a release sets it by hand.

## Agent-aware release changesets

- For every implementation, consciously decide whether the change affects shipped add-on behavior, packaging, compatibility, or user-facing documentation.
- If it does, add a focused `.changeset/<descriptive-name>.md` file in the same change. Use the `migaku-anki-addon` package and choose `patch`, `minor`, or `major` deliberately.
- Write the changeset body as a user-facing release note. Do not merely restate the commit title.
- If the change is internal-only, test-only, or development-only, do not add a changeset; state that decision in the handoff.
- Changesets are the source of release intent. Do not edit `CHANGELOG.md` manually for normal feature or fix work; the production release workflow consumes pending changesets when `develop` is promoted to the default production branch.
- Before handoff, verify that every applicable shipped change has a changeset and that unrelated changes do not.

## Card front-end safety contract

- Treat `src/card-styles/global.css`, language `card/fonts.css` files, and
  `src/languages/<language>/card/` as production sources. Do not create or
  maintain preview-only copies of production templates or styles.
- For cosmetic-only work, do not change `front.html`, `back.html`, or `support.html`.
- A cosmetic-first release may include explicitly reviewed functional template or
  media migrations. Keep each accepted behavior change documented in
  `docs/ARCHITECTURE.md`, cover it with focused regression tests, and update only
  the affected template hashes. The accepted result becomes the protected
  baseline for subsequent cosmetic-only work.
- `src/card-styles/global.css` is the primary cosmetic surface.
  Per-language `styles.css` files are generated; never edit them directly.
  Treat `support.css` as behavior-adjacent because its selectors may affect
  readings, popups, visibility, or hit targets.
- Preserve existing classes, field expressions, conditionals, data attributes, media filenames, and JavaScript behavior unless the task explicitly includes a functional change.
- Use the Card Front-end Lab through the `dev:cards` npm script to exercise front/back, languages, fixtures, themes, and viewport widths.
- Run `npm run build:card-styles` when working without the lab. The lab rebuilds
  stale styles automatically.
- Run the complete npm test suite before committing card-related work.
- A card template contract failure is a hard failure for cosmetic work. Revert the functional template change; do not update approved hashes.
- Update `dev/card-preview/template-contract.json` only for an explicitly authorized functional change that has been reviewed and verified inside Anki.
- Browser previews are not a substitute for final validation in desktop Anki and AnkiDroid.
