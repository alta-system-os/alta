# install.ps1 (Alta System OS): sets up a Windows PC to run Alta System inside WSL2 (Ubuntu), then runs install.sh there.
#
# Usage (Windows PowerShell, as your normal user, NOT "Run as administrator"):
#   irm https://os.altasystem.ai/install.ps1 | iex
#   & ([scriptblock]::Create((irm https://os.altasystem.ai/install.ps1))) --answers <base64url JSON>
# Env: ALTA_ANSWERS (same as --answers), ALTA_ENGINE_SHA (default: the release install.sh pins, ENGINE_SHA_RELEASE),
#      ALTA_WSL_DISTRO (default: an existing Ubuntu, else Ubuntu-24.04), ALTA_WSL_USER (default: your Windows user name),
#      and the other ALTA_* of install.sh (ALTA_MODEL, ALTA_OWNER...), passed on to it through the environment.
#
# Re-runnable: every step checks before acting.
#  1. Windows 10 22H2 (build 19045) or 11, x64 or arm64, virtualization on.
#  2. One administrator prompt (UAC), only when something needs it: the WSL feature (wsl --install --no-distribution)
#     and the logon task that keeps Alta running. If Windows must restart, the install resumes by itself after the
#     restart (RunOnce, current user); the non-secret settings wait in %LOCALAPPDATA%\Alta\resume.json.
#  3. Ubuntu-24.04 (wsl --install --no-launch), or the Ubuntu you already have, on WSL 2.
#  4. Your Linux user: the one the distribution already has, or a new one (your password asked once, handed to
#     chpasswd on stdin; sudo is not asked again during this install).
#  5. /etc/wsl.conf: [boot] systemd=true (Alta's services are systemd --user units), then wsl --shutdown if it changed.
#  6. Kept running: %USERPROFILE%\.wslconfig vmIdleTimeout=-1, a logon task holding the distribution open, and no sleep
#     on AC power (powercfg; the previous values are kept for uninstall.ps1).
#  7. install.sh inside the distribution (curl https://os.altasystem.ai/install | bash), on this console.
# Secrets never pass through argv, a file or the log: the Linux password goes to chpasswd on stdin, and the Telegram
# token is typed into install.sh / the Alta window inside Linux, never read here.
# uninstall.ps1 removes what this script adds; it removes the distribution only if you confirm.

$AltaInstallPs1Url = "https://os.altasystem.ai/install.ps1"
$AltaInstallShUrl = "https://os.altasystem.ai/install"
$AltaDefaultDistro = "Ubuntu-24.04"
$AltaTaskName = "Alta System WSL keepalive"
$AltaRunOnceName = "AltaSystemInstall"
$AltaMinBuild = 19045
# Linux-side filter for text piped from Windows PowerShell 5.1: drops the UTF-8 BOM it prepends and the CR of each line.
$AltaStdinClean = 'sed -e ''1s/^\xEF\xBB\xBF//'' -e ''s/\r$//'''
# The ALTA_* install.sh reads, passed on through WSLENV (env, never argv). Secrets are not in this list.
$AltaForwardVars = @("ALTA_ANSWERS", "ALTA_ENGINE_SHA", "ALTA_WITH", "ALTA_MODEL", "ALTA_LOCAL_MODEL", "ALTA_OWNER",
    "ALTA_GROUP", "ALTA_BOOTSTRAP_COMPANY", "ALTA_COMPUTER_NAME", "ALTA_HOST_NAME", "ALTA_TELEGRAM", "ALTA_NO_ANIM",
    "ALTA_NO_WELCOME", "SKIP_OPENCLAW_APP", "SKIP_GUI_APPS", "SKIP_BOOTSTRAP", "SKIP_OPENCLAW_SETUP")

