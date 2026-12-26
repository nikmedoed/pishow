param(
    [string]$Device = "lg",
    [switch]$NoLaunch,
    [switch]$BuildOnly
)

$ErrorActionPreference = "Stop"
$cliDirectory = Join-Path $env:LOCALAPPDATA "pishow-webos-cli/node_modules/.bin"
$packageCommand = Join-Path $cliDirectory "ares-package.cmd"
$installCommand = Join-Path $cliDirectory "ares-install.cmd"
$launchCommand = Join-Path $cliDirectory "ares-launch.cmd"
if (-not (Test-Path -LiteralPath $packageCommand)) {
    throw 'webOS CLI is missing. Run: npm.cmd install --prefix "$env:LOCALAPPDATA/pishow-webos-cli" @webos-tools/cli@3.2.6'
}

$project = Join-Path $PSScriptRoot "webos"
$app = Get-Content -LiteralPath (Join-Path $project "appinfo.json") -Raw | ConvertFrom-Json
$outputDirectory = Join-Path $PSScriptRoot "dist/webos"
$package = Join-Path $outputDirectory "$($app.id)_$($app.version)_all.ipk"
New-Item -ItemType Directory -Path $outputDirectory -Force | Out-Null

Push-Location $PSScriptRoot
try {
    & $packageCommand $project --no-minify --app-exclude "README.md" --outdir $outputDirectory
    if ($LASTEXITCODE -ne 0) { throw "webOS package build failed." }
    if (-not (Test-Path -LiteralPath $package -PathType Leaf)) {
        throw "webOS package was not found at $package"
    }
    if ($BuildOnly) { return }
    & $installCommand --device $Device $package
    if ($LASTEXITCODE -ne 0) { throw "webOS installation failed. Check the TV connection and Developer Mode." }
    if (-not $NoLaunch) {
        & $launchCommand --device $Device $app.id
        if ($LASTEXITCODE -ne 0) { throw "The app was installed but could not be launched." }
    }
} finally {
    Pop-Location
}
