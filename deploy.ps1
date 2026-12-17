param(
    [Parameter(Mandatory = $true, Position = 0)]
    [ValidateSet('init', 'check', 'build', 'start', 'stop', 'restart', 'status', 'ps', 'logs', 'delete')]
    [string] $Action,
    [int] $ReaderUid = 65532
)

$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath $PSScriptRoot
try {
    if ($Action -in @('init', 'check', 'start', 'restart')) {
        $python = Get-Command python3 -ErrorAction SilentlyContinue
        if (-not $python) { $python = Get-Command python }
        if ($Action -eq 'init') {
            & $python scripts/configure.py init --reader-uid $ReaderUid
            exit $LASTEXITCODE
        }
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
        'delete'  { docker compose --profile '*' down --rmi local --remove-orphans }
    }
    $result = $LASTEXITCODE
} finally {
    Pop-Location
}
exit $result
