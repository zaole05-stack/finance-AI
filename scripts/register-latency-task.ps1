# Richtet die Windows-Aufgabe "finance-AI Latenz-Messung" ein (oder ersetzt sie).
# Montag bis Freitag um 14:00 Ortszeit startet scripts/latency-day.ps1; das Skript wartet
# selbst auf 09:25 ET. Läuft nur, wenn du angemeldet bist (kein Passwort nötig).
# Wieder entfernen: Unregister-ScheduledTask -TaskName 'finance-AI Latenz-Messung'

$repo = Split-Path -Parent $PSScriptRoot
$script = Join-Path $repo 'scripts\latency-day.ps1'
$action = New-ScheduledTaskAction -Execute 'powershell.exe' -WorkingDirectory $repo `
    -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$script`""
$trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday, Tuesday, Wednesday, Thursday, Friday -At '14:00'
$settings = New-ScheduledTaskSettingsSet -WakeToRun -StartWhenAvailable -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Hours 10) -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName 'finance-AI Latenz-Messung' -Action $action -Trigger $trigger `
    -Settings $settings -Description 'Latenz-Messung: poll, prices, owners (docs/plans/2026-12-06-latenz-messung.md)' -Force
