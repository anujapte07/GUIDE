#!/usr/bin/env pwsh
# Step 10: initialize (if needed) and commit the qualifier/ project as a
# git repo, for pushing to GitHub for the course's repo requirement. This
# does NOT create the GitHub repo or push itself -- that needs your own
# GitHub account/auth, so this script stops after a local commit and
# prints the exact next commands to run (either via `gh`, if you have the
# GitHub CLI installed and logged in, or via the github.com web UI).
#
# Run from qualifier/.

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

Write-Host "== Setting up git repo in $Root ==" -ForegroundColor Cyan

# The original .gitignore anticipated work/ or sim_build/ for simulation
# output, but the pipeline actually writes to tb/_sim/ -- add that
# explicitly so compiled .vvp binaries don't get swept into the repo.
$gitignorePath = Join-Path $Root ".gitignore"
$gitignoreContent = Get-Content $gitignorePath -Raw
if ($gitignoreContent -notmatch "tb/_sim/") {
    Add-Content $gitignorePath "`ntb/_sim/`n"
    Write-Host "Added tb/_sim/ to .gitignore (actual sim output dir was missing)." -ForegroundColor Yellow
}

if (-not (Test-Path ".git")) {
    git init
    Write-Host "Initialized new git repo." -ForegroundColor Green
} else {
    Write-Host "Git repo already initialized." -ForegroundColor Yellow
}

# Sanity check: make sure .gitignore is actually excluding the things it
# should (secrets, build artifacts) before the first add.
if (Test-Path ".gitignore") {
    Write-Host "`n.gitignore contents:" -ForegroundColor Cyan
    Get-Content ".gitignore"
} else {
    Write-Warning ".gitignore not found -- stopping before 'git add' to avoid committing secrets."
    exit 1
}

git add -A
git status

Write-Host "`nAbout to commit the above. Press Ctrl+C now to abort if anything looks wrong (e.g. a .env file)." -ForegroundColor Yellow
Start-Sleep -Seconds 3

git commit -m "CSAW AI Hardware Attack Challenge 2026 qualifier: bitstream reverse engineering, AI-generated Trojan, exploit testbench"

Write-Host "`n== Local commit done. Next steps to push to GitHub: ==" -ForegroundColor Cyan

$ghAvailable = Get-Command gh -ErrorAction SilentlyContinue
if ($ghAvailable) {
    Write-Host @"

GitHub CLI detected. To create the repo and push in one step, run:

    gh repo create <your-repo-name> --private --source=. --remote=origin --push

(use --public instead of --private if your course wants it public; replace
<your-repo-name> with whatever name you want, e.g. csaw-aha-2026-qualifier)
"@ -ForegroundColor Green
} else {
    Write-Host @"

GitHub CLI not found. Manual steps:

1. Go to https://github.com/new and create a new EMPTY repository
   (no README, no .gitignore, no license -- you already have those).
2. Copy the repo URL it gives you (e.g. https://github.com/<you>/<repo>.git)
3. Run:

    git remote add origin <the URL you copied>
    git branch -M main
    git push -u origin main
"@ -ForegroundColor Green
}

Write-Host "`nOnce pushed, submit the repo link per your course's instructions."
