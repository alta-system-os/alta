# ci-windows.ps1: runs install.ps1 and uninstall.ps1 for real on a Windows machine without WSL 2 (GitHub-hosted runner).
# Real: the elevated script (wsl --install, logon task), schtasks, conhost --headless, %USERPROFILE%\.wslconfig, powercfg,
# RunOnce, resume.json and state.json, then uninstall.ps1 undoing them. Faked: only what needs a running WSL 2 distribution
# (Invoke-Wsl, Invoke-WslInteractive, Start-AltaKeepalive), because hosted runners have no nested virtualization.
# Changes the machine it runs on (power plan, scheduled tasks, registry): run it on a throwaway VM or CI runner only.
# Usage: powershell -NoProfile -ExecutionPolicy Bypass -File tests\ci-windows.ps1     (exit 0 = all PASS)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version 2.0
$Root = Split-Path -Parent $PSScriptRoot
$env:ALTA_PS_TEST = "1"
. (Join-Path $Root "install.ps1")
Remove-Item env:ALTA_PS_TEST

$script:Fails = 0
function Test-Check {
    param([string]$Name, [bool]$Ok, [string]$Detail = "")
    if ($Ok) { Write-Host "PASS $Name" -ForegroundColor Green }
    else { Write-Host "FAIL $Name $Detail" -ForegroundColor Red; $script:Fails++ }
}
function Write-Info { param([string]$Text) Write-Host "INFO $Text" }
function Get-AcIndex { param([string]$Setting) return Get-AltaPowerIndex -QueryOutput (Invoke-Powercfg -Arguments @("/query", "SCHEME_CURRENT", "SUB_SLEEP", $Setting)).Out }
function Get-RunOnce { return (Get-ItemProperty "HKCU:\Software\Microsoft\Windows\CurrentVersion\RunOnce" -ErrorAction SilentlyContinue | Select-Object -ExpandProperty $AltaRunOnceName -ErrorAction SilentlyContinue) }
function Wait-For { param([scriptblock]$Cond, [int]$Seconds = 20) for ($i = 0; $i -lt $Seconds; $i++) { if (& $Cond) { return $true }; Start-Sleep 1 }; return $false }

# ---------- What this machine is ----------
$wslStatus = & { $ErrorActionPreference = "Continue"; $env:WSL_UTF8 = "1"; $o = & wsl.exe --status 2>&1; "$LASTEXITCODE " + (($o | ForEach-Object { "$_" }) -join " ").Replace([string][char]0, "") }
Write-Info "Windows build $(Get-AltaWinBuild), $(Get-AltaArch), virtualization reported: $(Test-AltaVirtualization)"
Write-Info "wsl --status: $wslStatus"
Write-Info "user $env:USERDOMAIN\$env:USERNAME, session $([Diagnostics.Process]::GetCurrentProcess().SessionId), interactive $([Environment]::UserInteractive)"
$adm = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
Write-Info "administrator: $adm"

# ---------- 1. conhost --headless: a background process with no window ----------
$marker = Join-Path $env:TEMP "alta-headless.txt"
Remove-Item $marker -ErrorAction SilentlyContinue
$p = Start-Process -FilePath "conhost.exe" -PassThru -ArgumentList @("--headless", "powershell.exe", "-NoProfile", "-Command", "Set-Content -Path '$marker' -Value ok; Start-Sleep 120")
Test-Check "conhost --headless starts its command" (Wait-For { Test-Path $marker } 90)
$child = @(Get-CimInstance Win32_Process -Filter "ParentProcessId = $($p.Id)" | Where-Object { $_.Name -eq "powershell.exe" })
Test-Check "conhost --headless keeps the command running" ($child.Count -eq 1)
$p.Refresh()
Test-Check "conhost --headless shows no window" ($p.MainWindowHandle -eq [IntPtr]::Zero) "handle=$($p.MainWindowHandle)"
$child | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue
$v = Start-Process -FilePath "conhost.exe" -PassThru -ArgumentList @("powershell.exe", "-NoProfile", "-Command", "Start-Sleep 30")
Start-Sleep 4; $v.Refresh()
Write-Info "control: conhost without --headless has window handle $($v.MainWindowHandle) (0 means this session has no desktop to show it)"
Get-CimInstance Win32_Process -Filter "ParentProcessId = $($v.Id)" | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Stop-Process -Id $v.Id -Force -ErrorAction SilentlyContinue

