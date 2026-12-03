# uninstall.ps1 (Alta System OS): removes, on the Windows side, what install.ps1 added.
#
# Usage (Windows PowerShell, as your normal user):
#   irm https://os.altasystem.ai/uninstall.ps1 | iex
#   & ([scriptblock]::Create((irm https://os.altasystem.ai/uninstall.ps1))) --remove-distro
#
# Removes: the logon task "Alta System WSL keepalive" (one administrator prompt if Windows asks for it), the running
# keepalive, the RunOnce resume entry and resume.json, vmIdleTimeout in %USERPROFILE%\.wslconfig (back to what it was),
# the sleep settings on AC power (back to the values install.ps1 found), and /etc/sudoers.d/alta-install if a stopped
# install left it. The Linux distribution and everything in it (your Alta, its memory) stay, unless you pass
# --remove-distro AND type its name to confirm: that runs wsl --unregister, which cannot be undone.
# WSL itself and /etc/wsl.conf (systemd=true) stay: other Linux tools may rely on them.

$AltaTaskName = "Alta System WSL keepalive"
$AltaRunOnceName = "AltaSystemInstall"

function Invoke-Wsl {
    param([string[]]$Arguments)
    $ErrorActionPreference = "Continue"
    $env:WSL_UTF8 = "1"
    $out = & wsl.exe @Arguments 2>&1
    $code = $LASTEXITCODE
    return @{ Code = $code; Out = ((($out | ForEach-Object { "$_" }) -join "`n").Replace([string][char]0, "")) }
}

function Invoke-Powercfg {
    param([string[]]$Arguments)
    $ErrorActionPreference = "Continue"
    $out = & powercfg.exe @Arguments 2>&1
    return @{ Code = $LASTEXITCODE; Out = (($out | ForEach-Object { "$_" }) -join "`n") }
}

function Invoke-Schtasks {
    param([string[]]$Arguments)
    $ErrorActionPreference = "Continue"
    $out = & schtasks.exe @Arguments 2>&1
    return @{ Code = $LASTEXITCODE; Out = (($out | ForEach-Object { "$_" }) -join "`n") }
}

function Invoke-Elevated {
    param([string]$ScriptText)
    $encoded = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($ScriptText))
    $p = Start-Process -FilePath "powershell.exe" -Verb RunAs -Wait -PassThru `
        -ArgumentList @("-NoProfile", "-ExecutionPolicy", "Bypass", "-EncodedCommand", $encoded)
    return $p.ExitCode
}

function Clear-AltaRunOnce {
    Remove-ItemProperty -Path "HKCU:\Software\Microsoft\Windows\CurrentVersion\RunOnce" -Name $AltaRunOnceName -ErrorAction SilentlyContinue
}

function Stop-AltaKeepalive {
    Get-CimInstance Win32_Process -Filter "Name = 'wsl.exe'" -ErrorAction SilentlyContinue |
        Where-Object { $_.CommandLine -like "*--exec sleep infinity*" } |
        ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
}

function Read-AltaLine { param([string]$Prompt) return (Read-Host -Prompt $Prompt) }

function Write-AltaOk { param([string]$Text) Write-Host "    ok  $Text" -ForegroundColor Green }
function Write-AltaWarn { param([string]$Text) Write-Host "    !   $Text" -ForegroundColor Yellow }

function Remove-AltaIniKey {
    # Removes key from [section] (or sets it back to Previous when that is not empty). Returns @{ Text; Changed }.
    param([string]$Text, [string]$Section, [string]$Key, [string]$Previous)
    $out = New-Object System.Collections.Generic.List[string]
    $in = $false; $changed = $false
    foreach ($l in ($Text.Replace("`r", "") -split "`n")) {
        $t = $l.Trim()
        if ($t -match "^\[(.+)\]$") { $in = ($Matches[1].Trim() -ieq $Section) }
        elseif ($in -and $t -match "^([^#;=]+?)\s*=" -and $Matches[1].Trim() -ieq $Key) {
            $changed = $true
            if ($Previous) { $out.Add("$Key=$Previous") }
            continue
        }
        $out.Add($l)
    }
    # Drop a section install.ps1 left empty.
    $text = ($out -join "`n") -replace "(?m)^\[$Section\]\s*(?=\n\[|\n*\z)", ""
    return @{ Text = ($text.Trim("`n") + "`n"); Changed = $changed }
}

