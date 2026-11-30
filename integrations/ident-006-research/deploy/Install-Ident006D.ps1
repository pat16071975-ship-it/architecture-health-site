# IDENT-006D SOURCE-ONLY installer candidate, NOT approved for deployment.
# No source IDENT settings, records, databases, or SQL permissions are modified.
# Windows PowerShell 5.1 and PowerShell 7.x: no .NET Core-only Path APIs.
[CmdletBinding()]
param(
 [ValidateSet('CIMigration','Preflight','CIInspect','CISafety','Apply','Recover','Verify','Rollback','MigrationPreflight','MigratePartial','MigrationRecover','MigrationRollback','MigrationVerify')]
 [string]$Mode='Preflight',
 [string]$Package,
 [string]$ExpectedPackageSha256,
 [string]$ApprovalPhrase,
 [string]$OldPackage,
 [string]$ExpectedOldPackageSha256,
 [string]$ExpectedNewBundleCommit
)
Set-StrictMode -Version Latest
$ErrorActionPreference='Stop'
$serviceName='AzIdentResearch'
$baseline='e0bc255f57aeb4346a14b749f27d8dcbab985b27'
$baselineTree='78261cfca54cd0ae43539ec5d8accb7c0287eaad'
$root=Join-Path ([Environment]::GetFolderPath('ProgramFiles')) 'AZ-IDENT-RESEARCH'
$app=Join-Path $root 'app'
$state=Join-Path $root 'state'
$intent=Join-Path $root 'install-intent.json'
$marker=Join-Path $root 'source-only-installation.json'
$migrationStage=$root+'-ident006d-stage'
$migrationBackup=$root+'-ident006d-old-backup'
$adminSid=[Security.Principal.SecurityIdentifier]::new('S-1-5-32-544')
$systemSid=[Security.Principal.SecurityIdentifier]::new('S-1-5-18')
$serviceSid=$null

