# UETool and its Control Panel

*A PySide6 front end for a command-line tool that builds and ships Unreal Engine projects. The advanced feature is the **Setup Doctor**.*

Code: https://github.com/DukeGDDI/uetool

> **Status: draft.** The real-world application is **D6scend**, an Unreal Engine 5.7 game that ships to Steam (three apps: store, demo, playtest), the Epic Games Store and the Mac App Store using this tool. Results marked *D6scend* were produced against the real project; the others used a throwaway fixture.

## 1. Purpose

**UETool** is a small cross-platform CLI that bumps a version, packages (cooks and stages), signs and notarizes, and publishes an Unreal Engine project to **Steam**, the **Epic Games Store** or the **Mac App Store**. It wraps tools that already exist (`RunUAT`, `codesign`, `notarytool`, `steamcmd`, `BuildPatchTool`, `altool`) and adds consistent versioning and per-project config (`uetool.toml`, plus an uncommitted `uetool.local.toml`).

**The user** is a designer, technical artist or programmer on a small Unreal team with no dedicated build engineer.

**The problem the Control Panel solves:**
- Setup takes roughly nine manual steps per OS (interpreter, SDK folders, environment variables, a one-time Steam Guard login, signing certificates).
- Day-to-day use means remembering flag combinations.
- Mistakes surface late, often an hour into a cook.

The **Control Panel** (`uetool ui`) is a desktop window over the same CLI. It checks the setup, builds the command from a form, runs it with a live log, and edits the config files.

## 2. The interface

The window has a project picker on top and four tabs.

| Tab | What it does |
|---|---|
| **Setup** | Runs the Setup Doctor: a checklist where each item is pass, fix, fail or n/a, with a one-click fix where one exists. "Copy export lines" produces the shell lines for the machine-wide environment variables. |
| **Build** | A form (command, platform, build config, store, Steam app, bump, clean, custom config, dry run). It shows the exact command as you edit, then Run, Dry run and Cancel, with a streaming log. Problems are listed before launch, and Run is disabled while any are blocking. |
| **Config** | Edits `uetool.toml` and `uetool.local.toml` (Steam apps, Epic, App Store, engine path, Apple fields). Comments in the files are preserved. Secrets go to the OS keychain, not to a file. |
| **History** | Read-only: the current version and the archived builds. |

![Setup tab](../ui/screenshots/app-setup.png)
![Build tab](../ui/screenshots/app-build.png)
![Config tab](../ui/screenshots/app-config.png)
![History tab](../ui/screenshots/app-history.png)

*(Screenshots were taken earlier than the Epic and App Store additions, so the store selector and the newer Doctor rows are not shown.)*

## 3. Design decisions

- **The UI runs the real CLI** (`python uetool.py -P <project> …`) through `QProcess`. I chose this over refactoring the CLI into a library because it is less work and the UI cannot drift from the tool. A test compares the UI's flag table (`CAPS` in `ui/commands.py`) with the real argparse parser, so adding a flag to one and not the other fails the suite.
- **Pure logic is separate from Qt.** `ui/commands.py` (argv building and validation) and `ui/doctor.py` (checks) import no Qt, so they are unit-tested without a display. The tabs only render their results.
- **Validate before launching.** `validate()` returns errors (block Run) and warnings. Examples: a macOS build or notarization on a non-Mac host, `--store appstore` on a non-Mac target, an unconfigured store, or an ambiguous Steam app. A `--clean` run asks for confirmation because it deletes build output.
- **Secrets stay out of files and argv.** The password goes in the OS keychain, and the UI hands it to the child process as an environment variable.
- **Config edits keep the user's comments** by using `tomlkit`.
- **Dry run must be side-effect-free.** The CLI's version step is not dry-run aware (see Test C), so the UI's Dry run button builds the command with `--no-bump`.

## 4. Advanced feature: the Setup Doctor

**Why this feature.** Of everything in the tool, first-time setup is where a new user is most likely to give up. The checks need knowledge that is scattered across the README, so I made them executable.

