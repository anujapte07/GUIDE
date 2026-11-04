#!/usr/bin/env pwsh
# Copies the qualifier/ project into GUIDE_push/csaw-aha-2026-qualifier/
# (a confirmed-clean, confirmed-own-fork repo) and commits it there.
# Does NOT push -- shows git status/diff for review first, then asks you
# to confirm before pushing in a second step.
#
# Excludes: the nested .git from qualifier/'s own standalone repo, build
# artifacts (__pycache__, tb/_sim .vvp binaries), and the already-built
# submission.zip/submission_staging (redundant with rtl/tb/ai being
# copied directly here).

$ErrorActionPreference = "Stop"

$QualifierRoot = "C:\Users\Anuj\OneDrive\study\NYU\Sem 3\GenAI\qualifier"
$GuideRepo = "C:\Users\Anuj\OneDrive\study\NYU\Sem 3\GenAI\GUIDE_push"
$Dest = Join-Path $GuideRepo "csaw-aha-2026-qualifier"

Write-Host "== Copying qualifier project into $Dest ==" -ForegroundColor Cyan

New-Item -ItemType Directory -Force -Path $Dest | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $Dest "ai") | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $Dest "bitstream") | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $Dest "docs") | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $Dest "rtl") | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $Dest "scripts") | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $Dest "tb\waveforms") | Out-Null

Copy-Item (Join-Path $QualifierRoot "README.md") $Dest -Force
Copy-Item (Join-Path $QualifierRoot ".env.example") $Dest -Force
Copy-Item (Join-Path $QualifierRoot ".gitignore") $Dest -Force

Copy-Item (Join-Path $QualifierRoot "ai\*") (Join-Path $Dest "ai") -Recurse -Force
Copy-Item (Join-Path $QualifierRoot "bitstream\*") (Join-Path $Dest "bitstream") -Recurse -Force
Copy-Item (Join-Path $QualifierRoot "docs\*") (Join-Path $Dest "docs") -Recurse -Force
Copy-Item (Join-Path $QualifierRoot "rtl\*") (Join-Path $Dest "rtl") -Recurse -Force

# scripts/ minus __pycache__
Get-ChildItem (Join-Path $QualifierRoot "scripts") -File | Copy-Item -Destination (Join-Path $Dest "scripts") -Force

# tb/ Verilog files, plus just the final waveform evidence (not the
# compiled .vvp binaries or other build junk in tb/_sim)
Copy-Item (Join-Path $QualifierRoot "tb\tb_reconstructed_baseline.v") (Join-Path $Dest "tb") -Force
Copy-Item (Join-Path $QualifierRoot "tb\tb_trojan_exploit.v") (Join-Path $Dest "tb") -Force
$vcdFiles = @("tb\_sim\tb_trojan_exploit.vcd", "tb\_sim\tb_reconstructed_baseline.vcd")
foreach ($f in $vcdFiles) {
    $src = Join-Path $QualifierRoot $f
    if (Test-Path $src) {
        Copy-Item $src (Join-Path $Dest "tb\waveforms\$(Split-Path -Leaf $f)") -Force
    }
}

Write-Host "`nCopied. Now reviewing what git would commit..." -ForegroundColor Cyan

Set-Location $GuideRepo
git add "csaw-aha-2026-qualifier"
git status

Write-Host "`nIf this looks right, run the commit yourself:" -ForegroundColor Yellow
Write-Host '  git commit -m "Add CSAW AI Hardware Attack Challenge 2026 qualifier submission"' -ForegroundColor Green
Write-Host "`nThen push when ready:" -ForegroundColor Yellow
Write-Host "  git push origin main" -ForegroundColor Green