# ---------- Wrappers around the system (mocked by tests/install-ps1.Tests.ps1) ----------
function Invoke-Wsl {
    # wsl.exe with UTF-8 output; optional stdin text (LF line ends). Returns @{ Code; Out }.
    # Windows PowerShell 5.1 pipes text with a UTF-8 BOM and CRLF ends: the Linux side reads stdin through $AltaStdinClean.
    param([string[]]$Arguments, [string]$InputText)
    $ErrorActionPreference = "Continue"   # 5.1 turns native stderr into errors under Stop
    $env:WSL_UTF8 = "1"
    $OutputEncoding = New-Object System.Text.UTF8Encoding($false)
    if ($PSBoundParameters.ContainsKey("InputText")) { $out = $InputText.Replace("`r", "") | & wsl.exe @Arguments 2>&1 }
    else { $out = & wsl.exe @Arguments 2>&1 }
    $code = $LASTEXITCODE
    $text = (($out | ForEach-Object { "$_" }) -join "`n").Replace([string][char]0, "")
    return @{ Code = $code; Out = $text }
}

function Invoke-WslInteractive {
    # wsl.exe on this console (install.sh needs the terminal). Returns the exit code.
    # Not `& wsl.exe` inside a function: PowerShell would capture its output as the function's return value (nothing on
    # screen during the install, and an array instead of the exit code). A child process keeps the console as is.
    param([string[]]$Arguments)
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = "wsl.exe"
    $psi.UseShellExecute = $false
    $psi.Arguments = (@($Arguments | ForEach-Object { if ($_ -match '[\s"]') { '"' + ($_ -replace '"', '\"') + '"' } else { $_ } }) -join " ")
    $p = [System.Diagnostics.Process]::Start($psi)
    $p.WaitForExit()
    return $p.ExitCode
}

