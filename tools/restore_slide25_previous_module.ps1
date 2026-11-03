$ErrorActionPreference = 'Stop'

function Get-Rgb([int]$r, [int]$g, [int]$b) { $r + 256 * $g + 65536 * $b }

function Set-Text($shape, [string]$text, [float]$size, [int]$color, [bool]$bold = $false) {
    $shape.TextFrame2.TextRange.Text = $text
    $shape.TextFrame2.TextRange.Font.Name = 'SimSun'
    $shape.TextFrame2.TextRange.Font.NameFarEast = '宋体'
    $shape.TextFrame2.TextRange.Font.Size = $size
    $shape.TextFrame2.TextRange.Font.Fill.ForeColor.RGB = $color
    $shape.TextFrame2.TextRange.Font.Bold = if ($bold) { -1 } else { 0 }
    $shape.TextFrame2.TextRange.ParagraphFormat.Alignment = 2
    $shape.TextFrame2.VerticalAnchor = 3
    $shape.TextFrame2.MarginLeft = 2
    $shape.TextFrame2.MarginRight = 2
    $shape.TextFrame2.MarginTop = 1
    $shape.TextFrame2.MarginBottom = 1
    $shape.TextFrame2.WordWrap = -1
}

function Add-TextBox($slide, [string]$name, [float]$x, [float]$y, [float]$w, [float]$h,
    [string]$text, [float]$size, [int]$color, [bool]$bold = $false) {
    $shape = $slide.Shapes.AddTextbox(1, $x, $y, $w, $h)
    $shape.Name = $name
    $shape.Fill.Visible = 0
    $shape.Line.Visible = 0
    Set-Text $shape $text $size $color $bold
    $shape
}

function Add-Box($slide, [string]$name, [float]$x, [float]$y, [float]$w, [float]$h,
    [string]$text, [int]$fillColor, [int]$lineColor, [float]$size = 8.3, [bool]$bold = $false) {
    $shape = $slide.Shapes.AddShape(1, $x, $y, $w, $h)
    $shape.Name = $name
    $shape.Fill.ForeColor.RGB = $fillColor
    $shape.Line.ForeColor.RGB = $lineColor
    $shape.Line.Weight = 0.9
    Set-Text $shape $text $size (Get-Rgb 30 42 50) $bold
    $shape
}

function Add-Arrow($slide, [string]$name, [float]$x1, [float]$y1, [float]$x2, [float]$y2,
    [int]$color, [float]$weight = 1.25) {
    $line = $slide.Shapes.AddLine($x1, $y1, $x2, $y2)
    $line.Name = $name
    $line.Line.ForeColor.RGB = $color
    $line.Line.Weight = $weight
    $line.Line.EndArrowheadStyle = 2
    $line
}

$ppt = New-Object -ComObject PowerPoint.Application
$presentation = $ppt.ActivePresentation
if ($null -eq $presentation) { throw '没有找到当前活动的 PowerPoint 演示文稿。' }
$slide = $presentation.Slides.Item(25)

$prefix = 'HTCL_SemanticFlow_'
for ($i = $slide.Shapes.Count; $i -ge 1; $i--) {
    if ($slide.Shapes.Item($i).Name.StartsWith($prefix)) { $slide.Shapes.Item($i).Delete() }
}

$x = 562.5; $y = 156.0; $w = 337.0; $h = 178.5
$navy = Get-Rgb 13 52 68
$arrowBlue = Get-Rgb 31 111 143
$peach = Get-Rgb 248 204 181
$peachLight = Get-Rgb 255 238 228
$peachPale = Get-Rgb 255 246 240
$white = Get-Rgb 255 255 255

$outer = $slide.Shapes.AddShape(1, $x, $y, $w, $h)
$outer.Name = $prefix + 'Outer'
$outer.Fill.ForeColor.RGB = $peach
$outer.Line.ForeColor.RGB = $navy
$outer.Line.Weight = 1.5
$outer.Line.DashStyle = 4

