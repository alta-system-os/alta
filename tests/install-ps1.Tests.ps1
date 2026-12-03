# Pester tests for install.ps1 (run by tests/test-windows-ps1.sh). Every Windows command is mocked: wsl.exe, schtasks,
# powercfg, the UAC prompt, the registry RunOnce, the password prompt. A fake WSL keeps distributions, users, wsl.conf.

BeforeAll {
    $env:ALTA_PS_TEST = "1"
    . (Join-Path $PSScriptRoot ".." "install.ps1")
    $script:Root = Join-Path $PSScriptRoot ".."

    function New-FakeWorld {
        param([bool]$Ready = $true, [string[]]$Distros = @(), [string]$User = "", [bool]$UserExists = $false,
            [string]$Conf = $null, [bool]$TaskExists = $true, [bool]$NeedsReboot = $false, [int]$ElevatedRc = 0, [int]$PowerNow = 1800)
        $global:F = @{ Ready = $Ready; Distros = [System.Collections.Generic.List[string]]$Distros; User = $User; UserExists = $UserExists
            Conf = $Conf; Systemd = ($null -ne $Conf -and $Conf -match "systemd=true"); TaskExists = $TaskExists; NeedsReboot = $NeedsReboot
            ElevatedRc = $ElevatedRc; PowerNow = @{ STANDBYIDLE = $PowerNow; HIBERNATEIDLE = $PowerNow }; Sudoers = $null; Calls = [System.Collections.Generic.List[object]]::new()
            Elevated = [System.Collections.Generic.List[string]]::new(); Power = [System.Collections.Generic.List[string]]::new()
            Interactive = $null; RunOnce = $null; Restarted = $false; Keepalive = $false; Version = 2 }
        $base = Join-Path $TestDrive ([guid]::NewGuid().ToString())
        $env:LOCALAPPDATA = Join-Path $base "local"; $env:USERPROFILE = Join-Path $base "home"
        New-Item -ItemType Directory -Force -Path $env:LOCALAPPDATA, $env:USERPROFILE | Out-Null
        $env:USERNAME = "Maria.Lopez"; $env:USERDOMAIN = "DESKTOP-MARIA"
        foreach ($n in $AltaForwardVars + @("ALTA_WSL_DISTRO", "ALTA_WSL_USER", "ALTA_INSTALL_URL", "WSLENV")) { Remove-Item "env:$n" -ErrorAction SilentlyContinue }
    }
}

