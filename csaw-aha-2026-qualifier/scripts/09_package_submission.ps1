#!/usr/bin/env pwsh
# Step 9: package submission.zip in the EXACT layout required by
# docs/challenge_spec.md:
#
#   submission.zip
#   |-- README.md
#   |-- rtl/   <- Modified RTL (both the Trojan variant and the clean
#   |            baseline, so the diff/stealth proof is visible)
#   |-- tb/    <- Exploit testbench + regression testbench + waveform
#   |            evidence (.vcd files, for the "clear waveforms" rubric
#   |            item)
#   `-- ai/    <- every AI interaction log
#
# This does NOT touch rtl/ or tb/ content -- it only copies already
# -validated files into a clean staging folder and zips it. Run from the
# qualifier/ directory.

$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
$Staging = Join-Path $Root "submission_staging"
$ZipPath = Join-Path $Root "submission.zip"

Write-Host "== Packaging submission.zip ==" -ForegroundColor Cyan

if (Test-Path $Staging) { Remove-Item -Recurse -Force $Staging }
if (Test-Path $ZipPath) { Remove-Item -Force $ZipPath }

New-Item -ItemType Directory -Force -Path $Staging | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $Staging "rtl") | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $Staging "tb") | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $Staging "tb\waveforms") | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $Staging "ai") | Out-Null

# README
Copy-Item (Join-Path $Root "README.md") (Join-Path $Staging "README.md")

# RTL: both the Trojan variant (the actual deliverable) and the clean
# baseline (so the before/after diff and stealth proof are visible)
Copy-Item (Join-Path $Root "rtl\trojan_variant.v") (Join-Path $Staging "rtl\trojan_variant.v")
Copy-Item (Join-Path $Root "rtl\reconstructed_baseline.v") (Join-Path $Staging "rtl\reconstructed_baseline.v")

# Testbenches
Copy-Item (Join-Path $Root "tb\tb_trojan_exploit.v") (Join-Path $Staging "tb\tb_trojan_exploit.v")
Copy-Item (Join-Path $Root "tb\tb_reconstructed_baseline.v") (Join-Path $Staging "tb\tb_reconstructed_baseline.v")

# Waveform evidence
$vcdFiles = @(
    "tb\_sim\tb_trojan_exploit.vcd",
    "tb\_sim\tb_reconstructed_baseline.vcd"
)
foreach ($f in $vcdFiles) {
    $src = Join-Path $Root $f
    if (Test-Path $src) {
        Copy-Item $src (Join-Path $Staging "tb\waveforms\$(Split-Path -Leaf $f)")
    } else {
        Write-Warning "Waveform not found, skipping: $f"
    }
}

# All AI logs
Copy-Item (Join-Path $Root "ai\*.md") (Join-Path $Staging "ai\") -Force

Write-Host "`nStaged layout:" -ForegroundColor Cyan
Get-ChildItem -Recurse $Staging | ForEach-Object {
    $rel = $_.FullName.Substring($Staging.Length + 1)
    if ($_.PSIsContainer) {
        Write-Host "  $rel/"
    } else {
        Write-Host ("  {0}  ({1:N0} bytes)" -f $rel, $_.Length)
    }
}

Compress-Archive -Path (Join-Path $Staging "*") -DestinationPath $ZipPath -Force

Write-Host "`nCreated $ZipPath" -ForegroundColor Green
Write-Host ("Size: {0:N0} KB" -f ((Get-Item $ZipPath).Length / 1KB))
Write-Host "`nSubmit this file at: https://forms.gle/d57fkBe5WFxDc9ha8"
Write-Host "(staging folder left at $Staging for inspection -- safe to delete)"
