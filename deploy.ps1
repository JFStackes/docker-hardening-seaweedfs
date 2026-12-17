param(
    [Parameter(Mandatory = $true, Position = 0)]
    [ValidateSet('check', 'build', 'start', 'stop', 'restart', 'status', 'ps', 'logs', 'delete')]
    [string] $Action
)

$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath $PSScriptRoot
try {
    if ($Action -in @('check', 'start', 'restart')) {
        $python = Get-Command python3 -ErrorAction SilentlyContinue
        if (-not $python) { $python = Get-Command python }
        & $python scripts/configure.py check
        if ($LASTEXITCODE -ne 0 -or $Action -eq 'check') { exit $LASTEXITCODE }
    }
    switch ($Action) {
        'build'   { docker compose build }
        'start'   { docker compose up -d --build }
        'stop'    { docker compose stop }
        'restart' { docker compose restart }
        'status'  { docker compose ps }
        'ps'      { docker compose ps }
        'logs'    { docker compose logs --follow --tail=100 }
        'delete'  { docker compose down --rmi local --remove-orphans }
    }
    $result = $LASTEXITCODE
} finally {
    Pop-Location
}
exit $result
