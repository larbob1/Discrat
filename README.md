# Discrat Desktop v0.9.2 — Distribution Readiness Source

Discrat is a **local-first Windows/Linux desktop application** for developing and managing Discord bots. The app is built with PySide6/Qt Widgets and an offline Blockly editor embedded in Qt WebEngine. Discrat **does not run a local web server or need an external browser**. Bot files, project metadata and editor settings stay on your computer. Discord connections and Python dependency installations still require internet access.

**Release status:** v0.9.2 packages the verified v0.9.1 UI polish and corrects the release-builder paths. The v0.9.1 Linux UI checklist passed 8/8; compiled binary, Windows GUI, and AppImage validation are still pending. This is not yet v1.0.0.

## What's new in v0.9.2

- **Fixes a release-blocking PyInstaller specification path:** the prior `.spec` file resolved the application entrypoint and Blockly assets under `packaging/` instead of at the repository root. The specification now resolves the correct location.
- **Build preflight:** `python scripts/build_release.py --check` verifies the required entrypoint and local Blockly resources without installing PyInstaller or creating a binary.
- **GUI smoke-check command:** `python -m discrat --smoke-gui` opens the embedded Qt WebEngine and waits for the real local Blockly/Qt WebChannel handshake. It returns success or failure and closes itself. This command is intended for CI and testing packaged builds, not for regular users.
- **Windows/Linux CI smoke test:** both build jobs now run the GUI smoke check against the frozen executable, using Xvfb for Linux.
- **Tests:** new headless contract tests exercise the real `.spec` file with fake PyInstaller classes and validate its source/asset paths, build preflight, and CI contract.

**Status:** v0.9.1 desktop polish passed the user's 8/8 Linux acceptance checklist. v0.9.2 passed **160 Python tests** (8 Qt tests skipped in the headless authoring environment). **Packaged Windows and Linux binaries have not been produced or tested in this environment.** This release is a source-only candidate, not yet a signed installer or a certified stable v1.0.0 release.

### Test packaging locally

```bash
python scripts/build_release.py --check
python -m discrat --self-check
python -m discrat --smoke-gui
python -m pytest -q
```

The `--smoke-gui` command requires a graphical session or Xvfb on Linux, and installed PySide6. To test a built Linux desktop binary, use `./dist/Discrat/Discrat --smoke-gui`. On Windows, use `dist\Discrat\Discrat.exe --smoke-gui`. Check the **exit code** as windowed Windows applications may not show console output. Actual packaged Blockly and browser functionality still require a manual check.

## What's new in v0.9.1

- **Cleaner project page:** project actions are now grouped into Open Project, Show Folder, and a **Manage ▾** menu for rename, duplicate, settings, backups, removal, and trash. Editor/navigation shortcuts appear in a two-column grid instead of a crowded row.
- **Collapsible sidebar:** use the top-left **☰** button or **Ctrl+B**. When collapsed, the icons remain visible with explanatory tooltips.
- **Keyboard navigation:** **Alt+1** through **Alt+7** open Dashboard, Projects, Python Editor, Bot Manager, Visual Editor, Block Library, and Settings respectively (hidden experience-level pages remain inaccessible through these shortcuts).
- **Layout persistence:** the main window and panel splitters (Projects, Python Editor, Bot Manager, Visual Editor) remember their sizes after a normal application exit. The sidebar state persists too.
- **Settings on smaller displays:** Settings is scrollable and includes **Reset workspace layout**.
- **Accessibility and theme details:** improved keyboard focus styling, contextual menu styling and navigation accessibility names.
- **Import guidance:** documentation now refers to the configurable token-variable alias, not only `DISCORD_TOKEN`.
- **Packaging hygiene:** Linux and Windows release packaging derive their version from `discrat/__init__.py` rather than reusing a hardcoded old version string. Archive hashing streams the file instead of loading it into memory.

No project schema migration, new bot dependencies, or changes to existing runtime/token storage are needed.

## What's new in v0.9.0

- **Windows/Linux distributable build system:** A PyInstaller onedir specification, Windows ZIP/Linux tarball release script, optional Linux AppImage assembly script, and SHA-256 checksums.
- **Windows + Linux CI blueprint:** `.github/workflows/build.yml` runs tests and produces bundles on both operating systems when this project is pushed to a GitHub repository with Actions enabled. These CI workflows are provided but **have not been executed yet**.
- **Packaged-app runtime fix:** A compiled Discrat binary isn't a Python interpreter. Discrat now discovers a genuine installed Python 3.12, 3.13, or 3.14 for new project virtual environments, or lets users select one in **Settings → Bot Python Runtime**. If none is found, the UI still opens and existing virtual environments can still start.
- **Installation self-check:** `python -m discrat --self-check` and bundled `Discrat --self-check` validate required offline Blockly files and Qt importability. `--version` is also available.
- **Desktop icon and app metadata:** Basic branded icon resources, Linux `.desktop` entry, and embedded Windows icon.
- **No project format migration:** Existing v0.8.0 projects, imported Python bots, block libraries, settings, and environment configurations remain compatible.

### Important remaining packaging limitation

