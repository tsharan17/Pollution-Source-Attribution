@echo off
setlocal
rem Serve the existing viewer from this batch file's project folder.
rem PowerShell chooses an available local port and verifies the viewer before opening it.
rem Close the minimized server window to stop the persistent server.
set "POLSO_ROOT=%~dp0"
if not exist "%POLSO_ROOT%environment_simulation\results\area_viewer.html" (
  echo ERROR: Generated website not found:
  echo "%POLSO_ROOT%environment_simulation\results\area_viewer.html"
  echo Check that this launcher is in the project root and the viewer has been generated.
  pause
  exit /b 1
)
where python >nul 2>&1
if errorlevel 1 (
  echo ERROR: Python was not found on PATH. Install Python or add it to PATH, then retry.
  pause
  exit /b 1
)
echo Starting the local website server...
powershell.exe -NoProfile -Command "$ErrorActionPreference='Stop'; $ProgressPreference='SilentlyContinue'; try { $root=$env:POLSO_ROOT.TrimEnd([char]92); $url=''; $viewer=Join-Path $root 'environment_simulation\results\area_viewer.html'; if(-not (Test-Path -LiteralPath $viewer -PathType Leaf)){throw ('Generated viewer not found: '+$viewer)}; $probe=[System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback,0); $probe.Start(); $port=$probe.LocalEndpoint.Port; $probe.Stop(); $url='http://127.0.0.1:{0}/environment_simulation/results/area_viewer.html' -f $port; $server=Start-Process -FilePath 'python' -ArgumentList ('-m http.server {0} --bind 127.0.0.1' -f $port) -WorkingDirectory $root -WindowStyle Minimized -PassThru; for($i=0;$i -lt 30;$i++){if($server.HasExited){throw 'Python HTTP server exited before becoming ready'}; $ready=$false; try{$response=Invoke-WebRequest -UseBasicParsing -Uri $url -TimeoutSec 1; $ready=($response.StatusCode -eq 200)}catch{}; if($ready){try{Start-Process -FilePath $url -ErrorAction Stop; Write-Host ('Website server started (PID '+$server.Id+').'); Write-Host ('Opened '+$url); exit 0}catch{throw ('Server returned HTTP 200 at '+$url+' but could not open the browser: '+$_.Exception.Message)}}; Start-Sleep -Milliseconds 500}; if(-not $server.HasExited){Stop-Process -Id $server.Id -Force}; throw ('Server did not return HTTP 200 for '+$url) } catch { Write-Host ('ERROR: '+$_.Exception.Message) -ForegroundColor Red; exit 1 }"
if errorlevel 1 (
  echo ERROR: Could not start and verify the PolSo local viewer server.
  echo Confirm Python is installed and local loopback connections are permitted.
  pause
  exit /b 1
)
endlocal
