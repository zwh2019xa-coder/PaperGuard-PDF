# SPDX-License-Identifier: AGPL-3.0-only
# Called only after a user opts into downloading the official Windows bundle.
param([Parameter(Mandatory=$true)][string]$Data)
$ErrorActionPreference='Stop'
$name='pdf2zh-v2.10.2-BabelDOC-v0.7.1-with-assets-win64.zip'
$url="https://github.com/PDFMathTranslate-next/PDFMathTranslate-next/releases/download/v2.10.2/$name"
$expected='7ac1811b0f82078a86bcce88e185efff75fc55a3752c7f9c015186e5214b3c0b'
$install=Join-Path $Data 'dependencies'
[void][IO.Directory]::CreateDirectory($install)
$archive=Join-Path $install $name
if(!(Test-Path -LiteralPath $archive)){
    $stage=Join-Path $install ([Guid]::NewGuid().ToString('N') + '.partial')
    Write-Host "正在下载 $name （579 MB）"
    $curl=Join-Path $env:SystemRoot 'System32\curl.exe'
    if(Test-Path -LiteralPath $curl -PathType Leaf){
        & $curl --fail --location --proto '=https' --proto-redir '=https' --progress-bar --connect-timeout 30 --max-time 1800 --output $stage $url
        if($LASTEXITCODE){throw '下载中断，请检查网络后重试，或手动选择官方完整包。'}
    }else{
        $ProgressPreference='Continue'
        Invoke-WebRequest -Uri $url -OutFile $stage -UseBasicParsing -TimeoutSec 1800
    }
    Write-Host '下载完成，正在验证 SHA-256…'
    if((Get-FileHash -LiteralPath $stage -Algorithm SHA256).Hash -ne $expected){throw '下载校验失败，未解压。请检查网络或改用手动安装。'}
    [IO.File]::Move($stage,$archive)
}
elseif((Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash -ne $expected){throw '安装包校验失败，未解压。请从官方发布页重新获取。'}
Add-Type -AssemblyName System.IO.Compression.FileSystem
$target=Join-Path $install ('v2-'+[Guid]::NewGuid().ToString('N').Substring(0,10))
Write-Host '校验通过，正在解压到新目录…'
[IO.Compression.ZipFile]::ExtractToDirectory($archive,$target)
$match=@(Get-ChildItem -LiteralPath $target -Recurse -File -Filter 'offline_assets_*.zip' | Where-Object {
    Test-Path -LiteralPath (Join-Path $_.DirectoryName 'runtime\python.exe') -PathType Leaf
})
if($match.Count -ne 1){throw '无法唯一确定上游运行时目录。'}
return $match[0].DirectoryName
