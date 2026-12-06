# Ein Handelstag der Latenz-Messung (docs/plans/2026-12-06-latenz-messung.md).
# Gestartet von der Windows-Aufgabe "finance-AI Latenz-Messung" (scripts/register-latency-task.ps1),
# Montag bis Freitag. Wartet selbst auf 09:25 ET, damit die verschobenen Sommerzeiten
# in den USA und in Europa keine Rolle spielen.
#
#   poll   09:25 bis 16:05 ET, bei Abbruch neu gestartet
#   prices ab 16:12 ET (Yahoo hat Minutenkurse nur kurz)
#   owners danach
#
# Protokoll: data\logs\latency-JJJJ-MM-TT.log
#
# Test ohne Warten, auf einer anderen Datenbank:
#   powershell -File scripts\latency-day.ps1 -NoWait -Until 12:34 -Db C:\temp\probe.sqlite

param(
    [string]$Until = '16:05',
    [switch]$NoWait,
    [string]$Db = ''
)

$ErrorActionPreference = 'Continue'
$repo = Split-Path -Parent $PSScriptRoot
Set-Location $repo
$py = Join-Path $repo '.venv\Scripts\python.exe'
$env:PYTHONUTF8 = '1'
$dbArgs = if ($Db) { "--db `"$Db`"" } else { '' }

$eastern = [TimeZoneInfo]::FindSystemTimeZoneById('Eastern Standard Time')
function Get-Eastern { [TimeZoneInfo]::ConvertTimeFromUtc([DateTime]::UtcNow, $eastern) }

$logDir = Join-Path $repo 'data\logs'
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

Write-Log 'Start, warte auf 09:25 ET'
Wait-Eastern '09:25'

# Uhr stellen. Klappt nur mit Administratorrechten; sonst prüft poll die Abweichung selbst.
$sync = (cmd /c 'w32tm /resync 2>&1' | Out-String).Trim()
Write-Log "w32tm /resync: $sync"

$stopAt = [TimeSpan]::Parse($Until)
$failures = 0
while ((Get-Eastern).TimeOfDay -lt $stopAt -and $failures -lt 5) {
    Write-Log "poll bis $Until ET"
    $code = Invoke-Latency "poll --until $Until $dbArgs"
    if ((Get-Eastern).TimeOfDay -lt $stopAt) {
        $failures++
        Write-Log "poll vorzeitig beendet (Code $code), Neustart $failures von 5 in 30 s"
        Start-Sleep -Seconds 30
    }
}

Wait-Eastern '16:12'
Write-Log 'prices'
Invoke-Latency "prices $dbArgs" | Out-Null
Write-Log 'owners'
Invoke-Latency "owners $dbArgs" | Out-Null
Write-Log 'Ende'
[FinanceAI.Power]::SetThreadExecutionState([uint32]'0x80000000') | Out-Null  # zurück auf normal
