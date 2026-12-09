<div align="center">
  <h1>Nightreign Overlay Helper · Fz3568 fork</h1>
  <p>A desktop overlay for ELDEN RING NIGHTREIGN: timers, map details, shop charts, HP markers and co-op status, starting together with the game.</p>
  <p><a href="#getting-the-app">Get the Windows app</a> · <a href="README.md">中文版</a> · <a href="https://github.com/NeuraXmy/nightreign-overlay-helper">Upstream repository</a></p>
</div>

This repository is a fork of [NeuraXmy/nightreign-overlay-helper](https://github.com/NeuraXmy/nightreign-overlay-helper). It is currently based on upstream **v1.0.7** and adds a shop guide, launching with the game, quick toggles and performance work on top (see [What this fork adds](#what-this-fork-adds)). **Upstream releases do not include these additions.**

The upstream project was developed and translated with assistance from **GPT-6.1-Sol**; this fork's additions were developed with assistance from **Claude**.

## What this fork adds

- **Shop Guide**: while a merchant's shop menu is open, the Deep of Night shop chart appears (use the last three weapons of the regular shop to find the shop number). When Map Information has recognized the Great Hollow, the Great Hollow golden-weapon chart appears as well. Both hide when the menu closes. The shop menu is recognized from the menu icon and title in the top-left corner, recorded once from your own game while the shop is open, so it works with any game language and resolution. A shortcut shows the charts manually, and a preview lets you drag and scale them.
- **Launch automatically with Nightreign**: when enabled in settings, Windows Task Scheduler starts the app elevated at logon (no UAC prompt). It waits quietly in the tray for the game.
- **Work only while the game runs** (on by default): while the game is not running, every overlay is hidden and screenshots, audio capture, recognition and shortcuts are paused, so the app uses almost no resources. Everything resumes when the game launches, and map recognition and the circle timer start over without any manual step. Tray notifications can announce the game starting and closing.
- **Quick toggles** in the tray menu, every overlay's right-click menu, **General → Quick toggles** and as global shortcuts:
  - Map recognition (seed finder): turning it off only hides the map overlay. The map is still recognized in the background, which the Shop Guide needs for the Great Hollow chart. The home page switch disables it completely.
  - Circle timer: turns the timer on or off.
- **Performance**: about half the CPU per frame, idle timer wake-ups cut from about 60 to about 1 per second, and the audio capture helper no longer restarts every second while the game is closed, so waiting in the tray costs almost nothing. Method and numbers: [in-process benchmark record](docs/development/experiments/runtime-benchmark-2026-12-03.md) (Chinese).
- **Stricter game detection**: only windows owned by `nightreign.exe` count as the game; a browser tab or Steam page with the same title does not.

## All features

- **Circle Timer**: recognizes the DAY I / DAY II / DAY III banner or the sound that plays when it appears (so days still advance when the map or inventory hides the banner), then shows a circle countdown in the overlay. You can also start timing manually with shortcuts.
- **Rain Exposure Timer**: checks the HP bar color. When the rain exposure color appears, a countdown shows the time before heavy damage begins; it stops when the normal color returns.
- **Ultimate Art Timer**: shows the remaining active duration when you press the in-game Ultimate Art key and the Art icon lights up. Supports Duchess, Recluse, Executor, Revenant and Scholar.
- **Status Buildup Timer**: detects status buildup meters and displays the attack power stacks from the Dreglord relic effect and the countdown to the next check.
- **Map Information**: recognizes Shifting Earth terrain, the Nightlord portrait and point-of-interest types to narrow down the map seed and show detailed location information. Supports all maps, including DLC, and events that hide the Nightlord or map details. Some cases need manual filtering. The game keeps focus while you use the map buttons or manual filters.
- **Shop Guide**: see above.
- **HP Threshold Markers**: detects HP bar length and shows reference lines for effects that activate below maximum HP or at low HP.
- **Crosshair**: a click-through crosshair at the center of the game with adjustable size and opacity, for aiming without lock-on.
- **Local time**: the main overlay can show your local time.
- **Co-op Status**: shows your Steam teammates' names, ping, connection stability and public playtime. Click a name to open its profile in Steam.
- **Post-game Commendations**: a separate page and time-limited window. Click a name to open its profile, or use the commendation button to send a custom comment. Includes seven-day duplicate protection and safeguards for uncertain results.
- **Voice Notifications**: voice notifications can be configured for several features.
- **CPU core assignment**: on hybrid CPUs the helper can use only efficiency cores.
- The app also includes entertainment features, such as automatically playing audio when a teammate is downed.

## Getting the app

This fork has no releases yet. Get a Windows build either way:

- **GitHub Actions**: on this repository's Actions page, run the **Build Windows ZIP** workflow manually and download the ZIP it produces (kept for 30 days).
- **Local build**: run `build.bat` as described under [Windows Build](#windows-build); the app is created in `dist/nightreign-overlay-helper/`.

Builds from the upstream Releases page do not contain this fork's additions.

## Usage

1. Fully extract the app. Keep `_internal/`, `bin/`, `third-party/` and all other bundled files alongside the EXE; do not move the EXE on its own. Python and .NET runtimes are included; no separate installation is needed.
2. Run `nightreign-overlay-helper.exe` and approve the administrator prompt. Sign in to Steam before using Co-op Status. When the main window first opens, run the capture method detection it offers: the DirectX-based methods use far fewer resources than the default compatibility mode, especially with several monitors.
3. Set the game to windowed or borderless windowed mode. On Windows, regions without manual calibration use automatic defaults for a 16:9 game window; saved manual regions take priority. Follow each feature's **Tutorial** tab to select the game language, configure shortcuts and adjust regions when needed.
4. To start with the game, enable **Settings → Startup and game detection → Launch automatically with Nightreign**. It takes effect at your next Windows logon.
5. Before using the Shop Guide, open a merchant's shop menu in game, bind **Record the shop menu** on the Shop Guide page and press it (or click **Record in 5 s** and switch back to the game).
6. Right-click or left-double-click an overlay, or right-click the system tray icon, to open the menu: open the main window and toggle map recognition and the circle timer there. Closing the main window hides the app to the tray; choose **Quit** from the menu to exit completely. The circle timer uses image and audio detection by default; check **Settings → Audio capture** to see whether game audio is being captured.

Overlays only appear while the game runs, so move them with the game running and the main window open. Display mode, opacity and other options are available in General Settings.

**Update checks**: the About page's update check still follows upstream releases. Installing an upstream build removes this fork's additions; update this fork by rebuilding it or downloading a new Actions build. Settings stored in your user directory are kept across versions.

### Recognition and Issue Reports

- If recognition fails, check that the calibrated region is accurate and no other window covers it.
- Automatic regions follow the position and size of a 16:9 game window. Check and recalibrate manual regions after changing monitors, resolution, display scaling or window position.
- If the Shop Guide misses the shop or shows up in other menus, watch the live match score on the Shop Guide page, then record again or adjust **Shop menu match threshold**.
- Export a diagnostic ZIP with **About → Report**. Please do not report problems with this fork's additions to the upstream repository.

## Running from Source

### Requirements

- Python 3.11 or later. Windows is the primary supported platform.
- macOS is for development and debugging only. Co-op Status uses simulated data, game window detection is unavailable, and launching with the game is not supported.
- Screen capture on macOS requires Screen Recording permission. If transparent overlays display incorrectly, select **Standard window** in General Settings.

### Installation and Startup

Run these commands from the repository root. We recommend `uv` to install dependencies from `uv.lock`:

```bash
uv sync --locked --dev
uv run python main.py
```

You can also use a standard `venv`. On Windows PowerShell:

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -e . pytest ruff
.venv\Scripts\python.exe main.py
```

On macOS:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e . pytest ruff
.venv/bin/python main.py
```

Once installed, you can also run `nightreign-overlay-helper` from an activated virtual environment. To use Co-op Status from source on Windows, build the helper program separately; see the [Co-op Status documentation](docs/features/p2p.md) (Chinese).

### Verification

```bash
uv run pytest -q
uv run ruff check .
uv run ruff format --check .
```

Compare performance changes with the in-process benchmark (it takes no screenshots and installs no keyboard or mouse hooks); see the [testing strategy](docs/development/testing/README.md#进程内稳态开销基准) (Chinese):

```bash
QT_QPA_PLATFORM=offscreen uv run python tools/benchmark_runtime.py --images <screenshot folder>
```

### Windows Build

Install `uv`, the .NET 8 SDK and the Visual Studio 2022 C++ Build Tools (with the Windows SDK) on Windows x64, then run `build.bat`. The script uses Python 3.13 and locked dependencies to create a complete release folder, including the DirectX capture detection component.

See the [release guide](docs/development/releases/README.md) (Chinese) for build steps, GitHub Actions ZIP downloads and release acceptance requirements.

## Project Documentation

The [documentation index](docs/INDEX.md) covers the project overview, architecture, features, usage and development. Technical documents are primarily in Chinese; localized feature tutorials are available in the app.

- Understand the project: [Overview](docs/overview.md), [Architecture](docs/architecture/README.md).
- Explore features: [Feature documentation](docs/features/README.md), in-app tutorials; this fork's additions are described in [Shop Guide](docs/features/shop-guide.md) and [Startup and game detection](docs/features/game-detection.md).
- Troubleshoot issues: [Usage and diagnostic guides](docs/guides/README.md).
- Develop and release: [Development guidelines](docs/development/contributing.md), [Testing strategy](docs/development/testing/README.md), [Windows builds and releases](docs/development/releases/README.md).

## Safety Statement

This is a standalone application, not a game mod or plugin. Recognition relies primarily on analysis of game screenshots and audio. It does not read or write game process memory, modify game data or files, inject code, or change game logic. It reads Steam P2P network packets solely to measure latency, without intercepting or modifying game information. To tell whether the game is running it only queries window titles and process file names. **Launch automatically with Nightreign** creates one Windows scheduled task (`NightreignOverlayHelper Autostart`) only while it is enabled, and removes it when turned off.

Given how it currently operates, this tool is generally not expected to trigger anti-cheat detection and can be used normally in official online multiplayer. However, any third-party software carries potential risks, and there is no guarantee that anti-cheat systems will never flag it. Please assess these risks yourself and use the tool at your own risk.

## Acknowledgments

- [NeuraXmy](https://github.com/NeuraXmy): author of the upstream project.
- [Fuwish](https://github.com/Fuwishx): extracted map data.
- [雀煊](https://space.bilibili.com/391379672): shared Great Hollow crystal layouts.
- Steam community players: the original Deep of Night shop chart and Great Hollow golden-weapon chart (upscaled and bundled by this fork).
- [SteamP2PInfo](https://github.com/tremwil/SteamP2PInfo): approach to P2P connection queries and ETW latency measurement.
- [PyQt-Fluent-Widgets](https://github.com/zhiyiYo/PyQt-Fluent-Widgets/): Fluent Design UI components.

## License

Licensed, including this fork's changes, under [AGPL-3.0-only](LICENSE). Use, modification and redistribution, including commercial use, are permitted under the license, WITHOUT ANY WARRANTY. When distributing builds of this fork, also provide the matching source from this repository.

Third-party components retain their own licenses: MIT for SteamP2PInfo, LGPLv3 for MaaWin32Screencap (including fixes ahead of upstream; see the notices), and GPLv3 for PyQt6-Fluent-Widgets and PyQt6. See the [third-party notices](src/nightreign_overlay/resources/licenses/THIRD-PARTY-NOTICES.md) and [corresponding source and build instructions](src/nightreign_overlay/resources/licenses/SOURCE.md) for full texts and details.

Windows runtime folders include `licenses/`, `third-party/` and `SOURCE.md`; `build.bat` also produces the matching source ZIP. Preserve the complete runtime folder and provide access to the matching source when redistributing. License texts are also available offline under **About → Licenses and source**.
