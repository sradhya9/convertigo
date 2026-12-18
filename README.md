# Convertigo

**Convertigo** is a lightweight, **100% free and offline** Windows desktop file conversion utility inspired by iLovePDF. It runs silently in the Windows system tray and displays a translucent floating radial menu when you **`Ctrl` + Drag** supported files from Windows File Explorer—preserving your original files and never uploading anything to the cloud.

---

## Table of Contents
- [Key Highlights](#key-highlights)
- [How to Use (Quick Start)](#how-to-use-quick-start)
- [Supported File Formats & Tools](#supported-file-formats--tools)
- [System Tray, Settings & History](#system-tray-settings--history)
- [Installation Guide](#installation-guide)
- [Optional Offline Add-Ons](#optional-offline-add-ons)
- [Troubleshooting & Notes](#troubleshooting--notes)
- [Project Architecture](#project-architecture)

---

## Key Highlights

- **100% Offline & Private**: All conversions run locally on your machine with zero APIs, subscriptions, or internet access.
- **Zero-Clutter Radial Menu**: Appears near your cursor only when you **`Ctrl` + Drag** supported files in Windows File Explorer. Unsupported files and folders are ignored automatically.
- **Smart Context & Submenus**: Automatically adapts available operations to the dragged file types and count, grouping larger toolsets into clean radial submenus.
- **Safe Output Handling**: Original files are never modified or overwritten—outputs automatically receive non-colliding names (e.g., `_merged`, `_converted`, `(1)`).
- **Non-Blocking Progress & Cancel**: Background workers keep the desktop responsive with a floating progress card and cooperative cancellation.
- **Light & Dark Themes**: Follows your Windows theme automatically or lets you choose Light/Dark explicitly.

---

## How to Use (Quick Start)

1. **Start Convertigo**: Launch the app—it runs quietly in the **Windows System Tray** (bottom-right taskbar).
2. **Trigger the Radial Menu**: In **Windows File Explorer**, select one or more supported files, then **hold `Ctrl` and drag** (you can press `Ctrl` before starting the drag or while dragging).
3. **Navigate & Drop**:
   - Drag onto any operation slice and release the mouse button to run it immediately.
   - To open a **submenu** (`Convert ▸`, `Pages ▸`, `Edit & Fix ▸`, `Security ▸`, `Edit & Size ▸`), pause/hover over the submenu slice for ~360 ms while dragging until the child ring expands, then slide onto the desired tool and drop.
   - Move back to the center hub (`◂ Back`) to return to the top-level ring, or drag away / release outside to dismiss.
4. **Configure (Only When Needed)**: Tools like *Split PDF*, *Watermark*, *Protect PDF*, *Resize*, or *Crop* open a compact floating card near your cursor; press **Enter** to run or **Esc** to cancel.
5. **View Results**: When finished, Convertigo displays a Windows desktop notification—click the notification (or use **History → Reveal Output**) to highlight the new file in File Explorer.

> **Tip:** To test conversions without dragging from Explorer, right-click the Convertigo tray icon and choose **Open Test Drop-Zone...** (or launch with `--test-window`).

---

## Supported File Formats & Tools

| Category | Supported Extensions | Available Operations |
| :--- | :--- | :--- |
| **PDF** | `.pdf` | **Organize:** Merge PDF (2+ files), Split PDF (all pages or range), Rotate (`90°` / `180°` / `270°`), Reorder Pages, Remove Pages, Extract Pages<br>**Convert:** PDF to Word (`.docx`), PDF to Images (`PNG` / `JPG`), PDF to TXT, OCR PDF (searchable PDF or `.txt`*)<br>**Optimize & Edit:** Compress PDF (`Low` / `Medium` / `High`), Add Watermark, Add Page Numbers, Repair PDF<br>**Security:** Protect PDF (AES-256), Unlock PDF (with password) |
| **Word** | `.docx`, `.doc` | Word to PDF\*, Word to TXT, Extract Embedded Images, DOC to DOCX\* |
| **Excel & CSV** | `.xlsx`, `.xls`, `.csv` | Excel to PDF (LibreOffice or built-in `.xlsx` PDF renderer), Excel to CSV (per-sheet), CSV to Excel (`.xlsx`) |
| **PowerPoint** | `.pptx`, `.ppt` | PPT/PPTX to PDF\*, Slides to Images (`PNG` / `JPG`)\*, PPT to PPTX\* |
| **Images** | `.jpg`, `.jpeg`, `.png`, `.webp`, `.bmp`, `.tif`, `.tiff` | Images to PDF, Convert to `JPG` / `PNG` / `WEBP` / `BMP` / `TIFF`, Compress Image, Resize Image (% or pixels), Crop Image (aspect ratio or margin trim), Image OCR (`.txt`)* |

*\*Requires optional free local tools ([LibreOffice](https://www.libreoffice.org/) or [Tesseract OCR](https://github.com/tesseract-ocr/tesseract)), or local Microsoft Office COM fallback for Word/PowerPoint where noted in [Optional Offline Add-Ons](#optional-offline-add-ons).*

---

## System Tray, Settings & History

Right-click the **Convertigo** icon in the Windows system tray for quick controls:

- **Enable Drag Detection**: Quickly pause or resume background Explorer drag detection.
- **Open Test Drop-Zone...**: Opens the built-in drag-and-drop harness with a sample file generator (`.pdf`, `.docx`, `.xlsx`, `.csv`, `.png`, `.jpg`).
- **History...**: View recent conversions, durations, and statuses, or click **Reveal Output** to open the output file in File Explorer.
- **Settings...**:
  - **Activation Mode**: *Hold Ctrl + Drag* or *Manual / Test Window only*.
  - **Appearance**: *System* (follows Windows theme), *Light*, or *Dark*.
  - **Output Location**: Save next to the original file (with safe suffixes) or to a custom folder.
  - **Default JPG/WEBP Quality**: Slider from `50%` to `100%`.
  - **Startup & Notifications**: Toggle desktop notifications and **Start Convertigo automatically when signing in to Windows**.
  - **Local Engine Status**: Displays detected Python packages, `DragWatcher`, LibreOffice, and Tesseract availability.
- **Exit**: Cleanly shuts down background listeners and closes Convertigo.

Local preferences, SQLite history, and logs are stored locally under:
```text
%LOCALAPPDATA%\Convertigo\
├── preferences.json
├── history.db
└── logs\convertigo.log
```

---

## Installation Guide

### Option 1: Portable Single-File Executable (No Install Needed)
Build a single self-contained `Convertigo.exe` you can copy to any Windows 10/11 PC and double-click immediately:
```powershell
powershell -ExecutionPolicy Bypass -File .\packaging\build_onefile.ps1
```
Output binary: `dist\standalone\Convertigo.exe`

---

### Option 2: Install as a Per-User Windows App
Build the app package and installer scripts:
```powershell
powershell -ExecutionPolicy Bypass -File .\packaging\build_installer.ps1
```
Then double-click **`dist\Install-Convertigo.bat`** or run:
```powershell
powershell -ExecutionPolicy Bypass -File .\dist\Install-Convertigo.ps1
```
This installs Convertigo into `%LOCALAPPDATA%\Programs\Convertigo`, creates **Start Menu** and **Desktop** shortcuts, registers **Convertigo** in **Windows Settings → Installed Apps** (with `Uninstall-Convertigo.ps1`), enables login auto-start, and launches the tray app.

---

### Option 3: Run from Source (Developers)

1. **Create and activate a virtual environment, then install dependencies** (Python 3.12+ on Windows 10/11):
   ```powershell
   python -m venv venv
   .\venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```
2. **Build the native C# Explorer drag helper** *(optional—falls back to Python Win32 polling if skipped)*:
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\convertigo\windows\native_helper\build_helper.ps1
   ```
3. **Launch Convertigo**:
   ```powershell
   # Run silently in the system tray
   .\venv\Scripts\python.exe main.py

   # Or launch with the Drop-Zone window open
   .\venv\Scripts\python.exe main.py --test-window
   ```

---

## Optional Offline Add-Ons

Convertigo works out of the box for PDF manipulation, PDF-to-Word/TXT/Images, Image editing/PDF export, `.docx` text/image extraction, `.xlsx` PDF/CSV, and `.csv` to `.xlsx`. Installing these free local tools unlocks the remaining formats:

| Tool | Executable Expected | Unlocks |
| :--- | :--- | :--- |
| **LibreOffice** | `soffice.exe` (on `PATH` or default Program Files) | Legacy `.doc` / `.xls` / `.ppt` conversions, `PPT/PPTX → PDF`, `Slides → Images`, and `Word → PDF` (without MS Office) |
| **Tesseract OCR** | `tesseract.exe` (on `PATH` or `Program Files\Tesseract-OCR`) | `OCR PDF` (searchable PDF / `.txt`) and `Image OCR` |

---

## Troubleshooting & Notes

- **Radial menu does not respond to File Explorer drags**:
  - Make sure you are **holding `Ctrl` while dragging** supported files (unsupported files and folders intentionally do not activate the menu).
  - Run Convertigo at the **same Windows privilege level** as File Explorer (do not launch Convertigo as Administrator while Explorer runs as a standard user; Windows UIPI blocks cross-privilege drag-and-drop).
- **Technical details on Explorer drag detection**: See [docs/windows_drag_detection_notes.md](docs/windows_drag_detection_notes.md) for how `DragWatcher.cs`, Windows 11 multi-tab `IShellBrowser` selection, UI Automation fallback, and `IDropTarget` work together.

---

## Project Architecture

```text
convertigo/
├── main.py                              # Application entry point & single-instance mutex
├── requirements.txt                     # Python dependencies
├── convertigo/
│   ├── config/                          # Constants, JSON preferences, SQLite history
│   ├── core/                            # File detection, operation mapping, worker pool, dependency check
│   ├── engines/                         # Offline engines (PDF, Word, Excel/CSV, PowerPoint, Image)
│   ├── ui/                              # QPainter radial menu, glassmorphic dialogs, tray app, drop-zone
│   ├── utils/                           # Safe non-overwriting path helpers & rotating logger
│   └── windows/                         # Win32 utilities, drag detector, C# native_helper (DragWatcher.cs)
├── packaging/                           # PyInstaller specs, icon generator, Windows install/uninstall scripts
└── docs/                                # Windows Explorer drag-detection technical notes
```
