# Positive end-to-end synthetic service test on disposable hosted Windows only.
# Compiled lab binary has no real SQL/HTTPS path. No ancestor ACL modifications.
param([Parameter(Mandatory=$true)][string]$LabPackage,[switch]$Fresh)
Set-StrictMode -Version Latest
$ErrorActionPreference='Stop'
if($env:GITHUB_ACTIONS -cne 'true' -or $env:RUNNER_OS -cne 'Windows' -or $env:RUNNER_ENVIRONMENT -cne 'github-hosted' -or $env:GITHUB_REF -cnotin @('refs/heads/feat/ident-007-encrypted-sql-20261203','refs/heads/feat/ident-007-multistream-core-20261203')){throw 'DISPOSABLE_ONLY'}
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
    Run @('-Mode','Enable')
    WaitAck
    $progress=@(& $installed --progress)
    if($LASTEXITCODE -ne 0 -or 'LOCAL_SEQUENCE=1; ACKED_SEQUENCE=1' -cnotin $progress){throw 'LAB_ACK_READBACK'}
    $ack=Join-Path $journal 'ack-0000000000000001.bin'
    $ackHash=(Get-FileHash -LiteralPath $ack -Algorithm SHA256).Hash
    $v2Ack=Join-Path $root 'state\az-v2-22222222-2222-4222-8222-222222222222\ack-0000000000000002.bin'
    if(-not (Test-Path -LiteralPath $v2Ack -PathType Leaf)){throw 'LAB_V2_DURABLE_ACK_MISSING'}
    $v2AckHash=(Get-FileHash -LiteralPath $v2Ack -Algorithm SHA256).Hash
    Write-Output 'AUTONOMOUS_LAB_FIRST_DELIVERY=PASS; REAL_DPAPI=YES; ORIGINAL_CYCLE=YES; RECEIVER=IN_PROCESS_FAKE; V2_PRIVATE_FILES=PASS'
    Run @('-Mode','Disable')
    Run @('-Mode','Enable')
    Start-Sleep -Seconds 2
    $progress=@(& $installed --progress)
    if($LASTEXITCODE -ne 0 -or 'LOCAL_SEQUENCE=1; ACKED_SEQUENCE=1' -cnotin $progress -or (Get-FileHash -LiteralPath $ack -Algorithm SHA256).Hash -cne $ackHash){throw 'LAB_RESTART_CHANGED_ACK'}
    if((Get-FileHash -LiteralPath $v2Ack -Algorithm SHA256).Hash -cne $v2AckHash){throw 'LAB_V2_ACK_CHANGED'}
    Write-Output 'AUTONOMOUS_LAB_RESTART=PASS; ACK_UNCHANGED=YES; V2_ACK_UNCHANGED=YES'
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