# ---------- Setup: values install.ps1 must change and uninstall.ps1 must put back ----------
$wslconfig = Join-Path $env:USERPROFILE ".wslconfig"
$origWslconfig = $null; if (Test-Path $wslconfig) { $origWslconfig = Get-Content -Raw $wslconfig }
Set-Content -Path $wslconfig -Value "[wsl2]`nmemory=4GB`nvmIdleTimeout=60000" -Encoding ASCII
$origStandby = Get-AcIndex "STANDBYIDLE"; $origHibernate = Get-AcIndex "HIBERNATEIDLE"
Write-Info "power before the test: standby-ac $origStandby s, hibernate-ac $origHibernate s"
[void](Invoke-Powercfg -Arguments @("/change", "standby-timeout-ac", "30"))
[void](Invoke-Powercfg -Arguments @("/change", "hibernate-timeout-ac", "45"))
Test-Check "powercfg setup standby 30 min" ((Get-AcIndex "STANDBYIDLE") -eq 1800) "got $(Get-AcIndex 'STANDBYIDLE')"
[void](Invoke-Schtasks -Arguments @("/Delete", "/F", "/TN", $AltaTaskName))
$stateDir = Get-AltaStateDir
Remove-Item (Join-Path $stateDir "*.json") -ErrorAction SilentlyContinue
Clear-AltaRunOnce

# Fakes: a WSL with one Ubuntu, used only where a real WSL 2 distribution is needed.
$script:FakeWslReady = $false
$script:WslCalls = New-Object System.Collections.Generic.List[string]
function Invoke-Wsl {
    param([string[]]$Arguments, [string]$InputText)
    $j = $Arguments -join " "; $script:WslCalls.Add($j)
    if ($j -eq "--status") { if ($script:FakeWslReady) { return @{ Code = 0; Out = "Default Version: 2" } } else { return @{ Code = 1; Out = "WSL is not installed" } } }
    if ($j -eq "-l -q") { return @{ Code = 0; Out = "Ubuntu-24.04" } }
    if ($j -eq "-l -v") { return @{ Code = 0; Out = "  NAME STATE VERSION`n* Ubuntu-24.04 Running 2" } }
    if ($j -match "--exec id -un$") { return @{ Code = 0; Out = "root" } }
    if ($j -match "--exec id -u ") { return @{ Code = 1; Out = "no such user" } }
    if ($j -match "--exec test -f /etc/wsl.conf$") { return @{ Code = 1; Out = "" } }
    return @{ Code = 0; Out = "" }
}
function Invoke-WslInteractive { param([string[]]$Arguments) $script:WslCalls.Add("INTERACTIVE " + ($Arguments -join " ")); $script:WslEnvSeen = $env:WSLENV; return 0 }
function Start-AltaKeepalive { param([string]$Distro) $script:WslCalls.Add("KEEPALIVE $Distro") }
function Read-AltaSecret { param([string]$Prompt) return "ci-only-password" }
function Read-AltaYesNo { param([string]$Prompt) return $false }
function Restart-AltaComputer { throw "install.ps1 tried to restart the CI machine" }
if (-not (Test-AltaVirtualization)) { Write-Info "this runner reports virtualization off: faking it on for the rest of the test"; function Test-AltaVirtualization { return $true } }