function Invoke-Elevated {
    # One UAC prompt: runs the script text as administrator and waits. Returns its exit code.
    param([string]$ScriptText)
    $encoded = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($ScriptText))
    $p = Start-Process -FilePath "powershell.exe" -Verb RunAs -Wait -PassThru `
        -ArgumentList @("-NoProfile", "-ExecutionPolicy", "Bypass", "-EncodedCommand", $encoded)
    return $p.ExitCode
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

function Get-AltaWinBuild {
    return [int](Get-ItemProperty "HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion").CurrentBuildNumber
}

function Get-AltaArch {
    if ($env:PROCESSOR_ARCHITEW6432) { return $env:PROCESSOR_ARCHITEW6432 }
    return $env:PROCESSOR_ARCHITECTURE
}

function Test-AltaVirtualization {
    # A running hypervisor (Hyper-V, WSL, VBS) hides the firmware flag: count it as on.
    if ((Get-CimInstance Win32_ComputerSystem).HypervisorPresent) { return $true }
    return [bool]((Get-CimInstance Win32_Processor | Select-Object -First 1).VirtualizationFirmwareEnabled)
}

function Set-AltaRunOnce {
    param([string]$Command)
    $key = "HKCU:\Software\Microsoft\Windows\CurrentVersion\RunOnce"
    if (-not (Test-Path $key)) { New-Item -Path $key -Force | Out-Null }
    Set-ItemProperty -Path $key -Name $AltaRunOnceName -Value $Command
}

function Clear-AltaRunOnce {
    Remove-ItemProperty -Path "HKCU:\Software\Microsoft\Windows\CurrentVersion\RunOnce" -Name $AltaRunOnceName -ErrorAction SilentlyContinue
}

function Read-AltaSecret {
    param([string]$Prompt)
    $secure = Read-Host -Prompt $Prompt -AsSecureString
    $ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
    try { return [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr) }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr) }
}

function Read-AltaYesNo {
    param([string]$Prompt)
    $a = Read-Host -Prompt "$Prompt [Y/n]"
    return ($a -eq "" -or $a -match "^[Yy]")
}

function Restart-AltaComputer { Restart-Computer -Force }

function Test-AltaKeepaliveRunning {
    $p = Get-CimInstance Win32_Process -Filter "Name = 'wsl.exe'" -ErrorAction SilentlyContinue |
        Where-Object { $_.CommandLine -like "*--exec sleep infinity*" }
    return [bool]$p
}

function Start-AltaKeepalive {
    param([string]$Distro)
    Start-Process -FilePath "wsl.exe" -ArgumentList @("-d", $Distro, "--exec", "sleep", "infinity") -WindowStyle Hidden
}

# ---------- Pure helpers ----------
function Write-AltaStep { param([string]$Text) Write-Host "==> $Text" -ForegroundColor Cyan }
function Write-AltaOk { param([string]$Text) Write-Host "    ok  $Text" -ForegroundColor Green }
function Write-AltaWarn { param([string]$Text) Write-Host "    !   $Text" -ForegroundColor Yellow }

function Get-AltaStateDir {
    $dir = Join-Path $env:LOCALAPPDATA "Alta"
    if (-not (Test-Path $dir)) { New-Item -ItemType Directory -Path $dir -Force | Out-Null }
    return $dir
}

function Read-AltaJson {
    param([string]$Path)
    if (-not (Test-Path $Path)) { return @{} }
    $obj = Get-Content -Raw -Path $Path | ConvertFrom-Json
    $h = @{}
    foreach ($p in $obj.PSObject.Properties) { $h[$p.Name] = $p.Value }
    return $h
}

function Write-AltaJson {
    param([string]$Path, [hashtable]$Data)
    ($Data | ConvertTo-Json -Depth 4) | Set-Content -Path $Path -Encoding UTF8
}

function ConvertFrom-AltaArgs {
    # --answers <v> | --answers=<v>. Returns @{ Answers; Error }.
    param([string[]]$ArgList)
    $r = @{ Answers = $null; Error = $null }
    $i = 0
    while ($i -lt $ArgList.Count) {
        $a = $ArgList[$i]
        if ($a -eq "--answers") {
            if ($i + 1 -ge $ArgList.Count -or -not $ArgList[$i + 1]) { $r.Error = "--answers needs a value (copy the whole command again)"; return $r }
            $r.Answers = $ArgList[$i + 1]; $i += 2
        }
        elseif ($a -like "--answers=*") { $r.Answers = $a.Substring(10); $i += 1 }
        else { $r.Error = "unknown argument $a (only --answers is accepted)"; return $r }
    }
    return $r
}

function Get-AltaPreflightError {
    param([int]$Build, [string]$Arch, [bool]$Virtualization)
    if ($Build -lt $AltaMinBuild) { return "Windows 10 22H2 (build $AltaMinBuild) or Windows 11 is needed (this PC: build $Build). Update Windows, then run this command again." }
    if ($Arch -ne "AMD64" -and $Arch -ne "ARM64") { return "A 64-bit PC (x64 or arm64) is needed (this PC: $Arch)." }
    if (-not $Virtualization) { return "Virtualization is off. Turn it on in the PC's firmware (BIOS/UEFI: Intel VT-x, AMD-V or SVM), then run this command again." }
    return $null
}

function Get-AltaDistroList {
    param([string]$ListOutput)
    return @($ListOutput -split "`n" | ForEach-Object { $_.Trim() } | Where-Object { $_ })
}

function Select-AltaDistro {
    # ALTA_WSL_DISTRO, else Ubuntu-24.04 if present, else another Ubuntu already there, else Ubuntu-24.04 (installed).
    param([string[]]$Installed, [string]$Wanted)
    if ($Wanted) { return $Wanted }
    if ($Installed -contains $AltaDefaultDistro) { return $AltaDefaultDistro }
    $ubuntu = @($Installed | Where-Object { $_ -match "^Ubuntu" } | Sort-Object -Descending)
    if ($ubuntu.Count -gt 0) { return $ubuntu[0] }
    return $AltaDefaultDistro
}