**How it works** (`ui/doctor.py`):
- `run_checks(project, cfg, …)` returns a list of `CheckResult(key, name, status, detail, action)`. Status is one of `pass`, `fix` (the user can resolve it), `fail` (blocked), or `na` (does not apply).
- Each result can carry an `Action` that the Setup tab turns into a button. The kinds are `set_field` (write a value to the config), `open_config`, `pick_sdk`, `steam_login` (opens a terminal tab running steamcmd), and `restore_version`.
- Checks run in dependency order, and a check whose prerequisite failed reports `na` rather than a confusing second error. For example, "Steam login cached" says it needs a Steam user and a working steamcmd first.
- The checks cover: Python 3.11+, exactly one `.uproject`, the Unreal root (detects `UE_*` installs and offers the newest), steamcmd, the Steam user, the cached Steam login (parsed from `config.vdf`), the Steam app and depot ids, Apple notarization fields, the optional Epic and Mac App Store targets, and a stamped or half-merged `DefaultGame.ini` left by an interrupted build.
- **Everything is injected** (`host`, `home`, `environ`, `py_version`, `engines`, `has_secret`), so a test can simulate a Mac, a Windows host or a missing keychain entry without touching the real machine.
- Optional features (Epic, App Store) report `na` until the user starts filling them in. Once any field exists, the Doctor checks the rest, so a half-finished config is flagged but an unused store is not nagged about.
- Relative paths in `[appstore]` are resolved against the project root, the same way the CLI does it, so the Doctor and the CLI agree.

**Limits of the design:** the Doctor reads state and offers fixes, but it only writes config values. It cannot create certificates, accounts or app ids, and it does not write environment variables for the user (it prints the lines to copy).

## 5. Tests

Run on 2026-10-27. Tests A and B use the real **D6scend** project and were read-only: I compared `.build_number`, `.version` and `DefaultGame.ini` before and after and they were unchanged. The rest used a throwaway fixture (a `.uproject`, `ProjectVersion=v1.2.0`, placeholder ids `0000000`) with the Doctor simulating a Mac host, an empty environment and no keychain secrets.

### Test A (normal use, D6scend): Doctor on the real project, then a Steam dry run

- **Input:** D6scend on my Mac: three Steam apps, an `[epic]` target, an `[appstore]` target, `UE_5.7`, a cached Steam login, and the machine's real environment variables and keychain.
- **Expected:** every check passes and the summary is "ready", since this project is what the tool has been shipping with. A dry-run upload to the demo app prints the right app, depot and version without uploading.
- **Actual:** all 11 checks passed and the summary was **ready**. Highlights: RunUAT found under `UE_5.7`; `steamcmd` found; the Steam user is cached in `config.vdf`; Steam apps `main`, `demo` and `playtest` all have a Mac depot; the Epic row found BuildPatchTool and the client secret; the Mac App Store row found the provisioning profile and the API key; `ProjectVersion v3.2.0`. The command `uetool upload --app demo --platform mac --dry-run` printed `demo app 5466760, depot 5466763, v3.2.0.84` followed by the `steamcmd +run_app_build` line with no password in it.
- **Side effect to note:** the dry run still renders the Steam build scripts into `D6scend/.uetool/steam_build/demo`. That folder is generated output, not source.
- **Not covered:** this did not run a real upload. A full `release` of D6scend to Steam was done earlier outside this write-up.

### Test B (boundary, D6scend): a store target with several apps and no choice

- **Input:** `uetool upload --dry-run` on D6scend, which has three Steam apps and no `--app`.
- **Expected:** refused rather than guessing which app to upload to.
- **Actual:** `Several Steam apps are configured; pick one with --app {main,demo,playtest}.` The UI blocks the same case before launch ("Several Steam apps are configured: choose which one to upload to").

### Test C (first-run experience): Doctor on a fresh project, then after fixing it

I could not use D6scend for this because it is already fully configured, so I used the fixture. This is the case the Doctor exists for.

