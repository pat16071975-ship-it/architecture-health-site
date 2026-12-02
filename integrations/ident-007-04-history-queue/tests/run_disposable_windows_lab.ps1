# SOURCE ONLY: disposable GitHub-hosted Windows CI machine, NEVER EX-18-4.
# Registers a DISABLED dummy SCM identity solely for SID resolution (no start),
# creates one isolated NTFS synthetic queue, runs actual DPAPI/JOURNAL tests,
# then removes the fixture and the disabled dummy entry in finally.
param([Parameter(Mandatory=$true)][string]$TestExe)
$ErrorActionPreference='Stop'
if($env:GITHUB_ACTIONS -cne 'true' -or
   $env:RUNNER_OS -cne 'Windows' -or
   $env:RUNNER_ENVIRONMENT -cne 'github-hosted' -or
   $env:GITHUB_REF -cne 'refs/heads/feat/ident-007-04-history-queue-adapter-20261202'){
    throw 'ONLY_DISPOSABLE_GITHUB_RUNNER'
}
if(-not (Test-Path -LiteralPath $TestExe -PathType Leaf)){throw 'SYNTHETIC_TEST_EXE_MISSING'}
$name='AzIdent006C'
if(Get-Service -Name $name -ErrorAction SilentlyContinue){throw 'EXISTING_SERVICE_STOP'}
$root=Join-Path $env:RUNNER_TEMP ('ident-007-04-ci-'+[guid]::NewGuid().ToString('N'))
$queue=Join-Path $root 'protected-journal'
$sc=Join-Path $env:WINDIR 'System32\sc.exe'
$created=$false
try {
    $bin=Join-Path $env:WINDIR 'System32\cmd.exe'
    & $sc create $name binPath= $bin start= disabled type= own | Out-Null
    if($LASTEXITCODE -ne 0){throw 'CI_STUB_CREATE_FAIL'}
    $created=$true
    & $sc sidtype $name unrestricted | Out-Null
    if($LASTEXITCODE -ne 0){throw 'CI_STUB_SIDTYPE_FAIL'}
    $svc=Get-CimInstance Win32_Service -Filter "Name='$name'"
    if(-not $svc -or $svc.State -cne 'Stopped' -or $svc.StartMode -cne 'Disabled'){
        throw 'DUMMY_SCM_MUST_REMAIN_DISABLED'
    }
    $admin=[Security.Principal.SecurityIdentifier]::new(
        [Security.Principal.WellKnownSidType]::BuiltinAdministratorsSid,$null)
    $system=[Security.Principal.SecurityIdentifier]::new(
        [Security.Principal.WellKnownSidType]::LocalSystemSid,$null)
    $service=([Security.Principal.NTAccount]::new('NT SERVICE',$name)).Translate(
        [Security.Principal.SecurityIdentifier])
    [IO.Directory]::CreateDirectory($queue) | Out-Null
    $acl=[Security.AccessControl.DirectorySecurity]::new()
    $acl.SetAccessRuleProtection($true,$false)
    $acl.SetOwner($admin)
    foreach($sid in @($admin,$system,$service)){
        $rule=[Security.AccessControl.FileSystemAccessRule]::new(
            $sid,[Security.AccessControl.FileSystemRights]::FullControl,
            [Security.AccessControl.InheritanceFlags]'ContainerInherit, ObjectInherit',
            [Security.AccessControl.PropagationFlags]::None,
            [Security.AccessControl.AccessControlType]::Allow)
        $acl.AddAccessRule($rule)
    }
    [IO.Directory]::SetAccessControl($queue,$acl)
    $env:IDENT00704_CI_JOURNAL=$queue
    & $TestExe $queue
    if($LASTEXITCODE -ne 0){throw 'HISTORY_QUEUE_SYNTHETIC_FAILED'}
    Write-Output 'IDENT00704_REAL_DPAPI_JOURNAL=PASS; DUMMY_SCM_START=NEVER; LIVE_IDENT=NONE; HTTP=FAKE'
}
finally {
    Remove-Item Env:\IDENT00704_CI_JOURNAL -ErrorAction SilentlyContinue
    if(Test-Path -LiteralPath $root){
        try {
            # Test-owned ACL fixture only. No ordinary user, source or host data.
            Remove-Item -LiteralPath $root -Recurse -Force -ErrorAction Stop
        } catch { Write-Output 'CI_ONLY_FIXTURE_RETAINED_FOR_RUNNER_TEARDOWN' }
    }
    if($created){
        & $sc delete $name | Out-Null
        if($LASTEXITCODE -ne 0){throw 'CI_DUMMY_SERVICE_DELETE_FAILED'}
    }
}
