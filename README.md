# Convertigo

A lightweight, **100% free and offline** Windows-integrated desktop file conversion utility inspired by iLovePDF, featuring a floating `QPainter` radial menu with submenus triggered when dragging files from Windows File Explorer.

---

## Supported Tools (v0.2.0)

### PDF Tools (`PyMuPDF`, `pypdf`, `pdf2docx`, `Tesseract OCR`)
- **Organize & Pages**: Merge PDF, Split PDF (all pages or custom range), Rotate Pages (`90°`/`180°`/`270°`), Reorder Pages, Remove Pages, Extract Pages.
- **Convert**: PDF to Word (`.docx`), PDF to Images (`PNG`/`JPG` with selectable DPI), PDF to TXT, OCR for scanned PDFs (searchable PDF or `.txt`).
- **Optimize & Edit**: Compress PDF (`low` / `medium` / `high`), Add Watermark, Add Page Numbers, Repair PDF.
- **Security**: Password Protection (AES-256) and Unlock PDF (using correct password).

### Word Tools (`python-docx`, `LibreOffice CLI`, optional Word COM fallback)
- Word to PDF (`.doc`/`.docx`)
- Word to TXT (`.docx` native + `.doc` via LibreOffice)
- DOC to DOCX (`.doc` -> `.docx`)
- Extract Embedded Images (`.docx` native + `.doc` via LibreOffice)

### Excel & CSV Tools (`openpyxl`, `PyMuPDF`, `LibreOffice CLI`)
- Excel to PDF (`.xlsx`/`.xls` via LibreOffice CLI, with pure-Python `openpyxl` + `PyMuPDF` table-to-PDF fallback for `.xlsx`)
- Excel to CSV (per-sheet CSV export)
- CSV to Excel (`.csv` -> `.xlsx` with delimiter sniffing)

### PowerPoint Tools (`LibreOffice CLI`, `PyMuPDF`, optional PowerPoint COM fallback)
- PPT / PPTX to PDF
- PPT to PPTX
- Slides to Images (`PNG`/`JPG`)

### Image Tools (`Pillow`, `Tesseract OCR`)
- Format Conversions: `JPG`, `PNG`, `WEBP`, `BMP`, `TIFF`
- Image Compression (quality control + PNG palette/compression optimization)
- Image Resizing (percentage or width/height with aspect ratio lock)
- Image Cropping (center aspect ratio presets or outer margin trim)
- Images to PDF (single or multi-image PDF)
- Image to Text (OCR via local Tesseract CLI)

### Radial Submenus, Progress & Tray Integration
- Grouped radial submenus (`Convert ▸`, `Pages ▸`, `Edit & Fix ▸`, `Security ▸`, `Edit & Size ▸`) keep each ring compact (<= 6 slices). Hovering a submenu slice for ~360ms during drag (or clicking in preview mode) expands it; hovering/clicking the center hub returns back.
- Floating bottom-right progress bar with cooperative **Cancel** button (terminates CLI subprocesses cleanly and skips remaining batch items).
- Original files are never modified; output filenames automatically avoid collisions.
- Local JSON preferences and SQLite history stored under `%LOCALAPPDATA%\Convertigo`.

---

## Optional External Free Tools

Convertigo runs 100% offline with zero paid APIs or cloud services. Most features work purely with bundled Python packages; the following free local CLI tools unlock additional formats when installed:
- **LibreOffice** (`soffice.exe`): Required for legacy `.doc`/`.xls`/`.ppt` conversions and `.pptx` rendering when Microsoft Office is not installed. (Pure-Python `openpyxl` + `PyMuPDF` handles `.xlsx` -> PDF without LibreOffice or Office.)
- **Tesseract OCR** (`tesseract.exe`): Required for `OCR PDF` and `Image OCR`.

---

## Install as a Windows App (Recommended)

### One-Click Install (After Building)
Double-click **`dist\Install-Convertigo.bat`** (or run from PowerShell):
```powershell
powershell -ExecutionPolicy Bypass -File .\dist\Install-Convertigo.ps1
```
This installs Convertigo per-user (standard Medium Integrity Level, no Admin UAC prompt) into `%LOCALAPPDATA%\Programs\Convertigo`, creates **Start Menu** and **Desktop** shortcuts, enables optional **Windows startup** (toggleable in Settings), registers **Convertigo** in **Windows Settings → Installed Apps** (with `Uninstall-Convertigo.ps1`), and launches it in the system tray.

### Portable Single-File `.exe` (No Installation or Extraction Needed)
Copy **`dist\standalone\Convertigo.exe`** directly to any Windows 10/11 PC and double-click it to run.
To rebuild the standalone single-file executable:
```powershell
powershell -ExecutionPolicy Bypass -File .\packaging\build_onefile.ps1
```

### Rebuild the App & Installer Package
```powershell
powershell -ExecutionPolicy Bypass -File .\packaging\build_installer.ps1
```

---

## Setup & Running from Source

### 1. Activate Environment & Install Dependencies
```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 2. (Optional) Build the Native C# Drag Watcher Helper
```powershell
powershell -ExecutionPolicy Bypass -File .\convertigo\windows\native_helper\build_helper.ps1
```

### 3. Run Convertigo
Run silently in the system tray:
```powershell
.\venv\Scripts\python.exe main.py
```

Launch with the **Temporary Drop-Zone & Test Window** open:
```powershell
.\venv\Scripts\python.exe main.py --test-window
```
