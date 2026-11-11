# Discrat v0.9.2 → v1.0.0 release gates

v0.9.2 is a **source-only distribution-readiness update**, not a stable compiled Windows/Linux release.

## Already verified
- [x] v0.9.1 Linux UI polish acceptance: **8/8**, reported by the user.
- [x] Build input preflight: `python scripts/build_release.py --check`.
- [x] PyInstaller `.spec` path resolution verified against the real project paths using stub PyInstaller objects.
- [x] Core regression suite: **160 passed, 8 Qt-dependent tests skipped** in the headless authoring environment.
- [x] New packaged-GUI smoke check command and Windows/Linux CI steps authored.

## Must test on Linux
- [ ] Install PySide6 and PyInstaller; build the onedir bundle with `python scripts/build_release.py`.
- [ ] Run `./dist/Discrat/Discrat --self-check` and `./dist/Discrat/Discrat --smoke-gui`.
- [ ] Open the extracted binary outside the source tree and verify Blockly, project loading and bot start/stop/restart.
- [ ] Verify AppImage (if producing one) on an appropriate mainstream Linux host and supported X11/Wayland sessions.

## Must test on Windows
- [ ] Build the Windows distribution on Windows (or run its GitHub Actions job).
- [ ] Run `dist\Discrat\Discrat.exe --self-check` and `--smoke-gui` and verify their exit codes.
- [ ] Clean-install and launch the built application, edit a Python bot and verify Blockly, token storage, import and runtime.
- [ ] Verify clean-profile settings, backup/restore and at least two simultaneous bots.

## Still needed before v1.0.0
- [ ] Resolve the bundled/new bot Python runtime requirement or revise the standalone requirement explicitly.
- [ ] Verify built Windows and Linux binaries and their Qt WebEngine processes on real systems.
- [ ] Decide and test Windows installer/signing and Linux distribution/publishing process.
- [ ] Clean-install and upgrade migration smoke tests and security review.
- [ ] Zero unresolved release-blocking defects; publish release checksums and documentation.

---

# Discrat v0.9.1 → v1.0.0 release gates

v0.9.1 is a polish source release. Existing v0.9.0 release gates remain open until binary verification on both platforms.

## v0.9.1 visual acceptance
- [ ] Sidebar toggles via button and Ctrl+B; selection and tooltips remain correct in collapsed mode.
- [ ] Alt+1 through Alt+7 navigate correctly; Beginner mode does not reveal hidden pages.
- [ ] Projects Manage menu retains backup, trash, rename and settings actions; missing projects can still be removed from list.
- [ ] App window, project/editor/runtime/visual splitters and sidebar size survive a clean restart.
- [ ] Reset workspace layout restores defaults; Settings scrolls on smaller windows.
- [ ] Dark and light themes look correct, including menu text, focus and labels.
- [ ] Existing imported bots, Python editor, Visual Editor, credentials, and bot start/stop/restart still work.

---


v0.9.0 is a *release-candidate source release*, not a certified stable build. Do not tag v1.0.0 until these checks are completed with real desktop installations.

## Validated in the authoring environment
- [x] Existing Python runtime, project, import, code editor and Blockly generator regression tests pass (153 passed).
- [x] Source tree compiles under Python 3.13.
- [x] Bundled Blockly serialization tests run via pytest/Node.
- [x] New tests cover frozen runtime detection, missing Python errors, and inherited PyInstaller library paths.
- [x] Packaging and self-check sources provided.
- [ ] Frozen PyInstaller bundles built and started successfully on Linux and Windows (not possible in the authoring environment).

## v0.9.0 user acceptance
- [ ] Launch on Linux and confirm existing projects.
- [ ] Confirm Python runtime selection and creation of a fresh .venv.
- [ ] Start/stop/restart an existing or imported Discord bot.
- [ ] Confirm Python Editor, Visual Editor, custom library and Project Health work.
- [ ] Verify no credentials appear in logs, project backups or source archives.
- [ ] Build/run Linux bundle; check Qt WebEngine after extraction to a different folder.
- [ ] Build/run Windows bundle and perform the same checks.

## Remaining v1.0.0 work
- [ ] Independently provision a bot Python runtime without requiring manual Python installation (or explicitly revise the standalone-app requirements).
- [ ] Verify Linux AppImage on supported X11/Wayland desktops.
- [ ] Provide and test a Windows installer, decide on code signing and update policy.
- [ ] Test clean profiles and upgrade paths on both platforms.
- [ ] Test simultaneous bots, crash recovery, credential fallback, backups and imported bots on both platforms.
- [ ] Audit Qt WebEngine local-file access, package assets and external command execution.
- [ ] Resolve all release-blocking failures before tagging v1.0.0.
