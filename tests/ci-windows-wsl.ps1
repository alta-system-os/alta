# ci-windows-wsl.ps1: the whole install, for real, on a Windows machine that runs WSL 2 (GitHub windows-latest has nested
# virtualization). install.ps1 installs Ubuntu, the user, systemd, .wslconfig, power, the logon task, then install.sh
# from os.altasystem.ai with a local model and no real accounts. Then it proves:
#   1. the logon task starts the keepalive headless (conhost --headless wsl.exe ... sleep infinity) and WSL stays up idle;
#   2. Windows reaches the Alta window served on WSL's 127.0.0.1 (the URL install.sh opens in the Windows browser);
#   3. uninstall.ps1 removes the Windows side.
# Only the prompts are answered by the test (the Linux password, yes to install.sh's questions through a pty).
# Changes the machine it runs on: CI runners or throwaway VMs only.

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
function Get-Keepalive { return @(Get-CimInstance Win32_Process -Filter "Name = 'wsl.exe'" | Where-Object { $_.CommandLine -like "*--exec sleep infinity*" }) }
function Get-DistroState {
    param([string]$Distro)
    $l = (Invoke-Wsl -Arguments @("-l", "-v")).Out
    foreach ($line in ($l -split "`n")) { $c = @(($line.Trim().TrimStart("*").Trim()) -split "\s+"); if ($c.Count -ge 3 -and $c[0] -eq $Distro) { return $c[1] } }
    return "absent"
}

$distro = "Ubuntu-24.04"
$script:Watcher = $null
$env:ALTA_MODEL = "local"; $env:ALTA_LOCAL_MODEL = "qwen3:0.6b"; $env:ALTA_OWNER = "test"; $env:ALTA_GROUP = "test-os"
$env:ALTA_TELEGRAM = "skip"; $env:ALTA_NO_ANIM = "1"; $env:SKIP_GUI_APPS = "1"
# This branch's install.sh and Engine (the CI commit), not the published release: the fixes under test are in both.
if ($env:GITHUB_SHA) {
    $env:ALTA_INSTALL_URL = "https://raw.githubusercontent.com/alta-system-os/alta/$($env:GITHUB_SHA)/install.sh"
    $env:ALTA_ENGINE_SHA = $env:GITHUB_SHA
}
$script:Password = [Convert]::ToBase64String((1..18 | ForEach-Object { [byte](Get-Random -Maximum 256) }))

$script:RealWslInteractive = ${function:Invoke-WslInteractive}
# Prompts only.
function Read-AltaSecret { param([string]$Prompt) return $script:Password }
function Read-AltaYesNo { param([string]$Prompt) Write-Info "prompt answered no: $Prompt"; return $false }
function Restart-AltaComputer { throw "install.ps1 asked for a restart: this runner should already have WSL" }

