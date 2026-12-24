# installer-windows.Tests.ps1 : essais Pester des parties de installer-windows.ps1 qui ne demandent pas Windows,
# puis un passage complet en -Simuler avec des DOUBLURES de toutes les commandes Windows (CIM, WSL, pare-feu, services).
# Lancer (pwsh 7, Linux ou Windows) :  Invoke-Pester -Path tests/installer-windows.Tests.ps1 -Output Detailed
# Ce que ces essais NE prouvent PAS : le comportement réel de Windows, de WSL, du pare-feu Hyper-V et de la tâche planifiée.

BeforeAll {
    $script:Script = Join-Path (Split-Path -Parent $PSScriptRoot) "installer-windows.ps1"
    . $script:Script -ChargerSeulement
}

Describe "fichier" {
    It "est en UTF-8 avec BOM (sinon Windows PowerShell 5.1 abîme les accents)" {
        $b = [IO.File]::ReadAllBytes($script:Script)
        ($b[0], $b[1], $b[2]) | Should -Be @(0xEF, 0xBB, 0xBF)
    }
    It "s'analyse sans erreur, même décodé en ANSI (1252) comme le ferait Windows PowerShell 5.1 sans BOM" {
        $b = [IO.File]::ReadAllBytes($script:Script)
        # cas d'un éditeur qui aurait retiré le BOM
        foreach ($texte in @([IO.File]::ReadAllText($script:Script), [Text.Encoding]::GetEncoding(1252).GetString($b, 3, $b.Length - 3))) {
            $e = $null; [void][Management.Automation.Language.Parser]::ParseInput($texte, [ref]$null, [ref]$e)
            $e.Count | Should -Be 0
        }
    }
}

Describe "maison.env : lecture et écriture sans abîmer les accents" {
    BeforeEach {
        $script:f = Join-Path ([IO.Path]::GetTempPath()) ("maison-" + [guid]::NewGuid() + ".env")
        [IO.File]::WriteAllText($script:f, "# réglages`nMAISON_NOM=""Chez Hélène""`nSERVEUR_IP=`nSAMBA_PORT=445`n", [Text.UTF8Encoding]::new($false))
    }
    AfterEach { Remove-Item $script:f -ErrorAction SilentlyContinue }
    It "remplace une ligne et garde le reste octet pour octet" {
        EcrireTexte $script:f (ReglerLigne (LireTexte $script:f) "SERVEUR_IP" "192.168.1.50")
        $t = LireTexte $script:f
        $t | Should -Match "(?m)^SERVEUR_IP=192\.168\.1\.50$"
        $t | Should -Match "Chez Hélène"
        $t | Should -Match "# réglages"
        [IO.File]::ReadAllBytes($script:f)[0] | Should -Not -Be 0xEF   # pas de BOM : installer.sh lit la 1re ligne telle quelle
    }
    It "ajoute la ligne si elle manque" {
        (ReglerLigne "A=1`n" "B" "2") | Should -Be "A=1`nB=2`n"
        (ReglerLigne "A=1" "B" "2") | Should -Be "A=1`nB=2`n"
    }
    It "garde les fins de ligne Windows si le fichier en a" {
        (ReglerLigne "A=1`r`nB=x`r`n" "B" "2") | Should -Be "A=1`r`nB=2`r`n"
    }
    It "lit une valeur (guillemets ôtés), vide si absente" {
        ValeurLigne (LireTexte $script:f) "MAISON_NOM" | Should -Be "Chez Hélène"
        ValeurLigne (LireTexte $script:f) "SERVEUR_IP" | Should -Be ""
        ValeurLigne (LireTexte $script:f) "ABSENT" | Should -Be ""
    }
    It "ne confond pas deux clés voisines" {
        ValeurLigne "SAMBA_PORT_X=1`nSAMBA_PORT=4450`n" "SAMBA_PORT" | Should -Be "4450"
    }
}

Describe ".wslconfig" {
    It "réseau miroir, mémoire, arrêt automatique désactivé par la clé documentée, sans vmIdleTimeout=-1" {
        $t = TexteWslConfig 6
        $t | Should -Match "(?m)^networkingMode=mirrored$"
        $t | Should -Match "(?m)^memory=6GB$"
        $t | Should -Match "(?ms)^\[general\]\s+instanceIdleTimeout=-1"
        $t | Should -Not -Match "vmIdleTimeout"
        $t | Should -Match "(?ms)^\[experimental\]\s+hostAddressLoopback=true"
    }
    It "mémoire : 60 % du PC, 4 Go au moins, ou la valeur demandée" {
        MemoireWsl 16 0 | Should -Be 9
        MemoireWsl 4 0 | Should -Be 4
        MemoireWsl 16 5 | Should -Be 5
    }
}

