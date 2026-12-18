using System;
using System.Collections.Generic;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Windows.Automation;
using System.Windows.Forms;

namespace Convertigo.NativeHelper
{
    /// <summary>
    /// Out-of-process Windows Explorer drag detector.
    /// Combines WinEvent hooks (SysDragImage / DRAGDROPSTART / CAPTURESTART)
    /// with active-tab Shell COM (IShellBrowser + IsWindowVisible) and UI Automation
    /// selection fallback, emitting JSON-line events on stdout.
    /// </summary>
    internal static class Program
    {
        private const uint WINEVENT_OUTOFCONTEXT = 0x0000;
        private const uint WINEVENT_SKIPOWNPROCESS = 0x0002;
        private const uint EVENT_SYSTEM_CAPTURESTART = 0x0008;
        private const uint EVENT_SYSTEM_DRAGDROPSTART = 0x000E;
        private const uint EVENT_SYSTEM_DRAGDROPEND = 0x000F;
        private const uint EVENT_OBJECT_CREATE = 0x8000;
        private const uint EVENT_OBJECT_DESTROY = 0x8001;

        private const int VK_LBUTTON = 0x01;
        private const int VK_RBUTTON = 0x02;
        private const int VK_CONTROL = 0x11;

        private static readonly Guid SID_STopLevelBrowser = new Guid("4C96BE40-915C-11CF-99D3-00AA004AE837");
        private static readonly Guid IID_IShellBrowser = new Guid("000214E2-0000-0000-C000-000000000046");