# install.sh needs a terminal: run the same command (same user, same WSLENV) under `script` (a pty) with "y" answers,
# one every 2 s (with `yes`, script was SIGKILLed mid-install: it can buffer all the input the program does not read).
# A wslview shim records the URL install.sh opens instead of opening a browser, and Windows fetches it while it is live.
function Invoke-WslInteractive {
    param([string[]]$Arguments)
    $user = $Arguments[[Array]::IndexOf($Arguments, "-u") + 1]
    $shim = "#!/bin/sh`necho `"`$1`" > /tmp/alta-opened-url`n"
    [void](Invoke-Wsl -Arguments @("-d", $distro, "-u", "root", "--exec", "sh", "-c", "$AltaStdinClean > /usr/local/bin/wslview && chmod 755 /usr/local/bin/wslview && rm -f /tmp/alta-opened-url") -InputText $shim)
    $run = "#!/bin/bash`ncd ~`nwhile sleep 2; do echo y; done | script -qfec 'curl -fsSL `"`$ALTA_INSTALL_URL`" | bash' /tmp/alta-install.typescript >/dev/null 2>&1`n"
    [void](Invoke-Wsl -Arguments @("-d", $distro, "-u", "root", "--exec", "sh", "-c", "$AltaStdinClean > /tmp/alta-ci-run.sh && chmod 755 /tmp/alta-ci-run.sh") -InputText $run)
    $script:Watcher = Start-Job -ArgumentList $distro -ScriptBlock {
        param($d)
        $env:WSL_UTF8 = "1"
        for ($i = 0; $i -lt 1800; $i++) {
            $u = ((& wsl.exe -d $d -u root --exec cat /tmp/alta-opened-url 2>$null) -join "").Replace([string][char]0, "").Trim()
            if ($u -match "^http://127\.0\.0\.1:\d+") {
                $code = (& curl.exe -s -o NUL -w "%{http_code}" --max-time 10 $u)
                $page = (& curl.exe -s -L --max-time 10 -c "$env:TEMP\alta-cookies.txt" -b "$env:TEMP\alta-cookies.txt" ($u -replace "\?.*$", ""))
                return @{ Url = ($u -replace "token=[^&]+", "token=..."); Code = "$code"; Page = ("$page".Length) }
            }
            Start-Sleep 1
        }
        return @{ Url = ""; Code = ""; Page = 0 }
    }
    $i = [Array]::IndexOf($Arguments, "--exec")
    $a = @($Arguments[0..$i]) + @("bash", "/tmp/alta-ci-run.sh")
    # Same child process as install.ps1's Invoke-WslInteractive, but watched: progress every minute, and a deadline
    # under the job's timeout so a hang still prints where it hung.
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = "wsl.exe"; $psi.UseShellExecute = $false
    $psi.Arguments = (@($a | ForEach-Object { if ($_ -match '[\s"]') { '"' + ($_ -replace '"', '\"') + '"' } else { $_ } }) -join " ")
    $p = [System.Diagnostics.Process]::Start($psi)
    $deadline = (Get-Date).AddMinutes(60)
    while (-not $p.WaitForExit(60000)) {
        $last = (Invoke-Wsl -Arguments @("-d", $distro, "-u", "root", "--exec", "sh", "-c", "tr -d '\r' < /tmp/alta-install.typescript | sed -E 's/(y ?){3,}//g; /^[[:space:]]*$/d' | tail -n 2")).Out
        Write-Info "install.sh at $([int]((Get-Date) - $t0).TotalMinutes) min: $($last -replace "`n", ' | ')"
        if ((Get-Date) -gt $deadline) {
            $ps = (Invoke-Wsl -Arguments @("-d", $distro, "-u", "root", "--exec", "sh", "-c", "ps -eo pid,ppid,etime,stat,rss,args --forest | cut -c1-200 | tail -n 40")).Out
            Write-Info "install.sh still running after 60 min, processes:`n$ps"
            $p.Kill(); [void]$p.WaitForExit(10000)
            return 124
        }
    }
    return $p.ExitCode
}

Write-Info "Windows build $(Get-AltaWinBuild), $(Get-AltaArch); wsl --status code $((Invoke-Wsl -Arguments @('--status')).Code)"
if ((Invoke-Wsl -Arguments @("-l", "-q")).Out -match $distro) { Write-Info "$distro already there: unregistering it so install.ps1 installs it"; [void](Invoke-Wsl -Arguments @("--unregister", $distro)) }