- **Input:** the fixture above, with no engine path, no steamcmd, no Steam user and no Apple fields set.
- **Expected:** the Doctor reports each gap with the right status, offers the right fix, and says "needs setup". Items that depend on a failed item are `na`. Optional stores are `na`.
- **Actual:**

```
pass  Python 3.11+             Running 3.14.7
pass  Single .uproject         Fake.uproject
fix   Unreal Engine root       Not set. Detected UE_5.7 ...            [Use UE_5.7]
fail  steamcmd                 UETOOL_STEAM_SDK is not set ...         [Locate…]
fix   Steam user               Set the dedicated build account ...    [Open Config]
na    Steam login cached       Needs a Steam user and a working steamcmd first.
fix   Steam apps               No Steam app configured ...             [Open Config]
fix   Apple notarization       Missing: Apple ID, Team ID, Signing identity, app-specific password.
na    Epic Games Store         No [epic] target configured (optional).
na    Mac App Store            No [appstore] target configured (optional).
pass  DefaultGame.ini clean    ProjectVersion v1.2.0
-> needs setup
```

This matched the expectation. After I changed the placeholder `app_id` to a real value, the "Steam apps" row changed from "no app configured" to "depot_mac_id still unset or a 0000… placeholder for: main", so each fix moved the checklist forward. I did not drive the UI buttons for this run, only the Doctor function the Setup tab calls, and I did not take a fixture all the way to "ready".

### Test D (boundary): a half-finished build leaves the project dirty

- **Input:** the same fixture with `ProjectVersion=v1.2.0.7` in `DefaultGame.ini`, which is what an interrupted build leaves behind (the build stamps a 4-part version for the cook and restores the 3-part one afterwards).
- **Expected:** a hard failure with a Restore action.
- **Actual:**

```
fail  DefaultGame.ini clean    ProjectVersion is v1.2.0.7: a build was interrupted before the version was restored. Commit nothing ...   [Restore]
```

The unit tests cover the other boundaries: a `0000…` placeholder id, a half-filled `[epic]` or `[appstore]`, a provisioning profile or `.p8` key that does not exist, the legacy flat `[steam]` layout, and a Steam user name that is only a substring of another cached account.

### Test E (invalid input): combinations the form and CLI should refuse

| Input | Expected | Actual |
|---|---|---|
| UI: `bump` with Dry run | blocked before launch | Two errors listed: "A dry run still bumps .build_number…" and "bump has no dry-run mode". |
| UI: `release --platform mac --store appstore` on a Windows host | blocked | Errors: "Mac App Store publishing needs macOS" and "Notarization needs macOS". |
| UI: `release --clean` | confirmation | The clean warning is produced and not blocking. |
| CLI: `release --platform linux` | refused | argparse error `invalid choice: 'linux' (choose from 'win', 'mac')`, exit code 2. |
| CLI: `upload --store appstore --platform win` with no `[appstore]` (fixture) | refused | `No [appstore] target configured. Add bundle_id / team_id / …`, exit code 1. |
| CLI, D6scend: `upload --store appstore --platform win --dry-run` | refused | `Mac App Store publishing is mac-only; use --platform mac.` |
| CLI: `release` with only a placeholder Steam id | refused before building | `No Steam app configured. Add a [steam.main] …`, exit code 1. |

All matched the expectation.

### Test F (a finding, not a pass): `--dry-run` is not side-effect-free

- **Input:** `uetool bump --dry-run` on the fixture, which had no `.build_number`.
- **Expected:** nothing changes.
- **Actual:** it printed `Version: v1.2.0.1` and created `.build_number` containing `1`. A later `release --dry-run` incremented it again to 2. The bump step ignores `--dry-run`.
- **Consequence:** this is why the UI blocks dry runs that bump and why its Dry run button adds `--no-bump`. The root cause in the CLI is still unfixed.

### Test G: automated suite

