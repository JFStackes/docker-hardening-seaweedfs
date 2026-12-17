param(
    [Parameter(Mandatory = $true, Position = 0)]
    [ValidateSet('build', 'start', 'stop', 'restart', 'status', 'ps', 'logs', 'delete')]
    [string] $Action
)

$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath $PSScriptRoot
try {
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
