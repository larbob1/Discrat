# Discrat changelog

## v0.9.2 — Release packaging reliability

### Fixed
- Corrected `packaging/Discrat.spec` path resolution: its assets and `desktop_entry.py` paths previously pointed into the `packaging/` folder, rather than the project root.
- The builder now preflights the entrypoint and required offline Blockly resources before launching PyInstaller.

### Added
- `python scripts/build_release.py --check`: fast, offline build-input validation.
- `python -m discrat --smoke-gui`: self-terminating Qt WebEngine/Blockly/QWebChannel loading test for source and compiled distributions.
- Frozen GUI smoke checks in Windows and Linux CI (Linux under Xvfb), plus PyInstaller spec contract tests.

### Verification and status
- 160 passed, 8 Qt-dependent tests skipped; Python syntax checks and build preflight passed.
- Previous v0.9.1 Linux GUI acceptance: 8/8 confirmed by the user.
- Actual PyInstaller binaries, Windows installations, and AppImage still require build and on-device testing. No runtime features or project format changed.
- As before, an installed Python 3.12–3.14 is required to create new bot virtual environments from a frozen desktop build. This remains a v1.0.0 release gate.

---


## v0.9.1 — Interface polish and workspace ergonomics

### Added and improved
- Streamlined the Projects details pane: primary actions are always visible, other project actions are in a Manage menu, and editor shortcuts use a two-column grid.
- Added collapsible navigation (Ctrl+B), Alt+1 through Alt+7 navigation, tooltips and accessible control names.
- Remember the desktop window geometry and four main splitter positions on clean exit; restore these on launch without changing saved bot projects.
- Scrollable Settings page and a Reset workspace layout option for smaller displays or rearranged monitors.
- Improved theme styling for menus, focusable controls and the sidebar toggle.
- Updated imported-bot configuration guidance for custom token environment variable names.
- Release packaging scripts now read the app version from one source, and the release checksum uses streaming hashing.

### Verification
- 156 automated headless tests passed, 8 Qt-dependent test modules skipped because PySide6 is unavailable in the authoring environment.
- Python compile checks and source packaging validation passed.
- The new Qt interface needs Linux and Windows graphical acceptance testing. This is a source release, not yet a verified compiled installer/AppImage.

---

# Discrat Desktop — Changelog

## v0.9.0 — Release Candidate / Cross-Platform Packaging

### Added
- PyInstaller **onedir** spec that bundles the existing Qt application and offline Blockly resources. A cross-platform build script creates Windows ZIP or Linux tar.gz artifacts and SHA-256 checksum manifests. A Linux AppImage helper is included for optional packaging.
- GitHub Actions workflow definitions for Windows 2022 and Ubuntu 24.04: install dependencies, run tests, build with PyInstaller, verify the frozen app's bundled resources, and upload output archives. These CI jobs have **not yet been run**.
- Release self-check command (`--self-check`) validating local Blockly resources and Qt imports; `--version` option; desktop icon resources and Linux desktop entry.
- Bot Python interpreter discovery and validation, including support for configured Python 3.12–3.14 installations. Frozen app executables can no longer mistakenly be used as `python -m venv`; an unavailable Python runtime is explained in Settings.
- **Settings → Bot Python Runtime** browse and auto-detect controls to select the interpreter for preparing new project environments.
- Sanitization of PyInstaller-specific environment variables before launching external bot processes, avoiding inherited bundled Qt libraries on Linux and restoring the normal DLL search behavior during Windows subprocess launches.

### Compatibility and verification
- All prior v0.8.0 project data, imported bots, custom blocks, runtime configuration, backups and credential handling remain unchanged.
- **153 tests passed, 8 Qt-dependent tests skipped** in this environment; Python syntax compilation and Blockly smoke tests through pytest passed.
- Packaged Windows/Linux GUI binaries were **not built or tested in the authoring environment** because PySide6/PyInstaller were unavailable. CI definitions and package scripts require real-world validation before v1.0.0.

### Known release blockers
- App UI binaries still depend on a separate installed Python 3.12–3.14 for creation of *new* bot virtual environments; a self-contained bot runtime provisioning workflow is deferred.
- Windows/Linux binary, AppImage, clean-user-profile and Qt WebEngine graphical testing is pending, as are signing and final distribution decisions.

