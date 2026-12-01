# SOURCE ONLY: guarded host-directory upgrade for a completed, provisioned EX-18-4 install.
# NOT approved for physical deployment. Never copies/moves SQL or tunnel secrets.
# Replaces the Windows host directory only, not bridge, tunnel, service or IDENT.
[CmdletBinding()]
param(
 [ValidateSet('Preflight','Apply','Verify','Rollback','Recover','CISynthetic')]
 [string]$Mode='Preflight',
 [string]$OldPackage,
 [string]$NewPackage,
 [string]$ApprovalPhrase
)
Set-StrictMode -Version Latest
$ErrorActionPreference='Stop'
$oldZipSha='d907d4c4ae2e8712435a1bee9244747caf803526e8b947fa934c1c780dee38a4'
$newZipSha='b317a435b1b273c40999ef23e168c73a232ece844a0aef8b557292f63a122dd9'
$oldCommit='9df97f2a83567d53a35cf9c5b4cfa1aa0004645d'
$newCommit='5493254e62eb8b709828d978640547ec61c240d2'
$oldTree='d80e4f5012b396261a01fbc5e2803299684abe70'
$newTree='93f193596b94686a86617d2bed2e89c4eb389225'
$oldExeSha='fae9f274191f4aace304d66a94fad63c8156476a0d5c03f2b8539cd73a9a26a8'
$newExeSha='75721ef7b6f7df2a1341cba7eaf02fdf69f553fec704566966487108a9dc80ae'
$root=Join-Path ([Environment]::GetFolderPath('ProgramFiles')) 'AZ-IDENT-RESEARCH'
$app=Join-Path $root 'app'
$hostDir=Join-Path $app 'host'
$stage=Join-Path $app 'host-ident006d-upgrade-stage'
$backup=Join-Path $app 'host-ident006d-upgrade-backup'
$intent=Join-Path $app 'host-ident006d-upgrade-intent.json'
$complete=Join-Path $app 'host-ident006d-upgrade-complete.json'
$adminSid='S-1-5-32-544'
$systemSid='S-1-5-18'
$serviceSid=$null
$secretNames=@('config.json','server.cer','sql.dpapi','tunnel-runtime.json','tunnel-runtime.dpapi')

