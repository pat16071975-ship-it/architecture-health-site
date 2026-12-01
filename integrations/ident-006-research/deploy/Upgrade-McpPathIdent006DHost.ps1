# SOURCE ONLY: THIRD guarded Windows host upgrade (PR286 Go MCP path fix) on provisioned EX-18-4.
# NOT approved for physical deployment. Never copies/moves SQL or tunnel secrets.
# Replaces the Windows host directory only, not bridge, tunnel, service or IDENT.
[CmdletBinding()]
param(
 [ValidateSet('Preflight','Apply','Verify','Rollback','Recover','CISynthetic','CIPackage')]
 [string]$Mode='Preflight',
 [string]$OriginalPackage,
 [string]$PreviousPackage,
 [string]$OldPackage,
 [string]$NewPackage,
 [string]$ApprovalPhrase
)
Set-StrictMode -Version Latest
$ErrorActionPreference='Stop'
$oldZipSha='2a3c7ebed4e9184d8b4716e6afb17037129a5d91e8be5f7a15f4e45fc0428d08'
$firstUpgradeZipSha='b317a435b1b273c40999ef23e168c73a232ece844a0aef8b557292f63a122dd9'
$originalInstallZipSha='d907d4c4ae2e8712435a1bee9244747caf803526e8b947fa934c1c780dee38a4'
$originalInstallCommit='9df97f2a83567d53a35cf9c5b4cfa1aa0004645d'
$originalInstallTree='d80e4f5012b396261a01fbc5e2803299684abe70'
$newZipSha='324605599df47f2966545314e55eb7dd20e77eda6ab2066a009b4f8b24a60718'
$oldCommit='508ee87720b95ff8cc5a82eb359e6f215f9c5ec9'
$previousCommit='5493254e62eb8b709828d978640547ec61c240d2'
$newCommit='2812e0c020b84a81c1dd6604f85a21de8e477b9b'
$oldTree='3dc11f031f7d65614eae92364fd5bae2ce75fbe9'
$previousTree='93f193596b94686a86617d2bed2e89c4eb389225'
$newTree='64f1b396309a12fca47ba8e00ad2f65dc4ff5894'
$oldExeSha='a593580a234d6b10e897ba1206beeea6d3fc4c599c3da3eb3ef530b9c3fe3b65'
$oldDllSha='319e90744063a8126a43cdcf99860fa7896fb417d11f7d7fa3f67addaa3c65aa'
$newExeSha='03cb6911fb5985a5d73143dc0f240d2fe8326d014a8c4f147a240bf0b6b11076'
$newDllSha='6910d58dd6efe3498059da5825c30118a282b39765845224fb4aeba724df7fe1'
$root=Join-Path ([Environment]::GetFolderPath('ProgramFiles')) 'AZ-IDENT-RESEARCH'
$app=Join-Path $root 'app'
$hostDir=Join-Path $app 'host'
$stage=Join-Path $app 'host-ident006d-mcppath-stage'
$backup=Join-Path $app 'host-ident006d-mcppath-backup'
$intent=Join-Path $app 'host-ident006d-mcppath-intent.json'
$complete=Join-Path $app 'host-ident006d-mcppath-complete.json'
$rollbackReceipt=Join-Path $app 'host-ident006d-mcppath-rollback.json'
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
 $allowed=@('payload/host/AzIdentResearchHost.dll','payload/host/AzIdentResearchHost.exe')
 $changed=@()
 foreach($n in $old.files.Keys){
  if(-not $new.files.ContainsKey($n)){Stop-Unsafe 'UNEXPECTED_BUNDLE_PATH'}
  $a=$old.files[$n];$b=$new.files[$n]
  if($a.sha256 -cne $b.sha256){
   if($n -cnotin $allowed){Stop-Unsafe 'UNAPPROVED_BUNDLE_DIFF'}
   $changed+=$n
  }
  if($a.length -ne $b.length -and $n -cnotin $allowed){Stop-Unsafe 'UNAPPROVED_BUNDLE_LENGTH'}
 }
 if('payload/host/AzIdentResearchHost.dll' -cnotin $changed){Stop-Unsafe 'DIAGNOSTIC_DLL_NOT_CHANGED'}
 if($old.files['payload/host/AzIdentResearchHost.exe'].sha256 -cne $oldExeSha -or
    $new.files['payload/host/AzIdentResearchHost.exe'].sha256 -cne $newExeSha -or
    $old.files['payload/host/AzIdentResearchHost.dll'].sha256 -cne $oldDllSha -or
    $new.files['payload/host/AzIdentResearchHost.dll'].sha256 -cne $newDllSha){Stop-Unsafe 'HOST_BINARY_PIN'}
}
function Host-Map($bundle){
 $map=[Collections.Generic.Dictionary[string,object]]::new([StringComparer]::OrdinalIgnoreCase)
 foreach($n in $bundle.files.Keys){
  if($n.StartsWith('payload/host/',[StringComparison]::Ordinal)){
   $short=$n.Substring(13)
   if($short -notmatch '^[A-Za-z0-9._-]+$' -or $map.ContainsKey($short)){Stop-Unsafe 'HOST_PATH'}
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
  $null=$expected.Remove($sid)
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
 if($install.package_sha256 -cne $originalInstallZipSha -or
    $marker.package_sha256 -cne $originalInstallZipSha -or
    $marker.migrated_from_sha256 -cne '05bdf444266d3941c5a6f88ba9a61366eae369f0e3e2197c46c3fdd9d2a424fb' -or
    $marker.service -cne 'AzIdentResearch' -or
    $marker.source_only -cne $true){Stop-Unsafe 'INSTALL_PROVENANCE'}
 $oldBackup=$root+'-ident006d-old-backup'
 Assert-PlainPath $oldBackup $true
}
# Preserve the completed PR280 receipt pair and backup from the prior stage.
# Never reuse those paths for the second host upgrade.
function Previous-ReceiptText($secretProof){
 $proof=(Canonical-Receipt $secretProof).secrets
 $record=[ordered]@{
  schema=1
  old_zip=$originalInstallZipSha
  new_zip=$firstUpgradeZipSha
  old_commit='9df97f2a83567d53a35cf9c5b4cfa1aa0004645d'
  new_commit=$previousCommit
  secrets=$proof
 }
 return (ConvertTo-Json -InputObject $record -Depth 7 -Compress)
}
function Assert-PreviousUpgrade([string]$rootDir,$secretProof,$originalHostMap,[bool]$checkAcl){
 $prevBackup=Join-Path $rootDir 'host-ident006d-upgrade-backup'
 $prevIntent=Join-Path $rootDir 'host-ident006d-upgrade-intent.json'
 $prevComplete=Join-Path $rootDir 'host-ident006d-upgrade-complete.json'
 $prevStage=Join-Path $rootDir 'host-ident006d-upgrade-stage'
 $prevRollback=Join-Path $rootDir 'host-ident006d-upgrade-rollback.json'
 foreach($p in @($prevStage,$prevRollback,($prevIntent+'.pending'),($prevComplete+'.pending'),($prevRollback+'.pending'))){
  if(Test-Path -LiteralPath $p){Stop-Unsafe 'PREVIOUS_UPGRADE_INCOMPLETE_OR_ROLLED_BACK'}
 }
 Assert-PlainPath $prevBackup $true
 if($checkAcl){Assert-Acl $prevBackup $true}else{Assert-SyntheticPath $prevBackup}
 # IDENT-283-02: prior PR280 backup must exactly match all original
 # manifest paths, lengths and SHA256 hashes, never just directory ACL.
 Assert-HostTree $prevBackup $originalHostMap $checkAcl
 $expected=Previous-ReceiptText $secretProof
 foreach($p in @($prevIntent,$prevComplete)){
  Assert-PlainPath $p $false
  if($checkAcl){Assert-Acl $p $false}else{Assert-SyntheticPath $p}
  $bytes=[IO.File]::ReadAllBytes($p)
  if($bytes.Length -lt 100 -or $bytes.Length -gt 4096){Stop-Unsafe 'PREVIOUS_RECEIPT_LENGTH'}
  try{$actual=[Text.UTF8Encoding]::new($false,$true).GetString($bytes)}
  catch{Stop-Unsafe 'PREVIOUS_RECEIPT_ENCODING'}
  if($actual -cne $expected){Stop-Unsafe 'PREVIOUS_RECEIPT_MISMATCH'}
 }
 return 'PREVIOUS_UPGRADE=PINNED'
}
# Immutable PR283 predecessor (the second protected physical upgrade).
# Neither its original journal nor its host-ident006d-diag-backup may be
# modified/reused. Read and verify exact canonical receipts and EVERY backed-up
# host file against the pinned 5493254e package before third-stage operations.
function Previous-DiagnosticReceiptText($secretProof){
 $proof=(Canonical-Receipt $secretProof).secrets
 $record=[ordered]@{
  schema=1
  old_zip=$firstUpgradeZipSha
  new_zip=$oldZipSha
  old_commit=$previousCommit
  new_commit=$oldCommit
  secrets=$proof
 }
 return (ConvertTo-Json -InputObject $record -Depth 7 -Compress)
}
function Assert-PreviousDiagnosticUpgrade([string]$rootDir,$secretProof,$previousHostMap,[bool]$checkAcl){
 $prevBackup=Join-Path $rootDir 'host-ident006d-diag-backup'
 $prevIntent=Join-Path $rootDir 'host-ident006d-diag-intent.json'
 $prevComplete=Join-Path $rootDir 'host-ident006d-diag-complete.json'
 $prevStage=Join-Path $rootDir 'host-ident006d-diag-stage'
 $prevRollback=Join-Path $rootDir 'host-ident006d-diag-rollback.json'
 foreach($p in @($prevStage,$prevRollback,($prevIntent+'.pending'),($prevComplete+'.pending'),($prevRollback+'.pending'))){
  if(Test-Path -LiteralPath $p){Stop-Unsafe 'PREVIOUS_DIAG_INCOMPLETE_OR_ROLLED_BACK'}
 }
 Assert-PlainPath $prevBackup $true
 if($checkAcl){Assert-Acl $prevBackup $true}else{Assert-SyntheticPath $prevBackup}
 Assert-HostTree $prevBackup $previousHostMap $checkAcl
 $expected=Previous-DiagnosticReceiptText $secretProof
 foreach($p in @($prevIntent,$prevComplete)){
  Assert-PlainPath $p $false
  if($checkAcl){Assert-Acl $p $false}else{Assert-SyntheticPath $p}
  $bytes=[IO.File]::ReadAllBytes($p)
  if($bytes.Length -lt 100 -or $bytes.Length -gt 4096){Stop-Unsafe 'PREVIOUS_DIAG_RECEIPT_LENGTH'}
  try{$actual=[Text.UTF8Encoding]::new($false,$true).GetString($bytes)}
  catch{Stop-Unsafe 'PREVIOUS_DIAG_RECEIPT_ENCODING'}
  if($actual -cne $expected){Stop-Unsafe 'PREVIOUS_DIAG_RECEIPT_MISMATCH'}
 }
 return 'PREVIOUS_DIAGNOSTIC=PINNED'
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
 foreach($p in @($stage,$backup,$intent,$complete, $rollbackReceipt, ($intent+'.pending'),($complete+'.pending'),($rollbackReceipt+'.pending'))){
  if(Test-Path -LiteralPath $p){Stop-Unsafe 'UPGRADE_ALREADY_PREPARED'}
 }
}
# Canonical, complete and byte-exact receipts: malformed, duplicate, extra,
# escaped-key or divergent JSON is never silently accepted by ConvertFrom-Json.
function Canonical-Receipt($secrets){
 $items=[ordered]@{}
 $count=if($secrets -is [System.Collections.IDictionary]){$secrets.Count}else{@($secrets.PSObject.Properties).Count}
 if($count -ne $secretNames.Count){Stop-Unsafe 'RECEIPT_SECRET_FIELDS'}
 foreach($name in $secretNames){
  $val=if($secrets -is [System.Collections.IDictionary]){
   if(-not $secrets.Contains($name)){Stop-Unsafe 'RECEIPT_SECRET_FIELDS'}
   $secrets[$name]
  }else{
   $prop=$secrets.PSObject.Properties[$name]
   if($null -eq $prop){Stop-Unsafe 'RECEIPT_SECRET_FIELDS'}
   $prop.Value
  }
  if($val -isnot [string] -or $val -cnotmatch '^[a-f0-9]{64}$'){Stop-Unsafe 'RECEIPT_SECRET_FORMAT'}
  $items[$name]=$val
 }
 return [ordered]@{
  schema=1;old_zip=$oldZipSha;new_zip=$newZipSha;
  old_commit=$oldCommit;new_commit=$newCommit;secrets=$items
 }
}
function Receipt-Text($secrets){
 return (ConvertTo-Json -InputObject (Canonical-Receipt $secrets) -Depth 7 -Compress)
}
function Parse-Receipt([string]$raw){
 if($null -eq $raw -or $raw.Length -lt 100 -or $raw.Length -gt 4096){Stop-Unsafe 'RECEIPT_FORMAT'}
 try{$j=ConvertFrom-Json -InputObject $raw -ErrorAction Stop}
 catch{Stop-Unsafe 'RECEIPT_PARSE'}
 try{
  if($null -eq $j -or $j.schema -ne 1 -or
     $j.old_zip -cne $oldZipSha -or $j.new_zip -cne $newZipSha -or
     $j.old_commit -cne $oldCommit -or $j.new_commit -cne $newCommit){Stop-Unsafe 'RECEIPT_PROVENANCE'}
  $canonical=Receipt-Text $j.secrets
 }catch{Stop-Unsafe 'RECEIPT_PROVENANCE'}
 if($raw -cne $canonical){Stop-Unsafe 'RECEIPT_NONCANONICAL'}
 return $j
}
function Assert-SyntheticPath([string]$path){
 if($env:GITHUB_ACTIONS -cne 'true' -or -not $env:RUNNER_TEMP){Stop-Unsafe 'CI_ONLY'}
 $anchor=[IO.Path]::GetFullPath($env:RUNNER_TEMP).TrimEnd('\')+'\ident006d-upgrade-ci-'
 if(-not ([IO.Path]::GetFullPath($path)).StartsWith($anchor,[StringComparison]::OrdinalIgnoreCase)){
  Stop-Unsafe 'CI_PATH_SCOPE'
 }
}
# IDENT-283-01-R1: rollback.pending must have its protected DACL at
# CreateNew itself. SECURITY_ATTRIBUTES passes a preverified self-relative
# security descriptor to Windows CreateFileW; there is NO CreateNew -> Set-Acl
# interval. This also protects other journal receipts using Write-Record.
function Assert-SyntheticSecurePending([string]$path){
 Assert-SyntheticPath $path
 Assert-PlainPath $path $false
 $a=Get-Acl -LiteralPath $path -ErrorAction Stop
 $identity=[Security.Principal.WindowsIdentity]::GetCurrent().User.Value
 if(-not $a.AreAccessRulesProtected -or
    $a.GetOwner([Security.Principal.SecurityIdentifier]).Value -cne $identity){
  Stop-Unsafe 'CI_ATOMIC_PENDING_OWNER_OR_INHERITANCE'
 }
 $rules=@($a.GetAccessRules($true,$false,[Security.Principal.SecurityIdentifier]))
 if($rules.Count -ne 1 -or $rules[0].IdentityReference.Value -cne $identity -or
    $rules[0].IsInherited -or
    $rules[0].AccessControlType -ne [Security.AccessControl.AccessControlType]::Allow -or
    $rules[0].InheritanceFlags -ne [Security.AccessControl.InheritanceFlags]::None -or
    $rules[0].PropagationFlags -ne [Security.AccessControl.PropagationFlags]::None -or
    [int]$rules[0].FileSystemRights -ne [int][Security.AccessControl.FileSystemRights]::FullControl){
  Stop-Unsafe 'CI_ATOMIC_PENDING_ACL'
 }
}
function Atomic-CreatePending([string]$path,[bool]$checkAcl){
 if(-not $checkAcl){Assert-SyntheticPath $path}
 if(Test-Path -LiteralPath $path){Stop-Unsafe 'JOURNAL_PENDING_EXISTS'}
 if(-not ('AzIdent283AtomicPendingR1' -as [type])){
  Add-Type -ErrorAction Stop -TypeDefinition @'
using System;
using System.IO;
using System.Runtime.InteropServices;
using Microsoft.Win32.SafeHandles;
public static class AzIdent283AtomicPendingR1
{
    [StructLayout(LayoutKind.Sequential)]
    private struct SecurityAttributes
    {
        public int nLength;
        public IntPtr lpSecurityDescriptor;
        [MarshalAs(UnmanagedType.Bool)] public bool bInheritHandle;
    }
    [DllImport("kernel32.dll", CharSet=CharSet.Unicode, EntryPoint="CreateFileW", SetLastError=true)]
    private static extern SafeFileHandle CreateFile(
        [MarshalAs(UnmanagedType.LPWStr)] string path,
        uint access, uint share, ref SecurityAttributes security,
        uint disposition, uint flags, IntPtr template);
    public static void CreateNew(string path, byte[] descriptor)
    {
        if (descriptor==null || descriptor.Length<20 || descriptor.Length>8192)
            throw new InvalidOperationException("BAD_SECURITY_DESCRIPTOR");
        IntPtr raw=Marshal.AllocHGlobal(descriptor.Length);
        try
        {
            Marshal.Copy(descriptor,0,raw,descriptor.Length);
            var attributes=new SecurityAttributes{
                nLength=Marshal.SizeOf(typeof(SecurityAttributes)),
                lpSecurityDescriptor=raw, bInheritHandle=false
            };
            using(var h=CreateFile(path,0x40000000U,0,ref attributes,1U,0x80U,IntPtr.Zero))
            {
                if(h.IsInvalid)
                    throw new System.ComponentModel.Win32Exception(Marshal.GetLastWin32Error());
                using(var file=new FileStream(h,FileAccess.Write))
                    file.Flush(true);
            }
        }
        finally{Marshal.FreeHGlobal(raw);}
    }
}
'@
 }
 $acl=$null
 if($checkAcl){
  $template=Join-Path $root 'source-only-installation.json'
  Assert-PlainPath $template $false
  Assert-Acl $template $false
  $acl=Get-Acl -LiteralPath $template -ErrorAction Stop
 }else{
  $acl=[Security.AccessControl.FileSecurity]::new()
  $self=[Security.Principal.WindowsIdentity]::GetCurrent().User
  $acl.SetOwner($self)
  $acl.SetAccessRuleProtection($true,$false)
  $allow=[Security.AccessControl.FileSystemAccessRule]::new(
   $self,[Security.AccessControl.FileSystemRights]::FullControl,
   [Security.AccessControl.AccessControlType]::Allow)
  $acl.AddAccessRule($allow)
 }
 try{[AzIdent283AtomicPendingR1]::CreateNew($path,$acl.GetSecurityDescriptorBinaryForm())}
 catch{Stop-Unsafe 'ATOMIC_PENDING_CREATE_FAILED'}
}
function Write-Record([string]$path,$data,[bool]$checkAcl=$true,[string]$ciFault=''){
 if(Test-Path -LiteralPath $path){Stop-Unsafe 'JOURNAL_EXISTS'}
 $raw=Receipt-Text $data.secrets
 $pending=$path+'.pending'
 if(-not $checkAcl){Assert-SyntheticPath $path}
 if($ciFault){
  if($checkAcl -or $ciFault -cnotin @('after-create','after-partial-write')){
   Stop-Unsafe 'FAULT_INJECTION_FORBIDDEN'
  }
  Assert-SyntheticPath $path
 }
 if(Test-Path -LiteralPath $pending){
  Assert-PlainPath $pending $false
  if($checkAcl){Assert-Acl $pending $false}
  $bytes=[IO.File]::ReadAllBytes($pending)
  if($bytes.Length -gt 4096){Stop-Unsafe 'PENDING_RECEIPT_OVERSIZE'}
  try{$existing=[Text.UTF8Encoding]::new($false,$true).GetString($bytes)}
  catch{Stop-Unsafe 'PENDING_RECEIPT_ENCODING'}
  if($existing -cne $raw){Stop-Unsafe 'PENDING_RECEIPT_MISMATCH'}
 }else{
  $bytes=[Text.UTF8Encoding]::new($false).GetBytes($raw)
  # Protected ACL is provided DURING CreateNew, with no later Set-Acl.
  # Inject the zero-byte fault immediately upon return from secure creation.
  Atomic-CreatePending $pending $checkAcl
  if($ciFault -ceq 'after-create'){throw 'CI_SYNTHETIC_CRASH'}
  if($checkAcl){Assert-Acl $pending $false}
  else{Assert-SyntheticSecurePending $pending}
  $out=[IO.FileStream]::new($pending,[IO.FileMode]::Open,[IO.FileAccess]::Write,[IO.FileShare]::None)
  try{
   if($ciFault -ceq 'after-partial-write'){
    $partial=[Math]::Max(1,$bytes.Length-17)
    $out.Write($bytes,0,$partial)
    $out.Flush($true)
    throw 'CI_SYNTHETIC_CRASH'
   }
   $out.Write($bytes,0,$bytes.Length)
   $out.Flush($true)
  }finally{$out.Dispose()}
 }
 Assert-PlainPath $pending $false
 if($checkAcl){Assert-Acl $pending $false}
 [IO.File]::Move($pending,$path)
 if($checkAcl){Assert-Acl $path $false}
 $null=Read-Record $path $checkAcl
}
function Read-Record([string]$path,[bool]$checkAcl=$true){
 Assert-PlainPath $path $false
 if($checkAcl){Assert-Acl $path $false}
 else{Assert-SyntheticPath $path}
 $bytes=[IO.File]::ReadAllBytes($path)
 if($bytes.Length -lt 100 -or $bytes.Length -gt 4096){Stop-Unsafe 'RECEIPT_FORMAT'}
 $raw=[Text.UTF8Encoding]::new($false,$true).GetString($bytes)
 return (Parse-Receipt $raw)
}
function Assert-ReceiptPair($source,$other){
 $a=Receipt-Text $source.secrets
 $b=Receipt-Text $other.secrets
 if($a -cne $b){Stop-Unsafe 'INCONSISTENT_RECEIPTS'}
}
function Classify-CompletionText([string]$raw,$source){
 try{
  $c=Parse-Receipt $raw
  Assert-ReceiptPair $source $c
  return @{present=$true;corrupt=$false}
 }catch{
  # Only syntactically corrupt or truncated completion receipts may be
  # retained while explicitly authorized Recover validates both host trees.
  # Valid conflicting receipts, duplicate keys and tampering are hard STOP.
  if($_.Exception.Message -cne 'STOP_RECEIPT_PARSE' -and
     $_.Exception.Message -cne 'STOP_RECEIPT_FORMAT'){throw}
  # A broken complete is recoverable only when it is a literal truncated
  # prefix of the expected canonical intent. This blocks duplicate-key JSON,
  # conflicting field values and forged malformed receipts from bypassing
  # the cross-receipt consistency requirement.
  $expected=Receipt-Text $source.secrets
  if($raw.Length -ge $expected.Length -or
     -not $expected.StartsWith($raw,[StringComparison]::Ordinal)){Stop-Unsafe 'RECEIPT_UNTRUSTED_CORRUPTION'}
  return @{present=$true;corrupt=$true}
 }
}
function Read-CompletionForRecovery($source){
 if(-not (Test-Path -LiteralPath $complete)){return @{present=$false;corrupt=$false}}
 Assert-PlainPath $complete $false
 Assert-Acl $complete $false
 $bytes=[IO.File]::ReadAllBytes($complete)
 if($bytes.Length -gt 4096){Stop-Unsafe 'RECEIPT_OVERSIZE'}
 try{$raw=[Text.UTF8Encoding]::new($false,$true).GetString($bytes)}
 catch{Stop-Unsafe 'RECEIPT_ENCODING'}
 return (Classify-CompletionText $raw $source)
}
function Assert-ReceiptPendingAbsent {
 foreach($p in @(($intent+'.pending'),($complete+'.pending'),($rollbackReceipt+'.pending'))){
  if(Test-Path -LiteralPath $p){Stop-Unsafe 'PENDING_RECEIPT_REQUIRES_RECOVERY'}
 }
}
function Promote-Pending([string]$path,$source){
 $pending=$path+'.pending'
 if(-not (Test-Path -LiteralPath $pending)){return}
 if(Test-Path -LiteralPath $path){Stop-Unsafe 'PENDING_RECEIPT_CONFLICT'}
 Assert-PlainPath $pending $false
 Assert-Acl $pending $false
 if([IO.File]::ReadAllText($pending,[Text.UTF8Encoding]::new($false,$true)) -cne (Receipt-Text $source.secrets)){
  Stop-Unsafe 'PENDING_RECEIPT_MISMATCH'
 }
 [IO.File]::Move($pending,$path)
 Assert-Acl $path $false
}
# An interrupted complete.pending is evidence, never a trusted completion.
# Only a strict byte-prefix of the current canonical intent is attributable
# to this write; a foreign, altered or noncanonical file triggers STOP.
function Inspect-IncompleteCompletion([string]$pendingPath,$source,[bool]$checkAcl){
 Assert-PlainPath $pendingPath $false
 if($checkAcl){Assert-Acl $pendingPath $false}else{Assert-SyntheticPath $pendingPath}
 $rawBytes=[IO.File]::ReadAllBytes($pendingPath)
 $expected=Receipt-Text $source.secrets
 if($rawBytes.Length -gt [Text.Encoding]::UTF8.GetByteCount($expected) -or $rawBytes.Length -gt 4096){
  Stop-Unsafe 'PENDING_COMPLETE_UNTRUSTED'
 }
 try{$raw=[Text.UTF8Encoding]::new($false,$true).GetString($rawBytes)}
 catch{Stop-Unsafe 'PENDING_COMPLETE_UNTRUSTED'}
 if(-not $expected.StartsWith($raw,[StringComparison]::Ordinal)){
  Stop-Unsafe 'PENDING_COMPLETE_UNTRUSTED'
 }
 # Even a complete matching pending is uncommitted; never promote it as
 # "complete". Preserve the original file byte-for-byte for later inspection.
 return (Sha-File $pendingPath)
}
# An interrupted rollback.pending is uncommitted evidence, not proof of
# rollback. Inspect it before ANY host rename. Only a byte-exact canonical
# prefix of the verified intent can be retained as our interrupted write.
function Inspect-PendingRollback([string]$path,$source,[bool]$checkAcl){
 if(-not (Test-Path -LiteralPath $path)){
  return @{present=$false;partial=$false;sha=$null;evidence=$null}
 }
 Assert-PlainPath $path $false
 if($checkAcl){Assert-Acl $path $false}else{Assert-SyntheticPath $path}
 $bytes=[IO.File]::ReadAllBytes($path)
 $expected=Receipt-Text $source.secrets
 if($bytes.Length -gt [Text.Encoding]::UTF8.GetByteCount($expected) -or $bytes.Length -gt 4096){
  Stop-Unsafe 'PENDING_ROLLBACK_UNTRUSTED'
 }
 try{$raw=[Text.UTF8Encoding]::new($false,$true).GetString($bytes)}
 catch{Stop-Unsafe 'PENDING_ROLLBACK_UNTRUSTED'}
 if(-not $expected.StartsWith($raw,[StringComparison]::Ordinal)){
  Stop-Unsafe 'PENDING_ROLLBACK_UNTRUSTED'
 }
 $sha=Sha-File $path
 $partial=$raw.Length -lt $expected.Length
 $evidence=$null
 if($partial){
  $evidence=$path+'.interrupted-'+$sha
  if(Test-Path -LiteralPath $evidence){Stop-Unsafe 'PENDING_ROLLBACK_EVIDENCE_CONFLICT'}
 }
 return @{present=$true;partial=$partial;sha=$sha;evidence=$evidence}
}
# IDENT-283-01: an ordinary committed Rollback may crash while writing
# rollback.pending. Never try to promote a truncated pending file.
# Verify both exact host trees before touching a pending receipt; preserve
# interrupted bytes as separately named immutable evidence on partial writes.
# Repeated recovery must never overwrite/delete any foreign evidence.
function Finalize-RollbackReceipt([string]$h,[string]$st,[string]$bak,
 [string]$receiptPath,$source,$oldMap,$newMap,[bool]$checkAcl,
 [scriptblock]$guard,[bool]$allowAbsentPending=$false,[string]$fault=''){
 if($fault -and ($checkAcl -or $fault -cne 'after-evidence-move')){
  Stop-Unsafe 'FAULT_INJECTION_FORBIDDEN'
 }
 $pendingPath=$receiptPath+'.pending'
 $finalExists=Test-Path -LiteralPath $receiptPath
 $pendingExists=Test-Path -LiteralPath $pendingPath
 if($finalExists -and $pendingExists){Stop-Unsafe 'ROLLBACK_RECEIPT_CONFLICT'}
 if(-not $finalExists -and -not $pendingExists -and -not $allowAbsentPending){
  Stop-Unsafe 'ROLLBACK_RECEIPT_NOT_FOUND'
 }
 $pending=$null
 if($pendingExists){$pending=Inspect-PendingRollback $pendingPath $source $checkAcl}
 if(Test-Path -LiteralPath $bak){Stop-Unsafe 'ROLLBACK_BACKUP_CONFLICT'}
 Assert-HostTree $h $oldMap $checkAcl
 Assert-HostTree $st $newMap $checkAcl
 & $guard
 if($finalExists){
  $rb=Read-Record $receiptPath $checkAcl
  Assert-ReceiptPair $source $rb
  return 'ALREADY_RESTORED'
 }
 if($pendingExists){
  Assert-PlainPath $pendingPath $false
  if($checkAcl){Assert-Acl $pendingPath $false}else{Assert-SyntheticPath $pendingPath}
  if((Sha-File $pendingPath) -cne $pending.sha){Stop-Unsafe 'PENDING_ROLLBACK_CHANGED'}
  if($pending.partial){
   if(Test-Path -LiteralPath $pending.evidence){Stop-Unsafe 'PENDING_ROLLBACK_EVIDENCE_CONFLICT'}
   & $guard
   if((Sha-File $pendingPath) -cne $pending.sha){Stop-Unsafe 'PENDING_ROLLBACK_CHANGED'}
   [IO.File]::Move($pendingPath,$pending.evidence)
   Assert-PlainPath $pending.evidence $false
   if($checkAcl){Assert-Acl $pending.evidence $false}else{Assert-SyntheticPath $pending.evidence}
   if((Sha-File $pending.evidence) -cne $pending.sha){Stop-Unsafe 'PENDING_ROLLBACK_EVIDENCE_CHANGED'}
   if($fault -ceq 'after-evidence-move'){throw 'CI_SYNTHETIC_CRASH'}
   Write-Record $receiptPath $source $checkAcl
  }else{
   # Full canonical bytes may be promoted only after layout + secrets check.
   [IO.File]::Move($pendingPath,$receiptPath)
   if($checkAcl){Assert-Acl $receiptPath $false}
  }
 }else{
  # Recover after the evidence rename, or crash after the second host rename.
  # The caller permits this only after checking completed install provenance.
  Write-Record $receiptPath $source $checkAcl
 }
 $rb=Read-Record $receiptPath $checkAcl
 Assert-ReceiptPair $source $rb
 Assert-HostTree $h $oldMap $checkAcl
 Assert-HostTree $st $newMap $checkAcl
 & $guard
 return 'ROLLED_BACK'
}
# Full recovery path shared between the physically guarded Recover mode and
# the Windows synthetic fault tests. Does not rename/delete complete.pending.
function Recover-PendingCompletion([string]$h,[string]$st,[string]$bak,
 [string]$pendingPath,[string]$finalPath,[string]$rollbackPath,
 $source,$oldMap,$newMap,[bool]$checkAcl,[scriptblock]$guard,
 [string]$fault=''){
 if(-not (Test-Path -LiteralPath $pendingPath)){Stop-Unsafe 'PENDING_COMPLETE_NOT_FOUND'}
 if(Test-Path -LiteralPath $finalPath){Stop-Unsafe 'PENDING_AND_COMPLETE_CONFLICT'}
 $pendingSha=Inspect-IncompleteCompletion $pendingPath $source $checkAcl
 & $guard
 $rollbackPendingPath=$rollbackPath+'.pending'
 if(Test-Path -LiteralPath $rollbackPath){
  if(Test-Path -LiteralPath $rollbackPendingPath){Stop-Unsafe 'ROLLBACK_RECEIPT_CONFLICT'}
  $rb=Read-Record $rollbackPath $checkAcl
  Assert-ReceiptPair $source $rb
  if(Test-Path -LiteralPath $bak){Stop-Unsafe 'ALREADY_RESTORED_BACKUP_CONFLICT'}
  Assert-HostTree $h $oldMap $checkAcl
  Assert-HostTree $st $newMap $checkAcl
  & $guard
  if((Sha-File $pendingPath) -cne $pendingSha){Stop-Unsafe 'PENDING_COMPLETE_CHANGED'}
  return 'ALREADY_RECOVERED'
 }
 # Foreign rollback.pending must fail BEFORE the first host rename.
 $pendingRollback=Inspect-PendingRollback $rollbackPendingPath $source $checkAcl
 & $guard
 if($pendingRollback.present){
  if((Sha-File $rollbackPendingPath) -cne $pendingRollback.sha){Stop-Unsafe 'PENDING_ROLLBACK_CHANGED'}
 }elseif(Test-Path -LiteralPath $rollbackPendingPath){Stop-Unsafe 'PENDING_ROLLBACK_APPEARED'}
 $result=Restore-Layout $h $st $bak $oldMap $newMap $checkAcl $guard $fault
 if($result -cnotin @('OLD_HOST_RESTORED','ALREADY_RESTORED')){
  Stop-Unsafe 'PENDING_COMPLETE_RECOVERY_LAYOUT'
 }
 Assert-HostTree $h $oldMap $checkAcl
 Assert-HostTree $st $newMap $checkAcl
 & $guard
 if((Sha-File $pendingPath) -cne $pendingSha){Stop-Unsafe 'PENDING_COMPLETE_CHANGED'}
 # Preserve an interrupted rollback.pending byte-for-byte, never delete,
 # overwrite or use it as the rollback receipt. A full matching pending is
 # still uncommitted and can only be promoted after both trees are verified.
 if($pendingRollback.present){
  Assert-PlainPath $rollbackPendingPath $false
  if($checkAcl){Assert-Acl $rollbackPendingPath $false}else{Assert-SyntheticPath $rollbackPendingPath}
  if((Sha-File $rollbackPendingPath) -cne $pendingRollback.sha){Stop-Unsafe 'PENDING_ROLLBACK_CHANGED'}
  if($pendingRollback.partial){
   if(Test-Path -LiteralPath $pendingRollback.evidence){Stop-Unsafe 'PENDING_ROLLBACK_EVIDENCE_CONFLICT'}
   & $guard
   if((Sha-File $rollbackPendingPath) -cne $pendingRollback.sha){Stop-Unsafe 'PENDING_ROLLBACK_CHANGED'}
   [IO.File]::Move($rollbackPendingPath,$pendingRollback.evidence)
   Assert-PlainPath $pendingRollback.evidence $false
   if($checkAcl){Assert-Acl $pendingRollback.evidence $false}else{Assert-SyntheticPath $pendingRollback.evidence}
   if((Sha-File $pendingRollback.evidence) -cne $pendingRollback.sha){Stop-Unsafe 'PENDING_ROLLBACK_EVIDENCE_CHANGED'}
   if($fault -ceq 'rollback-after-evidence-move'){
    if($checkAcl){Stop-Unsafe 'FAULT_INJECTION_FORBIDDEN'}
    throw 'CI_SYNTHETIC_CRASH'
   }
  }
 }
 # Write a NEW canonical receipt from verified intent (or atomically
 # promote complete pending); never turn truncated bytes into a receipt.
 $writeFault=''
 if($fault -ceq 'rollback-after-create'){$writeFault='after-create'}
 if($fault -ceq 'rollback-after-partial-write'){$writeFault='after-partial-write'}
 Write-Record $rollbackPath $source $checkAcl $writeFault
 $rb=Read-Record $rollbackPath $checkAcl
 Assert-ReceiptPair $source $rb
 Assert-HostTree $h $oldMap $checkAcl
 Assert-HostTree $st $newMap $checkAcl
 & $guard
 if((Sha-File $pendingPath) -cne $pendingSha){Stop-Unsafe 'PENDING_COMPLETE_CHANGED'}
 return 'OLD_HOST_RESTORED'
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
# Restore an owned host without deleting or overwriting anything. The four
# permitted layouts account for crashes during both Apply and Rollback.
# Same transition function exercised in Windows CI with synthetic files.
function Restore-Layout([string]$h,[string]$st,[string]$bak,$oldMap,$newMap,
                        [bool]$acl,[scriptblock]$guard,[string]$fault=''){
 & $guard
 $he=Test-Path -LiteralPath $h
 $se=Test-Path -LiteralPath $st
 $be=Test-Path -LiteralPath $bak
 if($he -and $be -and -not $se){
  Assert-HostTree $h $newMap $acl
  Assert-HostTree $bak $oldMap $acl
  & $guard
  Move-Exact $h $st
  if($fault -ceq 'after-first-rename'){throw 'CI_SYNTHETIC_CRASH'}
 }elseif(-not $he -and $be -and $se){
  Assert-HostTree $st $newMap $acl
  Assert-HostTree $bak $oldMap $acl
 }elseif($he -and -not $be -and $se){
  Assert-HostTree $h $oldMap $acl
  Assert-HostTree $st $newMap $acl
  & $guard
  return 'ALREADY_RESTORED'
 }else{Stop-Unsafe 'RESTORE_UNRECOGNIZED_LAYOUT'}
 & $guard
 Move-Exact $bak $h
 if($fault -ceq 'after-second-rename'){throw 'CI_SYNTHETIC_CRASH'}
 Assert-HostTree $h $oldMap $acl
 Assert-HostTree $st $newMap $acl
 & $guard
 return 'OLD_HOST_RESTORED'
}
function Invoke-Source {
 Assert-HostMachine
 $original=$null;$previous=$null;$old=$null;$new=$null
 try{
  $original=Get-Zip $OriginalPackage $originalInstallZipSha $originalInstallCommit $originalInstallTree
  $previous=Get-Zip $PreviousPackage $firstUpgradeZipSha $previousCommit $previousTree
  $old=Get-Zip $OldPackage $oldZipSha $oldCommit $oldTree
  $new=Get-Zip $NewPackage $newZipSha $newCommit $newTree
  Assert-BundleDelta $old $new
  $oldMap=Host-Map $old
  $newMap=Host-Map $new
  $originalHostMap=Host-Map $original
  $previousHostMap=Host-Map $previous
  Assert-Provisioned
  $previousSecrets=Secret-Snapshot
  $null=Assert-PreviousUpgrade $app $previousSecrets $originalHostMap $true
  $null=Assert-PreviousDiagnosticUpgrade $app $previousSecrets $previousHostMap $true
  Assert-ServiceStopped
  if($Mode -in @('Preflight','Apply')){
   Assert-NewPathsAbsent
   Assert-HostTree $hostDir $oldMap $true
   & (Join-Path $hostDir 'AzIdentResearchHost.exe') --verify-layout
   if($LASTEXITCODE -ne 0){Stop-Unsafe 'EXISTING_HOST_LAYOUT'}
   $secrets=Secret-Snapshot
   if($Mode -eq 'Preflight'){
    Write-Host 'HOST_MCPPATH_UPGRADE_PREFLIGHT=PASS; INSTALLED_UNMODIFIED=YES; SERVICE=STOPPED; SECRETS=PROTECTED; SQL=NONE; TUNNEL=NONE'
    return
   }
   if($ApprovalPhrase -cne 'AZ-IDENT-EX18-4-MCPPATH-HOST-ONLY-AUDITED-UPGRADE'){Stop-Unsafe 'APPLY_NOT_AUTHORIZED'}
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
   Write-Host 'HOST_MCPPATH_UPGRADE=PASS; OLD_HOST=RETAINED; SECRETS=UNCHANGED; SERVICE=STOPPED; SQL=NONE; TUNNEL=NONE'
   return
  }
  $j=Assert-Intent $old $new
  $secretProof=$j.secrets
  $realGuard={Assert-ServiceStopped; Assert-Secrets $secretProof}
  if($Mode -eq 'Verify'){
   Assert-ReceiptPendingAbsent
   if(Test-Path -LiteralPath $rollbackReceipt){Stop-Unsafe 'HOST_ALREADY_ROLLED_BACK'}
   $final=Read-Record $complete
   Assert-ReceiptPair $j $final
   if(Test-Path -LiteralPath $stage){Stop-Unsafe 'STAGE_CONFLICT'}
   Assert-HostTree $hostDir $newMap $true
   Assert-HostTree $backup $oldMap $true
   & $realGuard
   & (Join-Path $hostDir 'AzIdentResearchHost.exe') --verify-layout
   if($LASTEXITCODE -ne 0){Stop-Unsafe 'NEW_HOST_LAYOUT'}
   Write-Host 'HOST_MCPPATH_UPGRADE_VERIFY=PASS; OLD_HOST=RETAINED; RECEIPTS=CONSISTENT; SECRETS=UNCHANGED; SERVICE=STOPPED'
   return
  }
  if($Mode -eq 'Rollback'){
   if($ApprovalPhrase -cne 'AZ-IDENT-EX18-4-MCPPATH-HOST-ROLLBACK-AUDITED'){Stop-Unsafe 'ROLLBACK_NOT_AUTHORIZED'}
   Assert-ReceiptPendingAbsent
   if(Test-Path -LiteralPath $rollbackReceipt){Stop-Unsafe 'HOST_ALREADY_ROLLED_BACK'}
   $final=Read-Record $complete
   Assert-ReceiptPair $j $final
   if(Test-Path -LiteralPath $stage){Stop-Unsafe 'STAGE_CONFLICT'}
   $result=Restore-Layout $hostDir $stage $backup $oldMap $newMap $true $realGuard
   if($result -cne 'OLD_HOST_RESTORED'){Stop-Unsafe 'ROLLBACK_NOT_PERFORMED'}
   & (Join-Path $hostDir 'AzIdentResearchHost.exe') --verify-layout
   if($LASTEXITCODE -ne 0){Stop-Unsafe 'RESTORED_HOST_LAYOUT'}
   Write-Record $rollbackReceipt $j
   $rb=Read-Record $rollbackReceipt
   Assert-ReceiptPair $j $rb
   & $realGuard
   Write-Host 'HOST_MCPPATH_UPGRADE_ROLLBACK=PASS; OLD_HOST=ACTIVE; NEW_HOST=RETAINED; RECEIPTS=CONSISTENT; SECRETS=UNCHANGED; SERVICE=STOPPED'
   return
  }
  if($Mode -eq 'Recover'){
   if($ApprovalPhrase -cne 'AZ-IDENT-EX18-4-MCPPATH-HOST-RECOVER-AUDITED'){Stop-Unsafe 'RECOVERY_NOT_AUTHORIZED'}
   if(Test-Path -LiteralPath ($intent+'.pending')){Stop-Unsafe 'UNFINALIZED_INTENT'}
   if(Test-Path -LiteralPath ($complete+'.pending')){
    $result=Recover-PendingCompletion $hostDir $stage $backup ($complete+'.pending') $complete $rollbackReceipt $j $oldMap $newMap $true $realGuard
    Write-Host "HOST_UPGRADE_RECOVER=PENDING_COMPLETE_$result; OLD_HOST=ACTIVE; NEW_HOST=RETAINED; PENDING_EVIDENCE=RETAINED; RECEIPT=UNTRUSTED; DPAPI=UNCHANGED; SERVICE=STOPPED"
    return
   }
   $completion=Read-CompletionForRecovery $j
   if(Test-Path -LiteralPath $rollbackReceipt){
    $result=Finalize-RollbackReceipt $hostDir $stage $backup $rollbackReceipt $j $oldMap $newMap $true $realGuard
    if($result -cne 'ALREADY_RESTORED'){Stop-Unsafe 'ALREADY_RESTORED_STATE'}
    Write-Host 'HOST_UPGRADE_RECOVER=ALREADY_RESTORED; OLD_HOST=ACTIVE; NEW_HOST=RETAINED; SECRETS=UNCHANGED'
    return
   }
   # Completed install must not be silently reversed by a recovery request.
   if($completion.present -and -not $completion.corrupt -and
      (Test-Path -LiteralPath $hostDir) -and (Test-Path -LiteralPath $backup) -and
      -not (Test-Path -LiteralPath $stage)){Stop-Unsafe 'COMMITTED_REQUIRES_ROLLBACK'}
   if(Test-Path -LiteralPath ($rollbackReceipt+'.pending')){
    $result=Finalize-RollbackReceipt $hostDir $stage $backup $rollbackReceipt $j $oldMap $newMap $true $realGuard
    if($result -cne 'ROLLED_BACK'){Stop-Unsafe 'ROLLBACK_PENDING_NOT_RECOVERED'}
    Write-Host 'HOST_UPGRADE_RECOVER=ROLLED_BACK; PENDING_RECEIPT=SAFE_RECOVERY; OLD_HOST=ACTIVE; NEW_HOST=RETAINED'
    return
   }
   # Apply stopped before first rename: old host stays active and stage
   # remains available for a separately approved follow-up.
   if(-not $completion.present -and -not (Test-Path -LiteralPath $backup) -and
      (Test-Path -LiteralPath $hostDir) -and (Test-Path -LiteralPath $stage)){
    Assert-HostTree $hostDir $oldMap $true
    Assert-HostTree $stage $newMap $true
    & $realGuard
    Write-Host 'HOST_UPGRADE_RECOVER=PREPARED_ONLY; OLD_HOST=ACTIVE; STAGE_PRESERVED=YES'
    return
   }
   # Rollback crashed AFTER the second rename: no backup exists, old host
   # is already active and the new candidate is preserved in stage.
   if(-not (Test-Path -LiteralPath $backup) -and
      (Test-Path -LiteralPath $hostDir) -and (Test-Path -LiteralPath $stage)){
    Assert-HostTree $hostDir $oldMap $true
    Assert-HostTree $stage $newMap $true
    & $realGuard
   }else{
    $result=Restore-Layout $hostDir $stage $backup $oldMap $newMap $true $realGuard
    if($result -cnotin @('OLD_HOST_RESTORED','ALREADY_RESTORED')){Stop-Unsafe 'RECOVER_NOT_RESTORED'}
   }
   & (Join-Path $hostDir 'AzIdentResearchHost.exe') --verify-layout
   if($LASTEXITCODE -ne 0){Stop-Unsafe 'RESTORED_HOST_LAYOUT'}
   Assert-HostTree $hostDir $oldMap $true
   Assert-HostTree $stage $newMap $true
   & $realGuard
   if($completion.present){
    $result=Finalize-RollbackReceipt $hostDir $stage $backup $rollbackReceipt $j $oldMap $newMap $true $realGuard $true
    if($result -cne 'ROLLED_BACK'){Stop-Unsafe 'ROLLBACK_RECOVERY_RECEIPT'}
   }
   $status=if($completion.corrupt){'CORRUPT_COMPLETE_RETAINED'}elseif($completion.present){'ROLLBACK_RESUMED'}else{'INCOMPLETE_APPLY_RESTORED'}
   Write-Host "HOST_UPGRADE_RECOVER=$status; OLD_HOST=ACTIVE; NEW_HOST=RETAINED; SECRETS=UNCHANGED; SERVICE=STOPPED"
   return
  }
 }finally{Close-Zip $new;Close-Zip $old;Close-Zip $previous;Close-Zip $original}
}
function Invoke-CISynthetic {
 if($env:GITHUB_ACTIONS -cne 'true' -or -not $env:RUNNER_TEMP -or
    [Environment]::OSVersion.Platform -ne [PlatformID]::Win32NT){Stop-Unsafe 'CI_ONLY'}
 $base=Join-Path $env:RUNNER_TEMP ('ident006d-upgrade-ci-'+[Guid]::NewGuid().ToString('N'))
 [IO.Directory]::CreateDirectory($base) | Out-Null
 try{
  function New-Fixture([string]$id){
   $folder=Join-Path $base $id
   [IO.Directory]::CreateDirectory($folder) | Out-Null
   $h=Join-Path $folder 'host'
   $bk=Join-Path $folder 'host-backup'
   $st=Join-Path $folder 'host-stage'
   [IO.Directory]::CreateDirectory($h) | Out-Null
   [IO.Directory]::CreateDirectory($bk) | Out-Null
   [IO.File]::WriteAllText((Join-Path $h 'AzIdentResearchHost.dll'),'synthetic-new-host')
   [IO.File]::WriteAllText((Join-Path $bk 'AzIdentResearchHost.dll'),'synthetic-old-host')
   $mapOld=@{'AzIdentResearchHost.dll'=@{length=(Get-Item (Join-Path $bk 'AzIdentResearchHost.dll')).Length;sha256=(Sha-File (Join-Path $bk 'AzIdentResearchHost.dll'))}}
   $mapNew=@{'AzIdentResearchHost.dll'=@{length=(Get-Item (Join-Path $h 'AzIdentResearchHost.dll')).Length;sha256=(Sha-File (Join-Path $h 'AzIdentResearchHost.dll'))}}
   $proof=[ordered]@{}
   foreach($n in $secretNames){
    $p=Join-Path $folder $n
    [IO.File]::WriteAllText($p,('synthetic-private-dpapi-'+$n))
    $proof[$n]=Sha-File $p
   }
   [IO.File]::WriteAllText((Join-Path $folder 'foreign.keep'),'NEVER_DELETE')
   return @{folder=$folder;h=$h;bk=$bk;st=$st;old=$mapOld;new=$mapNew;proof=$proof;
     foreign=(Join-Path $folder 'foreign.keep')}
  }
  function Proof($f){
   foreach($n in $secretNames){
    if((Sha-File (Join-Path $f.folder $n)) -cne $f.proof[$n]){Stop-Unsafe 'CI_DPAPI_CHANGED'}
   }
   if((Get-Content -LiteralPath $f.foreign -Raw) -cne 'NEVER_DELETE'){Stop-Unsafe 'CI_FOREIGN_FILE_CHANGED'}
  }
  function Guard-For($f){
   $q=$f
   $guard={foreach($n in $secretNames){
    if((Sha-File (Join-Path $q.folder $n)) -cne $q.proof[$n]){Stop-Unsafe 'CI_DPAPI_CHANGED'}
   }}.GetNewClosure()
   return $guard
  }
  function Expected-Error([scriptblock]$action,[string]$errorText){
   $caught=$false
   try{$null=(& $action)}catch{
    if($_.Exception.Message -cne $errorText){throw}
    $caught=$true
   }
   if(-not $caught){Stop-Unsafe 'CI_EXPECTED_FAILURE_MISSING'}
  }
  $f=New-Fixture 'normal-rollback'
  $g=Guard-For $f
  $result=Restore-Layout $f.h $f.st $f.bk $f.old $f.new $false $g
  if($result -cne 'OLD_HOST_RESTORED' -or (Test-Path $f.bk)){Stop-Unsafe 'CI_NORMAL_ROLLBACK'}
  Assert-HostTree $f.h $f.old $false
  Assert-HostTree $f.st $f.new $false
  Proof $f
  Write-Host 'UPD_01_NORMAL_ROLLBACK=PASS; OLD_HOST=ACTIVE; NEW_HOST=RETAINED; DPAPI=UNCHANGED'

  $f=New-Fixture 'crash-after-first-rename'
  $g=Guard-For $f
  Expected-Error {Restore-Layout $f.h $f.st $f.bk $f.old $f.new $false $g 'after-first-rename'} 'CI_SYNTHETIC_CRASH'
  if(Test-Path $f.h){Stop-Unsafe 'CI_FIRST_RENAME_HOST_PRESENT'}
  Assert-HostTree $f.bk $f.old $false
  Assert-HostTree $f.st $f.new $false
  Proof $f
  $result=Restore-Layout $f.h $f.st $f.bk $f.old $f.new $false $g
  if($result -cne 'OLD_HOST_RESTORED'){Stop-Unsafe 'CI_RESUME_FIRST'}
  Assert-HostTree $f.h $f.old $false
  Assert-HostTree $f.st $f.new $false
  Proof $f
  Write-Host 'UPD_01_CRASH_FIRST_RENAME=PASS; RECOVERY=PASS; OLD_HOST=ACTIVE; NEW_HOST=RETAINED; DPAPI=UNCHANGED'

  $f=New-Fixture 'crash-after-second-rename'
  $g=Guard-For $f
  Expected-Error {Restore-Layout $f.h $f.st $f.bk $f.old $f.new $false $g 'after-second-rename'} 'CI_SYNTHETIC_CRASH'
  if(Test-Path $f.bk){Stop-Unsafe 'CI_SECOND_RENAME_BACKUP_EXISTS'}
  Assert-HostTree $f.h $f.old $false
  Assert-HostTree $f.st $f.new $false
  Proof $f
  $result=Restore-Layout $f.h $f.st $f.bk $f.old $f.new $false $g
  if($result -cne 'ALREADY_RESTORED'){Stop-Unsafe 'CI_RESUME_SECOND'}
  Assert-HostTree $f.h $f.old $false
  Assert-HostTree $f.st $f.new $false
  Proof $f
  Write-Host 'UPD_01_CRASH_SECOND_RENAME=PASS; RECOVERY=IDEMPOTENT; OLD_HOST=ACTIVE; NEW_HOST=RETAINED; DPAPI=UNCHANGED'

  $f=New-Fixture 'unrecognized-file'
  $g=Guard-For $f
  [IO.File]::WriteAllText((Join-Path $f.h 'foreign.dll'),'UNOWNED')
  Expected-Error {Restore-Layout $f.h $f.st $f.bk $f.old $f.new $false $g} 'STOP_HOST_TREE_COUNT'
  if(-not (Test-Path (Join-Path $f.h 'foreign.dll')) -or (Test-Path $f.st)){Stop-Unsafe 'CI_UNOWNED_FILE_LOST'}
  Assert-HostTree $f.bk $f.old $false
  Proof $f
  Write-Host 'UPD_01_FOREIGN_FILE=PASS; STOP=YES; UNKNOWN_FILE=PRESERVED; DPAPI=UNCHANGED'

  $f=New-Fixture 'receipt-fixture'
  $record=[pscustomobject](Canonical-Receipt $f.proof)
  $raw=Receipt-Text $record.secrets
  $parsed=Parse-Receipt $raw
  Assert-ReceiptPair $record $parsed
  $ok=Classify-CompletionText $raw $record
  if(-not $ok.present -or $ok.corrupt){Stop-Unsafe 'CI_VALID_RECEIPT'}
  $truncated=$raw.Substring(0,$raw.Length-2)
  $classification=Classify-CompletionText $truncated $record
  if(-not $classification.corrupt){Stop-Unsafe 'CI_TRUNCATED_COMPLETE_ACCEPTED'}
  # Bad complete is preserved during separately approved Recover. The same
  # Restore-Layout proves the original and new host bytes and DPAPI markers.
  $corruptPath=Join-Path $f.folder 'complete-corrupt.keep'
  [IO.File]::WriteAllText($corruptPath,$truncated)
  $corruptHash=Sha-File $corruptPath
  $g=Guard-For $f
  $result=Restore-Layout $f.h $f.st $f.bk $f.old $f.new $false $g
  if($result -cne 'OLD_HOST_RESTORED' -or (Sha-File $corruptPath) -cne $corruptHash){Stop-Unsafe 'CI_CORRUPT_COMPLETE_LOST'}
  Assert-HostTree $f.h $f.old $false
  Assert-HostTree $f.st $f.new $false
  Proof $f
  Write-Host 'UPD_02_CORRUPT_COMPLETE=PASS; RECOVER_OLD=PASS; CORRUPT_EVIDENCE=RETAINED; DPAPI=UNCHANGED'

  $f=New-Fixture 'receipt-disagreement'
  $record=[pscustomobject](Canonical-Receipt $f.proof)
  $altered=[ordered]@{}
  foreach($n in $secretNames){$altered[$n]=$f.proof[$n]}
  $altered[$secretNames[0]]='f'*64
  $conflicting=Parse-Receipt (Receipt-Text $altered)
  Expected-Error {Assert-ReceiptPair $record $conflicting} 'STOP_INCONSISTENT_RECEIPTS'
  Assert-HostTree $f.h $f.new $false
  Assert-HostTree $f.bk $f.old $false
  if(Test-Path $f.st){Stop-Unsafe 'CI_INCONSISTENT_MOVED'}
  Proof $f
  Write-Host 'UPD_03_CONFLICTING_RECEIPTS=PASS; STOP_BEFORE_SWAP=YES; HOSTS=UNCHANGED; DPAPI=UNCHANGED'

  $raw=Receipt-Text $record.secrets
  $extra=$raw.Substring(0,$raw.Length-1)+',"unlisted":"x"}'
  Expected-Error {Classify-CompletionText $extra $record} 'STOP_RECEIPT_NONCANONICAL'
  $dupe=$raw.Replace('"schema":1','"schema":1,"schema":1')
  Expected-Error {Classify-CompletionText $dupe $record} 'STOP_RECEIPT_NONCANONICAL'
  $escaped=$raw.Replace('"schema":1','"schema":1,"s\u0063hema":1')
  Expected-Error {Classify-CompletionText $escaped $record} 'STOP_RECEIPT_NONCANONICAL'
  $wrong=$raw.Replace('"schema":1','"schema":"1"')
  Expected-Error {Classify-CompletionText $wrong $record} 'STOP_RECEIPT_NONCANONICAL'
  Expected-Error {Classify-CompletionText '{"schema":999' $record} 'STOP_RECEIPT_UNTRUSTED_CORRUPTION'
  Assert-HostTree $f.h $f.new $false
  Assert-HostTree $f.bk $f.old $false
  Proof $f
  Write-Host 'UPD_03_MALFORMED_OR_DUPLICATE_RECEIPT=PASS; STOP=YES; HOSTS=UNCHANGED; DPAPI=UNCHANGED'


  # Exercise the real pending-completion recovery helper end-to-end.
  $f=New-Fixture 'complete-pending-truncated'
  $g=Guard-For $f
  $record=[pscustomobject](Canonical-Receipt $f.proof)
  $pending=Join-Path $f.folder 'complete.pending'
  $final=Join-Path $f.folder 'complete'
  $rb=Join-Path $f.folder 'rollback'
  $full=Receipt-Text $record.secrets
  Expected-Error {Write-Record $final $record $false 'after-partial-write'} 'CI_SYNTHETIC_CRASH'
  if(-not (Test-Path $pending) -or (Test-Path $final)){Stop-Unsafe 'CI_PENDING_WRITE_FAULT'}
  $pendingBefore=Sha-File $pending
  $result=Recover-PendingCompletion $f.h $f.st $f.bk $pending $final $rb $record $f.old $f.new $false $g
  if($result -cne 'OLD_HOST_RESTORED' -or (Test-Path $f.bk) -or
     (Test-Path $final) -or -not (Test-Path $pending) -or
     (Sha-File $pending) -cne $pendingBefore){Stop-Unsafe 'CI_PENDING_COMPLETION_RECOVERY'}
  Assert-HostTree $f.h $f.old $false
  Assert-HostTree $f.st $f.new $false
  Assert-ReceiptPair $record (Read-Record $rb $false)
  Proof $f
  Write-Host 'UPD_02_PENDING_TRUNCATED=PASS; FULL_RECOVERY=PASS; OLD_HOST=ACTIVE; NEW_HOST=RETAINED; PENDING=RETAINED; DPAPI=UNCHANGED'
  $result=Recover-PendingCompletion $f.h $f.st $f.bk $pending $final $rb $record $f.old $f.new $false $g
  if($result -cne 'ALREADY_RECOVERED' -or (Sha-File $pending) -cne $pendingBefore){
   Stop-Unsafe 'CI_PENDING_COMPLETION_IDEMPOTENCE'
  }
  Assert-HostTree $f.h $f.old $false
  Assert-HostTree $f.st $f.new $false
  Proof $f
  Write-Host 'UPD_02_PENDING_REPEAT=PASS; RECOVERY=IDEMPOTENT; OLD_HOST=ACTIVE; NEW_HOST=RETAINED; DPAPI=UNCHANGED'

  # Crash immediately after creation leaves a zero-byte uncommitted pending.
  $f=New-Fixture 'complete-pending-empty'
  $g=Guard-For $f
  $record=[pscustomobject](Canonical-Receipt $f.proof)
  $pending=Join-Path $f.folder 'complete.pending'
  $final=Join-Path $f.folder 'complete'
  $rb=Join-Path $f.folder 'rollback'
  Expected-Error {Write-Record $final $record $false 'after-create'} 'CI_SYNTHETIC_CRASH'
  if(-not (Test-Path $pending) -or (Get-Item $pending).Length -ne 0){Stop-Unsafe 'CI_PENDING_EMPTY_WRITE'}
  $result=Recover-PendingCompletion $f.h $f.st $f.bk $pending $final $rb $record $f.old $f.new $false $g
  if($result -cne 'OLD_HOST_RESTORED' -or (Test-Path $final) -or (Get-Item $pending).Length -ne 0){
   Stop-Unsafe 'CI_PENDING_EMPTY_RECOVERY'
  }
  Assert-HostTree $f.h $f.old $false
  Assert-HostTree $f.st $f.new $false
  Assert-ReceiptPair $record (Read-Record $rb $false)
  Proof $f
  Write-Host 'UPD_02_PENDING_ZERO_BYTE=PASS; REAL_WRITE_FAULT=PASS; FULL_RECOVERY=PASS; BOTH_HOSTS=VERIFIED; DPAPI=UNCHANGED'



  # Crash after first rename during recovery; resume from exact same helper.
  $f=New-Fixture 'complete-pending-crash-during-rollback'
  $g=Guard-For $f
  $record=[pscustomobject](Canonical-Receipt $f.proof)
  $pending=Join-Path $f.folder 'complete.pending'
  $final=Join-Path $f.folder 'complete'
  $rb=Join-Path $f.folder 'rollback'
  [IO.File]::WriteAllText($pending,(Receipt-Text $record.secrets).Substring(0,40),[Text.UTF8Encoding]::new($false))
  $pendingBefore=Sha-File $pending
  Expected-Error {Recover-PendingCompletion $f.h $f.st $f.bk $pending $final $rb $record $f.old $f.new $false $g 'after-first-rename'} 'CI_SYNTHETIC_CRASH'
  if(Test-Path $f.h){Stop-Unsafe 'CI_PENDING_FIRST_CRASH_HOST'}
  Assert-HostTree $f.bk $f.old $false
  Assert-HostTree $f.st $f.new $false
  Proof $f
  $result=Recover-PendingCompletion $f.h $f.st $f.bk $pending $final $rb $record $f.old $f.new $false $g
  if($result -cne 'OLD_HOST_RESTORED' -or (Sha-File $pending) -cne $pendingBefore){Stop-Unsafe 'CI_PENDING_CRASH_RETRY'}
  Assert-HostTree $f.h $f.old $false
  Assert-HostTree $f.st $f.new $false
  Assert-ReceiptPair $record (Read-Record $rb $false)
  Proof $f
  Write-Host 'UPD_02_PENDING_RECOVERY_CRASH=PASS; RESTORE_RETRY=PASS; BOTH_HOSTS=VERIFIED; PENDING=RETAINED; DPAPI=UNCHANGED'


  # A foreign or altered pending file must remain intact. No rename or
  # receipt publication may occur if the byte prefix is not attributable.
  $f=New-Fixture 'complete-pending-foreign'
  $g=Guard-For $f
  $record=[pscustomobject](Canonical-Receipt $f.proof)
  $pending=Join-Path $f.folder 'complete.pending'
  $final=Join-Path $f.folder 'complete'
  $rb=Join-Path $f.folder 'rollback'
  [IO.File]::WriteAllText($pending,'{"foreign":"unowned"}',[Text.UTF8Encoding]::new($false))
  $pendingBefore=Sha-File $pending
  Expected-Error {Recover-PendingCompletion $f.h $f.st $f.bk $pending $final $rb $record $f.old $f.new $false $g} 'STOP_PENDING_COMPLETE_UNTRUSTED'
  if((Sha-File $pending) -cne $pendingBefore -or (Test-Path $f.st) -or (Test-Path $rb)){
   Stop-Unsafe 'CI_FOREIGN_PENDING_MODIFIED'
  }
  Assert-HostTree $f.h $f.new $false
  Assert-HostTree $f.bk $f.old $false
  Proof $f
  Write-Host 'UPD_02_PENDING_FOREIGN=PASS; STOP_BEFORE_RENAME=YES; FOREIGN_EVIDENCE=RETAINED; DPAPI=UNCHANGED'

  # A complete-length pending is still NOT a committed receipt.
  $f=New-Fixture 'complete-pending-uncommitted'
  $g=Guard-For $f
  $record=[pscustomobject](Canonical-Receipt $f.proof)
  $pending=Join-Path $f.folder 'complete.pending'
  $final=Join-Path $f.folder 'complete'
  $rb=Join-Path $f.folder 'rollback'
  [IO.File]::WriteAllText($pending,(Receipt-Text $record.secrets),[Text.UTF8Encoding]::new($false))
  $pendingBefore=Sha-File $pending
  $result=Recover-PendingCompletion $f.h $f.st $f.bk $pending $final $rb $record $f.old $f.new $false $g
  if($result -cne 'OLD_HOST_RESTORED' -or (Test-Path $final) -or
     (Sha-File $pending) -cne $pendingBefore){Stop-Unsafe 'CI_PENDING_UNCOMMITTED_ACCEPTED'}
  Assert-HostTree $f.h $f.old $false
  Assert-HostTree $f.st $f.new $false
  Proof $f
  Write-Host 'UPD_02_PENDING_COMPLETE_BYTES=PASS; NOT_ACCEPTED_AS_COMMIT=YES; BOTH_HOSTS=VERIFIED; DPAPI=UNCHANGED'

  # Simultaneous complete and pending is an unowned conflict, not a basis
  # for discarding either. STOP with no host and DPAPI modification.
  $f=New-Fixture 'complete-pending-conflict'
  $g=Guard-For $f
  $record=[pscustomobject](Canonical-Receipt $f.proof)
  $pending=Join-Path $f.folder 'complete.pending'
  $final=Join-Path $f.folder 'complete'
  $rb=Join-Path $f.folder 'rollback'
  $full=Receipt-Text $record.secrets
  [IO.File]::WriteAllText($pending,$full.Substring(0,24),[Text.UTF8Encoding]::new($false))
  [IO.File]::WriteAllText($final,$full,[Text.UTF8Encoding]::new($false))
  $pendSha=Sha-File $pending
  $finalSha=Sha-File $final
  Expected-Error {Recover-PendingCompletion $f.h $f.st $f.bk $pending $final $rb $record $f.old $f.new $false $g} 'STOP_PENDING_AND_COMPLETE_CONFLICT'
  if((Sha-File $pending) -cne $pendSha -or (Sha-File $final) -cne $finalSha -or (Test-Path $rb)){
   Stop-Unsafe 'CI_PENDING_COMPLETE_CONFLICT_MODIFIED'
  }
  Assert-HostTree $f.h $f.new $false
  Assert-HostTree $f.bk $f.old $false
  Proof $f
  Write-Host 'UPD_02_PENDING_COMPLETE_CONFLICT=PASS; STOP_BEFORE_RENAME=YES; BOTH_RECEIPTS=RETAINED; DPAPI=UNCHANGED'

  # Crash while writing rollback.pending during complete.pending recovery:
  # repeat the identical Recover, preserve the interrupted bytes, and never
  # accept incomplete pending as a committed receipt.
  foreach($writeCrash in @('after-create','after-partial-write')){
   $f=New-Fixture ('rollback-pending-'+$writeCrash)
   $g=Guard-For $f
   $record=[pscustomobject](Canonical-Receipt $f.proof)
   $pending=Join-Path $f.folder 'complete.pending'
   $final=Join-Path $f.folder 'complete'
   $rb=Join-Path $f.folder 'rollback'
   $rbPending=$rb+'.pending'
   [IO.File]::WriteAllText($pending,(Receipt-Text $record.secrets).Substring(0,35),[Text.UTF8Encoding]::new($false))
   $completeSha=Sha-File $pending
   Expected-Error {Recover-PendingCompletion $f.h $f.st $f.bk $pending $final $rb $record $f.old $f.new $false $g ('rollback-'+$writeCrash)} 'CI_SYNTHETIC_CRASH'
   if(-not (Test-Path $rbPending) -or (Test-Path $rb) -or (Test-Path $f.bk)){
    Stop-Unsafe 'CI_ROLLBACK_PENDING_CRASH_LAYOUT'
   }
   $rollbackSha=Sha-File $rbPending
   $evidence=$rbPending+'.interrupted-'+$rollbackSha
   Assert-HostTree $f.h $f.old $false
   Assert-HostTree $f.st $f.new $false
   Proof $f
   $result=Recover-PendingCompletion $f.h $f.st $f.bk $pending $final $rb $record $f.old $f.new $false $g
   if($result -cne 'OLD_HOST_RESTORED' -or
      (Test-Path $rbPending) -or -not (Test-Path $evidence) -or
      (Sha-File $evidence) -cne $rollbackSha -or
      (Sha-File $pending) -cne $completeSha -or (Test-Path $final)){
    Stop-Unsafe 'CI_ROLLBACK_PENDING_RECOVERY'
   }
   Assert-ReceiptPair $record (Read-Record $rb $false)
   Assert-HostTree $f.h $f.old $false
   Assert-HostTree $f.st $f.new $false
   Proof $f
   $result=Recover-PendingCompletion $f.h $f.st $f.bk $pending $final $rb $record $f.old $f.new $false $g
   if($result -cne 'ALREADY_RECOVERED' -or (Sha-File $evidence) -cne $rollbackSha -or
      (Sha-File $pending) -cne $completeSha){Stop-Unsafe 'CI_ROLLBACK_PENDING_REPEAT'}
   Assert-HostTree $f.h $f.old $false
   Assert-HostTree $f.st $f.new $false
   Proof $f
   Write-Host "UPD_02_ROLLBACK_PENDING_$writeCrash=PASS; REPEATED_RECOVER=PASS; EVIDENCE=RETAINED; OLD_HOST=ACTIVE; NEW_HOST=RETAINED; DPAPI=UNCHANGED"
  }

  # A second crash after preserving the partial rollback receipt must
  # remain recoverable without deleting the retained evidence.
  $f=New-Fixture 'rollback-pending-evidence-crash'
  $g=Guard-For $f
  $record=[pscustomobject](Canonical-Receipt $f.proof)
  $pending=Join-Path $f.folder 'complete.pending'
  $final=Join-Path $f.folder 'complete'
  $rb=Join-Path $f.folder 'rollback'
  $rbPending=$rb+'.pending'
  [IO.File]::WriteAllText($pending,(Receipt-Text $record.secrets).Substring(0,38),[Text.UTF8Encoding]::new($false))
  $completeSha=Sha-File $pending
  Expected-Error {Recover-PendingCompletion $f.h $f.st $f.bk $pending $final $rb $record $f.old $f.new $false $g 'rollback-after-partial-write'} 'CI_SYNTHETIC_CRASH'
  $rollbackSha=Sha-File $rbPending
  $evidence=$rbPending+'.interrupted-'+$rollbackSha
  Expected-Error {Recover-PendingCompletion $f.h $f.st $f.bk $pending $final $rb $record $f.old $f.new $false $g 'rollback-after-evidence-move'} 'CI_SYNTHETIC_CRASH'
  if((Test-Path $rbPending) -or (Test-Path $rb) -or (Test-Path $f.bk) -or
     (Sha-File $evidence) -cne $rollbackSha -or
     (Sha-File $pending) -cne $completeSha){Stop-Unsafe 'CI_ROLLBACK_EVIDENCE_CRASH'}
  $result=Recover-PendingCompletion $f.h $f.st $f.bk $pending $final $rb $record $f.old $f.new $false $g
  if($result -cne 'OLD_HOST_RESTORED' -or (Sha-File $evidence) -cne $rollbackSha){
   Stop-Unsafe 'CI_ROLLBACK_EVIDENCE_RESUME'
  }
  Assert-ReceiptPair $record (Read-Record $rb $false)
  Assert-HostTree $f.h $f.old $false
  Assert-HostTree $f.st $f.new $false
  Proof $f
  Write-Host 'UPD_02_ROLLBACK_EVIDENCE_CRASH=PASS; RECOVERY=REPEATABLE; EVIDENCE=RETAINED; DPAPI=UNCHANGED'

  # A foreign rollback.pending MUST fail before the first host rename.
  $f=New-Fixture 'rollback-pending-foreign'
  $g=Guard-For $f
  $record=[pscustomobject](Canonical-Receipt $f.proof)
  $pending=Join-Path $f.folder 'complete.pending'
  $final=Join-Path $f.folder 'complete'
  $rb=Join-Path $f.folder 'rollback'
  $rbPending=$rb+'.pending'
  [IO.File]::WriteAllText($pending,(Receipt-Text $record.secrets).Substring(0,42),[Text.UTF8Encoding]::new($false))
  [IO.File]::WriteAllText($rbPending,'{"foreign":"unowned"}',[Text.UTF8Encoding]::new($false))
  $completeSha=Sha-File $pending
  $foreignSha=Sha-File $rbPending
  Expected-Error {Recover-PendingCompletion $f.h $f.st $f.bk $pending $final $rb $record $f.old $f.new $false $g} 'STOP_PENDING_ROLLBACK_UNTRUSTED'
  if((Sha-File $rbPending) -cne $foreignSha -or (Sha-File $pending) -cne $completeSha -or
     (Test-Path $rb) -or (Test-Path $f.st) -or (Test-Path $final)){
   Stop-Unsafe 'CI_FOREIGN_ROLLBACK_PENDING_CHANGED'
  }
  Assert-HostTree $f.h $f.new $false
  Assert-HostTree $f.bk $f.old $false
  Proof $f
  Write-Host 'UPD_02_ROLLBACK_PENDING_FOREIGN=PASS; STOP_BEFORE_RENAME=YES; FOREIGN_EVIDENCE=RETAINED; HOSTS=UNCHANGED; DPAPI=UNCHANGED'

  # An existing evidence destination belongs to nobody we may overwrite.
  $f=New-Fixture 'rollback-pending-evidence-conflict'
  $g=Guard-For $f
  $record=[pscustomobject](Canonical-Receipt $f.proof)
  $pending=Join-Path $f.folder 'complete.pending'
  $final=Join-Path $f.folder 'complete'
  $rb=Join-Path $f.folder 'rollback'
  $rbPending=$rb+'.pending'
  [IO.File]::WriteAllText($pending,(Receipt-Text $record.secrets).Substring(0,40),[Text.UTF8Encoding]::new($false))
  [IO.File]::WriteAllText($rbPending,(Receipt-Text $record.secrets).Substring(0,25),[Text.UTF8Encoding]::new($false))
  $rollbackSha=Sha-File $rbPending
  $evidence=$rbPending+'.interrupted-'+$rollbackSha
  [IO.File]::WriteAllText($evidence,'FOREIGN_EVIDENCE',[Text.UTF8Encoding]::new($false))
  $evidenceSha=Sha-File $evidence
  Expected-Error {Recover-PendingCompletion $f.h $f.st $f.bk $pending $final $rb $record $f.old $f.new $false $g} 'STOP_PENDING_ROLLBACK_EVIDENCE_CONFLICT'
  if((Sha-File $evidence) -cne $evidenceSha -or (Sha-File $rbPending) -cne $rollbackSha -or
     (Test-Path $f.st) -or (Test-Path $rb)){
   Stop-Unsafe 'CI_ROLLBACK_EVIDENCE_CONFLICT_CHANGED'
  }
  Assert-HostTree $f.h $f.new $false
  Assert-HostTree $f.bk $f.old $false
  Proof $f
  Write-Host 'UPD_02_ROLLBACK_EVIDENCE_CONFLICT=PASS; STOP_BEFORE_RENAME=YES; FILES=RETAINED; DPAPI=UNCHANGED'

  # IDENT-283-01: realistic ordinary Rollback, then crash during Write-Record.
  # The same Finalize-RollbackReceipt is used by real physical Recover.
  foreach($failure in @('after-create','after-partial-write')){
   $f=New-Fixture ('ordinary-rollback-'+$failure)
   $g=Guard-For $f
   $j=[pscustomobject](Canonical-Receipt $f.proof)
   $rb=Join-Path $f.folder 'rollback'
   if((Restore-Layout $f.h $f.st $f.bk $f.old $f.new $false $g) -cne 'OLD_HOST_RESTORED'){Stop-Unsafe 'CI_283_01_LAYOUT'}
   Expected-Error {Write-Record $rb $j $false $failure} 'CI_SYNTHETIC_CRASH'
   $pending=$rb+'.pending'
   if((Test-Path $rb) -or -not (Test-Path $pending)){Stop-Unsafe 'CI_283_01_CRASH'}
   $sha=Sha-File $pending
   $evidence=$pending+'.interrupted-'+$sha
   if((Finalize-RollbackReceipt $f.h $f.st $f.bk $rb $j $f.old $f.new $false $g) -cne 'ROLLED_BACK'){
    Stop-Unsafe 'CI_283_01_RECOVER'
   }
   if((Test-Path $pending) -or (Sha-File $evidence) -cne $sha){Stop-Unsafe 'CI_283_01_EVIDENCE'}
   Assert-ReceiptPair $j (Read-Record $rb $false)
   if((Finalize-RollbackReceipt $f.h $f.st $f.bk $rb $j $f.old $f.new $false $g) -cne 'ALREADY_RESTORED'){
    Stop-Unsafe 'CI_283_01_REPEAT'
   }
   Assert-HostTree $f.h $f.old $false
   Assert-HostTree $f.st $f.new $false
   Proof $f
   Write-Host "IDENT_283_01_ORDINARY_$failure=PASS; REPEAT=PASS; EVIDENCE=RETAINED; BOTH_HOSTS=VERIFIED; DPAPI=UNCHANGED"
  }
  $f=New-Fixture 'ordinary-rollback-evidence-move-crash'
  $g=Guard-For $f
  $j=[pscustomobject](Canonical-Receipt $f.proof)
  $rb=Join-Path $f.folder 'rollback'
  $null=Restore-Layout $f.h $f.st $f.bk $f.old $f.new $false $g
  Expected-Error {Write-Record $rb $j $false 'after-partial-write'} 'CI_SYNTHETIC_CRASH'
  $pending=$rb+'.pending'
  $sha=Sha-File $pending
  $evidence=$pending+'.interrupted-'+$sha
  Expected-Error {Finalize-RollbackReceipt $f.h $f.st $f.bk $rb $j $f.old $f.new $false $g $false 'after-evidence-move'} 'CI_SYNTHETIC_CRASH'
  if((Test-Path $rb) -or (Test-Path $pending) -or (Sha-File $evidence) -cne $sha){Stop-Unsafe 'CI_283_01_SECOND_CRASH'}
  if((Finalize-RollbackReceipt $f.h $f.st $f.bk $rb $j $f.old $f.new $false $g $true) -cne 'ROLLED_BACK'){
   Stop-Unsafe 'CI_283_01_SECOND_RECOVER'
  }
  if((Finalize-RollbackReceipt $f.h $f.st $f.bk $rb $j $f.old $f.new $false $g) -cne 'ALREADY_RESTORED' -or
     (Sha-File $evidence) -cne $sha){Stop-Unsafe 'CI_283_01_SECOND_REPEAT'}
  Assert-HostTree $f.h $f.old $false
  Assert-HostTree $f.st $f.new $false
  Proof $f
  Write-Host 'IDENT_283_01_EVIDENCE_CRASH=PASS; REPEATED=PASS; BOTH_HOSTS=VERIFIED; DPAPI=UNCHANGED'

  # Full canonical pending, unknown foreign pending, foreign evidence collision,
  # and rollback intent still pointing to the not-yet-restored old backup.
  foreach($scenario in @('full','foreign','collision','not-restored')){
   $f=New-Fixture ('ordinary-rollback-'+$scenario)
   $g=Guard-For $f
   $j=[pscustomobject](Canonical-Receipt $f.proof)
   $rb=Join-Path $f.folder 'rollback'
   $pending=$rb+'.pending'
   if($scenario -cne 'not-restored'){
    $null=Restore-Layout $f.h $f.st $f.bk $f.old $f.new $false $g
   }
   $raw=if($scenario -ceq 'foreign'){'FOREIGN_UNOWNED'}elseif($scenario -ceq 'full'){Receipt-Text $j.secrets}else{(Receipt-Text $j.secrets).Substring(0,35)}
   [IO.File]::WriteAllText($pending,$raw,[Text.UTF8Encoding]::new($false))
   $sha=Sha-File $pending
   if($scenario -ceq 'collision'){
    $evidence=$pending+'.interrupted-'+$sha
    [IO.File]::WriteAllText($evidence,'FOREIGN_EVIDENCE',[Text.UTF8Encoding]::new($false))
    $foreignSha=Sha-File $evidence
   }
   if($scenario -ceq 'full'){
    if((Finalize-RollbackReceipt $f.h $f.st $f.bk $rb $j $f.old $f.new $false $g) -cne 'ROLLED_BACK'){
     Stop-Unsafe 'CI_283_01_FULL_PROMOTE'
    }
    if(Test-Path $pending){Stop-Unsafe 'CI_283_01_FULL_PENDING_RETAINED'}
    Assert-ReceiptPair $j (Read-Record $rb $false)
   }else{
    $reason=if($scenario -ceq 'foreign'){'STOP_PENDING_ROLLBACK_UNTRUSTED'}elseif($scenario -ceq 'collision'){'STOP_PENDING_ROLLBACK_EVIDENCE_CONFLICT'}else{'STOP_ROLLBACK_BACKUP_CONFLICT'}
    Expected-Error {Finalize-RollbackReceipt $f.h $f.st $f.bk $rb $j $f.old $f.new $false $g} $reason
    if((Sha-File $pending) -cne $sha -or (Test-Path $rb)){Stop-Unsafe 'CI_283_01_FOREIGN_TOUCHED'}
    if($scenario -ceq 'collision' -and (Sha-File $evidence) -cne $foreignSha){Stop-Unsafe 'CI_283_01_COLLISION_TOUCHED'}
   }
   if($scenario -ceq 'not-restored'){
    Assert-HostTree $f.h $f.new $false
    Assert-HostTree $f.bk $f.old $false
    if(Test-Path $f.st){Stop-Unsafe 'CI_283_01_UNAUTHORIZED_RENAME'}
   }else{
    Assert-HostTree $f.h $f.old $false
    Assert-HostTree $f.st $f.new $false
   }
   Proof $f
   Write-Host "IDENT_283_01_$scenario=PASS; FOREIGN_UNMODIFIED=YES; BOTH_HOSTS=SAFE; DPAPI=UNCHANGED"
  }
  # IDENT-283-01-R1: crash at the very first instruction after
  # CreateFileW(CREATE_NEW, protected SECURITY_ATTRIBUTES) returns.
  # No Set-Acl has happened: the file MUST already have protected DACL+owner.
  # Recovery must prove both host trees and preserve cert/DPAPI/foreign files.
  $f=New-Fixture 'r1-atomic-rollback-immediate-crash'
  $g=Guard-For $f
  $record=[pscustomobject](Canonical-Receipt $f.proof)
  $rb=Join-Path $f.folder 'rollback'
  $pending=$rb+'.pending'
  if((Restore-Layout $f.h $f.st $f.bk $f.old $f.new $false $g) -cne 'OLD_HOST_RESTORED'){
   Stop-Unsafe 'CI_R1_ORDINARY_LAYOUT'
  }
  Expected-Error {Write-Record $rb $record $false 'after-create'} 'CI_SYNTHETIC_CRASH'
  if(-not (Test-Path -LiteralPath $pending) -or (Test-Path -LiteralPath $rb) -or
     (Get-Item -LiteralPath $pending).Length -ne 0){Stop-Unsafe 'CI_R1_NOT_ZERO_LENGTH'}
  Assert-SyntheticSecurePending $pending
  $protectedAclSddl=(Get-Acl -LiteralPath $pending).Sddl
  $pendingSha=Sha-File $pending
  $evidence=$pending+'.interrupted-'+$pendingSha
  Assert-HostTree $f.h $f.old $false
  Assert-HostTree $f.st $f.new $false
  Proof $f
  if((Finalize-RollbackReceipt $f.h $f.st $f.bk $rb $record $f.old $f.new $false $g) -cne 'ROLLED_BACK'){
   Stop-Unsafe 'CI_R1_FIRST_RECOVER'
  }
  if((Test-Path -LiteralPath $pending) -or -not (Test-Path -LiteralPath $evidence) -or
     (Sha-File $evidence) -cne $pendingSha){Stop-Unsafe 'CI_R1_EVIDENCE_LOSS'}
  Assert-SyntheticSecurePending $evidence
  if((Get-Acl -LiteralPath $evidence).Sddl -cne $protectedAclSddl){Stop-Unsafe 'CI_R1_EVIDENCE_ACL_CHANGED'}
  Assert-ReceiptPair $record (Read-Record $rb $false)
  if((Finalize-RollbackReceipt $f.h $f.st $f.bk $rb $record $f.old $f.new $false $g) -cne 'ALREADY_RESTORED'){
   Stop-Unsafe 'CI_R1_REPEAT_RECOVER'
  }
  Assert-HostTree $f.h $f.old $false
  Assert-HostTree $f.st $f.new $false
  if((Sha-File $evidence) -cne $pendingSha){Stop-Unsafe 'CI_R1_REPEAT_LOST_EVIDENCE'}
  Proof $f
  Write-Host 'IDENT_283_01_R1_ATOMIC_CREATE=PASS; ACL_PROTECTED_BEFORE_FAULT=YES; ZERO_BYTE_PENDING=RECOVERED; REPEAT=PASS; OLD_HOST=RETAINED; NEW_HOST=RETAINED; DPAPI=UNCHANGED; CERT=UNCHANGED; FOREIGN=RETAINED; RECEIPT=CANONICAL'

  # A non-owned pending is never repaired/relabeled, and does not allow
  # a host rename or receipt publication. Negative test for ACL bypass.
  $f=New-Fixture 'r1-unprotected-foreign-pending'
  $g=Guard-For $f
  $record=[pscustomobject](Canonical-Receipt $f.proof)
  $rb=Join-Path $f.folder 'rollback'
  $pending=$rb+'.pending'
  $null=Restore-Layout $f.h $f.st $f.bk $f.old $f.new $false $g
  [IO.File]::WriteAllText($pending,'{"foreign":"unowned"}',[Text.UTF8Encoding]::new($false))
  $foreignSha=Sha-File $pending
  Expected-Error {Finalize-RollbackReceipt $f.h $f.st $f.bk $rb $record $f.old $f.new $false $g} 'STOP_PENDING_ROLLBACK_UNTRUSTED'
  if((Sha-File $pending) -cne $foreignSha -or (Test-Path -LiteralPath $rb)){
   Stop-Unsafe 'CI_R1_FOREIGN_PENDING_MODIFIED'
  }
  Assert-HostTree $f.h $f.old $false
  Assert-HostTree $f.st $f.new $false
  Proof $f
  Write-Host 'IDENT_283_01_R1_FOREIGN=PASS; UNOWNED=STOP; BOTH_HOSTS=VERIFIED; DPAPI=UNCHANGED; CERT=UNCHANGED; FOREIGN_FILES=RETAINED'

  # Previous upgrade proof MUST be complete, canonical and unchanged.
  $f=New-Fixture 'previous-upgrade-evidence'
  $prevDir=Join-Path $f.folder 'host-ident006d-upgrade-backup'
  [IO.Directory]::CreateDirectory($prevDir) | Out-Null
  $priorFiles=@{
   'AzIdentResearchHost.dll'='pinned-original-9df97f2a-host-dll'
   'AzIdentResearchHost.exe'='pinned-original-9df97f2a-host-exe'
  }
  $originalBackupMap=[Collections.Generic.Dictionary[string,object]]::new([StringComparer]::OrdinalIgnoreCase)
  foreach($name in $priorFiles.Keys){
   $source=Join-Path $prevDir $name
   [IO.File]::WriteAllText($source,$priorFiles[$name],[Text.UTF8Encoding]::new($false))
   $originalBackupMap.Add($name,@{length=(Get-Item $source).Length;sha256=(Sha-File $source)})
  }
  $prior=Previous-ReceiptText $f.proof
  $prevIntent=Join-Path $f.folder 'host-ident006d-upgrade-intent.json'
  $prevComplete=Join-Path $f.folder 'host-ident006d-upgrade-complete.json'
  [IO.File]::WriteAllText($prevIntent,$prior,[Text.UTF8Encoding]::new($false))
  [IO.File]::WriteAllText($prevComplete,$prior,[Text.UTF8Encoding]::new($false))
  if((Assert-PreviousUpgrade $f.folder $f.proof $originalBackupMap $false) -cne 'PREVIOUS_UPGRADE=PINNED'){Stop-Unsafe 'CI_PREVIOUS_EVIDENCE_VALID'}
  $originalIntentSha=Sha-File $prevIntent
  [IO.File]::WriteAllText($prevComplete,($prior.Substring(0,$prior.Length-2)),[Text.UTF8Encoding]::new($false))
  $damagedSha=Sha-File $prevComplete
  Expected-Error {Assert-PreviousUpgrade $f.folder $f.proof $originalBackupMap $false} 'STOP_PREVIOUS_RECEIPT_MISMATCH'
  if((Sha-File $prevComplete) -cne $damagedSha -or (Sha-File $prevIntent) -cne $originalIntentSha){Stop-Unsafe 'CI_PREVIOUS_EVIDENCE_TOUCHED'}
  [IO.File]::WriteAllText($prevComplete,$prior,[Text.UTF8Encoding]::new($false))
  $foreignPath=$prevComplete+'.pending'
  [IO.File]::WriteAllText($foreignPath,'FOREIGN',[Text.UTF8Encoding]::new($false))
  $foreignHash=Sha-File $foreignPath
  Expected-Error {Assert-PreviousUpgrade $f.folder $f.proof $originalBackupMap $false} 'STOP_PREVIOUS_UPGRADE_INCOMPLETE_OR_ROLLED_BACK'
  if((Sha-File $foreignPath) -cne $foreignHash){Stop-Unsafe 'CI_PREVIOUS_FOREIGN_CHANGED'}
  Remove-Item -LiteralPath $foreignPath -Force
  if((Assert-PreviousUpgrade $f.folder $f.proof $originalBackupMap $false) -cne 'PREVIOUS_UPGRADE=PINNED'){Stop-Unsafe 'CI_PREVIOUS_VALID_RETRY'}
  # IDENT-283-02 negative cases: full, partial, corrupted and foreign.
  $oldDll=Join-Path $prevDir 'AzIdentResearchHost.dll'
  $oldExe=Join-Path $prevDir 'AzIdentResearchHost.exe'
  $validOldDllSha=Sha-File $oldDll
  [IO.File]::WriteAllText($oldDll,('X'*$priorFiles['AzIdentResearchHost.dll'].Length),[Text.UTF8Encoding]::new($false))
  $damagedBackupSha=Sha-File $oldDll
  Expected-Error {Assert-PreviousUpgrade $f.folder $f.proof $originalBackupMap $false} 'STOP_HOST_TREE_DIGEST'
  if((Sha-File $oldDll) -cne $damagedBackupSha -or (Sha-File $prevIntent) -cne $originalIntentSha){Stop-Unsafe 'CI_DAMAGED_PREVIOUS_BACKUP_TOUCHED'}
  [IO.File]::WriteAllText($oldDll,$priorFiles['AzIdentResearchHost.dll'],[Text.UTF8Encoding]::new($false))
  if((Sha-File $oldDll) -cne $validOldDllSha){Stop-Unsafe 'CI_ORIGINAL_BACKUP_BYTES'}
  $sidelinedOldExe=Join-Path $f.folder 'synthetic-sidelined-oldhost.exe'
  [IO.File]::Move($oldExe,$sidelinedOldExe)
  $absentSha=Sha-File $sidelinedOldExe
  Expected-Error {Assert-PreviousUpgrade $f.folder $f.proof $originalBackupMap $false} 'STOP_HOST_TREE_COUNT'
  if((Sha-File $sidelinedOldExe) -cne $absentSha){Stop-Unsafe 'CI_MISSING_BACKUP_TOUCHED'}
  [IO.File]::Move($sidelinedOldExe,$oldExe)
  $foreignBackup=Join-Path $prevDir 'foreign-not-owned'
  [IO.File]::WriteAllText($foreignBackup,'NEVER_DELETE',[Text.UTF8Encoding]::new($false))
  $foreignSha=Sha-File $foreignBackup
  Expected-Error {Assert-PreviousUpgrade $f.folder $f.proof $originalBackupMap $false} 'STOP_HOST_TREE_COUNT'
  if((Sha-File $foreignBackup) -cne $foreignSha){Stop-Unsafe 'CI_FOREIGN_BACKUP_TOUCHED'}
  Remove-Item -LiteralPath $foreignBackup -Force
  if((Assert-PreviousUpgrade $f.folder $f.proof $originalBackupMap $false) -cne 'PREVIOUS_UPGRADE=PINNED'){Stop-Unsafe 'CI_PREVIOUS_BACKUP_RECOVERED'}
  Proof $f
  Write-Host 'IDENT_283_02_BACKUP=PASS; BYTES=PINNED; CORRUPT=STOP; MISSING=STOP; FOREIGN=STOP; OLD_BACKUP=RETAINED; DPAPI=UNCHANGED'
  Proof $f
  Write-Host 'DIAG_PREVIOUS_RECEIPTS=PASS; CANONICAL=YES; FOREIGN_PENDING=STOP; ORIGINAL_EVIDENCE=RETAINED; DPAPI=UNCHANGED'

  # Full PR283 predecessor verification, including exact 5493254e backup bytes.
  $f=New-Fixture 'previous-pr283-diagnostic-evidence'
  $prevDir=Join-Path $f.folder 'host-ident006d-diag-backup'
  [IO.Directory]::CreateDirectory($prevDir) | Out-Null
  $fixtureFiles=@{
   'AzIdentResearchHost.dll'='synthetic-pr280-diagnostic-previous-host-dll'
   'AzIdentResearchHost.exe'='synthetic-pr280-diagnostic-previous-host-exe'
  }
  $prevMap=[Collections.Generic.Dictionary[string,object]]::new([StringComparer]::OrdinalIgnoreCase)
  foreach($name in $fixtureFiles.Keys){
   $source=Join-Path $prevDir $name
   [IO.File]::WriteAllText($source,$fixtureFiles[$name],[Text.UTF8Encoding]::new($false))
   $prevMap.Add($name,@{length=(Get-Item $source).Length;sha256=(Sha-File $source)})
  }
  $prior=Previous-DiagnosticReceiptText $f.proof
  $prevIntent=Join-Path $f.folder 'host-ident006d-diag-intent.json'
  $prevComplete=Join-Path $f.folder 'host-ident006d-diag-complete.json'
  [IO.File]::WriteAllText($prevIntent,$prior,[Text.UTF8Encoding]::new($false))
  [IO.File]::WriteAllText($prevComplete,$prior,[Text.UTF8Encoding]::new($false))
  if((Assert-PreviousDiagnosticUpgrade $f.folder $f.proof $prevMap $false) -cne 'PREVIOUS_DIAGNOSTIC=PINNED'){Stop-Unsafe 'CI_PR283_SOURCE_CHAIN'}
  $originalIntentSha=Sha-File $prevIntent
  $dll=Join-Path $prevDir 'AzIdentResearchHost.dll'
  $goodDllSha=Sha-File $dll
  [IO.File]::WriteAllText($dll,('Z'*$fixtureFiles['AzIdentResearchHost.dll'].Length),[Text.UTF8Encoding]::new($false))
  $badDllSha=Sha-File $dll
  Expected-Error {Assert-PreviousDiagnosticUpgrade $f.folder $f.proof $prevMap $false} 'STOP_HOST_TREE_DIGEST'
  if((Sha-File $dll) -cne $badDllSha){Stop-Unsafe 'CI_PR283_BACKUP_TOUCHED'}
  [IO.File]::WriteAllText($dll,$fixtureFiles['AzIdentResearchHost.dll'],[Text.UTF8Encoding]::new($false))
  if((Sha-File $dll) -cne $goodDllSha){Stop-Unsafe 'CI_PR283_BACKUP_RESTORATION_FIXTURE'}
  $foreign=Join-Path $prevDir 'foreigner.keep'
  [IO.File]::WriteAllText($foreign,'NEVER_DELETE',[Text.UTF8Encoding]::new($false))
  $foreignSha=Sha-File $foreign
  Expected-Error {Assert-PreviousDiagnosticUpgrade $f.folder $f.proof $prevMap $false} 'STOP_HOST_TREE_COUNT'
  if((Sha-File $foreign) -cne $foreignSha){Stop-Unsafe 'CI_PR283_FOREIGN_DELETED'}
  Remove-Item -LiteralPath $foreign -Force
  $exe=Join-Path $prevDir 'AzIdentResearchHost.exe'
  $sidelined=Join-Path $f.folder 'synthetic-missing-pr283-host.exe'
  [IO.File]::Move($exe,$sidelined)
  $sidelinedSha=Sha-File $sidelined
  Expected-Error {Assert-PreviousDiagnosticUpgrade $f.folder $f.proof $prevMap $false} 'STOP_HOST_TREE_COUNT'
  if((Sha-File $sidelined) -cne $sidelinedSha){Stop-Unsafe 'CI_PR283_MISSING_BACKUP_TOUCHED'}
  [IO.File]::Move($sidelined,$exe)
  [IO.File]::WriteAllText($prevComplete,$prior.Substring(0,$prior.Length-1),[Text.UTF8Encoding]::new($false))
  $corruptedReceiptSha=Sha-File $prevComplete
  Expected-Error {Assert-PreviousDiagnosticUpgrade $f.folder $f.proof $prevMap $false} 'STOP_PREVIOUS_DIAG_RECEIPT_MISMATCH'
  if((Sha-File $prevComplete) -cne $corruptedReceiptSha){Stop-Unsafe 'CI_PR283_RECEIPT_CHANGED'}
  [IO.File]::WriteAllText($prevComplete,$prior,[Text.UTF8Encoding]::new($false))
  $pending=Join-Path $f.folder 'host-ident006d-diag-rollback.json.pending'
  [IO.File]::WriteAllText($pending,'FOREIGN',[Text.UTF8Encoding]::new($false))
  $pendingSha=Sha-File $pending
  Expected-Error {Assert-PreviousDiagnosticUpgrade $f.folder $f.proof $prevMap $false} 'STOP_PREVIOUS_DIAG_INCOMPLETE_OR_ROLLED_BACK'
  if((Sha-File $pending) -cne $pendingSha){Stop-Unsafe 'CI_PR283_PENDING_CHANGED'}
  Remove-Item -LiteralPath $pending -Force
  if((Assert-PreviousDiagnosticUpgrade $f.folder $f.proof $prevMap $false) -cne 'PREVIOUS_DIAGNOSTIC=PINNED' -or
     (Sha-File $prevIntent) -cne $originalIntentSha){Stop-Unsafe 'CI_PR283_SECOND_VERIFICATION'}
  Proof $f
  Write-Host 'MCPPATH_PR283_PREDECESSOR=PASS; PR283_HOST_BACKUP=PINNED; CANONICAL_RECEIPTS=PASS; CORRUPT=STOP; MISSING=STOP; FOREIGN=STOP; PENDING=STOP; DPAPI=UNCHANGED'

  $af=[Collections.Generic.Dictionary[string,object]]::new([StringComparer]::Ordinal)
  $bf=[Collections.Generic.Dictionary[string,object]]::new([StringComparer]::Ordinal)
  $names=@('payload/bridge/AzIdentResearch.dll','payload/bridge/AzIdentResearch.exe',
           'payload/host/AzIdentResearchHost.dll','payload/host/AzIdentResearchHost.exe',
           'payload/tunnel/tunnel-client.exe')
  foreach($n in $names){
   $beforeHash=if($n -ceq 'payload/host/AzIdentResearchHost.exe'){$oldExeSha}elseif($n -ceq 'payload/host/AzIdentResearchHost.dll'){$oldDllSha}else{'a'*64}
   $afterHash=if($n -ceq 'payload/host/AzIdentResearchHost.exe'){$newExeSha}elseif($n -ceq 'payload/host/AzIdentResearchHost.dll'){$newDllSha}else{$beforeHash}
   $af.Add($n,[pscustomobject]@{sha256=$beforeHash;length=123})
   $bf.Add($n,[pscustomobject]@{sha256=$afterHash;length=123})
  }
  Assert-BundleDelta @{files=$af} @{files=$bf}
  $bf['payload/tunnel/tunnel-client.exe'].sha256='c'*64
  Expected-Error {Assert-BundleDelta @{files=$af} @{files=$bf}} 'STOP_UNAPPROVED_BUNDLE_DIFF'
  $bf['payload/tunnel/tunnel-client.exe'].sha256=$af['payload/tunnel/tunnel-client.exe'].sha256
  $bf['payload/bridge/AzIdentResearch.dll'].sha256='d'*64
  Expected-Error {Assert-BundleDelta @{files=$af} @{files=$bf}} 'STOP_UNAPPROVED_BUNDLE_DIFF'
  Write-Host 'HOST_MCPPATH_UPGRADE_CI=PASS; DIAG_PREVIOUS_RECEIPTS=PASS; HOST_ONLY_DELTA=PASS; ROLLBACK=PASS; FOREIGN=RETAINED; DPAPI=UNCHANGED; IDENT=NONE; SERVICE=NONE; SQL=NONE; TUNNEL=NONE'
 }finally{
  if($base.StartsWith([IO.Path]::GetFullPath($env:RUNNER_TEMP).TrimEnd('\')+'\',[StringComparison]::OrdinalIgnoreCase)){
   Remove-Item -LiteralPath $base -Recurse -Force -ErrorAction SilentlyContinue
  }
 }
}
# Windows CI only. Validates both pinned ZIPs and every manifest file byte
# without touching EX-18-4 service, registry, secrets or SQL.
function Invoke-CIPackage {
 if($env:GITHUB_ACTIONS -cne 'true' -or
    [Environment]::OSVersion.Platform -ne [PlatformID]::Win32NT){Stop-Unsafe 'CI_ONLY'}
 Assert-SyntheticPath $OriginalPackage
 Assert-SyntheticPath $PreviousPackage
 Assert-SyntheticPath $OldPackage
 Assert-SyntheticPath $NewPackage
 $original=$null;$previous=$null;$old=$null;$new=$null
 try{
  $original=Get-Zip $OriginalPackage $originalInstallZipSha $originalInstallCommit $originalInstallTree
  $previous=Get-Zip $PreviousPackage $firstUpgradeZipSha $previousCommit $previousTree
  $old=Get-Zip $OldPackage $oldZipSha $oldCommit $oldTree
  $new=Get-Zip $NewPackage $newZipSha $newCommit $newTree
  Assert-BundleDelta $old $new
  $originalMap=Host-Map $original
  $previousMap=Host-Map $previous
  $a=Host-Map $old
  $b=Host-Map $new
  if($originalMap.Count -ne $a.Count){Stop-Unsafe 'ORIGINAL_HOST_FILESET_MISMATCH'}
  if($previousMap.Count -ne $a.Count){Stop-Unsafe 'PREVIOUS_HOST_FILESET_MISMATCH'}
  if($a.Count -ne $b.Count){Stop-Unsafe 'HOST_COUNT_DIFFERENT'}
  foreach($bundle in @($original,$previous,$old,$new)){
   foreach($n in $bundle.files.Keys){
    $entry=$bundle.archive.GetEntry($n)
    if($null -eq $entry){Stop-Unsafe 'ZIP_FILE_MISSING'}
    $stream=$entry.Open()
    $sha=[Security.Cryptography.SHA256]::Create()
    try{$hash=[BitConverter]::ToString($sha.ComputeHash($stream)).Replace('-','').ToLowerInvariant()}
    finally{$sha.Dispose();$stream.Dispose()}
    if($hash -cne [string]$bundle.files[$n].sha256){Stop-Unsafe 'PACKAGE_MANIFEST_DIGEST'}
   }
  }
  Write-Host 'HOST_MCPPATH_UPGRADE_PACKAGE=PASS; ORIGINAL_ZIP=PINNED; PREVIOUS_ZIP=PINNED; OLD_ZIP=PINNED; NEW_ZIP=PINNED; MANIFEST=PASS; PREVIOUS_BACKUP_SOURCE=PINNED; HOST_ONLY_DELTA=PASS; SQL=NONE; SERVICE=NONE; TUNNEL=NONE'
 }finally{Close-Zip $new;Close-Zip $old;Close-Zip $previous;Close-Zip $original}
}
if($Mode -eq 'CISynthetic'){Invoke-CISynthetic}
elseif($Mode -eq 'CIPackage'){Invoke-CIPackage}
else{Invoke-Source}
