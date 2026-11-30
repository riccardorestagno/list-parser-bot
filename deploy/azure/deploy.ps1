<#
.SYNOPSIS
Deploys the committed server/ to the API from your computer.

.DESCRIPTION
The API gets server/ as of the current commit (git archive), so uncommitted
changes, server/.env, server/data and the virtual environment are never sent.
The zip carries the packages too, built for App Service (server/dev/package.py),
so Azure installs nothing.

The web app isn't deployed from here: the site belongs to the tools dashboard, which
puts this app's web.zip from its latest GitHub Release in place. Merging into main
publishes one (.github/workflows/deploy.yml).

.EXAMPLE
powershell -ExecutionPolicy Bypass -File deploy\azure\deploy.ps1
#>
param(
    [string]$Name = "list-parser-bot-prod"
)

. "$PSScriptRoot\common.ps1"

$rg = $Name
$api = "$Name-api"

Assert-AzReady
$apiHost = Get-ApiHost $rg $api
$apiUrl = "https://$apiHost"

$commit = (git -C $RepoRoot log -1 --format="%h %s").Trim()
# The release tag on this commit (v1.4.0), or how far past the last one it is (v1.4.0-2-g1a2b3c4)
$version = (git -C $RepoRoot describe --tags --always).Trim()
Write-Host "Deploying $commit ($version)"
if (git -C $RepoRoot status --porcelain -- server) {
    Write-Warning "server/ has uncommitted changes. The API gets only committed code."
}

Write-Host "`nAPI -> $apiUrl"
$zip = Join-Path ([IO.Path]::GetTempPath()) "$api.zip"
try {
    # The committed server/ with its packages built for App Service (server/dev/package.py)
    Push-Location (Join-Path $RepoRoot "server")
    try { & (Get-ServerPython) -m dev.package $zip --version $version }
    finally { Pop-Location }
    if ($LASTEXITCODE -ne 0) { throw "Building the API's zip failed" }
    Set-ApiStartup $rg $api
    # Returns once the package is uploaded, as deploy.yml does: waiting on Kudu for the restart can outlast Azure's
    # ~230 s gateway timeout on a B1 plan and fail with a 504 while the deploy still succeeds.
    # The health check below decides whether it worked
    Invoke-Az webapp deploy -g $rg -n $api --src-path $zip --type zip --clean true --async true --track-status false -o none
}
finally {
    if (Test-Path $zip) { Remove-Item $zip -Force }
}

# Up, and running this version rather than the one before it, which answers until the restart (up to 10 minutes)
Write-Host "Waiting for $apiUrl/health to report $version ..."
$running = $null
for ($try = 1; $try -le 40 -and $running -ne $version; $try++) {
    try { $running = (Invoke-RestMethod -TimeoutSec 30 "$apiUrl/health").version }
    catch { $running = $null }
    if ($running -ne $version) { Start-Sleep -Seconds 15 }
}
if ($running -ne $version) {
    $answer = if ($running) { $running } else { "nothing" }
    throw "The API isn't running $version (it answers: $answer). See its log with: az webapp log tail -g $rg -n $api"
}
Write-Host "API is up, running $version."
