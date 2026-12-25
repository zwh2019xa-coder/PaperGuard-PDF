param([switch]$Preview,[string]$PreviewPath,[string]$SampleFile)
$ErrorActionPreference='Stop'
Add-Type -AssemblyName PresentationFramework
Add-Type -AssemblyName System.Windows.Forms
$script:root=$PSScriptRoot
$script:py=Join-Path $env:PAPERGUARD_RUNTIME 'runtime\python.exe'
$script:data=$env:PAPERGUARD_HOME
$script:out=Join-Path $script:data 'output'
$script:jobProcess=$null
$script:folder=$null
$script:chosen=$null
$script:errMessage=''
[xml]$ui=@'
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation" xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml" Title="PaperGuard PDF · 科研论文翻译与质检" Width="660" Height="682" ResizeMode="CanMinimize" WindowStartupLocation="CenterScreen" Background="#F2F5F6" FontFamily="Microsoft YaHei UI" FontSize="14" Foreground="#173338" UseLayoutRounding="True" AllowDrop="True">
<Window.Resources>
 <Style TargetType="Button">
  <Setter Property="Padding" Value="15,8"/><Setter Property="Height" Value="40"/><Setter Property="Foreground" Value="#144E4B"/><Setter Property="Background" Value="#E2F1ED"/><Setter Property="Cursor" Value="Hand"/>
  <Setter Property="Template"><Setter.Value><ControlTemplate TargetType="Button">
  <Border x:Name="bd" CornerRadius="7" Background="{TemplateBinding Background}" Padding="{TemplateBinding Padding}"><ContentPresenter HorizontalAlignment="Center" VerticalAlignment="Center"/></Border>
  <ControlTemplate.Triggers><Trigger Property="IsMouseOver" Value="True"><Setter TargetName="bd" Property="Opacity" Value="0.83"/></Trigger><Trigger Property="IsEnabled" Value="False"><Setter TargetName="bd" Property="Opacity" Value="0.45"/></Trigger></ControlTemplate.Triggers>
  </ControlTemplate></Setter.Value></Setter>
 </Style>
