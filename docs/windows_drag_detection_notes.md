# Windows File Explorer Drag Detection: Investigation & Limitations

## 1. Why Global Mouse Hooks (`WH_MOUSE_LL`) Alone Cannot Identify Dragged Files

A low-level global mouse hook (`SetWindowsHookExW(WH_MOUSE_LL, ...)`) only observes raw pointer coordinates and button transitions (`WM_LBUTTONDOWN`, `WM_MOUSEMOVE`, `WM_LBUTTONUP`). It does **not**:
- Distinguish a genuine OLE `DoDragDrop` file drag from text selection, window dragging, scrollbar dragging, or rubber-band box selection inside Explorer.
- Expose the OLE `IDataObject` or `CF_HDROP` (`HDROP`) file path list being dragged.

---

## 2. Native Windows API Investigation

Convertigo isolates native Windows Explorer monitoring inside a dedicated C# helper ([`DragWatcher.cs`](../convertigo/windows/native_helper/DragWatcher.cs) compiled to `DragWatcher.exe`), with a Python Win32 fallback in [`drag_detector.py`](../convertigo/windows/drag_detector.py).

### Signals Used to Detect Explorer Drags

1. **WinEvent Hooks (`SetWinEventHook` with `WINEVENT_OUTOFCONTEXT`)**:
   - `EVENT_SYSTEM_DRAGDROPSTART` (`0x000E`) / `EVENT_SYSTEM_DRAGDROPEND` (`0x000F`)
   - `EVENT_OBJECT_CREATE` (`0x8000`) / `EVENT_OBJECT_DESTROY` (`0x8001`) for window class `SysDragImage` (the layered OLE drag-preview ghost window created by `IDragSourceHelper` / `shell32.dll` during Explorer file drags).
   - `EVENT_SYSTEM_CAPTURESTART` (`0x0008`) combined with `SysDragImage` presence and mouse button state (`GetAsyncKeyState`).
2. **Foreground Explorer Class Filtering**:
   - Matches standard File Explorer and Desktop host window classes: `CabinetWClass`, `ExploreWClass`, `Progman`, `WorkerW`.
3. **Pre-Drop File Resolution (`Shell.Application` Active-Tab COM + UI Automation)**:
   - On Windows 11 tabbed Explorer (`CabinetWClass`), all tabs share the same top-level `HWND`. `DragWatcher.exe` queries `IServiceProvider` -> `IShellBrowser` -> `QueryActiveShellView()` -> `IOleWindow.GetWindow()` and checks `IsWindowVisible()` so it reads the active visible tab rather than stopping on the first inactive tab.
   - For Desktop (`Progman`/`WorkerW`), it queries `FindWindowSW(SWC_DESKTOP)`.
   - If Shell COM returns empty, it falls back to `UIAutomationClient` (`SelectionItemPattern`) and resolves hidden file extensions against the active folder path.
4. **Authoritative Payload Capture (`IDropTarget` / Qt `dragEnterEvent` & `dropEvent`)**:
   - Regardless of whether pre-drop COM inspection succeeds, Qt's native OLE `IDropTarget` (`setAcceptDrops(True)` on `RadialMenu`) receives the exact `CF_HDROP` URLs (`mimeData().urls()`) when the cursor enters the radial ring, updates slices dynamically, and explicitly accepts `CopyAction` so Explorer never treats a drop as a file move.
   - Note: Convertigo and `explorer.exe` must run at the same Windows integrity level (do not run Convertigo as Administrator while Explorer runs as standard user), otherwise Windows UIPI blocks cross-process OLE `DoDragDrop`.

---

## 3. Documented Technical Limitations (Current Foundation)

1. **Windows 11 Multi-Tab Explorer & `IShellWindows` Quirks**:
   - In Windows 11 multi-tabbed Explorer (`CabinetWClass`), `Shell.Application.Windows()` can occasionally fail to match the active tab's `Document` or return `Access is denied` (`E_ACCESSDENIED`) across UIPI/sandbox boundaries.
   - **Mitigation**: When pre-drop selection returns `[]`, `RadialMenu` opens in general drop-ready mode and immediately switches to exact file-specific slices on `dragEnterEvent(CF_HDROP)`.
2. **Desktop (`Progman`/`WorkerW`) & Third-Party File Managers**:
   - `Shell.Application.Windows()` enumerates Explorer windows, not Desktop `SysListView32` icons or third-party managers (e.g., 7-Zip, Total Commander, Files app) without extra `FindWindowSW(CSIDL_DESKTOP)` or UI Automation handling.
   - **Mitigation**: `SysDragImage` detection still triggers the radial menu for drags with an OLE drag ghost, and `dropEvent` receives the exact `CF_HDROP` files.
3. **Avoiding Interference with Normal Explorer Drags**:
   - Spawning a drop-accepting window directly under the cursor on drag start would intercept normal intra-folder moves/copies.
   - **Mitigation**: In `auto` mode, the radial menu spawns slightly offset from the cursor (`(+85, -20)` px) with a transparent inner dead-zone, or users can select `Hold Ctrl while dragging` (`ctrl_drag`) in Settings.
4. **Word, PowerPoint, and OCR External Dependencies**:
   - LibreOffice CLI (`soffice.exe`) is the primary free cross-platform offline backend for `.doc`/`.docx`/`.ppt`/`.pptx`/`.xls` conversions. On Windows machines without LibreOffice installed, `WordEngine` and `PowerPointEngine` check for optional local Microsoft Office COM (`Word.Application` / `PowerPoint.Application`), while `ExcelEngine` provides a pure-Python `openpyxl` + `PyMuPDF` table-to-PDF fallback for `.xlsx` files.
   - `pdf_ocr` and `image_ocr` require a local installation of **Tesseract OCR** (`tesseract.exe`); if unavailable, Convertigo returns a clear non-crashing error message.
   - `pdf_repair` can rebuild damaged xref tables and salvage readable pages via `PyMuPDF` / `pypdf(strict=False)`, though severely truncated files with missing page trees cannot be recovered.
   - `pypdf` raises `DependencyError` when parsing AES-encrypted PDFs without `cryptography`; Convertigo checks encryption state via `PyMuPDF` first so password-protected PDFs always yield clear prompts/errors.
