# Pester tests for uninstall.ps1 (run by tests/test-windows-ps1.sh): schtasks, powercfg, wsl.exe and UAC mocked.

BeforeAll {
    $env:ALTA_PS_TEST = "1"
    . (Join-Path $PSScriptRoot ".." "uninstall.ps1")
    function New-State {
        param([hashtable]$State, [string]$WslConfig)
        $base = Join-Path $TestDrive ([guid]::NewGuid().ToString())
        $env:LOCALAPPDATA = Join-Path $base "local"; $env:USERPROFILE = Join-Path $base "home"
        New-Item -ItemType Directory -Force -Path (Join-Path $env:LOCALAPPDATA "Alta"), $env:USERPROFILE | Out-Null
        ($State | ConvertTo-Json) | Set-Content (Join-Path $env:LOCALAPPDATA "Alta/state.json")
        "{}" | Set-Content (Join-Path $env:LOCALAPPDATA "Alta/resume.json")
        if ($WslConfig) { Set-Content -Path (Join-Path $env:USERPROFILE ".wslconfig") -Value $WslConfig }
        $global:U = @{ Task = $true; Wsl = [System.Collections.Generic.List[string]]::new(); Power = [System.Collections.Generic.List[string]]::new(); Elevated = 0 }
    }
}

Describe "uninstall.ps1" {
    BeforeEach {
        Mock Invoke-Schtasks {
            if ($Arguments[0] -eq "/Query") { return @{ Code = $(if ($global:U.Task) { 0 } else { 1 }); Out = "" } }
            if ($Arguments[0] -eq "/Delete") { $global:U.Task = $false }
            return @{ Code = 0; Out = "" }
        }
        Mock Invoke-Powercfg { $global:U.Power.Add(($Arguments -join " ")); @{ Code = 0; Out = "" } }
        Mock Invoke-Elevated { $global:U.Elevated++; 0 }
        Mock Invoke-Wsl {
            $global:U.Wsl.Add(($Arguments -join " "))
            if (($Arguments -join " ") -eq "-l -q") { return @{ Code = 0; Out = "Ubuntu-24.04`nDebian" } }
            return @{ Code = 0; Out = "" }
        }
        Mock Stop-AltaKeepalive { }
        Mock Clear-AltaRunOnce { $global:U.RunOnceCleared = $true }
        Mock Read-AltaLine { "" }
    }

    It "removes the task, the resume entry, vmIdleTimeout and restores sleep, keeps the distribution" {
        New-State -State @{ distro = "Ubuntu-24.04"; wslconfig_previous = ""; power_standby_ac = 1800; power_hibernate_ac = 10800 } `
            -WslConfig "[wsl2]`nmemory=8GB`nvmIdleTimeout=-1"
        Invoke-AltaUninstall -ArgList @() 6>$null | Should -Be 0
        $global:U.Task | Should -BeFalse
        $global:U.RunOnceCleared | Should -BeTrue
        Test-Path (Join-Path $env:LOCALAPPDATA "Alta/resume.json") | Should -BeFalse
        Test-Path (Join-Path $env:LOCALAPPDATA "Alta/state.json") | Should -BeFalse
        (Get-Content -Raw (Join-Path $env:USERPROFILE ".wslconfig")).Trim() | Should -Be "[wsl2]`nmemory=8GB"
        $global:U.Power | Should -Contain "/change standby-timeout-ac 30"
        $global:U.Power | Should -Contain "/change hibernate-timeout-ac 180"
        $global:U.Wsl | Should -Contain "-d Ubuntu-24.04 -u root --exec rm -f /etc/sudoers.d/alta-install /etc/sudoers.d/alta-install.tmp"
        ($global:U.Wsl | Where-Object { $_ -match "unregister" }) | Should -BeNullOrEmpty
        Should -Invoke Read-AltaLine -Times 0
    }

    It "deletes a .wslconfig it alone filled, and puts back an earlier vmIdleTimeout" {
        New-State -State @{ distro = "Ubuntu-24.04"; wslconfig_previous = "" } -WslConfig "[wsl2]`nvmIdleTimeout=-1"
        Invoke-AltaUninstall -ArgList @() 6>$null | Should -Be 0
        Test-Path (Join-Path $env:USERPROFILE ".wslconfig") | Should -BeFalse
        New-State -State @{ distro = "Ubuntu-24.04"; wslconfig_previous = "60000" } -WslConfig "[wsl2]`nvmIdleTimeout=-1"
        Invoke-AltaUninstall -ArgList @() 6>$null | Should -Be 0
        (Get-Content -Raw (Join-Path $env:USERPROFILE ".wslconfig")).Trim() | Should -Be "[wsl2]`nvmIdleTimeout=60000"
    }

    It "asks for an administrator only when the task cannot be deleted otherwise" {
        New-State -State @{ distro = "Ubuntu-24.04" }
        Mock Invoke-Schtasks {
            if ($Arguments[0] -eq "/Query") { return @{ Code = $(if ($global:U.Task) { 0 } else { 1 }); Out = "" } }
            return @{ Code = 1; Out = "Access is denied." }
        }
        Mock Invoke-Elevated { $global:U.Elevated++; $global:U.Task = $false; 0 }
        Invoke-AltaUninstall -ArgList @() 6>$null | Should -Be 0
        $global:U.Elevated | Should -Be 1
    }

    It "--remove-distro deletes the distribution only when its exact name is typed" {
        New-State -State @{ distro = "Ubuntu-24.04" }
        Mock Read-AltaLine { "ubuntu-24.04" }
        Invoke-AltaUninstall -ArgList @("--remove-distro") 6>$null | Should -Be 0
        ($global:U.Wsl | Where-Object { $_ -match "unregister" }) | Should -BeNullOrEmpty
        New-State -State @{ distro = "Ubuntu-24.04" }
        Mock Read-AltaLine { "Ubuntu-24.04" }
        Invoke-AltaUninstall -ArgList @("--remove-distro") 6>$null | Should -Be 0
        $global:U.Wsl | Should -Contain "--unregister Ubuntu-24.04"
    }

    It "refuses unknown arguments" {
        New-State -State @{}
        Invoke-AltaUninstall -ArgList @("--force") 6>$null | Should -Be 2
        $global:U.Task | Should -BeTrue
    }
}