Add-TextBox $slide ($prefix + 'Title') ($x + 7) ($y + 3) ($w - 14) 18 `
    '内容二：基于场景图与规则原型语义对齐的高危行为推理' 8.3 $navy $true | Out-Null

$left = $slide.Shapes.AddShape(1, ($x + 10), ($y + 29), 112, 126)
$left.Name = $prefix + 'ScenePanel'
$left.Fill.ForeColor.RGB = $peach
$left.Fill.Transparency = 1
$left.Line.ForeColor.RGB = $navy
$left.Line.Weight = 1.0
$left.Line.DashStyle = 4

Add-Box $slide ($prefix + 'Entity') ($x + 17) ($y + 39) 54 24 '实体检测' $peachPale $navy 8.1 $false | Out-Null
Add-Box $slide ($prefix + 'Relation') ($x + 17) ($y + 91) 54 24 '关系识别' $peachPale $navy 8.1 $false | Out-Null
Add-Box $slide ($prefix + 'SceneSeq') ($x + 80) ($y + 39) 34 76 "场景`n序列" $peachLight $navy 8.3 $true | Out-Null
Add-Arrow $slide ($prefix + 'EntityArrow') ($x + 71) ($y + 51) ($x + 80) ($y + 51) $arrowBlue | Out-Null
Add-Arrow $slide ($prefix + 'RelationArrow') ($x + 71) ($y + 103) ($x + 80) ($y + 103) $arrowBlue | Out-Null
Add-TextBox $slide ($prefix + 'SceneLabel') ($x + 22) ($y + 129) 88 20 '场景语义表征' 8.8 $navy $true | Out-Null

$right = $slide.Shapes.AddShape(1, ($x + 215), ($y + 29), 112, 126)
$right.Name = $prefix + 'RulePanel'
$right.Fill.ForeColor.RGB = $peach
$right.Fill.Transparency = 1
$right.Line.ForeColor.RGB = $navy
$right.Line.Weight = 1.0
$right.Line.DashStyle = 4

Add-Box $slide ($prefix + 'SafetySpec') ($x + 268) ($y + 39) 52 24 '安全规范' $peachPale $navy 8.1 $false | Out-Null
Add-Box $slide ($prefix + 'BehaviorRule') ($x + 268) ($y + 91) 52 24 '行为规则' $peachPale $navy 8.1 $false | Out-Null
Add-Box $slide ($prefix + 'RuleProto') ($x + 223) ($y + 39) 36 76 "规则`n原型" $peachLight $navy 8.3 $true | Out-Null
Add-Arrow $slide ($prefix + 'SpecArrow') ($x + 268) ($y + 51) ($x + 259) ($y + 51) $arrowBlue | Out-Null
Add-Arrow $slide ($prefix + 'RuleArrow') ($x + 268) ($y + 103) ($x + 259) ($y + 103) $arrowBlue | Out-Null
Add-TextBox $slide ($prefix + 'RuleLabel') ($x + 221) ($y + 129) 100 20 '规则原型表征' 8.8 $navy $true | Out-Null

Add-Arrow $slide ($prefix + 'SceneToAlign') ($x + 124) ($y + 77) ($x + 139) ($y + 77) $arrowBlue 1.6 | Out-Null
Add-Arrow $slide ($prefix + 'RuleToAlign') ($x + 215) ($y + 77) ($x + 199) ($y + 77) $arrowBlue 1.6 | Out-Null
$align = Add-Box $slide ($prefix + 'Alignment') ($x + 139) ($y + 42) 60 70 "双编码器`n语义对齐`n与匹配" $white $navy 8.5 $true
$align.Line.Weight = 1.15
Add-Arrow $slide ($prefix + 'OutputArrow') ($x + 169) ($y + 112) ($x + 169) ($y + 126) $arrowBlue 1.4 | Out-Null
$output = Add-Box $slide ($prefix + 'Output') ($x + 132) ($y + 126) 74 25 '行为类别＋规则证据' $navy $navy 7.4 $true
$output.TextFrame2.TextRange.Font.Fill.ForeColor.RGB = $white

$names = @()
foreach ($shape in $slide.Shapes) { if ($shape.Name.StartsWith($prefix)) { $names += $shape.Name } }
if ($names.Count -gt 1) {
    $group = $slide.Shapes.Range([object[]]$names).Group()
    $group.Name = $prefix + 'EditableGroup'
}

$presentation.Save()
$ppt.ActiveWindow.View.GotoSlide(25)
"RESTORED|Presentation=$($presentation.FullName)|Slide=25|Shapes=$($slide.Shapes.Count)"
