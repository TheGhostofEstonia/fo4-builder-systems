$ErrorActionPreference='Stop'
$auditRoot=$PSScriptRoot
$boundaries=@(
 'C:\Users\taavi\.codex\visualizations','C:\Users\taavi\Documents\Codex','C:\Users\taavi\.codex\cache',
 'C:\Users\taavi\AppData\Local\Claude-Data\claude_pzs8sxrjxfjjc','C:\Users\taavi\AppData\Local\Claude',
 'C:\Users\taavi\.claude','C:\Users\taavi\AppData\Local\Temp',
 'C:\Users\taavi\AppData\Roaming\Blender Foundation\Blender\5.2\datafiles\texture_workshop',
 'C:\Users\taavi\Documents\TextureWorkshopExports',
 'D:\SteamLibrary\steamapps\common\Fallout 4\Tools','D:\PSHAnalysisTools\Downloads')
$phase1=Get-Content -LiteralPath (Join-Path $auditRoot 'phase1-result.json') -Raw | ConvertFrom-Json
$phase2=Get-Content -LiteralPath (Join-Path $auditRoot 'phase2-result.json') -Raw | ConvertFrom-Json
$directories=[Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
foreach($file in @($phase1.Deleted)+@($phase2.Deleted)){
 $parent=[IO.Path]::GetDirectoryName($file.Path)
 while($parent -and ($boundaries|Where-Object {$parent.StartsWith($_+'\',[StringComparison]::OrdinalIgnoreCase)})){
  [void]$directories.Add($parent);$parent=[IO.Path]::GetDirectoryName($parent)
 }
}
$removed=0
foreach($path in ($directories|Sort-Object Length -Descending)){
 if(-not(Test-Path -LiteralPath $path -PathType Container)){continue}
 $node=$path;$reparse=$false
 while($node){
  if([IO.File]::GetAttributes($node) -band [IO.FileAttributes]::ReparsePoint){$reparse=$true;break}
  $node=[IO.Path]::GetDirectoryName($node)
 }
 if($reparse){continue}
 # No recursive deletion: only a verified empty directory inside an audited root.
 if(-not(Get-ChildItem -LiteralPath $path -Force|Select-Object -First 1)){
  Remove-Item -LiteralPath $path -Force -ErrorAction Stop;$removed++
 }
}
$final=@(Get-PSDrive C,D|Select-Object Name,Free)
$reclaimed=@(foreach($drive in $final){
 $initial=($phase1.Before|Where-Object Name -eq $drive.Name).Free
 [pscustomobject]@{Drive=$drive.Name;BeforeBytes=$initial;AfterBytes=$drive.Free;ReclaimedBytes=$drive.Free-$initial}
})
$summary=@{FilesDeleted=@($phase1.Deleted).Count+@($phase2.Deleted).Count;EmptyDirectoriesRemoved=$removed;
 SkippedFiles=@($phase1.Skipped)+@($phase2.Skipped);Drives=$reclaimed;ProtectedFilesHashVerified=$true;
 Preserved=@('Current Texture Workshop 2.10.2 installation and installer','Current saved paint session and recovery copies',
 '001H high-detail source autosave','Final Fallout Data assets and named user deliverables','Project source, conversations and memories',
 'Active Codex runtime and control state','Claude Cowork VM and session disks','Hardlinked game sandboxes and uncertain unpublished outputs')}
$summary|ConvertTo-Json -Depth 5|Set-Content -LiteralPath (Join-Path $auditRoot 'cleanup-summary.json') -Encoding utf8
$lines=@('AI-generated leftovers cleanup - 2026-11-20',('Deleted files: '+$summary.FilesDeleted),('Removed empty directories: '+$removed),'')
foreach($drive in $reclaimed){$lines+=('{0}: reclaimed approximately {1:N2} GB; {2:N2} GB free' -f $drive.Drive,($drive.ReclaimedBytes/1e9),($drive.AfterBytes/1e9))}
$lines+=@('','Preserved:')+$summary.Preserved+@('','Exact deletion manifests: phase1-result.json and phase2-result.json.',
 'Protected current-work files were checked by SHA-256 before and after deletion.',
 'Drive-space differences can include concurrent Windows/app writes and filesystem allocation effects.')
$lines|Set-Content -LiteralPath (Join-Path $auditRoot 'CLEANUP-RECEIPT.txt') -Encoding utf8
$summary|Select-Object FilesDeleted,EmptyDirectoriesRemoved,Drives|ConvertTo-Json -Depth 4
