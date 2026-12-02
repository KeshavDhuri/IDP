<#
.SYNOPSIS
    Starts the Intelligent Document Processing (IDP) platform in Native or Docker mode.
.EXAMPLE
    .\start.ps1
    .\start.ps1 -AI
    .\start.ps1 -Mode docker -AI -Build
#>
[CmdletBinding()]
param(
    [ValidateSet("native", "docker")]
    [string]$Mode = "native",
    [switch]$AI,
    [switch]$Build,
    [switch]$NoBrowser,
    [string]$EnvFile = ""
)

$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "scripts\idp_lifecycle.ps1")

if ($Mode -eq "native") {
    Start-IdpNative -Root $PSScriptRoot -EnableAI ([bool]$AI) -OpenBrowser (-not [bool]$NoBrowser) -CustomEnvFile $EnvFile
} else {
    Start-IdpDocker -Root $PSScriptRoot -EnableAI ([bool]$AI) -BuildImages ([bool]$Build) -OpenBrowser (-not [bool]$NoBrowser) -CustomEnvFile $EnvFile
}
