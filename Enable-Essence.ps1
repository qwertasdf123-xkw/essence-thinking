[CmdletBinding()]
param([Parameter(Mandatory=$true)][string]$Workspace,[switch]$Kanban)
$ErrorActionPreference='Stop'
$root=(Resolve-Path -LiteralPath $Workspace).ProviderPath
if(-not (Test-Path -LiteralPath $root -PathType Container)){throw 'Workspace must be a directory.'}
$from=Join-Path $PSScriptRoot 'essence-thinking'
$plugin=Join-Path $PSScriptRoot 'essence-watch/index.mjs'
if(!(Test-Path -LiteralPath "$from/SKILL.md") -or !(Test-Path -LiteralPath $plugin)){throw 'Extract the full package first.'}
$target=Join-Path $root '.dsh/skills/essence-thinking'
if(Test-Path -LiteralPath $target){
  foreach($entry in Get-ChildItem -LiteralPath $from -File -Recurse){
    $copy=Join-Path $target $entry.FullName.Substring($from.Length+1)
    if(!(Test-Path -LiteralPath $copy) -or (Get-FileHash -LiteralPath $entry.FullName).Hash -ne (Get-FileHash -LiteralPath $copy).Hash){
      throw "Existing project skill differs. Keep or back up $target before upgrading."
    }
  }
}else{
  New-Item -ItemType Directory -Force -Path (Split-Path $target) | Out-Null
  Copy-Item -LiteralPath $from -Destination $target -Recurse
}
$patch=Join-Path $root '.dsh/essence-watch.patch.yml'
$location=$plugin.Replace('\','/').Replace("'","''")
$yaml="- insert:`n    - id: essence-watch`n      name: '$location'`n"
if((Test-Path -LiteralPath $patch) -and [IO.File]::ReadAllText($patch) -ne $yaml){throw "Different existing overlay $patch"}
[IO.File]::WriteAllText($patch,$yaml,[Text.UTF8Encoding]::new($false))
$env:ESSENCE_PROJECT_ROOT=$root
$env:ESSENCE_KANBAN=if($Kanban){'1'}else{'0'}
$env:ESSENCE_PATCH=$patch
Write-Host "Enabled in this PowerShell process. Start DSH from $root with --patch $patch. Keep the extracted plugin in place."
