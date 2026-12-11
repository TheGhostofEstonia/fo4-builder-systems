Add-Type -AssemblyName System.Drawing
$assetRoot = $PSScriptRoot
$manifest = Get-Content -LiteralPath (Join-Path $assetRoot 'manifest.json') -Raw | ConvertFrom-Json
$sheet = New-Object System.Drawing.Bitmap 1500,1410
$g = [System.Drawing.Graphics]::FromImage($sheet)
$g.Clear([System.Drawing.Color]::FromArgb(23,26,30))
$g.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
$g.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
$font = New-Object System.Drawing.Font 'Segoe UI',12
$small = New-Object System.Drawing.Font 'Segoe UI',9
$heading = New-Object System.Drawing.Font 'Segoe UI',22,([System.Drawing.FontStyle]::Bold)
$white = [System.Drawing.Brushes]::White
$gray = New-Object System.Drawing.SolidBrush ([System.Drawing.Color]::FromArgb(175,188,198))
$g.DrawString('19 MATERIAL GEOMETRY STENCILS', $heading, $white, 24, 16)
$g.DrawString('Original scalar brush masks | 1024 x 1024 | Black protects, white paints | No baked lighting', $font, $gray, 26, 58)
$index = 0
foreach ($item in $manifest.stencils) {
    $col = $index % 5
    $row = [math]::Floor($index / 5)
    $x = 24 + $col * 294
    $y = 100 + $row * 314
    $path = Join-Path (Join-Path $assetRoot 'stencils') $item.file
    $img = [System.Drawing.Image]::FromFile($path)
    $g.DrawImage($img, [System.Drawing.Rectangle]::new($x, $y, 270, 270))
    $img.Dispose()
    $g.DrawString(($item.id + ' ' + $item.name), $font, $white, $x, ($y + 273))
    $g.DrawString($item.footprint_m + ' footprint', $small, $gray, $x, ($y + 296))
    $index++
}
$g.DrawString('Directional masks: align grain, joints, fibres and cracks to the object.', $font, $gray, 26, 1380)
$sheet.Save((Join-Path $assetRoot 'contact-sheet.png'),[System.Drawing.Imaging.ImageFormat]::Png)
$g.Dispose()
$font.Dispose()
$small.Dispose()
$heading.Dispose()
$gray.Dispose()
$sheet.Dispose()
