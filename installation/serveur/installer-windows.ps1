<#
installer-windows.ps1 : prépare un PC Windows 11 pour héberger la pile média dans WSL2 (Ubuntu 24.04 + systemd + Docker Engine),
puis lance installer.sh dans Ubuntu. À lancer dans PowerShell « en tant qu'administrateur », depuis le dossier du kit :

    Set-ExecutionPolicy -Scope Process Bypass
    .\installer-windows.ps1 -Simuler          # contrôles et plan, ne change rien
    .\installer-windows.ps1                   # préparation + installation (un redémarrage peut être demandé : relancer ensuite)
    .\installer-windows.ps1 -Retour           # retire tâche planifiée, règles de pare-feu, réglages d'alimentation posés ici
                                              # (Ubuntu et la pile ne sont pas supprimés : dans Ubuntu, installer.sh --retour)

Ce que fait le script (chaque étape vérifie l'état avant d'agir ; relançable) :
  1. contrôles : administrateur, Windows 11 22H2 ou plus (réseau « miroir » de WSL), virtualisation active, Docker Desktop
  2. fonctions Windows WSL + plateforme de machine virtuelle, puis « wsl --install Ubuntu-24.04 » (redémarrage si demandé)
  3. %USERPROFILE%\.wslconfig : networkingMode=mirrored (le serveur a l'adresse du PC sur le réseau), vmIdleTimeout=-1, mémoire
  4. /etc/wsl.conf dans Ubuntu : systemd=true
  5. tâche planifiée « Pile media (WSL) » au DÉMARRAGE de Windows, sans session ouverte (S4U) : garde Ubuntu allumé
  6. alimentation : pas de veille ni d'hibernation sur secteur ; redémarrages de Windows Update hors heures d'activité 8 h - 2 h
  7. pare-feu : ports de la pile ouverts au SEUL réseau local (profil Privé + pare-feu Hyper-V de WSL)
  8. port 445 : pris par Windows (service « Serveur », partage de fichiers). La box (kit box) joint Samba sur 445 SEULEMENT :
     -LibererPort445 arrête et désactive le service « Serveur » de Windows (ce PC ne partage plus ses dossiers ni ses imprimantes ;
     redémarrage nécessaire) et garde Samba sur 445 ; sans cette option, Samba part sur 4450 et la box ne lira PAS la bibliothèque
  9. copie du kit dans Ubuntu et lancement de installer.sh --appliquer

Limites (dites honnêtement) : voir installation/LISEZMOI.md, partie « PC Windows ».
NON ESSAYÉ SUR UN VRAI WINDOWS : seules l'analyse statique (PSScriptAnalyzer) et les parties sans Windows (tests Pester avec
doublures : tests/installer-windows.Tests.ps1) ont été vérifiées ; chaque réglage a été relu contre la documentation Microsoft.

