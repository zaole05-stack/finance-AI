# Richtet die Windows-Aufgabe "finance-AI Daytrader" ein (oder ersetzt sie).
# Montag bis Freitag um 14:00 Ortszeit startet scripts/daytrader-day.ps1; das Skript wartet
# selbst auf 09:25 ET. Läuft nur, wenn du angemeldet bist (kein Passwort nötig).
# Ohne höchste Rechte: Das Skript stellt keine Uhr.
# Standard ist der Schattenmodus. Paper-Orders erst mit: register-daytrader-task.ps1 -Modus paper
# Wieder entfernen: Unregister-ScheduledTask -TaskName 'finance-AI Daytrader'

param(
    [ValidateSet('schatten', 'paper')]
    [string]$Modus = 'schatten'
)

$repo = Split-Path -Parent $PSScriptRoot
$script = Join-Path $repo 'scripts\daytrader-day.ps1'
$action = New-ScheduledTaskAction -Execute 'powershell.exe' -WorkingDirectory $repo `
    -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$script`" -Modus $Modus"
$trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday, Tuesday, Wednesday, Thursday, Friday -At '14:00'
# Zweiter Auslöser bei der Anmeldung: Nach einem Neustart am Nachmittag läuft der Tag weiter
# (oder bewerten und status laufen nach). Ist der Tag schon fertig, beendet sich das Skript sofort.
$logon = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
# 18 h: Ein nachgeholter Start kurz nach Mitternacht ET wartet bis 09:25 und endet gegen 16:15 ET
# (gut 16 h). Ein kürzeres Limit würde ihn mitten im Handelstag abbrechen.
$settings = New-ScheduledTaskSettingsSet -WakeToRun -StartWhenAvailable -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Hours 18) -MultipleInstances IgnoreNew
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive
Register-ScheduledTask -TaskName 'finance-AI Daytrader' -Action $action -Trigger @($trigger, $logon) `
    -Settings $settings -Principal $principal -Description 'Daytrader: lauf, bewerten, status (docs/plans/2026-12-27-daytrader-umsetzung.md)' -Force
