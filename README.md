# RaksToolKit

**A Windows maintenance, system monitoring, and gaming utility built with Python.**

RaksToolKit is an open-source Windows desktop application that brings practical system tools into one graphical interface. It provides live monitoring, maintenance, hardware diagnostics, a system health overview, Windows event log viewing, local report exports, gaming utilities, software update checks, an integrated self-updater, and privacy-conscious display options. Download the portable Windows build to use it without installing Python.


## Download for Windows

**[Download the latest stable RaksToolKit release for Windows x64](https://github.com/Rakinos89/RaksToolKit/releases/latest)**

Under **Assets**, download the versioned `RaksToolKit-vX.Y.Z-Windows-x64.zip` and its matching `.sha256.txt` checksum file. Verify the archive, extract it, and run `RaksToolKit.exe` from the extracted `RaksToolKit` folder. Keep the `_internal` folder beside the executable.

**No separate Python installation or IDE required.**

See [Download and Run](#download-and-run-windows) for installation and security notes.


## Features

The overview below describes the v1.3.0 feature set. See GitHub Releases for the current published version.

### System Dashboard
- Live CPU, RAM, and C: drive usage monitoring
- CPU model, physical and logical core counts, CPU frequency, total and available memory, and Windows version
- Rolling 60-second graphs for CPU utilization, RAM usage, and C: drive capacity usage
- Mounted storage volume overview with filesystem, used and free capacity, and usage bars
- Improved CPU sampling and optimized monitoring refresh intervals
- Privacy-aware display of the computer name

### System Health (v1.3.0)
- Read-only overview of selected Windows health indicators, with OK, attention, informational, and unknown states
- Reported physical drive health and Windows system drive free space
- Critical System and Application events in the last 24 hours
- Cached WinGet update count from the last successful check, when available
- Windows uptime, firmware boot mode, Secure Boot, and TPM status
- Clear handling of missing permissions, incomplete results, and unavailable readings

This overview does not run repairs, perform a comprehensive security scan, or certify that a PC is healthy. It only summarizes the selected indicators. A WinGet check can be initiated separately from Maintenance; the health scan does not install updates.

### System Diagnostics (v1.3.0)
- Read-only Windows edition, build, architecture, and last boot information
- System manufacturer and model, motherboard, BIOS, and UEFI/legacy boot mode
- CPU details, installed RAM modules and speeds, GPU models, and driver versions
- Secure Boot and TPM status where available
- Partial results remain usable when a section cannot be collected
- Refresh manually without changing Windows settings

### Local System Reports (v1.3.0)
- Export system diagnostics, physical drive details, and the System Health overview as TXT or JSON from Diagnostics
- Save reports locally to a user-selected destination
- Privacy filtering enabled by default; global Privacy Mode cannot be disabled by an export option
- Explicit report field allowlist excludes dedicated serial number, account name, network address, raw command output, and disk identifier fields
- Useful for troubleshooting and support; hardware details remain visible, so review reports before sharing

### Windows Event Viewer (v1.3.0)
- Read-only access to the Windows System and Application event logs
- Filter by log, severity, and time range (one hour to 30 days), with result limits of 50, 100, 250, or 500 events
- Paginated results with UTC timestamps, event IDs, sources, severity, and available messages
- Clear notices for truncated results, unavailable logs, and partial queries
- Export the currently loaded matching results as TXT or JSON
- Privacy Mode hides event message content. Including messages in an export requires explicit opt-in and a compatible non-private query

Event messages and sources can contain identifying or sensitive details. Review any export before sharing it. RaksToolKit does not clear or modify the Windows event logs.

### Storage & Disk Health (introduced in v1.2.0)
- Read-only physical drive detection, model, capacity, media type, and connection type
- Reported health and operational status
- Temperature, reported maximum temperature, wear, power-on hours, and read/write error counters where available
- Manual refresh and graceful handling of missing metrics or insufficient permissions
- Extended reliability metrics may require administrator privileges and depend on the drive, controller, and driver
- Reported health is not a guarantee against drive failure

### Windows Maintenance
- DISM RestoreHealth and System File Checker (SFC)
- DNS cache flushing
- Administrator privilege detection and a single sidebar Restart as Admin action, visible only when running as a standard user
- Background execution with task output and error handling

### Smart Cleanup
- Scan user and Windows temporary folders for files older than 24 hours
- Preview eligible files and estimated space using Scan or Dry Run
- Confirm before deletion; skip inaccessible files and symbolic links

### Software Updates
- Check for available application upgrades using Windows Package Manager (`winget`)
- Review detected applications and their installed and available versions
- Update all detected packages or select individual packages to update
- Review command output and completion status
- Invalidate old package lists and cached health counts when upgrades start; run Check for Updates again to refresh the results
- Some packages may require administrator privileges or user interaction
- Handle winget source agreements with user consent

### RaksToolKit Self-Updater (introduced in v1.2.0)
- Check the official GitHub repository for newer stable releases from Settings
- Download updates with progress feedback and SHA-256 checksum verification
- Validate and stage update archives before installation
- Install updates using a bundled standalone updater with backup and rollback mechanisms
- Automatically restart the application after successful installation
- Preserve user preferences during updates
- Prevent downgrades when the installed version is newer than the latest stable release

The updater is included in supported portable builds starting with v1.2.0. Users of earlier versions without the self-updater must first download and extract a supported release manually. Keep the entire application folder intact and ensure it is writable before installing an update.

### Gaming & Performance
- NVIDIA GPU monitoring via `nvidia-smi`, including utilization, temperature, VRAM, clocks, and power where available
- AMD GPU monitoring through optional ADLX bindings, with available metrics depending on GPU and driver
- Automatic GPU metric refresh on the Gaming page, with GPU identity cached separately from live metrics
- Scrollable dashboard with GPU metric cards and usage bars
- Detection of selected running game processes
- Windows power plan management and TCP connection latency testing
- Normalized GPU metric display with graceful fallback for unsupported values

**GPU testing status:** NVIDIA monitoring has been verified on NVIDIA hardware. AMD monitoring passes mocked automated tests but has **not yet been verified on an actual AMD GPU**. AMD metric availability and packaging behavior may vary by driver and hardware.

### Network Overview
- Display network adapter information and connection details
- Handle disconnected adapters and missing information gracefully
- Respect supported Privacy Mode masking for displayed network information

### Privacy Mode
- Settings toggle to mask supported computer name, username, and IPv4 text displayed in the app
- Preference persists between restarts
- Global Privacy Mode also applies to system and event report exports; event message content is hidden when Privacy Mode is on
- Display masking and report filtering are not complete anonymization; logs and external applications are not automatically redacted

### Activity Logging
- Persistent local maintenance activity history
- Task results and error reporting
- AppData storage under the RaksToolKit application name, with migration of supported older WinToolKit data

### Appearance & Interface
- More consistent button appearance when navigating between pages and maintenance tabs
- Clearer software update selection and completion feedback
- Ten selectable accent colors with persistent preferences
- Accent-aware live graphs and interface controls
- Compact window layout and centralized administrator elevation control; smaller-display compatibility is still being reviewed

### Reliability & Performance (v1.3.0)
- Bounded UI event processing to yield between batches of worker results and maintenance output
- Recovery and local error reporting when individual UI event handlers fail
- Guards against normal application shutdown while maintenance tasks, report exports, health scans, or update preparation are active
- GPU adapter identity cached for 60 seconds with a shorter retry after unavailable or unrecognized detection; live vendor metrics remain fresh on each sample
- Refresh Now can force adapter identification when no Gaming worker is active

## Requirements
- Windows 10 or Windows 11 (64-bit)
- For source-code use only: Python 3.14 is the tested development and CI version; install dependencies in `requirements.txt`
- NVIDIA GPU metrics require a compatible NVIDIA driver and `nvidia-smi`
- AMD GPU metrics require compatible AMD hardware, drivers, and ADLX support; unsupported metrics may show as unavailable
- Software Updates requires Windows Package Manager (`winget`) for update checks and installations

Some maintenance and update operations require administrator privileges. Extended disk reliability metrics may also require elevation. Missing hardware metrics are displayed as unavailable rather than assumed to be zero.

## Screenshots

The screenshots below are from v1.2.0 and illustrate the existing interface. The v1.3.0 navigation includes System Health, Diagnostics, Event Viewer, and the centralized administrator action.

### Dashboard
![RaksToolKit Dashboard](assets/screenshots/rakstoolkit_dashboard.png)

### Storage
![Storage and Disk Health](assets/screenshots/rakstoolkit_storage.png)

### Maintenance

**System Repair**

![System Repair](assets/screenshots/rakstoolkit_maintenance_system_repair.png)

**Smart Cleanup**

![Smart Cleanup](assets/screenshots/rakstoolkit_maintenance_smart_cleanup.png)

**Network Utilities**

![Maintenance Network](assets/screenshots/rakstoolkit_maintenance_network.png)

**Software Updates**

![Software Updates](assets/screenshots/rakstoolkit_maintenance_software_updates.png)

### Gaming
![Gaming and GPU Monitoring](assets/screenshots/rakstoolkit_gaming.png)

### Network Overview
![Network Overview](assets/screenshots/rakstoolkit_network.png)

### Settings
![Settings](assets/screenshots/rakstoolkit_settings.png)

### Activity History
![Activity History](assets/screenshots/rakstoolkit_activity.png)

## Download and Run (Windows)

1. Open the [latest published GitHub release](https://github.com/Rakinos89/RaksToolKit/releases/latest).
2. Download the portable Windows ZIP and its matching SHA-256 checksum file from **Assets**, not the automatically generated source-code archive.
3. Verify that the archive hash matches the checksum (example below).
4. Extract the entire ZIP to a dedicated, writable folder of your choice.
5. Open the extracted `RaksToolKit` folder and double-click `RaksToolKit.exe`. Keep the `_internal` folder alongside the executable.

To verify a downloaded ZIP in PowerShell, run the following in the download directory and replace the example filename with the exact downloaded version:

```powershell
$zip = ".\RaksToolKit-v1.3.0-Windows-x64.zip"
$expected = ((Get-Content "$zip.sha256.txt" -Raw).Trim() -split '\s+')[0]
$actual = (Get-FileHash $zip -Algorithm SHA256).Hash
$actual -eq $expected
```

Continue only if the result is `True`. The checksum detects a mismatch against the published file; it does not replace publisher authentication. Download both files from the official release.

The portable build does not require a separate Python installation. Some maintenance features request administrator privileges. Download only from the official repository; Windows may show a security warning for an unsigned executable.

## Installation from Source (Developers)

Clone the repository:

```powershell
git clone https://github.com/Rakinos89/RaksToolKit.git
cd RaksToolKit
```

Create a virtual environment:

```powershell
python -m venv .venv
```

Install dependencies without requiring PowerShell script activation:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Launch:

```powershell
.\.venv\Scripts\python.exe main.py
```

Run automated tests:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Some tests involving Windows symbolic links may be skipped when the required permissions are unavailable.

## Development Roadmap

| Version | Milestone | Status |
|---|---|---|
| v0.1–v0.3 | Dashboard and navigation | Complete |
| v0.4 | Windows repair tools | Complete |
| v0.5 | Smart Cleanup | Complete |
| v0.6 | Improved UI and activity logging | Complete |
| v0.7 | Gaming and performance tools | Complete |
| v0.8 | Extended NVIDIA monitoring, live Gaming dashboard, Privacy Mode, CPU identification | Complete |
| v0.9 | Portable Windows executable, application icon, distribution ZIP, refresh feedback | Complete |
| Pre-v1.0 | Documentation, license, automated testing, reliability and UI improvements | Complete |
| v1.0.0 | Stable release, RaksToolKit branding, and final packaging | Released |
| v1.1.0 | AMD GPU monitoring, Network overview, Software Updates, and UI improvements | Released |
| v1.2.0 | Expanded hardware monitoring, disk health, live graphs, ten accent colors, CPU sampling fixes, build version automation, and integrated self-updater | Released |
| v1.3.0 | System Health, diagnostics, reports, Event Viewer, centralized elevation, and runtime/performance hardening | Implemented |

## Building a Windows Release

From the repository root, on Windows with a configured `.venv` and PyInstaller installed:

```powershell
.\build.ps1
```

The script uses PyInstaller from the virtual environment, bundles the application icon, builds the main executable and standalone `RaksToolKitUpdater.exe`, places the updater in the application’s `_internal` folder, and writes the portable ZIP and a SHA-256 checksum into `dist`. It does not upload or publish a GitHub release. The icon must exist at `assets/icons/rakstoolkit.ico`.

**Before publishing a new version**, update the application version (the build script derives the ZIP version from it), build the ZIP, and test the extracted portable application on Windows. Publish both the matching portable ZIP and its `.sha256.txt` checksum as assets of the stable GitHub release so the self-updater can verify downloads. Never publish isolated UI test builds.

## Technology Stack
- **Python:** Application logic
- **CustomTkinter:** Desktop interface
- **psutil:** System and process monitoring
- **AMD ADLX bindings:** Optional AMD GPU monitoring
- **Windows utilities and winget:** Diagnostics, maintenance, and software updates
- **PyInstaller:** Windows portable build
- **Git & GitHub:** Version control, releases, and stable release detection

## Project Status & Validation

RaksToolKit is under active development. This README documents the v1.3.0 feature set. The latest published version and official portable package are listed on [GitHub Releases](https://github.com/Rakinos89/RaksToolKit/releases/latest).

The v1.3.0 development validation included:

- A regression suite of 395 tests, including diagnostics, reports, privacy, event query and export behavior, health checks, updater handling, GPU caching, and UI event recovery. Windows symbolic-link tests may be skipped depending on permissions.
- Windows x64 development build, ZIP checksum verification, extracted portable application smoke testing, administrator relaunch, and an isolated local upgrade from the v1.2.0 portable package to v1.3.0-dev with executable replacement, retained backup verification, and automatic restart.
- Short manual performance testing on one Intel Core i9-9900K / NVIDIA RTX 2080 SUPER Windows system. The application process was observed at roughly 34–40 MB RAM and 0.1% idle Dashboard CPU in Task Manager. These point-in-time measurements are not benchmarks or guarantees, do not include all subprocess resources, and do not rule out long-duration memory growth.
- NVIDIA monitoring verified on physical hardware. AMD monitoring passed mocked automated tests but still requires physical AMD GPU validation.

The local update test bypassed GitHub download and the GUI Install Update button. The published release should be tested separately using the live Settings update workflow. Hardware, firmware, driver, and permission differences may affect available diagnostics.

## Disclaimer

RaksToolKit is an independent development project. System maintenance, cleanup, and software update operations can modify or delete files and change installed software. Review actions carefully and use the application at your own risk.

## License

Licensed under the **MIT License**. See [LICENSE](LICENSE) for the full terms and copyright notice.