function Get-AltaWslVersion {
    # From `wsl -l -v`: the VERSION column of the distribution, or 0.
    param([string]$VerboseList, [string]$Distro)
    foreach ($line in ($VerboseList -split "`n")) {
        $cols = @(($line.Trim().TrimStart("*").Trim()) -split "\s+")
        if ($cols.Count -ge 3 -and $cols[0] -eq $Distro) { return [int]$cols[-1] }
    }
    return 0
}

function ConvertTo-AltaLinuxUser {
    param([string]$Name)
    $u = ($Name.ToLowerInvariant() -replace "[^a-z0-9_-]", "")
    if ($u -notmatch "^[a-z_]") { $u = "alta$u" }
    if ($u.Length -gt 32) { $u = $u.Substring(0, 32) }
    if ($u -eq "root") { $u = "alta-user" }
    return $u
}

function Merge-AltaIni {
    # Sets key=value in [section] of an INI text (wsl.conf, .wslconfig), keeping everything else. Returns @{ Text; Changed; Previous }.
    param([string]$Text, [string]$Section, [string]$Key, [string]$Value)
    $lines = New-Object System.Collections.Generic.List[string]
    if ($Text) { foreach ($l in ($Text.Replace("`r", "") -split "`n")) { $lines.Add($l) } }
    while ($lines.Count -gt 0 -and $lines[$lines.Count - 1] -eq "") { $lines.RemoveAt($lines.Count - 1) }
    $inSection = $false; $sectionEnd = -1; $found = $false; $previous = $null; $changed = $false
    for ($i = 0; $i -lt $lines.Count; $i++) {
        $t = $lines[$i].Trim()
        if ($t -match "^\[(.+)\]$") {
            if ($inSection) { $sectionEnd = $i; $inSection = $false }
            if ($Matches[1].Trim() -ieq $Section) { $inSection = $true; $sectionEnd = $lines.Count }
            continue
        }
        if ($inSection -and $t -match "^([^#;=]+?)\s*=\s*(.*)$" -and $Matches[1].Trim() -ieq $Key) {
            $found = $true; $previous = $Matches[2].Trim()
            if ($previous -ne $Value) { $lines[$i] = "$Key=$Value"; $changed = $true }
        }
    }
    if ($inSection) { $sectionEnd = $lines.Count }
    if (-not $found) {
        $changed = $true
        if ($sectionEnd -ge 0) {
            $at = $sectionEnd
            while ($at -gt 0 -and $lines[$at - 1].Trim() -eq "") { $at-- }
            $lines.Insert($at, "$Key=$Value")
        }
        else {
            if ($lines.Count -gt 0) { $lines.Add("") }
            $lines.Add("[$Section]"); $lines.Add("$Key=$Value")
        }
    }
    return @{ Text = (($lines -join "`n") + "`n"); Changed = $changed; Previous = $previous }
}

function Get-AltaPowerIndex {
    # "Current AC Power Setting Index: 0x00000708" -> 1800 (seconds), or $null.
    param([string]$QueryOutput)
    if ($QueryOutput -match "Current AC Power Setting Index:\s*0x([0-9a-fA-F]+)") { return [Convert]::ToInt32($Matches[1], 16) }
    return $null
}

