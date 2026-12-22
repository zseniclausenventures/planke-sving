& {
# planke-sving: installasjon og oppdatering for Windows. Kan kjøres flere ganger.
#   irm https://raw.githubusercontent.com/zseniclausenventures/planke-sving/main/scripts/install-windows.ps1 | iex
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$ref = if ($env:PLANKE_SVING_REF) { $env:PLANKE_SVING_REF } else { 'main' }
$hjem = Join-Path $env:USERPROFILE '.planke-sving'
$klippverk = Join-Path $env:USERPROFILE '.klippverk'
$venv = Join-Path $hjem 'venv'
$python = Join-Path $venv 'Scripts\python.exe'
$pythonw = Join-Path $venv 'Scripts\pythonw.exe'
$navn = 'planke-sving'

function Velg-Mappe([string]$tekst) {
  Add-Type -AssemblyName System.Windows.Forms
  $d = New-Object System.Windows.Forms.FolderBrowserDialog
  $d.Description = $tekst
  $eier = New-Object System.Windows.Forms.Form -Property @{ TopMost = $true }
  if ($d.ShowDialog($eier) -ne 'OK') { throw "Ingen mappe ble valgt ($tekst)." }
  $d.SelectedPath
}

function Finn-Opptaksmappe {
  # Skrivebordet kan være flyttet til OneDrive.
  foreach ($rot in @([Environment]::GetFolderPath('Desktop'), (Join-Path $env:USERPROFILE 'Desktop')) | Select-Object -Unique) {
    $m = Join-Path $rot 'Mobilopptak'
    if (Test-Path -LiteralPath $m -PathType Container) { return $m }
  }
}

function Finn-Drivemapper([string]$mappenavn) {
  # Leter under «Min disk» i Google Drive, inntil tre nivåer ned.
  foreach ($disk in Get-PSDrive -PSProvider FileSystem) {
    foreach ($drive in 'Min disk', 'My Drive') {
      $rot = Join-Path $disk.Root $drive
      if (Test-Path -LiteralPath $rot) {
        Get-ChildItem -LiteralPath $rot -Directory -Recurse -Depth 2 -ErrorAction SilentlyContinue |
          Where-Object { $_.Name -eq $mappenavn } | ForEach-Object { $_.FullName }
      }
    }
  }
}

function Stopp-App {
  Stop-ScheduledTask -TaskName $navn -ErrorAction SilentlyContinue
  # Bare våre egne prosesser: de som kjører fra appens mappe eller med modulen planke_sving.
  Get-CimInstance Win32_Process -Filter "Name like 'python%'" |
    Where-Object { $_.CommandLine -and ($_.CommandLine -like '*planke_sving*' -or $_.CommandLine -like "*$venv*") } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
}

function Ny-Snarvei([string]$sti, [string]$argumenter, [string]$ikon, [string]$beskrivelse) {
  $s = (New-Object -ComObject WScript.Shell).CreateShortcut($sti)
  $s.TargetPath = $pythonw
  $s.Arguments = "-m planke_sving $argumenter"
  $s.WorkingDirectory = $hjem
  $s.IconLocation = $ikon
  $s.Description = $beskrivelse
  $s.Save()
}

Write-Host ''
Write-Host '== planke-sving: installasjon og oppdatering ==' -ForegroundColor Cyan
$tmp = Join-Path $env:TEMP ('planke-sving-' + [guid]::NewGuid().ToString('N'))
try {
  # 1. Snippmaster må være på plass: transkriberingen bruker Python-miljøet og modellene derfra.
  if (-not (Test-Path (Join-Path $klippverk 'venv\Scripts\python.exe'))) {
    throw 'Fant ikke Snippmaster. Installer og start Snippmaster én gang først, og kjør dette på nytt.'
  }
  if (-not (Test-Path (Join-Path $klippverk 'hf_token'))) {
    Write-Host '      Hugging Face-nøkkelen mangler. Talerskillet virker ikke før den er lagt inn i Snippmaster.' -ForegroundColor Yellow
  }
  New-Item -ItemType Directory -Force -Path $hjem, $tmp | Out-Null
  Write-Host '[1/6] Snippmaster er på plass.'

  # 2. Appen og pakkene, i et eget miljø. Snippmasters miljø røres ikke.
  $uv = (Get-Command (Join-Path $klippverk 'bin\uv.exe'), (Join-Path $hjem 'bin\uv.exe'), 'uv.exe' -ErrorAction SilentlyContinue | Select-Object -First 1).Source
  if (-not $uv) {
    Write-Host '      Henter uv ...'
    $env:UV_INSTALL_DIR = Join-Path $hjem 'bin'; $env:UV_NO_MODIFY_PATH = '1'
    powershell -NoProfile -ExecutionPolicy Bypass -Command 'irm https://astral.sh/uv/install.ps1 | iex' | Out-Null
    $uv = Join-Path $hjem 'bin\uv.exe'
    if (-not (Test-Path $uv)) { throw 'Kunne ikke installere uv.' }
  }
  Write-Host '[2/6] Installerer appen ...'
  $zip = Join-Path $tmp 'app.zip'
  Invoke-WebRequest "https://github.com/zseniclausenventures/planke-sving/archive/$ref.zip" -OutFile $zip -UseBasicParsing
  Expand-Archive $zip -DestinationPath $tmp
  $kilde = (Get-ChildItem $tmp -Directory | Select-Object -First 1).FullName
  Stopp-App
  $env:UV_PROJECT_ENVIRONMENT = $venv
  & $uv sync --project $kilde --python 3.12 --frozen --no-dev --no-editable --reinstall-package planke-sving --quiet
  if ($LASTEXITCODE -ne 0) { throw 'Pakkene kunne ikke installeres. Sjekk nettet og prøv igjen.' }
  Remove-Item Env:UV_PROJECT_ENVIRONMENT

  # 3. Mappene. Finnes de der de pleier, spørres det ikke.
  $cfg = $null
  $cfgfil = Join-Path $hjem 'config.json'
  if (Test-Path $cfgfil) { $cfg = Get-Content $cfgfil -Raw -Encoding UTF8 | ConvertFrom-Json }
  $velg = [bool]$env:PLANKE_SVING_VELG
  $o = [char]0xF8
  $iDrive = '\\(Min disk|My Drive)\\'
  $opptak = $protokoll = $null
  if (-not $velg) {
    # Rekkefølge: mappen i Drive som alt er valgt, «Møteopptak» i Drive, den gamle mappen, «Mobilopptak» på skrivebordet.
    if ($cfg -and $cfg.opptaksmappe -match $iDrive -and (Test-Path -LiteralPath $cfg.opptaksmappe)) { $opptak = $cfg.opptaksmappe }
    if (-not $opptak) {
      $funnet = @(Finn-Drivemapper "M${o}teopptak")
      if ($funnet.Count -eq 1) { $opptak = $funnet[0] }
      elseif ($funnet.Count -eq 0 -and $cfg) {
        if (Test-Path -LiteralPath $cfg.opptaksmappe) { $opptak = $cfg.opptaksmappe }
        elseif ($cfg.opptaksmappe -match $iDrive) { throw 'Finner ikke opptaksmappen i Google Drive. Start Google Drive, vent litt og kjør dette på nytt.' }
      }
      elseif ($funnet.Count -eq 0) { $opptak = Finn-Opptaksmappe }
    }
    if ($cfg) { $protokoll = $cfg.protokollmappe }
    else {
      $funnet = @(Finn-Drivemapper "M${o}tereferater")
      if ($funnet.Count -eq 1) { $protokoll = $funnet[0] }
    }
  }
  if (-not $opptak) {
    Write-Host '      Velg mappen der opptakene legges (et vindu har åpnet seg).' -ForegroundColor Yellow
    $opptak = Velg-Mappe 'Velg mappen der lydopptakene legges'
  }
  if (-not $protokoll) {
    Write-Host '      Velg mappen med styrereferatene (et vindu har åpnet seg). Nye utkast lagres også der.' -ForegroundColor Yellow
    $protokoll = Velg-Mappe 'Velg mappen med styrereferatene. Nye utkast lagres også der.'
  }
  Write-Host "[3/6] Opptak:     $opptak"
  Write-Host "      Protokoller: $protokoll"
  & $python -m planke_sving oppsett $opptak $protokoll
  if ($LASTEXITCODE -ne 0) { throw 'Mappene kunne ikke lagres.' }

  # 4. Nøkkelen skrives skjult, sendes på stdin og lagres i Windows Credential Manager.
  & $python -m planke_sving har-nokkel
  if ($LASTEXITCODE -eq 0) {
    Write-Host '[4/6] Anthropic-nøkkelen finnes allerede.'
  } else {
    $ok = $false
    foreach ($forsok in 1..3) {
      $s = Read-Host '[4/6] Lim inn Anthropic-nøkkelen (sk-ant-...) og trykk Enter. Den vises ikke' -AsSecureString
      $b = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($s)
      try { [Runtime.InteropServices.Marshal]::PtrToStringBSTR($b) | & $python -m planke_sving nokkel }
      finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($b) }
      if ($LASTEXITCODE -eq 0) { $ok = $true; break }
    }
    if (-not $ok) { throw 'Nøkkelen ble ikke lagret. Kjør installasjonen på nytt når du har riktig nøkkel.' }
  }

  # 5. Autostart ved pålogging, uten vindu. Standardvalgene i Windows stopper oppgaver på batteri og etter tre døgn.
  $oppstart = Join-Path ([Environment]::GetFolderPath('Startup')) 'planke-sving.lnk'
  try {
    $bruker = [Security.Principal.WindowsIdentity]::GetCurrent().Name
    $innstillinger = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable `
      -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
    Register-ScheduledTask -TaskName $navn -Force -Description 'Lager utkast til styreprotokoll fra nye lydopptak' `
      -Action (New-ScheduledTaskAction -Execute $pythonw -Argument '-m planke_sving overvak' -WorkingDirectory $hjem) `
      -Trigger (New-ScheduledTaskTrigger -AtLogOn -User $bruker) `
      -Principal (New-ScheduledTaskPrincipal -UserId $bruker -LogonType Interactive -RunLevel Limited) `
      -Settings $innstillinger -ErrorAction Stop | Out-Null
    Remove-Item -LiteralPath $oppstart -ErrorAction SilentlyContinue
    Start-ScheduledTask -TaskName $navn
    Write-Host '[5/6] Starter automatisk ved pålogging (Planlagte oppgaver).'
  } catch {
    # Noen maskiner krever administrator for dette. Oppstart-mappen gir samme resultat.
    Ny-Snarvei $oppstart 'overvak' 'shell32.dll,3' 'Overvåker opptaksmappen'
    Start-Process $pythonw '-m planke_sving overvak' -WorkingDirectory $hjem
    Write-Host '[5/6] Starter automatisk ved pålogging (Oppstart-mappen).'
  }

  # 6. Snarveier og navnet som vises på varslene
  $skrivebord = [Environment]::GetFolderPath('Desktop')
  Ny-Snarvei (Join-Path $skrivebord 'planke-sving.lnk') 'aapne' 'shell32.dll,3' 'Åpner mappen med styrereferater'
  Ny-Snarvei (Join-Path $skrivebord 'planke-sving - Kjør nå.lnk') 'kjor' 'shell32.dll,137' 'Behandler nye opptak med en gang'
  $reg = 'HKCU:\Software\Classes\AppUserModelId\planke-sving'
  New-Item $reg -Force | Out-Null
  New-ItemProperty $reg -Name DisplayName -Value 'planke-sving' -Force | Out-Null
  Write-Host '[6/6] Snarveiene ligger på skrivebordet.'

  $laas = Join-Path $hjem 'logs\planke-sving.log'
  $kjorer = $false
  foreach ($i in 1..20) {
    Start-Sleep -Seconds 1
    if (Get-CimInstance Win32_Process -Filter "Name like 'python%'" | Where-Object { $_.CommandLine -like '*planke_sving overvak*' }) { $kjorer = $true; break }
  }
  if (-not $kjorer) { throw "Overvåkingen startet ikke. Se $laas" }
  Write-Host ''
  Write-Host 'FERDIG: planke-sving er installert og overvåker opptaksmappen.' -ForegroundColor Green
  Write-Host 'Legg et nytt opptak i mappen, så kommer utkastet til referat av seg selv. Det kan ta flere timer for et langt møte.'
} catch {
  Write-Host ''
  Write-Host ('STOPPET: ' + $_.Exception.Message) -ForegroundColor Red
  Write-Host 'Ta et skjermbilde av dette vinduet. Det er trygt å kjøre installasjonen på nytt.'
  if ($env:PLANKE_SVING_REF) { throw }
} finally {
  Remove-Item Env:PLANKE_SVING_VELG -ErrorAction SilentlyContinue
  Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue
}
}