Encodage : ce fichier DOIT rester en UTF-8 AVEC BOM (Windows PowerShell 5.1 lit sinon les accents de travers).
#>
[CmdletBinding()]
param(
    [switch]$Simuler,
    [switch]$Retour,
    [string]$Distribution = "Ubuntu-24.04",
    [int]$MemoireGo = 0,         # 0 = 60 % de la mémoire du PC pour WSL
    [switch]$LibererPort445,     # désactive le service « Serveur » (LanmanServer) de Windows pour laisser le port 445 à Samba
    [switch]$ChargerSeulement    # pour les tests : définit les fonctions, ne fait rien
)
$ErrorActionPreference = "Stop"
$env:WSL_UTF8 = "1"              # sortie de wsl.exe en UTF-8 (sinon UTF-16 : noms de distributions illisibles)
$Kit = Split-Path -Parent $MyInvocation.MyCommand.Path
$NomTache = "Pile media (WSL)"
$NomRegle = "Pile media"
$Ports = @(8480, 8484, 2586, 3010, 7878, 8989, 9696, 6767, 8481, 3579, 8282, 11011, 7889, 8485)
$PortSamba = 4450
$CleWU = "HKLM:\SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate"   # heures d'activité : clés documentées (waas-restart)
$Journal = Join-Path $(if ($env:ProgramData) { $env:ProgramData } else { [IO.Path]::GetTempPath() }) "pile-media-installation.log"
function Etape($t) { $m = "`n[{0}] ==== {1}" -f (Get-Date -Format HH:mm:ss), $t; Write-Host $m -ForegroundColor Cyan; Add-Content $Journal $m }
function Ok($t)    { Write-Host "   OK      $t" -ForegroundColor Green; Add-Content $Journal "   OK      $t" }
function AFaire($t){ Write-Host "   À FAIRE $t" -ForegroundColor Yellow; Add-Content $Journal "   À FAIRE $t" }
function Echec($t) { Write-Host "   ÉCHEC   $t" -ForegroundColor Red; Add-Content $Journal "   ÉCHEC   $t"; exit 1 }
function Faire($t, [scriptblock]$b) { if ($Simuler) { Write-Host "   [simulation] $t" } else { & $b; Ok $t } }

# ---------------------------------------------------------------- parties sans Windows (testées par Pester)
# maison.env est en UTF-8 SANS BOM (lu par installer.sh) : Get-Content/Set-Content de Windows PowerShell 5.1 le liraient
# en ANSI et l'écriraient avec BOM (accents de MAISON_NOM abîmés) ; d'où ces deux fonctions.
function LireTexte([string]$Chemin) { [IO.File]::ReadAllText($Chemin, (New-Object Text.UTF8Encoding $false)) }
function EcrireTexte([string]$Chemin, [string]$Texte) { [IO.File]::WriteAllText($Chemin, $Texte, (New-Object Text.UTF8Encoding $false)) }
function ReglerLigne([string]$Texte, [string]$Cle, [string]$Valeur) {
    # remplace « CLE=... » (ligne entière) ; l'ajoute à la fin si elle manque ; garde les fins de ligne du fichier
    $motif = "(?m)^" + [regex]::Escape($Cle) + "=[^\r\n]*"
    if ($Texte -match $motif) { return [regex]::Replace($Texte, $motif, "$Cle=$Valeur") }
    $fin = if ($Texte.Contains("`r`n")) { "`r`n" } else { "`n" }
    if ($Texte.Length -and -not $Texte.EndsWith("`n")) { $Texte += $fin }
    return $Texte + "$Cle=$Valeur" + $fin
}
function ValeurLigne([string]$Texte, [string]$Cle) {
    $m = [regex]::Match($Texte, "(?m)^" + [regex]::Escape($Cle) + "=([^\r\n]*)")
    if ($m.Success) { return $m.Groups[1].Value.Trim().Trim('"') } else { return "" }
}
function TexteWslConfig([int]$Go) {
    # Documentation Microsoft (learn.microsoft.com/windows/wsl/wsl-config, relue le 23/12/2026) :
    #  [wsl2] networkingMode=mirrored (Windows 11 22H2 et plus) ; memory ;
    #  [general] instanceIdleTimeout=-1 : « Set to -1 to disable auto shutdown » de la distribution
    #  (vmIdleTimeout n'accepte pas -1 d'après la doc : on ne s'en sert plus) ;
    #  [experimental] hostAddressLoopback=true (mode miroir seulement).
    return @"
# posé par installer-windows.ps1 (pile média) ; copie d'avant : .wslconfig.avant-pile-media
[wsl2]
networkingMode=mirrored
memory=${Go}GB
[general]
instanceIdleTimeout=-1
[experimental]
hostAddressLoopback=true
"@
}
function PortsPareFeu([int[]]$PortsPile, [int]$Samba) { return @($PortsPile + $Samba | Sort-Object -Unique) }
function MemoireWsl([int]$MemGo, [int]$Demande) { if ($Demande -gt 0) { return $Demande } return [int][math]::Max(4, [math]::Floor($MemGo * 0.6)) }
if ($ChargerSeulement) { return }

