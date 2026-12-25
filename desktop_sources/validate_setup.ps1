# Syntax/build guard for the WinForms installer; does not execute the graphical UI.
param(
    [Parameter(Mandatory=$true)][string]$SetupPath,
    [string]$WrapperPath
)
$ErrorActionPreference = 'Stop'
function Read-Utf8([string]$Path) {
    [IO.File]::ReadAllText([IO.Path]::GetFullPath($Path),[Text.Encoding]::UTF8)
}
function Assert-Syntax([string]$Name,[string]$Code) {
    $tokens=$null;$errors=$null
    $null=[System.Management.Automation.Language.Parser]::ParseInput($Code,[ref]$tokens,[ref]$errors)
    if($errors.Count -ne 0){
        foreach($e in $errors){
            [Console]::Error.WriteLine(("{0}:{1}:{2}: {3}" -f $Name,$e.Extent.StartLineNumber,$e.Extent.StartColumnNumber,$e.Message))
        }
        throw "PowerShell syntax invalid: $Name"
    }
    # Same API used by the embedded executable; compile without invoking.
    $null=[ScriptBlock]::Create($Code)
    Write-Output ("{0}: 0 parser errors; ScriptBlock.Create OK" -f $Name)
}
$source=Read-Utf8 $SetupPath
Assert-Syntax 'setup.ps1' $source
$match=[regex]::Match($source,'(?ms)^\$workerCode=@''\r?\n(.*?)\r?\n''@\s*$')
if(!$match.Success){throw "Cannot find installer worker script block"}
Assert-Syntax 'installer worker' $match.Groups[1].Value
if($WrapperPath){Assert-Syntax 'embedded wrapper' (Read-Utf8 $WrapperPath)}
