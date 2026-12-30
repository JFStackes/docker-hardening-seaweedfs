param(
    [Parameter(Mandatory = $true, Position = 0)]
    [ValidateSet('init', 'check', 'build', 'start', 'stop', 'restart', 'status', 'ps', 'logs', 'delete')]
    [string] $Action,
    [Nullable[int]] $ReaderUid
)

$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath $PSScriptRoot
try {
    if ($Action -in @('init', 'check', 'start', 'restart')) {
        $python = Get-Command python3 -ErrorAction SilentlyContinue
        if (-not $python) { $python = Get-Command python }
        if ($Action -eq 'init') {
            $initArgs = @('scripts/configure.py', 'init')
            if ($null -ne $ReaderUid) { $initArgs += @('--reader-uid', $ReaderUid) }
            & $python @initArgs
            exit $LASTEXITCODE
        }
        $checkArgs = @('scripts/configure.py', 'check')
        if ($Action -eq 'start') { $checkArgs += '--nginx-syntax' }
        & $python @checkArgs
        if ($LASTEXITCODE -ne 0 -or $Action -eq 'check') { exit $LASTEXITCODE }
    }
    switch ($Action) {
        'build'   { docker compose build }
        'start'   { docker compose up -d --no-build }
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
