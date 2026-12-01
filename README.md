# RaksToolKit

**A Windows maintenance, system monitoring, and gaming utility built with Python.**

RaksToolKit is an open-source Windows desktop application that brings practical system tools into one graphical interface. It provides monitoring, maintenance, gaming utilities, software update checks, integrated application updates in v1.2.0, and privacy-conscious display options. Download the portable Windows build to use it without installing Python.


## Download for Windows

**Latest stable release: v1.1.0**

**[Download RaksToolKit v1.1.0 for Windows x64](https://github.com/Rakinos89/RaksToolKit/releases/tag/v1.1.0)**

Under **Assets**, download `RaksToolKit-v1.1.0-Windows-x64.zip`, extract the entire archive, and run `RaksToolKit.exe` from the extracted `RaksToolKit` folder. Keep the `_internal` folder beside the executable.

**No separate Python installation or IDE required.**

See [Download and Run](#download-and-run-windows) for installation and security notes.


## Features

The overview below includes features in the upcoming v1.2.0 development build. The latest stable download above remains v1.1.0.

### System Dashboard
- Live CPU, RAM, and C: drive usage monitoring
- CPU model, physical and logical core counts, CPU frequency, total and available memory, and Windows version
- Rolling 60-second graphs for CPU utilization, RAM usage, and C: drive capacity usage
- Mounted storage volume overview with filesystem, used and free capacity, and usage bars
- Improved CPU sampling and optimized monitoring refresh intervals
- Privacy-aware display of the computer name

### Storage & Disk Health (v1.2.0)
- Read-only physical drive detection, model, capacity, media type, and connection type
- Reported health and operational status
- Temperature, reported maximum temperature, wear, power-on hours, and read/write error counters where available
- Manual refresh and graceful handling of missing metrics or insufficient permissions
- Extended reliability metrics may require administrator privileges and depend on the drive, controller, and driver
- Reported health is not a guarantee against drive failure

### Windows Maintenance
- DISM RestoreHealth and System File Checker (SFC)
- DNS cache flushing
- Administrator privilege detection and elevation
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
- Some packages may require administrator privileges or user interaction
- Handle winget source agreements with user consent

### RaksToolKit Self-Updater (v1.2.0)
- Check the official GitHub repository for newer stable releases from Settings
- Download updates with progress feedback and SHA-256 checksum verification
- Validate and stage update archives before installation
- Install updates using a bundled standalone updater with backup and rollback mechanisms
- Automatically restart the application after successful installation
- Preserve user preferences during updates
- Prevent downgrades when the installed version is newer than the latest stable release

The updater is included in the v1.2.0 portable build. Users of earlier versions without the self-updater must first download and extract a supported release manually. Keep the entire application folder intact and ensure it is writable before installing an update.

### Gaming & Performance
- NVIDIA GPU monitoring via `nvidia-smi`, including utilization, temperature, VRAM, clocks, and power where available
- AMD GPU monitoring through optional ADLX bindings, with available metrics depending on GPU and driver
- Automatic GPU metric refresh on the Gaming page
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
- Display masking is not complete anonymization; logs and external applications are not automatically redacted

### Activity Logging
- Persistent local maintenance activity history
- Task results and error reporting
- AppData storage under the RaksToolKit application name, with migration of supported older WinToolKit data

### Appearance & Interface
- More consistent button appearance when navigating between pages and maintenance tabs
- Clearer software update selection and completion feedback
- Ten selectable accent colors with persistent preferences
- Accent-aware live graphs and interface controls
- Compact window layout; smaller-display compatibility is still being reviewed

## Requirements
- Windows 10 or Windows 11 (64-bit)
- For source-code use only: Python 3.10 or newer and dependencies in `requirements.txt`
- NVIDIA GPU metrics require a compatible NVIDIA driver and `nvidia-smi`
- AMD GPU metrics require compatible AMD hardware, drivers, and ADLX support; unsupported metrics may show as unavailable
- Software Updates requires Windows Package Manager (`winget`) for update checks and installations

Some maintenance and update operations require administrator privileges. Extended disk reliability metrics may also require elevation. Missing hardware metrics are displayed as unavailable rather than assumed to be zero.

## Screenshots

Screenshots of RaksToolKit v1.2.0.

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
2. Download the `RaksToolKit-<version>-Windows-x64.zip` file from **Assets**, not the automatically generated source-code archive.
3. Extract the entire ZIP to a folder of your choice.
4. Open the extracted `RaksToolKit` folder and double-click `RaksToolKit.exe`. Keep the `_internal` folder alongside the executable.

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
| v1.2.0 | Expanded hardware monitoring, disk health, live graphs, ten accent colors, CPU sampling fixes, build version automation, and integrated self-updater | Release testing |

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

## Project Status

**Latest published stable version: v1.1.0**

**Next release: v1.2.0 (release testing)**

RaksToolKit is under active development. Version 1.2.0 introduces expanded hardware monitoring, physical disk health, rolling live graphs, additional accent colors, monitoring reliability and performance improvements, and an integrated self-updater.

The latest recorded automated test run completed with 181 passing tests, two permission-related skips, and no failures (183 tests total). An isolated end-to-end UI update from v1.2.0 to a v1.2.1 test target succeeded, including application restart, executable replacement, backup verification, and byte-for-byte preservation of settings. The updated application also correctly recognized that its installed version was newer than the published v1.1.0 release. Final production packaging and release checks are pending.

AMD GPU monitoring has passed automated tests but still requires validation on physical AMD graphics hardware. Monitoring capabilities may vary depending on hardware and driver support.

## Disclaimer

RaksToolKit is an independent development project. System maintenance, cleanup, and software update operations can modify or delete files and change installed software. Review actions carefully and use the application at your own risk.

## License

Licensed under the **MIT License**. See [LICENSE](LICENSE) for the full terms and copyright notice.
