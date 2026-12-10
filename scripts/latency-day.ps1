# Ein Handelstag der Latenz-Messung (docs/plans/2026-12-06-latenz-messung.md).
# Gestartet von der Windows-Aufgabe "finance-AI Latenz-Messung" (scripts/register-latency-task.ps1),
# Montag bis Freitag. Wartet selbst auf 09:25 ET, damit die verschobenen Sommerzeiten
# in den USA und in Europa keine Rolle spielen.
#
#   poll   09:25 bis 16:05 ET, nach jedem Abbruch neu gestartet (Uhr vorher gestellt)
#   prices ab 16:12 ET (Yahoo hat Minutenkurse nur kurz)
#   owners danach
#
# Protokoll: data\logs\latency-JJJJ-MM-TT.log
# Exitcode 1, wenn poll nicht bis zum Ende lief: Die Aufgabenplanung zeigt den Tag dann als Fehler.
#
# Test ohne Warten, auf einer anderen Datenbank:
#   powershell -File scripts\latency-day.ps1 -NoWait -Until 12:34 -Db C:\temp\probe.sqlite

param(
    [string]$Until = '16:05',
    [switch]$NoWait,
    [string]$Db = '',
    [string]$Python = '',      # nur für Tests: Ersatz für .venv\Scripts\python.exe
    [string]$LogDir = '',      # nur für Tests: Ersatz für data\logs
    [int]$RetrySeconds = 60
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
$log = Join-Path $logDir ('latency-{0:yyyy-MM-dd}.log' -f (Get-Eastern))
function Write-Log([string]$text) {
    Add-Content -Encoding utf8 -Path $log -Value ('{0:HH:mm:ss} ET  {1}' -f (Get-Eastern), $text)
}
function Wait-Eastern([string]$at) {
    if ($NoWait) { return }
    $target = (Get-Eastern).Date.Add([TimeSpan]::Parse($at))
    $seconds = ($target - (Get-Eastern)).TotalSeconds
    if ($seconds -gt 0) { Start-Sleep -Seconds ([int][Math]::Ceiling($seconds)) }
}
function Invoke-Latency([string]$arguments) {
    # cmd leitet stdout und stderr von Python sauber in die Datei um (PowerShell 5.1 kann das nicht).
    cmd /c "`"$py`" -m finance_ai.latency $arguments >> `"$log`" 2>&1"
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
# schon fertig, nichts tun. Sonst wie gewohnt weiter, auch wenn es für poll zu spät ist,
# damit prices und owners noch laufen.
$stopAt = [TimeSpan]::Parse($Until)
if ((Get-Eastern).TimeOfDay -ge $stopAt -and (Test-Path $log) -and
    (Select-String -Path $log -Pattern 'Ende, poll' -SimpleMatch -Quiet)) {
    Write-Log 'Tag schon abgeschlossen, nichts zu tun'
    [FinanceAI.Power]::SetThreadExecutionState([uint32]'0x80000000') | Out-Null
    exit 0
}

Write-Log 'Start, warte auf 09:25 ET'
Wait-Eastern '09:25'

# Bis --until immer wieder starten: Ein Netzausfall oder eine falsche Uhr beim Start
# kostet so nur Minuten, nicht den Tag. Vor jedem Start die Uhr stellen (braucht
# Administratorrechte, siehe register-latency-task.ps1); poll bricht bei zu großer Abweichung ab.
$pollOk = $false
$attempt = 0
while ((Get-Eastern).TimeOfDay -lt $stopAt) {
    $attempt++
    $sync = (cmd /c 'w32tm /resync 2>&1' | Out-String).Trim()
    Write-Log "w32tm /resync: $sync"
    Write-Log "poll bis $Until ET (Versuch $attempt)"
    $code = Invoke-Latency "poll --until $Until $dbArgs"
    if ((Get-Eastern).TimeOfDay -ge $stopAt) {
        $pollOk = ($code -eq 0)
        break
    }
    Write-Log "poll vorzeitig beendet (Code $code), neuer Versuch in $RetrySeconds s"
    Start-Sleep -Seconds $RetrySeconds
}
if ($attempt -eq 0) { Write-Log 'zu spät gestartet, poll lief heute nicht' }

Wait-Eastern '16:12'
Write-Log 'prices'
Invoke-Latency "prices $dbArgs" | Out-Null
Write-Log 'owners'
Invoke-Latency "owners $dbArgs" | Out-Null
Write-Log ('Ende, poll ' + $(if ($pollOk) { 'vollständig' } else { 'NICHT vollständig' }))
[FinanceAI.Power]::SetThreadExecutionState([uint32]'0x80000000') | Out-Null  # zurück auf normal
exit $(if ($pollOk) { 0 } else { 1 })