</Window.Resources>
<Grid Margin="28,19" Background="#F2F5F6">
 <Grid.RowDefinitions><RowDefinition Height="74"/><RowDefinition Height="132"/><RowDefinition Height="147"/><RowDefinition Height="64"/><RowDefinition Height="83"/><RowDefinition Height="54"/><RowDefinition/></Grid.RowDefinitions>
 <StackPanel><TextBlock Text="PaperGuard · 论文翻译" FontWeight="Bold" FontSize="25"/><TextBlock Margin="0,6,0,0" Foreground="#466265" Text="英语   →   简体中文      /      中文单语版  +  左英右中对照版"/></StackPanel>
 <Border Background="#D4EBE4" CornerRadius="6" Padding="14,5" VerticalAlignment="Top" HorizontalAlignment="Right" Margin="0,4,0,0"><TextBlock Text="BETA  0.1" Foreground="#106456" FontFamily="Segoe UI" FontSize="15" FontWeight="Bold"/></Border>
 <Border Grid.Row="1" CornerRadius="10" Background="White" BorderBrush="#CBDBDC" BorderThickness="1" Padding="20,13">
  <StackPanel VerticalAlignment="Center"><TextBlock Name="FileName" Text="将英文 PDF 拖到这里" TextTrimming="CharacterEllipsis" FontWeight="SemiBold" HorizontalAlignment="Center" FontSize="17" MaxWidth="522"/>
   <TextBlock Name="FileSize" Foreground="#587174" Text="每次处理一篇，保留原文件" Margin="0,4,0,13" HorizontalAlignment="Center" FontSize="13"/>
   <Button Name="Browse" HorizontalAlignment="Center" Content="选择 PDF 文件" Width="144" Height="36"/>
  </StackPanel>
 </Border>
 <Grid Grid.Row="2" Margin="0,10,0,0">
  <Grid.RowDefinitions><RowDefinition Height="42"/><RowDefinition Height="23"/><RowDefinition Height="36"/><RowDefinition Height="35"/></Grid.RowDefinitions>
  <Grid.ColumnDefinitions><ColumnDefinition Width="225"/><ColumnDefinition Width="160"/><ColumnDefinition Width="*"/></Grid.ColumnDefinitions>
  <StackPanel Grid.ColumnSpan="3" Orientation="Horizontal">
   <TextBlock VerticalAlignment="Center" FontSize="13" FontWeight="SemiBold" Text="预设" Margin="0,0,12,0"/>
   <Button Name="Quick" Height="32" Margin="0,0,8,0" Content="极速" Padding="16,4"/>
   <Button Name="Standard" Height="32" Margin="0,0,8,0" Content="标准" Padding="16,4"/>
   <Button Name="Scholar" Height="32" Margin="0,0,8,0" Content="学术精译" Padding="16,4"/>
   <Button Name="Deep" Height="32" Margin="0,0,8,0" Content="深度精译" Padding="16,4"/>
   <Button Name="Reset" Height="32" Content="恢复默认" Padding="16,4" Background="#E0E9EF" Foreground="#385362"/>
  </StackPanel>
  <CheckBox Grid.Column="2" Name="CacheOnly" IsChecked="False" VerticalAlignment="Center" HorizontalAlignment="Right" VerticalContentAlignment="Center" FontSize="13" Margin="0,0,6,0" Content="仅本地重排" ToolTip="只用本机保存的译文重新排版，不向模型发送文本。需选相同的 PDF、模型、推理强度和参考文献设置。缺少缓存时会停止。"/>
  <TextBlock Grid.Row="1" Text="翻译模型" FontSize="13" FontWeight="SemiBold"/>
  <TextBlock Grid.Row="1" Grid.Column="1" Text="推理强度" FontSize="13" FontWeight="SemiBold"/>
  <TextBlock Grid.Row="1" Grid.Column="2" Text="并发任务" FontSize="13" FontWeight="SemiBold"/>
  <ComboBox Grid.Row="2" Name="Model" Margin="0,0,12,0" Padding="8,5" VerticalContentAlignment="Center" Background="White" BorderBrush="#ACCBC8"/>
  <ComboBox Grid.Row="2" Grid.Column="1" Name="Effort" Margin="0,0,12,0" Padding="8,5" VerticalContentAlignment="Center" Background="White" BorderBrush="#ACCBC8"/>
  <ComboBox Grid.Row="2" Grid.Column="2" Name="Workers" Padding="8,5" VerticalContentAlignment="Center" Background="White" BorderBrush="#ACCBC8"/>
  <CheckBox Grid.Row="3" Name="Reuse" IsChecked="True" VerticalAlignment="Center" VerticalContentAlignment="Center" FontSize="13" Content="复用已完成的段落和批次"/>
  <CheckBox Grid.Row="3" Grid.Column="1" Name="KeepReferences" IsChecked="True" VerticalAlignment="Center" VerticalContentAlignment="Center" FontSize="13" Content="保留参考文献原文" ToolTip="自动识别文末参考文献。取消勾选可将条目纳入翻译。请在双语版中核对参考文献的起止位置。"/>
  <CheckBox Grid.Row="3" Grid.Column="2" Name="Remember" IsChecked="False" VerticalAlignment="Center" VerticalContentAlignment="Center" FontSize="13" Content="记住翻译设置"/>
 </Grid>
 <TextBlock Grid.Row="3" Name="Disclosure" TextWrapping="Wrap" VerticalAlignment="Center" Foreground="#456064" FontSize="13" LineHeight="21" Text="版面识别和排版在本机完成。翻译和必要的复核会向 Codex 云端发送文本。&#10;请仅处理允许上传的文献。长文会分批翻译并消耗额度，复用本机译文可减少请求。"/>
 <Border Grid.Row="4" Background="#E6EDEE" CornerRadius="8" Padding="14,11">
  <Grid><Grid.RowDefinitions><RowDefinition Height="28"/><RowDefinition Height="5"/><RowDefinition/></Grid.RowDefinitions>
   <TextBlock Name="Stage" Text="等待选择论文" Margin="0,0,100,0" TextTrimming="CharacterEllipsis" FontWeight="SemiBold"/>
   <TextBlock Name="Clock" Text="" HorizontalAlignment="Right" Foreground="#456064"/>
   <ProgressBar Grid.Row="1" Name="Activity" Height="4" Background="#CFDEE0" Foreground="#14796B" BorderThickness="0"/>
   <TextBlock Grid.Row="2" Name="Note" Text="每篇单独保存中文 PDF、中英对照 PDF 和质检报告。" TextTrimming="CharacterEllipsis" FontSize="12" Foreground="#435F63" VerticalAlignment="Bottom"/>
  </Grid>
 </Border>
 <StackPanel Grid.Row="5" Orientation="Horizontal" VerticalAlignment="Bottom">
  <Button Name="Go" Background="#12695D" Foreground="White" FontWeight="SemiBold" Width="122" Content="开始翻译" IsEnabled="False"/>
  <Button Name="Mono" Width="101" Padding="6,8" Margin="10,0,0,0" Content="中文 PDF" IsEnabled="False"/>
  <Button Name="Dual" Width="101" Padding="6,8" Margin="10,0,0,0" Content="双语 PDF" IsEnabled="False"/>
  <Button Name="Review" Width="102" Padding="6,8" Margin="10,0,0,0" Content="质检报告" ToolTip="查看需要对照的页码、表格和用量" IsEnabled="False"/>
  <Button Name="Open" Width="119" Padding="6,8" Margin="10,0,0,0" Content="结果文件夹"/>
 </StackPanel>
 <TextBlock Grid.Row="6" FontSize="12" VerticalAlignment="Bottom" Foreground="#526B70" Text="PDFMathTranslate  /  BabelDOC                                      用量与耗时见结果目录中的 usage.json"/>
