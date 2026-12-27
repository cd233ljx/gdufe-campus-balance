param([string]$Stage)
. "$PSScriptRoot\toolchain.ps1"
function Assert-StepSucceeded([string]$name) {
    if ($LASTEXITCODE -ne 0) { throw "$name failed with exit code $LASTEXITCODE" }
}
New-Item -ItemType Directory -Force -Path .local,release | Out-Null
& pnpm.cmd build
Assert-StepSucceeded "Vue build"
& pnpm.cmd test
Assert-StepSucceeded "Vue tests"
& $python -B tests/ui_smoke.py
Assert-StepSucceeded "Production UI smoke test"
& $python -B tests/service_test.py
Assert-StepSucceeded "Service tests"
& cargo test --manifest-path src-tauri/Cargo.toml --release --locked
Assert-StepSucceeded "Rust tests"
& cargo build --manifest-path src-tauri/Cargo.toml --release --locked
Assert-StepSucceeded "Tauri build"
& "$PSScriptRoot\bridge.ps1"
$version = (Get-Content -Raw -LiteralPath package.json | ConvertFrom-Json).version
$base = "gdufe-campus-balance-v$version-windows-x64"
$target = if ($Stage) { $Stage } else { Join-Path $PWD "release\$base" }
if (Test-Path -LiteralPath $target) {
    if ($Stage) { throw "Refusing to overwrite an existing stage: $Stage" }
    $target = "$target-$(Get-Date -Format 'yyyyMMdd-HHmmss')"
}
New-Item -ItemType Directory -Path $target | Out-Null
Copy-Item -LiteralPath src-tauri\target\release\gdufe-toolbox.exe -Destination "$target\gdufe-campus-balance.exe"
Copy-Item -LiteralPath ..\LICENSE, ..\README.md -Destination $target
New-Item -ItemType Directory -Path "$target\docs" | Out-Null
Copy-Item -LiteralPath ..\docs\PRIVACY.txt -Destination "$target\docs"
if ((& rustc -vV) -match 'host: x86_64-pc-windows-gnu') {
    $loader = Get-ChildItem -Path 'src-tauri\target\release\build\webview2-com-sys*' -Recurse -Filter WebView2Loader.dll |
        Where-Object { $_.Directory.Name -eq 'x64' } | Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if (-not $loader) { throw "Missing x64 WebView2 loader" }
    Copy-Item -LiteralPath $loader.FullName -Destination $target
}
Copy-Item -Recurse -LiteralPath .local\runtime\campus-service -Destination $target
& $python -B scripts/notices.py $target
Assert-StepSucceeded "Notices"
$options = if ($Stage) { @('--stage') } else { @() }
& $python -B scripts/verify.py $target @options
Assert-StepSucceeded "Portable smoke test"
Write-Output "Ready: $target"
