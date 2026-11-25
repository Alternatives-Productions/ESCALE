// ESCALE.exe - the Windows launcher (Prism-style).
//
// A double-clickable stub that starts ESCALE with the Python bundled next to
// it. It does nothing else, so it never needs rebuilding when ESCALE changes:
//
//     ESCALE\
//       ESCALE.exe          <- this file, compiled by build.ps1
//       python\pythonw.exe  <- the embedded Python (no console window)
//       libs\               <- PySide6, qtpy, PyYAML, Pillow
//       escale\             <- the ESCALE source, plain .py files
//
// Arguments are passed through to `python -m escale.gui`, plus two shortcuts:
//   ESCALE.exe -v            opens a console window with the verbose log
//   ESCALE.exe <folder>      opens that project directly (drop a folder on it)
//
// Compiled with the C# compiler that ships with every Windows 10/11
// (.NET Framework 4, C# 5 syntax only): see build.ps1. Nothing to install.

using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text;

[assembly: AssemblyTitle("ESCALE")]
[assembly: AssemblyProduct("ESCALE")]
[assembly: AssemblyDescription("ESCALE pipeline manager")]

internal static class Launcher
{
    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    private static extern int MessageBoxW(IntPtr hWnd, string text, string caption, uint type);

    private const uint MB_ICONERROR = 0x10;

    private static int Fail(string message)
    {
        MessageBoxW(IntPtr.Zero, message, "ESCALE", MB_ICONERROR);
        return 1;
    }

    // Quote one argument the way the Microsoft C runtime parses it back.
    private static string Quote(string arg)
    {
        if (arg.Length > 0 && arg.IndexOfAny(new[] { ' ', '\t', '"' }) < 0)
            return arg;
        var sb = new StringBuilder("\"");
        int slashes = 0;
        foreach (char c in arg)
        {
            if (c == '\\') { slashes++; continue; }
            if (c == '"') sb.Append('\\', slashes * 2 + 1);
            else sb.Append('\\', slashes);
            slashes = 0;
            sb.Append(c);
        }
        sb.Append('\\', slashes * 2);
        sb.Append('"');
        return sb.ToString();
    }

    [STAThread]
    private static int Main(string[] args)
    {
        string root = AppDomain.CurrentDomain.BaseDirectory;
        bool verbose = false;
        var rest = new StringBuilder();
        foreach (string a in args)
        {
            if (a == "-v" || a == "--verbose") verbose = true;
            // A lone folder (dropped on the exe, or "Open with") = --project.
            if (args.Length == 1 && Directory.Exists(a))
                rest.Append(" --project");
            rest.Append(' ').Append(Quote(a));
        }

        // pythonw = no console; python = console, used for the verbose log.
        string python = Path.Combine(root, "python",
                                     verbose ? "python.exe" : "pythonw.exe");
        if (!File.Exists(python))
            return Fail("The bundled Python is missing:\n" + python +
                        "\n\nRebuild ESCALE with tools\\windows\\build.bat.");
        if (!Directory.Exists(Path.Combine(root, "escale")))
            return Fail("The escale folder is missing next to ESCALE.exe:\n" + root);

        var info = new ProcessStartInfo(python, "-m escale.gui" + rest);
        info.UseShellExecute = false;
        info.WorkingDirectory = root;
        try
        {
            Process.Start(info);
        }
        catch (Exception ex)
        {
            return Fail("Could not start ESCALE:\n" + ex.Message);
        }
        return 0;
    }
}
