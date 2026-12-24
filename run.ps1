$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$Port = if ($env:PORT) { $env:PORT } else { "8090" }
if (-not $env:DEFAULT_DICT) { $env:DEFAULT_DICT = "nwl2023" }
$env:LISTS_DIR = Join-Path $PSScriptRoot "lists"
$env:STATE_DIR = Join-Path $PSScriptRoot "state"
$NltkData = if ($env:NLTK_DATA) { $env:NLTK_DATA } else { Join-Path $HOME "nltk_data" }
$env:NLTK_DATA = $NltkData
$Rebuild = $args -contains "--rebuild"

# Virtual environment and pinned dependencies
if (-not (Test-Path ".venv")) {
    if (Get-Command py -ErrorAction SilentlyContinue) { py -3 -m venv .venv } else { python -m venv .venv }
    if ($LASTEXITCODE -ne 0) { throw "Could not create the virtual environment. Is Python 3 installed?" }
}
$VenvPy = ".\.venv\Scripts\python.exe"
& $VenvPy -m pip install -q fastapi==0.115.6 "uvicorn[standard]==0.34.0" numpy==2.2.1 nltk==3.9.1
if ($LASTEXITCODE -ne 0) { throw "Dependency install failed." }

# Word lists (first run, or when forced)
if ($Rebuild -or -not (Test-Path "lists\dicts.json")) {
    Write-Host "Building word lists (first run only, takes a minute or two)..."
    New-Item -ItemType Directory -Force $NltkData | Out-Null
    & $VenvPy -m nltk.downloader -d $NltkData wordnet
    $corpora = Join-Path $NltkData "corpora"
    $zip = Join-Path $corpora "wordnet.zip"
    if (-not (Test-Path (Join-Path $corpora "wordnet")) -and (Test-Path $zip)) {
        Expand-Archive -Path $zip -DestinationPath $corpora -Force
    }
    & $VenvPy tools\fetch_lists.py data
    if ($LASTEXITCODE -ne 0) { throw "fetch_lists.py failed." }
    New-Item -ItemType Directory -Force lists | Out-Null
    & $VenvPy tools\build_words.py data lists
    if ($LASTEXITCODE -ne 0) { throw "build_words.py failed." }
}

# Blocklist folder
New-Item -ItemType Directory -Force state | Out-Null

Write-Host "Babble Helper running at http://localhost:$Port (Ctrl+C to stop)"
Set-Location app
& $VenvPy -m uvicorn main:app --host 127.0.0.1 --port $Port
