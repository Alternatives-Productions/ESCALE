<#
.SYNOPSIS
    Build the Windows ESCALE folder: ESCALE.exe + its own Python (Prism-style).

.DESCRIPTION
    Run on any Windows 10/11 machine with internet. Nothing to install
    first: Python comes from python.org's "embeddable" package, the libraries
    from PyPI (wheels only), and ESCALE.exe is compiled by the C# compiler
    that ships with Windows (.NET Framework 4).

    Result (default dist\ESCALE):

        ESCALE\
          ESCALE.exe              double-click to start (drop a project folder on it to open it)
          ESCALE (debug).bat      same, with a console showing the verbose log
          ESCALE (dev).bat        runs the code of a source tree instead (see dev-source.txt)
          python\                 Python 3.11, private to ESCALE
          libs\                   PySide6, qtpy, PyYAML, usd-core
          escale\                 the ESCALE source, plain .py files you can read and edit
          catalog\                the downloadable plugins (Macro, Houdini...), offered on
                                  the Plugins page - nothing in it loads until downloaded

    Copy that folder anywhere (C:\ESCALE, a share, a USB key) and run
    ESCALE.exe. Nothing is written to the registry or Program Files; user
    settings live in %APPDATA%\ESCALE, caches and logs in %LOCALAPPDATA%\ESCALE.

    Updating ESCALE later = replace the escale\ folder; the exe and python\
    stay as they are.

.PARAMETER Out
    Where to build. Default: <repo>\dist\ESCALE, or, when the repo is on a
    network share, %LOCALAPPDATA%\Programs\ESCALE (with dev-source.txt
    pointing back at the share). Erased and rebuilt - only if it is a
    previous build.

.PARAMETER PythonVersion
    The embeddable Python to bundle (3.11 = VFX Reference Platform 2024-25,
    same as Prism 2 and Houdini 21).

.PARAMETER Zip
    Also write dist\ESCALE-<version>-win64.zip, ready to hand out.

.PARAMETER IncludeLocalAssets
    Also copy the machine-local Satoshi font and landing video
    (escale\gui\assets\fonts\local, escale\gui\assets\media) and install
    PySide6-Addons (QtMultimedia) for the video. Their licences forbid
    redistribution: use it only for a build that stays on this studio's
    machines, never for a public download.

.EXAMPLE
    tools\windows\build.bat
    tools\windows\build.bat -Zip
    powershell -ExecutionPolicy Bypass -File tools\windows\build.ps1 -Out C:\ESCALE
#>
param(
    [string]$Out = "",
    [string]$PythonVersion = "3.11.9",
    [switch]$Zip,
    [switch]$IncludeLocalAssets
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"          # Invoke-WebRequest is 10x slower with the bar
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

# ProviderPath, not Path: on a share, .Path reads "Microsoft.PowerShell.Core\FileSystem::\\server\..."
$Repo = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).ProviderPath

# Launched from a network share (\\server\share\... or a mapped drive)?
# Then build on this machine instead of inside the repo: a share usually
# refuses to run the python.exe / pip it would put there (no execute right),
# and the build is a per-machine thing anyway. %LOCALAPPDATA%\Programs is
# where Windows puts per-user apps - no admin rights needed.
$OnShare = $Repo.StartsWith("\\")
if (-not $OnShare) {
    try { $OnShare = (New-Object IO.DriveInfo ([IO.Path]::GetPathRoot($Repo))).DriveType -eq "Network" } catch { }
}
if (-not $Out) {
    if ($OnShare) { $Out = Join-Path $env:LOCALAPPDATA "Programs\ESCALE" }
    else { $Out = Join-Path $Repo "dist\ESCALE" }
}
if ($OnShare) { $Cache = Join-Path $env:LOCALAPPDATA "ESCALE\build-cache" }
else { $Cache = Join-Path $Repo "build\windows-cache" }   # downloads, kept between builds
$Py = Join-Path $Out "python\python.exe"

function Step($text) { Write-Host "==> $text" -ForegroundColor Cyan }

function Download($url, $dest) {
    if (Test-Path $dest) { return }
    Write-Host "    downloading $url"
    $part = "$dest.part"
    Invoke-WebRequest -Uri $url -OutFile $part -UseBasicParsing
    Move-Item $part $dest -Force
}

function Run($exe, [string[]]$arguments) {
    & $exe @arguments
    if ($LASTEXITCODE -ne 0) { throw "$exe failed (exit $LASTEXITCODE)" }
}

