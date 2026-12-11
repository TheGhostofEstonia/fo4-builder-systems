param([switch]$Execute)
$ErrorActionPreference='Stop'
$auditRoot=$PSScriptRoot
$allowedRoots=@(
 'C:\Users\taavi\.codex\visualizations','C:\Users\taavi\Documents\Codex',
 'C:\Users\taavi\.codex\cache\remote_plugin_catalog','C:\Users\taavi\.codex\cache\codex_app_directory',
 'C:\Users\taavi\AppData\Local\Claude-Data\claude_pzs8sxrjxfjjc',
 'C:\Users\taavi\AppData\Local\Claude\logs','C:\Users\taavi\.claude\telemetry',
 'C:\Users\taavi\AppData\Local\Temp\claude',
 'D:\SteamLibrary\steamapps\common\Fallout 4\Tools','D:\PSHAnalysisTools\Downloads')
$protected=Get-Content -LiteralPath (Join-Path $auditRoot 'protected-before.json') -Raw | ConvertFrom-Json
function Assert-Path([string]$path){
 $full=[IO.Path]::GetFullPath($path)
 if(-not($allowedRoots|Where-Object {$full.Equals($_,[StringComparison]::OrdinalIgnoreCase) -or $full.StartsWith($_+'\',[StringComparison]::OrdinalIgnoreCase)})){throw "Unapproved path: $full"}
 if($protected.Path -contains $full){throw "Protected path: $full"}
 $node=$full
 while($node){
  if([IO.File]::GetAttributes($node) -band [IO.FileAttributes]::ReparsePoint){throw "Reparse path refused: $full"}
  $node=[IO.Path]::GetDirectoryName($node)
 }
 return $full
}
if(-not $Execute){
 $plan=[Collections.Generic.List[object]]::new()
 $seen=[Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
 function Add-Entry([string]$path,[string]$reason){
  if(-not(Test-Path -LiteralPath $path)){return}
  $full=Assert-Path $path
  $item=Get-Item -LiteralPath $full -Force
  if($item.PSIsContainer){
   foreach($file in Get-ChildItem -LiteralPath $full -File -Force -Recurse){Add-Entry $file.FullName $reason}
  }elseif($seen.Add($full)){
   $plan.Add([pscustomobject]@{Path=$full;Length=$item.Length;Ticks=$item.LastWriteTimeUtc.Ticks;Reason=$reason})
  }
 }
 foreach($name in @('ai-caches-audit.json','d-wide-audit.json')){
  $audit=Get-Content -LiteralPath (Join-Path $auditRoot $name) -Raw | ConvertFrom-Json
  foreach($row in $audit.Candidates){Add-Entry $row.Path $row.Reason}
 }
 $audit=Get-Content -LiteralPath (Join-Path $auditRoot 'codex-wide-audit.json') -Raw | ConvertFrom-Json
 foreach($row in $audit.delete_candidates){
  # Keep control/interrupt state and small server metadata in the active Codex app.
  if($row.reason -like 'Old remote*' -and $row.path -notlike 'C:\Users\taavi\.codex\cache\remote_plugin_catalog\*' -and $row.path -notlike 'C:\Users\taavi\.codex\cache\codex_app_directory\*'){continue}
  Add-Entry $row.path $row.reason
 }
 $plan | ConvertTo-Json -Depth 3 | Set-Content -LiteralPath (Join-Path $auditRoot 'phase2-plan.json') -Encoding utf8
 $plan | Group-Object {$_.Path.Substring(0,2)} | ForEach-Object {[pscustomobject]@{Drive=$_.Name;Files=$_.Count;GB=[math]::Round(($_.Group|Measure-Object Length -Sum).Sum/1e9,3)}} | Format-Table
 exit
}
if(Get-Process -Name claude,blender,cl,msbuild,CreationKit,Fallout4,python -ErrorAction SilentlyContinue){throw 'A relevant application or build is active; no cleanup performed'}
$plan=Get-Content -LiteralPath (Join-Path $auditRoot 'phase2-plan.json') -Raw | ConvertFrom-Json
$before=@(Get-PSDrive C,D|Select-Object Name,Free)
$deleted=[Collections.Generic.List[object]]::new();$skipped=[Collections.Generic.List[object]]::new()
foreach($row in $plan){
 if(-not(Test-Path -LiteralPath $row.Path)){continue}
 $full=Assert-Path $row.Path
 $item=Get-Item -LiteralPath $full -Force
 if($item.PSIsContainer -or $item.Length -ne $row.Length -or $item.LastWriteTimeUtc.Ticks -ne $row.Ticks){$skipped.Add(@{Path=$full;Reason='Changed since audit'});continue}
 try{Remove-Item -LiteralPath $full -Force -ErrorAction Stop;$deleted.Add($row)}
 catch{$skipped.Add(@{Path=$full;Reason=$_.Exception.Message})}
}
foreach($entry in $protected){if((Get-FileHash -LiteralPath $entry.Path).Hash -ne $entry.SHA256){throw ('Protected file changed: '+$entry.Path)}}
@{Deleted=$deleted;Skipped=$skipped;Before=$before;After=@(Get-PSDrive C,D|Select-Object Name,Free);ProtectedHashesVerified=$true} |
 ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $auditRoot 'phase2-result.json') -Encoding utf8
Write-Output ('Deleted '+$deleted.Count+' files; skipped '+$skipped.Count+'; protected files hash-verified.')
Get-PSDrive C,D|Select-Object Name,Free|Format-Table
