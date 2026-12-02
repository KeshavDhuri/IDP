<#
.SYNOPSIS
    Reports liveness, ports, PIDs, OCR/AI status, and container status for IDP deployment modes.
.EXAMPLE
    .\status.ps1
    .\status.ps1 -Mode all
#>
[CmdletBinding()]
param(
    [ValidateSet("native", "docker", "all")]
    [string]$Mode = "all"
)

$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "scripts\idp_lifecycle.ps1")

if ($Mode -in @("native", "all")) {
    Get-IdpNativeStatus -Root $PSScriptRoot
}
if ($Mode -in @("docker", "all")) {
    Get-IdpDockerStatus -Root $PSScriptRoot
}
