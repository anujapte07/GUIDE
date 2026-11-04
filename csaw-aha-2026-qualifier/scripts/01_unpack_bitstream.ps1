# Step 1 of the reverse-engineering pipeline.
# Unpacks the iCE40 bitstream and recovers a structural (LUT/FF-level) Verilog
# netlist using Project IceStorm tools, plus human-readable explanations and
# resource stats. Run from anywhere; paths are relative to this script.
#
# Usage (PowerShell):
#   cd "C:\Users\Anuj\OneDrive\study\NYU\Sem 3\GenAI\qualifier\scripts"
#   .\01_unpack_bitstream.ps1
#
# NOTE on the python3 invocations below: the oss-cad-suite distribution's
# "icebox_*.exe" tools are thin launcher stubs that are supposed to spawn a
# bundled python3.exe behind the scenes. On this install (path contains a
# space: "Sem 3"), that spawn silently fails ("failed to create process."
# when run directly). We sidestep it entirely by calling the bundled
# interpreter and the paired *-script.py file ourselves.

$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$QualDir   = Split-Path -Parent $ScriptDir
$OssCad    = "C:\Users\Anuj\OneDrive\study\NYU\Sem 3\GenAI\oss-cad-suite"
$Py        = Join-Path $OssCad "lib\python3.exe"
$BinDir    = Join-Path $OssCad "bin"

# Make sure the native-binary toolchain (iceunpack, yosys, etc.) is on PATH.
& "$OssCad\environment.ps1"

# Make sure all output folders actually exist (empty git-style folders don't
# survive a plain file copy, so create them defensively every run).
New-Item -ItemType Directory -Force -Path (Join-Path $QualDir "rtl")       | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $QualDir "tb")        | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $QualDir "docs")      | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $QualDir "bitstream") | Out-Null

$BinFile   = Join-Path $QualDir "bitstream\ice40_bitstream.bin"
$AscFile   = Join-Path $QualDir "bitstream\ice40_bitstream.asc"
$NetlistV  = Join-Path $QualDir "rtl\recovered_netlist.v"
$ExplainTx = Join-Path $QualDir "docs\icebox_explain.txt"
$StatTx    = Join-Path $QualDir "docs\icebox_stat.txt"

Write-Host "== 1. Unpacking bitstream -> ASCII (.asc) ==" -ForegroundColor Cyan
# '-u' is required explicitly: iceunpack.exe normally infers unpack-mode from
# its own program name ending in "iceunpack", but the ".exe" suffix breaks
# that check on Windows, silently falling back to pack mode (which misreads
# the binary as text and fails with "Unexpected data line").
iceunpack -u $BinFile $AscFile
if ($LASTEXITCODE -ne 0) { throw "iceunpack failed (exit $LASTEXITCODE)" }
Write-Host "  wrote $AscFile"

Write-Host "== 2. Generating structural Verilog netlist ==" -ForegroundColor Cyan
& $Py (Join-Path $BinDir "icebox_vlog-script.py") $AscFile | Out-File -Encoding ascii $NetlistV
if ($LASTEXITCODE -ne 0) { throw "icebox_vlog failed (exit $LASTEXITCODE)" }
Write-Host "  wrote $NetlistV"

Write-Host "== 3. Generating human-readable bitstream explanation ==" -ForegroundColor Cyan
& $Py (Join-Path $BinDir "icebox_explain-script.py") $AscFile | Out-File -Encoding ascii $ExplainTx
if ($LASTEXITCODE -ne 0) { throw "icebox_explain failed (exit $LASTEXITCODE)" }
Write-Host "  wrote $ExplainTx"

Write-Host "== 4. Generating resource utilization stats ==" -ForegroundColor Cyan
& $Py (Join-Path $BinDir "icebox_stat-script.py") $AscFile | Out-File -Encoding ascii $StatTx
if ($LASTEXITCODE -ne 0) { throw "icebox_stat failed (exit $LASTEXITCODE)" }
Write-Host "  wrote $StatTx"
Get-Content $StatTx

Write-Host ""
Write-Host "Done. Next: open rtl\recovered_netlist.v and docs\icebox_explain.txt" -ForegroundColor Green
Write-Host "to start making sense of the design before handing it to the AI."