function Invoke-AltaUninstall {
    param([string[]]$ArgList)
    Set-StrictMode -Version 2.0
    $ErrorActionPreference = "Stop"
    $removeDistro = $false
    foreach ($a in $ArgList) {
        if ($a -eq "--remove-distro") { $removeDistro = $true }
        else { Write-Host "uninstall.ps1: unknown argument $a (only --remove-distro is accepted)" -ForegroundColor Red; return 2 }
    }
    $stateDir = Join-Path $env:LOCALAPPDATA "Alta"
    $statePath = Join-Path $stateDir "state.json"
    $state = @{}
    if (Test-Path $statePath) {
        $obj = Get-Content -Raw -Path $statePath | ConvertFrom-Json
        foreach ($p in $obj.PSObject.Properties) { $state[$p.Name] = $p.Value }
    }
    $distro = "Ubuntu-24.04"; if ($state.ContainsKey("distro")) { $distro = $state.distro }

    Write-Host "==> Removing what install.ps1 added" -ForegroundColor Cyan
    if ((Invoke-Schtasks -Arguments @("/Query", "/TN", $AltaTaskName)).Code -eq 0) {
        if ((Invoke-Schtasks -Arguments @("/Delete", "/F", "/TN", $AltaTaskName)).Code -ne 0) {
            [void](Invoke-Elevated -ScriptText "& schtasks.exe /Delete /F /TN '$AltaTaskName' | Out-Null; exit `$LASTEXITCODE")
        }
        if ((Invoke-Schtasks -Arguments @("/Query", "/TN", $AltaTaskName)).Code -eq 0) { Write-AltaWarn "the logon task is still there: delete '$AltaTaskName' in Task Scheduler" }
        else { Write-AltaOk "logon task removed" }
    }
    Stop-AltaKeepalive
    Clear-AltaRunOnce
    $resume = Join-Path $stateDir "resume.json"
    if (Test-Path $resume) { Remove-Item -Path $resume -Force }
    Write-AltaOk "keepalive stopped, no pending resume"

    $wslconfig = Join-Path $env:USERPROFILE ".wslconfig"
    if ($state.ContainsKey("wslconfig_previous") -and (Test-Path $wslconfig)) {
        $r = Remove-AltaIniKey -Text (Get-Content -Raw -Path $wslconfig) -Section "wsl2" -Key "vmIdleTimeout" -Previous "$($state.wslconfig_previous)"
        if ($r.Changed) {
            if ($r.Text.Trim()) { Set-Content -Path $wslconfig -Value $r.Text.TrimEnd("`n") -Encoding ASCII }
            else { Remove-Item -Path $wslconfig -Force }
        }
        Write-AltaOk ".wslconfig: vmIdleTimeout back to what it was"
    }
    foreach ($pair in @(@("standby-timeout-ac", "power_standby_ac"), @("hibernate-timeout-ac", "power_hibernate_ac"))) {
        if ($state.ContainsKey($pair[1])) {
            # powercfg /change takes minutes; install.ps1 kept the seconds powercfg /query showed.
            $minutes = [int][Math]::Ceiling([int]$state[$pair[1]] / 60)
            [void](Invoke-Powercfg -Arguments @("/change", $pair[0], "$minutes"))
        }
    }
    Write-AltaOk "sleep on AC power back to what it was"

    $list = @((Invoke-Wsl -Arguments @("-l", "-q")).Out -split "`n" | ForEach-Object { $_.Trim() } | Where-Object { $_ })
    if ($list -contains $distro) {
        [void](Invoke-Wsl -Arguments @("-d", $distro, "-u", "root", "--exec", "rm", "-f", "/etc/sudoers.d/alta-install", "/etc/sudoers.d/alta-install.tmp"))
        if ($removeDistro) {
            Write-Host ""
            Write-Host "    This deletes $distro and everything in it (your Alta, its memory, your files there). It cannot be undone." -ForegroundColor Yellow
            $typed = Read-AltaLine -Prompt "    Type $distro to delete it, or press Enter to keep it"
            if ($typed -ceq $distro) {
                $r = Invoke-Wsl -Arguments @("--unregister", $distro)
                if ($r.Code -eq 0) { Write-AltaOk "$distro deleted" } else { Write-AltaWarn "wsl --unregister $distro failed: $($r.Out)" }
            }
            else { Write-AltaOk "$distro kept" }
        }
        else { Write-AltaOk "$distro kept (to delete it too: run this with --remove-distro)" }
    }
    if (Test-Path $statePath) { Remove-Item -Path $statePath -Force }
    Write-Host "Done." -ForegroundColor Green
    return 0
}

if (-not $env:ALTA_PS_TEST) {
    $global:LASTEXITCODE = Invoke-AltaUninstall -ArgList @($args)
}
