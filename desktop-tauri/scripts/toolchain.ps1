$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath (Join-Path $PSScriptRoot '..')
if (Test-Path -LiteralPath .local\cargo\bin\cargo.exe) {
    $env:CARGO_HOME = "$PWD\.local\cargo"
    $env:RUSTUP_HOME = "$PWD\.local\rustup"
    $env:Path = "$env:CARGO_HOME\bin;$env:Path"
}
$env:PYTHONUTF8 = "1"
$python = Join-Path $PWD '..\.venv-windows\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { $python = 'python.exe' }
