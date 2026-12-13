param([ValidateSet('list','close','force')][string]$Mode='list')
$ErrorActionPreference='Stop'
$target=Join-Path $env:LOCALAPPDATA 'Cineus\app\Cineus.exe'
# Verify image path; never stop unrelated Chrome, Edge or Python processes.
$matches=@(Get-Process -Name Cineus -ErrorAction SilentlyContinue | Where-Object { $_.Path -and $_.Path -ieq $target })
foreach($p in $matches){
  Write-Output ("Cineus process PID="+$p.Id+" action="+$Mode)
  if($Mode -eq 'close'){try{[void]$p.CloseMainWindow()}catch{}}
  if($Mode -eq 'force'){try{if(!$p.HasExited -and $p.Path -ieq $target){$p.Kill()}}catch{if(!$p.HasExited){throw}}}
}
if($Mode -eq 'list' -and $matches.Count -gt 0){exit 10}
exit 0
