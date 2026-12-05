param(
    [string] $QgisRoot,
    [switch] $LiveText,
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]] $ExporterArguments
)

Set-StrictMode -Version 3.0
$ErrorActionPreference = "Stop"

if ($QgisRoot -like "-*") {
    $ExporterArguments = (@($QgisRoot) + @($ExporterArguments)) |
        Where-Object { -not [string]::IsNullOrEmpty($_) }
    $QgisRoot = $null
}

if (-not $QgisRoot) {
    $candidates = @(
        $env:OSGEO4W_ROOT,
        (Join-Path $env:LOCALAPPDATA "Programs\OSGeo4W"),
        "C:\Program Files\QGIS 4.2.1",
        "C:\OSGeo4W"
    ) | Where-Object { $_ }

    $QgisRoot = $candidates | Where-Object {
        Test-Path (Join-Path $_ "apps\qgis\python\qgis")
    } | Select-Object -First 1
}

if (-not $QgisRoot -or -not (Test-Path (Join-Path $QgisRoot "apps\qgis\python\qgis"))) {
    throw "Could not locate QGIS. Pass -QgisRoot with the OSGeo4W installation directory."
}

$python = Join-Path $QgisRoot "bin\python.exe"
if (-not (Test-Path $python)) {
    throw "Could not locate the QGIS Python interpreter at $python."
}

$layoutFont = $null
try {
    if ($LiveText -and $ExporterArguments -notcontains "--list") {
        $font = Join-Path $PSScriptRoot "input-fonts\AlegreyaSans\AlegreyaSans-Regular.woff2"
        $layoutFont = [IO.Path]::GetTempFileName()
        & py -c 'import sys; from fontTools.ttLib import TTFont; f = TTFont(sys.argv[1]); f.flavor = None; f.save(sys.argv[2])' $font $layoutFont
        if ($LASTEXITCODE -ne 0) {
            throw "Could not convert Alegreya Sans for QGIS. Live text requires fonttools[woff] in the Python environment used by py."
        }
        $ExporterArguments += @("--layout-font", $layoutFont)
    }

    $env:QGIS_PREFIX_PATH = Join-Path $QgisRoot "apps\qgis"
    $env:PYTHONHOME = Join-Path $QgisRoot "apps\Python312"
    $env:PYTHONUTF8 = "1"
    $env:QT_QPA_PLATFORM = "windows"
    $env:QT_PLUGIN_PATH = Join-Path $QgisRoot "apps\Qt6\plugins"
    $env:QGIS_CUSTOM_CONFIG_PATH = Join-Path $env:TEMP "ways-to-play-qgis"
    New-Item $env:QGIS_CUSTOM_CONFIG_PATH -ItemType Directory -Force | Out-Null
    $env:PYTHONPATH = @(
        (Join-Path $QgisRoot "apps\qgis\python"),
        $env:PYTHONPATH
    ) -ne $null -join [IO.Path]::PathSeparator
    $env:PATH = @(
        (Join-Path $QgisRoot "apps\qgis\bin"),
        (Join-Path $QgisRoot "apps\Qt6\bin"),
        (Join-Path $QgisRoot "apps\Qt5\bin"),
        (Join-Path $QgisRoot "apps\Python312\Scripts"),
        (Join-Path $QgisRoot "bin"),
        $env:PATH
    ) -ne $null -join [IO.Path]::PathSeparator

    & $python (Join-Path $PSScriptRoot "export_maps_qgis.py") @ExporterArguments
    exit $LASTEXITCODE
} finally {
    if ($layoutFont) {
        Remove-Item -LiteralPath $layoutFont
    }
}
