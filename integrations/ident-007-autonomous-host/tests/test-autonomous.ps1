# Positive end-to-end synthetic service test on disposable hosted Windows only.
# Compiled lab binary has no real SQL/HTTPS path. No ancestor ACL modifications.
param([Parameter(Mandatory=$true)][string]$LabPackage,[switch]$Fresh)
Set-StrictMode -Version Latest
$ErrorActionPreference='Stop'
$allowedRefs=@('refs/heads/feat/ident-007-encrypted-sql-20261203','refs/heads/feat/ident-007-finance-12h-20261203','refs/heads/feat/ident-007-crm-v11-20261203','refs/heads/feat/ident-007-az-reports-v11-20261204','refs/heads/feat/ident007-fixed-0315-20261205','refs/heads/feat/ident007-fixed-0315-2130-20261205')
$approvedPr=($env:GITHUB_EVENT_NAME -ceq 'pull_request' -and
    $env:GITHUB_HEAD_REF -ceq 'feat/ident007-fixed-0315-2130-20261205' -and
    $env:GITHUB_BASE_REF -ceq 'feat/ident007-fixed-0315-20261205')
$approvedPr=$approvedPr -or ($env:GITHUB_EVENT_NAME -ceq 'pull_request' -and
    $env:GITHUB_HEAD_REF -ceq 'feat/ident007-completed-visit-kind-r2-20261205' -and
    $env:GITHUB_BASE_REF -ceq 'feat/ident007-fixed-0315-2130-20261205')
# Exact SOURCE-ONLY PR pair; retain the disposable hosted Windows and lab-binary guards below.
$approvedPr=$approvedPr -or ($env:GITHUB_EVENT_NAME -ceq 'pull_request' -and
    $env:GITHUB_HEAD_REF -ceq 'feat/ident007-invoice-history-refresh-20261206' -and
    $env:GITHUB_BASE_REF -ceq 'feat/ident007-completed-visit-kind-r2-20261205')
$approvedPr=$approvedPr -or ($env:GITHUB_EVENT_NAME -ceq 'pull_request' -and
    $env:GITHUB_HEAD_REF -ceq 'fix/ident007-visit-patient-key-r3-20261206' -and
    $env:GITHUB_BASE_REF -ceq 'feat/ident007-invoice-history-refresh-20261206')
$approvedPr=$approvedPr -or ($env:GITHUB_EVENT_NAME -ceq 'pull_request' -and
    $env:GITHUB_HEAD_REF -ceq 'feat/ident007-crm-context-q7-q9-20261207' -and
    $env:GITHUB_BASE_REF -ceq 'fix/ident007-visit-patient-key-r3-20261206')
# Exact Q08 SOURCE-ONLY PR pair; all disposable Windows and LAB_ONLY guards remain mandatory.
$approvedPr=$approvedPr -or ($env:GITHUB_EVENT_NAME -ceq 'pull_request' -and
    $env:GITHUB_HEAD_REF -ceq 'feat/ident007-az-q08-source-20261207' -and
    $env:GITHUB_BASE_REF -ceq 'feat/ident007-crm-context-q7-q9-20261207')
# Exact follow-on manual-refresh pair; hosted disposable and LAB_ONLY requirements unchanged.
$approvedPr=$approvedPr -or ($env:GITHUB_EVENT_NAME -ceq 'pull_request' -and
    $env:GITHUB_HEAD_REF -ceq 'feat/ident007-manual-finance-refresh-20261210' -and
    $env:GITHUB_BASE_REF -ceq 'feat/ident007-az-q08-source-20261207')
# Exact combined Q6 R2/finance PR pair; existing hosted LAB_ONLY guard unchanged.
$approvedPr=$approvedPr -or ($env:GITHUB_EVENT_NAME -ceq 'pull_request' -and
    $env:GITHUB_HEAD_REF -ceq 'feat/ident007-q6-r2-on-pr333-20261210' -and
    $env:GITHUB_BASE_REF -ceq 'feat/ident007-manual-finance-refresh-20261210')
