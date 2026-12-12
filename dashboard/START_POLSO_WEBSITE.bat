@echo off
setlocal DisableDelayedExpansion
set "POLSO_STUDIO=%~dp0"
set "POLSO_SITE=%POLSO_STUDIO%website"
if not exist "%POLSO_SITE%\index.html" (
  echo ERROR: PolSo-19 website files were not found in:
  echo "%POLSO_SITE%"
  pause
  exit /b 1
)
where python >nul 2>&1
if errorlevel 1 (
  echo ERROR: Python was not found on PATH. Install Python or add it to PATH, then retry.
  pause
  exit /b 1
)
echo Starting PolSo-19 Website Studio...
powershell.exe -NoProfile -Command "$ErrorActionPreference='Stop'; try { $site=$env:POLSO_SITE.TrimEnd([char]92); $probe=[System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback,0); $probe.Start(); $port=$probe.LocalEndpoint.Port; $probe.Stop(); $python=(Get-Command python -ErrorAction Stop).Source; $server=Start-Process -FilePath $python -ArgumentList @('server.py','--port',[string]$port) -WorkingDirectory $site -WindowStyle Hidden -PassThru; $url='http://127.0.0.1:{0}/' -f $port; $ready=$false; for($i=0;$i -lt 40;$i++){ if($server.HasExited){throw 'Website server exited before becoming ready'}; try{$r=Invoke-WebRequest -UseBasicParsing -Uri $url -TimeoutSec 1; if($r.StatusCode -eq 200 -and $r.Content -match 'PolSo-19'){ $ready=$true; break }}catch{}; Start-Sleep -Milliseconds 350 }; if(-not $ready){Stop-Process -Id $server.Id -Force -ErrorAction SilentlyContinue; throw ('Server did not return the website at '+$url)}; Start-Process -FilePath $url -ErrorAction Stop; Write-Host ('Website ready at '+$url); Write-Host ('Server process '+$server.Id+' remains running in the background. Stop PID '+$server.Id+' to stop the website.'); exit 0 } catch { Write-Host ('ERROR: '+$_.Exception.Message) -ForegroundColor Red; exit 1 }"
if errorlevel 1 (
  echo ERROR: Could not start and verify the PolSo-19 website server.
  echo Confirm Python is installed and local loopback connections are permitted.
  pause
  exit /b 1
)
endlocal
