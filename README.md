# FreezeScope

**1.9.0 · Flight recorder** — Start recording once. Mark a slowdown with Ctrl+Shift+F8 or the button on the diagnostics page. Open Episodes to review the minute before and 20 seconds after an incident. The next launch checks interrupted sessions automatically. Pin a report to keep it through log rotation. The local episodes.db file includes process names and timestamps. Keep it private.

Windows registers the shortcut while recording when available. On Linux it works in the main window. To use it globally, assign `freezescope --mark` in your desktop settings. See [retention, detection thresholds and limitations](PLATFORMS.md).

Windows x64 · Debian · Ubuntu · CachyOS. [Installation, platform differences and rollback](PLATFORMS.md). The Windows-specific sections below describe the Tk client.

[Русский](README.ru.md) · [MIT](LICENSE) · [Changelog](CHANGELOG.md) · [@nikivle](https://github.com/nikivle)

![Windows](https://img.shields.io/badge/Windows-10%20%7C%2011%20x64-245fba) ![Version](https://img.shields.io/github/v/release/nikivle/freezescope?color=267558) ![MIT](https://img.shields.io/badge/license-MIT-5747a8) [![FreezeScope build and release](https://github.com/nikivle/freezescope/actions/workflows/windows.yml/badge.svg?branch=main)](https://github.com/nikivle/freezescope/actions/workflows/windows.yml) [![Downloads](https://img.shields.io/github/downloads/nikivle/freezescope/total)](https://github.com/nikivle/freezescope/releases)

When the desktop starts responding again, Task Manager may already look normal. FreezeScope records local Windows activity so you can revisit the minute when a window stopped responding. The interface is in Russian.

**[Download the latest Windows x64 build](https://github.com/nikivle/freezescope/releases/latest)** · Select the file ending in `-win-x64.zip`.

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

## Start with the diagnosis page

[Dark theme preview](images/diagnosis-dark.png)

Under **Настройки → Тема оформления**, FreezeScope follows the Windows app theme by default. Choose Светлая (light) or Тёмная (dark) to override it locally. Changes take effect without restarting.

Choose **Последнее зависание** to look for repeated foreground or taskbar timeouts in the open archive. Alternatively, pick a date and enter the local time. Compare both response strips, read the suggested next check and open **Подробности** for metrics. Press F1 for help on any page. The display uses recorded data. Select **Обновить** to include recent samples.

![Diagnosis on synthetic samples](images/diagnosis.png)

## Incident view

Double-click an incident, click the chart or enter a local time within the selected hour. After a hard shutdown, choose **Конец записи** in the final hour of the previous session. This centers the view on the last available heartbeat or metric sample.

![Example incident](images/incident.png)

The baseline is the median from −60 to −10 seconds. Peaks and response checks use −10 to +20 seconds. Missing data can limit the comparison. **Сводка без имён • TXT** exports relative times, anonymous process labels, numeric event IDs and measurements. Review the file before sharing. Full hourly reports may contain identifying details.

## Coverage and limits

- Windows counters and event logs, per-process snapshots, disk latency, network counters and GPU engines. Sampling can miss short events. A hard shutdown may lose recent samples or leave no dump.
- NVIDIA, AMD and Intel via Windows WDDM. Additional readings depend on the driver and hardware. Tested on an RTX 3070, with synthetic tests for AMD and Intel.
- Reads available Windows and application dump headers locally. Optional stack analysis requires Microsoft CDB and trusted input. A module named in a dump may simply have reported the error.
- Logs stay under `%LOCALAPPDATA%\FreezeScope\Logs`. Default rotation targets 14 days or about 1 GiB. External archives are read-only. **Keep dumps private.** Redact paths, application names and Windows messages before sharing any report.

## Build and test

Use Windows x64, Python 3.11 x64 with Tcl/Tk and PowerShell. Run from the repository root.

```powershell
python -m unittest
.\build.ps1
```

The script installs PyInstaller in a virtual environment and writes a portable ZIP to the sibling `FreezeScope-build` directory. See the [Russian manual](README.ru.md) for collection intervals and debugger setup.

[Report an issue](https://github.com/nikivle/freezescope/issues) with your Windows version, display scaling and steps to reproduce. Please omit raw logs and dumps.

## Publishing a release

Increase VERSION in version.py, add a matching CHANGELOG.md section and update all four platforms. Run `python publish.py TESTED_RELEASE_DIRECTORY` on a clean main with GitHub CLI configured to stage verified packages and push the commit.

A version increase on main triggers builds, tests, asset download and checksum verification, then automatic tagging and publication. Without a staged draft, Actions uses the CI build. Pull requests, other branches and unchanged versions only run checks. No manual tag is required.

Select Actions → FreezeScope build and release → Run workflow on main with rehearsal enabled to verify a temporary draft without publishing.