# ---------------------------------------------------------------- retour
if ($Retour) {
    Etape "retour : réglages Windows posés par ce script"
    Unregister-ScheduledTask -TaskName $NomTache -Confirm:$false -ErrorAction SilentlyContinue
    Get-NetFirewallRule -DisplayName "$NomRegle*" -ErrorAction SilentlyContinue | Remove-NetFirewallRule
    Get-NetFirewallHyperVRule -ErrorAction SilentlyContinue | Where-Object { $_.DisplayName -like "$NomRegle*" } | Remove-NetFirewallHyperVRule
    powercfg /change standby-timeout-ac 30 | Out-Null
    if (Test-Path $CleWU) { foreach ($n in "SetActiveHours", "ActiveHoursStart", "ActiveHoursEnd") { Remove-ItemProperty $CleWU -Name $n -ErrorAction SilentlyContinue } }
    $marque = Join-Path $env:ProgramData "pile-media-lanmanserver-desactive.txt"
    if (Test-Path $marque) { Set-Service LanmanServer -StartupType Automatic; Start-Service LanmanServer -ErrorAction SilentlyContinue; Remove-Item $marque; Ok "service « Serveur » de Windows (partage de fichiers) réactivé" }
    $wc = Join-Path $env:USERPROFILE ".wslconfig"
    if (Test-Path "$wc.avant-pile-media") { Copy-Item "$wc.avant-pile-media" $wc -Force } elseif (Test-Path $wc) { Remove-Item $wc }
    Ok "tâche planifiée, règles de pare-feu, .wslconfig et veille (30 min sur secteur) remis"
    Write-Host "   Ubuntu et la pile restent installés. Pour retirer la pile : wsl -d $Distribution -u root -- /root/kit/serveur/installer.sh --retour"
    Write-Host "   Pour supprimer Ubuntu et toutes ses données : wsl --unregister $Distribution"
    exit 0
}

# ---------------------------------------------------------------- 1. contrôles
Etape "1. contrôles"
if (-not (Get-Command EstAdministrateur -ErrorAction SilentlyContinue)) {   # (une doublure peut la remplacer pendant les essais)
    function EstAdministrateur { ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator) }
}
if (-not (EstAdministrateur)) { Echec "lancer PowerShell en tant qu'administrateur" }
$build = [int](Get-CimInstance Win32_OperatingSystem).BuildNumber
if ($build -lt 22621) { Echec "Windows 11 22H2 (build 22621) ou plus est nécessaire pour le réseau « miroir » de WSL (build actuel : $build). Sur Windows 10, préférer le Raspberry Pi." }
Ok "Windows build $build"
$cpu = Get-CimInstance Win32_Processor | Select-Object -First 1
$hv = (Get-CimInstance Win32_ComputerSystem).HypervisorPresent
if (-not $cpu.VirtualizationFirmwareEnabled -and -not $hv) { Echec "la virtualisation est désactivée dans le BIOS/UEFI (Intel VT-x / AMD-V) : l'activer puis relancer" }
Ok "virtualisation disponible"
$memGo = [math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB)
if ($memGo -lt 8) { AFaire "PC à $memGo Go : WSL prendra le profil pi4-4go (réduit) ; 8 Go ou plus conseillés" }
$MemoireGo = MemoireWsl $memGo $MemoireGo
Ok "mémoire du PC : $memGo Go, attribuée à WSL : $MemoireGo Go"
if (Get-Process "Docker Desktop" -ErrorAction SilentlyContinue) {
    AFaire "Docker Desktop est lancé : il ne fonctionne qu'avec une session ouverte et ses intégrations WSL entrent en conflit avec Docker Engine dans Ubuntu. Le quitter et désactiver son démarrage automatique (Paramètres > General), ou décocher l'intégration de $Distribution (Paramètres > Resources > WSL integration)."
}
if (-not (Test-Path (Join-Path $Kit "maison.env"))) { Echec "maison.env absent à côté du script : copier maison.env.exemple en maison.env et le remplir (SERVEUR_IP = adresse de ce PC)" }
$lan = Get-NetIPConfiguration | Where-Object { $_.IPv4DefaultGateway -and $_.NetAdapter.Status -eq "Up" } | Select-Object -First 1
if (-not $lan) { Echec "aucune carte réseau active avec passerelle" }
$ip = $lan.IPv4Address.IPAddress
Ok "adresse du PC sur le réseau : $ip ($($lan.InterfaceAlias)) ; la réserver dans la box Internet"
$profilReseau = (Get-NetConnectionProfile -InterfaceIndex $lan.InterfaceIndex).NetworkCategory
if ($profilReseau -ne "Private") { AFaire "le réseau « $($lan.InterfaceAlias) » est en profil $profilReseau : le passer en « Privé » (Paramètres > Réseau), sinon le pare-feu bloque la box et les téléphones" }