`python -m pytest` gives **126 passed**, but only when `UETOOL_EPIC_SDK` is unset. On my machine that variable is set (it points to a real BuildPatchTool), and it made `test_epic.py::test_upload_builds_bpt_command_win` fail, because the test expects the bare command name `BuildPatchTool` and gets the full path. Run unset, the whole suite passes (`env -u UETOOL_EPIC_SDK python -m pytest -q`). The test leaks the developer's environment, which is a test-isolation bug, not a product bug.

### Test not reproduced

I wanted to confirm that the CLI refuses `release --platform mac --custom-config <layer>`. My fixture stopped earlier, at "Engine path not set", so I did not observe that refusal. The UI also currently allows `release` with a custom config (`test_validate_release_custom_config_allowed`), so an older note about that being blocked no longer applies.

## 6. Known limitations and unsupported inputs

**Not tested:**
- A full fresh-project setup through the UI end to end.
- Cancel during a real cook with the `DefaultGame.ini` restore. Only a stand-in process is tested.
- Windows. The Windows code paths are covered only by injected-host unit tests.
- The Epic and App Store uploads against the live services. The Mac App Store path is covered by unit tests and dry-run output, and I did not verify it against App Store Connect in this write-up.

**Product limits:**
- Uploading is not publishing. Steam, Epic and App Store Connect each need a manual "set live" or "submit for review" step. The tool prints a banner and the URL.
- The Doctor cannot create certificates, accounts or app ids, and it does not write environment variables.
- The History tab is read-only, and there are no saved presets.
- Mac App Store and notarization need macOS and Apple certificates. Linux hosts are not supported as build hosts.
- The UI shells out to the CLI, so every CLI quirk (including the dry-run bump) is inherited, and the UI cannot report progress finer than the log text.

**What happens with unsupported input:**

| Input | Result |
|---|---|
| Platform other than `win` or `mac` | The CLI rejects it with exit code 2. The form only offers the two values. |
| macOS-only step on a non-Mac host | The UI blocks Run with a message, and the CLI exits with a message. |
| Missing or placeholder store config | The Doctor shows a fix row, the UI blocks that store, and the CLI exits with 1 before any build. |
| Old flat `[steam] app_id` layout | The Doctor shows a failure and the CLI refuses it. |
| Several `.uproject` files in the folder | The Doctor fails the project check until one is pinned in `[project] name`. |
| Hand-edited config with comments | Preserved, because edits go through `tomlkit`. |

## 7. Reflection

**Changes in direction.**
- The project began as a non-functional mockup (`ui/mockup.py`), which I kept for reference. The real app replaced it.
- Choosing to run the CLI as a subprocess instead of refactoring it was the decision that kept the scope small.
- The scope also grew past the original plan: it started as Steam only, then added a per-run Steam app choice (main, demo, playtest), then Epic Games Store, then the Mac App Store, and each store needed its own Doctor row and Build tab validation.
- I also removed ArcWare and pixel-streaming references from the code, and added a `uetool ui` launcher.
- Some things I planned did not get built: presets, the stage-progress tracker, and writing environment variables for the user.

**What I learned.**
- A "dry run" button is a promise. Testing it showed the CLI did not keep that promise, and the UI had to compensate.
- Dependency-aware checks (`na` instead of a second failure) make a checklist much easier to read than a flat list of errors.
- Injecting the host, home folder and environment made the Doctor easy to test, and the one test that did not isolate the environment is the one that failed on my machine.
- Paths need one rule everywhere: the CLI and the Doctor both resolve relative `[appstore]` paths against the project root now, after the two disagreed.
- Python versions differ on annotation handling: the UI failed at startup on Python older than 3.14 until I deferred annotations in `configstore`.

**What I would improve next.**
1. Make `--dry-run` genuinely side-effect-free in the CLI, then drop the UI workaround.
2. Make `test_epic.py` clear `UETOOL_EPIC_SDK` so it passes on any machine.
3. Test a brand-new project through the UI, and Cancel during a real cook.
4. Verify on Windows.
5. Add saved presets and a stage-progress tracker, and let the Doctor write the environment variables.
