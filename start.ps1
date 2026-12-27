param([switch]$NoBrowser)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$specs = @(
  @{Name='Commerce'; Port=8080; Health='http://127.0.0.1:8080/api/health'; Directory='backend'; File='.venv/Scripts/python.exe'; Args=@('-m','uvicorn','main:app','--host','127.0.0.1','--port','8080','--no-access-log')},
  @{Name='MCP'; Port=8001; Health='http://127.0.0.1:8001/health'; Directory='mcp_server'; File='.venv/Scripts/python.exe'; Args=@('-m','uvicorn','server:app','--host','127.0.0.1','--port','8001','--no-access-log')},
  @{Name='Genie'; Port=8090; Health='http://127.0.0.1:8090/api/chat/health'; Directory='agent'; File='.venv/Scripts/python.exe'; Args=@('-m','uvicorn','app:app','--host','127.0.0.1','--port','8090','--workers','1','--no-access-log')},
  @{Name='Frontend'; Port=4200; Health='http://127.0.0.1:4200'; Directory='frontend'; File='node_modules/.bin/ng.cmd'; Args=@('serve','--host','127.0.0.1')}
)
$owned = [System.Collections.Generic.List[System.Diagnostics.Process]]::new()
try {
  foreach ($spec in $specs) {
    $listener = Get-NetTCPConnection -State Listen -LocalPort $spec.Port -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($listener) {
      try { Invoke-WebRequest -Uri $spec.Health -UseBasicParsing -TimeoutSec 2 | Out-Null; Write-Host "$($spec.Name) already running"; continue }
      catch { throw "Port $($spec.Port) is occupied by another service. Stop it or choose another port." }
    }
    $dir = (Resolve-Path (Join-Path $root $spec.Directory)).Path
    $exe = (Resolve-Path (Join-Path $dir $spec.File)).Path
    if ($spec.File.EndsWith('.cmd')) {
      $args = @('/d','/s','/c',('""{0}" {1}"' -f $exe,($spec.Args -join ' ')))
      $process = Start-Process -FilePath "$env:WINDIR\System32\cmd.exe" -ArgumentList $args -WorkingDirectory $dir -PassThru -WindowStyle Hidden
    } else {
      $process = Start-Process -FilePath $exe -ArgumentList ($spec.Args -join ' ') -WorkingDirectory $dir -PassThru -WindowStyle Hidden
    }
    $owned.Add($process)
  }
  foreach ($spec in $specs) {
    $ready = $false
    for ($attempt=0; $attempt -lt 50; $attempt++) {
      try { Invoke-WebRequest -Uri $spec.Health -UseBasicParsing -TimeoutSec 2 | Out-Null; $ready=$true; break }
      catch { Start-Sleep -Milliseconds 400 }
    }
    if (-not $ready) { throw "$($spec.Name) did not become healthy at $($spec.Health)" }
    Write-Host "$($spec.Name) ready"
  }
  Write-Host ''
  Write-Host 'Twiggy Genie is running at http://127.0.0.1:4200'
  Write-Host 'Press Ctrl+C here to stop services started by this launcher.'
  if (-not $NoBrowser) { Start-Process 'http://127.0.0.1:4200' }
  while ($true) { Start-Sleep -Seconds 2 }
} finally {
  foreach ($process in $owned) {
    try {
      if (-not $process.HasExited) {
        Get-CimInstance Win32_Process -Filter "ParentProcessId=$($process.Id)" -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
        Stop-Process -Id $process.Id -Force -ErrorAction SilentlyContinue
      }
    } catch { }
  }
}