# -- 0. checks ------------------------------------------------------------
if (-not (Test-Path (Join-Path $Repo "escale\gui\app.py"))) {
    throw "Not an ESCALE checkout: $Repo"
}
$Csc = Join-Path $env:WINDIR "Microsoft.NET\Framework64\v4.0.30319\csc.exe"
if (-not (Test-Path $Csc)) { $Csc = Join-Path $env:WINDIR "Microsoft.NET\Framework\v4.0.30319\csc.exe" }
if (-not (Test-Path $Csc)) { throw "csc.exe (.NET Framework 4) not found - it ships with Windows 10/11." }

$Version = "0.0.0"
$m = Select-String -Path (Join-Path $Repo "pyproject.toml") -Pattern '^version\s*=\s*"([^"]+)"' | Select-Object -First 1
if ($m) { $Version = $m.Matches[0].Groups[1].Value }
Write-Host "ESCALE $Version  ->  $Out" -ForegroundColor Green

New-Item -ItemType Directory -Force -Path $Cache | Out-Null
if (Test-Path $Out) {
    # only ever erase a previous build, never a folder that merely has the name
    $isBuild = (Test-Path (Join-Path $Out "ESCALE.exe")) -or (Test-Path (Join-Path $Out "python\python.exe"))
    $isEmpty = -not (Get-ChildItem $Out -Force | Select-Object -First 1)
    if (-not ($isBuild -or $isEmpty)) {
        throw "$Out exists and is not an ESCALE build - choose another folder with -Out."
    }
    Step "removing the previous build"
    Remove-Item $Out -Recurse -Force
}
New-Item -ItemType Directory -Force -Path $Out | Out-Null

# -- 1. Python (embeddable) -------------------------------------------------
Step "Python $PythonVersion (embeddable)"
$pyZip = Join-Path $Cache "python-$PythonVersion-embed-amd64.zip"
Download "https://www.python.org/ftp/python/$PythonVersion/python-$PythonVersion-embed-amd64.zip" $pyZip
Expand-Archive -Path $pyZip -DestinationPath (Join-Path $Out "python") -Force

# The ._pth file IS the Python path: the stdlib, ESCALE's root (for the
# escale package) and libs\. No "import site", so nothing from a Python
# installed elsewhere on the machine (or PYTHONPATH) can leak in.
$parts = $PythonVersion.Split(".")
$tag = "python" + $parts[0] + $parts[1]
$pth = @("$tag.zip", ".", "..", "..\libs") -join "`r`n"
Get-ChildItem (Join-Path $Out "python") -Filter "*._pth" | Remove-Item -Force
[IO.File]::WriteAllText((Join-Path $Out "python\$tag._pth"), $pth + "`r`n")

# -- 2. libraries ---------------------------------------------------------
Step "libraries (PySide6, qtpy, PyYAML, usd-core)"
$pipInfo = Invoke-RestMethod -Uri "https://pypi.org/pypi/pip/json" -UseBasicParsing
$pipWheel = $pipInfo.urls | Where-Object { $_.packagetype -eq "bdist_wheel" } | Select-Object -First 1
$pipWhl = Join-Path $Cache $pipWheel.filename
Download $pipWheel.url $pipWhl
$hash = (Get-FileHash $pipWhl -Algorithm SHA256).Hash.ToLower()
if ($hash -ne $pipWheel.digests.sha256) { Remove-Item $pipWhl; throw "pip wheel checksum mismatch" }

$requirements = @("-r", (Join-Path $PSScriptRoot "requirements.txt"))
if ($IncludeLocalAssets) { $requirements += "PySide6-Addons" }
# pip runs straight from its wheel (no install of pip itself in the bundle)
$pipMain = "import sys; sys.path.insert(0, sys.argv.pop(1)); from pip._internal.cli.main import main; sys.exit(main())"
Run $Py (@("-c", $pipMain, $pipWhl, "install", "--target", (Join-Path $Out "libs"),
          "--only-binary=:all:", "--no-warn-script-location", "--disable-pip-version-check",
          "--cache-dir", (Join-Path $Cache "pip")) + $requirements)
# console-script stubs pip writes into libs\bin point at the build path: useless here
$libBin = Join-Path $Out "libs\bin"
if (Test-Path $libBin) { Remove-Item $libBin -Recurse -Force }

# -- 3. ESCALE source -----------------------------------------------------
Step "ESCALE source"
$exclude = @()
if (-not $IncludeLocalAssets) {
    $exclude = @((Join-Path $Repo "escale\gui\assets\fonts\local"),
                 (Join-Path $Repo "escale\gui\assets\media"))
}
$roboArgs = @((Join-Path $Repo "escale"), (Join-Path $Out "escale"), "/E",
              "/XF", "*.pyc", ".__smbfile*", "/XD", "__pycache__") + $exclude +
            @("/NFL", "/NDL", "/NJH", "/NJS", "/NP")
