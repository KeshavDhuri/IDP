<#
.SYNOPSIS
    Safely stops tracked IDP services without terminating unrelated host processes or deleting volumes.
.EXAMPLE
    .\stop.ps1
    .\stop.ps1 -Mode docker
#>
[CmdletBinding()]
param(
    [ValidateSet("native", "docker", "all")]
    [string]$Mode = "native"
)

$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "scripts\idp_lifecycle.ps1")

if ($Mode -in @("native", "all")) {
    Stop-IdpNative -Root $PSScriptRoot
}
if ($Mode -in @("docker", "all")) {
    Stop-IdpDocker -Root $PSScriptRoot
}
