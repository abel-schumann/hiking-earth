$ErrorActionPreference = "Stop"

$workspace = Split-Path -Parent $MyInvocation.MyCommand.Path
$pythonExecutable = $null
$pythonArguments = @()

$pyLauncher = Get-Command "py" -ErrorAction SilentlyContinue
if ($pyLauncher) {
    $pythonExecutable = $pyLauncher.Source
    $pythonArguments = @("-3")
}

if (-not $pythonExecutable) {
    $pythonCommand = Get-Command "python" -ErrorAction SilentlyContinue
    if ($pythonCommand) {
        $pythonExecutable = $pythonCommand.Source
    }
}

if (-not $pythonExecutable) {
    $bundledPython = Join-Path $env:USERPROFILE ".cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
    if (Test-Path -LiteralPath $bundledPython) {
        $pythonExecutable = $bundledPython
    }
}

if (-not $pythonExecutable) {
    Add-Type -AssemblyName PresentationFramework
    [System.Windows.MessageBox]::Show(
        "Python 3.10 or newer is required. Install Python from python.org, then run this launcher again.",
        "Hiking Earth"
    ) | Out-Null
    exit 1
}

Set-Location -LiteralPath $workspace
try {
    & $pythonExecutable @pythonArguments -m hiking_earth
    if ($LASTEXITCODE -ne 0) {
        throw "Hiking Earth exited with code $LASTEXITCODE."
    }
}
catch {
    Add-Type -AssemblyName PresentationFramework
    [System.Windows.MessageBox]::Show(
        "Hiking Earth could not start.`n`n$($_.Exception.Message)",
        "Hiking Earth"
    ) | Out-Null
    exit 1
}