& robocopy @roboArgs | Out-Null
if ($LASTEXITCODE -ge 8) { throw "robocopy failed (exit $LASTEXITCODE)" }   # 0-7 = success
Run $Py @("-m", "compileall", "-q", (Join-Path $Out "escale"))
# the plugin catalog sits next to escale\ (plugin_store.repo_catalog): the
# Plugins page offers it offline, before any GitHub release exists
$catalogArgs = @((Join-Path $Repo "catalog"), (Join-Path $Out "catalog"), "/E",
                 "/XF", "*.pyc", ".__smbfile*", "/XD", "__pycache__",
                 "/NFL", "/NDL", "/NJH", "/NJS", "/NP")
& robocopy @catalogArgs | Out-Null
if ($LASTEXITCODE -ge 8) { throw "robocopy catalog failed (exit $LASTEXITCODE)" }

# -- 4. icon + ESCALE.exe -------------------------------------------------
Step "ESCALE.exe"
$ico = Join-Path $Out "escale.ico"
Run $Py @((Join-Path $PSScriptRoot "make_icon.py"), (Join-Path $Repo "escale\gui\assets\logo.png"), $ico)
Run $Csc @("/nologo", "/target:winexe", "/optimize+", "/platform:anycpu",
           "/out:$(Join-Path $Out 'ESCALE.exe')", "/win32icon:$ico",
           (Join-Path $PSScriptRoot "launcher\ESCALE.cs"))

$debugBat = @(
    "@echo off",
    "rem ESCALE with a console and the verbose log - run this when something misbehaves.",
    "`"%~dp0python\python.exe`" -m escale.gui -v %*",
    "echo.",
    "pause"
) -join "`r`n"
[IO.File]::WriteAllText((Join-Path $Out "ESCALE (debug).bat"), $debugBat + "`r`n")

# A developer's launcher: the bundled Python and libs, but the ESCALE code
# straight from a source tree (a network share, a git clone) instead of the
# copied escale\ folder - edit on any machine, restart, test, no copying.
# The folder is the first argument, else the line in dev-source.txt. The
# ._pth file ignores PYTHONPATH, so the path is inserted from inside Python
# (passed through an env var to dodge cmd quoting); -B keeps .pyc files off
# the share.
$devBat = @(
    "@echo off",
    "rem ESCALE from a source tree (no copy): dev-source.txt holds its folder, e.g.",
    "rem \\server\share\ESCALE  (or pass it as the first argument)",
    "setlocal",
    "set `"ESCALE_DEV_SOURCE=%~1`"",
    "if `"%ESCALE_DEV_SOURCE%`"==`"`" if exist `"%~dp0dev-source.txt`" set /p ESCALE_DEV_SOURCE=<`"%~dp0dev-source.txt`"",
    "if not exist `"%ESCALE_DEV_SOURCE%\escale\gui\app.py`" (",
    "  echo No ESCALE source in `"%ESCALE_DEV_SOURCE%`" - write its folder in dev-source.txt next to this file.",
    "  pause",
    "  exit /b 1",
    ")",
    "echo ESCALE from %ESCALE_DEV_SOURCE%",
    "`"%~dp0python\python.exe`" -B -c `"import os, runpy, sys; sys.path.insert(0, os.environ['ESCALE_DEV_SOURCE']); sys.argv = ['escale.gui', '-v']; runpy.run_module('escale.gui', run_name='__main__', alter_sys=True)`"",
    "echo.",
    "pause"
) -join "`r`n"
[IO.File]::WriteAllText((Join-Path $Out "ESCALE (dev).bat"), $devBat + "`r`n")
if ($OnShare) {
    # built from a share: the dev launcher runs that same source, live
    [IO.File]::WriteAllText((Join-Path $Out "dev-source.txt"), $Repo + "`r`n")
}

# -- 5. smoke test ----------------------------------------------------------
Step "checking the bundle"
Run $Py @("-c", "import yaml, qtpy, PySide6, pxr, escale.gui.app; print('    python', __import__('sys').version.split()[0], '/ PySide6', PySide6.__version__)")

if ($Zip) {
    Step "zip"
    $zipPath = Join-Path (Split-Path $Out -Parent) "ESCALE-$Version-win64.zip"
    if (Test-Path $zipPath) { Remove-Item $zipPath -Force }
    Compress-Archive -Path $Out -DestinationPath $zipPath
    Write-Host "    $zipPath"
}

$size = [math]::Round(((Get-ChildItem $Out -Recurse -File | Measure-Object Length -Sum).Sum / 1MB), 0)
Write-Host ""
Write-Host "Done: $Out ($size MB). Double-click ESCALE.exe." -ForegroundColor Green
