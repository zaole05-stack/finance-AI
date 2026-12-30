# Ein Handelstag des Daytraders (docs/plans/2026-12-27-daytrader-umsetzung.md).
# Gestartet von der Windows-Aufgabe "finance-AI Daytrader" (scripts/register-daytrader-task.ps1),
# Montag bis Freitag. Wartet selbst auf 09:25 ET, damit die verschobenen Sommerzeiten
# in den USA und in Europa keine Rolle spielen.
#
#   lauf     09:25 bis 16:05 ET, nach jedem Abbruch neu gestartet
#   bewerten ab 16:12 ET (Yahoo hat Minutenkurse nur kurz)
#   status   danach, als Tagesmeldung im Protokoll
#
# Protokoll: data\logs\daytrader-JJJJ-MM-TT.log
# Exitcode 1, wenn lauf nicht bis zum Ende lief: Die Aufgabenplanung zeigt den Tag dann als Fehler.
# Lehnt lauf ab (Code 2), folgen bewerten und status sofort, ohne auf 16:12 ET zu warten.
#
# -Db ersetzt nur data\daytrader.sqlite. Das Skript macht immer gewertete Läufe (ohne --probe);
# zum Ausprobieren: python -m finance_ai.daytrader lauf --probe --db ... --latenz-db ...

param(
    [string]$Until = '16:05',
    [switch]$NoWait,
    [string]$Db = '',
    [string]$Python = '',      # nur für Tests: Ersatz für .venv\Scripts\python.exe
    [string]$LogDir = '',      # nur für Tests: Ersatz für data\logs
    [int]$RetrySeconds = 60,
    [ValidateSet('schatten', 'paper')]
    [string]$Modus = 'schatten'
)

$ErrorActionPreference = 'Continue'
$repo = Split-Path -Parent $PSScriptRoot
Set-Location $repo
$py = if ($Python) { $Python } else { Join-Path $repo '.venv\Scripts\python.exe' }
$env:PYTHONUTF8 = '1'
$dbArgs = if ($Db) { "--db `"$Db`"" } else { '' }

$eastern = [TimeZoneInfo]::FindSystemTimeZoneById('Eastern Standard Time')
function Get-Eastern { [TimeZoneInfo]::ConvertTimeFromUtc([DateTime]::UtcNow, $eastern) }

$logDir = if ($LogDir) { $LogDir } else { Join-Path $repo 'data\logs' }
New-Item -ItemType Directory -Force $logDir | Out-Null
$log = Join-Path $logDir ('daytrader-{0:yyyy-MM-dd}.log' -f (Get-Eastern))
function Write-Log([string]$text) {
    Add-Content -Encoding utf8 -Path $log -Value ('{0:HH:mm:ss} ET  {1}' -f (Get-Eastern), $text)
}
function Wait-Eastern([string]$at) {
    if ($NoWait) { return }
    $target = (Get-Eastern).Date.Add([TimeSpan]::Parse($at))
    $seconds = ($target - (Get-Eastern)).TotalSeconds
    if ($seconds -gt 0) { Start-Sleep -Seconds ([int][Math]::Ceiling($seconds)) }
}
function Invoke-Daytrader([string]$arguments) {
    # cmd leitet stdout und stderr von Python sauber in die Datei um (PowerShell 5.1 kann das nicht).
    cmd /c "`"$py`" -m finance_ai.daytrader $arguments >> `"$log`" 2>&1"
    return $LASTEXITCODE
}

# Rechner wach halten, solange dieses Skript läuft.
Add-Type -Namespace FinanceAI -Name Power -MemberDefinition `
    '[DllImport("kernel32.dll")] public static extern uint SetThreadExecutionState(uint flags);'
[FinanceAI.Power]::SetThreadExecutionState([uint32]'0x80000001') | Out-Null  # CONTINUOUS | SYSTEM_REQUIRED

$weekday = (Get-Eastern).DayOfWeek
if (-not $NoWait -and ($weekday -eq 'Saturday' -or $weekday -eq 'Sunday')) {
    Write-Log 'Wochenende, nichts zu tun'
    exit 0
}

# Zweiter Start am selben Tag (Anmelde-Trigger, etwa nach einem Neustart): Ist der Tag
# schon fertig, nichts tun. Sonst wie gewohnt weiter, auch wenn es für lauf zu spät ist,
# damit bewerten und status noch laufen.
$stopAt = [TimeSpan]::Parse($Until)
if ((Get-Eastern).TimeOfDay -ge $stopAt -and (Test-Path $log) -and
    (Select-String -Path $log -Pattern 'Ende, lauf' -SimpleMatch -Quiet)) {
    Write-Log 'Tag schon abgeschlossen, nichts zu tun'
    [FinanceAI.Power]::SetThreadExecutionState([uint32]'0x80000000') | Out-Null
    exit 0
}

Write-Log 'Start, warte auf 09:25 ET'
Wait-Eastern '09:25'

# Bis --bis immer wieder starten: Ein Absturz kostet so nur Minuten, nicht den Tag.
$laufOk = $false
$abgelehnt = $false
$attempt = 0
while ((Get-Eastern).TimeOfDay -lt $stopAt) {
    $attempt++
    Write-Log "lauf bis $Until ET (Versuch $attempt)"
    $code = Invoke-Daytrader "lauf --modus $Modus --bis $Until $dbArgs"
    # Code 2 ändert sich nicht durch einen Neustart: falsche Argumente, zu früher Start, fehlende Freigabe, Kalender.
    if ($code -eq 2) {
        Write-Log 'lauf abgelehnt (Code 2), kein neuer Versuch'
        $abgelehnt = $true
        break
    }
    if ((Get-Eastern).TimeOfDay -ge $stopAt) {
        $laufOk = ($code -eq 0)
        break
    }
    Write-Log "lauf vorzeitig beendet (Code $code), neuer Versuch in $RetrySeconds s"
    Start-Sleep -Seconds $RetrySeconds
}
if ($attempt -eq 0) { Write-Log 'zu spät gestartet, lauf lief heute nicht' }

if (-not $abgelehnt) { Wait-Eastern '16:12' }
Write-Log 'bewerten'
Invoke-Daytrader "bewerten $dbArgs" | Out-Null
Write-Log 'status'
Invoke-Daytrader "status $dbArgs" | Out-Null
Write-Log ('Ende, lauf ' + $(if ($laufOk) { 'vollständig' } else { 'NICHT vollständig' }))
[FinanceAI.Power]::SetThreadExecutionState([uint32]'0x80000000') | Out-Null  # zurück auf normal
exit $(if ($laufOk) { 0 } else { 1 })