---

## v0.8.0 — Integrated Bot Studio

### Added
- **Project Health**, a Qt-free, read-only diagnostics engine checking saved Python source, startup-file configuration and the saved Blockly workspace without executing bot code. Checks respect size/file limits and skip hidden credentials, virtual environments and symlinks.
- A desktop **Project Health** dialog that lists issues with severity, file, and line, with jump-to-Python-file support in Intermediate/Advanced modes.
- Cross-navigation between Projects, Python Editor, Visual Editor and Bot Manager. These controls use the current selected project rather than requiring repeated project selection.
- In Bot Manager, live log search, **Errors only** filtering and match counts. Filtering does not clear the underlying bounded in-memory log history.
- Display of the actual configured bot startup script in Bot Manager, distinguishing visual-generated versus manually edited Python projects.
- Pre-launch checks for unsaved Python changes and unsaved visual blocks when launching a generated visual entry point directly from Bot Manager.
- Python Editor warning when opening a generated visual file, explaining the intentional one-way source ownership.

### Compatibility and verification
- Preserves all project folders, bot environments, block libraries, configured tokens and prior visual workspaces from v0.7.0. No project format migration or new dependency is required.
- **140 passed, 8 skipped** (Qt-dependent tests unavailable in the build environment), including the previous 131 passing tests and 9 new headless project-health/log-filter tests.
- Python compile checks and bundled Blockly smoke tests passed. Actual Windows/Linux Qt GUI verification is still pending.

### Deliberately deferred
- Multi-workspace Blockly cog generation, automated Discord permission validation, always-on background supervisor, binary installer/AppImage and migration from Discrat 1.x.

---

## v0.7.0 — Advanced Visual Programming + Project Block Library

### New
- Fully implemented the **Block Library** desktop page (visible in Advanced mode): create, edit, remove, import, and export reusable blocks scoped to a project.
- Introduced four safe custom block recipes: **Reply**, **Log**, **Editable Text**, and **Join Text**. Project-owned definitions are stored in `.discrat/block-library.json` and travel with project backups and duplicates.
- Libraries use a versioned schema, unique stable block IDs, size/count limits, canonical validation, optimistic write-conflict checks, safe merge behavior, and atomic writes.
- The offline Blockly editor dynamically registers project-owned custom blocks in an **Advanced → My Blocks** toolbox category. Existing block instances remain in saved workspaces even if users change experience modes.
- Expanded generator with `if/otherwise`, text equality, Boolean and number values, bounded repetition (25 max), and administrator check in slash commands.
- Added **On Member Join** event, member display name, and system-channel welcome messages, with `intents.members` enabled only when required.
- Added editor/library synchronization, scope validation, generated Python syntax checks, and protection against deleting definitions used by the saved workspace.

### Preserved
- v0.6.2 secure token environment-variable setup, bot import workflow, independent runtimes, Python editor, original visual workspaces, project folder format and backup/recovery.
- Generated code still writes only to the protected `visual_bot.py`; existing `main.py` and imported Python files are never replaced.

### Verification
- **131 passed, 7 skipped** (Qt-dependent tests unavailable in the build environment).
- The bundled real Blockly runtime passed the default workspace and dynamic custom-block serialization tests (Node used for development only).
- Python syntax/compile checks passed. Live GUI operation and Discord join-event behavior still need Windows/Linux acceptance testing.

### Scope limitations
- Custom blocks support **four declarative recipes**, not arbitrary Python/JavaScript templates or a plugin execution API.
- Multi-file Python editing is supported; **multi-workspace Blockly/cog generation** is deferred.
- Source ZIP only; installers and Linux AppImage are later milestones.

---

## v0.6.2 — Environment Input and Token Dialog Fix

