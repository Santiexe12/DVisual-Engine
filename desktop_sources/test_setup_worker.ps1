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
# A second installer must not enter the transaction while the first owns the lock.
$lease=[IO.File]::Open((Join-Path $parent 'setup.lock'),[IO.FileMode]::Open,[IO.FileAccess]::ReadWrite,[IO.FileShare]::None)
try{
    $locked=Invoke-Worker $PayloadPath $parent $dest $expected
    if($locked[-1].Kind -ne 'error' -or !$locked[-1].Retryable -or $locked[-1].Phase -ne 'bloqueo del instalador' -or $locked[-1].Backup){throw ($locked | ConvertTo-Json -Depth 4)}
    if((Get-FileHash -LiteralPath (Join-Path $dest 'LEEME_DVISUAL_STUDIO.md')).Hash.ToLowerInvariant() -ne $m.'LEEME_DVISUAL_STUDIO.md'){throw 'Concurrent setup changed installed content'}
    Write-Output 'Second installer: REJECTED with retry guidance; installed content preserved'
}finally{$lease.Dispose()}
# Test real repair: an existing file is backed up, the new install contains the original hash.
$sample=Join-Path $dest 'LEEME_DVISUAL_STUDIO.md'
Set-Content -LiteralPath $sample -Value 'sentinel in old installation'
$second=Invoke-Worker $PayloadPath $parent $dest $expected
if($second[-1].Kind -ne 'done' -or !$second[-1].Backup){throw ($second | ConvertTo-Json -Depth 4)}
if((Get-Content -LiteralPath (Join-Path $second[-1].Backup 'LEEME_DVISUAL_STUDIO.md') -Raw) -notmatch 'sentinel'){throw 'Backup lost'}
if((Get-FileHash -LiteralPath $sample).Hash.ToLowerInvariant() -ne $m.'LEEME_DVISUAL_STUDIO.md'){throw 'Repair content differs'}
Write-Output 'Repair: DONE; old content preserved in backup, restored file SHA-256 valid'
# Wrong payload hash, and preexisting unmarked directory must both fail without replacing anything.
$wrong=Invoke-Worker $PayloadPath $parent $dest ('0'*64)
if($wrong[-1].Kind -ne 'error' -or !(Test-Path -LiteralPath $sample)){throw 'Wrong payload not rejected safely'}
Write-Output 'Incorrect hash: REJECTED; existing install preserved'
$unmarked=Join-Path $parent 'Unrelated';New-Item -ItemType Directory -Path $unmarked | Out-Null
$sentinel=Join-Path $unmarked 'untouched.txt';Set-Content -LiteralPath $sentinel -Value 'preserve'
$refused=Invoke-Worker $PayloadPath $parent $unmarked $expected
if($refused[-1].Kind -ne 'error' -or (Get-Content -LiteralPath $sentinel) -ne 'preserve'){throw 'Unknown directory not rejected safely'}
if(Get-ChildItem -LiteralPath $parent -Filter 'stage-*'){throw 'Staging directory left behind'}
Write-Output 'Unmarked directory: REJECTED; no orphan staging directories'

# Exercise the actual alternate-publication path with a simulated Win32 sharing
# violation. Linux permits renaming directories with open files, so the error
# from Directory.Move is injected only into the test copy of the worker.
$moveStatement='Move-InstallDirectory $dest $candidate'
if(!$worker.Contains($moveStatement)){throw 'Cannot locate backup move for regression test'}
$simulated=$worker.Replace($moveStatement,"throw [IO.IOException]::new('Simulated Win32 sharing violation',-2147024864)")
Set-Content -LiteralPath $sample -Value 'previous version kept in place'
$separate=Invoke-Worker $PayloadPath $parent $dest $expected $simulated
$event=$separate[-1]
if($event.Kind -ne 'done' -or !$event.SideBySide -or $event.Reused -or $event.Backup -or $event.Destination -eq $dest){throw ($separate | ConvertTo-Json -Depth 4)}
if((Get-Content -LiteralPath $sample -Raw) -notmatch 'previous version kept in place'){throw 'Previous installation was changed'}
$alt=$event.Destination
foreach($entry in $m.PSObject.Properties){
    if((Get-FileHash -LiteralPath (Join-Path $alt $entry.Name) -Algorithm SHA256).Hash.ToLowerInvariant() -ne $entry.Value){throw ('Alternate installation hash differs: '+$entry.Name)}
}
Write-Output "Simulated Win32 error 32: alternate installation DONE; previous version kept; $(@($m.PSObject.Properties).Count) hashes verified"
$again=Invoke-Worker $PayloadPath $parent $dest $expected $simulated
if($again[-1].Kind -ne 'done' -or !$again[-1].Reused -or $again[-1].Destination -ne $alt){throw ($again | ConvertTo-Json -Depth 4)}
if(Get-ChildItem -LiteralPath $parent -Filter 'stage-*'){throw 'Staging directory left behind'}
Write-Output 'Repeat: verified alternate copy reused; no extra installation or staging folder'