function Get-AltaElevatedScript {
    # What needs an administrator, in one prompt: the WSL feature and the logon task (runs as the current user).
    param([bool]$InstallWsl, [bool]$CreateTask, [string]$Distro, [string]$User)
    $s = '$ErrorActionPreference = "Continue"; $rc = 0' + "`n"
    if ($InstallWsl) {
        # Older in-box wsl.exe has no --no-distribution: turn the two features on with DISM (3010 = restart needed).
        $s += '& wsl.exe --install --no-distribution; $rc = $LASTEXITCODE' + "`n"
        $s += 'if ($rc -ne 0 -and $rc -ne 3010) { $rc = 0; foreach ($f in "Microsoft-Windows-Subsystem-Linux", "VirtualMachinePlatform") {' +
            ' & dism.exe /online /enable-feature /featurename:$f /all /norestart | Out-Null; if ($LASTEXITCODE -eq 3010) { $rc = 3010 } elseif ($LASTEXITCODE -ne 0) { $rc = $LASTEXITCODE } } }' + "`n"
    }
    if ($CreateTask) {
        $tr = "conhost.exe --headless wsl.exe -d $Distro --exec sleep infinity"
        $s += "& schtasks.exe /Create /F /TN '$AltaTaskName' /SC ONLOGON /RU '$User' /IT /RL LIMITED /TR '$tr' | Out-Null" + "`n"
        $s += 'if ($LASTEXITCODE -ne 0 -and $rc -eq 0) { $rc = 70 }' + "`n"
    }
    $s += 'exit $rc'
    return $s
}

function Get-AltaWslEnv {
    # WSLENV entries for the set ALTA_* (Windows -> Linux only).
    param([string[]]$Names)
    $set = @($Names | Where-Object { [Environment]::GetEnvironmentVariable($_) })
    $parts = @($set | ForEach-Object { "$_/u" })
    if ($env:WSLENV) { $parts += $env:WSLENV }
    return ($parts -join ":")
}

