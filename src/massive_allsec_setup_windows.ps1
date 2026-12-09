# One-shot setup + launch for the all-US-stocks 1-second downloader (bundled ticker-year files). Safe to re-run (resumable).
# Package folder $Pkg must contain: massive_allsec_downloader.py, allsec_tasks.csv.gz
$ErrorActionPreference = 'Continue'
$Root = 'D:\massive-seconds-all'
$Pkg  = Join-Path $env:USERPROFILE 'massive-allsec-pkg'
New-Item -ItemType Directory -Force -Path $Root, "$Root\logs", "$Root\scripts", "D:\massive-seconds-staging" | Out-Null
function Say($m) { $l = "$(Get-Date -Format o) SETUP $m"; Write-Output $l; Add-Content -Path "$Root\logs\setup.log" -Value $l }
$d = Get-PSDrive D; Say "D: free = $([math]::Round($d.Free/1e9,1)) GB"
if ($d.Free/1e9 -lt 300) { Say "ABORT: D: has less than 300 GB free."; exit 2 }
$vpy = 'D:\massive-seconds\.venv\Scripts\python.exe'
if (-not (Test-Path $vpy)) { $vpy = (Get-Command python).Source }
Say "python: $vpy"
Copy-Item -Force "$Pkg\massive_allsec_downloader.py" "$Root\scripts\"
Copy-Item -Force "$Pkg\allsec_tasks.csv.gz" "$Root\scripts\"
if (-not (Test-Path "$Root\.env")) {
  $line = Get-Content 'D:\massive-seconds\.env' | Where-Object { $_ -match '^\s*MASSIVE_API_KEY\s*=' } | Select-Object -First 1
  if (-not $line) { $line = Get-Content 'D:\massive-seconds\.env' | Where-Object { $_ -match '^\s*MASSIVE_S3_SECRET_ACCESS_KEY\s*=' } | Select-Object -First 1; if ($line) { $line = 'MASSIVE_API_KEY=' + $line.Split('=',2)[1] } }
  if ($line) { Set-Content -Path "$Root\.env" -Value $line -Encoding UTF8; Say "wrote .env from D:\massive-seconds\.env" } else { Say "ABORT: no key found"; exit 3 }
}
icacls "$Root\.env" /inheritance:r /grant:r "${env:USERNAME}:F" "SYSTEM:F" 2>&1 | Out-Null
Say "restricted ACL on $Root\.env"
@"
`$Root = '$Root'
for (`$i = 1; `$i -le 200; `$i++) {
  & '$vpy' (Join-Path `$Root 'scripts\massive_allsec_downloader.py') --root `$Root --tasks (Join-Path `$Root 'scripts\allsec_tasks.csv.gz') --skip-root 'D:\massive-seconds' --staging 'D:\massive-seconds-staging' --threads 32 --rps 60 *>> (Join-Path `$Root 'logs\runner_console.log')
  `$code = `$LASTEXITCODE
  Add-Content (Join-Path `$Root 'logs\setup.log') "`$(Get-Date -Format o) RUNNER pass `$i exit=`$code"
  if (Test-Path (Join-Path `$Root 'COMPLETE.txt')) { break }
  if (`$code -eq 2 -or `$code -eq 3) { break }
  Start-Sleep -Seconds 120
}
"@ | Set-Content -Encoding UTF8 "$Root\scripts\run_allsec_downloader.ps1"
$act = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$Root\scripts\run_allsec_downloader.ps1`""
$t1 = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
$t2 = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(5) -RepetitionInterval (New-TimeSpan -Hours 1)
$set = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew
try { Register-ScheduledTask -TaskName 'MassiveAllSecondsDownloader' -Action $act -Trigger @($t1,$t2) -Settings $set -Force | Out-Null; Say "scheduled task MassiveAllSecondsDownloader registered" } catch { Say "scheduled task NOT registered: $($_.Exception.Message)" }
New-Item -ItemType Directory -Force -Path 'D:\drive-sync' | Out-Null
$pf = 'D:\drive-sync\seconds_all_path.txt'
$rest = @(); if (Test-Path $pf) { $rest = @(Get-Content $pf | Select-Object -Skip 1) }
Set-Content -Path $pf -Value (@($Root) + $rest) -Encoding ASCII
Say "wrote $Root as first line of $pf"
Start-ScheduledTask -TaskName 'MassiveAllSecondsDownloader'
Say "started task"
