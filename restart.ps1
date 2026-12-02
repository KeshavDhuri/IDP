<#
.SYNOPSIS
    Restarts the IDP platform cleanly in Native or Docker mode.
.EXAMPLE
    .\restart.ps1
    .\restart.ps1 -AI -NoBrowser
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
    Stop-IdpNative -Root $PSScriptRoot
    Start-IdpNative -Root $PSScriptRoot -EnableAI ([bool]$AI) -OpenBrowser (-not [bool]$NoBrowser) -CustomEnvFile $EnvFile
} else {
    Stop-IdpDocker -Root $PSScriptRoot
    Start-IdpDocker -Root $PSScriptRoot -EnableAI ([bool]$AI) -BuildImages ([bool]$Build) -OpenBrowser (-not [bool]$NoBrowser) -CustomEnvFile $EnvFile
}
