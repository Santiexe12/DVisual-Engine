param([string]$SetupPath,[string]$PayloadPath,[string]$TestRoot)
$ErrorActionPreference='Stop'
# This test creates and repairs an installation. Only use a new, empty test directory.
if([string]::IsNullOrWhiteSpace($TestRoot)){throw 'Supply a new test directory'}
$TestRoot=[IO.Path]::GetFullPath($TestRoot)
if(Test-Path -LiteralPath $TestRoot){
    if(@(Get-ChildItem -LiteralPath $TestRoot -Force).Count -ne 0){throw 'TestRoot must be empty'}
}else{New-Item -ItemType Directory -Path $TestRoot | Out-Null}
$source=[IO.File]::ReadAllText($SetupPath,[Text.Encoding]::UTF8)
$worker=[regex]::Match($source,'(?ms)^\$workerCode=@''\r?\n(.*?)\r?\n''@\s*$').Groups[1].Value
$expected=[regex]::Match($source,"[a-f0-9]{64}").Value
if ((Get-FileHash -LiteralPath $PayloadPath).Hash.ToLowerInvariant() -ne $expected){throw 'Payload does not match setup'}
function Invoke-Worker([string]$payload,[string]$parent,[string]$dest,[string]$expected,[string]$workerToRun=$worker){
   $queue=[System.Collections.Concurrent.ConcurrentQueue[object]]::new()
   $ps=[PowerShell]::Create()
   $log=Join-Path $parent 'logs/setup-test.log'
   try{
      $null=$ps.AddScript($workerToRun).AddArgument($payload).AddArgument($expected).AddArgument($parent).AddArgument($dest).AddArgument($log).AddArgument($false).AddArgument($false).AddArgument($queue)
      $async=$ps.BeginInvoke()
      $null=$ps.EndInvoke($async)
      if($ps.Streams.Error.Count){throw ($ps.Streams.Error | Out-String)}
      $items=@();$item=$null
      while($queue.TryDequeue([ref]$item)){$items+=,$item}
      if(!$items.Count){throw 'Missing worker events'}
      return ,$items
   }finally{$ps.Dispose()}
}
$parent=Join-Path $TestRoot 'DVisualDesktop'
$dest=Join-Path $parent 'Alpha_0.22.3'
$first=Invoke-Worker $PayloadPath $parent $dest $expected
if ($first[-1].Kind -ne 'done' -or $first[-1].Warnings){throw ($first | ConvertTo-Json -Depth 4)}
if (!(Test-Path -LiteralPath (Join-Path $dest '.dvisual-desktop') -PathType Leaf)){throw 'Install marker missing'}
$m=Get-Content -LiteralPath (Join-Path $dest 'SUITE_MANIFEST.json') -Raw | ConvertFrom-Json
$verified=$first | Where-Object {$_.Kind -eq 'progress' -and $_.Text -eq 'Validando archivos'} | Select-Object -Last 1
Write-Output ("Fresh install: DONE; manifest entries={0}; progress={1}" -f @($m.PSObject.Properties).Count,$verified.Detail)

if (!(Test-Path -LiteralPath (Join-Path $dest 'runtime/pythonw.exe') -PathType Leaf)){throw 'Private Python missing'}
if (Test-Path -LiteralPath (Join-Path $dest 'runtime.zip')){throw 'Transient runtime archive remains'}
$lines=@([IO.File]::ReadLines((Join-Path $dest 'RUNTIME_SHA256.txt')))
$logPath=Join-Path $parent 'logs/setup-test.log'
if(!(Select-String -LiteralPath $logPath -SimpleMatch ('Runtime verificado: '+$lines.Count+' archivos.'))){throw 'Runtime verification was not recorded'}
Write-Output ("Full runtime extraction and SHA-256 verification: PASS; components="+$lines.Count)
