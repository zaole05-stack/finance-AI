# Richtet die Windows-Aufgabe "finance-AI Latenz-Messung" ein (oder ersetzt sie).
# Montag bis Freitag um 14:00 Ortszeit startet scripts/latency-day.ps1; das Skript wartet
# selbst auf 09:25 ET. Läuft nur, wenn du angemeldet bist (kein Passwort nötig).
# Mit höchsten Rechten, damit das Skript vor jedem poll die Uhr stellen kann (w32tm /resync).
# Deshalb in einer PowerShell "Als Administrator ausführen" starten.
# Wieder entfernen: Unregister-ScheduledTask -TaskName 'finance-AI Latenz-Messung'

$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $admin) {
    Write-Error 'Bitte in einer PowerShell als Administrator ausführen (die Aufgabe stellt die Uhr).'
    exit 1
}

$repo = Split-Path -Parent $PSScriptRoot
$script = Join-Path $repo 'scripts\latency-day.ps1'
$action = New-ScheduledTaskAction -Execute 'powershell.exe' -WorkingDirectory $repo `
    -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$script`""
$trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday, Tuesday, Wednesday, Thursday, Friday -At '14:00'
# Zweiter Auslöser bei der Anmeldung: Nach einem Neustart am Nachmittag läuft der Tag weiter
# (oder prices und owners laufen nach). Ist der Tag schon fertig, beendet sich das Skript sofort.
$logon = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
# 18 h: Ein nachgeholter Start kurz nach Mitternacht ET wartet bis 09:25 und endet gegen 16:15 ET
# (gut 16 h). Ein kürzeres Limit würde ihn mitten im Handelstag abbrechen.
$settings = New-ScheduledTaskSettingsSet -WakeToRun -StartWhenAvailable -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Hours 18) -MultipleInstances IgnoreNew
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive `
    -RunLevel Highest
Register-ScheduledTask -TaskName 'finance-AI Latenz-Messung' -Action $action -Trigger @($trigger, $logon) `
    -Settings $settings -Principal $principal -Description 'Latenz-Messung: poll, prices, owners (docs/plans/2026-12-06-latenz-messung.md)' -Force