# ---------- The install ----------
# wsl --exec does not search /usr/sbin (its PATH is /usr/local/bin:/usr/bin:/bin plus Windows'): sbin tools by full path.
function Invoke-AltaInstall {
    param([string[]]$ArgList)
    Set-StrictMode -Version 2.0
    $ErrorActionPreference = "Stop"

    $parsed = ConvertFrom-AltaArgs -ArgList $ArgList
    if ($parsed.Error) { Write-Host "install.ps1: $($parsed.Error)" -ForegroundColor Red; return 2 }

    $stateDir = Get-AltaStateDir
    $resumePath = Join-Path $stateDir "resume.json"
    $statePath = Join-Path $stateDir "state.json"
    $resume = Read-AltaJson -Path $resumePath
    foreach ($k in $resume.Keys) { if (-not [Environment]::GetEnvironmentVariable($k)) { Set-Item -Path "env:$k" -Value $resume[$k] } }
    if ($parsed.Answers) { $env:ALTA_ANSWERS = $parsed.Answers }
    # The Engine pin stays install.sh's (ENGINE_SHA_RELEASE): one place to bump. ALTA_ENGINE_SHA, if set, is passed on.
    $state = Read-AltaJson -Path $statePath

    Write-AltaStep "Checking this PC"
    $err = Get-AltaPreflightError -Build (Get-AltaWinBuild) -Arch (Get-AltaArch) -Virtualization (Test-AltaVirtualization)
    if ($err) { Write-Host "    FAIL $err" -ForegroundColor Red; return 1 }
    Write-AltaOk "Windows build $(Get-AltaWinBuild), $(Get-AltaArch), virtualization on"

    Write-AltaStep "WSL 2"
    $status = Invoke-Wsl -Arguments @("--status")
    $wslReady = ($status.Code -eq 0)
    $installed = @()
    if ($wslReady) { $installed = Get-AltaDistroList -ListOutput (Invoke-Wsl -Arguments @("-l", "-q")).Out }
    $distro = Select-AltaDistro -Installed $installed -Wanted $env:ALTA_WSL_DISTRO
    $taskMissing = ((Invoke-Schtasks -Arguments @("/Query", "/TN", $AltaTaskName)).Code -ne 0)
    if (-not $wslReady -or $taskMissing) {
        $what = @()
        if (-not $wslReady) { $what += "turn on WSL" }
        if ($taskMissing) { $what += "add the logon task that keeps Alta running" }
        Write-Host "    Windows will ask once for an administrator's OK to $($what -join ' and ')."
        $user = "$env:USERDOMAIN\$env:USERNAME"
        $rc = Invoke-Elevated -ScriptText (Get-AltaElevatedScript -InstallWsl (-not $wslReady) -CreateTask $taskMissing -Distro $distro -User $user)
        if ($taskMissing) {
            if ((Invoke-Schtasks -Arguments @("/Query", "/TN", $AltaTaskName)).Code -eq 0) { Write-AltaOk "logon task '$AltaTaskName'" }
            else { Write-AltaWarn "the logon task was not created: Alta stops when you sign out until you run this command again" }
        }
        if (-not $wslReady) {
            $wslReady = ((Invoke-Wsl -Arguments @("--status")).Code -eq 0)
            if ($rc -eq 3010 -or -not $wslReady) {
                # Windows must restart to finish turning WSL on: resume here after the restart.
                $keep = @{}
                foreach ($n in $AltaForwardVars + @("ALTA_WSL_DISTRO", "ALTA_WSL_USER")) {
                    $v = [Environment]::GetEnvironmentVariable($n); if ($v) { $keep[$n] = $v }
                }
                Write-AltaJson -Path $resumePath -Data $keep
                Set-AltaRunOnce -Command "powershell.exe -NoProfile -ExecutionPolicy Bypass -NoExit -Command `"irm $AltaInstallPs1Url | iex`""
                Write-Host ""
                Write-Host "    Windows needs to restart to finish turning on WSL. The install continues by itself after you sign in again."
                if (Read-AltaYesNo -Prompt "    Restart now?") { Restart-AltaComputer }
                else { Write-Host "    Restart when you are ready; the install resumes after you sign in." }
                return 0
            }
        }
    }
    Write-AltaOk "WSL is on"

    if ($installed -notcontains $distro) {
        Write-AltaStep "Installing $distro"
        [void](Invoke-Wsl -Arguments @("--set-default-version", "2"))
        $r = Invoke-Wsl -Arguments @("--install", "-d", $distro, "--no-launch")
        $installed = Get-AltaDistroList -ListOutput (Invoke-Wsl -Arguments @("-l", "-q")).Out
        if ($installed -notcontains $distro) {
            # Older store packages are only registered on first launch: register without the setup prompt.
            $exe = ($distro.ToLowerInvariant() -replace "[^a-z0-9]", "") + ".exe"
            try { & $exe install --root 2>&1 | Out-Null } catch { Write-AltaWarn "$exe install --root: $($_.Exception.Message)" }
            $installed = Get-AltaDistroList -ListOutput (Invoke-Wsl -Arguments @("-l", "-q")).Out
        }
        if ($installed -notcontains $distro) { Write-Host "    FAIL $distro did not install (wsl --install -d $distro exited $($r.Code)): $($r.Out)" -ForegroundColor Red; return 1 }
        $state.distro_installed_by_alta = $distro
    }
    $version = Get-AltaWslVersion -VerboseList (Invoke-Wsl -Arguments @("-l", "-v")).Out -Distro $distro
    if ($version -eq 1) {
        Write-Host "    $distro runs on WSL 1: converting it to WSL 2 (this can take a few minutes)"
        if ((Invoke-Wsl -Arguments @("--set-version", $distro, "2")).Code -ne 0) { Write-Host "    FAIL could not convert $distro to WSL 2" -ForegroundColor Red; return 1 }
    }
    $state.distro = $distro
    Write-AltaJson -Path $statePath -Data $state
    Write-AltaOk "$distro on WSL 2"

    Write-AltaStep "Your Linux user"
    $created = $false
    $current = (Invoke-Wsl -Arguments @("-d", $distro, "--exec", "id", "-un")).Out.Trim()
    if ($current -and $current -ne "root") {
        $linuxUser = $current
        Write-AltaOk "$linuxUser (already set up)"
    }
    else {
        $linuxUser = ConvertTo-AltaLinuxUser -Name $(if ($env:ALTA_WSL_USER) { $env:ALTA_WSL_USER } else { $env:USERNAME })
        $exists = ((Invoke-Wsl -Arguments @("-d", $distro, "-u", "root", "--exec", "id", "-u", $linuxUser)).Code -eq 0)
        if ($exists) { Write-AltaOk "$linuxUser (already in $distro)" }
        else {
            $r = Invoke-Wsl -Arguments @("-d", $distro, "-u", "root", "--exec", "/usr/sbin/useradd", "-m", "-s", "/bin/bash", "-G", "sudo", "--", $linuxUser)
            if ($r.Code -ne 0) { Write-Host "    FAIL useradd $linuxUser : $($r.Out)" -ForegroundColor Red; return 1 }
            while ($true) {
                $pw = Read-AltaSecret -Prompt "    Choose a password for $linuxUser in Linux (used by sudo)"
                $pw2 = Read-AltaSecret -Prompt "    Type it again"
                if ($pw -and $pw -ceq $pw2) { break }
                Write-AltaWarn "the two passwords differ or are empty, try again"
            }
            # stdin only: never argv, never a file.
            $r = Invoke-Wsl -Arguments @("-d", $distro, "-u", "root", "--exec", "sh", "-c", "$AltaStdinClean | /usr/sbin/chpasswd") -InputText "${linuxUser}:$pw"
            $pw = $null; $pw2 = $null
            if ($r.Code -ne 0) { Write-Host "    FAIL could not set the password of $linuxUser (chpasswd exited $($r.Code)): $($r.Out)" -ForegroundColor Red; return 1 }
            $created = $true
            Write-AltaOk "$linuxUser created (member of sudo)"
        }
    }

    Write-AltaStep "systemd and keeping Alta running"
    $restart = $false
    $conf = ""
    if ((Invoke-Wsl -Arguments @("-d", $distro, "-u", "root", "--exec", "test", "-f", "/etc/wsl.conf")).Code -eq 0) {
        $conf = (Invoke-Wsl -Arguments @("-d", $distro, "-u", "root", "--exec", "cat", "/etc/wsl.conf")).Out
    }
    $m1 = Merge-AltaIni -Text $conf -Section "boot" -Key "systemd" -Value "true"
    $m2 = Merge-AltaIni -Text $m1.Text -Section "user" -Key "default" -Value $linuxUser
    if ($m1.Changed -or $m2.Changed) {
        $r = Invoke-Wsl -Arguments @("-d", $distro, "-u", "root", "--exec", "sh", "-c", "$AltaStdinClean > /etc/wsl.conf.alta && mv /etc/wsl.conf.alta /etc/wsl.conf") -InputText $m2.Text
        if ($r.Code -ne 0) { Write-Host "    FAIL could not write /etc/wsl.conf: $($r.Out)" -ForegroundColor Red; return 1 }
        $restart = $true
        Write-AltaOk "/etc/wsl.conf: systemd=true, default user $linuxUser"
    }
    else { Write-AltaOk "/etc/wsl.conf already has systemd=true" }

    $wslconfig = Join-Path $env:USERPROFILE ".wslconfig"
    $old = ""; if (Test-Path $wslconfig) { $old = Get-Content -Raw -Path $wslconfig }
    $m = Merge-AltaIni -Text $old -Section "wsl2" -Key "vmIdleTimeout" -Value "-1"
    if ($m.Changed) {
        if (-not $state.ContainsKey("wslconfig_previous")) { $state.wslconfig_previous = $(if ($null -eq $m.Previous) { "" } else { $m.Previous }) }
        Set-Content -Path $wslconfig -Value $m.Text.TrimEnd("`n") -Encoding ASCII
        $restart = $true
        Write-AltaOk ".wslconfig: vmIdleTimeout=-1 (WSL never idles out)"
    }
    else { Write-AltaOk ".wslconfig already keeps WSL running" }

    foreach ($pair in @(@("standby-timeout-ac", "STANDBYIDLE", "power_standby_ac"), @("hibernate-timeout-ac", "HIBERNATEIDLE", "power_hibernate_ac"))) {
        $now = Get-AltaPowerIndex -QueryOutput (Invoke-Powercfg -Arguments @("/query", "SCHEME_CURRENT", "SUB_SLEEP", $pair[1])).Out
        if ($now -ne 0) {
            if (-not $state.ContainsKey($pair[2]) -and $null -ne $now) { $state[$pair[2]] = $now }
            [void](Invoke-Powercfg -Arguments @("/change", $pair[0], "0"))
        }
    }
    Write-AltaOk "no sleep on AC power"
    Write-AltaJson -Path $statePath -Data $state

    if ($restart) {
        [void](Invoke-Wsl -Arguments @("--shutdown"))
    }
    if ((Invoke-Wsl -Arguments @("-d", $distro, "--exec", "test", "-d", "/run/systemd/system")).Code -ne 0) {
        Write-Host "    FAIL systemd is not running in $distro after wsl --shutdown. Update WSL (wsl --update, needs WSL 0.67.6 or later), then run this command again." -ForegroundColor Red
        return 1
    }
    Write-AltaOk "systemd is running"
    if (-not (Test-AltaKeepaliveRunning)) { Start-AltaKeepalive -Distro $distro }
    Write-AltaOk "$distro kept running (now and at each sign-in)"

    Write-AltaStep "Alta System (install.sh inside $distro)"
    $sudoers = "/etc/sudoers.d/alta-install"
    if ($created) {
        # The password was just chosen here: sudo does not ask it again during this install. Removed right after.
        # verifypw=any: install.sh starts with `sudo -v`, which still asks for the password while any sudoers rule of the
        # user lacks NOPASSWD (Ubuntu's %sudo rule does), whatever this NOPASSWD rule says.
        $r = Invoke-Wsl -Arguments @("-d", $distro, "-u", "root", "--exec", "sh", "-c", "$AltaStdinClean > $sudoers.tmp && chmod 0440 $sudoers.tmp && /usr/sbin/visudo -cqf $sudoers.tmp && mv $sudoers.tmp $sudoers") -InputText "Defaults:$linuxUser verifypw=any`n$linuxUser ALL=(ALL) NOPASSWD:ALL"
        if ($r.Code -ne 0) { Write-AltaWarn "sudo will ask for the password you just chose (temporary sudo rule refused: $($r.Out))" }
    }
    $url = $AltaInstallShUrl; if ($env:ALTA_INSTALL_URL) { $url = $env:ALTA_INSTALL_URL }
    $savedWslEnv = $env:WSLENV
    $env:ALTA_INSTALL_URL = $url
    $env:WSLENV = Get-AltaWslEnv -Names ($AltaForwardVars + @("ALTA_INSTALL_URL"))
    try {
        $rc = Invoke-WslInteractive -Arguments @("-d", $distro, "-u", $linuxUser, "--cd", "~", "--exec", "bash", "-lc", 'curl -fsSL $ALTA_INSTALL_URL | bash')
    }
    finally {
        $env:WSLENV = $savedWslEnv
        [void](Invoke-Wsl -Arguments @("-d", $distro, "-u", "root", "--exec", "rm", "-f", $sudoers, "$sudoers.tmp"))
    }
    if ($rc -eq 0) {
        Clear-AltaRunOnce
        if (Test-Path $resumePath) { Remove-Item -Path $resumePath -Force }
        Write-Host ""
        Write-Host "Alta System is installed in $distro. Open it any time with: wsl -d $distro" -ForegroundColor Green
    }
    else { Write-Host "install.sh stopped (exit $rc). Fix what it says, then run this command again." -ForegroundColor Red }
    return $rc
}

if (-not $env:ALTA_PS_TEST) {
    # No `exit`: under `irm | iex` it would close the PowerShell window before you read the result.
    $global:LASTEXITCODE = Invoke-AltaInstall -ArgList @($args)
}
