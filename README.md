# Migaku Anki

Note: We renamed the pynput library to magicy in order to avoid Windows Real-time protection

## Docs

Project documentation:

- [Architecture](docs/ARCHITECTURE.md)
- [Card Front-end Development](docs/CARD_FRONTEND_DEVELOPMENT.md)

Some guidelines to work with this codebase:

For anything that uses the server created by the Migaku-Anki-Addon, the main entrance can be seen as the MigakuConnection object in `migaku_connection/__init__.py`.
In there is a handlers objects, which has all the endpoints, and which class they call.

The most important one is the ("/anki-connect", MigakuConnector) endpoint, which establishes the WebSocket connection to
the Migaku Extension.

The the Migkau extension sends a card, the `receive_card` endpoint is called.

## Development Setup

### Running the Add-on in Development Mode

To develop and test changes to the add-on locally, you can create a symlink to avoid copying files repeatedly.

#### Find Your Anki Add-ons Folder

**Mac:**

```bash
~/Library/Application Support/Anki2/addons21/
```

**Windows:**

```bash
%APPDATA%\Anki2\addons21\
```

**Linux:**

```bash
~/.local/share/Anki2/addons21/
```

#### Create a Development Symlink

**Important:** Remove the production add-on folder entirely (don't just rename it). Anki will process any folder in the addons directory, including backups.

**Mac/Linux:**

```bash
# Navigate to the addons folder
cd ~/Library/Application\ Support/Anki2/addons21/  # Mac
# or
cd ~/.local/share/Anki2/addons21/  # Linux

# Move the production add-on OUT of the addons folder entirely
mv 1846879528 ~/Desktop/1846879528.backup

# Create a symlink using the addon ID
# Replace /path/to/your/repo with your actual repo location
ln -s /path/to/your/repo/Migaku-Anki-Addon/src 1846879528
```

**Windows (Command Prompt as Administrator):**

```cmd
# Navigate to the addons folder
cd %APPDATA%\Anki2\addons21\

# Move the production add-on OUT of the addons folder entirely
move 1846879528 %USERPROFILE%\Desktop\1846879528.backup

# Create a symlink using the addon ID
# Replace C:\path\to\your\repo with your actual repo location
mklink /D 1846879528 C:\path\to\your\repo\Migaku-Anki-Addon\src
```

#### Enable Debug Logging

For better error visibility during development, you can run Anki from the terminal:

**Mac:**

```bash
/Applications/Anki.app/Contents/MacOS/launcher
```

**Windows:**

```cmd
# If Anki is in Program Files
"C:\Program Files\Anki\anki.exe"
```

**Linux:**

```bash
anki
```

**Logging**
You can also enable more verbose logging by adding this to the top of `src/__init__.py`:

```python
import logging
logging.basicConfig(level=logging.DEBUG)
```

This will output debug messages to the console when running Anki from the terminal.

#### Testing Changes

1. Make your code changes in the repository
2. Restart Anki to load the changes (no build step required)
3. Check the console output for logs and errors
4. Verify the add-on functionality

**Note:** Python changes are loaded directly by Anki - no compilation or build step is needed.

### Developing Card Styles

The Card Front-end Lab renders the shipped note-type templates and styles with realistic fixture content:

```bash
npm run dev:cards
```

Open [http://127.0.0.1:4173](http://127.0.0.1:4173). Use the controls to switch between:

- Front and back templates
- All supported languages
- Light, Anki dark, and AnkiDroid dark themes
- Sentence, vocabulary, audio, and stress-test content
- Wide, tablet, and mobile viewport widths

Edit shared cosmetics in `src/card-styles/global.css`. Language font declarations
live in `src/languages/<language>/card/fonts.css`; the corresponding `styles.css`
files are generated and should not be edited directly. The preview compiles stale
styles and reloads automatically whenever card sources, support files, or preview
fixtures change.

Run `npm test` before committing. The suite verifies generated stylesheet
freshness and protects every shipped `front.html`, `back.html`, and `support.html`
file by hash. Shared cosmetic CSS is intentionally unrestricted, while
behavior-adjacent `support.css` still requires care. A contract failure means
functional card markup or support JavaScript changed and must not be accepted as
part of a cosmetic-only change.

See [Card Front-end Development](docs/CARD_FRONTEND_DEVELOPMENT.md) for the complete workflow, safety model, fixtures, troubleshooting, and definition of done.

### Running Tests

The repository includes syntax parsing tests plus card template contract, rendering, and preview-server regression tests.

#### Prerequisites

- Node.js (v14 or higher)

Install the locked development dependencies from the repository root:

```bash
npm ci
```

#### Run Tests Manually

```bash
# Complete test suite
npm test

# Equivalent shell runner
./run-tests.sh
```

#### Automatic Testing on Git Push

The repository uses a pre-push git hook to automatically run tests before every `git push`. If any tests fail, the push is rejected to prevent broken code from reaching the repository.

**First-time setup:**

```bash
./install-hooks.sh
```

This copies the hook from `hooks/pre-push` to `.git/hooks/pre-push` and makes it executable.

**Hook behavior:**

When you run `git push`, it will automatically run unit tests.

**Bypassing the hook (emergency only):**

```bash
git push --no-verify
```

⚠️ Use carefully! It's better to fix the tests than to push broken code.

**Troubleshooting:**

If the hook isn't running:

```bash
# Check if it exists and is executable
ls -la .git/hooks/pre-push

# Reinstall if needed
./install-hooks.sh
```

## Release Process

### Creating a New Release

1. **Record release intent with a Changeset:**
   - Add `.changeset/<descriptive-name>.md` for shipped behavior, packaging, compatibility, or user-facing documentation changes.
   - Use the `migaku-anki-addon` package and choose `patch`, `minor`, or `major`.
   - Do not edit `CHANGELOG.md` manually; the release workflow consumes Changesets.
   - For a release with headings of its own, put the whole text into one Changeset that starts with a `###` heading. When it is the only pending one, the changelog and the GitHub release show it as written.

2. **Merge feature work into `develop`.** This is the integration branch, and the test workflow validates every pull request and branch push.

3. **Promote `develop` to the configured production branch (`main` by default).** Run the **Promote develop to production** workflow to create the promotion pull request. The optional `PRODUCTION_BRANCH` and `DEVELOPMENT_BRANCH` repository variables, or workflow inputs, can override these defaults.

4. **Merge the promotion pull request.** A push to the production branch starts the **Release** workflow. It checks out the production branch, so ordinary pushes to `develop` do not publish releases. The workflow can also be run manually with optional branch overrides.

5. **The Release workflow prepares and publishes the release:**
   - Runs `npm run release:prepare`, which consumes pending Changesets, updates `package.json` and `CHANGELOG.md`, and synchronizes the canonical AnkiWeb asset URLs.
   - Runs the complete test suite.
   - Commits the release metadata to the production branch as `chore: release <version>` and merges that commit back into `develop`.
   - Tags the release as `v<version>`.
   - Builds and attaches `Migaku-Anki-Addon-v<version>.ankiaddon` to the corresponding GitHub release.

If there are no pending Changesets, release preparation is a no-op and no new version is created. A tagged release whose add-on asset is missing can still be retried by running the workflow again.

### QA Testing a Release Candidate

**Step 1: Download the Test Build**

1. Go to https://github.com/migaku-official/Migaku-Anki-Addon/releases
2. Find the release version (e.g., 0.4.0)
3. Download `Migaku-Anki-Addon-v<version>.ankiaddon`

**Step 2: Backup Current Production Version**

⚠️ **Important: Close Anki first before proceeding!**

**Mac:**

```bash
cd ~/Library/Application\ Support/Anki2/addons21/
mv 1846879528 ~/Desktop/1846879528.backup
```

**Windows:**

```cmd
cd %APPDATA%\Anki2\addons21\
move 1846879528 %USERPROFILE%\Desktop\1846879528.backup
```

**Linux:**

```bash
cd ~/.local/share/Anki2/addons21/
mv 1846879528 ~/Desktop/1846879528.backup
```

**Step 3: Install Test Version**

1. Open Anki
2. Go to **Tools → Add-ons**
3. Click **Install from file...**
4. Select the downloaded `Migaku-Anki-Addon-v<version>.ankiaddon` file
5. Restart Anki

**Step 4: Test the Add-on**

- Verify all functionality works as expected
- Test new features mentioned in the changelog
- Check compatibility with current Anki version
- Test connection to Migaku Browser Extension

**Step 5: Restore Production Version (After Testing)**

```bash
# Close Anki first
cd [addons folder path from Step 2]
rm -rf 1846879528
mv ~/Desktop/1846879528.backup 1846879528
```

Then restart Anki.

### Publishing to AnkiWeb

After QA approval:

1. Go to https://ankiweb.net
2. Sign in with the Migaku AnkiWeb account
3. Go to our addon's page: https://ankiweb.net/shared/info/1846879528
4. Scroll down until you see the **Update** button (it's above Reviews. If you are logged in with an account with access you should see it)
5. Click **Update** 
6. Under Upload file, click **Choose file** to select the new `.ankiaddon` file (note: if **Choose file** button does not work, try a different browser like Safari)
7. Set the Anki versions of the branch you upload to. A branch is the file AnkiWeb gives to a range of Anki versions:
   - The minimum is `TESTED_FROM` in `src/supported_versions.py`. Leave the maximum empty, so users on a newer Anki get the add-on too.
   - When `TESTED_FROM` is higher than the minimum of the current branch, upload to a new branch. Keep the old branch with its file, and set its maximum to the last Anki version before `TESTED_FROM`. Users on an older Anki then keep the add-on release that was tested there.
8. Optionally, update the description by copying the contents of `ankiweb.html`

`ankiweb.html` is the canonical source for the AnkiWeb description. Make description changes in this file first, then publish them to AnkiWeb.

## Things that often break

- The `src/lib` folder contains dependencies, that are not included in Anki by default.
  If the extension suddenly starts failing on newer Anki versions (especially on macOS), you might have to create a new folder like `macos_314`,
  and add the new dependencies.

You'll also need to add the appropriate code in `sys_libraries.py` then, to load the new libraries on the right platform and Anki version.

- Support for new languages require adding a new folder in `src/languages` and modifying `src/languages/__init__.py` to include it.

## Ankiweb User Guide

Check out [here](./ankiweb.html).
