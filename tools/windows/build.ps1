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
          python\                 Python 3.11, private to ESCALE
          libs\                   PySide6, qtpy, PyYAML, usd-core
          escale\                 the ESCALE source, plain .py files you can read and edit

    Copy that folder anywhere (C:\ESCALE, a share, a USB key) and run
    ESCALE.exe. Nothing is written to the registry or Program Files; user
    settings live in %APPDATA%\ESCALE, caches and logs in %LOCALAPPDATA%\ESCALE.

    Updating ESCALE later = replace the escale\ folder; the exe and python\
    stay as they are.

.PARAMETER Out
    Where to build. Default: <repo>\dist\ESCALE. Erased and rebuilt.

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

$Repo = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
if (-not $Out) { $Out = Join-Path $Repo "dist\ESCALE" }
$Cache = Join-Path $Repo "build\windows-cache"     # downloads, kept between builds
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
if (Test-Path $Out) { Step "removing the previous build"; Remove-Item $Out -Recurse -Force }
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