### Fixed
- Replaced inline editing in the environment variable table with separate `Variable name` and `Value` fields, making underscores (e.g. `GUILD_ID`) reliable and obvious.
- Added support for single pasted `NAME=value` assignments; rejects multi-line input or ambiguous duplicate values.
- Added a masked Discord token field to the **same Environment Variables… dialog**, with the token-variable alias beside it. Users no longer need to discover a separate token dialog to supply imported bots with `BOT_TOKEN` or `TOKEN`.
- Common pasted token assignments are redirected into the masked credential field rather than stored as ordinary SQLite variables.
- Improved the distinction between nonsecret variables and securely stored credentials.

### Compatibility and safety
- Preserves existing project IDs, imports, local virtual environments, saved variables and previously configured bot tokens.
- No token value is saved to `runtime_environment.sqlite3` or a project `.env` file. A secure system keyring is used where supported; otherwise tokens are session-only.
- Existing `Bot Token…` controls continue to work.

### Verification
- Python suite: **119 passed, 6 skipped** (Qt dependent tests still need local GUI testing).
- Includes new parser, runtime token-injection, and optional Qt dialog tests.
- Imported bot run on Linux remains to be tested by the project owner.


## v0.6.1 — Imported Bot Configuration Patch

### Fixed
- Imported Python bots that require environment values such as `GUILD_ID` can now receive them directly from Discrat instead of failing because `.env` was excluded during import.
- Added **Environment Variables…** dialog to Bot Manager: add, edit, remove and persist non-secret per-project values.
- Added an optional **Discord token variable** alias (`TOKEN`, `BOT_TOKEN`, etc.) so imported bots can use a different token name without copying tokens into code or `.env` files.
- Runtime start and restart inject the selected variables into the bot process, without changing the parent application's environment.
- Added guidance to the console for common missing-`.env` configuration errors.

### Security and compatibility
- `.env` and `.env.*` remain excluded during import.
- Non-secret configuration lives in a separate SQLite database under Discrat's local app data (not in project files or backups). Secret-like variable names cannot be saved to this database.
- Actual Discord tokens still use the OS credential vault or session-only memory and are redacted from runtime logs.
- Existing imported projects and Python environments are compatible; no reimport is needed.

### Verification
- Python automated suite: **106 passed, 5 skipped** (GUI dependencies unavailable in the build environment).
- Live Linux GUI confirmation of the Environment Variables dialog and your imported bot remains to be completed.

## v0.6.0 — Experience Levels and Import Existing Bot

### Added
- A copy-based **Import Bot…** flow in the Dashboard and Projects pages for Python bot folders and ZIP files.
- Preview of available Python entry points, skipped files, selected source type, name and destination.
- Portable imported-project metadata, unique project IDs, startup file selection, separate project folder, and placeholder `requirements.txt` when missing.
- ZIP/path safety checks: traversal, absolute path, Windows-reserved names, symlinks/special members, duplicate paths and size limits. Sensitive and generated files are excluded by known filename patterns.
- Existing project import as a new copy with new identity (without modifying the original project).
- Functional global Beginner, Intermediate, and Advanced modes. The mode updates navigation and the Blockly toolbox immediately without removing existing blocks.
- Beginner-friendly four-step setup guidance in the Dashboard and mode-specific usage tips.
- 15 new importer unit tests and an updated Blockly serialization contract test that verifies experience-level filtering.

### Preserved
- All v0.5.0 visual editing, Python editing, project management, crash handling, local runtime, backups, and token storage functionality.
- Original source code and existing `.venv` folders: importing creates a fresh copy, and a separate bot environment can be prepared for it.

### Verification
- Python tests: **93 passed, 5 skipped** in the build environment; JavaScript and Python syntax checks passed.
- Qt GUI and Windows tests still need on-device verification; the environment used to prepare this release lacks PySide6.
- Live Discord behavior for imported bots depends on each bot's code, dependencies and configuration; it is not guaranteed by a successful import.

### Known limitations
- No automatic conversion of arbitrary Python source into Blockly blocks.
- `.env` and common credential files are excluded, but other code/config files may contain credentials and should be reviewed.
- Imported bots requiring `python -m package`, Docker, Poetry, or unusual startup commands may require manual adaptation.
- Intermediate and Advanced levels share the supported command system; the custom block creator and richer advanced block set arrive in v0.7.0.
- This is a source distribution, not a native installer/AppImage.