# ---------- 2. WSL not there yet: the real elevated script, logon task, RunOnce and resume ----------
$env:ALTA_MODEL = "local"; $env:ALTA_OWNER = "test"
$t0 = Get-Date
$rc = Invoke-AltaInstall -ArgList @()
Write-Info "install.ps1 without WSL took $([int]((Get-Date) - $t0).TotalSeconds) s"
Test-Check "install.ps1 without WSL returns 0 (waits for a restart)" ($rc -eq 0) "rc=$rc"
$xmlText = (Invoke-Schtasks -Arguments @("/Query", "/TN", $AltaTaskName, "/XML")).Out
Test-Check "logon task created by the elevated script" ($xmlText -match "<Task") $xmlText
if ($xmlText -match "<Task") {
    $x = [xml]($xmlText -replace '^[^<]*', '')
    Test-Check "logon task: trigger at logon" ($null -ne $x.Task.Triggers.LogonTrigger)
    Test-Check "logon task: only when the user is signed in (/IT)" ($x.Task.Principals.Principal.LogonType -eq "InteractiveToken") $x.Task.Principals.Principal.LogonType
    $rl = $x.Task.Principals.Principal.SelectSingleNode("*[local-name()='RunLevel']")   # absent = LeastPrivilege
    Test-Check "logon task: not elevated" ($null -eq $rl -or $rl.InnerText -eq "LeastPrivilege") "$(if ($rl) { $rl.InnerText })"
    Test-Check "logon task: runs conhost.exe" ($x.Task.Actions.Exec.Command -eq "conhost.exe") $x.Task.Actions.Exec.Command
    Test-Check "logon task: headless keepalive arguments" ($x.Task.Actions.Exec.Arguments -eq "--headless wsl.exe -d Ubuntu-24.04 --exec sleep infinity") $x.Task.Actions.Exec.Arguments
}
Test-Check "RunOnce set to resume after the restart" ("$(Get-RunOnce)" -like "*irm https://os.altasystem.ai/install.ps1 | iex*") "$(Get-RunOnce)"
$resume = Read-AltaJson -Path (Join-Path $stateDir "resume.json")
Test-Check "resume.json keeps ALTA_MODEL and ALTA_OWNER" ($resume["ALTA_MODEL"] -eq "local" -and $resume["ALTA_OWNER"] -eq "test")

# ---------- 3. A task of the same shape really starts its command headless ----------
$probe = "Alta System CI probe"
$probeMarker = Join-Path $env:TEMP "alta-task-probe.txt"
Remove-Item $probeMarker -ErrorAction SilentlyContinue
$tr = "conhost.exe --headless powershell.exe -NoProfile -Command Set-Content -Path $probeMarker -Value ok"
$c = Invoke-Schtasks -Arguments @("/Create", "/F", "/TN", $probe, "/SC", "ONLOGON", "/RU", "$env:USERDOMAIN\$env:USERNAME", "/IT", "/RL", "LIMITED", "/TR", $tr)
Test-Check "probe task created (same flags as the keepalive)" ($c.Code -eq 0) $c.Out
$r = Invoke-Schtasks -Arguments @("/Run", "/TN", $probe)
Write-Info "schtasks /Run probe: $($r.Code) $($r.Out)"
if (Wait-For { Test-Path $probeMarker } 30) { Test-Check "probe task ran its headless command" $true }
else { Write-Info "probe task did not run: a /IT task needs the user signed in interactively, which this runner may not be (not proved here)" }
[void](Invoke-Schtasks -Arguments @("/Delete", "/F", "/TN", $probe))