# ---------------------------------------------------------------- 2. WSL et Ubuntu
Etape "2. WSL2 et $Distribution"
$redemarrer = $false
foreach ($f in "Microsoft-Windows-Subsystem-Linux", "VirtualMachinePlatform") {
    $etat = (Get-WindowsOptionalFeature -Online -FeatureName $f).State
    if ($etat -ne "Enabled") { Faire "activer la fonction $f" { Enable-WindowsOptionalFeature -Online -FeatureName $f -NoRestart -All | Out-Null }; $redemarrer = $true }
    else { Ok "fonction $f active" }
}
if ($redemarrer -and -not $Simuler) { AFaire "REDÉMARRER Windows puis relancer ce script (les fonctions WSL s'activent au redémarrage)"; exit 0 }
Faire "mise à jour de WSL (wsl --update)" { wsl.exe --update | Out-Null }
$distros = (wsl.exe -l -q) -replace "`0", "" | Where-Object { $_ }
if ($distros -notcontains $Distribution) {
    Faire "installer $Distribution (sans compte utilisateur : la pile tourne en root dans WSL)" {
        wsl.exe --install -d $Distribution --no-launch | Out-Null
        if ($LASTEXITCODE -ne 0) {   # Microsoft Store bloqué ou indisponible : téléchargement direct (option documentée --web-download)
            wsl.exe --install -d $Distribution --no-launch --web-download | Out-Null }
        wsl.exe -d $Distribution -u root -- true | Out-Null
        if ($LASTEXITCODE -ne 0) { Echec "$Distribution ne démarre pas après l'installation (wsl --install). Redémarrer Windows et relancer ce script" }
    }
} else { Ok "$Distribution déjà installée" }

# ---------------------------------------------------------------- 3-4. réglages WSL
Etape "3. réglages de WSL (.wslconfig) et d'Ubuntu (wsl.conf)"
$wc = Join-Path $env:USERPROFILE ".wslconfig"
$voulu = TexteWslConfig $MemoireGo
if ((Test-Path $wc) -and ((LireTexte $wc) -eq $voulu)) { Ok ".wslconfig déjà réglé" } else {
    Faire "écrire $wc (réseau miroir, mémoire $MemoireGo Go, pas d'arrêt pour inactivité)" {
        if ((Test-Path $wc) -and -not (Test-Path "$wc.avant-pile-media")) { Copy-Item $wc "$wc.avant-pile-media" }
        EcrireTexte $wc $voulu
    }
}
Faire "systemd dans Ubuntu (/etc/wsl.conf), puis redémarrage de WSL" {
    wsl.exe -d $Distribution -u root -- sh -c "printf '[boot]\nsystemd=true\n[user]\ndefault=root\n[network]\ngenerateResolvConf=true\n' > /etc/wsl.conf"
    wsl.exe --shutdown; Start-Sleep 5
    $pid1 = (wsl.exe -d $Distribution -u root -- ps -p 1 -o comm=) -join ""
    if ($pid1.Trim() -ne "systemd") { Echec "systemd ne démarre pas dans $Distribution (wsl --update, puis relancer)" }
}

