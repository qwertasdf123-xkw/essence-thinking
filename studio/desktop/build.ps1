param([Parameter(Mandatory)][string]$OutputDirectory)
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Drawing
$iconPath = Join-Path $PSScriptRoot "canvas.ico"
# Multi-resolution Windows icon. Each layer is a PNG with true alpha.
$images = foreach ($size in @(16,24,32,48,64,128,256)) {
    $b = [Drawing.Bitmap]::new($size, $size)
    $g = [Drawing.Graphics]::FromImage($b)
    $g.SmoothingMode = [Drawing.Drawing2D.SmoothingMode]::AntiAlias
    $g.ScaleTransform($size/64, $size/64)
    $bg = [Drawing.SolidBrush]::new([Drawing.ColorTranslator]::FromHtml("#11534B"))
    $accent = [Drawing.SolidBrush]::new([Drawing.ColorTranslator]::FromHtml("#FFD98A"))
    $line = [Drawing.Pen]::new([Drawing.Color]::White, 4)
    $path = [Drawing.Drawing2D.GraphicsPath]::new()
    $path.AddArc(2,2,27,27,180,90)
    $path.AddArc(35,2,27,27,270,90)
    $path.AddArc(35,35,27,27,0,90)
    $path.AddArc(2,35,27,27,90,90)
    $path.CloseFigure()
    $g.FillPath($bg,$path)
    $g.DrawLine($line,18,32,34,16)
    $g.DrawLine($line,18,32,34,48)
    $g.DrawLine($line,34,48,49,32)
    $g.FillEllipse([Drawing.Brushes]::White,11,25,14,14)
    $g.FillEllipse([Drawing.Brushes]::White,28,42,12,12)
    $g.FillEllipse([Drawing.Brushes]::White,44,27,10,10)
    $g.FillEllipse($accent,26,8,16,16)
    $m = [IO.MemoryStream]::new()
    $b.Save($m,[Drawing.Imaging.ImageFormat]::Png)
    [pscustomobject]@{size=$size;data=$m.ToArray()}
    foreach ($item in @($path,$m,$g,$b,$line,$bg,$accent)) { $item.Dispose() }
}
$w = [IO.BinaryWriter]::new([IO.File]::Create($iconPath))
try {
    $w.Write([uint16]0)
    $w.Write([uint16]1)
    $w.Write([uint16]$images.Count)
    $offset = 6+16*$images.Count
    foreach ($img in $images) {
        $w.Write([byte]($img.size%256))
        $w.Write([byte]($img.size%256))
        $w.Write([uint16]0)
        $w.Write([uint16]1)
        $w.Write([uint16]32)
        $w.Write([int]$img.data.Length)
        $w.Write([int]$offset)
        $offset += $img.data.Length
    }
    foreach ($img in $images) { $w.Write([byte[]]$img.data) }
} finally { $w.Dispose() }
dotnet publish "$PSScriptRoot/EssenceCanvas.csproj" -c Release -r win-x64 --self-contained false -o $OutputDirectory
if ($LASTEXITCODE) {throw "Publish failed"}
