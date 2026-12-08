# One-shot setup + launch for the Massive 1-second bars downloader (D:\massive-seconds). Safe to re-run (resumable).
# Expects the package folder $Pkg to contain: massive_seconds_downloader.py, massive_trading_days.txt, .env (MASSIVE_API_KEY=...)
$ErrorActionPreference = 'Continue'
$Root = 'D:\massive-seconds'
$Pkg  = Join-Path $env:TEMP 'massive-sec-pkg'
New-Item -ItemType Directory -Force -Path $Root, "$Root\logs", "$Root\scripts" | Out-Null
function Say($m) { $l = "$(Get-Date -Format o) SETUP $m"; Write-Output $l; Add-Content -Path "$Root\logs\setup.log" -Value $l }

$d = Get-PSDrive D -ErrorAction SilentlyContinue
$freeGB = if ($d) { [math]::Round($d.Free/1e9,1) } else { -1 }
Say "D: free = $freeGB GB"
if ($freeGB -lt 30) { Say "ABORT: D: has less than 30 GB free."; exit 2 }

$py = $null
foreach ($c in @(@('py','-3'), @('python',''), @('python3',''))) {
  try {
    $v = & $c[0] @($c[1..1] | Where-Object { $_ }) -c "import sys;print(sys.version.split()[0])" 2>$null
    if ($LASTEXITCODE -eq 0 -and $v -match '^3\.') { $py = $c[0]; $pyArg = @($c[1..1] | Where-Object { $_ }); Say "python: $py version $v"; break }
  } catch {}
}
if (-not $py) { Say "ABORT: no Python 3 found."; exit 3 }
$venv = "$Root\.venv"; $vpy = "$venv\Scripts\python.exe"
if (-not (Test-Path $vpy)) { Say "creating venv $venv"; & $py @pyArg -m venv $venv 2>&1 | ForEach-Object { Say "  $_" } }

Copy-Item -Force "$Pkg\massive_seconds_downloader.py" "$Root\scripts\massive_seconds_downloader.py"
Copy-Item -Force "$Pkg\massive_trading_days.txt" "$Root\scripts\massive_trading_days.txt"
if (-not (Test-Path "$Root\.env")) {
  if (Test-Path "$Pkg\.env") { Copy-Item "$Pkg\.env" "$Root\.env" }
  elseif (Test-Path "D:\massive-flatfiles\.env") { Copy-Item "D:\massive-flatfiles\.env" "$Root\.env"; Say "copied .env from D:\massive-flatfiles (S3 secret doubles as REST key)" }
}
foreach ($f in @("$Root\.env", "$Pkg\.env")) {
  if (Test-Path $f) {
    icacls $f /inheritance:r /grant:r "${env:USERNAME}:F" "SYSTEM:F" 2>&1 | Out-Null
    Say "restricted ACL on $f"
  }
}

@'
$Root = 'D:\massive-seconds'
$py = Join-Path $Root '.venv\Scripts\python.exe'
if (-not (Test-Path $py)) { $py = 'python' }
for ($i = 1; $i -le 50; $i++) {
  & $py (Join-Path $Root 'scripts\massive_seconds_downloader.py') --root $Root --days-file (Join-Path $Root 'scripts\massive_trading_days.txt') --start-date 2021-12-09 --end-date 2026-12-07 --threads 6 --rps 8 *>> (Join-Path $Root 'logs\runner_console.log')
  $code = $LASTEXITCODE
  Add-Content (Join-Path $Root 'logs\setup.log') "$(Get-Date -Format o) RUNNER pass $i exit=$code"
  if (Test-Path (Join-Path $Root 'COMPLETE.txt')) { break }
  if ($code -eq 2 -or $code -eq 3) { break }
  Start-Sleep -Seconds 120
}
'@ | Set-Content -Encoding UTF8 "$Root\scripts\run_seconds_downloader.ps1"

$act = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$Root\scripts\run_seconds_downloader.ps1`""
$t1 = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
$t2 = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(5) -RepetitionInterval (New-TimeSpan -Hours 1)
$set = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew
try {
  Register-ScheduledTask -TaskName 'MassiveSecondsDownloader' -Action $act -Trigger @($t1,$t2) -Settings $set -Force | Out-Null
  Say "scheduled task MassiveSecondsDownloader registered"
} catch { Say "scheduled task NOT registered: $($_.Exception.Message)" }

$p = Start-Process powershell.exe -ArgumentList "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$Root\scripts\run_seconds_downloader.ps1`"" -WindowStyle Hidden -PassThru
Say "launched runner pid $($p.Id)"