# ---------------------------------------------------------------- 5. démarrage sans session
Etape "4. démarrage automatique au lancement de Windows, sans session ouverte"
$action = New-ScheduledTaskAction -Execute "wsl.exe" -Argument "-d $Distribution -u root -- /bin/sh -c `"exec sleep infinity`""
$declencheur = New-ScheduledTaskTrigger -AtStartup
$utilisateur = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType S4U -RunLevel Highest
$reglages = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) -StartWhenAvailable
Faire "tâche planifiée « $NomTache » (au démarrage, compte $env:USERNAME sans mot de passe stocké, relancée si elle s'arrête)" {
    Register-ScheduledTask -TaskName $NomTache -Action $action -Trigger $declencheur -Principal $utilisateur -Settings $reglages -Force | Out-Null
    Start-ScheduledTask -TaskName $NomTache
}

# ---------------------------------------------------------------- 6. alimentation et Windows Update
Etape "5. veille, hibernation, Windows Update"
Faire "pas de veille ni d'hibernation sur secteur ; écran éteint après 10 min" {
    powercfg /change standby-timeout-ac 0 | Out-Null; powercfg /change hibernate-timeout-ac 0 | Out-Null; powercfg /change monitor-timeout-ac 10 | Out-Null
}
Faire "Windows Update : heures d'activité 8 h - 2 h, soit 18 h, le maximum permis (les redémarrages automatiques tombent entre 2 h et 8 h ; la pile repart seule)" {
    # stratégie documentée (learn.microsoft.com/windows/deployment/update/waas-restart) : SetActiveHours=1, ActiveHoursStart, ActiveHoursEnd
    if (-not (Test-Path $CleWU)) { New-Item -Path $CleWU -Force | Out-Null }
    Set-ItemProperty $CleWU -Name SetActiveHours -Value 1 -Type DWord
    Set-ItemProperty $CleWU -Name ActiveHoursStart -Value 8 -Type DWord; Set-ItemProperty $CleWU -Name ActiveHoursEnd -Value 2 -Type DWord
}

# ---------------------------------------------------------------- 8. port 445 et maison.env
Etape "6. Samba : port 445"
$pris445 = Get-NetTCPConnection -LocalPort 445 -State Listen -ErrorAction SilentlyContinue
$fme = Join-Path $Kit "maison.env"
$me = LireTexte $fme
if ($pris445 -and $LibererPort445) {
    Faire "service « Serveur » de Windows arrêté et désactivé (port 445 laissé à Samba de la pile ; ce PC ne partage plus de dossiers)" {
        Set-Service LanmanServer -StartupType Disabled; Stop-Service LanmanServer -Force -ErrorAction SilentlyContinue
        Set-Content (Join-Path $env:ProgramData "pile-media-lanmanserver-desactive.txt") (Get-Date -Format s)
    }
    if (-not $Simuler -and (Get-NetTCPConnection -LocalPort 445 -State Listen -ErrorAction SilentlyContinue)) {
        AFaire "le port 445 reste tenu par le système jusqu'au prochain démarrage : REDÉMARRER le PC puis relancer ce script"; exit 3 }
} elseif ($pris445) {
    AFaire "le port 445 est tenu par Windows (service « Serveur ») : Samba de la pile publié sur $PortSamba. ATTENTION : la box ne sait joindre Samba que sur 445 ; relancer avec -LibererPort445 (recommandé, voir LISEZMOI.md)"
    if ((ValeurLigne $me "SAMBA_PORT") -ne "$PortSamba") { Faire "SAMBA_PORT=$PortSamba dans maison.env" { EcrireTexte $fme (ReglerLigne (LireTexte $fme) "SAMBA_PORT" "$PortSamba") } }
}
if (-not $pris445 -and (ValeurLigne $me "SAMBA_PORT") -eq "$PortSamba") {
    Faire "SAMBA_PORT=445 dans maison.env (port libre)" { EcrireTexte $fme (ReglerLigne (LireTexte $fme) "SAMBA_PORT" "445") } }
if (-not (ValeurLigne $me "SERVEUR_IP")) {
    Faire "SERVEUR_IP=$ip dans maison.env" { EcrireTexte $fme (ReglerLigne (LireTexte $fme) "SERVEUR_IP" $ip) }
}

# ---------------------------------------------------------------- 7. pare-feu
Etape "7. pare-feu : ports de la pile ouverts au réseau local seulement"
# port de Samba RÉEL (445 après -LibererPort445, sinon 4450) : sans lui la box ne joint pas la bibliothèque
$sambaReel = [int](ValeurLigne (LireTexte (Join-Path $Kit "maison.env")) "SAMBA_PORT"); if (-not $sambaReel) { $sambaReel = 445 }
$tous = PortsPareFeu $Ports $sambaReel
Faire "règle Windows « $NomRegle » (TCP $($tous -join ', '), profil Privé, sous-réseau local)" {
    Get-NetFirewallRule -DisplayName "$NomRegle*" -ErrorAction SilentlyContinue | Remove-NetFirewallRule
    New-NetFirewallRule -DisplayName "$NomRegle (TCP)" -Direction Inbound -Protocol TCP -LocalPort $tous -RemoteAddress LocalSubnet -Profile Private -Action Allow | Out-Null
}
Faire "règle du pare-feu Hyper-V de WSL (réseau miroir)" {
    $vm = "{40E0AC32-46A5-438A-A0B2-2B479E8F2E90}"   # identifiant de la machine virtuelle de WSL (documentation Microsoft)
    Get-NetFirewallHyperVRule -ErrorAction SilentlyContinue | Where-Object { $_.DisplayName -like "$NomRegle*" } | Remove-NetFirewallHyperVRule
    New-NetFirewallHyperVRule -Name "pile-media-tcp" -DisplayName "$NomRegle (WSL)" -Direction Inbound -VMCreatorId $vm -Protocol TCP -LocalPorts $tous -Action Allow | Out-Null
}

# ---------------------------------------------------------------- 9. installation dans Ubuntu
Etape "8. installation de la pile dans $Distribution"
$src = (wsl.exe -d $Distribution -u root -- wslpath -a ($Kit -replace '\\', '/')) -join ""
$cmd = "set -e; rm -rf /root/kit/serveur; mkdir -p /root/kit; cp -r '$src' /root/kit/serveur; cd /root/kit/serveur; sed -i 's/\r$//' *.sh *.env* kit.py; chmod 600 secrets-maison.env 2>/dev/null || true; chmod 755 *.sh kit.py; ./installer.sh "
if ($Simuler) { wsl.exe -d $Distribution -u root -- bash -c ($cmd + "--simuler"); exit $LASTEXITCODE }
wsl.exe -d $Distribution -u root -- bash -c ($cmd + "--appliquer")
if ($LASTEXITCODE -ne 0) { Echec "installer.sh a échoué (journal dans Ubuntu : /var/lib/media-kit/journal/) ; relancer ce script après correction" }
Ok "pile installée. Contrôle à tout moment : wsl -d $Distribution -u root -- /root/kit/serveur/installer.sh --verifier"
Write-Host "`nÀ vérifier une fois : redémarrer le PC SANS ouvrir de session, attendre 5 min, puis ouvrir http://$ip`:8480 depuis un téléphone."
