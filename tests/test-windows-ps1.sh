#!/bin/bash
# install.ps1 / uninstall.ps1 (Windows, WSL2): Pester tests with every Windows command mocked, and PSScriptAnalyzer
# with no error. Needs pwsh (brew install powershell) with the Pester 5+ and PSScriptAnalyzer modules; skips without.
set -u
cd "$(dirname "$0")/.."
command -v pwsh >/dev/null 2>&1 || { echo "SKIP pwsh not installed (brew install powershell)"; exit 0; }
pwsh -NoProfile -NonInteractive -Command '
  $ErrorActionPreference = "Stop"
  foreach ($m in "Pester", "PSScriptAnalyzer") { if (-not (Get-Module -ListAvailable $m)) { Write-Output "SKIP module $m missing (Install-Module $m -Scope CurrentUser)"; exit 0 } }
  Import-Module Pester -MinimumVersion 5.0
  $c = New-PesterConfiguration
  $c.Run.Path = @("tests/install-ps1.Tests.ps1", "tests/uninstall-ps1.Tests.ps1"); $c.Run.PassThru = $true; $c.Output.Verbosity = "Normal"
  $r = Invoke-Pester -Configuration $c 6>$null
  $bad = @("install.ps1", "uninstall.ps1" | ForEach-Object { Invoke-ScriptAnalyzer -Path $_ -Severity Error, ParseError })
  $bad | ForEach-Object { Write-Output ("ANALYZER {0}:{1} {2} {3}" -f $_.ScriptName, $_.Line, $_.RuleName, $_.Message) }
  # Windows PowerShell 5.1 runs irm | iex: no syntax newer than 5.1 (??, ?:, &&, ||, ternary) in the scripts.
  $new = @(Select-String -Path install.ps1, uninstall.ps1 -Pattern "\?\?|\s&&\s|\s\|\|\s|\?\s*\S+\s*:" | Where-Object { $_.Line -notmatch "^\s*#" -and $_.Line -notmatch "[`"'\''].*(&&|\|\|).*[`"'\'']" })
  $new | ForEach-Object { Write-Output ("PS7-ONLY {0}:{1} {2}" -f $_.Filename, $_.LineNumber, $_.Line.Trim()) }
  Write-Output ("windows-ps1: Pester {0} passed, {1} failed; analyzer errors {2}; PS7-only lines {3}" -f $r.PassedCount, $r.FailedCount, $bad.Count, $new.Count)
  if ($r.FailedCount -gt 0 -or $bad.Count -gt 0 -or $new.Count -gt 0 -or $r.PassedCount -eq 0) { exit 1 }
'