</Grid>
</Window>
'@
$w=[Windows.Markup.XamlReader]::Load((New-Object System.Xml.XmlNodeReader $ui))
foreach($id in 'FileName','FileSize','Browse','Stage','Clock','Activity','Note','Go','Mono','Dual','Review','Open','Quick','Standard','Scholar','Deep','Reset','CacheOnly','Disclosure','Model','Effort','Workers','Reuse','KeepReferences','Remember'){
    Set-Variable -Name $id -Value ($w.FindName($id))
}
$script:settings=Join-Path $script:data 'profile\choices.json'
$script:ids=@('gpt-6-luna','gpt-6.1-terra','gpt-6.2-sol','gpt-6.3-astra')
$script:names=@('GPT-6 Luna','GPT-6.1 Terra','GPT-6.2 Sol','GPT-6.3 Astra')
$script:levels=[ordered]@{'low'='Low · 低';'medium'='Medium · 中';'high'='High · 高';'xhigh'='XHigh · 超高';'max'='Max · 最大';'ultra'='Ultra';'persistent'='Persistent'}
$script:options=@{}
$script:available=@()
$script:efforts=@()
$script:ready=$false
$script:fields=@($Model,$Effort,$Workers,$Quick,$Standard,$Scholar,$Deep,$Reset,$Reuse,$KeepReferences,$Remember,$CacheOnly)
[void]$Workers.Items.Add('自动 · 最高 6 路')
1..8 | ForEach-Object {[void]$Workers.Items.Add("手动 · $_ 路")}
$Workers.SelectedIndex=0
function Set-PaperFields([bool]$enable){
    foreach($field in $script:fields){$field.IsEnabled=$enable}
    foreach($i in 0..3){@($Quick,$Standard,$Scholar,$Deep)[$i].IsEnabled=($enable -and ($script:available -contains $script:ids[$i]))}
    $Reset.IsEnabled=$enable
    $Reuse.IsEnabled=($enable -and !$CacheOnly.IsChecked)
    $CacheOnly.IsEnabled=($enable -and !$script:localOnly)
    $Go.IsEnabled=($enable -and $script:ready -and [bool]$script:chosen)
}
$Model.Add_SelectionChanged({
    if($Model.SelectedIndex -lt 0){return}
    $id=$script:available[$Model.SelectedIndex]
    $Effort.Items.Clear()
    $script:efforts=@($script:levels.Keys | Where-Object {$script:options[$id] -contains $_})
    foreach($key in $script:efforts){[void]$Effort.Items.Add($script:levels[$key])}
    $Effort.SelectedIndex=0
})
function Set-PaperChoice([string]$modelId,[string]$level,[int]$count){
    $idx=[Array]::IndexOf($script:available,$modelId)
    if($idx -lt 0){return}
    $Model.SelectedIndex=$idx
    $Effort.SelectedIndex=[Math]::Max(0,[Array]::IndexOf($script:efforts,$level))
    if($count -ge 0 -and $count -le 8){$Workers.SelectedIndex=$count}
}
function Get-PaperChoice {
    $jobs=if($Workers.SelectedIndex -eq 0){'auto'}else{[string]$Workers.SelectedIndex}
    return @{model=$script:available[$Model.SelectedIndex];effort=$script:efforts[$Effort.SelectedIndex];workers=$jobs}
}
function Get-PaperOptions($choice){
    $optionText=' --model '+$choice.model+' --effort '+$choice.effort+' --workers '+$choice.workers
    if($CacheOnly.IsChecked){$optionText+=' --cache-only'}
    elseif(!$Reuse.IsChecked){$optionText+=' --fresh'}
    if(!$KeepReferences.IsChecked){$optionText+=' --translate-references'}
    return $optionText
}
$Quick.Add_Click({Set-PaperChoice $script:ids[0] 'low' 6})
$Standard.Add_Click({Set-PaperChoice $script:ids[1] 'low' 5})
$Scholar.Add_Click({Set-PaperChoice $script:ids[2] 'medium' 4})
$Deep.Add_Click({Set-PaperChoice $script:ids[3] 'medium' 3})
$script:localOnly=$false
$script:onlineText=$Disclosure.Text
$script:oldReuse=$true
$CacheOnly.Add_Checked({
    $script:oldReuse=$Reuse.IsChecked
    $Reuse.IsChecked=$true
    $Reuse.IsEnabled=$false
    $Go.Content='本地重排'
    $Disclosure.Text="只复用本机译文，论文文本不会发送到云端。缓存不完整时会停止，不会自动联网补译。"+[Environment]::NewLine+"请选择原来的 PDF，并保持模型、推理强度和参考文献选项一致。"
    if($script:chosen){$Note.Text='仅本地重排，不提交翻译请求。'}
})
$CacheOnly.Add_Unchecked({
    $Reuse.IsChecked=$script:oldReuse
    $Reuse.IsEnabled=$true
    $Go.Content='开始翻译'
    $Disclosure.Text=$script:onlineText
    if($script:chosen){$Note.Text='点击“开始翻译”后才会发送文本。'}
})
$Reset.Add_Click({$CacheOnly.IsChecked=$script:localOnly; Set-PaperChoice $script:available[0] 'low' 0; $Reuse.IsChecked=$true; $KeepReferences.IsChecked=$true})
function Initialize-PaperChoices([string]$raw){
    $catalog=$raw | ConvertFrom-Json
    for($i=0;$i -lt 4;$i++){
        $id=$script:ids[$i]
        if(@($catalog.$id | Where-Object {$_ -in $script:levels.Keys}).Count){
            $script:options[$id]=@($catalog.$id)
            $script:available+=$id
            [void]$Model.Items.Add($script:names[$i])
        }
    }
    foreach ($entry in $catalog.PSObject.Properties) {
        $id=$entry.Name
        if ($id -in $script:ids -or $id -cnotmatch '^[a-zA-Z0-9][a-zA-Z0-9._-]{0,79}$') {continue}
        $allowed=@($entry.Value | Where-Object { $_ -in $script:levels.Keys })
        if (!$allowed.Count) {continue}
        $script:options[$id]=$allowed
        $script:available+=$id
        [void]$Model.Items.Add($id)
    }
    if(!$script:available.Count){throw '无法获取模型，请检查 Codex 登录并重新打开窗口。'}
    $Model.SelectedIndex=0
    if((Test-Path -LiteralPath $script:settings) -and !$Preview){
        try{
            $prefs=Get-Content -LiteralPath $script:settings -Raw -Encoding UTF8 | ConvertFrom-Json
            if($prefs.remember){
                Set-PaperChoice $prefs.model $prefs.effort ([int]$prefs.count)
                $Reuse.IsChecked=[bool]$prefs.reuse
                if($null -ne $prefs.keepReferences){$KeepReferences.IsChecked=[bool]$prefs.keepReferences}
                $Remember.IsChecked=$true
            }
        }catch{}
    }
    $script:ready=$true
    Set-PaperFields $true
    if(!$script:chosen){$Stage.Text='等待选择论文'}
    $Note.Text='自动模式视内存和服务响应调整并发，手动模式可选 1～8 路。'
}
function Start-PaperCatalog {
    Set-PaperFields $false
    $Stage.Text='正在核对可用模型…'
    $psi=New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName=$script:py
    $psi.WorkingDirectory=$script:root
    $psi.Arguments='-B -X utf8 -u "'+(Join-Path $script:root 'translate.py')+'" --models'
    $psi.UseShellExecute=$false
    $psi.CreateNoWindow=$true
    $psi.RedirectStandardOutput=$true
    $psi.StandardOutputEncoding=[Text.Encoding]::UTF8
    $script:catalogProc=[Diagnostics.Process]::Start($psi)
    $script:catalogTask=$script:catalogProc.StandardOutput.ReadToEndAsync()
    $script:catalogTimer=New-Object Windows.Threading.DispatcherTimer
    $script:catalogTimer.Interval=[TimeSpan]::FromMilliseconds(220)
    $script:catalogTimer.Add_Tick({
        if(!$script:catalogTask.IsCompleted -or !$script:catalogProc.HasExited){return}
        $script:catalogTimer.Stop()
        try{Initialize-PaperChoices $script:catalogTask.GetAwaiter().GetResult()}
        catch{
            if($Preview){throw}
            $script:localOnly=$true
            $script:available=@()
            $Model.Items.Clear()
            $defaults=@{}
            foreach($id in $script:ids){$defaults[$id]=@($script:levels.Keys)}
            Initialize-PaperChoices ($defaults|ConvertTo-Json -Compress)
            $CacheOnly.IsChecked=$true
            $CacheOnly.IsEnabled=$false
            $Stage.Text='未取得在线模型，仅可本地重排'
            $Note.Text='本地可复用以前的译文。要翻译新论文，请检查登录和网络，再打开窗口。'
        }
        finally{$script:catalogProc.Dispose()}
    })
    $script:catalogTimer.Start()
}
function Select-PaperFile([string]$file) {
    if($script:jobProcess -or -not $file -or [IO.Path]::GetExtension($file) -ine '.pdf' -or !(Test-Path -LiteralPath $file -PathType Leaf)){return}
    $item=Get-Item -LiteralPath $file
    $script:chosen=$item.FullName
    $script:folder=$null
    $FileName.Text=$item.Name
    $FileName.ToolTip=$item.FullName
    $FileSize.Text=('{0:N2} MB' -f ($item.Length/1MB))
    $Go.IsEnabled=$script:ready
    $Mono.IsEnabled=$false
    $Dual.IsEnabled=$false
    $Review.IsEnabled=$false
    $Stage.ToolTip=$null
    $Stage.Text='已就绪'
    $Activity.Value=0
    $Clock.Text=''
    $Note.Text=if($CacheOnly.IsChecked){'仅本地重排，不提交翻译请求。'}else{'点击“开始翻译”后才会发送文本。'}
}
function Show-PaperResults([string]$dir){
    $script:folder=$dir
    $r=Get-Content -LiteralPath (Join-Path $dir 'usage.json') -Encoding UTF8 -Raw | ConvertFrom-Json
    if($r.status -ne 'complete'){throw '译文未通过校验。'}
    $script:monoPath=Join-Path $dir $r.mono.name
    $script:dualPath=Join-Path $dir $r.dual.name
    $Mono.IsEnabled=Test-Path -LiteralPath $script:monoPath -PathType Leaf
    $Dual.IsEnabled=Test-Path -LiteralPath $script:dualPath -PathType Leaf
    $script:reviewPath=Join-Path $dir '质检报告.txt'
    $Review.IsEnabled=Test-Path -LiteralPath $script:reviewPath -PathType Leaf
    $hints=@()
    if($r.review_segments -gt 0){$hints+="$($r.review_segments) 段译文"}
    if($r.PSObject.Properties['layout_review_pages'] -and $r.layout_review_pages.Count -gt 0){
        $hints+="$($r.layout_review_pages.Count) 页内容"
        $Stage.ToolTip="请对照原文复核第 $($r.layout_review_pages -join '、') 页。"
    }
    $Stage.Text="已生成两份 PDF  ·  共 $($r.pages) 页"
    if($hints.Count -gt 0){$Stage.Text="已生成 PDF  ·  建议复核 $($hints -join '、')"}
    elseif($r.review_required){$Stage.Text="已生成 PDF  ·  请查看质检报告"}
    $Clock.Text="$($r.elapsed_s) 秒"
    $Activity.Value=100
    $ins=0
    $outs=0
    foreach($entry in $r.calls){$ins+=$entry.usage.input_tokens;$outs+=$entry.usage.output_tokens}
    $hits=[int]$r.segment_hits
    $Note.Text="$($r.model)  ·  复用 $hits 段  ·  输入 $ins / 输出 $outs Token  ·  峰值 $($r.peak_parallel) 路"
    $Note.ToolTip=$Note.Text
}
$Browse.Add_Click({
    $pick=New-Object Microsoft.Win32.OpenFileDialog
    $pick.Filter='PDF 文件 (*.pdf)|*.pdf'
    if($pick.ShowDialog($w)){Select-PaperFile $pick.FileName}
})
$w.Add_Drop({param($sender,$e)
    if($e.Data.GetDataPresent([Windows.DataFormats]::FileDrop)){
        $files=$e.Data.GetData([Windows.DataFormats]::FileDrop)
        if($files.Count -eq 1){Select-PaperFile $files[0]}else{[void][Windows.MessageBox]::Show($w,'请一次选择一篇 PDF。')}
    }
})
$Mono.Add_Click({if(Test-Path -LiteralPath $script:monoPath){Invoke-Item -LiteralPath $script:monoPath}})
$Dual.Add_Click({if(Test-Path -LiteralPath $script:dualPath){Invoke-Item -LiteralPath $script:dualPath}})
$Review.Add_Click({if($script:reviewPath -and (Test-Path -LiteralPath $script:reviewPath -PathType Leaf)){Invoke-Item -LiteralPath $script:reviewPath}})
$Open.Add_Click({if($script:folder){Invoke-Item -LiteralPath $script:folder}else{Invoke-Item -LiteralPath $script:out}})
$timer=New-Object Windows.Threading.DispatcherTimer
$timer.Interval=[TimeSpan]::FromMilliseconds(350)
function Update-PaperProgress([string]$line){
    if(!$line){return}
    if($line.StartsWith('DONE|')){$script:folder=$line.Substring(5)}
    elseif($line.StartsWith('ERROR|')){$script:errMessage=$line.Substring(6)}
    elseif($line.StartsWith('PROGRESS|')){
        $values=$line.Split('|')
        $pct=[math]::Floor(100.0*[int]$values[1]/[int]$values[2])
        $Activity.IsIndeterminate=$false
        $Activity.Value=$pct
        $Stage.Text="翻译 $pct%  ·  已完成 $($values[1]) / $($values[2]) 批  ·  并发 $($values[3]) / $($values[4])"
        $Note.Text="$($Model.SelectedItem)  ·  $($Effort.SelectedItem)  ·  复用 $($values[5]) 批  ·  完成后自动排版"
    }
    elseif($line.StartsWith('正在生成')){$Activity.IsIndeterminate=$true;$Stage.Text=$line;$Note.Text='正在核对页数和译文，完成后可以打开 PDF。'}
    elseif($line.Length -lt 85){$Stage.Text=$line}
}
$timer.Add_Tick({
    if(!$script:jobProcess){return}
    $Clock.Text=('{0:N0} 秒' -f $script:watch.Elapsed.TotalSeconds)
    while ($script:readTask.IsCompleted) {
        $line=$script:readTask.GetAwaiter().GetResult()
        if($null -eq $line){break}
        Update-PaperProgress $line
        $script:readTask=$script:jobProcess.StandardOutput.ReadLineAsync()
    }
    if(!$script:jobProcess.HasExited -or !$script:readTask.IsCompleted){return}
    $timer.Stop()
    $Activity.IsIndeterminate=$false
    $Browse.IsEnabled=$true
    Set-PaperFields $true
    $code=$script:jobProcess.ExitCode
    $script:jobProcess.Dispose()
    $script:jobProcess=$null
    try{
        if($code -ne 0 -or !$script:folder){
            if(!$script:errMessage){$script:errMessage='启动失败，请核对 Codex 登录和 PDF 文件。'}
            throw $script:errMessage
        }
        Show-PaperResults $script:folder
    }catch{
        $Stage.Text='未完成'
        $Note.Text=$_.Exception.Message
        [void][Windows.MessageBox]::Show($w,$Note.Text,'PaperGuard · 论文翻译')
    }
})
$Go.Add_Click({
    if(!$script:chosen -or $script:jobProcess -or !$script:ready){return}
    if($script:localOnly -and !$CacheOnly.IsChecked){return}
    $script:folder=$null
    $script:errMessage=''
    $psi=New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName=$script:py
    $psi.WorkingDirectory=$script:root
    $psi.Arguments='-B -X utf8 -u "'+(Join-Path $script:root 'translate.py')+'" "'+$script:chosen+'"'
    $choice=Get-PaperChoice
    $psi.Arguments+=Get-PaperOptions $choice
    $psi.UseShellExecute=$false
    $psi.CreateNoWindow=$true
    $psi.RedirectStandardOutput=$true
    $psi.StandardOutputEncoding=[Text.Encoding]::UTF8
    try{
        if(!$CacheOnly.IsChecked -and ($Remember.IsChecked -or (Test-Path -LiteralPath $script:settings))){
            @{model=$choice.model;effort=$choice.effort;count=$Workers.SelectedIndex;remember=$Remember.IsChecked;reuse=$Reuse.IsChecked;keepReferences=$KeepReferences.IsChecked} | ConvertTo-Json | Set-Content -LiteralPath $script:settings -Encoding UTF8
        }
        $script:jobProcess=[Diagnostics.Process]::Start($psi)
        $script:watch=[Diagnostics.Stopwatch]::StartNew()
        $script:readTask=$script:jobProcess.StandardOutput.ReadLineAsync()
        Set-PaperFields $false
        $Browse.IsEnabled=$false
        $Mono.IsEnabled=$false
        $Dual.IsEnabled=$false
        $Review.IsEnabled=$false
        $Stage.ToolTip=$null
        $Stage.Text='正在准备本地排版引擎'
        $Note.Text='处理中，请保留此窗口。'
        $Activity.IsIndeterminate=$true
        $timer.Start()
    }catch{[void][Windows.MessageBox]::Show($w,$_.Exception.Message)}
})
$w.Add_Closing({param($sender,$e)
    if($script:jobProcess -and !$script:jobProcess.HasExited){
        $e.Cancel=$true
        [void][Windows.MessageBox]::Show($w,'请等待翻译完成后再关闭窗口，避免丢失进度。可以先将窗口最小化。','正在翻译')
    }
})
if($Preview){
    $example=@{}
    foreach($id in $script:ids){$example[$id]=@('low','medium')}
    $example['demo-extended']=@('medium')
    Initialize-PaperChoices ($example | ConvertTo-Json -Compress)
    Set-PaperChoice 'demo-extended' 'low' 0
    if ((Get-PaperChoice).effort -ne 'medium') {throw 'Dynamic catalog error'}
    Set-PaperChoice $script:ids[0] 'low' 0
    if(!$script:ready){throw $Stage.Text}
    $sel=Get-PaperChoice
    if($sel.model -ne 'gpt-6-luna' -or $sel.effort -ne 'low' -or $sel.workers -ne 'auto'){throw 'Default mismatch'}
    if($CacheOnly.IsChecked){throw 'Unexpected cache-only setting'}
    $Reuse.IsChecked=$false
    $CacheOnly.IsChecked=$true
    if(!(Get-PaperOptions $sel).Contains('--cache-only') -or (Get-PaperOptions $sel).Contains('--fresh') -or $Go.Content -ne '本地重排'){throw 'Local mode failed'}
    $CacheOnly.IsChecked=$false
    if(!(Get-PaperOptions $sel).Contains('--fresh')){throw 'Reuse option lost'}
    $Reuse.IsChecked=$true
    if(!$KeepReferences.IsChecked -or (Get-PaperOptions $sel).Contains('--translate-references')){throw 'Default reference setting mismatch'}
    $KeepReferences.IsChecked=$false
    if(!(Get-PaperOptions $sel).Contains('--translate-references')){throw 'Reference option missing'}
    foreach($i in 0..3){
        foreach($j in 0..8){
            Set-PaperChoice $script:ids[$i] 'medium' $j
            $c=Get-PaperChoice
            $want=if($j -eq 0){'auto'}else{[string]$j}
            if ($c.model -ne $script:ids[$i] -or $c.effort -ne 'medium' -or $c.workers -ne $want){throw 'Model mapping mismatch'}
        }
    }
    Set-PaperChoice $script:ids[0] 'low' 0
    foreach($button in @($Quick,$Standard,$Scholar,$Deep,$Reset)){
        $button.RaiseEvent([Windows.RoutedEventArgs]::new([Windows.Controls.Button]::ClickEvent))
        Write-Output ((Get-PaperChoice) | ConvertTo-Json -Compress)
    }
    if(!$KeepReferences.IsChecked){throw 'Reset reference setting mismatch'}
    Select-PaperFile $SampleFile
    if(!$Go.IsEnabled){throw 'Select test failed'}
    Update-PaperProgress 'PROGRESS|3|8|4|6|1'
    if($Activity.Value -ne 37){throw 'Progress error'}
    Write-Output "OK: 4 models x 9 modes, default Luna low auto"
    $Stage.Text="等待开始翻译"
    $Activity.Value=0
    $Note.Text="示例界面 · 模型和推理档位以实际账号为准。"
    $content=$w.Content
    $w.Content=$null
    $frame=New-Object Windows.Controls.Border
    $frame.Background=$content.Background
    $frame.Resources=$w.Resources
    $frame.Child=$content
    $content=$frame
    $content.Measure([Windows.Size]::new(644,643))
    $content.Arrange([Windows.Rect]::new(0,0,644,643))
    $content.UpdateLayout()
    $bmp=[Windows.Media.Imaging.RenderTargetBitmap]::new(644,643,96,96,[Windows.Media.PixelFormats]::Pbgra32)
    $bmp.Render($content)
    $png=New-Object Windows.Media.Imaging.PngBitmapEncoder
    $png.Frames.Add([Windows.Media.Imaging.BitmapFrame]::Create($bmp))
    $stream=[IO.File]::Create($PreviewPath)
    try{$png.Save($stream)}finally{$stream.Close()}
    Write-Output "PREVIEW OK $($Note.Text)"
}else{$w.Add_ContentRendered({if(!$script:catalogProc){Start-PaperCatalog}});[void]$w.ShowDialog()}