        [ComImport]
        [InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
        [Guid("6D5140C1-7436-11CE-8034-00AA006009FA")]
        private interface IServiceProvider
        {
            [PreserveSig]
            int QueryService(ref Guid guidService, ref Guid riid, out IntPtr ppvObject);
        }

        [ComImport]
        [InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
        [Guid("000214E2-0000-0000-C000-000000000046")]
        private interface IShellBrowser
        {
            [PreserveSig]
            int GetWindow(out IntPtr phwnd);
            [PreserveSig]
            int ContextSensitiveHelp(bool fEnterMode);
            [PreserveSig]
            int InsertMenusSB(IntPtr hmenuShared, IntPtr lpMenuWidths);
            [PreserveSig]
            int SetMenuSB(IntPtr hmenuShared, IntPtr holemenuRes, IntPtr hwndActiveObject);
            [PreserveSig]
            int RemoveMenusSB(IntPtr hmenuShared);
            [PreserveSig]
            int SetStatusTextSB(IntPtr pszStatusText);
            [PreserveSig]
            int EnableModelessSB(bool fEnable);
            [PreserveSig]
            int TranslateAcceleratorSB(IntPtr pmsg, ushort wID);
            [PreserveSig]
            int BrowseObject(IntPtr pidl, uint wFlags);
            [PreserveSig]
            int GetViewStateStream(uint grfMode, out IntPtr ppStrm);
            [PreserveSig]
            int GetControlWindow(uint id, out IntPtr lphwnd);
            [PreserveSig]
            int SendControlMsg(uint id, uint uMsg, IntPtr wParam, IntPtr lParam, out IntPtr pret);
            [PreserveSig]
            int QueryActiveShellView([MarshalAs(UnmanagedType.IUnknown)] out object ppshv);
        }

        [ComImport]
        [InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
        [Guid("00000114-0000-0000-C000-000000000046")]
        private interface IOleWindow
        {
            [PreserveSig]
            int GetWindow(out IntPtr phwnd);
            [PreserveSig]
            int ContextSensitiveHelp(bool fEnterMode);
        }

        private delegate void WinEventDelegate(
            IntPtr hWinEventHook,
            uint eventType,
            IntPtr hwnd,
            int idObject,
            int idChild,
            uint dwEventThread,
            uint dwmsEventTime);

        [StructLayout(LayoutKind.Sequential)]
        private struct POINT
        {
            public int X;
            public int Y;
        }

        [DllImport("user32.dll")]
        private static extern bool SetProcessDpiAwarenessContext(IntPtr dpiContext);

        [DllImport("user32.dll")]
        private static extern IntPtr SetWinEventHook(
            uint eventMin,
            uint eventMax,
            IntPtr hmodWinEventProc,
            WinEventDelegate lpfnWinEventProc,
            uint idProcess,
            uint idThread,
            uint dwFlags);

        [DllImport("user32.dll")]
        private static extern bool UnhookWinEvent(IntPtr hWinEventHook);

        [DllImport("user32.dll", CharSet = CharSet.Unicode)]
        private static extern int GetClassNameW(IntPtr hWnd, StringBuilder lpClassName, int nMaxCount);

        [DllImport("user32.dll")]
        private static extern IntPtr GetForegroundWindow();

        [DllImport("user32.dll")]
        private static extern bool IsWindowVisible(IntPtr hWnd);

        [DllImport("user32.dll")]
        private static extern short GetAsyncKeyState(int vKey);

        [DllImport("user32.dll")]
        private static extern bool GetCursorPos(out POINT lpPoint);

        [DllImport("user32.dll", CharSet = CharSet.Unicode)]
        private static extern IntPtr FindWindowW(string lpClassName, string lpWindowName);

        private static readonly HashSet<string> ExplorerClasses = new HashSet<string>(StringComparer.Ordinal)
        {
            "CabinetWClass",
            "ExploreWClass",
            "Progman",
            "WorkerW"
        };

        private static WinEventDelegate _hookDelegate;
        private static IntPtr _hookSystem = IntPtr.Zero;
        private static IntPtr _hookObject = IntPtr.Zero;
        private static IntPtr _dragImageHwnd = IntPtr.Zero;
        private static bool _dragActive = false;
        private static bool _ctrlEmittedForDrag = false;
        private static List<string> _cachedDragFiles = new List<string>();
        private static string _cachedFgClass = string.Empty;
        private static string _cachedSignal = string.Empty;
        private static System.Windows.Forms.Timer _pollTimer;
        private static ApplicationContext _appContext;
        private static Control _uiInvoker;
        private static StreamWriter _stdoutWriter;

        [STAThread]
        private static void Main()
        {
            try
            {
                // Per-Monitor V2 DPI Awareness (-4)
                SetProcessDpiAwarenessContext(new IntPtr(-4));
            }
            catch
            {
            }

            try
            {
                Console.OutputEncoding = Encoding.UTF8;
            }
            catch
            {
            }

            try
            {
                _stdoutWriter = new StreamWriter(Console.OpenStandardOutput(), new UTF8Encoding(false))
                {
                    AutoFlush = true
                };
            }
            catch
            {
                _stdoutWriter = null;
            }

            _uiInvoker = new Control();
            var unusedHandle = _uiInvoker.Handle;
            _appContext = new ApplicationContext();

            _hookDelegate = new WinEventDelegate(WinEventCallback);
            _hookSystem = SetWinEventHook(
                EVENT_SYSTEM_CAPTURESTART,
                EVENT_SYSTEM_DRAGDROPEND,
                IntPtr.Zero,
                _hookDelegate,
                0,
                0,
                WINEVENT_OUTOFCONTEXT | WINEVENT_SKIPOWNPROCESS);

            _hookObject = SetWinEventHook(
                EVENT_OBJECT_CREATE,
                EVENT_OBJECT_DESTROY,
                IntPtr.Zero,
                _hookDelegate,
                0,
                0,
                WINEVENT_OUTOFCONTEXT | WINEVENT_SKIPOWNPROCESS);

            _pollTimer = new System.Windows.Forms.Timer();
            _pollTimer.Interval = 45;
            _pollTimer.Tick += OnPollTick;
            _pollTimer.Start();

            var stdinThread = new Thread(() =>
            {
                try
                {
                    string line;
                    while ((line = Console.In.ReadLine()) != null)
                    {
                        if (string.Equals(line.Trim(), "quit", StringComparison.OrdinalIgnoreCase))
                            break;
                    }
                }
                catch
                {
                }
                try
                {
                    if (_uiInvoker != null && !_uiInvoker.IsDisposed && _uiInvoker.IsHandleCreated)
                        _uiInvoker.BeginInvoke((Action)(() => _appContext.ExitThread()));
                }
                catch
                {
                }
            });
            stdinThread.IsBackground = true;
            stdinThread.Start();

            EmitJson("{\"event\":\"ready\"}");
            Application.Run(_appContext);

            if (_hookSystem != IntPtr.Zero) UnhookWinEvent(_hookSystem);
            if (_hookObject != IntPtr.Zero) UnhookWinEvent(_hookObject);
        }

        private static void WinEventCallback(
            IntPtr hWinEventHook,
            uint eventType,
            IntPtr hwnd,
            int idObject,
            int idChild,
            uint dwEventThread,
            uint dwmsEventTime)
        {
            try
            {
                if (eventType == EVENT_SYSTEM_DRAGDROPSTART)
                {
                    TryBeginDrag("dragdrop_event");
                }
                else if (eventType == EVENT_SYSTEM_DRAGDROPEND)
                {
                    EndDragIfActive();
                }
                else if (eventType == EVENT_OBJECT_CREATE && hwnd != IntPtr.Zero && idObject == 0)
                {
                    if (GetClassName(hwnd) == "SysDragImage")
                    {
                        _dragImageHwnd = hwnd;
                        TryBeginDrag("sysdragimage");
                    }
                }
                else if (eventType == EVENT_OBJECT_DESTROY && hwnd != IntPtr.Zero && hwnd == _dragImageHwnd)
                {
                    _dragImageHwnd = IntPtr.Zero;
                    EndDragIfActive();
                }
                else if (eventType == EVENT_SYSTEM_CAPTURESTART && IsMouseButtonDown())
                {
                    if (FindWindowW("SysDragImage", null) != IntPtr.Zero)
                    {
                        TryBeginDrag("capture_sysdragimage");
                    }
                }
            }
            catch
            {
            }
        }

        private static void OnPollTick(object sender, EventArgs e)
        {
            if (_dragActive)
            {
                if (!IsMouseButtonDown())
                {
                    EndDragIfActive();
                    return;
                }

                // Allow user to press Ctrl mid-drag after starting a normal drag
                bool ctrlNow = (GetAsyncKeyState(VK_CONTROL) & 0x8000) != 0;
                if (ctrlNow && !_ctrlEmittedForDrag)
                {
                    _ctrlEmittedForDrag = true;
                    POINT pt;
                    GetCursorPos(out pt);
                    EmitDragStartedJson("ctrl_mid_drag", _cachedFgClass, pt, true, _cachedDragFiles);
                }
                return;
            }

            if (!IsMouseButtonDown())
                return;

            if (FindWindowW("SysDragImage", null) != IntPtr.Zero)
            {
                TryBeginDrag("poll_sysdragimage");
            }
        }

        private static void TryBeginDrag(string signalSource)
        {
            if (_dragActive || !IsMouseButtonDown())
                return;

            IntPtr fg = GetForegroundWindow();
            string fgClass = GetClassName(fg);
            bool fromExplorer = ExplorerClasses.Contains(fgClass);
            if (!fromExplorer && FindWindowW("SysDragImage", null) == IntPtr.Zero)
                return;

            _dragActive = true;
            POINT pt;
            GetCursorPos(out pt);
            bool ctrl = (GetAsyncKeyState(VK_CONTROL) & 0x8000) != 0;
            List<string> files = fromExplorer ? TryGetExplorerSelection(fg, fgClass) : new List<string>();

            _ctrlEmittedForDrag = ctrl;
            _cachedDragFiles = files;
            _cachedFgClass = fgClass;
            _cachedSignal = signalSource;
            EmitDragStartedJson(signalSource, fgClass, pt, ctrl, files);
        }

        private static void EmitDragStartedJson(
            string signalSource,
            string fgClass,
            POINT pt,
            bool ctrl,
            List<string> files)
        {
            var sb = new StringBuilder();
            sb.Append("{\"event\":\"drag_started\"");
            sb.Append(",\"x\":").Append(pt.X);
            sb.Append(",\"y\":").Append(pt.Y);
            sb.Append(",\"ctrl\":").Append(ctrl ? "true" : "false");
            sb.Append(",\"signal\":\"").Append(EscapeJson(signalSource)).Append("\"");
            sb.Append(",\"fg_class\":\"").Append(EscapeJson(fgClass)).Append("\"");
            sb.Append(",\"files\":[");
            for (int i = 0; i < files.Count; i++)
            {
                if (i > 0) sb.Append(',');
                sb.Append('"').Append(EscapeJson(files[i])).Append('"');
            }
            sb.Append("]}");
            EmitJson(sb.ToString());
        }

        private static void EndDragIfActive()
        {
            if (!_dragActive)
                return;
            _dragActive = false;
            _ctrlEmittedForDrag = false;
            _cachedDragFiles = new List<string>();
            _dragImageHwnd = IntPtr.Zero;
            POINT pt;
            GetCursorPos(out pt);
            EmitJson("{\"event\":\"drag_ended\",\"x\":" + pt.X + ",\"y\":" + pt.Y + "}");
        }

        private static bool IsTabViewVisible(object webBrowserWin)
        {
            try
            {
                var sp = webBrowserWin as IServiceProvider;
                if (sp == null) return false;
                Guid sid = SID_STopLevelBrowser;
                Guid iid = IID_IShellBrowser;
                IntPtr browserPtr;
                if (sp.QueryService(ref sid, ref iid, out browserPtr) != 0 || browserPtr == IntPtr.Zero)
                    return false;

                try
                {
                    var browser = (IShellBrowser)Marshal.GetObjectForIUnknown(browserPtr);
                    object viewObj;
                    if (browser.QueryActiveShellView(out viewObj) != 0 || viewObj == null)
                        return false;
                    var oleWin = viewObj as IOleWindow;
                    if (oleWin == null) return false;
                    IntPtr viewHwnd;
                    if (oleWin.GetWindow(out viewHwnd) != 0 || viewHwnd == IntPtr.Zero)
                        return false;
                    return IsWindowVisible(viewHwnd);
                }
                finally
                {
                    Marshal.Release(browserPtr);
                }
            }
            catch
            {
                return false;
            }
        }

        private static List<string> ReadSelectedItemsFromBrowser(object win, out string folderPath)
        {
            var results = new List<string>();
            folderPath = null;
            try
            {
                object doc = win.GetType().InvokeMember("Document", BindingFlags.GetProperty, null, win, null);
                if (doc == null) return results;

                try
                {
                    object folder = doc.GetType().InvokeMember("Folder", BindingFlags.GetProperty, null, doc, null);
                    if (folder != null)
                    {
                        object self = folder.GetType().InvokeMember("Self", BindingFlags.GetProperty, null, folder, null);
                        if (self != null)
                        {
                            folderPath = self.GetType().InvokeMember("Path", BindingFlags.GetProperty, null, self, null) as string;
                        }
                    }
                }
                catch
                {
                }

                object selected = doc.GetType().InvokeMember("SelectedItems", BindingFlags.InvokeMethod, null, doc, null);
                if (selected == null) return results;

                int selCount = Convert.ToInt32(selected.GetType().InvokeMember("Count", BindingFlags.GetProperty, null, selected, null));
                for (int j = 0; j < selCount; j++)
                {
                    object item = selected.GetType().InvokeMember("Item", BindingFlags.InvokeMethod, null, selected, new object[] { j });
                    if (item == null) continue;
                    string path = item.GetType().InvokeMember("Path", BindingFlags.GetProperty, null, item, null) as string;
                    if (!string.IsNullOrEmpty(path) && (File.Exists(path) || Directory.Exists(path)))
                        results.Add(path);
                }
            }
            catch
            {
            }
            return results;
        }

        private static List<string> TryGetExplorerSelection(IntPtr fgHwnd, string fgClass)
        {
            var results = new List<string>();
            string activeFolderPath = null;
            try
            {
                Type shellType = Type.GetTypeFromProgID("Shell.Application");
                if (shellType == null)
                    return results;

                object shell = Activator.CreateInstance(shellType);
                if (shell == null)
                    return results;

                try
                {
                    if (fgClass == "Progman" || fgClass == "WorkerW")
                    {
                        // SWC_DESKTOP = 8, SWFO_NEEDDISPATCH = 1
                        object[] args = new object[] { 0, Type.Missing, 8, 0, 1 };
                        object desktopWin = shellType.InvokeMember("FindWindowSW", BindingFlags.InvokeMethod, null, shell, args);
                        if (desktopWin != null)
                        {
                            string desktopFolder;
                            results = ReadSelectedItemsFromBrowser(desktopWin, out desktopFolder);
                            activeFolderPath = desktopFolder;
                        }
                    }
                    else
                    {
                        object windows = shellType.InvokeMember("Windows", BindingFlags.InvokeMethod, null, shell, null);
                        if (windows != null)
                        {
                            int count = Convert.ToInt32(windows.GetType().InvokeMember("Count", BindingFlags.GetProperty, null, windows, null));
                            var candidateNonEmpty = new List<string>();

                            for (int i = 0; i < count; i++)
                            {
                                object win = windows.GetType().InvokeMember("Item", BindingFlags.InvokeMethod, null, windows, new object[] { i });
                                if (win == null) continue;

                                long hwndVal = Convert.ToInt64(win.GetType().InvokeMember("HWND", BindingFlags.GetProperty, null, win, null));
                                if ((IntPtr)hwndVal != fgHwnd)
                                    continue;

                                string tabFolder;
                                List<string> tabFiles = ReadSelectedItemsFromBrowser(win, out tabFolder);
                                if (IsTabViewVisible(win))
                                {
                                    activeFolderPath = tabFolder;
                                    results = tabFiles;
                                    break;
                                }

                                if (candidateNonEmpty.Count == 0 && tabFiles.Count > 0)
                                {
                                    activeFolderPath = tabFolder;
                                    candidateNonEmpty = tabFiles;
                                }
                            }

                            if (results.Count == 0 && candidateNonEmpty.Count > 0)
                            {
                                results = candidateNonEmpty;
                            }
                        }
                    }
                }
                finally
                {
                    if (Marshal.IsComObject(shell))
                        Marshal.ReleaseComObject(shell);
                }
            }
            catch
            {
            }

            if (results.Count == 0)
            {
                results = TryGetSelectionViaUIAutomation(fgHwnd, fgClass, activeFolderPath);
            }

            return results;
        }

        private static List<string> TryGetSelectionViaUIAutomation(IntPtr fgHwnd, string fgClass, string folderHint)
        {
            var results = new List<string>();
            try
            {
                string folder = folderHint;
                if (string.IsNullOrEmpty(folder) && (fgClass == "Progman" || fgClass == "WorkerW"))
                    folder = Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory);
                if (string.IsNullOrEmpty(folder) || !Directory.Exists(folder))
                    return results;

                AutomationElement root = AutomationElement.FromHandle(fgHwnd);
                if (root == null) return results;

                var cond = new PropertyCondition(AutomationElement.IsSelectionItemPatternAvailableProperty, true);
                AutomationElementCollection items = root.FindAll(TreeScope.Descendants, cond);
                foreach (AutomationElement elem in items)
                {
                    object patternObj;
                    if (!elem.TryGetCurrentPattern(SelectionItemPattern.Pattern, out patternObj))
                        continue;
                    var selPattern = (SelectionItemPattern)patternObj;
                    if (!selPattern.Current.IsSelected)
                        continue;

                    string name = elem.Current.Name;
                    if (string.IsNullOrEmpty(name))
                        continue;

                    string direct = Path.Combine(folder, name);
                    if (File.Exists(direct) || Directory.Exists(direct))
                    {
                        results.Add(direct);
                    }
                    else
                    {
                        // Handle Windows "Hide extensions for known file types"
                        string[] matches = Directory.GetFiles(folder, name + ".*");
                        if (matches.Length == 1 && File.Exists(matches[0]))
                            results.Add(matches[0]);
                    }
                }
            }
            catch
            {
            }
            return results;
        }

        private static bool IsMouseButtonDown()
        {
            return (GetAsyncKeyState(VK_LBUTTON) & 0x8000) != 0 ||
                   (GetAsyncKeyState(VK_RBUTTON) & 0x8000) != 0;
        }

        private static string GetClassName(IntPtr hwnd)
        {
            if (hwnd == IntPtr.Zero) return string.Empty;
            var sb = new StringBuilder(256);
            GetClassNameW(hwnd, sb, sb.Capacity);
            return sb.ToString();
        }

        private static void EmitJson(string json)
        {
            if (_stdoutWriter != null)
            {
                _stdoutWriter.WriteLine(json);
            }
            else
            {
                Console.Out.WriteLine(json);
                Console.Out.Flush();
            }
        }

        private static string EscapeJson(string value)
        {
            if (string.IsNullOrEmpty(value)) return string.Empty;
            var sb = new StringBuilder(value.Length + 8);
            foreach (char c in value)
            {
                switch (c)
                {
                    case '\\': sb.Append("\\\\"); break;
                    case '"': sb.Append("\\\""); break;
                    case '\n': sb.Append("\\n"); break;
                    case '\r': sb.Append("\\r"); break;
                    case '\t': sb.Append("\\t"); break;
                    default:
                        if (c < ' ')
                            sb.AppendFormat("\\u{0:X4}", (int)c);
                        else
                            sb.Append(c);
                        break;
                }
            }
            return sb.ToString();
        }
    }
}