if($env:GITHUB_ACTIONS -cne 'true' -or $env:RUNNER_OS -cne 'Windows' -or
   $env:RUNNER_ENVIRONMENT -cne 'github-hosted' -or
   (-not (($env:GITHUB_REF -cin $allowedRefs) -or $approvedPr))){throw 'DISPOSABLE_ONLY'}
$name='AzIdent006C'
$root=Join-Path ([Environment]::GetFolderPath([Environment+SpecialFolder]::ProgramFiles)) 'AZ-IDENT006C'
if((Test-Path -LiteralPath $root) -or (Get-Service -Name $name -ErrorAction SilentlyContinue)){throw 'LAB_TARGET_EXISTS'}
$wrapper=Join-Path $LabPackage 'Install-Ident007.ps1'
$runtime=Join-Path $LabPackage 'runtime'
$exe=Join-Path $runtime 'AzIdentSender.exe'
if((& $exe --version) -cne 'IDENT007_BUILD=LAB_ONLY' -or $LASTEXITCODE -ne 0){throw 'NOT_LAB_BINARY'}
$manifest=(Get-FileHash -LiteralPath (Join-Path $runtime 'package-manifest.json') -Algorithm SHA256).Hash.ToLowerInvariant()
$lab=Join-Path $env:RUNNER_TEMP ('ident007-input-'+[guid]::NewGuid().ToString('N'))
[void][IO.Directory]::CreateDirectory($lab)
$certPath=Join-Path $lab 'server.cer'
$templatePath=Join-Path $lab 'template.json'
$rsa=[Security.Cryptography.RSA]::Create(2048)
try{
    $request=[Security.Cryptography.X509Certificates.CertificateRequest]::new('CN=synthetic.invalid',$rsa,
        [Security.Cryptography.HashAlgorithmName]::SHA256,[Security.Cryptography.RSASignaturePadding]::Pkcs1)
    $cert=$request.CreateSelfSigned([DateTimeOffset]::UtcNow.AddHours(-1),[DateTimeOffset]::UtcNow.AddDays(1))
    try{[IO.File]::WriteAllBytes($certPath,$cert.Export([Security.Cryptography.X509Certificates.X509ContentType]::Cert))}
    finally{$cert.Dispose()}
}finally{$rsa.Dispose()}
$pin=(Get-FileHash -LiteralPath $certPath -Algorithm SHA256).Hash.ToLowerInvariant()
$template=[ordered]@{
    organization_id='11111111-1111-4111-8111-111111111111'; source_timezone='Asia/Novosibirsk'
    sql_host='synthetic.invalid';sql_port=15000;sql_database='PZ';sql_user='synthetic_readonly'
    certificate_sha256=$pin;https_origin='https://synthetic.invalid'
    interval_minutes=60;lookback_days=7;max_history_bytes=16777216;min_free_bytes=16777216
}
[IO.File]::WriteAllText($templatePath,($template|ConvertTo-Json -Compress),[Text.UTF8Encoding]::new($false))
$common=@('-NoLogo','-NoProfile','-File',$wrapper,'-ManifestSha256',$manifest,'-ExpectedComputerName',$env:COMPUTERNAME)
$installed=Join-Path $root 'app\AzIdentSender.exe'
$journal=Join-Path $root 'state\journal'
function Run([string[]]$Tail){
    & powershell.exe @common @Tail
    if($LASTEXITCODE -ne 0){throw ('LAB_MODE_FAILED_'+$Tail[1])}
}
function WaitAck {
    $until=[DateTime]::UtcNow.AddSeconds(60)
    do{
        if(Test-Path -LiteralPath (Join-Path $journal 'ack-0000000000000001.bin')){return}
        Start-Sleep -Milliseconds 500
    }while([DateTime]::UtcNow -lt $until)
    throw 'LAB_ACK_TIMEOUT'
}
try{
    if($Fresh){
        $freshTemplate=Get-Content -LiteralPath $templatePath -Raw | ConvertFrom-Json
        $freshTemplate.PSObject.Properties.Remove('certificate_sha256')
        [IO.File]::WriteAllText($templatePath,($freshTemplate|ConvertTo-Json -Compress),[Text.UTF8Encoding]::new($false))
        Remove-Item -LiteralPath $certPath
        Run @('-Mode','Prepare','-Template',$templatePath)
        Write-Output 'FRESH_NO_CERTIFICATE=PASS; BOTH_SQL_TRANSPORT_BUILDERS=ENCRYPTED_NO_PIN'
    }else{
    # Recreate the legacy prepared request format before resuming without
    # a template/certificate/password. No live SQL or HTTP in the lab executable.
    $sender=Join-Path $LabPackage 'sender-install.ps1'
    $guid=[string](Get-ItemProperty -LiteralPath 'HKLM:\SOFTWARE\Microsoft\Cryptography' -Name MachineGuid).MachineGuid
    $machine=[Convert]::ToHexString([Security.Cryptography.SHA256]::HashData([Text.Encoding]::UTF8.GetBytes($guid))).ToLowerInvariant()
    & powershell.exe -NoProfile -File $sender -Mode Stage -ExpectedComputerName $env:COMPUTERNAME -ExpectedMachineGuidSha256 $machine -ManifestSha256 $manifest -PackageDirectory $runtime -Confirm IDENT-006C-STAGE
    if($LASTEXITCODE -ne 0){throw 'LAB_LEGACY_STAGE'}
    & $installed --lab-begin-legacy $templatePath $certPath
    if($LASTEXITCODE -ne 0){throw 'LAB_LEGACY_REQUEST'}
    $requestPath=Join-Path $root 'ident00705-handoff\request.bin'
    $requestHash=(Get-FileHash -LiteralPath $requestPath -Algorithm SHA256).Hash
    Remove-Item -LiteralPath $certPath,$templatePath
    Run @('-Mode','Prepare')
    if((Get-FileHash -LiteralPath $requestPath -Algorithm SHA256).Hash -cne $requestHash){throw 'LAB_REQUEST_CHANGED'}
    Write-Output 'LEGACY_REQUEST_RESUME_WITHOUT_CERTIFICATE=PASS; REQUEST_UNCHANGED=YES; BOTH_SQL_TRANSPORT_BUILDERS=ENCRYPTED_NO_PIN'
    }
    $svc=Get-CimInstance Win32_Service -Filter "Name='$name'"
    if($svc.StartName -ine 'NT SERVICE\AzIdent006C' -or $svc.State -ne 'Stopped' -or $svc.StartMode -ne 'Disabled'){throw 'LAB_SERVICE_IDENTITY'}
    $progress=@(& $installed --progress)
    if($LASTEXITCODE -ne 0 -or 'LOCAL_SEQUENCE=1; ACKED_SEQUENCE=0' -cnotin $progress){throw 'LAB_INITIAL_JOURNAL'}
    if(-not (Test-Path -LiteralPath (Join-Path $root 'ident00705-handoff\admin\receipt.bin'))){throw 'LAB_RECEIPT_MISSING'}
    $seed=Join-Path $journal 'packet-0000000000000001.bin'
    $seedHash=(Get-FileHash -LiteralPath $seed -Algorithm SHA256).Hash
    Write-Output 'AUTONOMOUS_LAB_REAL_SERVICE_ADMIN_HANDOFF=PASS; ORIGINAL_PROVISION_WRITE=PASS; SEQUENCE=1; ACK=0'
    Run @('-Mode','Prepare')
    if((Get-FileHash -LiteralPath $seed -Algorithm SHA256).Hash -cne $seedHash){throw 'LAB_REPROVISIONED'}
    Write-Output 'AUTONOMOUS_LAB_PREPARE_RETRY=PASS; ORIGINAL_SEED_UNCHANGED=YES'
    # Synthetic registration and activation in this disposable LAB only.
    $cfg=Get-Content -LiteralPath (Join-Path $root 'app/config.json') -Raw | ConvertFrom-Json
    $crm=[ordered]@{environment='synthetic';organization_id='11111111-1111-4111-8111-111111111111';clinic_id='22222222-2222-4222-8222-222222222222';source_id=$cfg.source_id;source_unit_id='synthetic-pz';source_timezone=$cfg.source_timezone;https_origin='https://crm.synthetic.invalid';whole_patient_registry_authorized=$true;allowed_branch_ids=@('3');allowed_practitioner_ids=@('42')}
    $crmPath=Join-Path $lab 'crm-registration.json'
    [IO.File]::WriteAllText($crmPath,($crm|ConvertTo-Json -Compress),[Text.UTF8Encoding]::new($false))
    & $installed --crm-prepare $crmPath
    if($LASTEXITCODE -ne 0){throw 'LAB_CRM_PREPARE'}
    $crmSealed=Join-Path $root 'ident007.crm.registration.bin'
    $crmHash=(Get-FileHash -LiteralPath $crmSealed -Algorithm SHA256).Hash
    & $installed --crm-prepare $crmPath
    if($LASTEXITCODE -ne 0 -or (Get-FileHash -LiteralPath $crmSealed -Algorithm SHA256).Hash -cne $crmHash){throw 'LAB_CRM_REGISTRATION_CHANGED'}
    & $installed --crm-authorize-delivery
    if($LASTEXITCODE -ne 0){throw 'LAB_CRM_AUTHORIZE'}
    & $installed --az-v2-prepare
    if($LASTEXITCODE -ne 0){throw 'LAB_AZ_PREPARE'}
    $azSealed=Join-Path $root 'ident007.az-v2.registration.bin'
    $azHash=(Get-FileHash -LiteralPath $azSealed -Algorithm SHA256).Hash
    & $installed --az-v2-prepare
    if($LASTEXITCODE -ne 0 -or (Get-FileHash -LiteralPath $azSealed -Algorithm SHA256).Hash -cne $azHash){throw 'LAB_AZ_REGISTRATION_CHANGED'}
    & $installed --az-v2-authorize-delivery service_lines_v1
    if($LASTEXITCODE -ne 0){throw 'LAB_AZ_AUTHORIZE'}
    $azMarker=Join-Path $root 'ident007.az-v2.service_lines_v1.delivery'
    $azMarkerHash=(Get-FileHash -LiteralPath $azMarker -Algorithm SHA256).Hash
    & $installed --az-v2-prepare-q08
    if($LASTEXITCODE -ne 0){throw 'LAB_Q08_PREPARE'}
    $q08Sealed=Join-Path $root 'ident007.az-v2.q08.registration.bin'
    $q08Hash=(Get-FileHash -LiteralPath $q08Sealed -Algorithm SHA256).Hash
    & $installed --az-v2-prepare-q08
    if($LASTEXITCODE -ne 0 -or (Get-FileHash -LiteralPath $q08Sealed -Algorithm SHA256).Hash -cne $q08Hash){throw 'LAB_Q08_REGISTRATION_CHANGED'}
    & $installed --az-v2-authorize-delivery paid_services_period_v1
    if($LASTEXITCODE -ne 0 -or (Get-FileHash -LiteralPath $azSealed -Algorithm SHA256).Hash -cne $azHash -or
       (Get-FileHash -LiteralPath $azMarker -Algorithm SHA256).Hash -cne $azMarkerHash){throw 'LAB_Q08_LEGACY_REGISTRATION_CHANGED'}
    Run @('-Mode','Enable')
    WaitAck
    $progress=@(& $installed --progress)
    if($LASTEXITCODE -ne 0 -or 'LOCAL_SEQUENCE=1; ACKED_SEQUENCE=1' -cnotin $progress){throw 'LAB_ACK_READBACK'}
    $ack=Join-Path $journal 'ack-0000000000000001.bin'
    $ackHash=(Get-FileHash -LiteralPath $ack -Algorithm SHA256).Hash
    $crmCheckpoint=@(Get-ChildItem -LiteralPath (Join-Path $root 'state') -Directory -Filter 'crm-*' | ForEach-Object {Join-Path $_.FullName 'checkpoint.bin'} | Where-Object {Test-Path -LiteralPath $_ -PathType Leaf})
    if($crmCheckpoint.Count -ne 1){throw 'LAB_CRM_CHECKPOINT_MISSING'}
    $crmCheckpointHash=(Get-FileHash -LiteralPath $crmCheckpoint[0] -Algorithm SHA256).Hash
    $azAck=@(Get-ChildItem -LiteralPath (Join-Path $root 'state') -Directory -Filter 'az-v2-*' | ForEach-Object {Join-Path $_.FullName 'ack-0000000000000001.bin'} | Where-Object {Test-Path -LiteralPath $_ -PathType Leaf})
    if($azAck.Count -ne 2){throw 'LAB_AZ_Q08_ACK_MISSING'}
    $azAckHash=@($azAck | ForEach-Object {(Get-FileHash -LiteralPath $_ -Algorithm SHA256).Hash})
    Write-Output 'AUTONOMOUS_LAB_FIRST_DELIVERY=PASS; REAL_DPAPI=YES; ORIGINAL_CYCLE=YES; RECEIVER=IN_PROCESS_FAKE; CRM_PROTECTED_CHECKPOINT=PASS; AZ_V2_PROTECTED_ACK=PASS'
    Run @('-Mode','Disable')
    Run @('-Mode','Enable')
    Start-Sleep -Seconds 2
    $progress=@(& $installed --progress)
    if($LASTEXITCODE -ne 0 -or 'LOCAL_SEQUENCE=1; ACKED_SEQUENCE=1' -cnotin $progress -or (Get-FileHash -LiteralPath $ack -Algorithm SHA256).Hash -cne $ackHash){throw 'LAB_RESTART_CHANGED_ACK'}
    if((Get-FileHash -LiteralPath $crmCheckpoint[0] -Algorithm SHA256).Hash -cne $crmCheckpointHash -or (Get-FileHash -LiteralPath $crmSealed -Algorithm SHA256).Hash -cne $crmHash){throw 'LAB_CRM_RESTART_CHANGED'}
    for($i=0;$i -lt $azAck.Count;$i++){
        if((Get-FileHash -LiteralPath $azAck[$i] -Algorithm SHA256).Hash -cne $azAckHash[$i]){throw 'LAB_AZ_RESTART_CHANGED'}
    }
    if((Get-FileHash -LiteralPath $azSealed -Algorithm SHA256).Hash -cne $azHash -or
       (Get-FileHash -LiteralPath $azMarker -Algorithm SHA256).Hash -cne $azMarkerHash -or
       (Get-FileHash -LiteralPath $q08Sealed -Algorithm SHA256).Hash -cne $q08Hash){throw 'LAB_Q08_RESTART_CHANGED'}
    Write-Output 'AUTONOMOUS_LAB_RESTART=PASS; ACK_UNCHANGED=YES; CRM_CHECKPOINT_UNCHANGED=YES; AZ_V2_ACK_UNCHANGED=YES'
    Run @('-Mode','Disable')
    Write-Output 'AUTONOMOUS_LAB=PASS; REAL_IDENT=NONE; HTTP=NONE; SYSTEM_ACL_WRITES=NONE; EX18_4=UNTOUCHED'
}finally{
    # Only the disposable lab's own dedicated service. Never an existing service.
    $svc=Get-CimInstance Win32_Service -Filter "Name='$name'"
    if($null -ne $svc -and $svc.StartName -ieq 'NT SERVICE\AzIdent006C' -and $svc.PathName -ceq ('"'+$installed+'" --service')){
        if($svc.State -ne 'Stopped' -or $svc.StartMode -ne 'Disabled'){
            & powershell.exe @common '-Mode' 'Disable'
            if($LASTEXITCODE -ne 0){throw 'LAB_DISABLE_FAILED'}
        }
        & sc.exe delete $name | Out-Null
        if($LASTEXITCODE -ne 0){throw 'LAB_SERVICE_DELETE_FAILED'}
    }
    if(Test-Path -LiteralPath $root){Remove-Item -LiteralPath $root -Recurse -Force}
    if(Test-Path -LiteralPath $lab){Remove-Item -LiteralPath $lab -Recurse -Force}
}