function Assert-Host([bool]$requireAdmin) {
 if ($env:COMPUTERNAME -cne 'EX-18-4') {throw 'WRONG_COMPUTER'}
 if ([Environment]::OSVersion.Platform -ne [PlatformID]::Win32NT -or -not [Environment]::Is64BitOperatingSystem) {throw 'WINDOWS_X64_REQUIRED'}
 $drive=[IO.DriveInfo]::new([IO.Path]::GetPathRoot($root))
 if($drive.DriveType -ne [IO.DriveType]::Fixed -or $drive.DriveFormat -cne 'NTFS'){throw 'LOCAL_NTFS_REQUIRED'}
 if($requireAdmin){
  $ident=[Security.Principal.WindowsIdentity]::GetCurrent()
  if(-not ([Security.Principal.WindowsPrincipal]::new($ident)).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)){throw 'ADMIN_REQUIRED'}
 }
}
function Assert-PlainPath([string]$p) {
 if([string]::IsNullOrWhiteSpace($p) -or $p -cnotmatch '^[A-Za-z]:\\' -or
    -not [string]::Equals([IO.Path]::GetFullPath($p),$p,[StringComparison]::OrdinalIgnoreCase)){
   throw 'CANONICAL_ABSOLUTE_LOCAL_PATH_REQUIRED'
 }
}
function Get-RelativeSafe([string]$base,[string]$full) {
 $basePath=[IO.Path]::GetFullPath($base).TrimEnd([char]'\')+'\'
 $fullPath=[IO.Path]::GetFullPath($full)
 if(-not $fullPath.StartsWith($basePath,[StringComparison]::OrdinalIgnoreCase)){throw 'PATH_OUTSIDE_ALLOWED_ROOT'}
 return $fullPath.Substring($basePath.Length).Replace('\','/')
}
function Assert-Ordinary([string]$path,[bool]$isDirectory) {
 $info=Get-Item -LiteralPath $path -Force -ErrorAction Stop
 if(($info.Attributes -band [IO.FileAttributes]::ReparsePoint) -or
    ([bool]$info.PSIsContainer -ne $isDirectory)){throw 'NONORDINARY_PATH'}
 return $info
}
function Inspect-Package([string]$archivePath,[string]$sha) {
 if($sha -cnotmatch '^[a-f0-9]{64}$'){throw 'EXPECTED_SHA256_REQUIRED'}
 Assert-PlainPath $archivePath
 $item=Assert-Ordinary $archivePath $false
 if($item.Length -lt 1000 -or $item.Length -gt 700MB){throw 'PACKAGE_SIZE_INVALID'}
 if((Get-FileHash -LiteralPath $archivePath -Algorithm SHA256).Hash.ToLowerInvariant() -cne $sha){throw 'PACKAGE_SHA256_MISMATCH'}
 $temp=Join-Path $env:TEMP ('ident006d-package-'+[Guid]::NewGuid().ToString('N'))
 New-Item -ItemType Directory -Path $temp | Out-Null
 try {
  Add-Type -AssemblyName System.IO.Compression
  Add-Type -AssemblyName System.IO.Compression.FileSystem
  $zip=[IO.Compression.ZipFile]::OpenRead($archivePath)
  try {
   $seen=[Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
   [long]$total=0
   foreach($entry in $zip.Entries){
    $name=$entry.FullName.Replace('\','/')
    if($name.StartsWith('/') -or $name.Contains('..') -or $name.Contains(':') -or $name -match '[\x00-\x1f]' -or
       $name -notmatch '^(payload|tools|manifest\.json)(/|$)' -or -not $seen.Add($name)){throw 'UNSAFE_ZIP_ENTRY'}
    $total += $entry.Length
    if($entry.Length -gt 250MB -or $total -gt 650MB){throw 'ZIP_EXPANSION_LIMIT'}
   }
  }finally{$zip.Dispose()}
  [IO.Compression.ZipFile]::ExtractToDirectory($archivePath,$temp)
  $manifestPath=Join-Path $temp 'manifest.json'
  $manifest=Get-Content -LiteralPath $manifestPath -Raw -Encoding UTF8 | ConvertFrom-Json
  if($manifest.source_commit -cne $baseline -or $manifest.source_tree -cne $baselineTree -or
     $manifest.platform -cne 'win-x64' -or $manifest.mode -cne 'SOURCE_ONLY_CANDIDATE' -or
     $manifest.installation -cne 'NOT_EXECUTED' -or $manifest.real_ident -cne 'NONE'){throw 'MANIFEST_BASELINE'}
  $files=@($manifest.files)
  if($files.Count -lt 3 -or $files.Count -gt 1500){throw 'MANIFEST_COUNT'}
  $listed=[Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
  foreach($file in $files){
   $relative=[string]$file.path
   if($relative -cnotmatch '^(payload|tools)/[a-zA-Z0-9._/-]+$' -or
      $relative.Contains('..') -or -not $listed.Add($relative)){throw 'MANIFEST_PATH'}
   $path=Join-Path $temp ($relative.Replace('/',[IO.Path]::DirectorySeparatorChar))
   $found=Assert-Ordinary $path $false
   if($found.Length -ne [long]$file.length -or
      (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLowerInvariant() -cne [string]$file.sha256){throw 'MANIFEST_FILE_MISMATCH'}
  }
  $actual=@(Get-ChildItem -LiteralPath @((Join-Path $temp 'payload'),(Join-Path $temp 'tools')) -Recurse -File)
  if($actual.Count -ne $files.Count){throw 'MANIFEST_COUNT_MISMATCH'}
  foreach($file in $actual){
   $rel=Get-RelativeSafe $temp $file.FullName
   if(-not $listed.Contains($rel)){throw 'UNLISTED_FILE'}
  }
  foreach($required in @('payload/bridge/AzIdentResearch.exe','payload/host/AzIdentResearchHost.exe',
      'payload/tunnel/tunnel-client.exe','tools/Install-Ident006D.ps1')){
   if(-not $listed.Contains($required)){throw 'REQUIRED_COMPONENT_MISSING'}
  }
  return @{temp=$temp;sha=$sha;manifest=$manifest}
 }catch{
  Remove-Item -LiteralPath $temp -Recurse -Force -ErrorAction SilentlyContinue
  throw
 }
}
function Invoke-ScExe([string[]]$arguments) {
 $result=& "$env:SystemRoot\System32\sc.exe" @arguments 2>&1
 if($LASTEXITCODE -ne 0){throw "WINDOWS_SCM_ERROR_$LASTEXITCODE"}
 return $result
}
function Get-ServiceSid {
 $lines=Invoke-ScExe -arguments @('showsid',$serviceName)
 $match=[regex]::Match(($lines -join ' '),'S-1-5-80-(?:\d+-){4}\d+')
 if(-not $match.Success){throw 'SERVICE_SID_PREFLIGHT_FAILED'}
 return ([Security.Principal.SecurityIdentifier]::new($match.Value))
}
function Set-ProtectedAcl([string]$path,[Security.Principal.SecurityIdentifier]$sid,
                          [bool]$directory,[bool]$writeService) {
 if($directory){
  $acl=[Security.AccessControl.DirectorySecurity]::new()
  $inherit=[Security.AccessControl.InheritanceFlags]'ContainerInherit, ObjectInherit'
 }else{
  $acl=[Security.AccessControl.FileSecurity]::new()
  $inherit=[Security.AccessControl.InheritanceFlags]::None
 }
 $acl.SetAccessRuleProtection($true,$false)
 $acl.SetOwner($adminSid)
 $svcRights=if($writeService){[Security.AccessControl.FileSystemRights]::Modify}else{[Security.AccessControl.FileSystemRights]::ReadAndExecute}
 $rules=@(
  @{sid=$adminSid;rights=[Security.AccessControl.FileSystemRights]::FullControl},
  @{sid=$systemSid;rights=[Security.AccessControl.FileSystemRights]::FullControl},
  @{sid=$sid;rights=$svcRights}
 )
 foreach($rule in $rules){
  $ace=[Security.AccessControl.FileSystemAccessRule]::new(
   $rule.sid,$rule.rights,$inherit,[Security.AccessControl.PropagationFlags]::None,
   [Security.AccessControl.AccessControlType]::Allow)
  $acl.AddAccessRule($ace)
 }
 Set-Acl -LiteralPath $path -AclObject $acl
}
function Assert-ProtectedAcl([string]$path,[bool]$directory,[bool]$serviceWrite) {
 if($null -eq $serviceSid){throw 'SERVICE_SID_NOT_LOADED'}
 $null=Assert-Ordinary $path $directory
 $acl=Get-Acl -LiteralPath $path
 if(-not $acl.AreAccessRulesProtected -or
    $acl.GetOwner([Security.Principal.SecurityIdentifier]).Value -cne $adminSid.Value){throw 'ACL_PROTECTION_FAILED'}
 $rules=@($acl.GetAccessRules($true,$false,[Security.Principal.SecurityIdentifier]))
 if($rules.Count -ne 3){throw 'ACL_EXACT_PRINCIPALS_REQUIRED'}
 $inherit=if($directory){[Security.AccessControl.InheritanceFlags]'ContainerInherit, ObjectInherit'}else{[Security.AccessControl.InheritanceFlags]::None}
 $svcRights=if($serviceWrite){[Security.AccessControl.FileSystemRights]::Modify}else{[Security.AccessControl.FileSystemRights]::ReadAndExecute}
 $expected=@{}
 $expected[$adminSid.Value]=[int][Security.AccessControl.FileSystemRights]::FullControl
 $expected[$systemSid.Value]=[int][Security.AccessControl.FileSystemRights]::FullControl
 # Windows adds Synchronize to Allow entries created by FileSystemAccessRule.
 $expected[$serviceSid.Value]=([int]$svcRights -bor [int][Security.AccessControl.FileSystemRights]::Synchronize)
 $found=[Collections.Generic.HashSet[string]]::new([StringComparer]::Ordinal)
 foreach($rule in $rules){
  $sid=$rule.IdentityReference.Value
  if(-not $expected.ContainsKey($sid) -or -not $found.Add($sid) -or
     $rule.AccessControlType -ne [Security.AccessControl.AccessControlType]::Allow -or
     $rule.IsInherited -or $rule.InheritanceFlags -ne $inherit -or
     $rule.PropagationFlags -ne [Security.AccessControl.PropagationFlags]::None -or
     [int]$rule.FileSystemRights -ne [int]$expected[$sid]){throw 'ACL_EXACT_RIGHTS_REQUIRED'}
 }
 if($found.Count -ne 3){throw 'ACL_EXACT_RIGHTS_REQUIRED'}
}
function Invoke-AclPreflight {
 $script:serviceSid=Get-ServiceSid
 $probe=Join-Path $env:TEMP ('ident006d-acl-'+[Guid]::NewGuid().ToString('N'))
 $probeFile=Join-Path $probe 'probe.dat'
 New-Item -ItemType Directory -Path $probe | Out-Null
 try{
  [IO.File]::WriteAllText($probeFile,'acl-probe')
  Set-ProtectedAcl $probe $serviceSid $true $false
  Set-ProtectedAcl $probeFile $serviceSid $false $false
  Assert-ProtectedAcl $probe $true $false
  Assert-ProtectedAcl $probeFile $false $false
 }finally{
  if(Test-Path -LiteralPath $probeFile){Remove-Item -LiteralPath $probeFile -Force}
  if(Test-Path -LiteralPath $probe){Remove-Item -LiteralPath $probe -Force}
 }
 Write-Host 'ACL_PREFLIGHT=PASS; TARGET_NOT_MODIFIED=YES'
}
function Get-ManagedMap($manifest) {
 $map=@{}
 foreach($file in @($manifest.files)){
  $rel=[string]$file.path
  if($rel -match '^payload/(bridge|host|tunnel)/(.+)$'){
   $dest='app/'+$rel.Substring(8)
   if($map.ContainsKey($dest)){throw 'DUPLICATE_INSTALL_TARGET'}
   $map[$dest]=@{source=$rel;length=[long]$file.length;sha=[string]$file.sha256}
  }elseif($rel -notmatch '^tools/'){throw 'UNEXPECTED_INSTALL_SOURCE'}
 }
 if(-not $map.ContainsKey('app/bridge/AzIdentResearch.exe') -or
    -not $map.ContainsKey('app/host/AzIdentResearchHost.exe') -or
    -not $map.ContainsKey('app/tunnel/tunnel-client.exe')){throw 'INSTALL_COMPONENTS_MISSING'}
 return ,$map
}
function Get-ExpectedDirs($map) {
 $dirs=[Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
 foreach($dir in @('app','state','app/bridge','app/host','app/tunnel')){$null=$dirs.Add($dir)}
 foreach($path in $map.Keys){
  $rel=[string]$path
  while($rel.Contains('/')){
   $rel=$rel.Substring(0,$rel.LastIndexOf('/'))
   $null=$dirs.Add($rel)
  }
 }
 return ,$dirs
}
function Get-TargetPath([string]$base,[string]$relative){
 if($relative -cnotmatch '^[A-Za-z0-9._/-]+$' -or $relative.Contains('..')){throw 'TARGET_RELATIVE_PATH'}
 return (Join-Path $base $relative.Replace('/',[IO.Path]::DirectorySeparatorChar))
}
function Assert-PayloadDigest([string]$path,$expected,[string]$reason){
 $file=Assert-Ordinary $path $false
 if($file.Length -ne [long]$expected.length -or
    (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLowerInvariant() -cne [string]$expected.sha){throw $reason}
}
function Assert-ManagedTree([string]$base,$manifest,[bool]$allowPartial){
 $map=Get-ManagedMap $manifest
 $dirs=Get-ExpectedDirs $map
 $parts=@{}
 foreach($rel in $map.Keys){$parts[$rel+'.ident006d-part']=$map[$rel]}
 $queue=[Collections.Generic.Queue[string]]::new()
 $queue.Enqueue($base)
 while($queue.Count -gt 0){
  $dir=$queue.Dequeue()
  $null=Assert-Ordinary $dir $true
  foreach($item in @(Get-ChildItem -LiteralPath $dir -Force)){
   if($item.Attributes -band [IO.FileAttributes]::ReparsePoint){throw 'REPARSE_IN_INSTALL_TREE'}
   $rel=Get-RelativeSafe $base $item.FullName
   if($item.PSIsContainer){
    if(-not $dirs.Contains($rel)){throw 'UNRECOGNIZED_INSTALL_DIRECTORY'}
    $queue.Enqueue($item.FullName)
   }else{
    if($map.ContainsKey($rel)){
     $expected=$map[$rel]
     Assert-PayloadDigest $item.FullName $expected 'MODIFIED_INSTALLED_FILE'
    }elseif($parts.ContainsKey($rel) -and $allowPartial){
     # Filename alone is never provenance. Unknown/partial bytes must survive rollback.
     Assert-PayloadDigest $item.FullName $parts[$rel] 'UNOWNED_PARTIAL_CONTENT'
    }elseif($rel -notin @('install-intent.json','source-only-installation.json')){
     throw 'UNRECOGNIZED_INSTALL_FILE'
    }
   }
  }
 }
 return ,$map
}
function Assert-ExistingAclTree([string]$base,$manifest){
 $map=Get-ManagedMap $manifest
 $null=Assert-ManagedTree $base $manifest $true
 Assert-ProtectedAcl $base $true $false
 foreach($rel in (Get-ExpectedDirs $map)){
  $p=Get-TargetPath $base $rel
  if(Test-Path -LiteralPath $p){Assert-ProtectedAcl $p $true ($rel -ceq 'state')}
 }
 foreach($rel in $map.Keys){
  $target=Get-TargetPath $base $rel
  foreach($p in @($target,($target+'.ident006d-part'))){
   if(Test-Path -LiteralPath $p){Assert-ProtectedAcl $p $false $false}
  }
 }
 foreach($rel in @('install-intent.json','source-only-installation.json')){
  $p=Join-Path $base $rel
  if(Test-Path -LiteralPath $p){Assert-ProtectedAcl $p $false $false}
 }
}
function Assert-CompleteTree([string]$base,$manifest){
 $map=Get-ManagedMap $manifest
 $null=Assert-ManagedTree $base $manifest $false
 foreach($rel in (Get-ExpectedDirs $map)){
  if(-not (Test-Path -LiteralPath (Get-TargetPath $base $rel))){throw 'MISSING_INSTALL_DIRECTORY'}
 }
 foreach($rel in $map.Keys){
  $path=Get-TargetPath $base $rel
  if(-not (Test-Path -LiteralPath $path)){throw 'MISSING_INSTALLED_FILE'}
  Assert-PayloadDigest $path $map[$rel] 'MODIFIED_INSTALLED_FILE'
 }
 Assert-ExistingAclTree $base $manifest
}
function Assert-Journal([string]$sha,[bool]$allowMissing) {
 if(-not (Test-Path -LiteralPath $intent)){
  if($allowMissing){return $false}
  throw 'INSTALL_INTENT_MISSING'
 }
 $null=Assert-Ordinary $intent $false
 try{$j=Get-Content -LiteralPath $intent -Raw -Encoding UTF8 | ConvertFrom-Json -ErrorAction Stop}catch{throw 'INSTALL_INTENT_CORRUPT'}
 if($null -eq $j){throw 'INSTALL_INTENT_CORRUPT'}
 if($j.schema -ne 1 -or $j.source_commit -cne $baseline -or $j.package_sha256 -cne $sha -or
    $j.operation -cne 'EX18_4_SOURCE_ONLY_INSTALL'){throw 'INSTALL_INTENT_MISMATCH'}
 return $true
}
function Assert-Marker([string]$sha,[bool]$allowMissing) {
 if(-not (Test-Path -LiteralPath $marker)){
  if($allowMissing){return $false}
  throw 'FINAL_MARKER_MISSING'
 }
 $null=Assert-Ordinary $marker $false
 try{$m=Get-Content -LiteralPath $marker -Raw -Encoding UTF8 | ConvertFrom-Json -ErrorAction Stop}catch{throw 'FINAL_MARKER_CORRUPT'}
 if($null -eq $m){throw 'FINAL_MARKER_CORRUPT'}
 if($m.source_commit -cne $baseline -or $m.package_sha256 -cne $sha -or
    $m.service -cne $serviceName){throw 'FINAL_MARKER_MISMATCH'}
 return $true
}
function Assert-ServiceDescriptor($svc,[string]$expectedExe){
 if($null -eq $svc){throw 'SERVICE_MISSING'}
 $expectedQuoted='"'+$expectedExe+'"'
 if($svc.State -cne 'Stopped' -or
    -not ([string]::Equals($svc.PathName,$expectedQuoted,[StringComparison]::OrdinalIgnoreCase) -or
          [string]::Equals($svc.PathName,$expectedExe,[StringComparison]::OrdinalIgnoreCase)) -or
    -not [string]::Equals($svc.StartName,'NT SERVICE\AzIdentResearch',[StringComparison]::OrdinalIgnoreCase) -or
    $svc.StartMode -cne 'Manual'){throw 'FOREIGN_OR_RUNNING_SERVICE'}
}
function Assert-ServiceOwned([bool]$allowMissing) {
 $svc=Get-CimInstance Win32_Service -Filter "Name='AzIdentResearch'" -ErrorAction Stop
 if($null -eq $svc){
  if($allowMissing){return $false}
  throw 'SERVICE_MISSING'
 }
 Assert-ServiceDescriptor $svc (Join-Path $app 'host\AzIdentResearchHost.exe')
 return $true
}
function Ensure-ProtectedDir([string]$target,[bool]$writeService){
 if(Test-Path -LiteralPath $target){
  $null=Assert-Ordinary $target $true
 }else{
  New-Item -ItemType Directory -Path $target -ErrorAction Stop | Out-Null
 }
 Set-ProtectedAcl $target $serviceSid $true $writeService
 Assert-ProtectedAcl $target $true $writeService
}
function Write-PrivateJson([string]$target,$data){
 if(Test-Path -LiteralPath $target){throw 'METADATA_ALREADY_PRESENT'}
 $json=ConvertTo-Json -InputObject $data -Depth 6
 [IO.File]::WriteAllText($target,$json,[Text.UTF8Encoding]::new($false))
 Set-ProtectedAcl $target $serviceSid $false $false
 Assert-ProtectedAcl $target $false $false
}
function Copy-ManagedPayload($pkg,$map,[string]$targetRoot){
 $dirs=Get-ExpectedDirs $map
 foreach($rel in @($dirs | Sort-Object {($_ -split '/').Count},Length)){
  $folder=Get-TargetPath $targetRoot $rel
  Ensure-ProtectedDir $folder ($rel -ceq 'state')
 }
 foreach($rel in @($map.Keys | Sort-Object)){
  $info=$map[$rel]
  $target=Get-TargetPath $targetRoot $rel
  $partial=$target+'.ident006d-part'
  if(Test-Path -LiteralPath $target){
   Assert-PayloadDigest $target $info 'MODIFIED_INSTALLED_FILE'
   continue
  }
  if(Test-Path -LiteralPath $partial){
   # Only a complete, verified temporary copy may be adopted, never deleted.
   Assert-PayloadDigest $partial $info 'UNOWNED_PARTIAL_CONTENT'
   Move-Item -LiteralPath $partial -Destination $target -ErrorAction Stop
   Set-ProtectedAcl $target $serviceSid $false $false
   continue
  }
  $src=Get-TargetPath $pkg.temp $info.source
  Copy-Item -LiteralPath $src -Destination $partial -ErrorAction Stop
  Set-ProtectedAcl $partial $serviceSid $false $false
  $copy=Assert-Ordinary $partial $false
  if($copy.Length -ne $info.length -or
     (Get-FileHash -LiteralPath $partial -Algorithm SHA256).Hash.ToLowerInvariant() -cne $info.sha){throw 'FILE_COPY_SHA256_MISMATCH'}
  Move-Item -LiteralPath $partial -Destination $target -ErrorAction Stop
 }
}
function Complete-Installation($pkg,[bool]$resume){
 $sha=$pkg.sha
 $exists=Test-Path -LiteralPath $root
 if(-not $resume){
  if($exists -or (Assert-ServiceOwned $true)){throw 'EXISTING_INSTALLATION_NO_OVERWRITE'}
  Ensure-ProtectedDir $root $false
  $exists=$true
 }elseif(-not $exists){throw 'PARTIAL_INSTALLATION_NOT_FOUND'}
 if($resume){
  # Recovery only with a valid matching intent; corrupted and foreign journals
  # are preserved intact and never adopted, even if they are the only file.
  $null=Assert-Ordinary $root $true
  $null=Assert-Journal $sha $false
  if(Test-Path -LiteralPath $marker){
   $null=Assert-Marker $sha $false
   throw 'ALREADY_MARKED_INSTALLED'
  }
  Assert-ExistingAclTree $root $pkg.manifest
  # Foreign or running service stops recovery before ANY payload copy.
  $null=Assert-ServiceOwned $true
 }

 if(-not (Test-Path -LiteralPath $intent)){
  Write-PrivateJson $intent ([ordered]@{
   schema=1;operation='EX18_4_SOURCE_ONLY_INSTALL';source_commit=$baseline;package_sha256=$sha
  })
 }
 # All subsequent writes are confined to the known private tree. Every phase is resumable.
 Copy-ManagedPayload $pkg (Get-ManagedMap $pkg.manifest) $root
 # Nothing executes while any expected file is missing or any .part remains.
 Assert-CompleteTree $root $pkg.manifest
 $already=Assert-ServiceOwned $true
 if(-not $already){
  $exe=Join-Path $app 'host\AzIdentResearchHost.exe'
  Invoke-ScExe -arguments @('create',$serviceName,'binPath=',('"'+$exe+'"'),'type=','own',
    'start=','demand','obj=','NT SERVICE\AzIdentResearch') | Out-Null
 }
 Invoke-ScExe -arguments @('sidtype',$serviceName,'unrestricted') | Out-Null
 if(-not (Assert-ServiceOwned $false)){throw 'SERVICE_NOT_OWNED'}
 $hostExe=Join-Path $app 'host\AzIdentResearchHost.exe'
 & $hostExe '--verify-staging'
 if($LASTEXITCODE -ne 0){throw 'SERVICE_HOST_ACL_VERIFICATION'}
 Write-PrivateJson $marker ([ordered]@{
  source_commit=$baseline;package_sha256=$sha;service=$serviceName;source_only=$true;
  sql_provisioned=$false;tunnel_key_provisioned=$false
 })
 $null=Assert-Marker $sha $false
 Write-Host 'INSTALL_CANDIDATE_APPLY=PASS; SERVICE=STOPPED; SQL_CONNECTION=NONE; TUNNEL=NOT_STARTED'
}
# Windows PowerShell Remove-Item -Force is NOT a safe empty-only directory delete.
# The .NET nonrecursive primitive fails instead of prompting or deleting children.
function Remove-EmptyDirectory([string]$path){
 $null=Assert-Ordinary $path $true
 try{[IO.Directory]::Delete($path,$false)}
 catch [IO.IOException]{throw 'DIRECTORY_NOT_EMPTY_OR_IN_USE'}
}
# Terminal retry is possible even if the last intent was removed immediately
# before a crash. Only a protected, truly empty root with NO service qualifies.
function Complete-EmptyRollbackRoot([string]$base){
 if(-not [string]::Equals([IO.Path]::GetFullPath($base),
      [IO.Path]::GetFullPath($root),[StringComparison]::OrdinalIgnoreCase)){throw 'ROLLBACK_ROOT_SCOPE'}
 $null=Assert-Ordinary $base $true
 Assert-ProtectedAcl $base $true $false
 if(Test-Path -LiteralPath (Join-Path $base 'install-intent.json')){throw 'FINAL_INTENT_STILL_PRESENT'}
 if(Test-Path -LiteralPath (Join-Path $base 'source-only-installation.json')){throw 'FINAL_MARKER_STILL_PRESENT'}
 $svc=Get-CimInstance Win32_Service -Filter "Name='AzIdentResearch'" -ErrorAction Stop
 if($null -ne $svc){throw 'FINAL_SERVICE_STILL_PRESENT'}
 if(@(Get-ChildItem -LiteralPath $base -Force -ErrorAction Stop).Count -ne 0){
  throw 'UNPROVEN_TERMINAL_ROOT_NOT_EMPTY'
 }
 Remove-EmptyDirectory $base
}
function Rollback-KnownOnly($pkg){
 if(-not (Test-Path -LiteralPath $root)){throw 'INSTALL_NOT_FOUND'}
 $null=Assert-Ordinary $root $true
 # Crash after deleting the final journal: only the verifiably empty,
 # strongly ACL-protected root can be finalized. No foreign files touched.
 if(-not (Test-Path -LiteralPath $intent)){
  Complete-EmptyRollbackRoot $root
  Write-Host 'OWNED_EMPTY_ROOT_RETRY=PASS; IDENT=UNTOUCHED'
  return
 }
 $null=Assert-ManagedTree $root $pkg.manifest $true
 $null=Assert-Journal $pkg.sha $false
 $null=Assert-Marker $pkg.sha $true
 Assert-ExistingAclTree $root $pkg.manifest
 if(Assert-ServiceOwned $true){
  Invoke-ScExe -arguments @('delete',$serviceName) | Out-Null
  $gone=$false
  for($i=0;$i -lt 30;$i++){
   if($null -eq (Get-Service -Name $serviceName -ErrorAction SilentlyContinue)){$gone=$true;break}
   Start-Sleep -Seconds 1
  }
  if(-not $gone){throw 'SERVICE_DELETE_PENDING'}
 }
 $map=Get-ManagedMap $pkg.manifest
 foreach($rel in @($map.Keys | Sort-Object -Descending)){
  $target=Get-TargetPath $root $rel
  $partial=$target+'.ident006d-part'
  if(Test-Path -LiteralPath $target){
   Assert-PayloadDigest $target $map[$rel] 'MODIFIED_INSTALLED_FILE'
   Remove-Item -LiteralPath $target -Force -ErrorAction Stop
  }
  if(Test-Path -LiteralPath $partial){
   Assert-PayloadDigest $partial $map[$rel] 'UNOWNED_PARTIAL_CONTENT'
   Remove-Item -LiteralPath $partial -Force -ErrorAction Stop
  }
 }
 # Keep install-intent.json to permit safe retry after interrupted rollback.
 if(Test-Path -LiteralPath $marker){$null=Assert-Ordinary $marker $false;Remove-Item -LiteralPath $marker -Force -ErrorAction Stop}
 $dirs=Get-ExpectedDirs $map
 foreach($rel in @($dirs | Sort-Object {($_ -split '/').Count},Length -Descending)){
  $p=Get-TargetPath $root $rel
  if(Test-Path -LiteralPath $p){Remove-EmptyDirectory $p}
 }
 # Remove the journal only after every known payload directory is empty.
 if(Test-Path -LiteralPath $intent){$null=Assert-Ordinary $intent $false;Remove-Item -LiteralPath $intent -Force -ErrorAction Stop}
 # Final retry after intent loss is safe: never prompt or recursively delete.
 Complete-EmptyRollbackRoot $root
 Write-Host 'OWNED_FILES_ROLLBACK=PASS; ROOT_REMOVED_IF_EMPTY=YES; IDENT=UNTOUCHED'
}

# SOURCE-ONLY. A complete, byte-verified old partial installation is atomically
# moved to a sibling backup. Candidate files are staged separately and never
# overwrite old files. All failed candidates remain available for inspection.
function Assert-MigrationPair($old,$new,[string]$bundle){
 if($old.sha -cne '05bdf444266d3941c5a6f88ba9a61366eae369f0e3e2197c46c3fdd9d2a424fb' -or
    $old.manifest.bundle_commit -cne '7829b9021980ae3667750695f8fc0d53b20368f5'){throw 'OLD_PACKAGE_NOT_AUDITED'}
 if($new.sha -ceq $old.sha -or $bundle -cnotmatch '^[a-f0-9]{40}$' -or
    $new.manifest.bundle_commit -cne $bundle -or
    $bundle -ceq $old.manifest.bundle_commit){throw 'NEW_PACKAGE_NOT_PINNED'}
}

# A migration marker is NOT an ordinary installation marker. Verify complete
# provenance tuple, exact fields/types and ACL before commit, recover or rollback.
function Assert-MigrationMarker([string]$path,$old,$new){
 $null=Assert-Ordinary $path $false
 Assert-ProtectedAcl $path $false $false
 # ConvertFrom-Json in Windows PS 5.1/PS 7 discards duplicate JSON object keys,
 # keeping the last value. Inspect RAW JSON before projecting any properties.
 # Reject escaped key names too: e.g. "backup_\u0064irectory" must not bypass
 # case-insensitive duplicate detection after JSON unescaping.
 try{$raw=Get-Content -LiteralPath $path -Raw -Encoding UTF8 -ErrorAction Stop}
 catch{throw 'MIGRATION_MARKER_CORRUPT'}
 $rawKeys=[regex]::Matches($raw,'"((?:\\.|[^"\\])*)"\s*:')
 $uniqueKeys=[Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
 foreach($key in $rawKeys){
  $literalName=$key.Groups[1].Value
  if($literalName.Contains('\') -or -not $uniqueKeys.Add($literalName)){
   throw 'MIGRATION_MARKER_DUPLICATE_OR_ESCAPED_KEY'
  }
 }
 try{$m=$raw | ConvertFrom-Json -ErrorAction Stop}
 catch{throw 'MIGRATION_MARKER_CORRUPT'}
 if($null -eq $m -or $m -isnot [pscustomobject]){throw 'MIGRATION_MARKER_CORRUPT'}
 $required=@('source_commit','package_sha256','service','source_only',
  'sql_provisioned','tunnel_key_provisioned','migrated_from_sha256','backup_directory')
 $names=@($m.PSObject.Properties | ForEach-Object {$_.Name})
 if($names.Count -ne $required.Count){throw 'MIGRATION_MARKER_FIELDS'}
 foreach($name in $names){
  if($name -cnotin $required){throw 'MIGRATION_MARKER_FIELDS'}
 }
 # Comparisons with -cne are not scalar for JSON arrays: [] -cne 'expected'
 # returns an empty collection, which an if-statement treats as false.
 # The raw validated five provenance fields MUST be .NET strings first.
 foreach($field in @('source_commit','package_sha256','service',
                    'migrated_from_sha256','backup_directory')){
  if($m.PSObject.Properties[$field].Value -isnot [string]){
   throw 'MIGRATION_MARKER_STRING_TYPE'
  }
 }
 if($m.source_commit -cne $baseline -or $m.package_sha256 -cne $new.sha -or
    $m.service -cne $serviceName -or $m.migrated_from_sha256 -cne $old.sha -or
    $m.backup_directory -cne [IO.Path]::GetFileName($migrationBackup) -or
    $m.source_only -isnot [bool] -or $m.source_only -cne $true -or
    $m.sql_provisioned -isnot [bool] -or $m.sql_provisioned -cne $false -or
    $m.tunnel_key_provisioned -isnot [bool] -or $m.tunnel_key_provisioned -cne $false){
  throw 'MIGRATION_MARKER_MISMATCH'
 }
 return $true
}
# A prepared stage MUST NOT carry a final marker. A verified finalized stage
# needs explicit operator handling; a foreign/corrupt marker stops even earlier.
function Assert-MigrationStagePrepared($old,$new){
 $stageMarker=Join-Path $migrationStage 'source-only-installation.json'
 if(Test-Path -LiteralPath $stageMarker){
  $null=Assert-MigrationMarker $stageMarker $old $new
  throw 'MIGRATION_STAGE_FINALIZED'
 }
}

function Assert-MigrationPaths {
 if($migrationStage -cne ($root+'-ident006d-stage') -or
    $migrationBackup -cne ($root+'-ident006d-old-backup')){throw 'MIGRATION_SCOPE'}
 foreach($p in @($root,$migrationStage,$migrationBackup)){
  try{Assert-PlainPath $p}catch{
   if($env:GITHUB_ACTIONS -ceq 'true'){
    Write-Host "MIGRATION_CI_INVALID_PATH=$p"
    Write-Host "MIGRATION_CI_CANONICAL_PATH=$([IO.Path]::GetFullPath($p))"
   }
   throw
  }
 }
 if([IO.Path]::GetDirectoryName($root) -cne [IO.Path]::GetDirectoryName($migrationStage) -or
    [IO.Path]::GetDirectoryName($root) -cne [IO.Path]::GetDirectoryName($migrationBackup)){throw 'MIGRATION_PARENT'}
}
function Assert-MigrationService([bool]$ciMode){
 if($ciMode){
  if($env:GITHUB_ACTIONS -cne 'true' -or
     -not $root.StartsWith([IO.Path]::GetFullPath((Join-Path $env:TEMP 'ident006d-migration-')),[StringComparison]::OrdinalIgnoreCase) -or
     $null -eq $script:ciMigrationService){throw 'CI_ONLY'}
  Assert-ServiceDescriptor $script:ciMigrationService (Join-Path $app 'host\AzIdentResearchHost.exe')
 }else{ $null=Assert-ServiceOwned $false }
}
function Assert-ExactJournal([string]$path,[string]$sha){
 $null=Assert-Ordinary $path $false
 try{$j=Get-Content -LiteralPath $path -Raw -Encoding UTF8 | ConvertFrom-Json -ErrorAction Stop}catch{throw 'INSTALL_INTENT_CORRUPT'}
 if($null -eq $j -or $j.schema -ne 1 -or $j.operation -cne 'EX18_4_SOURCE_ONLY_INSTALL' -or
    $j.source_commit -cne $baseline -or $j.package_sha256 -cne $sha){throw 'INSTALL_INTENT_MISMATCH'}
}
function Assert-OldTree([string]$place,$pkg){
 $null=Assert-Ordinary $place $true
 Assert-CompleteTree $place $pkg.manifest
 Assert-ExactJournal (Join-Path $place 'install-intent.json') $pkg.sha
 if(Test-Path -LiteralPath (Join-Path $place 'source-only-installation.json')){throw 'OLD_INSTALL_ALREADY_COMPLETED'}
}
function Assert-NewTree([string]$place,$pkg){
 $null=Assert-Ordinary $place $true
 Assert-CompleteTree $place $pkg.manifest
 Assert-ExactJournal (Join-Path $place 'install-intent.json') $pkg.sha
}
function Assert-MigrationBaseline($old,[bool]$ciMode){
 Assert-MigrationPaths
 if(-not (Test-Path -LiteralPath $root)){throw 'PARTIAL_INSTALLATION_NOT_FOUND'}
 Assert-OldTree $root $old
 Assert-MigrationService $ciMode
 if(Test-Path -LiteralPath $migrationBackup){throw 'MIGRATION_BACKUP_EXISTS'}
}
function Stage-Migration($old,$new){
 if(Test-Path -LiteralPath $migrationStage){
  Assert-ExistingAclTree $migrationStage $new.manifest
  Assert-ExactJournal (Join-Path $migrationStage 'install-intent.json') $new.sha
  Assert-MigrationStagePrepared $old $new
 }else{
  Ensure-ProtectedDir $migrationStage $false
  Write-PrivateJson (Join-Path $migrationStage 'install-intent.json') ([ordered]@{
   schema=1;operation='EX18_4_SOURCE_ONLY_INSTALL';source_commit=$baseline;package_sha256=$new.sha
  })
 }
 Copy-ManagedPayload $new (Get-ManagedMap $new.manifest) $migrationStage
 Assert-NewTree $migrationStage $new
 Assert-MigrationStagePrepared $old $new
}
function Move-ExactDirectory([string]$from,[string]$to){
 Assert-MigrationPaths
 $null=Assert-Ordinary $from $true
 if(Test-Path -LiteralPath $to){throw 'MIGRATION_DESTINATION_EXISTS'}
 # Both siblings have the same protected NTFS parent. Rename never overwrites.
 [IO.Directory]::Move($from,$to)
}
function Restore-OldRoot($old,$new,[bool]$ciMode){
 Assert-MigrationPaths
 if(-not (Test-Path -LiteralPath $migrationBackup)){throw 'MIGRATION_BACKUP_MISSING'}
 Assert-OldTree $migrationBackup $old
 Assert-MigrationService $ciMode
 if(Test-Path -LiteralPath $root){
  if(Test-Path -LiteralPath $migrationStage){throw 'MIGRATION_STAGE_CONFLICT'}
  # Reject foreign/corrupt root or marker BEFORE any directory rename.
  Assert-NewTree $root $new
  if(Test-Path -LiteralPath $marker){$null=Assert-MigrationMarker $marker $old $new}
  Move-ExactDirectory $root $migrationStage
 }
 Move-ExactDirectory $migrationBackup $root
 Assert-OldTree $root $old
 Assert-MigrationService $ciMode
 Write-Host 'MIGRATION_OLD_RESTORED=PASS; CANDIDATE_PRESERVED=YES; SERVICE=STOPPED'
}
function Apply-PartialMigration($old,$new,[bool]$ciMode,[string]$ciFault){
 if($ciFault -and -not $ciMode){throw 'FAULT_INJECTION_FORBIDDEN'}
 Assert-MigrationBaseline $old $ciMode
 Stage-Migration $old $new
 Assert-NewTree $migrationStage $new
 Assert-OldTree $root $old
 Assert-MigrationService $ciMode
 try{
  Move-ExactDirectory $root $migrationBackup
  if($ciFault -ceq 'old-moved'){throw 'SYNTHETIC_FAULT'}
  Move-ExactDirectory $migrationStage $root
  if($ciFault -ceq 'new-moved'){throw 'SYNTHETIC_FAULT'}
  Assert-NewTree $root $new
  Assert-MigrationService $ciMode
  if(-not $ciMode){
   $m=Get-ManagedMap $new.manifest
   $exe=Join-Path $app 'host\AzIdentResearchHost.exe'
   Assert-PayloadDigest $exe $m['app/host/AzIdentResearchHost.exe'] 'HOST_SHA256_MISMATCH'
   & $exe '--verify-staging'
   if($LASTEXITCODE -ne 0){throw 'MIGRATED_HOST_LAYOUT_INVALID'}
  }
  Write-PrivateJson $marker ([ordered]@{
   source_commit=$baseline;package_sha256=$new.sha;service=$serviceName;source_only=$true;
   sql_provisioned=$false;tunnel_key_provisioned=$false;
   migrated_from_sha256=$old.sha;backup_directory=[IO.Path]::GetFileName($migrationBackup)
  })
  $null=Assert-MigrationMarker $marker $old $new
  Assert-NewTree $root $new
  Assert-OldTree $migrationBackup $old
  Assert-MigrationService $ciMode
  Write-Host 'MIGRATION=PASS; SERVICE=STOPPED; OLD_BACKUP=RETAINED; SQL_CONNECTION=NONE; TUNNEL=NOT_STARTED'
 }catch{
  $reason=$_.Exception.Message
  try{Restore-OldRoot $old $new $ciMode}
  catch{throw ('MIGRATION_HALTED_BACKUP_PRESERVED; ORIGINAL='+$reason+'; RESTORE='+$_.Exception.Message)}
  throw ('MIGRATION_FAILED_OLD_RESTORED; REASON='+$reason)
 }
}
function Recover-PartialMigration($old,$new,[bool]$ciMode){
 Assert-MigrationPaths
 Assert-MigrationService $ciMode
 if(-not (Test-Path -LiteralPath $migrationBackup)){
  if((Test-Path -LiteralPath $root) -and (Test-Path -LiteralPath $migrationStage)){
   Assert-OldTree $root $old
   Assert-NewTree $migrationStage $new
   Assert-MigrationStagePrepared $old $new
   Write-Host 'MIGRATION_PREPARED_ONLY=PASS; ORIGINAL_UNCHANGED=YES'
   return
  }
  throw 'MIGRATION_RECOVERY_EVIDENCE_MISSING'
 }
 Assert-OldTree $migrationBackup $old
 if(Test-Path -LiteralPath $root){
  $null=Assert-Ordinary $root $true
  if(Test-Path -LiteralPath $migrationStage){throw 'MIGRATION_STAGE_CONFLICT'}
  # No swallowed errors: a foreign file, modified host, invalid ACL or marker
  # must stop without moving an unproven candidate directory.
  Assert-NewTree $root $new
  if(Test-Path -LiteralPath $marker){
   $null=Assert-MigrationMarker $marker $old $new
   Write-Host 'MIGRATION_RECOVER=ALREADY_COMMITTED; OLD_BACKUP=RETAINED; SERVICE=STOPPED'
   return
  }
 }
 Restore-OldRoot $old $new $ciMode
 Write-Host 'MIGRATION_RECOVER=OLD_RESTORED; FILES_DELETED=NONE'
}
function Rollback-PartialMigration($old,$new,[bool]$ciMode){
 Assert-MigrationPaths
 Assert-MigrationService $ciMode
 if(Test-Path -LiteralPath $migrationStage){throw 'MIGRATION_STAGE_CONFLICT'}
 Assert-OldTree $migrationBackup $old
 Assert-NewTree $root $new
 $null=Assert-MigrationMarker $marker $old $new
 Restore-OldRoot $old $new $ciMode
 Write-Host 'MIGRATION_ROLLBACK=PASS; ORIGINAL_RESTORED=YES; NEW_FILES_PRESERVED=YES'
}



# Shared by read-only CLI and Windows synthetic migration tests.
function Verify-PartialMigration($old,$new,[bool]$ciMode){
 Assert-MigrationPaths
 Assert-MigrationService $ciMode
 if(Test-Path -LiteralPath $migrationStage){throw 'MIGRATION_STAGE_CONFLICT'}
 Assert-OldTree $migrationBackup $old
 Assert-NewTree $root $new
 $null=Assert-MigrationMarker $marker $old $new
 Write-Host 'MIGRATION_VERIFY=PASS; OLD_BACKUP=RETAINED; SERVICE=STOPPED'
}

function Invoke-CIMigration{
 if($env:GITHUB_ACTIONS -cne 'true'){throw 'CI_ONLY'}
 $saved=@{root=$script:root;app=$script:app;state=$script:state;intent=$script:intent;marker=$script:marker;
  stage=$script:migrationStage;backup=$script:migrationBackup}
 $dir=[IO.Path]::GetFullPath((Join-Path $env:TEMP ('ident006d-migration-'+[Guid]::NewGuid().ToString('N'))))
 $script:root=Join-Path $dir 'AZ-IDENT-RESEARCH'
 $script:app=Join-Path $script:root 'app'
 $script:state=Join-Path $script:root 'state'
 $script:intent=Join-Path $script:root 'install-intent.json'
 $script:marker=Join-Path $script:root 'source-only-installation.json'
 $script:migrationStage=$script:root+'-ident006d-stage'
 $script:migrationBackup=$script:root+'-ident006d-old-backup'
 $script:ciMigrationService=[pscustomobject]@{
  State='Stopped';PathName=('"'+(Join-Path $script:app 'host\AzIdentResearchHost.exe')+'"');
  StartName='NT SERVICE\AzIdentResearch';StartMode='Manual'
 }
 $oldSource=Join-Path $dir 'old'
 $newSource=Join-Path $dir 'new'
 $oldPkg=@{sha=('a'*64);temp=$oldSource}
 $newPkg=@{sha=('b'*64);temp=$newSource}
 $count=0
 try{
  Invoke-AclPreflight
  foreach($src in @($oldSource,$newSource)){
   foreach($sub in @('bridge','host','tunnel')){New-Item -ItemType Directory -Force -Path (Join-Path $src ('payload\'+$sub)) | Out-Null}
  }
  $oldFiles=@();$newFiles=@()
  foreach($f in @('bridge/AzIdentResearch.exe','host/AzIdentResearchHost.exe','tunnel/tunnel-client.exe')){
   $relative='payload/'+$f
   $o=Join-Path $oldSource $relative;$n=Join-Path $newSource $relative
   [IO.File]::WriteAllText($o,'OLD-'+$f)
   [IO.File]::WriteAllText($n,'NEW-'+$f)
   $oldFiles+=([pscustomobject]@{path=$relative;length=(Get-Item $o).Length;sha256=(Get-FileHash $o).Hash.ToLowerInvariant()})
   $newFiles+=([pscustomobject]@{path=$relative;length=(Get-Item $n).Length;sha256=(Get-FileHash $n).Hash.ToLowerInvariant()})
  }
  $oldPkg.manifest=[pscustomobject]@{files=$oldFiles}
  $newPkg.manifest=[pscustomobject]@{files=$newFiles}
  Ensure-ProtectedDir $script:root $false
  Copy-ManagedPayload $oldPkg (Get-ManagedMap $oldPkg.manifest) $script:root
  Write-PrivateJson $script:intent ([ordered]@{
   schema=1;operation='EX18_4_SOURCE_ONLY_INSTALL';source_commit=$baseline;package_sha256=$oldPkg.sha
  })
  Assert-MigrationBaseline $oldPkg $true;$count++
  # Unrecognized file: migration must reject and preserve the file.
  $unknown=Join-Path $script:state 'unknown.dat'
  [IO.File]::WriteAllText($unknown,'PRESERVE')
  Assert-ExpectedFailure {Assert-MigrationBaseline $oldPkg $true} 'UNRECOGNIZED_INSTALL_FILE'
  if((Get-Content $unknown -Raw).Trim() -cne 'PRESERVE'){throw 'UNKNOWN_DESTROYED'}
  Remove-Item -LiteralPath $unknown -Force;$count++
  # Modified old binary: must block before moving any install paths.
  $exe=Join-Path $script:app 'host\AzIdentResearchHost.exe'
  [IO.File]::WriteAllText($exe,'TAMPER')
  Assert-ExpectedFailure {Assert-MigrationBaseline $oldPkg $true} 'MODIFIED_INSTALLED_FILE'
  Copy-Item (Join-Path $oldSource 'payload/host/AzIdentResearchHost.exe') $exe -Force
  Set-ProtectedAcl $exe $serviceSid $false $false;$count++
  # Foreign old journal is never adopted.
  $validJournal=Get-Content $script:intent -Raw
  [IO.File]::WriteAllText($script:intent,$validJournal.Replace($oldPkg.sha,('f'*64)))
  Assert-ExpectedFailure {Assert-MigrationBaseline $oldPkg $true} 'INSTALL_INTENT_MISMATCH'
  [IO.File]::WriteAllText($script:intent,$validJournal);$count++
  # Service identity, command and status must remain exact.
  $script:ciMigrationService.State='Running'
  Assert-ExpectedFailure {Assert-MigrationBaseline $oldPkg $true} 'FOREIGN_OR_RUNNING_SERVICE'
  $script:ciMigrationService.State='Stopped';$count++
  $script:ciMigrationService.StartName='LocalSystem'
  Assert-ExpectedFailure {Assert-MigrationBaseline $oldPkg $true} 'FOREIGN_OR_RUNNING_SERVICE'
  $script:ciMigrationService.StartName='NT SERVICE\AzIdentResearch';$count++
  # Foreign stage with an unknown child: no adoption, no deletion.
  New-Item -ItemType Directory -Path $script:migrationStage | Out-Null
  $foreign=Join-Path $script:migrationStage 'foreign.txt'
  [IO.File]::WriteAllText($foreign,'PRESERVE')
  Assert-ExpectedFailure {Apply-PartialMigration $oldPkg $newPkg $true ''} 'UNRECOGNIZED_INSTALL_FILE'
  if((Get-Content $foreign -Raw).Trim() -cne 'PRESERVE'){throw 'FOREIGN_STAGE_DESTROYED'}
  Remove-Item -LiteralPath $script:migrationStage -Recurse -Force;$count++
  # Full install migration; old manifest and journal remain byte-verifiable.
  Apply-PartialMigration $oldPkg $newPkg $true ''
  Assert-NewTree $script:root $newPkg
  Assert-OldTree $script:migrationBackup $oldPkg
  $null=Assert-MigrationMarker $script:marker $oldPkg $newPkg
  Verify-PartialMigration $oldPkg $newPkg $true;$count++

  # MIG-01: an ordinary success marker, forged origin, backup, flags, types and
  # unknown keys must fail the SAME recover/rollback/verify paths as real CLI.
  $goodMarker=[IO.File]::ReadAllText($script:marker)
  $invalid=@(
   @{name='NORMAL_MARKER';drop=@('migrated_from_sha256','backup_directory');changes=@{};extra=@{};reason='MIGRATION_MARKER_FIELDS'},
   @{name='WRONG_OLD_SHA';drop=@();changes=@{migrated_from_sha256=('f'*64)};extra=@{};reason='MIGRATION_MARKER_MISMATCH'},
   @{name='WRONG_BACKUP';drop=@();changes=@{backup_directory='foreign-backup'};extra=@{};reason='MIGRATION_MARKER_MISMATCH'},
   @{name='WRONG_NEW_SHA';drop=@();changes=@{package_sha256=('e'*64)};extra=@{};reason='MIGRATION_MARKER_MISMATCH'},
   @{name='SOURCE_ONLY_FALSE';drop=@();changes=@{source_only=$false};extra=@{};reason='MIGRATION_MARKER_MISMATCH'},
   @{name='SQL_PROVISIONED';drop=@();changes=@{sql_provisioned=$true};extra=@{};reason='MIGRATION_MARKER_MISMATCH'},
   @{name='TUNNEL_PROVISIONED';drop=@();changes=@{tunnel_key_provisioned=$true};extra=@{};reason='MIGRATION_MARKER_MISMATCH'},
   @{name='FLAG_STRING';drop=@();changes=@{source_only='True'};extra=@{};reason='MIGRATION_MARKER_MISMATCH'},
   @{name='EXTRA_KEY';drop=@();changes=@{};extra=@{untrusted='YES'};reason='MIGRATION_MARKER_FIELDS'}
  )
  foreach($v in $invalid){
   $m=$goodMarker | ConvertFrom-Json
   foreach($name in $v.drop){$m.PSObject.Properties.Remove([string]$name)}
   foreach($name in @($v.changes.Keys)){$m.PSObject.Properties[[string]$name].Value=$v.changes[$name]}
   foreach($name in @($v.extra.Keys)){$m|Add-Member -NotePropertyName ([string]$name) -NotePropertyValue $v.extra[$name]}
   [IO.File]::WriteAllText($script:marker,(ConvertTo-Json -InputObject $m -Depth 6))
   Set-ProtectedAcl $script:marker $serviceSid $false $false
   Assert-ExpectedFailure {Verify-PartialMigration $oldPkg $newPkg $true} $v.reason
   Assert-ExpectedFailure {Recover-PartialMigration $oldPkg $newPkg $true} $v.reason
   Assert-ExpectedFailure {Rollback-PartialMigration $oldPkg $newPkg $true} $v.reason
   Assert-NewTree $script:root $newPkg
   Assert-OldTree $script:migrationBackup $oldPkg
   if(Test-Path -LiteralPath $script:migrationStage){throw 'INVALID_MARKER_MOVED_CANDIDATE'}
   Write-Host "NEGATIVE_MIGRATION_MARKER=$($v.name) PASS; NO_MOVE=YES"
   $count++
  }
  [IO.File]::WriteAllText($script:marker,'{"broken":')
  Set-ProtectedAcl $script:marker $serviceSid $false $false
  Assert-ExpectedFailure {Verify-PartialMigration $oldPkg $newPkg $true} 'MIGRATION_MARKER_CORRUPT'
  Assert-ExpectedFailure {Recover-PartialMigration $oldPkg $newPkg $true} 'MIGRATION_MARKER_CORRUPT'
  Assert-ExpectedFailure {Rollback-PartialMigration $oldPkg $newPkg $true} 'MIGRATION_MARKER_CORRUPT'
  if(Test-Path -LiteralPath $script:migrationStage){throw 'CORRUPT_MARKER_MOVED_CANDIDATE'}
  [IO.File]::WriteAllText($script:marker,$goodMarker)
  Set-ProtectedAcl $script:marker $serviceSid $false $false
  $null=Assert-MigrationMarker $script:marker $oldPkg $newPkg
  Write-Host 'NEGATIVE_MIGRATION_MARKER=CORRUPT_JSON PASS; NO_MOVE=YES';$count++


  # MIG-01 residual: duplicate raw JSON names are collapsed by ConvertFrom-Json.
  # Inject the foreign entry FIRST so a lossy parser would leave a valid value.
  $duplicateKeys=@(
   @{name='EXACT_BACKUP';key='backup_directory';inject='backup_directory';foreign='"foreign-backup"'},
   @{name='EXACT_OLD_SHA';key='migrated_from_sha256';inject='migrated_from_sha256';foreign=('"'+('f'*64)+'"')},
   @{name='CASE_BACKUP';key='backup_directory';inject='Backup_Directory';foreign='"foreign-backup"'},
   @{name='CASE_OLD_SHA';key='migrated_from_sha256';inject='Migrated_From_Sha256';foreign=('"'+('f'*64)+'"')},
   @{name='ESCAPED_BACKUP';key='backup_directory';inject='backup_\u0064irectory';foreign='"foreign-backup"'}
  )
  foreach($v in $duplicateKeys){
   $sourceKey='"'+$v.key+'"'
   if(-not $goodMarker.Contains($sourceKey)){throw 'DUPLICATE_TEST_SOURCE_KEY_MISSING'}
   $injection='"'+$v.inject+'": '+$v.foreign+', '+$sourceKey
   $attack=$goodMarker.Replace($sourceKey,$injection)
   if($attack -ceq $goodMarker){throw 'DUPLICATE_TEST_NOT_INJECTED'}
   [IO.File]::WriteAllText($script:marker,$attack)
   Set-ProtectedAcl $script:marker $serviceSid $false $false
   Assert-ExpectedFailure {Verify-PartialMigration $oldPkg $newPkg $true} 'MIGRATION_MARKER_DUPLICATE_OR_ESCAPED_KEY'
   Assert-ExpectedFailure {Recover-PartialMigration $oldPkg $newPkg $true} 'MIGRATION_MARKER_DUPLICATE_OR_ESCAPED_KEY'
   Assert-ExpectedFailure {Rollback-PartialMigration $oldPkg $newPkg $true} 'MIGRATION_MARKER_DUPLICATE_OR_ESCAPED_KEY'
   if([IO.File]::ReadAllText($script:marker) -cne $attack -or
      (Test-Path -LiteralPath $script:migrationStage)){throw 'DUPLICATE_MARKER_MOVED_OR_MODIFIED_ROOT'}
   Assert-NewTree $script:root $newPkg
   Assert-OldTree $script:migrationBackup $oldPkg
   Write-Host "NEGATIVE_MIGRATION_DUPLICATE_KEY=$($v.name) PASS; NO_MOVE=YES";$count++
  }
  [IO.File]::WriteAllText($script:marker,$goodMarker)
  Set-ProtectedAcl $script:marker $serviceSid $false $false
  $null=Assert-MigrationMarker $script:marker $oldPkg $newPkg


  # MIG-01-ARRAY: each of the five required strings must reject JSON [],
  # ["correct value"] and {"value":"correct"} before any path rename.
  # Use literal RAW JSON replacement to preserve the intended field shape
  # even on Windows PowerShell 5.1 (avoid pipeline array unrolling).
  foreach($field in @('source_commit','package_sha256','service',
                     'migrated_from_sha256','backup_directory')){
   $v=($goodMarker | ConvertFrom-Json).PSObject.Properties[$field].Value
   if($v -isnot [string]){throw 'ARRAY_TEST_INVALID_GOOD_MARKER'}
   # PS 5.1 indents JSON with two spaces after ':'; PS 7 may use one.
   # Target one exact property and its original scalar regardless of whitespace.
   $original='"'+[regex]::Escape($field)+'"\s*:\s*"'+[regex]::Escape($v)+'"'
   if([regex]::Matches($goodMarker,$original).Count -ne 1){throw 'ARRAY_TEST_ORIGINAL_FIELD_NOT_FOUND'}
   foreach($shape in @('EMPTY_ARRAY','CORRECT_VALUE_ARRAY','NESTED_OBJECT')){
    $payload=switch($shape){
     'EMPTY_ARRAY' {'[]'}
     'CORRECT_VALUE_ARRAY' {'["'+$v+'"]'}
     'NESTED_OBJECT' {'{"value":"'+$v+'"}'}
    }
    $attack=([regex]::new($original)).Replace($goodMarker,('"'+$field+'": '+$payload),1)
    if($attack -ceq $goodMarker){throw 'ARRAY_TEST_NOT_INJECTED'}
    # Validate that the attack really changes this JSON value to a nonstring
    # rather than silently testing a valid scalar or an invalid JSON file.
    $parsed=$attack | ConvertFrom-Json -ErrorAction Stop
    if($parsed.PSObject.Properties[$field].Value -is [string]){
     throw 'ARRAY_TEST_VALUE_WAS_STRING'
    }
    [IO.File]::WriteAllText($script:marker,$attack)
    Set-ProtectedAcl $script:marker $serviceSid $false $false
    Assert-ExpectedFailure {Verify-PartialMigration $oldPkg $newPkg $true} 'MIGRATION_MARKER_STRING_TYPE'
    Assert-ExpectedFailure {Recover-PartialMigration $oldPkg $newPkg $true} 'MIGRATION_MARKER_STRING_TYPE'
    Assert-ExpectedFailure {Rollback-PartialMigration $oldPkg $newPkg $true} 'MIGRATION_MARKER_STRING_TYPE'
    if([IO.File]::ReadAllText($script:marker) -cne $attack -or
       (Test-Path -LiteralPath $script:migrationStage)){throw 'ARRAY_MARKER_MOVED_OR_MODIFIED_ROOT'}
    Assert-NewTree $script:root $newPkg
    Assert-OldTree $script:migrationBackup $oldPkg
    Write-Host "NEGATIVE_MIGRATION_STRING_TYPE=ROOT_$($field)_$shape PASS; NO_MOVE=YES";$count++
   }
  }
  [IO.File]::WriteAllText($script:marker,$goodMarker)
  Set-ProtectedAcl $script:marker $serviceSid $false $false
  $null=Assert-MigrationMarker $script:marker $oldPkg $newPkg

  # MIG-02: recover is strictly read-only until exact candidate SHA/ACL/marker
  # and full old backup are proven. Foreign content and tamper must not move.
  $foreignRootFile=Join-Path $script:state 'patient.txt'
  [IO.File]::WriteAllText($foreignRootFile,'PRESERVE_FOREIGN')
  Assert-ExpectedFailure {Recover-PartialMigration $oldPkg $newPkg $true} 'UNRECOGNIZED_INSTALL_FILE'
  if((Get-Content $foreignRootFile -Raw).Trim() -cne 'PRESERVE_FOREIGN' -or
      (Test-Path -LiteralPath $script:migrationStage)){throw 'FOREIGN_ROOT_MOVED'}
  Assert-OldTree $script:migrationBackup $oldPkg
  Remove-Item -LiteralPath $foreignRootFile -Force
  Write-Host 'NEGATIVE_MIGRATION_RECOVER=FOREIGN_ROOT PASS; NO_MOVE=YES';$count++
  $newExe=Join-Path $script:app 'host\AzIdentResearchHost.exe'
  [IO.File]::WriteAllText($newExe,'TAMPERED_HOST')
  Assert-ExpectedFailure {Recover-PartialMigration $oldPkg $newPkg $true} 'MODIFIED_INSTALLED_FILE'
  if((Get-Content $newExe -Raw).Trim() -cne 'TAMPERED_HOST' -or
     (Test-Path -LiteralPath $script:migrationStage)){throw 'TAMPERED_ROOT_MOVED'}
  Assert-OldTree $script:migrationBackup $oldPkg
  Copy-Item -LiteralPath (Join-Path $newSource 'payload/host/AzIdentResearchHost.exe') -Destination $newExe -Force
  Set-ProtectedAcl $newExe $serviceSid $false $false
  Write-Host 'NEGATIVE_MIGRATION_RECOVER=TAMPERED_HOST PASS; NO_MOVE=YES';$count++
  $acl=Get-Acl -LiteralPath $newExe
  $svcAccess=@($acl.GetAccessRules($true,$false,[Security.Principal.SecurityIdentifier]) |
    Where-Object {$_.IdentityReference.Value -ceq $serviceSid.Value})
  if($svcAccess.Count -ne 1){throw 'MIGRATION_ACL_TEST_INVALID'}
  $null=$acl.RemoveAccessRuleSpecific($svcAccess[0])
  $acl.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new(
   $serviceSid,[Security.AccessControl.FileSystemRights]::FullControl,
   [Security.AccessControl.AccessControlType]::Allow))
  Set-Acl -LiteralPath $newExe -AclObject $acl
  Assert-ExpectedFailure {Recover-PartialMigration $oldPkg $newPkg $true} 'ACL_EXACT_RIGHTS_REQUIRED'
  if(Test-Path -LiteralPath $script:migrationStage){throw 'FOREIGN_ACL_ROOT_MOVED'}
  Set-ProtectedAcl $newExe $serviceSid $false $false
  Assert-NewTree $script:root $newPkg
  Assert-OldTree $script:migrationBackup $oldPkg
  Write-Host 'NEGATIVE_MIGRATION_RECOVER=FOREIGN_ACL PASS; NO_MOVE=YES';$count++
  Verify-PartialMigration $oldPkg $newPkg $true
  # A committed migration is observed, not reverted.
  Recover-PartialMigration $oldPkg $newPkg $true
  Assert-NewTree $script:root $newPkg;$count++
  Rollback-PartialMigration $oldPkg $newPkg $true
  Assert-OldTree $script:root $oldPkg
  if(-not (Test-Path $script:migrationStage)){throw 'CANDIDATE_LOST'};$count++

  # MIG-03: rollback preserves the finalized candidate in stage. A second
  # MigratePartial and prepared-only Recover must both reject BEFORE rename.
  $stageMarker=Join-Path $script:migrationStage 'source-only-installation.json'
  $finalStageMarker=[IO.File]::ReadAllText($stageMarker)
  $null=Assert-MigrationMarker $stageMarker $oldPkg $newPkg
  Assert-ExpectedFailure {Apply-PartialMigration $oldPkg $newPkg $true ''} 'MIGRATION_STAGE_FINALIZED'
  Assert-ExpectedFailure {Recover-PartialMigration $oldPkg $newPkg $true} 'MIGRATION_STAGE_FINALIZED'
  Assert-OldTree $script:root $oldPkg
  if(Test-Path -LiteralPath $script:migrationBackup){throw 'FINALIZED_STAGE_RETRY_MOVED_OLD'}
  if([IO.File]::ReadAllText($stageMarker) -cne $finalStageMarker){throw 'FINALIZED_STAGE_MARKER_CHANGED'}
  Write-Host 'NEGATIVE_MIGRATION_STAGE=FINALIZED_RETRY PASS; ORIGINAL_UNCHANGED=YES';$count++
  # If a forged or damaged final marker occupies stage, do not adopt it.
  [IO.File]::WriteAllText($stageMarker,'{"invalid":')
  Set-ProtectedAcl $stageMarker $serviceSid $false $false
  Assert-ExpectedFailure {Apply-PartialMigration $oldPkg $newPkg $true ''} 'MIGRATION_MARKER_CORRUPT'
  Assert-ExpectedFailure {Recover-PartialMigration $oldPkg $newPkg $true} 'MIGRATION_MARKER_CORRUPT'
  Assert-OldTree $script:root $oldPkg
  if(Test-Path -LiteralPath $script:migrationBackup){throw 'CORRUPT_STAGE_MOVED_OLD'}
  Write-Host 'NEGATIVE_MIGRATION_STAGE=CORRUPT_MARKER PASS; ORIGINAL_UNCHANGED=YES';$count++
  $stageOrdinary=ConvertFrom-Json $finalStageMarker
  $stageOrdinary.PSObject.Properties.Remove('migrated_from_sha256')
  $stageOrdinary.PSObject.Properties.Remove('backup_directory')
  [IO.File]::WriteAllText($stageMarker,(ConvertTo-Json -InputObject $stageOrdinary -Depth 6))
  Set-ProtectedAcl $stageMarker $serviceSid $false $false
  Assert-ExpectedFailure {Apply-PartialMigration $oldPkg $newPkg $true ''} 'MIGRATION_MARKER_FIELDS'
  Assert-ExpectedFailure {Recover-PartialMigration $oldPkg $newPkg $true} 'MIGRATION_MARKER_FIELDS'
  Assert-OldTree $script:root $oldPkg
  if(Test-Path -LiteralPath $script:migrationBackup){throw 'FOREIGN_STAGE_MOVED_OLD'}
  Write-Host 'NEGATIVE_MIGRATION_STAGE=FOREIGN_MARKER PASS; ORIGINAL_UNCHANGED=YES';$count++

  # MIG-01: an ambiguous final marker in rolled-back stage is rejected
  # by both stage classification paths without moving the old root.
  $stageDuplicate=$finalStageMarker.Replace('"backup_directory"',
    '"Backup_Directory": "foreign-backup", "backup_directory"')
  if($stageDuplicate -ceq $finalStageMarker){throw 'DUPLICATE_STAGE_NOT_INJECTED'}
  [IO.File]::WriteAllText($stageMarker,$stageDuplicate)
  Set-ProtectedAcl $stageMarker $serviceSid $false $false
  Assert-ExpectedFailure {Apply-PartialMigration $oldPkg $newPkg $true ''} 'MIGRATION_MARKER_DUPLICATE_OR_ESCAPED_KEY'
  Assert-ExpectedFailure {Recover-PartialMigration $oldPkg $newPkg $true} 'MIGRATION_MARKER_DUPLICATE_OR_ESCAPED_KEY'
  if([IO.File]::ReadAllText($stageMarker) -cne $stageDuplicate -or
     (Test-Path -LiteralPath $script:migrationBackup)){throw 'DUPLICATE_STAGE_MOVED_OR_MODIFIED'}
  Assert-OldTree $script:root $oldPkg
  Write-Host 'NEGATIVE_MIGRATION_DUPLICATE_KEY=STAGE_CASE_VARIANT PASS; NO_MOVE=YES';$count++

  # The same malformed string types must not be accepted for a finalized
  # candidate retained in stage after MigrationRollback.
  foreach($field in @('source_commit','package_sha256','service',
                     'migrated_from_sha256','backup_directory')){
   $v=($finalStageMarker | ConvertFrom-Json).PSObject.Properties[$field].Value
   if($v -isnot [string]){throw 'ARRAY_STAGE_TEST_INVALID_GOOD_MARKER'}
   $original='"'+[regex]::Escape($field)+'"\s*:\s*"'+[regex]::Escape($v)+'"'
   if([regex]::Matches($finalStageMarker,$original).Count -ne 1){throw 'ARRAY_STAGE_TEST_FIELD_NOT_FOUND'}
   foreach($shape in @('EMPTY_ARRAY','CORRECT_VALUE_ARRAY','NESTED_OBJECT')){
    $payload=switch($shape){
     'EMPTY_ARRAY' {'[]'}
     'CORRECT_VALUE_ARRAY' {'["'+$v+'"]'}
     'NESTED_OBJECT' {'{"value":"'+$v+'"}'}
    }
    $attack=([regex]::new($original)).Replace($finalStageMarker,('"'+$field+'": '+$payload),1)
    if($attack -ceq $finalStageMarker){throw 'ARRAY_STAGE_TEST_NOT_INJECTED'}
    $parsed=$attack | ConvertFrom-Json -ErrorAction Stop
    if($parsed.PSObject.Properties[$field].Value -is [string]){
     throw 'ARRAY_STAGE_TEST_VALUE_WAS_STRING'
    }
    [IO.File]::WriteAllText($stageMarker,$attack)
    Set-ProtectedAcl $stageMarker $serviceSid $false $false
    Assert-ExpectedFailure {Apply-PartialMigration $oldPkg $newPkg $true ''} 'MIGRATION_MARKER_STRING_TYPE'
    Assert-ExpectedFailure {Recover-PartialMigration $oldPkg $newPkg $true} 'MIGRATION_MARKER_STRING_TYPE'
    if([IO.File]::ReadAllText($stageMarker) -cne $attack -or
       (Test-Path -LiteralPath $script:migrationBackup)){throw 'ARRAY_STAGE_MOVED_OR_MODIFIED'}
    Assert-OldTree $script:root $oldPkg
    Assert-NewTree $script:migrationStage $newPkg
    Write-Host "NEGATIVE_MIGRATION_STRING_TYPE=STAGE_$($field)_$shape PASS; NO_MOVE=YES";$count++
   }
  }
  [IO.File]::WriteAllText($stageMarker,$finalStageMarker)
  Set-ProtectedAcl $stageMarker $serviceSid $false $false
  $null=Assert-MigrationMarker $stageMarker $oldPkg $newPkg
  Remove-Item -LiteralPath $script:migrationStage -Recurse -Force
  # Simulated failure immediately after old directory rename.
  $blocked=$false
  try{Apply-PartialMigration $oldPkg $newPkg $true 'old-moved'}
  catch{if($_.Exception.Message -like 'MIGRATION_FAILED_OLD_RESTORED*'){$blocked=$true}else{throw}}
  if(-not $blocked){throw 'FAULT_NOT_TRIGGERED'}
  Assert-OldTree $script:root $oldPkg
  Assert-NewTree $script:migrationStage $newPkg;$count++
  Remove-Item -LiteralPath $script:migrationStage -Recurse -Force
  # Simulated failure after new directory promotion.
  $blocked=$false
  try{Apply-PartialMigration $oldPkg $newPkg $true 'new-moved'}
  catch{if($_.Exception.Message -like 'MIGRATION_FAILED_OLD_RESTORED*'){$blocked=$true}else{throw}}
  if(-not $blocked){throw 'FAULT_NOT_TRIGGERED'}
  Assert-OldTree $script:root $oldPkg
  Assert-NewTree $script:migrationStage $newPkg;$count++
  Remove-Item -LiteralPath $script:migrationStage -Recurse -Force
  # Process crash after old rename: recovery must restore old and preserve stage.
  Stage-Migration $oldPkg $newPkg
  Move-ExactDirectory $script:root $script:migrationBackup
  Recover-PartialMigration $oldPkg $newPkg $true
  Assert-OldTree $script:root $oldPkg
  Assert-NewTree $script:migrationStage $newPkg;$count++
  Remove-Item -LiteralPath $script:migrationStage -Recurse -Force
  # Process crash after new promotion but before a final success marker.
  Stage-Migration $oldPkg $newPkg
  Move-ExactDirectory $script:root $script:migrationBackup
  Move-ExactDirectory $script:migrationStage $script:root

  # MIG-02 with no final marker: a promoted but foreign root must not be moved.
  $crashForeign=Join-Path $script:state 'patient.txt'
  [IO.File]::WriteAllText($crashForeign,'PRESERVE_CRASH_FOREIGN')
  Assert-ExpectedFailure {Recover-PartialMigration $oldPkg $newPkg $true} 'UNRECOGNIZED_INSTALL_FILE'
  if((Get-Content $crashForeign -Raw).Trim() -cne 'PRESERVE_CRASH_FOREIGN' -or
     (Test-Path $script:migrationStage)){throw 'CRASH_FOREIGN_ROOT_MOVED'}
  Assert-OldTree $script:migrationBackup $oldPkg
  Remove-Item -LiteralPath $crashForeign -Force
  Write-Host 'NEGATIVE_MIGRATION_RECOVER=CRASH_FOREIGN_ROOT PASS; NO_MOVE=YES';$count++
  Recover-PartialMigration $oldPkg $newPkg $true
  Assert-OldTree $script:root $oldPkg
  Assert-NewTree $script:migrationStage $newPkg;$count++
  Write-Host "CI_MIGRATION=$count/$count PASS; ORIGINAL_PRESERVED=YES; UNKNOWN_PRESERVED=YES; SERVICE=NONE; SQL_CONNECTION=NONE; TUNNEL=NONE"
 }finally{
  $script:root=$saved.root;$script:app=$saved.app;$script:state=$saved.state
  $script:intent=$saved.intent;$script:marker=$saved.marker
  $script:migrationStage=$saved.stage;$script:migrationBackup=$saved.backup
  $script:ciMigrationService=$null
  # Recursive cleanup restricted to a temporary synthetic runner fixture.
  if($env:GITHUB_ACTIONS -ceq 'true' -and
     $dir.StartsWith([IO.Path]::GetFullPath((Join-Path $env:TEMP 'ident006d-migration-')),[StringComparison]::OrdinalIgnoreCase) -and
     (Test-Path -LiteralPath $dir)){Remove-Item -LiteralPath $dir -Recurse -Force}
 }
}

function Assert-ExpectedFailure([scriptblock]$action,[string]$reason){
 $caught=$false
 try{$null=& $action}catch{
  if($_.Exception.Message -ceq $reason){$caught=$true}else{throw}
 }
 if(-not $caught){throw ('EXPECTED_FAILURE_NOT_SEEN_'+$reason)}
}
function Invoke-CISafety {
 if($env:GITHUB_ACTIONS -cne 'true'){throw 'CI_ONLY'}
 Invoke-AclPreflight
 $fixture=Join-Path $env:TEMP ('ident006d-synthetic-'+[Guid]::NewGuid().ToString('N'))
 $bridge=Join-Path $fixture 'app\bridge'
 $hostFolder=Join-Path $fixture 'app\host'
 $tunnelFolder=Join-Path $fixture 'app\tunnel'
 $stateTest=Join-Path $fixture 'state'
 $file=Join-Path $bridge 'AzIdentResearch.exe'
 $hostFile=Join-Path $hostFolder 'AzIdentResearchHost.exe'
 $tunnelFile=Join-Path $tunnelFolder 'tunnel-client.exe'
 $unknown=Join-Path $bridge 'patient-unknown.txt'
 $part=$file+'.ident006d-part'
 $brokenIntent=Join-Path $fixture 'install-intent.json'
 $lateRoot=Join-Path $env:TEMP ('ident006d-terminal-'+[Guid]::NewGuid().ToString('N'))
 $lateUnknown=Join-Path $lateRoot 'unknown-do-not-delete.txt'
 $sha=$null
 $savedRoot=$script:root
 $savedApp=$script:app
 $savedState=$script:state
 $savedIntent=$script:intent
 $savedMarker=$script:marker
 New-Item -ItemType Directory -Force -Path $bridge,$hostFolder,$tunnelFolder,$stateTest | Out-Null
 try{
  foreach($p in @($file,$hostFile,$tunnelFile)){[IO.File]::WriteAllText($p,'SYNTHETIC')}
  $sha=(Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash.ToLowerInvariant()
  $fake=[pscustomobject]@{files=@(
   [pscustomobject]@{path='payload/bridge/AzIdentResearch.exe';length=9;sha256=$sha},
   [pscustomobject]@{path='payload/host/AzIdentResearchHost.exe';length=9;sha256=$sha},
   [pscustomobject]@{path='payload/tunnel/tunnel-client.exe';length=9;sha256=$sha}
  )}
  foreach($p in @($fixture,(Join-Path $fixture 'app'),$bridge,$hostFolder,$tunnelFolder,$stateTest)){
   Set-ProtectedAcl $p $serviceSid $true ($p -ceq $stateTest)
  }
  foreach($p in @($file,$hostFile,$tunnelFile)){Set-ProtectedAcl $p $serviceSid $false $false}
  Assert-CompleteTree $fixture $fake
  Write-Host 'POSITIVE_COMPLETE_MANIFEST_AND_ACL=PASS'

  [IO.File]::WriteAllText($unknown,'DO_NOT_DELETE')
  Assert-ExpectedFailure {Assert-ManagedTree $fixture $fake $true} 'UNRECOGNIZED_INSTALL_FILE'
  if(-not (Test-Path -LiteralPath $unknown) -or -not (Test-Path -LiteralPath $file)){throw 'UNKNOWN_FILE_NOT_PRESERVED'}
  Remove-Item -LiteralPath $unknown -Force
  Write-Host 'NEGATIVE_UNKNOWN_FILE=PASS'

  # Counterexample 01: a forged .part of a legitimate filename is NOT ours.
  [IO.File]::WriteAllText($part,'TAMPERED!')
  Set-ProtectedAcl $part $serviceSid $false $false
  $forgedHash=(Get-FileHash -LiteralPath $part -Algorithm SHA256).Hash.ToLowerInvariant()
  Assert-ExpectedFailure {Assert-ManagedTree $fixture $fake $true} 'UNOWNED_PARTIAL_CONTENT'
  Remove-Item -LiteralPath $file -Force
  $fakePkg=@{sha=('a'*64);manifest=$fake;temp=$fixture}
  Assert-ExpectedFailure {Copy-ManagedPayload $fakePkg (Get-ManagedMap $fake) $fixture} 'UNOWNED_PARTIAL_CONTENT'
  if(-not (Test-Path -LiteralPath $part) -or
     (Get-FileHash -LiteralPath $part -Algorithm SHA256).Hash.ToLowerInvariant() -cne $forgedHash){throw 'FORGED_PART_DESTROYED'}
  Remove-Item -LiteralPath $part -Force
  [IO.File]::WriteAllText($file,'SYNTHETIC')
  Set-ProtectedAcl $file $serviceSid $false $false
  Write-Host 'NEGATIVE_FOREIGN_PART_SHA256=PASS'

  # Counterexample 02: Recover against a truncated intent of a different SHA256.
  $script:root=$fixture
  $script:app=Join-Path $fixture 'app'
  $script:state=$stateTest
  $script:intent=$brokenIntent
  $script:marker=Join-Path $fixture 'source-only-installation.json'
  $foreignSha='f'*64
  $requestedSha='a'*64
  $truncated='{"schema":1,"operation":"EX18_4_SOURCE_ONLY_INSTALL","source_commit":"'+$baseline+'","package_sha256":"'+$foreignSha+'"'
  [IO.File]::WriteAllText($brokenIntent,$truncated)
  Set-ProtectedAcl $brokenIntent $serviceSid $false $false
  $originalIntentHash=(Get-FileHash -LiteralPath $brokenIntent -Algorithm SHA256).Hash.ToLowerInvariant()
  Assert-ExpectedFailure {Complete-Installation $fakePkg $true} 'INSTALL_INTENT_CORRUPT'
  if(-not (Test-Path -LiteralPath $brokenIntent) -or
    (Get-FileHash -LiteralPath $brokenIntent -Algorithm SHA256).Hash.ToLowerInvariant() -cne $originalIntentHash){throw 'FOREIGN_INTENT_DESTROYED'}
  $foreignJson=ConvertTo-Json -Compress -InputObject ([ordered]@{
   schema=1;operation='EX18_4_SOURCE_ONLY_INSTALL';source_commit=$baseline;package_sha256=$foreignSha
  })
  [IO.File]::WriteAllText($brokenIntent,$foreignJson)
  Assert-ExpectedFailure {Complete-Installation $fakePkg $true} 'INSTALL_INTENT_MISMATCH'
  if(-not (Test-Path -LiteralPath $brokenIntent)){throw 'FOREIGN_VALID_INTENT_DESTROYED'}
  Remove-Item -LiteralPath $brokenIntent -Force
  Write-Host 'NEGATIVE_FOREIGN_TRUNCATED_INTENT=PASS; FOREIGN_VALID_INTENT=PASS'
  $script:root=$savedRoot;$script:app=$savedApp;$script:state=$savedState
  $script:intent=$savedIntent;$script:marker=$savedMarker

  # Counterexample 03: exactly three SIDs is insufficient when service has FullControl.
  $acl=Get-Acl -LiteralPath $bridge
  $serviceRules=@($acl.GetAccessRules($true,$false,[Security.Principal.SecurityIdentifier]) |
    Where-Object {$_.IdentityReference.Value -ceq $serviceSid.Value})
  if($serviceRules.Count -ne 1){throw 'ACL_TEST_INVALID'}
  $null=$acl.RemoveAccessRuleSpecific($serviceRules[0])
  $acl.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new(
   $serviceSid,[Security.AccessControl.FileSystemRights]::FullControl,
   [Security.AccessControl.InheritanceFlags]'ContainerInherit, ObjectInherit',
   [Security.AccessControl.PropagationFlags]::None,
   [Security.AccessControl.AccessControlType]::Allow))
  Set-Acl -LiteralPath $bridge -AclObject $acl
  Assert-ExpectedFailure {Assert-ProtectedAcl $bridge $true $false} 'ACL_EXACT_RIGHTS_REQUIRED'
  Assert-ExpectedFailure {Assert-ExistingAclTree $fixture $fake} 'ACL_EXACT_RIGHTS_REQUIRED'
  Set-ProtectedAcl $bridge $serviceSid $true $false
  Assert-CompleteTree $fixture $fake
  Write-Host 'NEGATIVE_SERVICE_FULLCONTROL_ACL=PASS'

  # Counterexample 05: foreign Win32_Service and altered host fail before execution.
  $expectedExe=$hostFile
  $service=[pscustomobject]@{
   State='Stopped';PathName=('"'+$expectedExe+'"');
   StartName='NT SERVICE\AzIdentResearch';StartMode='Manual'
  }
  Assert-ServiceDescriptor $service $expectedExe
  $service.StartName='LocalSystem'
  Assert-ExpectedFailure {Assert-ServiceDescriptor $service $expectedExe} 'FOREIGN_OR_RUNNING_SERVICE'
  $service.StartName='NT SERVICE\AzIdentResearch'
  $service.PathName='C:\Windows\system32\foreign.exe'
  Assert-ExpectedFailure {Assert-ServiceDescriptor $service $expectedExe} 'FOREIGN_OR_RUNNING_SERVICE'
  [IO.File]::WriteAllText($hostFile,'TAMPERED!')
  Assert-ExpectedFailure {Assert-CompleteTree $fixture $fake} 'MODIFIED_INSTALLED_FILE'
  if(-not (Test-Path -LiteralPath $hostFile)){throw 'TAMPERED_HOST_DESTROYED'}
  Write-Host 'NEGATIVE_FOREIGN_SERVICE=PASS; NEGATIVE_HOST_TAMPER=PASS'

  # IDENT-006D-01 counterexample A: unknown child arrives between the
  # tree preflight and deletion of a parent. Never prompt; never remove child.
  New-Item -ItemType Directory -Path $lateRoot | Out-Null
  Set-ProtectedAcl $lateRoot $serviceSid $true $false
  [IO.File]::WriteAllText($lateUnknown,'PRESERVE_UNKNOWN')
  Assert-ExpectedFailure {Remove-EmptyDirectory $lateRoot} 'DIRECTORY_NOT_EMPTY_OR_IN_USE'
  if(-not (Test-Path -LiteralPath $lateUnknown) -or -not (Test-Path -LiteralPath $lateRoot)){
   throw 'NONEMPTY_DIRECTORY_CHILD_DELETED'
  }
  Write-Host 'NEGATIVE_NONEMPTY_DIRECTORY_DELETE=PASS; UNKNOWN_CHILD_PRESERVED=YES'

  # IDENT-006D-01 counterexample B: crash AFTER intent deletion,
  # BEFORE root removal. Reentry refuses nonempty root and only removes
  # an exactly ACL-protected, empty root with no registered service.
  $script:root=$lateRoot
  $script:app=Join-Path $lateRoot 'app'
  $script:state=Join-Path $lateRoot 'state'
  $script:intent=Join-Path $lateRoot 'install-intent.json'
  $script:marker=Join-Path $lateRoot 'source-only-installation.json'
  Assert-ExpectedFailure {Rollback-KnownOnly $fakePkg} 'UNPROVEN_TERMINAL_ROOT_NOT_EMPTY'
  if(-not (Test-Path -LiteralPath $lateUnknown)){throw 'TERMINAL_RETRY_DESTROYED_UNKNOWN'}
  Remove-Item -LiteralPath $lateUnknown -Force
  Rollback-KnownOnly $fakePkg
  if(Test-Path -LiteralPath $lateRoot){throw 'EMPTY_TERMINAL_ROOT_NOT_REMOVED'}
  $script:root=$savedRoot;$script:app=$savedApp;$script:state=$savedState
  $script:intent=$savedIntent;$script:marker=$savedMarker
  Write-Host 'NEGATIVE_TERMINAL_RETRY_NONEMPTY=PASS; POSITIVE_TERMINAL_RETRY_EMPTY=PASS'

  Write-Host 'CI_SAFETY=PASS; OPEN_FINDINGS=NEGATIVE_TESTED; REAL_IDENT=NONE; SERVICE_INSTALLATION=NONE'
 }finally{
  $script:root=$savedRoot;$script:app=$savedApp;$script:state=$savedState
  $script:intent=$savedIntent;$script:marker=$savedMarker
  foreach($p in @($unknown,$part,$brokenIntent,$file,$hostFile,$tunnelFile)){
   if(Test-Path -LiteralPath $p){Remove-Item -LiteralPath $p -Force}
  }
  if(Test-Path -LiteralPath $lateUnknown){Remove-Item -LiteralPath $lateUnknown -Force}
  if(Test-Path -LiteralPath $lateRoot){
   $null=Assert-Ordinary $lateRoot $true
   Remove-EmptyDirectory $lateRoot
  }
  foreach($p in @($bridge,$hostFolder,$tunnelFolder,(Join-Path $fixture 'app'),$stateTest,$fixture)){
   if(Test-Path -LiteralPath $p){Remove-Item -LiteralPath $p -Force}
  }
 }
}

switch($Mode){
 'CIMigration' {Invoke-CIMigration}
 'MigrationPreflight' {
  Assert-Host $true
  $old=Inspect-Package $OldPackage $ExpectedOldPackageSha256
  try{$new=Inspect-Package $Package $ExpectedPackageSha256
   try{Assert-MigrationPair $old $new $ExpectedNewBundleCommit
    Invoke-AclPreflight
    Assert-MigrationBaseline $old $false
    if(Test-Path -LiteralPath $migrationStage){throw 'MIGRATION_STAGE_EXISTS'}
    Write-Host 'MIGRATION_PREFLIGHT=PASS; TARGET_UNMODIFIED=YES; SERVICE=STOPPED'
   }finally{Remove-Item -LiteralPath $new.temp -Recurse -Force -ErrorAction SilentlyContinue}
  }finally{Remove-Item -LiteralPath $old.temp -Recurse -Force -ErrorAction SilentlyContinue}
 }
 'MigratePartial' {
  Assert-Host $true
  if($ApprovalPhrase -cne 'AZ-IDENT-EX18-4-AUDITED-PARTIAL-MIGRATION'){throw 'MIGRATION_NOT_AUTHORIZED'}
  $old=Inspect-Package $OldPackage $ExpectedOldPackageSha256
  try{$new=Inspect-Package $Package $ExpectedPackageSha256
   try{Assert-MigrationPair $old $new $ExpectedNewBundleCommit
    Invoke-AclPreflight
    Apply-PartialMigration $old $new $false ''
   }finally{Remove-Item -LiteralPath $new.temp -Recurse -Force -ErrorAction SilentlyContinue}
  }finally{Remove-Item -LiteralPath $old.temp -Recurse -Force -ErrorAction SilentlyContinue}
 }
 'MigrationRecover' {
  Assert-Host $true
  if($ApprovalPhrase -cne 'AZ-IDENT-EX18-4-AUDITED-MIGRATION-RECOVER'){throw 'MIGRATION_RECOVER_NOT_AUTHORIZED'}
  $old=Inspect-Package $OldPackage $ExpectedOldPackageSha256
  try{$new=Inspect-Package $Package $ExpectedPackageSha256
   try{Assert-MigrationPair $old $new $ExpectedNewBundleCommit
    Invoke-AclPreflight
    Recover-PartialMigration $old $new $false
   }finally{Remove-Item -LiteralPath $new.temp -Recurse -Force -ErrorAction SilentlyContinue}
  }finally{Remove-Item -LiteralPath $old.temp -Recurse -Force -ErrorAction SilentlyContinue}
 }
 'MigrationRollback' {
  Assert-Host $true
  if($ApprovalPhrase -cne 'AZ-IDENT-EX18-4-AUDITED-MIGRATION-ROLLBACK'){throw 'MIGRATION_ROLLBACK_NOT_AUTHORIZED'}
  $old=Inspect-Package $OldPackage $ExpectedOldPackageSha256
  try{$new=Inspect-Package $Package $ExpectedPackageSha256
   try{Assert-MigrationPair $old $new $ExpectedNewBundleCommit
    Invoke-AclPreflight
    Rollback-PartialMigration $old $new $false
   }finally{Remove-Item -LiteralPath $new.temp -Recurse -Force -ErrorAction SilentlyContinue}
  }finally{Remove-Item -LiteralPath $old.temp -Recurse -Force -ErrorAction SilentlyContinue}
 }
 'MigrationVerify' {
  Assert-Host $true
  $old=Inspect-Package $OldPackage $ExpectedOldPackageSha256
  try{$new=Inspect-Package $Package $ExpectedPackageSha256
   try{Assert-MigrationPair $old $new $ExpectedNewBundleCommit
    Invoke-AclPreflight
    Verify-PartialMigration $old $new $false
   }finally{Remove-Item -LiteralPath $new.temp -Recurse -Force -ErrorAction SilentlyContinue}
  }finally{Remove-Item -LiteralPath $old.temp -Recurse -Force -ErrorAction SilentlyContinue}
 }

 'CIInspect' {
  if($env:GITHUB_ACTIONS -cne 'true'){throw 'CI_ONLY'}
  $pkg=Inspect-Package $Package $ExpectedPackageSha256
  try{Write-Host "CI_PACKAGE_INSPECT=PASS; SHA256=$($pkg.sha); SQL=NONE; SERVICE=NONE"}finally{
   Remove-Item -LiteralPath $pkg.temp -Recurse -Force -ErrorAction SilentlyContinue
  }
 }
 'CISafety' {Invoke-CISafety}
 'Preflight' {
  Assert-Host $true
  if((Test-Path -LiteralPath $root) -or (Assert-ServiceOwned $true)){throw 'EXISTING_INSTALLATION_REQUIRES_RECOVERY'}
  $pkg=Inspect-Package $Package $ExpectedPackageSha256
  try{
   Invoke-AclPreflight
   Write-Host "PACKAGE_PREFLIGHT=PASS; SHA256=$($pkg.sha); TARGET_CHANGED=NO"
  }finally{Remove-Item -LiteralPath $pkg.temp -Recurse -Force -ErrorAction SilentlyContinue}
 }
 'Apply' {
  Assert-Host $true
  if($ApprovalPhrase -cne 'AZ-IDENT-EX18-4-SOURCE-AUDITED-APPLY'){throw 'APPLY_NOT_AUTHORIZED'}
  if((Test-Path -LiteralPath $root) -or (Assert-ServiceOwned $true)){throw 'EXISTING_INSTALLATION_NO_OVERWRITE'}
  $pkg=Inspect-Package $Package $ExpectedPackageSha256
  try{
   Invoke-AclPreflight
   Complete-Installation $pkg $false
  }finally{Remove-Item -LiteralPath $pkg.temp -Recurse -Force -ErrorAction SilentlyContinue}
 }
 'Recover' {
  Assert-Host $true
  if($ApprovalPhrase -cne 'AZ-IDENT-EX18-4-AUDITED-RECOVER'){throw 'RECOVERY_NOT_AUTHORIZED'}
  $pkg=Inspect-Package $Package $ExpectedPackageSha256
  try{
   Invoke-AclPreflight
   Complete-Installation $pkg $true
  }finally{Remove-Item -LiteralPath $pkg.temp -Recurse -Force -ErrorAction SilentlyContinue}
 }
 'Verify' {
  Assert-Host $true
  # The host binary is untrusted until its exact packaged SHA256, ACL,
  # complete installed tree and Win32_Service descriptor have all passed.
  $pkg=Inspect-Package $Package $ExpectedPackageSha256
  try{
   Invoke-AclPreflight
   $null=Assert-Ordinary $root $true
   $null=Assert-Journal $pkg.sha $false
   $null=Assert-Marker $pkg.sha $false
   Assert-CompleteTree $root $pkg.manifest
   $null=Assert-ServiceOwned $false
   $expected=(Get-ManagedMap $pkg.manifest)['app/host/AzIdentResearchHost.exe']
   $exe=Join-Path $app 'host\AzIdentResearchHost.exe'
   Assert-PayloadDigest $exe $expected 'HOST_SHA256_MISMATCH'
   & $exe '--verify-staging'
   if($LASTEXITCODE -ne 0){throw 'HOST_LAYOUT_INVALID'}
   Write-Host 'INSTALL_VERIFY=PASS; SERVICE=STOPPED; HOST_SHA256=PASS; MANIFEST=PASS; ACL=PASS; SQL_CONNECTION=NONE; TUNNEL_NOT_STARTED_BY_VERIFY=YES'
  }finally{Remove-Item -LiteralPath $pkg.temp -Recurse -Force -ErrorAction SilentlyContinue}
 }
 'Rollback' {
  Assert-Host $true
  if($ApprovalPhrase -cne 'AZ-IDENT-EX18-4-UNPROVISIONED-ROLLBACK'){throw 'ROLLBACK_NOT_AUTHORIZED'}
  $pkg=Inspect-Package $Package $ExpectedPackageSha256
  try{
   Invoke-AclPreflight
   Rollback-KnownOnly $pkg
  }finally{Remove-Item -LiteralPath $pkg.temp -Recurse -Force -ErrorAction SilentlyContinue}
 }
}