function Stop-Unsafe([string]$code){throw ('STOP_'+$code)}
function Assert-PlainPath([string]$p,[bool]$directory){
 if([string]::IsNullOrWhiteSpace($p) -or $p -cnotmatch '^[A-Za-z]:\\' -or
    -not [string]::Equals([IO.Path]::GetFullPath($p),$p,[StringComparison]::OrdinalIgnoreCase)){Stop-Unsafe 'NONCANONICAL_PATH'}
 $item=Get-Item -LiteralPath $p -Force -ErrorAction Stop
 if([bool]$item.PSIsContainer -ne $directory -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)){Stop-Unsafe 'REPARSE_OR_TYPE'}
 $parent=Split-Path -Parent $p
 while($parent -and $parent -ne $p){
  $i=Get-Item -LiteralPath $parent -Force -ErrorAction Stop
  if(($i.Attributes -band [IO.FileAttributes]::ReparsePoint) -or -not $i.PSIsContainer){Stop-Unsafe 'ANCESTOR_REPARSE'}
  $p=$parent;$parent=Split-Path -Parent $p
 }
}
function Sha-File([string]$p){return (Get-FileHash -LiteralPath $p -Algorithm SHA256).Hash.ToLowerInvariant()}
function Assert-Digest([string]$p,[string]$sha){
 Assert-PlainPath $p $false
 if((Sha-File $p) -cne $sha){Stop-Unsafe 'FILE_HASH_MISMATCH'}
}
function Get-Zip([string]$path,[string]$pin,[string]$commit,[string]$tree){
 Assert-PlainPath $path $false
 $fs=[IO.FileStream]::new($path,[IO.FileMode]::Open,[IO.FileAccess]::Read,[IO.FileShare]::Read)
 $zip=$null
 try{
  if($fs.Length -lt 1000 -or $fs.Length -gt 700MB){Stop-Unsafe 'ARCHIVE_SIZE'}
  $hash=[Security.Cryptography.SHA256]::Create()
  try{$actual=[BitConverter]::ToString($hash.ComputeHash($fs)).Replace('-','').ToLowerInvariant()}
  finally{$hash.Dispose()}
  if($actual -cne $pin){Stop-Unsafe 'ARCHIVE_SHA256'}
  $fs.Position=0
  Add-Type -AssemblyName System.IO.Compression
  $zip=[IO.Compression.ZipArchive]::new($fs,[IO.Compression.ZipArchiveMode]::Read,$true)
  $seen=[Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
  [long]$total=0
  foreach($e in $zip.Entries){
   $n=$e.FullName.Replace('\','/')
   if(-not $seen.Add($n) -or $n.Contains('..') -or $n.Contains(':') -or $n.StartsWith('/') -or
      $n -notmatch '^(manifest\.json|payload/(bridge|host|tunnel)/[A-Za-z0-9._/-]+|tools/[A-Za-z0-9._/-]+)$' -or
      $e.Length -gt 250MB){Stop-Unsafe 'ZIP_PATH_OR_DUPLICATE'}
   $total+=$e.Length
   if($total -gt 650MB){Stop-Unsafe 'ZIP_BOMB'}
  }
  $entry=$zip.GetEntry('manifest.json')
  if($null -eq $entry -or $entry.Length -gt 1000000){Stop-Unsafe 'MANIFEST_MISSING'}
  $reader=[IO.StreamReader]::new($entry.Open(),[Text.UTF8Encoding]::new($false,$true))
  try{$m=$reader.ReadToEnd() | ConvertFrom-Json -ErrorAction Stop}
  finally{$reader.Dispose()}
  if($m.source_commit -cne 'e0bc255f57aeb4346a14b749f27d8dcbab985b27' -or
     $m.source_tree -cne '78261cfca54cd0ae43539ec5d8accb7c0287eaad' -or
     $m.bundle_commit -cne $commit -or $m.bundle_tree -cne $tree -or
     $m.platform -cne 'win-x64' -or $m.mode -cne 'SOURCE_ONLY_CANDIDATE' -or
     $m.installation -cne 'NOT_EXECUTED' -or $m.real_ident -cne 'NONE' -or
     $m.security_patch_blob -cne '8a0937e7d502a67b91a2f61f2f9e068890d83884'){Stop-Unsafe 'MANIFEST_IDENTITY'}
  $map=[Collections.Generic.Dictionary[string,object]]::new([StringComparer]::Ordinal)
  foreach($f in @($m.files)){
   $n=[string]$f.path
   if(-not $seen.Contains($n) -or $n -eq 'manifest.json' -or
      [string]$f.sha256 -cnotmatch '^[a-f0-9]{64}$' -or
      $map.ContainsKey($n)){Stop-Unsafe 'MANIFEST_FILES'}
   $map.Add($n,$f)
   if($zip.GetEntry($n).Length -ne [long]$f.length){Stop-Unsafe 'MANIFEST_LENGTH'}
  }
  if($map.Count+1 -ne $seen.Count){Stop-Unsafe 'MANIFEST_COMPLETENESS'}
  return @{stream=$fs;archive=$zip;manifest=$m;files=$map}
 }catch{
  if($null -ne $zip){$zip.Dispose()}
  $fs.Dispose()
  throw
 }
}
function Close-Zip($bundle){
 if($null -ne $bundle){$bundle.archive.Dispose();$bundle.stream.Dispose()}
}
function Assert-BundleDelta($old,$new){
 if($old.files.Count -ne $new.files.Count){Stop-Unsafe 'UNEXPECTED_BUNDLE_COUNT'}
 $changed=@(
  'payload/bridge/AzIdentResearch.dll',
  'payload/bridge/AzIdentResearch.exe',
  'payload/host/AzIdentResearchHost.dll',
  'payload/host/AzIdentResearchHost.exe'
 )
 foreach($n in $old.files.Keys){
  if(-not $new.files.ContainsKey($n)){Stop-Unsafe 'UNEXPECTED_BUNDLE_PATH'}
  $a=$old.files[$n];$b=$new.files[$n]
  if($a.sha256 -cne $b.sha256){
   if($n -cnotin $changed){Stop-Unsafe 'UNAPPROVED_BUNDLE_DIFF'}
  }elseif($n -cin $changed){Stop-Unsafe 'EXPECTED_BUNDLE_DIFF_MISSING'}
 }
 if($old.files['payload/host/AzIdentResearchHost.exe'].sha256 -cne $oldExeSha -or
    $new.files['payload/host/AzIdentResearchHost.exe'].sha256 -cne $newExeSha){Stop-Unsafe 'HOST_EXE_PIN'}
}
function Host-Map($bundle){
 $map=[Collections.Generic.Dictionary[string,object]]::new([StringComparer]::OrdinalIgnoreCase)
 foreach($n in $bundle.files.Keys){
  if($n.StartsWith('payload/host/',[StringComparison]::Ordinal)){
   $short=$n.Substring(13)
   if($short -notmatch '^[A-Za-z0-9._-]+
  }
 }
 if($map.Count -lt 100 -or -not $map.ContainsKey('AzIdentResearchHost.dll') -or
    -not $map.ContainsKey('AzIdentResearchHost.exe')){Stop-Unsafe 'HOST_MANIFEST'}
 return ,$map
}
function Assert-Acl([string]$p,[bool]$directory){
 $acl=Get-Acl -LiteralPath $p -ErrorAction Stop
 if(-not $acl.AreAccessRulesProtected -or $acl.GetOwner([Security.Principal.SecurityIdentifier]).Value -cne $adminSid){Stop-Unsafe 'ACL_OWNER_OR_INHERITANCE'}
 $rules=@($acl.GetAccessRules($true,$false,[Security.Principal.SecurityIdentifier]))
 if($rules.Count -ne 3){Stop-Unsafe 'ACL_COUNT'}
 $expected=@{}
 $expected[$adminSid]=[int][Security.AccessControl.FileSystemRights]::FullControl
 $expected[$systemSid]=[int][Security.AccessControl.FileSystemRights]::FullControl
 $expected[$serviceSid]=([int][Security.AccessControl.FileSystemRights]::ReadAndExecute -bor [int][Security.AccessControl.FileSystemRights]::Synchronize)
 $inherit=if($directory){[Security.AccessControl.InheritanceFlags]'ContainerInherit,ObjectInherit'}else{[Security.AccessControl.InheritanceFlags]::None}
 foreach($ace in $rules){
  $sid=$ace.IdentityReference.Value
  if(-not $expected.ContainsKey($sid) -or $ace.IsInherited -or
     $ace.AccessControlType -ne [Security.AccessControl.AccessControlType]::Allow -or
     $ace.InheritanceFlags -ne $inherit -or
     $ace.PropagationFlags -ne [Security.AccessControl.PropagationFlags]::None -or
     [int]$ace.FileSystemRights -ne $expected[$sid]){Stop-Unsafe 'ACL_RIGHTS'}
  $expected.Remove($sid)
 }
 if($expected.Count){Stop-Unsafe 'ACL_MISSING'}
}
function Assert-HostTree([string]$dir,$map,[bool]$checkAcl){
 Assert-PlainPath $dir $true
 if($checkAcl){Assert-Acl $dir $true}
 $items=@(Get-ChildItem -LiteralPath $dir -Force -ErrorAction Stop)
 if($items.Count -ne $map.Count){Stop-Unsafe 'HOST_TREE_COUNT'}
 foreach($f in $items){
  if($f.PSIsContainer -or ($f.Attributes -band [IO.FileAttributes]::ReparsePoint) -or
     -not $map.ContainsKey($f.Name)){Stop-Unsafe 'UNRECOGNIZED_HOST_FILE'}
  $m=$map[$f.Name]
  if($f.Length -ne [long]$m.length -or (Sha-File $f.FullName) -cne [string]$m.sha256){Stop-Unsafe 'HOST_TREE_DIGEST'}
  if($checkAcl){Assert-Acl $f.FullName $false}
 }
}
function Assert-ServiceStopped {
 $svc=Get-CimInstance Win32_Service -Filter "Name='AzIdentResearch'" -ErrorAction Stop
 if($null -eq $svc -or $svc.State -cne 'Stopped' -or $svc.StartMode -cne 'Manual' -or
    $svc.StartName -cne 'NT SERVICE\AzIdentResearch' -or
    ($svc.PathName.Trim('"') -ine (Join-Path $hostDir 'AzIdentResearchHost.exe'))){Stop-Unsafe 'SERVICE_NOT_PINNED_STOPPED'}
 foreach($name in @('AzIdentResearchHost.exe','tunnel-client.exe','AzIdentResearch.exe')){
  if(@(Get-CimInstance Win32_Process -Filter "Name='$name'" -ErrorAction Stop).Count){Stop-Unsafe 'COMPONENT_PROCESS_RUNNING'}
 }
}
function Assert-HostMachine {
 if($env:COMPUTERNAME -cne 'EX-18-4' -or
    [Environment]::OSVersion.Platform -ne [PlatformID]::Win32NT -or
    -not [Environment]::Is64BitOperatingSystem){Stop-Unsafe 'EX18_4_ONLY'}
 $id=[Security.Principal.WindowsIdentity]::GetCurrent()
 if(-not ([Security.Principal.WindowsPrincipal]::new($id)).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)){Stop-Unsafe 'ADMIN_REQUIRED'}
 $drive=[IO.DriveInfo]::new([IO.Path]::GetPathRoot($root))
 if($drive.DriveType -ne [IO.DriveType]::Fixed -or $drive.DriveFormat -cne 'NTFS'){Stop-Unsafe 'LOCAL_NTFS_REQUIRED'}
 Assert-PlainPath $root $true
 Assert-PlainPath $app $true
 $sidLines=(& "$env:SystemRoot\System32\sc.exe" showsid AzIdentResearch 2>&1) -join ' '
 if($LASTEXITCODE -ne 0){Stop-Unsafe 'SCM_SID'}
 $sid=[regex]::Match($sidLines,'S-1-5-80-(?:\d+-){4}\d+')
 if(-not $sid.Success){Stop-Unsafe 'SCM_SID'}
 $script:serviceSid=$sid.Value
 Assert-Acl $app $true
 Assert-ServiceStopped
}
function Assert-Provisioned {
 foreach($p in @((Join-Path $root 'install-intent.json'),(Join-Path $root 'source-only-installation.json'))){
  Assert-PlainPath $p $false
  Assert-Acl $p $false
 }
 $install=Get-Content -LiteralPath (Join-Path $root 'install-intent.json') -Raw -Encoding UTF8 | ConvertFrom-Json
 $marker=Get-Content -LiteralPath (Join-Path $root 'source-only-installation.json') -Raw -Encoding UTF8 | ConvertFrom-Json
 if($install.package_sha256 -cne $oldZipSha -or
    $marker.package_sha256 -cne $oldZipSha -or
    $marker.migrated_from_sha256 -cne '05bdf444266d3941c5a6f88ba9a61366eae369f0e3e2197c46c3fdd9d2a424fb' -or
    $marker.service -cne 'AzIdentResearch' -or
    $marker.source_only -cne $true){Stop-Unsafe 'INSTALL_PROVENANCE'}
 $oldBackup=$root+'-ident006d-old-backup'
 Assert-PlainPath $oldBackup $true
}
function Secret-Snapshot {
 $digest=[ordered]@{}
 foreach($n in $secretNames){
  $p=Join-Path $app $n
  Assert-PlainPath $p $false
  Assert-Acl $p $false
  $digest[$n]=Sha-File $p
 }
 return $digest
}
function Assert-Secrets($snapshot){
 $now=Secret-Snapshot
 foreach($n in $secretNames){
  $expected=if($snapshot -is [System.Collections.IDictionary]){$snapshot[$n]}else{$snapshot.PSObject.Properties[$n].Value}
  if($now[$n] -cne $expected){Stop-Unsafe 'PROVISIONED_FILE_CHANGED'}
 }
}
function Assert-NewPathsAbsent {
 foreach($p in @($stage,$backup,$intent,$complete)){
  if(Test-Path -LiteralPath $p){Stop-Unsafe 'UPGRADE_ALREADY_PREPARED'}
 }
}
function Write-Record([string]$path,$data){
 if(Test-Path -LiteralPath $path){Stop-Unsafe 'JOURNAL_EXISTS'}
 $bytes=[Text.UTF8Encoding]::new($false).GetBytes((ConvertTo-Json -InputObject $data -Depth 7))
 $s=[IO.FileStream]::new($path,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write,[IO.FileShare]::None)
 try{$s.Write($bytes,0,$bytes.Length);$s.Flush($true)}finally{$s.Dispose()}
 Set-Acl -LiteralPath $path -AclObject (Get-Acl -LiteralPath (Join-Path $root 'source-only-installation.json'))
 Assert-Acl $path $false
}
function Read-Record([string]$path){
 Assert-PlainPath $path $false
 Assert-Acl $path $false
 $j=Get-Content -LiteralPath $path -Raw -Encoding UTF8 | ConvertFrom-Json
 if($j.schema -ne 1 -or $j.old_zip -cne $oldZipSha -or $j.new_zip -cne $newZipSha -or
    $j.old_commit -cne $oldCommit -or $j.new_commit -cne $newCommit -or $null -eq $j.secrets){Stop-Unsafe 'UPGRADE_JOURNAL'}
 return $j
}
function Stage-NewHost($new,$oldMap,$newMap){
 [IO.Directory]::CreateDirectory($stage) | Out-Null
 Set-Acl -LiteralPath $stage -AclObject (Get-Acl -LiteralPath $hostDir)
 Assert-Acl $stage $true
 foreach($f in @($newMap.Keys | Sort-Object)){
  $from=$new.archive.GetEntry('payload/host/'+$f)
  if($null -eq $from){Stop-Unsafe 'NEW_ENTRY_MISSING'}
  $target=Join-Path $stage $f
  $inputStream=$from.Open()
  try{
   $output=[IO.FileStream]::new($target,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write,[IO.FileShare]::None)
   try{$inputStream.CopyTo($output);$output.Flush($true)}finally{$output.Dispose()}
  }finally{$inputStream.Dispose()}
  Set-Acl -LiteralPath $target -AclObject (Get-Acl -LiteralPath (Join-Path $hostDir $f))
  Assert-Acl $target $false
 }
 Assert-HostTree $stage $newMap $true
 $exe=Join-Path $stage 'AzIdentResearchHost.exe'
 & $exe --self-test
 if($LASTEXITCODE -ne 0){Stop-Unsafe 'STAGED_HOST_SELFTEST'}
}
function Move-Exact([string]$source,[string]$destination){
 Assert-PlainPath $source $true
 if(Test-Path -LiteralPath $destination){Stop-Unsafe 'MOVE_DESTINATION_EXISTS'}
 if([IO.Path]::GetDirectoryName($source) -cne [IO.Path]::GetDirectoryName($destination)){Stop-Unsafe 'CROSS_PARENT_MOVE'}
 [IO.Directory]::Move($source,$destination)
}
function Assert-Intent($old,$new){
 $j=Read-Record $intent
 Assert-Secrets $j.secrets
 return $j
}
function Invoke-Source {
 Assert-HostMachine
 $old=$null;$new=$null
 try{
  $old=Get-Zip $OldPackage $oldZipSha $oldCommit $oldTree
  $new=Get-Zip $NewPackage $newZipSha $newCommit $newTree
  Assert-BundleDelta $old $new
  $oldMap=Host-Map $old
  $newMap=Host-Map $new
  Assert-Provisioned
  Assert-ServiceStopped
  if($Mode -in @('Preflight','Apply')){
   Assert-NewPathsAbsent
   Assert-HostTree $hostDir $oldMap $true
   & (Join-Path $hostDir 'AzIdentResearchHost.exe') --verify-layout
   if($LASTEXITCODE -ne 0){Stop-Unsafe 'EXISTING_HOST_LAYOUT'}
   $secrets=Secret-Snapshot
   if($Mode -eq 'Preflight'){
    Write-Host 'HOST_UPGRADE_PREFLIGHT=PASS; INSTALLED_UNMODIFIED=YES; SERVICE=STOPPED; SECRETS=PROTECTED; SQL=NONE; TUNNEL=NONE'
    return
   }
   if($ApprovalPhrase -cne 'AZ-IDENT-EX18-4-HOST-ONLY-AUDITED-UPGRADE'){Stop-Unsafe 'APPLY_NOT_AUTHORIZED'}
   Stage-NewHost $new $oldMap $newMap
   Assert-ServiceStopped
   Assert-Secrets $secrets
   $record=[ordered]@{schema=1;old_zip=$oldZipSha;new_zip=$newZipSha;old_commit=$oldCommit;new_commit=$newCommit;secrets=$secrets}
   Write-Record $intent $record
   Assert-HostTree $hostDir $oldMap $true
   Move-Exact $hostDir $backup
   Move-Exact $stage $hostDir
   Assert-ServiceStopped
   Assert-HostTree $backup $oldMap $true
   Assert-HostTree $hostDir $newMap $true
   Assert-Secrets $secrets
   & (Join-Path $hostDir 'AzIdentResearchHost.exe') --verify-layout
   if($LASTEXITCODE -ne 0){Stop-Unsafe 'NEW_HOST_LAYOUT'}
   Write-Record $complete $record
   Write-Host 'HOST_UPGRADE=PASS; OLD_HOST=RETAINED; SECRETS=UNCHANGED; SERVICE=STOPPED; SQL=NONE; TUNNEL=NONE'
   return
  }
  $j=Assert-Intent $old $new
  if($Mode -eq 'Verify'){
   if(Test-Path -LiteralPath $stage){Stop-Unsafe 'STAGE_CONFLICT'}
   $null=Read-Record $complete
   Assert-HostTree $hostDir $newMap $true
   Assert-HostTree $backup $oldMap $true
   Assert-Secrets $j.secrets
   & (Join-Path $hostDir 'AzIdentResearchHost.exe') --verify-layout
   if($LASTEXITCODE -ne 0){Stop-Unsafe 'NEW_HOST_LAYOUT'}
   Assert-ServiceStopped
   Write-Host 'HOST_UPGRADE_VERIFY=PASS; OLD_HOST=RETAINED; SECRETS=UNCHANGED; SERVICE=STOPPED'
   return
  }
  if($Mode -eq 'Rollback' -or $Mode -eq 'Recover'){
   $phrase=if($Mode -eq 'Rollback'){'AZ-IDENT-EX18-4-HOST-ROLLBACK-AUDITED'}else{'AZ-IDENT-EX18-4-HOST-RECOVER-AUDITED'}
   if($ApprovalPhrase -cne $phrase){Stop-Unsafe 'RECOVERY_NOT_AUTHORIZED'}
   if(Test-Path -LiteralPath $stage){Stop-Unsafe 'STAGE_CONFLICT'}
   Assert-HostTree $backup $oldMap $true
   if(Test-Path -LiteralPath $hostDir){
    Assert-HostTree $hostDir $newMap $true
    Move-Exact $hostDir $stage
   }elseif($Mode -ne 'Recover'){Stop-Unsafe 'HOST_MISSING'}
   Assert-ServiceStopped
   Assert-Secrets $j.secrets
   Move-Exact $backup $hostDir
   Assert-HostTree $hostDir $oldMap $true
   Assert-Secrets $j.secrets
   & (Join-Path $hostDir 'AzIdentResearchHost.exe') --verify-layout
   if($LASTEXITCODE -ne 0){Stop-Unsafe 'RESTORED_HOST_LAYOUT'}
   Write-Host 'HOST_UPGRADE_RESTORED=PASS; OLD_HOST=ACTIVE; NEW_HOST=RETAINED; SECRETS=UNCHANGED; SERVICE=STOPPED'
   return
  }
 }finally{Close-Zip $new;Close-Zip $old}
}
function Invoke-CISynthetic {
 if($env:GITHUB_ACTIONS -cne 'true' -or -not $env:RUNNER_TEMP -or
    [Environment]::OSVersion.Platform -ne [PlatformID]::Win32NT){Stop-Unsafe 'CI_ONLY'}
 $base=Join-Path $env:RUNNER_TEMP ('ident006d-upgrade-ci-'+[Guid]::NewGuid().ToString('N'))
 [IO.Directory]::CreateDirectory($base) | Out-Null
 try{
  $olddir=Join-Path $base 'host'
  $stagedir=Join-Path $base 'host-stage'
  $bakdir=Join-Path $base 'host-backup'
  [IO.Directory]::CreateDirectory($olddir) | Out-Null
  [IO.Directory]::CreateDirectory($stagedir) | Out-Null
  $p='AzIdentResearchHost.dll'
  [IO.File]::WriteAllText((Join-Path $olddir $p),'old-binary')
  [IO.File]::WriteAllText((Join-Path $stagedir $p),'new-binary')
  $sentinel=Join-Path $base 'sql.dpapi'
  [IO.File]::WriteAllText($sentinel,'synthetic-ciphertext')
  $before=Sha-File $sentinel
  $mk={param($dir,$name) $f=Join-Path $dir $name; return @{length=(Get-Item $f).Length;sha256=(Sha-File $f)}}
  $oldmap=@{$p=(& $mk $olddir $p)}
  $newmap=@{$p=(& $mk $stagedir $p)}
  Assert-HostTree $olddir $oldmap $false
  Assert-HostTree $stagedir $newmap $false
  Move-Exact $olddir $bakdir
  Move-Exact $stagedir $olddir
  Assert-HostTree $olddir $newmap $false
  Assert-HostTree $bakdir $oldmap $false
  if((Sha-File $sentinel) -cne $before){Stop-Unsafe 'CI_SECRET_DRIFT'}
  Move-Exact $olddir $stagedir
  Move-Exact $bakdir $olddir
  Assert-HostTree $olddir $oldmap $false
  $failed=$false
  [IO.File]::WriteAllText((Join-Path $olddir $p),'corrupt')
  try{Assert-HostTree $olddir $oldmap $false}catch{$failed=$true}
  if(-not $failed){Stop-Unsafe 'CI_TAMPER_ACCEPTED'}
  $failed=$false
  try{Move-Exact $stagedir $olddir}catch{$failed=$true}
  if(-not $failed){Stop-Unsafe 'CI_OVERWRITE_ACCEPTED'}
  if((Sha-File $sentinel) -cne $before){Stop-Unsafe 'CI_SECRET_DRIFT'}
  Write-Host 'HOST_UPGRADE_CI=PASS; DIRECTORY_SWAP=PASS; ROLLBACK=PASS; TAMPER=STOP; OVERWRITE=STOP; SECRETS=UNCHANGED; SERVICE=NONE; IDENT=NONE; SQL=NONE; TUNNEL=NONE'
 }finally{
  if($base.StartsWith([IO.Path]::GetFullPath($env:RUNNER_TEMP).TrimEnd('\')+'\',[StringComparison]::OrdinalIgnoreCase)){
   Remove-Item -LiteralPath $base -Recurse -Force -ErrorAction SilentlyContinue
  }
 }
}
if($Mode -eq 'CISynthetic'){Invoke-CISynthetic}
else{Invoke-Source}
 -or $map.ContainsKey($short)){Stop-Unsafe 'HOST_PATH'}
   $map.Add($short,$bundle.files[$n])
  }
 }
 if($map.Count -lt 100 -or -not $map.ContainsKey('AzIdentResearchHost.dll') -or
    -not $map.ContainsKey('AzIdentResearchHost.exe')){Stop-Unsafe 'HOST_MANIFEST'}
 return ,$map
}
function Assert-Acl([string]$p,[bool]$directory){
 $acl=Get-Acl -LiteralPath $p -ErrorAction Stop
 if(-not $acl.AreAccessRulesProtected -or $acl.GetOwner([Security.Principal.SecurityIdentifier]).Value -cne $adminSid){Stop-Unsafe 'ACL_OWNER_OR_INHERITANCE'}
 $rules=@($acl.GetAccessRules($true,$false,[Security.Principal.SecurityIdentifier]))
 if($rules.Count -ne 3){Stop-Unsafe 'ACL_COUNT'}
 $expected=@{}
 $expected[$adminSid]=[int][Security.AccessControl.FileSystemRights]::FullControl
 $expected[$systemSid]=[int][Security.AccessControl.FileSystemRights]::FullControl
 $expected[$serviceSid]=([int][Security.AccessControl.FileSystemRights]::ReadAndExecute -bor [int][Security.AccessControl.FileSystemRights]::Synchronize)
 $inherit=if($directory){[Security.AccessControl.InheritanceFlags]'ContainerInherit,ObjectInherit'}else{[Security.AccessControl.InheritanceFlags]::None}
 foreach($ace in $rules){
  $sid=$ace.IdentityReference.Value
  if(-not $expected.ContainsKey($sid) -or $ace.IsInherited -or
     $ace.AccessControlType -ne [Security.AccessControl.AccessControlType]::Allow -or
     $ace.InheritanceFlags -ne $inherit -or
     $ace.PropagationFlags -ne [Security.AccessControl.PropagationFlags]::None -or
     [int]$ace.FileSystemRights -ne $expected[$sid]){Stop-Unsafe 'ACL_RIGHTS'}
  $expected.Remove($sid)
 }
 if($expected.Count){Stop-Unsafe 'ACL_MISSING'}
}
function Assert-HostTree([string]$dir,$map,[bool]$checkAcl){
 Assert-PlainPath $dir $true
 if($checkAcl){Assert-Acl $dir $true}
 $items=@(Get-ChildItem -LiteralPath $dir -Force -ErrorAction Stop)
 if($items.Count -ne $map.Count){Stop-Unsafe 'HOST_TREE_COUNT'}
 foreach($f in $items){
  if($f.PSIsContainer -or ($f.Attributes -band [IO.FileAttributes]::ReparsePoint) -or
     -not $map.ContainsKey($f.Name)){Stop-Unsafe 'UNRECOGNIZED_HOST_FILE'}
  $m=$map[$f.Name]
  if($f.Length -ne [long]$m.length -or (Sha-File $f.FullName) -cne [string]$m.sha256){Stop-Unsafe 'HOST_TREE_DIGEST'}
  if($checkAcl){Assert-Acl $f.FullName $false}
 }
}
function Assert-ServiceStopped {
 $svc=Get-CimInstance Win32_Service -Filter "Name='AzIdentResearch'" -ErrorAction Stop
 if($null -eq $svc -or $svc.State -cne 'Stopped' -or $svc.StartMode -cne 'Manual' -or
    $svc.StartName -cne 'NT SERVICE\AzIdentResearch' -or
    ($svc.PathName.Trim('"') -ine (Join-Path $hostDir 'AzIdentResearchHost.exe'))){Stop-Unsafe 'SERVICE_NOT_PINNED_STOPPED'}
 foreach($name in @('AzIdentResearchHost.exe','tunnel-client.exe','AzIdentResearch.exe')){
  if(@(Get-CimInstance Win32_Process -Filter "Name='$name'" -ErrorAction Stop).Count){Stop-Unsafe 'COMPONENT_PROCESS_RUNNING'}
 }
}
function Assert-HostMachine {
 if($env:COMPUTERNAME -cne 'EX-18-4' -or
    [Environment]::OSVersion.Platform -ne [PlatformID]::Win32NT -or
    -not [Environment]::Is64BitOperatingSystem){Stop-Unsafe 'EX18_4_ONLY'}
 $id=[Security.Principal.WindowsIdentity]::GetCurrent()
 if(-not ([Security.Principal.WindowsPrincipal]::new($id)).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)){Stop-Unsafe 'ADMIN_REQUIRED'}
 $drive=[IO.DriveInfo]::new([IO.Path]::GetPathRoot($root))
 if($drive.DriveType -ne [IO.DriveType]::Fixed -or $drive.DriveFormat -cne 'NTFS'){Stop-Unsafe 'LOCAL_NTFS_REQUIRED'}
 Assert-PlainPath $root $true
 Assert-PlainPath $app $true
 $sidLines=(& "$env:SystemRoot\System32\sc.exe" showsid AzIdentResearch 2>&1) -join ' '
 if($LASTEXITCODE -ne 0){Stop-Unsafe 'SCM_SID'}
 $sid=[regex]::Match($sidLines,'S-1-5-80-(?:\d+-){4}\d+')
 if(-not $sid.Success){Stop-Unsafe 'SCM_SID'}
 $script:serviceSid=$sid.Value
 Assert-Acl $app $true
 Assert-ServiceStopped
}
function Assert-Provisioned {
 foreach($p in @((Join-Path $root 'install-intent.json'),(Join-Path $root 'source-only-installation.json'))){
  Assert-PlainPath $p $false
  Assert-Acl $p $false
 }
 $install=Get-Content -LiteralPath (Join-Path $root 'install-intent.json') -Raw -Encoding UTF8 | ConvertFrom-Json
 $marker=Get-Content -LiteralPath (Join-Path $root 'source-only-installation.json') -Raw -Encoding UTF8 | ConvertFrom-Json
 if($install.package_sha256 -cne $oldZipSha -or
    $marker.package_sha256 -cne $oldZipSha -or
    $marker.migrated_from_sha256 -cne '05bdf444266d3941c5a6f88ba9a61366eae369f0e3e2197c46c3fdd9d2a424fb' -or
    $marker.service -cne 'AzIdentResearch' -or
    $marker.source_only -cne $true){Stop-Unsafe 'INSTALL_PROVENANCE'}
 $oldBackup=$root+'-ident006d-old-backup'
 Assert-PlainPath $oldBackup $true
}
function Secret-Snapshot {
 $digest=[ordered]@{}
 foreach($n in $secretNames){
  $p=Join-Path $app $n
  Assert-PlainPath $p $false
  Assert-Acl $p $false
  $digest[$n]=Sha-File $p
 }
 return $digest
}
function Assert-Secrets($snapshot){
 $now=Secret-Snapshot
 foreach($n in $secretNames){
  $expected=if($snapshot -is [System.Collections.IDictionary]){$snapshot[$n]}else{$snapshot.PSObject.Properties[$n].Value}
  if($now[$n] -cne $expected){Stop-Unsafe 'PROVISIONED_FILE_CHANGED'}
 }
}
function Assert-NewPathsAbsent {
 foreach($p in @($stage,$backup,$intent,$complete)){
  if(Test-Path -LiteralPath $p){Stop-Unsafe 'UPGRADE_ALREADY_PREPARED'}
 }
}
function Write-Record([string]$path,$data){
 if(Test-Path -LiteralPath $path){Stop-Unsafe 'JOURNAL_EXISTS'}
 $bytes=[Text.UTF8Encoding]::new($false).GetBytes((ConvertTo-Json -InputObject $data -Depth 7))
 $s=[IO.FileStream]::new($path,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write,[IO.FileShare]::None)
 try{$s.Write($bytes,0,$bytes.Length);$s.Flush($true)}finally{$s.Dispose()}
 Set-Acl -LiteralPath $path -AclObject (Get-Acl -LiteralPath (Join-Path $root 'source-only-installation.json'))
 Assert-Acl $path $false
}
function Read-Record([string]$path){
 Assert-PlainPath $path $false
 Assert-Acl $path $false
 $j=Get-Content -LiteralPath $path -Raw -Encoding UTF8 | ConvertFrom-Json
 if($j.schema -ne 1 -or $j.old_zip -cne $oldZipSha -or $j.new_zip -cne $newZipSha -or
    $j.old_commit -cne $oldCommit -or $j.new_commit -cne $newCommit -or $null -eq $j.secrets){Stop-Unsafe 'UPGRADE_JOURNAL'}
 return $j
}
function Stage-NewHost($new,$oldMap,$newMap){
 [IO.Directory]::CreateDirectory($stage) | Out-Null
 Set-Acl -LiteralPath $stage -AclObject (Get-Acl -LiteralPath $hostDir)
 Assert-Acl $stage $true
 foreach($f in @($newMap.Keys | Sort-Object)){
  $from=$new.archive.GetEntry('payload/host/'+$f)
  if($null -eq $from){Stop-Unsafe 'NEW_ENTRY_MISSING'}
  $target=Join-Path $stage $f
  $inputStream=$from.Open()
  try{
   $output=[IO.FileStream]::new($target,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write,[IO.FileShare]::None)
   try{$inputStream.CopyTo($output);$output.Flush($true)}finally{$output.Dispose()}
  }finally{$inputStream.Dispose()}
  Set-Acl -LiteralPath $target -AclObject (Get-Acl -LiteralPath (Join-Path $hostDir $f))
  Assert-Acl $target $false
 }
 Assert-HostTree $stage $newMap $true
 $exe=Join-Path $stage 'AzIdentResearchHost.exe'
 & $exe --self-test
 if($LASTEXITCODE -ne 0){Stop-Unsafe 'STAGED_HOST_SELFTEST'}
}
function Move-Exact([string]$source,[string]$destination){
 Assert-PlainPath $source $true
 if(Test-Path -LiteralPath $destination){Stop-Unsafe 'MOVE_DESTINATION_EXISTS'}
 if([IO.Path]::GetDirectoryName($source) -cne [IO.Path]::GetDirectoryName($destination)){Stop-Unsafe 'CROSS_PARENT_MOVE'}
 [IO.Directory]::Move($source,$destination)
}
function Assert-Intent($old,$new){
 $j=Read-Record $intent
 Assert-Secrets $j.secrets
 return $j
}
function Invoke-Source {
 Assert-HostMachine
 $old=$null;$new=$null
 try{
  $old=Get-Zip $OldPackage $oldZipSha $oldCommit $oldTree
  $new=Get-Zip $NewPackage $newZipSha $newCommit $newTree
  Assert-BundleDelta $old $new
  $oldMap=Host-Map $old
  $newMap=Host-Map $new
  Assert-Provisioned
  Assert-ServiceStopped
  if($Mode -in @('Preflight','Apply')){
   Assert-NewPathsAbsent
   Assert-HostTree $hostDir $oldMap $true
   & (Join-Path $hostDir 'AzIdentResearchHost.exe') --verify-layout
   if($LASTEXITCODE -ne 0){Stop-Unsafe 'EXISTING_HOST_LAYOUT'}
   $secrets=Secret-Snapshot
   if($Mode -eq 'Preflight'){
    Write-Host 'HOST_UPGRADE_PREFLIGHT=PASS; INSTALLED_UNMODIFIED=YES; SERVICE=STOPPED; SECRETS=PROTECTED; SQL=NONE; TUNNEL=NONE'
    return
   }
   if($ApprovalPhrase -cne 'AZ-IDENT-EX18-4-HOST-ONLY-AUDITED-UPGRADE'){Stop-Unsafe 'APPLY_NOT_AUTHORIZED'}
   Stage-NewHost $new $oldMap $newMap
   Assert-ServiceStopped
   Assert-Secrets $secrets
   $record=[ordered]@{schema=1;old_zip=$oldZipSha;new_zip=$newZipSha;old_commit=$oldCommit;new_commit=$newCommit;secrets=$secrets}
   Write-Record $intent $record
   Assert-HostTree $hostDir $oldMap $true
   Move-Exact $hostDir $backup
   Move-Exact $stage $hostDir
   Assert-ServiceStopped
   Assert-HostTree $backup $oldMap $true
   Assert-HostTree $hostDir $newMap $true
   Assert-Secrets $secrets
   & (Join-Path $hostDir 'AzIdentResearchHost.exe') --verify-layout
   if($LASTEXITCODE -ne 0){Stop-Unsafe 'NEW_HOST_LAYOUT'}
   Write-Record $complete $record
   Write-Host 'HOST_UPGRADE=PASS; OLD_HOST=RETAINED; SECRETS=UNCHANGED; SERVICE=STOPPED; SQL=NONE; TUNNEL=NONE'
   return
  }
  $j=Assert-Intent $old $new
  if($Mode -eq 'Verify'){
   if(Test-Path -LiteralPath $stage){Stop-Unsafe 'STAGE_CONFLICT'}
   $null=Read-Record $complete
   Assert-HostTree $hostDir $newMap $true
   Assert-HostTree $backup $oldMap $true
   Assert-Secrets $j.secrets
   & (Join-Path $hostDir 'AzIdentResearchHost.exe') --verify-layout
   if($LASTEXITCODE -ne 0){Stop-Unsafe 'NEW_HOST_LAYOUT'}
   Assert-ServiceStopped
   Write-Host 'HOST_UPGRADE_VERIFY=PASS; OLD_HOST=RETAINED; SECRETS=UNCHANGED; SERVICE=STOPPED'
   return
  }
  if($Mode -eq 'Rollback' -or $Mode -eq 'Recover'){
   $phrase=if($Mode -eq 'Rollback'){'AZ-IDENT-EX18-4-HOST-ROLLBACK-AUDITED'}else{'AZ-IDENT-EX18-4-HOST-RECOVER-AUDITED'}
   if($ApprovalPhrase -cne $phrase){Stop-Unsafe 'RECOVERY_NOT_AUTHORIZED'}
   if(Test-Path -LiteralPath $stage){Stop-Unsafe 'STAGE_CONFLICT'}
   Assert-HostTree $backup $oldMap $true
   if(Test-Path -LiteralPath $hostDir){
    Assert-HostTree $hostDir $newMap $true
    Move-Exact $hostDir $stage
   }elseif($Mode -ne 'Recover'){Stop-Unsafe 'HOST_MISSING'}
   Assert-ServiceStopped
   Assert-Secrets $j.secrets
   Move-Exact $backup $hostDir
   Assert-HostTree $hostDir $oldMap $true
   Assert-Secrets $j.secrets
   & (Join-Path $hostDir 'AzIdentResearchHost.exe') --verify-layout
   if($LASTEXITCODE -ne 0){Stop-Unsafe 'RESTORED_HOST_LAYOUT'}
   Write-Host 'HOST_UPGRADE_RESTORED=PASS; OLD_HOST=ACTIVE; NEW_HOST=RETAINED; SECRETS=UNCHANGED; SERVICE=STOPPED'
   return
  }
 }finally{Close-Zip $new;Close-Zip $old}
}
function Invoke-CISynthetic {
 if($env:GITHUB_ACTIONS -cne 'true' -or -not $env:RUNNER_TEMP -or
    [Environment]::OSVersion.Platform -ne [PlatformID]::Win32NT){Stop-Unsafe 'CI_ONLY'}
 $base=Join-Path $env:RUNNER_TEMP ('ident006d-upgrade-ci-'+[Guid]::NewGuid().ToString('N'))
 [IO.Directory]::CreateDirectory($base) | Out-Null
 try{
  $olddir=Join-Path $base 'host'
  $stagedir=Join-Path $base 'host-stage'
  $bakdir=Join-Path $base 'host-backup'
  [IO.Directory]::CreateDirectory($olddir) | Out-Null
  [IO.Directory]::CreateDirectory($stagedir) | Out-Null
  $p='AzIdentResearchHost.dll'
  [IO.File]::WriteAllText((Join-Path $olddir $p),'old-binary')
  [IO.File]::WriteAllText((Join-Path $stagedir $p),'new-binary')
  $sentinel=Join-Path $base 'sql.dpapi'
  [IO.File]::WriteAllText($sentinel,'synthetic-ciphertext')
  $before=Sha-File $sentinel
  $mk={param($dir,$name) $f=Join-Path $dir $name; return @{length=(Get-Item $f).Length;sha256=(Sha-File $f)}}
  $oldmap=@{$p=(& $mk $olddir $p)}
  $newmap=@{$p=(& $mk $stagedir $p)}
  Assert-HostTree $olddir $oldmap $false
  Assert-HostTree $stagedir $newmap $false
  Move-Exact $olddir $bakdir
  Move-Exact $stagedir $olddir
  Assert-HostTree $olddir $newmap $false
  Assert-HostTree $bakdir $oldmap $false
  if((Sha-File $sentinel) -cne $before){Stop-Unsafe 'CI_SECRET_DRIFT'}
  Move-Exact $olddir $stagedir
  Move-Exact $bakdir $olddir
  Assert-HostTree $olddir $oldmap $false
  $failed=$false
  [IO.File]::WriteAllText((Join-Path $olddir $p),'corrupt')
  try{Assert-HostTree $olddir $oldmap $false}catch{$failed=$true}
  if(-not $failed){Stop-Unsafe 'CI_TAMPER_ACCEPTED'}
  $failed=$false
  try{Move-Exact $stagedir $olddir}catch{$failed=$true}
  if(-not $failed){Stop-Unsafe 'CI_OVERWRITE_ACCEPTED'}
  if((Sha-File $sentinel) -cne $before){Stop-Unsafe 'CI_SECRET_DRIFT'}
  Write-Host 'HOST_UPGRADE_CI=PASS; DIRECTORY_SWAP=PASS; ROLLBACK=PASS; TAMPER=STOP; OVERWRITE=STOP; SECRETS=UNCHANGED; SERVICE=NONE; IDENT=NONE; SQL=NONE; TUNNEL=NONE'
 }finally{
  if($base.StartsWith([IO.Path]::GetFullPath($env:RUNNER_TEMP).TrimEnd('\')+'\',[StringComparison]::OrdinalIgnoreCase)){
   Remove-Item -LiteralPath $base -Recurse -Force -ErrorAction SilentlyContinue
  }
 }
}
if($Mode -eq 'CISynthetic'){Invoke-CISynthetic}
else{Invoke-Source}
