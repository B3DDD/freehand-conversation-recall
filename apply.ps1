param(
  [Parameter(Mandatory=$true)][string]$Target
)
# Target must be the Freehand Python package directory: it contains server.py and a web/ folder.
#   CLI (uv):   $env:APPDATA\uv\tools\freehand-ai\Lib\site-packages\freehand
#   Desktop:    $env:LOCALAPPDATA\Programs\freehand-desktop\resources\freehand\_internal\freehand
$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
if (-not (Test-Path (Join-Path $Target 'server.py'))) { throw "No server.py under $Target" }
Copy-Item (Join-Path $here 'freehand\recall.py')   (Join-Path $Target 'recall.py') -Force
Copy-Item (Join-Path $here 'freehand\server.py')   (Join-Path $Target 'server.py') -Force
Copy-Item (Join-Path $here 'freehand\web\app.js')    (Join-Path $Target 'web\app.js') -Force
Copy-Item (Join-Path $here 'freehand\web\index.html')(Join-Path $Target 'web\index.html') -Force
Copy-Item (Join-Path $here 'freehand\web\app.css')   (Join-Path $Target 'web\app.css') -Force
Copy-Item (Join-Path $here 'freehand\web\i18n.js')   (Join-Path $Target 'web\i18n.js') -Force
Get-ChildItem (Join-Path $here 'freehand\web') -Filter 'locale-*.js' | ForEach-Object {
  Copy-Item $_.FullName (Join-Path $Target ('web\' + $_.Name)) -Force
}
Write-Host "Applied conversation-recall UI patch to $Target"
Write-Host "Restart `freehand web` (or quit and reopen the desktop app) to take effect."