# ---------- 4. After the restart: WSL on, the rest of install.ps1 with real .wslconfig and powercfg ----------
$script:FakeWslReady = $true
Remove-Item env:ALTA_MODEL; Remove-Item env:ALTA_OWNER   # resume.json must bring them back
$rc = Invoke-AltaInstall -ArgList @()
Test-Check "install.ps1 after the restart returns 0" ($rc -eq 0) "rc=$rc"
Test-Check "resume.json brought ALTA_MODEL back" ($env:ALTA_MODEL -eq "local")
Test-Check "ALTA_* passed to Linux through WSLENV" ("$script:WslEnvSeen" -match "ALTA_MODEL/u" -and "$script:WslEnvSeen" -match "ALTA_OWNER/u" -and "$script:WslEnvSeen" -match "ALTA_INSTALL_URL/u") "$script:WslEnvSeen"
$wc = Get-Content -Raw $wslconfig
Test-Check ".wslconfig: vmIdleTimeout=-1, memory kept" ($wc -match "(?m)^vmIdleTimeout=-1\s*$" -and $wc -match "(?m)^memory=4GB\s*$") $wc
Test-Check "powercfg: standby on AC off" ((Get-AcIndex "STANDBYIDLE") -eq 0) "got $(Get-AcIndex 'STANDBYIDLE')"
Test-Check "powercfg: hibernate on AC off" ((Get-AcIndex "HIBERNATEIDLE") -eq 0) "got $(Get-AcIndex 'HIBERNATEIDLE')"
Test-Check "RunOnce cleared after success" (-not (Get-RunOnce))
Test-Check "resume.json removed after success" (-not (Test-Path (Join-Path $stateDir "resume.json")))
$st = Read-AltaJson -Path (Join-Path $stateDir "state.json")
Test-Check "state.json keeps the old values" ("$($st['wslconfig_previous'])" -eq "60000" -and [int]$st["power_standby_ac"] -eq 1800 -and [int]$st["power_hibernate_ac"] -eq 2700) (($st.Keys | ForEach-Object { "$_=$($st[$_])" }) -join " ")
Test-Check "keepalive started" ($script:WslCalls -contains "KEEPALIVE Ubuntu-24.04")
Test-Check "password went through stdin, never argv" (-not ($script:WslCalls | Where-Object { $_ -match "ci-only-password" }))

# ---------- 5. uninstall.ps1, for real, in its own process ----------
$out = & powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $Root "uninstall.ps1") 2>&1 | ForEach-Object { "$_" }
$out | ForEach-Object { Write-Host "    | $_" }
Test-Check "uninstall.ps1 says Done" (($out -join "`n") -match "Done\.")
Test-Check "uninstall: logon task gone" ((Invoke-Schtasks -Arguments @("/Query", "/TN", $AltaTaskName)).Code -ne 0)
$wc = ""; if (Test-Path $wslconfig) { $wc = Get-Content -Raw $wslconfig }
Test-Check "uninstall: .wslconfig back to vmIdleTimeout=60000, memory kept" ($wc -match "(?m)^vmIdleTimeout=60000\s*$" -and $wc -match "(?m)^memory=4GB\s*$") $wc
Test-Check "uninstall: standby on AC back to 30 min" ((Get-AcIndex "STANDBYIDLE") -eq 1800) "got $(Get-AcIndex 'STANDBYIDLE')"
Test-Check "uninstall: hibernate on AC back to 45 min" ((Get-AcIndex "HIBERNATEIDLE") -eq 2700) "got $(Get-AcIndex 'HIBERNATEIDLE')"
Test-Check "uninstall: no RunOnce" (-not (Get-RunOnce))
Test-Check "uninstall: state.json removed" (-not (Test-Path (Join-Path $stateDir "state.json")))

# ---------- Put the machine back ----------
if ($null -ne $origStandby) { [void](Invoke-Powercfg -Arguments @("/change", "standby-timeout-ac", "$([int][Math]::Ceiling($origStandby / 60))")) }
if ($null -ne $origHibernate) { [void](Invoke-Powercfg -Arguments @("/change", "hibernate-timeout-ac", "$([int][Math]::Ceiling($origHibernate / 60))")) }
if ($null -ne $origWslconfig) { Set-Content -Path $wslconfig -Value $origWslconfig.TrimEnd() -Encoding ASCII } else { Remove-Item $wslconfig -ErrorAction SilentlyContinue }

Write-Host ""
if ($script:Fails -eq 0) { Write-Host "ci-windows: all PASS" -ForegroundColor Green; exit 0 }
Write-Host "ci-windows: $script:Fails FAIL" -ForegroundColor Red; exit 1