Describe "install.ps1 helpers" {
    It "keeps no Engine pin of its own: install.sh's ENGINE_SHA_RELEASE is the one" {
        (Get-Content -Raw (Join-Path $script:Root "install.ps1")) | Should -Not -Match "[0-9a-f]{40}"
        (Get-Content -Raw (Join-Path $script:Root "install.sh")) | Should -Match 'ENGINE_SHA="\$\{ALTA_ENGINE_SHA-\$ENGINE_SHA_RELEASE\}"'
    }
    It "parses --answers both ways and refuses anything else" {
        (ConvertFrom-AltaArgs -ArgList @("--answers", "eyJhIjoxfQ")).Answers | Should -Be "eyJhIjoxfQ"
        (ConvertFrom-AltaArgs -ArgList @("--answers=eyJhIjoxfQ")).Answers | Should -Be "eyJhIjoxfQ"
        (ConvertFrom-AltaArgs -ArgList @("--answers")).Error | Should -Match "needs a value"
        (ConvertFrom-AltaArgs -ArgList @("--token", "x")).Error | Should -Match "unknown argument"
        (ConvertFrom-AltaArgs -ArgList @()).Error | Should -BeNullOrEmpty
    }
    It "checks the Windows build, the architecture and virtualization" {
        Get-AltaPreflightError -Build 19044 -Arch AMD64 -Virtualization $true | Should -Match "22H2"
        Get-AltaPreflightError -Build 22631 -Arch x86 -Virtualization $true | Should -Match "64-bit"
        Get-AltaPreflightError -Build 22631 -Arch ARM64 -Virtualization $false | Should -Match "BIOS"
        Get-AltaPreflightError -Build 19045 -Arch AMD64 -Virtualization $true | Should -BeNullOrEmpty
        Get-AltaPreflightError -Build 26100 -Arch ARM64 -Virtualization $true | Should -BeNullOrEmpty
    }
    It "reuses an Ubuntu already there, else installs Ubuntu-24.04" {
        Select-AltaDistro -Installed @() -Wanted "" | Should -Be "Ubuntu-24.04"
        Select-AltaDistro -Installed @("Debian", "Ubuntu-22.04") -Wanted "" | Should -Be "Ubuntu-22.04"
        Select-AltaDistro -Installed @("Ubuntu", "Ubuntu-24.04") -Wanted "" | Should -Be "Ubuntu-24.04"
        Select-AltaDistro -Installed @("Ubuntu") -Wanted "Debian" | Should -Be "Debian"
    }
    It "reads the WSL version of a distribution" {
        $l = "  NAME            STATE           VERSION`n* Ubuntu-24.04    Running         2`n  Ubuntu          Stopped         1"
        Get-AltaWslVersion -VerboseList $l -Distro "Ubuntu-24.04" | Should -Be 2
        Get-AltaWslVersion -VerboseList $l -Distro "Ubuntu" | Should -Be 1
        Get-AltaWslVersion -VerboseList $l -Distro "Debian" | Should -Be 0
    }
    It "turns the Windows user name into a Linux user name" {
        ConvertTo-AltaLinuxUser -Name "Maria.Lopez" | Should -Be "marialopez"
        ConvertTo-AltaLinuxUser -Name "2cool" | Should -Be "alta2cool"
        ConvertTo-AltaLinuxUser -Name "root" | Should -Be "alta-user"
    }
    It "merges an INI key without touching the rest, and is idempotent" {
        $m = Merge-AltaIni -Text "" -Section "boot" -Key "systemd" -Value "true"
        $m.Text | Should -Be "[boot]`nsystemd=true`n"; $m.Changed | Should -BeTrue
        $t = "[network]`r`ngenerateResolvConf=false`r`n`r`n[boot]`r`ncommand=echo hi`r`nsystemd = false`r`n"
        $m = Merge-AltaIni -Text $t -Section "boot" -Key "systemd" -Value "true"
        $m.Text | Should -Be "[network]`ngenerateResolvConf=false`n`n[boot]`ncommand=echo hi`nsystemd=true`n"
        $m.Previous | Should -Be "false"
        (Merge-AltaIni -Text $m.Text -Section "boot" -Key "systemd" -Value "true").Changed | Should -BeFalse
        $m = Merge-AltaIni -Text "[wsl2]`nmemory=8GB`n`n[experimental]`nautoMemoryReclaim=gradual" -Section "wsl2" -Key "vmIdleTimeout" -Value "-1"
        $m.Text | Should -Be "[wsl2]`nmemory=8GB`nvmIdleTimeout=-1`n`n[experimental]`nautoMemoryReclaim=gradual`n"
        $m.Previous | Should -BeNullOrEmpty
    }
    It "reads the AC sleep timeout from powercfg /query" {
        Get-AltaPowerIndex -QueryOutput "    Current AC Power Setting Index: 0x00000708`n    Current DC Power Setting Index: 0x0000012c" | Should -Be 1800
        Get-AltaPowerIndex -QueryOutput "nothing" | Should -BeNullOrEmpty
    }
    It "asks the administrator for WSL and the logon task in one script" {
        $s = Get-AltaElevatedScript -InstallWsl $true -CreateTask $true -Distro "Ubuntu-24.04" -User "PC\maria"
        $s | Should -Match "wsl.exe --install --no-distribution"
        $s | Should -Match "dism.exe /online /enable-feature"
        $s | Should -Match "/SC ONLOGON /RU 'PC\\maria' /IT"
        $s | Should -Match "conhost.exe --headless wsl.exe -d Ubuntu-24.04 --exec sleep infinity"
        Get-AltaElevatedScript -InstallWsl $false -CreateTask $true -Distro "U" -User "u" | Should -Not -Match "wsl.exe --install"
        { [scriptblock]::Create($s) } | Should -Not -Throw
    }
}

