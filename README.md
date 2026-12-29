# FreezeScope for Windows

[Русский](README.ru.md) · [MIT](LICENSE) · [Changelog](CHANGELOG.md) · [@nikivle](https://github.com/nikivle)

![Windows](https://img.shields.io/badge/Windows-10%20%7C%2011%20x64-245fba) ![Version](https://img.shields.io/badge/version-1.2.0-267558) ![MIT](https://img.shields.io/badge/license-MIT-5747a8) [![Downloads](https://img.shields.io/github/downloads/nikivle/freezescope/total)](https://github.com/nikivle/freezescope/releases)

When the desktop starts responding again, Task Manager may already look normal. FreezeScope records local Windows activity so you can revisit the minute when a window stopped responding. The interface is in Russian.

**[Download FreezeScope 1.2.0 for Windows x64](https://github.com/nikivle/freezescope/releases/download/v1.2.0/FreezeScope-1.2.0-win-x64.zip)** · [Release notes and checksums](https://github.com/nikivle/freezescope/releases/latest)

Portable beta. Extract the entire ZIP, keep `_internal` next to `FreezeScope.exe` and run the EXE. No Python installation required. The executable is unsigned. Compare the ZIP's SHA-256 with `SHA256SUMS.txt` before extracting.

## Investigate a freeze

1. Select **Начать запись** before the next freeze. Allow 2 GiB of free space. Closing the window leaves recording active. Optional sign-in startup is under **Настройки**.
2. Note the local time of the slowdown. After recovery, open **Архив и анализ** and pick the hour or **Весь архив**. Check both hours for incidents near the hour boundary.
3. Open **Журналы**. Search by time or process and compare foreground window checks with taskbar response, CPU, working set, disk and GPU activity.
4. Use **Остановить** to stop the collector and disable sign-in startup. Stop recording before moving or removing the folder.

### Example session

Five foreground checks timed out while the taskbar responded in 0–2 ms. Investigate that process first. A growing working set alone cannot establish a leak. All six screenshots use synthetic data.

<p>
  <a href="images/overview.png"><img src="images/overview.png" width="48%" alt="Overview"></a>
  <a href="images/archive.png"><img src="images/archive.png" width="48%" alt="Archive and analysis"></a>
</p>
<p>
  <a href="images/logs.png"><img src="images/logs.png" width="48%" alt="Logs"></a>
  <a href="images/gpu.png"><img src="images/gpu.png" width="48%" alt="Graphics cards"></a>
</p>
<p>
  <a href="images/dumps.png"><img src="images/dumps.png" width="48%" alt="Crash dumps"></a>
  <a href="images/settings.png"><img src="images/settings.png" width="48%" alt="Settings"></a>
</p>

## Coverage and limits

- Windows counters and event logs, per-process snapshots, disk latency, network counters and GPU engines. Sampling can miss short events. A hard shutdown may lose recent samples or leave no dump.
- NVIDIA, AMD and Intel via Windows WDDM. Additional readings depend on the driver and hardware. Tested on an RTX 3070, with synthetic tests for AMD and Intel.
- Reads available Windows and application dump headers locally. Optional stack analysis requires Microsoft CDB and trusted input. A module named in a dump may simply have reported the error.
- Logs stay under `%LOCALAPPDATA%\FreezeScope\Logs`. Rotation targets 14 days or about 1 GiB. External archives are read-only. **Keep dumps private.** Redact paths, application names and Windows messages before sharing any report.

## Build and test

Use Windows x64, Python 3.11 x64 with Tcl/Tk and PowerShell. Run from the repository root.

```powershell
python -m unittest
.\build.ps1
```

The script installs PyInstaller in a virtual environment and writes a portable ZIP to the sibling `FreezeScope-build` directory. See the [Russian manual](README.ru.md) for collection intervals and debugger setup.

[Report an issue](https://github.com/nikivle/freezescope/issues) with your Windows version, display scaling and steps to reproduce. Please omit raw logs and dumps.