**The packaged desktop UI is standalone, but creating new bot environments currently requires an installed Python runtime.** It does **not** yet bundle a full separate Python distribution for bots. Until that is addressed for v1.0.0, install Python 3.12–3.14 yourself (if not already installed) and configure it in Settings. Once a bot has a project `.venv`, the normal start/stop/restart controls use that project interpreter.

## Run the source on Linux

1. Extract the source ZIP into a new folder, leaving your v0.8.0 installation untouched.
2. Open a terminal inside `discrat-v0.9.2` and run:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m discrat
```

3. In **Settings**, check the Bot Python Runtime status. If auto-detection fails, use **Browse…** to select a supported `python3` executable.

On Debian/Ubuntu, the system Python may need the matching `python3-venv` package. On Arch/CachyOS, Python's venv tools are typically included. Qt WebEngine requires compatible desktop libraries and X11, XWayland, or Wayland support.

## Run the source on Windows

Open PowerShell in the extracted `discrat-v0.9.2` folder:

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m discrat
```

If Python 3.12 isn't installed, substitute an installed Python 3.13 or 3.14. Existing projects are stored outside the source folder, so replacing the source ZIP doesn't delete them.

## Developer tests

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
python -m discrat --version
python -m discrat --self-check
```

The automated tests include **real Blockly serializer contract tests** through Node.js when installed (Node.js is *not* required to run Discrat). Qt GUI tests run when PySide6 and pytest-qt are installed. On a headless Linux CI runner, run GUI tests inside `xvfb-run`.

**Verification in this environment:** 160 Python tests passed, 8 Qt-dependent test modules skipped; existing Blockly contract checks passed through the Python test suite. Source syntax validation passed. This environment does not have PySide6 or PyInstaller, so Windows/Linux compiled bundles were not built or visually launched here.

## Produce distributable desktop bundles

**Build on the operating system you are targeting.** PyInstaller does not cross-compile Windows apps on Linux or vice versa.

```bash
python -m pip install -r requirements-build.txt
python scripts/build_release.py --check
python scripts/build_release.py
```

The script creates:

- Linux: `release/Discrat-v0.9.2-linux-x86_64.tar.gz` (contains executable and Qt/WebEngine resources)
- Windows: `release/Discrat-v0.9.2-windows-x64.zip` (contains `Discrat.exe` and bundled Qt/WebEngine resources)
- `release/SHA256SUMS.txt` for integrity checks.

**Linux users:** After unpacking the `.tar.gz`, launch `Discrat/Discrat`. This is an onedir application, not yet a native distro package. You may optionally run `scripts/build_linux_appimage.sh` on Linux **after** building, provided `appimagetool` is installed. The generated AppImage must be tested on actual Linux desktops; its behavior can depend on host libraries (including glibc and graphics stacks). AppImage is not automatically produced by the primary build script.

**Windows users:** After unpacking the ZIP, launch `Discrat/Discrat.exe`. The ZIP is **not a signed installer**. Windows SmartScreen may warn about an unsigned development binary. Only run it if you trust the build source.

**GitHub CI:** Push the project to a repository and use Actions → *Discrat desktop release checks* → Run workflow. The provided workflow installs dependencies, runs tests, builds both OS bundles independently, checks bundled resources and publishes artifacts. CI files do not upload or modify local bot projects.

### Known release blockers before v1.0.0

- Verify the frozen Qt WebEngine editor on Windows and Linux (X11 and Wayland/XWayland).
- Verify that both CI bundle jobs complete and that the resulting executables start with a clean user profile.
- Resolve the new-bot Python runtime provisioning requirement for users without Python installed; retain the project-isolated environments.
- Run clean-install, permissions, token-storage, project import/backup/recovery and multi-bot stress acceptance tests on both operating systems.
- Finish installer/package signing or publishing strategy and documentation; do not label an untested build "stable".

## Suggested v0.9.0 acceptance testing on Linux

1. Launch the new source and confirm all existing projects are present.
2. Confirm the Settings → **Bot Python Runtime** status shows a valid interpreter.
3. In a disposable bot, create a new Python environment and install its requirements.
4. Open an imported bot and start/stop/restart it; confirm the token/GUILD_ID configuration remains intact.
5. Open the Blockly visual editor and verify existing custom block libraries.
6. Run Project Health, live console search and visual code generation.
7. Run `--version`, `--self-check`, and the Python regression tests.
8. If packaging dependencies are installed, build the native Linux bundle and try launching it after extracting it in a different directory.

Previous behavior remains: import existing Python folders or ZIPs (the importer excludes `.env` and `.venv`), manage bots through independent processes, use Python and visual editors, and change between Beginner/Intermediate/Advanced modes without deleting code. Imported bot code and dependency installations should only be run when trusted.

## Application scope

Discrat stores new project files on disk and uses SQLite for app/project indexing and non-secret environment values. Discord bot tokens use supported native credential storage when available or session-only memory fallback. Project backups don't include private `.env` files or bot `.venv`s. Blockly visual code generates a protected `visual_bot.py` rather than overwriting handwritten Python. Multi-workspace Blockly cog generation, always-on operation after exiting the program, and legacy Discrat 1.x migration are outside this release.

See `CHANGELOG.md` and `THIRD_PARTY_NOTICES.md` for licensing and full release notes.
