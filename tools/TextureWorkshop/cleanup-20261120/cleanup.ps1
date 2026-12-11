param([switch]$Execute)
$ErrorActionPreference='Stop'
$auditRoot=$PSScriptRoot
$taskRoot='C:\Users\taavi\.codex\visualizations\2026\11\18\01a1f070-051a-7ac3-911f-6f7ade05ca87'
$workshopRoot='D:\SteamLibrary\steamapps\common\Fallout 4\Tools\TextureWorkshop'
$allowedRoots=@($taskRoot,(Join-Path $workshopRoot 'history'),(Join-Path $workshopRoot 'bake-memory'),
 'C:\Users\taavi\AppData\Roaming\Blender Foundation\Blender\5.2\datafiles\texture_workshop',
 'C:\Users\taavi\AppData\Local\Temp','C:\Users\taavi\Documents\TextureWorkshopExports\.tw-export-0rls_eva')
$protectedPaths=@(
 (Join-Path $taskRoot 'bake-freeze\Recovered Paint Session.blend'),
 (Join-Path $taskRoot 'bake-freeze\Recovered Paint Session.blend1'),
 'C:\Users\taavi\AppData\Local\Temp\quit.blend',
 'C:\Users\taavi\AppData\Local\Temp\Recovered Paint Session_5132_autosave.blend',
 'C:\Users\taavi\AppData\Local\Temp\82244_autosave.blend',
 (Join-Path $workshopRoot 'bake-memory\texture_workshop-2.10.2.zip'),
 (Join-Path $workshopRoot 'bake-memory\retry\source.blend'))

function Assert-SafePath([string]$path){
 $full=[IO.Path]::GetFullPath($path)
 if(-not ($allowedRoots | Where-Object {$full.Equals($_,[StringComparison]::OrdinalIgnoreCase) -or $full.StartsWith($_.TrimEnd('\')+'\',[StringComparison]::OrdinalIgnoreCase)})){throw "Outside cleanup roots: $full"}
 if($protectedPaths -contains $full){throw "Protected file: $full"}
 $ancestor=Get-Item -LiteralPath $full -Force
 while($null -ne $ancestor){
  if($ancestor.Attributes -band [IO.FileAttributes]::ReparsePoint){throw "Refusing reparse path: $full"}
  $ancestor=if($ancestor.PSIsContainer){$ancestor.Parent}else{$ancestor.Directory}
 }
 return $full
}

if(-not $Execute){
 $entries=[Collections.Generic.List[object]]::new()
 $seen=[Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
 function Add-File([string]$path,[string]$reason){
  if(-not(Test-Path -LiteralPath $path -PathType Leaf)){return}
  $full=Assert-SafePath $path
  if(-not $seen.Add($full)){return}
  $item=Get-Item -LiteralPath $full -Force
  $entries.Add([pscustomobject]@{Path=$full;Length=$item.Length;Ticks=$item.LastWriteTimeUtc.Ticks;Reason=$reason})
 }
 $workshop=Get-Content -LiteralPath (Join-Path $auditRoot 'workshop-audit.json') -Raw | ConvertFrom-Json
 foreach($row in $workshop.delete_candidates){Add-File $row.path $row.reason}
 $cache=Get-Content -LiteralPath (Join-Path $auditRoot 'cache-audit.json') -Raw | ConvertFrom-Json
 foreach($row in $cache.Candidates){
  if($row.Kind -eq 'file'){Add-File $row.Path $row.Reason}
  elseif(Test-Path -LiteralPath $row.Path){
   [void](Assert-SafePath $row.Path)
   foreach($item in Get-ChildItem -LiteralPath $row.Path -File -Force -Recurse){Add-File $item.FullName $row.Reason}
  }
 }
 # The current scene and completed user export have packed copies of every source image.
 $dependencies=Get-Content -LiteralPath (Join-Path $auditRoot 'retained-dependencies.json') -Raw | ConvertFrom-Json
 foreach($scene in $dependencies){
  if(@($scene.images | Where-Object {$_.source -eq 'FILE' -and -not $_.packed}).Count){throw 'Retained scene has unpacked source images'}
 }
 $ddsCache='C:\Users\taavi\AppData\Roaming\Blender Foundation\Blender\5.2\datafiles\texture_workshop\dds-cache'
 foreach($item in Get-ChildItem -LiteralPath $ddsCache -File -Recurse){Add-File $item.FullName 'Regenerable DDS decoder cache; retained scenes have packed image data'}
 $original='C:\Users\taavi\AppData\Roaming\Blender Foundation\Blender\5.2\datafiles\texture_workshop\bake-jobs\20261120-151508-evfvw0lk\source.blend'
 $retained=Join-Path $workshopRoot 'bake-memory\retry\source.blend'
 if((Get-FileHash -LiteralPath $original).Hash -ne (Get-FileHash -LiteralPath $retained).Hash){throw 'Failed snapshot copies differ'}
 Add-File $original 'Duplicate failed snapshot; byte-identical recovery retained on D:'
 $entries | ConvertTo-Json -Depth 3 | Set-Content -LiteralPath (Join-Path $auditRoot 'phase1-plan.json') -Encoding utf8
 $baseline=@(foreach($path in $protectedPaths){if(Test-Path -LiteralPath $path){[pscustomobject]@{Path=$path;SHA256=(Get-FileHash -LiteralPath $path).Hash}}})
 $baseline | ConvertTo-Json -Depth 3 | Set-Content -LiteralPath (Join-Path $auditRoot 'protected-before.json') -Encoding utf8
 $entries | Group-Object {$_.Path.Substring(0,2)} | ForEach-Object {[pscustomobject]@{Drive=$_.Name;Files=$_.Count;LogicalGB=[math]::Round(($_.Group|Measure-Object Length -Sum).Sum/1e9,3)}} | Format-Table
 exit
}

if(Get-Process blender -ErrorAction SilentlyContinue){throw 'Blender is running; no cleanup performed'}
$plan=Get-Content -LiteralPath (Join-Path $auditRoot 'phase1-plan.json') -Raw | ConvertFrom-Json
$before=@(Get-PSDrive C,D | Select-Object Name,Free)
$deleted=[Collections.Generic.List[object]]::new();$skipped=[Collections.Generic.List[object]]::new()
foreach($entry in $plan){
 if(-not(Test-Path -LiteralPath $entry.Path)){continue}
 $full=Assert-SafePath $entry.Path
 $item=Get-Item -LiteralPath $full -Force
 if($item.PSIsContainer -or $item.Length -ne $entry.Length -or $item.LastWriteTimeUtc.Ticks -ne $entry.Ticks){$skipped.Add(@{Path=$full;Reason='Changed since audit'});continue}
 try{Remove-Item -LiteralPath $full -Force -ErrorAction Stop;$deleted.Add($entry)}
 catch{$skipped.Add(@{Path=$full;Reason=$_.Exception.Message})}
}
$baseline=Get-Content -LiteralPath (Join-Path $auditRoot 'protected-before.json') -Raw | ConvertFrom-Json
foreach($entry in $baseline){if((Get-FileHash -LiteralPath $entry.Path).Hash -ne $entry.SHA256){throw ('Protected file changed: '+$entry.Path)}}
$result=@{Deleted=$deleted;Skipped=$skipped;Before=$before;After=@(Get-PSDrive C,D | Select-Object Name,Free);ProtectedHashesVerified=$true}
$result | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $auditRoot 'phase1-result.json') -Encoding utf8
Write-Output ('Deleted '+$deleted.Count+' files; skipped '+$skipped.Count+'; protected files hash-verified.')
Get-PSDrive C,D | Select-Object Name,Free | Format-Table