# ---------- The install ----------
$t0 = Get-Date
$rc = Invoke-AltaInstall -ArgList @()
Write-Info "install.ps1 took $([int]((Get-Date) - $t0).TotalMinutes) min"
Test-Check "install.ps1 (and install.sh inside WSL) exit 0" ($rc -eq 0) "rc=$rc"
if ($rc -ne 0) {
    # Why it stopped: the kernel's last words (OOM killer, segfaults).
    $d = Invoke-Wsl -Arguments @("-d", $distro, "-u", "root", "--exec", "sh", "-c", "dmesg | grep -iE 'killed process|out of memory|oom' | tail -5; free -m")
    Write-Info "kernel: $($d.Out -replace "`n", ' | ')"
    $l = Invoke-Wsl -Arguments @("-d", $distro, "-u", "root", "--exec", "sh", "-c", "f=`$(ls -t /home/*/.local/state/alta/logs/alta-system-install-*.log | head -1); grep -inE 'error|fail|required' `"`$f`" | tail -n 20; echo ...; tail -n 60 `"`$f`"")
    Write-Host "---- end of the install log ----"; Write-Host $l.Out; Write-Host "----"
}
$log = (Invoke-Wsl -Arguments @("-d", $distro, "-u", "root", "--exec", "sh", "-c", "tr -d '\r' < /tmp/alta-install.typescript | sed -E 's/(y ?){3,}//g; /^[[:space:]]*$/d' | tail -n 120")).Out
Write-Host "---- end of install.sh output ----"; Write-Host $log; Write-Host "----"
# No channel (ALTA_TELEGRAM=skip) and a local model: the whole install runs with no question on the terminal.
$all = (Invoke-Wsl -Arguments @("-d", $distro, "-u", "root", "--exec", "sh", "-c", "tr -d '\r' < /tmp/alta-install.typescript")).Out
Test-Check "no interactive OpenClaw wizard (local model, no channel)" ($all -notmatch "OpenClaw setup opens on this terminal")
$warn = @(($all -split "`n") | Where-Object { $_ -match "^\s*!!" } | ForEach-Object { $_.Trim() } | Select-Object -Unique)
Write-Info "install.sh warnings ($($warn.Count)): $($warn -join ' | ')"
Test-Check "$distro registered and on WSL 2" ((Get-AltaWslVersion -VerboseList (Invoke-Wsl -Arguments @("-l", "-v")).Out -Distro $distro) -eq 2)
$conf = (Invoke-Wsl -Arguments @("-d", $distro, "-u", "root", "--exec", "cat", "/etc/wsl.conf")).Out
Test-Check "/etc/wsl.conf: systemd=true" ($conf -match "(?m)^systemd=true")
Test-Check "systemd runs in $distro" ((Invoke-Wsl -Arguments @("-d", $distro, "--exec", "test", "-d", "/run/systemd/system")).Code -eq 0)
Test-Check "sudoers drop-in removed" ((Invoke-Wsl -Arguments @("-d", $distro, "-u", "root", "--exec", "test", "-e", "/etc/sudoers.d/alta-install")).Code -ne 0)
$wcPath = Join-Path $env:USERPROFILE ".wslconfig"
Test-Check ".wslconfig: vmIdleTimeout=-1" ((Test-Path $wcPath) -and ((Get-Content -Raw $wcPath) -match "(?m)^vmIdleTimeout=-1"))

# ---------- 2. The Alta window from Windows ----------
if ($script:Watcher) {
    $w = Receive-Job -Job $script:Watcher -Wait -AutoRemoveJob
    Write-Info "install.sh opened $($w.Url) ; Windows got HTTP $($w.Code), page $($w.Page) bytes"
    Test-Check "install.sh asked Windows to open the Alta window" ([bool]$w.Url)
    Test-Check "Windows reached the Alta window on WSL's 127.0.0.1" ($w.Code -match "^(200|30[0-9])$") "code=$($w.Code)"
}

# ---------- 1. The logon task keeps WSL running, headless ----------
Get-Keepalive | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Start-Sleep 2
$r = Invoke-Schtasks -Arguments @("/Run", "/TN", $AltaTaskName)
Write-Info "schtasks /Run: $($r.Out)"
$k = @(); for ($i = 0; $i -lt 30 -and $k.Count -eq 0; $i++) { Start-Sleep 1; $k = @(Get-Keepalive) }
Test-Check "logon task started the keepalive" ($k.Count -ge 1)
if ($k.Count -ge 1) {
    $parent = Get-CimInstance Win32_Process -Filter "ProcessId = $($k[0].ParentProcessId)" -ErrorAction SilentlyContinue
    Test-Check "keepalive runs under conhost --headless" ($parent -and $parent.Name -eq "conhost.exe" -and $parent.CommandLine -match "--headless") "$(if ($parent) { $parent.CommandLine })"
    Test-Check "keepalive has no window" ((Get-Process -Id $parent.ProcessId).MainWindowHandle -eq [IntPtr]::Zero)
}
Write-Info "waiting 150 s with no other WSL session"
Start-Sleep 150
Test-Check "$distro still Running after 150 s idle" ((Get-DistroState $distro) -eq "Running") (Get-DistroState $distro)
$units = (Invoke-Wsl -Arguments @("-d", $distro, "-u", "root", "--exec", "sh", "-c", "systemctl --machine=`$(getent passwd 1000 | cut -d: -f1)@ --user list-units --type=service --state=running --no-legend --plain | cut -d' ' -f1")).Out
Write-Info "user services running: $($units -replace "`n", ' ')"

# Control: without the keepalive, does WSL stop by itself?
Get-Keepalive | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Start-Sleep 120
Write-Info "control: 120 s after stopping the keepalive, $distro is $(Get-DistroState $distro)"

# ---------- 3. uninstall.ps1 ----------
[void](Invoke-Schtasks -Arguments @("/Run", "/TN", $AltaTaskName)); Start-Sleep 8
$out = & powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $Root "uninstall.ps1") 2>&1 | ForEach-Object { "$_" }
$out | ForEach-Object { Write-Host "    | $_" }
Test-Check "uninstall.ps1 says Done" (($out -join "`n") -match "Done\.")
Test-Check "uninstall: logon task gone" ((Invoke-Schtasks -Arguments @("/Query", "/TN", $AltaTaskName)).Code -ne 0)
Start-Sleep 2
Test-Check "uninstall: keepalive stopped" (@(Get-Keepalive).Count -eq 0)
Test-Check "uninstall: $distro kept" ((Invoke-Wsl -Arguments @("-l", "-q")).Out -match $distro)

Write-Host ""
if ($script:Fails -eq 0) { Write-Host "ci-windows-wsl: all PASS" -ForegroundColor Green; exit 0 }
Write-Host "ci-windows-wsl: $script:Fails FAIL" -ForegroundColor Red; exit 1
