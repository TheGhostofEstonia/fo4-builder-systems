param([ValidateRange(1,600)][int]$Seconds=90)
$ErrorActionPreference='Stop'
$game=(Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..\..')).Path
$editor=Join-Path $game 'CreationKit.exe'
$matches=@(Get-CimInstance Win32_Process -Filter "Name = 'CreationKit.exe'" | Where-Object {$_.ExecutablePath -eq $editor})
if($matches.Count -ne 1){throw 'Open exactly one Creation Kit from this game folder, then run this diagnostic again.'}
if((Get-FileHash -LiteralPath $editor).Hash -ne '222FD0AAD949E76721D85C922AE508ADA6816BA2F3E1FC11647C7239C24C2E13'){throw 'Unsupported Creation Kit executable.'}
$output=Join-Path $PSScriptRoot ('diagnostics\manual-'+(Get-Date -Format 'yyyyMMdd-HHmmss'))
$native=Join-Path $PSScriptRoot 'native\build'
& (Join-Path $native 'snapshot_clients.exe') $matches[0].ProcessId $editor (Join-Path $native 'uia_clients.dll') ($output+'-clients.txt')
if($LASTEXITCODE -ne 0){Write-Warning 'Client snapshot unavailable; responsiveness capture will still run.'}
# A detached no-op sampler continues while Codex is closed. No input, saves or
# accessibility-tree requests are made; stacks briefly suspend the UI thread.
$arguments=@([string]$matches[0].ProcessId,[string]$Seconds,('"'+$output+'"'),'--pings-only')
$sampler=Start-Process -FilePath (Join-Path $native 'perf_probe.exe') -ArgumentList $arguments -WorkingDirectory $game -WindowStyle Hidden -PassThru
[pscustomobject]@{SamplerPID=$sampler.Id;EditorPID=$matches[0].ProcessId;Seconds=$Seconds;OutputPrefix=$output}
