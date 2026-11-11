<div align="center">

<img src="discrat/assets/discrat.png" alt="Discrat logo" width="100" />

# Discrat

### Build Discord bots your way.

A local-first desktop workspace for creating, editing, running, and managing Discord bots — with both visual blocks and Python.

[![Version](https://img.shields.io/badge/version-0.9.2-blue)](https://github.com/larbob1/Discrat)
![Platforms](https://img.shields.io/badge/platforms-Linux%20%7C%20Windows-555)
![Python](https://img.shields.io/badge/Python-3.12%E2%80%933.14-3776AB?logo=python&logoColor=white)
![Status](https://img.shields.io/badge/status-pre--release-orange)

**[Features](#features) · [Getting started](#getting-started) · [Development](#development) · [Project status](#project-status)**

</div>

---

## What is Discrat?

Discrat brings the pieces of Discord bot development into one desktop app. Create a bot project, build behavior with Blockly, edit Python directly, configure its runtime, and watch its output — without juggling multiple tools.

It's designed for people learning how bots work and for developers who prefer working directly with code.

**Local-first by design:** Discrat runs as a native desktop application using PySide6 and Qt WebEngine. The Blockly editor is bundled for offline use; there's no local web server or external browser required. Your projects and app settings stay on your machine. Connecting a bot to Discord or installing Python packages still requires internet access.

## Features

| | Feature | What it does |
|---|---|---|
| 🧩 | **Visual bot builder** | Create bot behavior with drag-and-drop Blockly blocks and generate Python code. |
| 🐍 | **Python editor** | Work with source files, tabs, syntax checking, and formatting. |
| ▶️ | **Bot manager** | Start, stop, and restart local bots; inspect their console output. |
| 📁 | **Project manager** | Create, rename, duplicate, back up, recover, and organize projects. |
| 🧱 | **Custom block library** | Create and reuse custom visual blocks. |
| 📥 | **Import existing bots** | Bring in existing Python bot folders or ZIP archives. |
| 🛠️ | **Project health tools** | Check project setup and common configuration problems. |
| 🎚️ | **Experience modes** | Switch between Beginner, Intermediate, and Advanced interfaces. |
| 🎨 | **Desktop workspace** | Themes, collapsible navigation, shortcuts, and saved panel layouts. |

### Visual and code workflows

Discrat supports both visual editing and handwritten Python. Generated visual code is written to a separate `visual_bot.py` file to avoid overwriting manually maintained source code.

### Local bot execution

Each bot can use its own Python virtual environment and dependencies. Discrat manages bot processes locally; **bots do not keep running after Discrat closes** unless you arrange separate hosting.

## Screenshots

Screenshots are coming soon. Planned previews include the dashboard, visual editor, Python editor, and bot manager.

<!-- Add real screenshots to docs/screenshots/ and replace this section with image links. -->

## Getting started

### Requirements

- **Linux or Windows** with a graphical desktop environment
- **Python 3.12, 3.13, or 3.14** for creating new bot environments
- Internet access to install dependencies and connect bots to Discord

> **Pre-release note:** Discrat v0.9.2 is under active development. Compiled desktop packages are not yet signed installers, and Windows packaged builds still need real-machine validation.

### Linux — run from source

Clone the repository and open its folder:

```bash
git clone https://github.com/larbob1/Discrat.git
cd Discrat
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m discrat
```

If the repository is private, cloning requires GitHub access. On Arch-based distributions, Python virtual environments are typically available with the standard Python installation. Other distributions may require an additional `venv` package.

### Windows — run from source

In PowerShell:

```powershell
git clone https://github.com/larbob1/Discrat.git
cd Discrat
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m discrat
```

Use `-3.13` or `-3.14` if that's the supported Python version installed on your computer.

### First launch

1. Open **Settings** and confirm that Discrat detects a supported **Bot Python Runtime**.
2. Create a project, or import an existing Python bot.
3. Use the **Visual Editor** or **Python Editor** to build your bot.
4. Configure the bot's required environment variables and token in the app.
5. Install the bot's dependencies, then start it from **Bot Manager**.

**Security:** Never commit a Discord bot token, `.env` file, or other credentials to a repository. Importing third-party bot code and installing its dependencies should only be done when you trust the source.

## Development

Install development dependencies in an activated virtual environment, then run:

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
python -m discrat --version
python -m discrat --self-check
```

To check the embedded visual editor in a graphical session:

```bash
python -m discrat --smoke-gui
```

Some Blockly contract tests use Node.js when available. Linux GUI tests may require Xvfb in headless environments.

### Building desktop bundles

Build on the operating system you want to target; PyInstaller does not cross-compile between Linux and Windows.

```bash
python -m pip install -r requirements-build.txt
python scripts/build_release.py --check
python scripts/build_release.py
```

The release script produces a Linux `.tar.gz` or Windows `.zip` under `release/`, plus checksums. These are portable application bundles, **not signed installers**. An optional Linux AppImage build script is available at `scripts/build_linux_appimage.sh`.

GitHub Actions configuration is provided in `.github/workflows/build.yml` for automated checks and platform builds.

## Project status

**Current version: v0.9.2 — pre-1.0 development release**

The Linux source application and major editing workflows have been tested. Linux packaged GUI smoke testing has also been performed. Windows packaged GUI validation, clean-install checks, and release hardening remain on the roadmap.

Before v1.0.0, priorities include:

- Validating Windows and Linux bundles on clean systems
- Improving first-run Python runtime setup
- Testing import, backup, recovery, and credentials handling end to end
- Finalizing distribution and installation documentation

See [CHANGELOG.md](CHANGELOG.md) for version history and [RELEASE_CHECKLIST.md](RELEASE_CHECKLIST.md) for release validation tasks.

## Privacy and storage

Discrat keeps project files and application data locally. It uses SQLite for app/project metadata and non-secret configuration. Bot credentials use native credential storage where available, with session-only fallback behavior. Imported projects do not automatically bring in `.env` files or virtual environments.

Discrat is **not** a cloud bot-hosting service. It does not require a Discrat account to use the local desktop editor.

## Third-party software

Discrat uses [PySide6 / Qt](https://www.qt.io/) and [Blockly](https://developers.google.com/blockly). See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) and the bundled Blockly license for attribution and license information.

## License

A project-wide license has **not yet been selected**. Until a license is added, the repository's source code should not be assumed to be licensed for redistribution or modification. Third-party components retain their respective licenses.

---

<div align="center">

**Discrat — from first block to running bot.**

</div>
