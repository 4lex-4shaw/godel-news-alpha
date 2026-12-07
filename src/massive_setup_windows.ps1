# One-shot setup + launch for the Massive flat-files downloader. Safe to re-run (resumable).
$ErrorActionPreference = 'Continue'
$Root = 'D:\massive-flatfiles'
$Pkg  = Join-Path $env:TEMP 'massive-dl-pkg'
New-Item -ItemType Directory -Force -Path $Root, "$Root\logs", "$Root\scripts" | Out-Null
function Say($m) { $l = "$(Get-Date -Format o) SETUP $m"; Write-Output $l; Add-Content -Path "$Root\logs\setup.log" -Value $l }

# 1. Disk space
$d = Get-PSDrive D -ErrorAction SilentlyContinue
$freeGB = if ($d) { [math]::Round($d.Free/1e9,1) } else { -1 }
Say "D: free = $freeGB GB"
Get-PSDrive -PSProvider FileSystem | ForEach-Object { Say ("drive {0}: free {1} GB / used {2} GB" -f $_.Name, [math]::Round($_.Free/1e9,1), [math]::Round($_.Used/1e9,1)) }
if ($freeGB -lt 35) { Say "ABORT: D: has less than 35 GB free (need ~27 GB data + margin)."; exit 2 }

# 2. Find Python 3
$py = $null
foreach ($c in @(@('py','-3'), @('python',''), @('python3',''))) {
  try {
    $v = & $c[0] @($c[1..1] | Where-Object { $_ }) -c "import sys;print(sys.version.split()[0])" 2>$null
    if ($LASTEXITCODE -eq 0 -and $v -match '^3\.') { $py = $c[0]; $pyArg = @($c[1..1] | Where-Object { $_ }); Say "python: $py $($pyArg -join ' ') version $v"; break }
  } catch {}
}
if (-not $py) { Say "ABORT: no Python 3 found on PATH."; exit 3 }

# 3. Dedicated venv (recreated if missing; venvs under D: persist across box restarts only if on Windows D:)
$venv = "$Root\.venv"
$vpy = "$venv\Scripts\python.exe"
if (-not (Test-Path $vpy)) { Say "creating venv $venv"; & $py @pyArg -m venv $venv 2>&1 | ForEach-Object { Say "  $_" } }
& $vpy -m pip install --disable-pip-version-check -q boto3 2>&1 | Select-Object -Last 3 | ForEach-Object { Say "pip: $_" }
& $vpy -c "import boto3;print('boto3',boto3.__version__)" 2>&1 | ForEach-Object { Say "  $_" }

# 4. Copy script + creds
Copy-Item -Force "$Pkg\massive_downloader.py" "$Root\scripts\massive_downloader.py"
if (-not (Test-Path "$Root\.env")) { Copy-Item "$Pkg\.env" "$Root\.env" }
foreach ($f in @("$Root\.env", "$Pkg\.env")) {
  if (Test-Path $f) {
    icacls $f /inheritance:r /grant:r "${env:USERNAME}:F" "SYSTEM:F" 2>&1 | Out-Null
    Say "restricted ACL on $f -> $((icacls $f) -join ' | ')"
  }
}

# 5. Runner loop (retries incomplete passes; exits when COMPLETE)
@'
$Root = 'D:\massive-flatfiles'
$py = Join-Path $Root '.venv\Scripts\python.exe'
if (-not (Test-Path $py)) { $py = 'python' }
for ($i = 1; $i -le 50; $i++) {
  & $py (Join-Path $Root 'scripts\massive_downloader.py') --root $Root --threads 8 --start-date 2021-12-06 *>> (Join-Path $Root 'logs\runner_console.log')
  $code = $LASTEXITCODE
  Add-Content (Join-Path $Root 'logs\setup.log') "$(Get-Date -Format o) RUNNER pass $i exit=$code"
  if ($code -eq 0 -and (Test-Path (Join-Path $Root 'COMPLETE.txt'))) { break }
  if ($code -eq 2) { break }   # disk space
  Start-Sleep -Seconds 120
}
'@ | Set-Content -Encoding UTF8 "$Root\scripts\run_downloader.ps1"

# 6. Scheduled task: at logon + hourly (IgnoreNew = never two at once), no time limit
$act = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$Root\scripts\run_downloader.ps1`""
$t1 = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
$t2 = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(5) -RepetitionInterval (New-TimeSpan -Hours 1)
$set = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew
try {
  Register-ScheduledTask -TaskName 'MassiveFlatFilesDownloader' -Action $act -Trigger @($t1,$t2) -Settings $set -Force | Out-Null
  Say "scheduled task MassiveFlatFilesDownloader registered"
} catch { Say "scheduled task NOT registered: $($_.Exception.Message)" }

# 7. Launch detached now
$p = Start-Process powershell.exe -ArgumentList "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$Root\scripts\run_downloader.ps1`"" -WindowStyle Hidden -PassThru
Say "launched runner pid $($p.Id)"
Start-Sleep -Seconds 60
Say "--- after 60s ---"
Get-ChildItem "$Root\logs" | ForEach-Object { Say "  $($_.Name) $($_.Length) B" }
if (Test-Path "$Root\logs\progress.json") { Get-Content "$Root\logs\progress.json" }
Get-ChildItem "$Root\logs\download_*.log" | ForEach-Object { Get-Content $_.FullName -Tail 15 }
$n = (Get-ChildItem "$Root\us_stocks_sip" -Recurse -File -Filter *.csv.gz -ErrorAction SilentlyContinue | Measure-Object -Sum Length)
Say "files on disk: $($n.Count), $([math]::Round($n.Sum/1e9,3)) GB"
Get-Process python* -ErrorAction SilentlyContinue | ForEach-Object { Say "proc $($_.ProcessName) pid $($_.Id)" }