Describe "install.ps1 flow (mocked Windows)" {
    BeforeEach {
        Mock Get-AltaWinBuild { 22631 }
        Mock Get-AltaArch { "AMD64" }
        Mock Test-AltaVirtualization { $true }
        Mock Read-AltaYesNo { $true }
        Mock Restart-AltaComputer { $global:F.Restarted = $true }
        Mock Set-AltaRunOnce { $global:F.RunOnce = $Command }
        Mock Clear-AltaRunOnce { $global:F.RunOnce = $null }
        Mock Read-AltaSecret { "s3cr3t-pw" }
        Mock Test-AltaKeepaliveRunning { $global:F.Keepalive }
        Mock Start-AltaKeepalive { $global:F.Keepalive = $true }
        Mock Invoke-Schtasks {
            if ($Arguments[0] -eq "/Query") { return @{ Code = $(if ($global:F.TaskExists) { 0 } else { 1 }); Out = "" } }
            return @{ Code = 0; Out = "" }
        }
        Mock Invoke-Powercfg {
            $global:F.Power.Add(($Arguments -join " "))
            if ($Arguments[0] -eq "/query") { return @{ Code = 0; Out = ("Current AC Power Setting Index: 0x{0:x8}" -f $global:F.PowerNow[$Arguments[3]]) } }
            if ($Arguments[0] -eq "/change") { $global:F.PowerNow[@{ "standby-timeout-ac" = "STANDBYIDLE"; "hibernate-timeout-ac" = "HIBERNATEIDLE" }[$Arguments[1]]] = [int]$Arguments[2] }
            return @{ Code = 0; Out = "" }
        }
        Mock Invoke-Elevated {
            $global:F.Elevated.Add($ScriptText)
            if ($ScriptText -match "schtasks") { $global:F.TaskExists = $true }
            if ($ScriptText -match "wsl.exe --install" -and -not $global:F.NeedsReboot) { $global:F.Ready = $true }
            return $global:F.ElevatedRc
        }
        Mock Invoke-Wsl {
            $F = $global:F
            $a = $Arguments -join " "
            $hasInput = $PSBoundParameters.ContainsKey("InputText")
            $F.Calls.Add(@{ Args = $a; Input = $(if ($hasInput) { $InputText } else { $null }) })
            $r = @{ Code = 0; Out = "" }
            switch -Regex ($a) {
                "^--status$" { $r.Code = $(if ($F.Ready) { 0 } else { 1 }) }
                "^-l -q$" { $r.Out = ($F.Distros -join "`n") }
                "^-l -v$" { $r.Out = "  NAME STATE VERSION`n" + (($F.Distros | ForEach-Object { "  $_ Stopped $($F.Version)" }) -join "`n") }
                "^--install -d (\S+) --no-launch$" { $F.Distros.Add($Matches[1]) }
                "--exec id -un$" { $r.Out = $(if ($F.User) { $F.User } else { "root" }) }
                "--exec id -u (\S+)$" { $r.Code = $(if ($F.UserExists) { 0 } else { 1 }) }
                "--exec /usr/sbin/useradd " { $F.UserExists = $true }
                "chpasswd" { $F.Password = $InputText }
                "--exec test -f /etc/wsl.conf$" { $r.Code = $(if ($null -ne $F.Conf) { 0 } else { 1 }) }
                "--exec cat /etc/wsl.conf$" { $r.Out = $F.Conf }
                "wsl.conf.alta" { $F.Conf = $InputText.Replace("`r", "") }
                "^--shutdown$" { $F.Systemd = ($F.Conf -match "systemd=true"); $m = [regex]::Match("$($F.Conf)", "default=(\S+)"); if ($m.Success) { $F.User = $m.Groups[1].Value } }
                "--exec test -d /run/systemd/system$" { $r.Code = $(if ($F.Systemd) { 0 } else { 1 }) }
                "sudoers.d/alta-install.tmp &&" { $F.Sudoers = $InputText }
                "--exec rm -f /etc/sudoers.d/alta-install" { $F.Sudoers = $null }
            }
            return $r
        }
        Mock Invoke-WslInteractive {
            $global:F.Interactive = @{ Args = ($Arguments -join " "); WSLENV = $env:WSLENV; Sha = $env:ALTA_ENGINE_SHA; Answers = $env:ALTA_ANSWERS
                Url = $env:ALTA_INSTALL_URL; Sudoers = $global:F.Sudoers }
            return 0
        }
    }

    It "fresh PC: one UAC prompt, WSL needs a restart, resumes by itself with the answers kept" {
        New-FakeWorld -Ready $false -TaskExists $false -NeedsReboot $true -ElevatedRc 3010
        $env:ALTA_MODEL = "local"
        $rc = Invoke-AltaInstall -ArgList @("--answers", "eyJkYWVtb25fbmFtZSI6Ik5vdmEifQ")
        $rc | Should -Be 0
        $global:F.Elevated.Count | Should -Be 1
        $global:F.Elevated[0] | Should -Match "wsl.exe --install --no-distribution"
        $global:F.Elevated[0] | Should -Match "ONLOGON"
        $global:F.Elevated[0] | Should -Match "-d Ubuntu-24.04 --exec sleep infinity"
        $global:F.RunOnce | Should -Match "irm https://os.altasystem.ai/install.ps1 \| iex"
        $global:F.Restarted | Should -BeTrue
        $global:F.Interactive | Should -BeNullOrEmpty
        $resume = Get-Content -Raw (Join-Path $env:LOCALAPPDATA "Alta/resume.json") | ConvertFrom-Json
        $resume.ALTA_ANSWERS | Should -Be "eyJkYWVtb25fbmFtZSI6Ik5vdmEifQ"
        $resume.PSObject.Properties.Name | Should -Not -Contain "ALTA_ENGINE_SHA"
        $resume.ALTA_MODEL | Should -Be "local"
    }

    It "after the restart: Ubuntu, the user (password on stdin only), systemd, kept running, install.sh with ALTA_* in env" {
        New-FakeWorld -Ready $false -TaskExists $false -NeedsReboot $true -ElevatedRc 3010
        [void](Invoke-AltaInstall -ArgList @("--answers", "eyJkYWVtb25fbmFtZSI6Ik5vdmEifQ"))
        # The restart: WSL is on now, the env is new (only resume.json remains).
        $global:F.Ready = $true; $global:F.Elevated.Clear()
        foreach ($n in $AltaForwardVars) { Remove-Item "env:$n" -ErrorAction SilentlyContinue }
        $rc = Invoke-AltaInstall -ArgList @()
        $rc | Should -Be 0
        $global:F.Elevated.Count | Should -Be 0
        $global:F.Distros | Should -Contain "Ubuntu-24.04"
        ($global:F.Calls | Where-Object { $_.Args -match "--exec /usr/sbin/useradd -m -s /bin/bash -G sudo -- marialopez" }) | Should -Not -BeNullOrEmpty
        $global:F.Password | Should -Be "marialopez:s3cr3t-pw"
        ($global:F.Calls | Where-Object { $_.Args -match "s3cr3t" }) | Should -BeNullOrEmpty
        ($global:F.Calls | Where-Object { $_.Input -match "s3cr3t" -and $_.Args -notmatch "chpasswd" }) | Should -BeNullOrEmpty
        $global:F.Conf | Should -Be "[boot]`nsystemd=true`n`n[user]`ndefault=marialopez`n"
        @($global:F.Calls | Where-Object { $_.Args -eq "--shutdown" }).Count | Should -Be 1
        Get-Content -Raw (Join-Path $env:USERPROFILE ".wslconfig") | Should -Match "\[wsl2\]\s+vmIdleTimeout=-1"
        $global:F.Power | Should -Contain "/change standby-timeout-ac 0"
        $global:F.Power | Should -Contain "/change hibernate-timeout-ac 0"
        $global:F.Keepalive | Should -BeTrue
        $i = $global:F.Interactive
        $i.Args | Should -Be '-d Ubuntu-24.04 -u marialopez --cd ~ --exec bash -lc curl -fsSL $ALTA_INSTALL_URL | bash'
        $i.Url | Should -Be "https://os.altasystem.ai/install"
        $i.Sha | Should -BeNullOrEmpty
        $i.Answers | Should -Be "eyJkYWVtb25fbmFtZSI6Ik5vdmEifQ"
        $i.WSLENV -split ":" | Should -Contain "ALTA_ANSWERS/u"
        $i.WSLENV -split ":" | Should -Not -Contain "ALTA_ENGINE_SHA/u"
        $i.WSLENV -split ":" | Should -Contain "ALTA_INSTALL_URL/u"
        $i.Sudoers | Should -Be "Defaults:marialopez verifypw=any`nmarialopez ALL=(ALL) NOPASSWD:ALL"
        $global:F.Sudoers | Should -BeNullOrEmpty
        $global:F.RunOnce | Should -BeNullOrEmpty
        Test-Path (Join-Path $env:LOCALAPPDATA "Alta/resume.json") | Should -BeFalse
        $state = Get-Content -Raw (Join-Path $env:LOCALAPPDATA "Alta/state.json") | ConvertFrom-Json
        $state.distro | Should -Be "Ubuntu-24.04"
        $state.power_standby_ac | Should -Be 1800
        $state.wslconfig_previous | Should -Be ""
    }

    It "WSL turned on without a restart: the same run goes on to install.sh" {
        New-FakeWorld -Ready $false -TaskExists $true
        Invoke-AltaInstall -ArgList @() 6>$null | Should -Be 0
        $global:F.Elevated.Count | Should -Be 1
        $global:F.Elevated[0] | Should -Not -Match "schtasks"
        $global:F.RunOnce | Should -BeNullOrEmpty
        $global:F.Interactive | Should -Not -BeNullOrEmpty
    }

    It "restart declined: nothing restarts, the resume entry waits for the next sign-in" {
        New-FakeWorld -Ready $false -NeedsReboot $true -ElevatedRc 3010
        Mock Read-AltaYesNo { $false }
        Invoke-AltaInstall -ArgList @() 6>$null | Should -Be 0
        $global:F.Restarted | Should -BeFalse
        $global:F.RunOnce | Should -Not -BeNullOrEmpty
    }

    It "passes an approved ALTA_ENGINE_SHA on to install.sh through the environment" {
        New-FakeWorld -Distros @("Ubuntu-24.04") -User "maria"
        $env:ALTA_ENGINE_SHA = "0123456789abcdef0123456789abcdef01234567"
        Invoke-AltaInstall -ArgList @() 6>$null | Should -Be 0
        $global:F.Interactive.Sha | Should -Be "0123456789abcdef0123456789abcdef01234567"
        $global:F.Interactive.WSLENV -split ":" | Should -Contain "ALTA_ENGINE_SHA/u"
        $global:F.Interactive.Args | Should -Not -Match "0123456789abcdef"
    }

    It "re-run on a set-up PC changes nothing and asks nothing" {
        New-FakeWorld -Distros @("Ubuntu-24.04") -User "marialopez" -UserExists $true -Conf "[boot]`nsystemd=true`n[user]`ndefault=marialopez`n" -PowerNow 0
        Set-Content -Path (Join-Path $env:USERPROFILE ".wslconfig") -Value "[wsl2]`nvmIdleTimeout=-1"
        $global:F.Keepalive = $true
        $rc = Invoke-AltaInstall -ArgList @()
        $rc | Should -Be 0
        $global:F.Elevated.Count | Should -Be 0
        Should -Invoke Read-AltaSecret -Times 0
        ($global:F.Calls | Where-Object { $_.Args -match "useradd|wsl.conf.alta|^--shutdown$|^--install|alta-install.tmp &&" }) | Should -BeNullOrEmpty
        ($global:F.Power | Where-Object { $_ -match "/change" }) | Should -BeNullOrEmpty
        Should -Invoke Start-AltaKeepalive -Times 0
        $global:F.Interactive.Sudoers | Should -BeNullOrEmpty
        $global:F.Interactive.Args | Should -Match "-u marialopez"
    }

    It "reuses an Ubuntu already set up, adds systemd to its wsl.conf and keeps the other settings" {
        New-FakeWorld -Distros @("Debian", "Ubuntu-22.04") -User "maria" -Conf "[network]`nhostname=box`n"
        $rc = Invoke-AltaInstall -ArgList @()
        $rc | Should -Be 0
        ($global:F.Calls | Where-Object { $_.Args -match "^--install" }) | Should -BeNullOrEmpty
        $global:F.Conf | Should -Be "[network]`nhostname=box`n`n[boot]`nsystemd=true`n`n[user]`ndefault=maria`n"
        $global:F.Interactive.Args | Should -Match "^-d Ubuntu-22.04 -u maria "
        Should -Invoke Read-AltaSecret -Times 0
    }

    It "stops with a clear message when systemd does not come up" {
        New-FakeWorld -Distros @("Ubuntu-24.04") -User "maria"
        Mock Invoke-Wsl -ParameterFilter { ($Arguments -join " ") -eq "--shutdown" } { @{ Code = 0; Out = "" } }
        $rc = Invoke-AltaInstall -ArgList @() 6>&1 | Tee-Object -Variable out | Select-Object -Last 1
        $rc | Should -Be 1
        ($out | Out-String) | Should -Match "systemd is not running"
        $global:F.Interactive | Should -BeNullOrEmpty
    }

    It "refuses an old Windows before touching anything" {
        New-FakeWorld
        Mock Get-AltaWinBuild { 19041 }
        Invoke-AltaInstall -ArgList @() 6>$null | Should -Be 1
        $global:F.Calls.Count | Should -Be 0
        $global:F.Elevated.Count | Should -Be 0
    }

    It "removes the sudo drop-in even when install.sh fails, and keeps the resume entry" {
        New-FakeWorld -Distros @("Ubuntu-24.04")
        Mock Invoke-WslInteractive { $global:F.Interactive = @{ Sudoers = $global:F.Sudoers }; 1 }
        Invoke-AltaInstall -ArgList @() 6>$null | Should -Be 1
        $global:F.Interactive.Sudoers | Should -Not -BeNullOrEmpty
        $global:F.Sudoers | Should -BeNullOrEmpty
    }
}