Describe "pare-feu" {
    It "ouvre le port RÉEL de Samba (445 après -LibererPort445)" {
        $p = PortsPareFeu @(8480, 2586) 445
        $p | Should -Contain 445
        $p | Should -Not -Contain 4450
    }
    It "ouvre 4450 quand Samba y est replié" {
        PortsPareFeu @(8480) 4450 | Should -Contain 4450
    }
}

Describe "passage complet en simulation, avec doublures de Windows" {
    BeforeAll {
        $script:dos = Join-Path ([IO.Path]::GetTempPath()) ("kitwin-" + [guid]::NewGuid())
        New-Item -ItemType Directory -Path $script:dos | Out-Null
        Copy-Item $script:Script $script:dos
        [IO.File]::WriteAllText((Join-Path $script:dos "maison.env"), "MAISON_NOM=""Essai""`nSERVEUR_IP=`nSAMBA_PORT=445`n", [Text.UTF8Encoding]::new($false))
        $env:ProgramData = $script:dos; $env:USERPROFILE = $script:dos; $env:USERDOMAIN = "PC"; $env:USERNAME = "essai"
        $global:AppelsWsl = [Collections.Generic.List[string]]::new()
        # doublures (fonctions globales : elles masquent les commandes Windows absentes ici)
        function global:Get-CimInstance($ClassName) {
            switch ($ClassName) {
                "Win32_OperatingSystem" { [pscustomobject]@{ BuildNumber = "26100" } }
                "Win32_Processor" { [pscustomobject]@{ VirtualizationFirmwareEnabled = $true } }
                "Win32_ComputerSystem" { [pscustomobject]@{ HypervisorPresent = $false; TotalPhysicalMemory = 16GB } }
            }
        }
        function global:EstAdministrateur { $true }
        function global:Get-NetIPConfiguration { [pscustomobject]@{ IPv4DefaultGateway = "192.168.1.1"; NetAdapter = [pscustomobject]@{ Status = "Up" }; IPv4Address = [pscustomobject]@{ IPAddress = "192.168.1.60" }; InterfaceAlias = "Ethernet"; InterfaceIndex = 7 } }
        function global:Get-NetConnectionProfile { [pscustomobject]@{ NetworkCategory = "Private" } }
        function global:Get-WindowsOptionalFeature { [pscustomobject]@{ State = "Enabled" } }
        function global:Get-NetTCPConnection { [pscustomobject]@{ LocalPort = 445 } }   # Windows tient 445
        function global:wsl.exe { $global:AppelsWsl.Add(($args -join " ")); if ($args -contains "-q") { "Ubuntu-24.04" } elseif ($args -contains "wslpath") { "/mnt/c/kit" }; $global:LASTEXITCODE = 0 }
        foreach ($c in "New-ScheduledTaskAction", "New-ScheduledTaskTrigger", "New-ScheduledTaskPrincipal", "New-ScheduledTaskSettingsSet") {
            Set-Item "function:global:$c" { "objet" }
        }
        Mock -CommandName Get-Process -MockWith { $null }
        $script:sortie = & {
            $Simuler = $true
            . (Join-Path $script:dos "installer-windows.ps1") -Simuler 6>&1 *>&1
        } | Out-String
    }
    AfterAll {
        Remove-Item -Recurse -Force $script:dos -ErrorAction SilentlyContinue
        foreach ($c in "EstAdministrateur", "Get-CimInstance", "Get-NetIPConfiguration", "Get-NetConnectionProfile", "Get-WindowsOptionalFeature", "Get-NetTCPConnection", "wsl.exe",
                       "New-ScheduledTaskAction", "New-ScheduledTaskTrigger", "New-ScheduledTaskPrincipal", "New-ScheduledTaskSettingsSet") { Remove-Item "function:global:$c" -ErrorAction SilentlyContinue }
    }
    It "va jusqu'à la simulation de installer.sh dans Ubuntu" {
        $script:sortie | Should -Match "8\. installation de la pile"
        ($global:AppelsWsl -join "`n") | Should -Match "installer\.sh --simuler"
    }
    It "annonce le repli de Samba sur 4450 sans -LibererPort445, et ne modifie rien" {
        $script:sortie | Should -Match "Samba de la pile publié sur 4450"
        $script:sortie | Should -Match "\[simulation\] SAMBA_PORT=4450 dans maison\.env"
        (Get-Content (Join-Path $script:dos "maison.env") -Raw) | Should -Match "SAMBA_PORT=445`n"
    }
    It "propose SERVEUR_IP = adresse du PC" {
        $script:sortie | Should -Match "\[simulation\] SERVEUR_IP=192\.168\.1\.60 dans maison\.env"
    }
    It "n'écrit pas .wslconfig en simulation" {
        Test-Path (Join-Path $script:dos ".wslconfig") | Should -BeFalse
    }
}
