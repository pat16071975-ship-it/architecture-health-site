# IDENT-007: local installer/orchestrator for the new dedicated sender only.
# No change to IDENT, its SQL permissions, the old AzIdentResearch service,
# system/ancestor ACLs, disks or other applications. No remote installation.
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][ValidateSet('Prepare','Enable','Disable','Status')][string]$Mode,
    [Parameter(Mandatory=$true)][string]$ManifestSha256,
    [string]$ExpectedComputerName='EX-18-4',
    [string]$Template,
    [string]$Certificate
)
Set-StrictMode -Version Latest
$ErrorActionPreference='Stop'
$name='AzIdent006C'
$root=Join-Path ([Environment]::GetFolderPath([Environment+SpecialFolder]::ProgramFiles)) 'AZ-IDENT006C'
$app=Join-Path $root 'app'
$exe=Join-Path $app 'AzIdentSender.exe'
$installer=Join-Path $PSScriptRoot 'sender-install.ps1'
$package=Join-Path $PSScriptRoot 'runtime'
function Require([bool]$Condition,[string]$Code){if(-not $Condition){throw $Code}}
function Step([string]$Operation,[string]$Confirmation='') {
    $argsList=@('-NoLogo','-NoProfile','-File',$installer,'-Mode',$Operation,
        '-ExpectedComputerName',$ExpectedComputerName,'-ExpectedMachineGuidSha256',$machine,
        '-ManifestSha256',$ManifestSha256)
    if($Operation -eq 'Stage'){$argsList+=@('-PackageDirectory',$package)}
    if($Confirmation){$argsList+=@('-Confirm',$Confirmation)}
    & powershell.exe @argsList
    Require ($LASTEXITCODE -eq 0) ('SENDER_'+$Operation.ToUpperInvariant()+'_FAILED')
}
function HostLine([string]$Argument) {
    $lines=@(& $exe $Argument)
    Require ($LASTEXITCODE -eq 0 -and $lines.Count -eq 1) 'HOST_STATUS_FAILED'
    return [string]$lines[0]
}
function HostAction([string[]]$Arguments,[string]$Code) {
    # Never capture or redirect the local hidden password input.
    & $exe @Arguments
    Require ($LASTEXITCODE -eq 0) $Code
}
function LocalService {return Get-CimInstance Win32_Service -Filter "Name='$name'"}
function DisableOwn {Step 'Disable' 'IDENT-006C-DISABLE'}
try{
    Require ($PSVersionTable.PSEdition -eq 'Desktop' -and [Environment]::Is64BitProcess) 'WINDOWS_PS51_X64_REQUIRED'
    $principal=[Security.Principal.WindowsPrincipal]::new([Security.Principal.WindowsIdentity]::GetCurrent())
    Require $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator) 'ADMIN_REQUIRED'
    Require ($env:COMPUTERNAME -ieq $ExpectedComputerName) 'WRONG_HOST'
    Require ($ManifestSha256 -cmatch '^[0-9a-f]{64}$') 'MANIFEST_HASH_REQUIRED'
    $guid=[string](Get-ItemProperty -LiteralPath 'HKLM:\SOFTWARE\Microsoft\Cryptography' -Name MachineGuid).MachineGuid
    $hasher=[Security.Cryptography.SHA256]::Create()
    try{$machine=[BitConverter]::ToString($hasher.ComputeHash([Text.Encoding]::UTF8.GetBytes($guid))).Replace('-','').ToLowerInvariant()}
    finally{$hasher.Dispose()}
    # Clear process-only .NET startup injection parameters as in the original installer.
    foreach($v in @('DOTNET_STARTUP_HOOKS','DOTNET_ADDITIONAL_DEPS','DOTNET_SHARED_STORE','CORECLR_ENABLE_PROFILING','CORECLR_PROFILER','CORECLR_PROFILER_PATH','COR_ENABLE_PROFILING','COR_PROFILER','COR_PROFILER_PATH')){
        [Environment]::SetEnvironmentVariable($v,$null,[EnvironmentVariableTarget]::Process)
    }
    $svc=LocalService
    if($Mode -eq 'Prepare' -and $null -eq $svc){
        Require (-not (Test-Path -LiteralPath $root)) 'EXISTING_ROOT_NOT_ADOPTED'
        Require (-not [string]::IsNullOrWhiteSpace($Template) -and -not [string]::IsNullOrWhiteSpace($Certificate)) 'TEMPLATE_AND_PIN_REQUIRED'
        Require ((Test-Path -LiteralPath $Template -PathType Leaf) -and (Test-Path -LiteralPath $Certificate -PathType Leaf)) 'INPUT_FILE_MISSING'
        Step 'Stage' 'IDENT-006C-STAGE'
    }
    # The original installer verifies the exact service, original private paths
    # and installed files. It does not repair or adopt unknown installations.
    Step 'Verify'
    $phase=HostLine '--phase'
    if($Mode -eq 'Status'){
        $svc=LocalService
        Write-Output "SERVICE=$($svc.State); START=$($svc.StartMode)"
        Write-Output $phase
        Write-Output (HostLine '--bootstrap-status')
        if($phase -ne 'PHASE=BOOTSTRAP_REQUIRED'){HostAction @('--progress') 'PROGRESS_FAILED'}
        exit 0
    }
    if($Mode -eq 'Disable'){DisableOwn;exit 0}
    if($Mode -eq 'Enable'){
        Require ($phase -in @('PHASE=CONFIG_PRESENT','PHASE=DELIVERY_AUTHORIZED')) 'PREPARE_FIRST'
        $svc=LocalService
        if($phase -eq 'PHASE=DELIVERY_AUTHORIZED' -and $svc.State -eq 'Running' -and $svc.StartMode -eq 'Auto'){
            Write-Output 'DELIVERY=ALREADY_RUNNING'
            exit 0
        }
        if($svc.State -ne 'Stopped' -or $svc.StartMode -ne 'Disabled'){DisableOwn}
        # Enable is the explicit request to start sending to the already
        # registered receiver. Prepare never opens an HTTPS connection.
        HostAction @('--authorize-delivery') 'DELIVERY_AUTHORIZATION_FAILED'
        Step 'Enable' 'IDENT-006C-ENABLE'
        exit 0
    }
    Require ($Mode -eq 'Prepare') 'MODE_REQUIRED'
    if($phase -eq 'PHASE=DELIVERY_AUTHORIZED'){
        Write-Output 'PREPARE=ALREADY_PROVISIONED; DELIVERY_AUTHORIZED=YES'
        exit 0
    }
    # Prepare/retry affects only our own exact new service, never other services.
    $svc=LocalService
    if($svc.State -ne 'Stopped' -or $svc.StartMode -ne 'Disabled'){DisableOwn}
    if($phase -eq 'PHASE=BOOTSTRAP_REQUIRED'){
        Require (-not [string]::IsNullOrWhiteSpace($Template) -and -not [string]::IsNullOrWhiteSpace($Certificate)) 'TEMPLATE_AND_PIN_REQUIRED'
        $Template=[IO.Path]::GetFullPath($Template)
        $Certificate=[IO.Path]::GetFullPath($Certificate)
        HostAction @('--begin',$Template,$Certificate) 'BEGIN_FAILED'
        try{
            Set-Service -Name $name -StartupType Manual
            Start-Service -Name $name
            $until=[DateTime]::UtcNow.AddMinutes(5)
            $ready=$false
            do{
                $status=HostLine '--bootstrap-status'
                if($status -in @('BOOTSTRAP_STATUS=SEED_DURABLE','BOOTSTRAP_STATUS=SEED_ALREADY_DURABLE')){$ready=$true;break}
                if($status.StartsWith('BOOTSTRAP_STATUS=BLOCKED_', [StringComparison]::Ordinal)){
                    Write-Output $status
                    throw 'COLLECTION_BLOCKED'
                }
                $svc=LocalService
                Require ($null -ne $svc -and $svc.State -ne 'Stopped') 'COLLECTOR_STOPPED'
                Start-Sleep -Seconds 1
            }while([DateTime]::UtcNow -lt $until)
            Require $ready 'COLLECTION_TIMEOUT'
            Write-Output 'SEED_DURABLE=YES'
        }finally{
            DisableOwn
        }
    }else{
        Require ($phase -eq 'PHASE=CONFIG_PRESENT') 'UNKNOWN_PHASE'
    }
    HostAction @('--complete') 'COMPLETE_FAILED'
    HostAction @('--progress') 'PROGRESS_FAILED'
    Write-Output 'PREPARE=PASS; SERVICE=DISABLED; DELIVERY=NOT_STARTED'
    exit 0
}catch{
    $reason=$_.Exception.Message
    if($reason -cnotmatch '^[A-Z_]+$'){$reason='LOCAL_VALIDATION_OR_RUNTIME'}
    Write-Output ('STOP='+$reason)
    exit 1
}
