param([string]$Runtime, [switch]$Install, [switch]$Check, [switch]$Test, [switch]$Smoke, [switch]$Preview)
# SPDX-License-Identifier: AGPL-3.0-only
$ErrorActionPreference='Stop'
$base=$PSScriptRoot
$saveLocation=$false
$folder=$null
if (!$env:PAPERGUARD_HOME){$env:PAPERGUARD_HOME=Join-Path $env:LOCALAPPDATA 'PaperGuard-PDF'}
if ($Test -or $Smoke -or $Preview){$env:PAPERGUARD_HOME=Join-Path $env:PAPERGUARD_HOME 'validation'}
$data=[IO.Path]::GetFullPath($env:PAPERGUARD_HOME)
if (($data+'\').StartsWith($base+'\',[StringComparison]::OrdinalIgnoreCase)) {throw '数据目录必须位于源码目录之外。'}
$env:PAPERGUARD_HOME=$data
$setting=Join-Path $data 'runtime.txt'
if ($Test -or $Smoke -or $Preview){$setting=Join-Path (Split-Path -Parent $data) 'runtime.txt'}
function Find-PaperGuardRuntime([string]$folder){
    if (!$folder -or ![IO.Path]::IsPathRooted($folder)){return}
    foreach ($candidate in @($folder,(Join-Path $folder 'pdf2zh'))){
        $dir=[IO.Path]::GetFullPath($candidate)
        if ((Test-Path -LiteralPath (Join-Path $dir 'runtime\python.exe') -PathType Leaf) -and
            (Test-Path -LiteralPath (Join-Path $dir 'site-packages\pdf2zh_next-2.10.2.dist-info') -PathType Container) -and
            (Test-Path -LiteralPath (Join-Path $dir 'site-packages\babeldoc-0.7.1.dist-info') -PathType Container) -and
            (Get-ChildItem -LiteralPath $dir -Filter 'offline_assets_*.zip' -File | Select-Object -First 1)){return $dir}
    }
}
if ($Install -and ($Runtime -or $Check -or $Test -or $Smoke -or $Preview)){throw '请单独使用 -Install。'}
if (!$Runtime -and !$Install){$Runtime=$env:PAPERGUARD_RUNTIME}
if ($Runtime){
    $folder=Find-PaperGuardRuntime $Runtime
    if (!$folder){throw '指定的运行时无效。需要 PDFMathTranslate 2.10.2 + BabelDOC 0.7.1 的 Windows 完整资源包。'}
}else{
    if (Test-Path -LiteralPath $setting -PathType Leaf){
        $folder=Find-PaperGuardRuntime (Get-Content -LiteralPath $setting -Encoding UTF8 -Raw).Trim()
    }
    if (!$folder){
        Write-Host '请从官方 Releases 下载 2.10.2 的 with-assets-win64.zip 并解压。'
        Write-Host 'https://github.com/PDFMathTranslate-next/PDFMathTranslate-next/releases/tag/v2.10.2'
        if ($Check -or $Test -or $Smoke -or $Preview){throw '请通过 -Runtime 指定解压后的可信 pdf2zh 文件夹。'}
        if($Install){$choice='Yes'}else{
        Add-Type -AssemblyName System.Windows.Forms
        $choice=[Windows.Forms.MessageBox]::Show(
            "是否从 GitHub 官方发布页下载 PDFMathTranslate 2.10.2 完整包（约 579 MB）到本机用户目录？下载后将校验 SHA-256 并解压。按「否」选择已有的可信运行时。",
            'PaperGuard PDF', 'YesNoCancel', 'Question')
        }
        if ($choice -eq 'Cancel'){return}
        if ($choice -eq 'Yes'){
            $folder=& (Join-Path $base 'app\FetchRuntime.ps1') -Data $data
            $folder=Find-PaperGuardRuntime $folder
            if (!$folder){throw '下载包目录结构不匹配，请检查安装说明。'}
            $saveLocation=$true
        }else{
            $picker=New-Object Windows.Forms.FolderBrowserDialog
            $picker.Description='选择官方 PDFMathTranslate 2.10.2 完整包内的 pdf2zh 文件夹。仅选择可信来源，此处的程序将被执行。'
            try{
                if($picker.ShowDialog() -ne 'OK'){return}
                $folder=Find-PaperGuardRuntime $picker.SelectedPath
            }finally{$picker.Dispose()}
            if(!$folder){throw '未找到匹配的 Python、离线资源包和依赖。请核对版本。'}
            $saveLocation=$true
        }
    }
}
if (($data+'\').StartsWith($folder.TrimEnd('\')+'\',[StringComparison]::OrdinalIgnoreCase)){throw '用户数据目录必须与运行时分开。'}
$env:PAPERGUARD_RUNTIME=$folder
$python=Join-Path $folder 'runtime\python.exe'
$entry=Join-Path $base 'app\translate.py'
[void][IO.Directory]::CreateDirectory($data)
Push-Location -LiteralPath $data
try{
    Write-Host 'PaperGuard PDF | 正在检查字体和版面模型，首次启动需要解压资源…'
    $stamp=Join-Path $data 'profile\assets-0.7.1.ok'
    if($Check -or $Test -or $Preview -or $Smoke -or !(Test-Path -LiteralPath $stamp) -or !(Test-Path -LiteralPath (Join-Path $data 'profile\.cache\babeldoc\models'))){
        & $python -B -X utf8 $entry --prepare
        if ($LASTEXITCODE){throw '运行时检查失败。请核对安装包、VC++ 运行库、可用空间和权限。'}
        Set-Content -LiteralPath $stamp -Value '0.7.1' -Encoding Ascii
    }
    if($saveLocation){Set-Content -LiteralPath $setting -Value $folder -Encoding UTF8}
    if($Check -or $Install){Write-Host 'Local dependencies OK. No account or model request.';return}
    if ($Test -or $Smoke -or $Preview){
        $mode=if($Smoke){'smoke'}elseif($Preview){'preview'}else{'unit'}
        & $python -B -X utf8 (Join-Path $base 'tests\integration.py') $mode
        if($LASTEXITCODE){throw 'Offline tests failed'}
        if($Preview){
            & (Join-Path $base 'app\Window.ps1') -Preview -SampleFile (Join-Path $data 'example.pdf') -PreviewPath (Join-Path $data 'preview.png')
        }
        return
    }
    & (Join-Path $base 'app\Window.ps1')
}finally{Pop-Location}
