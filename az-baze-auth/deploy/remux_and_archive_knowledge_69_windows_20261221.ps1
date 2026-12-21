# AZ BAZE / EX-18-5: verified stream-copy; archive original by non-overwriting same-share rename; no source deletion.
$ErrorActionPreference='Stop'
$root='\\192.168.0.233\обучение'
$stage=Join-Path $root '._AZ-WEB-STAGING-20261221-REMUX69'
$inventorySha='412e7e8615bb38e30f04f5f72b574fc25db8d0c7c0c9f7029efebe1f5eb22a8b'
$archiveSha='b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd'
$downloads=[Environment]::ExpandEnvironmentVariables((Get-ItemPropertyValue -LiteralPath 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders' -Name '{374DE290-123F-4565-9164-39C4925E467B}'))
if(-not (Test-Path -LiteralPath $downloads -PathType Container)){throw 'DOWNLOADS_NOT_FOUND'}
$report=Join-Path $downloads ('AZ-VIDEO-REMUX69-'+(Get-Date -Format yyyyMMdd-HHmmss)+'-'+[Guid]::NewGuid().ToString('N').Substring(0,6)+'.txt')
$writer=[IO.StreamWriter]::new($report,$false,[Text.UTF8Encoding]::new($true))
$writer.AutoFlush=$true
$temp=$null; $lock=$null
function Log([string]$line){$writer.WriteLine($line);Write-Host $line}
function Run-Tool([string]$exe,[string[]]$argv,[int]$timeout,[string]$phase,[string]$watch=''){
    # Windows path/argument quoting. No shell is used.
    foreach($arg in $argv){if($arg.Contains('"') -or $arg.EndsWith('\')){throw 'UNSAFE_NATIVE_ARGUMENT'}}
    $psi=[Diagnostics.ProcessStartInfo]::new()
    $psi.FileName=$exe
    $psi.Arguments=($argv|ForEach-Object{'"'+$_+'"'}) -join ' '
    $psi.UseShellExecute=$false; $psi.CreateNoWindow=$true
    $psi.RedirectStandardOutput=$true; $psi.RedirectStandardError=$true
    $p=[Diagnostics.Process]::new(); $p.StartInfo=$psi
    $started=$false; $sw=[Diagnostics.Stopwatch]::StartNew()
    try {
        $started=$p.Start()
        if(-not $started){throw 'PROCESS_START_FAILED'}
        $out=$p.StandardOutput.ReadToEndAsync();$err=$p.StandardError.ReadToEndAsync()
        while(-not $p.WaitForExit(15000)){
            if($sw.Elapsed.TotalSeconds -ge $timeout){throw ($phase+'_TIMEOUT')}
            $msg=("{0}: {1:N0} sec" -f $phase,$sw.Elapsed.TotalSeconds)
            if($watch -and [IO.File]::Exists($watch)){try{$msg+=(" / output {0:N1} GiB" -f (([IO.FileInfo]::new($watch)).Length/1GB))}catch{}}
            Write-Host $msg
        }
        $stdout=$out.GetAwaiter().GetResult();$stderr=$err.GetAwaiter().GetResult()
        if($p.ExitCode -ne 0){
            $writer.WriteLine(('NATIVE_EXIT={0}; PHASE={1}; STDERR={2}' -f $p.ExitCode,$phase,($stderr -replace '[\r\n]+',' ')))
            throw ($phase+'_EXIT_'+$p.ExitCode)
        }
        return $stdout
    } finally {
        if($started -and -not $p.HasExited){try{$p.Kill();$p.WaitForExit()}catch{}}
        $p.Dispose()
    }
}
function Find-Child([string]$path){
    $parent=[IO.Path]::GetDirectoryName($path);$name=[IO.Path]::GetFileName($path)
    $found=@(Get-ChildItem -LiteralPath $parent -Force -ErrorAction Stop|Where-Object{$_.Name -ieq $name})
    if($found.Count -gt 1){throw 'AMBIGUOUS_PATH'}
    if($found.Count -eq 1){return $found[0]}
    return $null
}
function Assert-Directory([string]$path){
    if($path -ieq $root){return}
    if(-not $path.StartsWith($root+'\',[StringComparison]::OrdinalIgnoreCase)){throw 'DIRECTORY_OUTSIDE_SHARE'}
    $rel=$path.Substring($root.Length+1)
    $current=$root
    foreach($part in ($rel -split '\\')){
        if(-not $part){continue}
        $current=Join-Path $current $part
        $d=Get-Item -LiteralPath $current -Force
        if(-not $d.PSIsContainer -or ($d.Attributes -band [IO.FileAttributes]::ReparsePoint)){throw 'DIRECTORY_GUARD'}
    }
}
function Source-Guard($row,[string]$path=''){
    $rel=[string]$row.Path
    if([IO.Path]::IsPathRooted($rel) -or $rel -match '(^|\\)\.\.?(\\|$)' -or $rel -match '(^|\\)(Зуботехническое обучение|оригиналы|@Recycle|@Recently-Snapshot)(\\|$)' -or $rel -match '(^|\\)\._'){throw 'SOURCE_SCOPE_GUARD'}
    if(-not $path){$path=Join-Path $root $rel}
    if([IO.Path]::GetExtension($path) -notin @('.mov','.mkv')){throw 'SOURCE_EXTENSION_GUARD'}
    # Enumerate parent, not the full path, also supporting the one long file name in the inventory.
    $name=[IO.Path]::GetFileName($path); $parent=[IO.Path]::GetDirectoryName($path)
    Assert-Directory $parent
    $found=Find-Child $path
    if(-not $found -or $found.Name -cne $name -or $found.PSIsContainer -or ($found.Attributes -band [IO.FileAttributes]::ReparsePoint)){throw 'SOURCE_ABSENT_OR_LINK'}
    if([long]$found.Length -ne [long]$row.Bytes -or $found.LastWriteTime.ToString('yyyy-MM-dd HH:mm:ss') -cne [string]$row.Modified){throw 'SOURCE_CHANGED_SINCE_INVENTORY'}
    return $found
}
# MOVEFILE flags=0: no overwrite, no cross-device copy fallback. Extended UNC supports long paths.
function Move-NoReplace([string]$from,[string]$to){
    if(-not $from.StartsWith($root+'\',[StringComparison]::OrdinalIgnoreCase) -or -not $to.StartsWith($root+'\',[StringComparison]::OrdinalIgnoreCase)){throw 'MOVE_OUTSIDE_SHARE'}
    Assert-Directory ([IO.Path]::GetDirectoryName($from))
    Assert-Directory ([IO.Path]::GetDirectoryName($to))
    if(Find-Child $to){throw 'MOVE_DESTINATION_EXISTS'}
    $a='\\?\UNC\'+$from.Substring(2);$b='\\?\UNC\'+$to.Substring(2)
    if(-not [AZBatch.SafeRename]::MoveFileExW($a,$b,0)){
        $err=[Runtime.InteropServices.Marshal]::GetLastWin32Error()
        throw ('RENAME_FAILED_WIN32_'+$err)
    }
}
function Receipt-Guard($r,$row,[string]$leaf,$fi){
    if(-not $fi -or $fi.PSIsContainer -or ($fi.Attributes -band [IO.FileAttributes]::ReparsePoint) -or $r.InventorySHA256 -cne $inventorySha -or $r.Source -cne $row.Path -or $r.Output -cne $leaf -or [long]$r.SourceBytes -ne [long]$row.Bytes -or $r.SourceModified -cne $row.Modified -or [long]$r.OutputBytes -ne $fi.Length -or [long]$r.OutputMtimeUtcTicks -ne $fi.LastWriteTimeUtc.Ticks -or $r.FastStart -ne 'YES' -or $r.Status -ne 'PASS' -or $r.PacketHashes -notmatch '^0,v,SHA256=[a-f0-9]{64};1,a,SHA256=[a-f0-9]{64}$'){throw 'OUTPUT_RECEIPT_MISMATCH'}
}
function Write-NewJson([string]$path,$record){
    $rf=[IO.File]::Open($path,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write,[IO.FileShare]::None)
    try{$bytes=[Text.Encoding]::UTF8.GetBytes(($record|ConvertTo-Json -Compress));$rf.Write($bytes,0,$bytes.Length);$rf.Flush($true)}finally{$rf.Dispose()}
}
function BE([byte[]]$b){[uint64]$n=0;foreach($v in $b){$n=[uint64]($n*256+$v)};return $n}
function FastStart([string]$path){
    $f=[IO.File]::Open($path,[IO.FileMode]::Open,[IO.FileAccess]::Read,[IO.FileShare]::Read)
    try{
        $h=New-Object byte[] 8
        for($i=0;$i -lt 256 -and $f.Position+8 -le $f.Length;$i++){
            $start=$f.Position;if($f.Read($h,0,8) -ne 8){return $false}
            $size=BE ([byte[]]$h[0..3]);$kind=[Text.Encoding]::ASCII.GetString($h,4,4);$head=8
            if($size -eq 1){if($f.Read($h,0,8) -ne 8){return $false};$size=BE $h;$head=16}
            if($size -eq 0){$size=[uint64]($f.Length-$start)}
            if($size -lt $head -or $size -gt ($f.Length-$start)){return $false}
            if($kind -eq 'moov'){return $true};if($kind -eq 'mdat'){return $false}
            $f.Position=$start+[long]$size
        }
        return $false
    }finally{$f.Dispose()}
}
function Stream-Digest([string]$raw){
    $lines=@($raw -split '\r?\n'|Where-Object{$_.Trim()})
    if($lines.Count -ne 2 -or $lines[0] -notmatch '^0,v,SHA256=[a-f0-9]{64}$' -or $lines[1] -notmatch '^1,a,SHA256=[a-f0-9]{64}$'){throw 'STREAM_HASH_FORMAT'}
    return ($lines -join ';')
}
function Get-VerifiedOutput($row,[string]$partial,[string]$inputHash,[string]$ffprobe,[string]$ffmpeg){
    $meta=Run-Tool $ffprobe @('-v','error','-protocol_whitelist','file','-show_entries','format=format_name,duration:stream=codec_type,codec_name,pix_fmt,width,height:stream_disposition=attached_pic','-of','json','-i',$partial) 120 'VERIFY_METADATA' | ConvertFrom-Json
    $v=@($meta.streams|Where-Object{$_.codec_type -eq 'video' -and $_.disposition.attached_pic -ne 1})
    $a=@($meta.streams|Where-Object{$_.codec_type -eq 'audio'})
    if($v.Count -ne 1 -or $a.Count -ne 1 -or $meta.format.format_name -notmatch '(^|,)mp4(,|$)' -or $v[0].codec_name -ne 'h264' -or $a[0].codec_name -ne 'aac' -or $v[0].pix_fmt -ne $row.Pixel -or [int]$v[0].width -ne [int]$row.Width -or [int]$v[0].height -ne [int]$row.Height){throw 'OUTPUT_STREAM_METADATA_MISMATCH'}
    $culture=[Globalization.CultureInfo]::InvariantCulture
    $duration=[double]::Parse([string]$meta.format.duration,$culture)
    $sourceDuration=[double]::Parse([string]$row.Duration,$culture)
    if([double]::IsNaN($duration) -or [double]::IsInfinity($duration) -or [Math]::Abs($duration-$sourceDuration) -gt 0.5){throw 'OUTPUT_DURATION_MISMATCH'}
    if(-not (FastStart $partial)){throw 'OUTPUT_FASTSTART_MISSING'}
    Write-Host 'Verifying packet hashes...'
    $raw=Run-Tool $ffmpeg @('-v','error','-nostdin','-protocol_whitelist','file','-i',$partial,'-map','0:v:0','-map','0:a:0','-c','copy','-f','streamhash','-hash','sha256','pipe:1') 7200 'VERIFY_PACKET_HASH'
    $outputHash=Stream-Digest $raw
    if($inputHash -cne $outputHash){throw 'STREAM_PACKET_HASH_MISMATCH'}
    return [pscustomobject]@{Duration=$duration;PacketHashes=$outputHash;FastStart='YES'}
}
try {
    Log ('START='+(Get-Date -Format o)); Log ('PC='+$env:COMPUTERNAME)
    Log 'MODE=STREAM_COPY_ONLY; VERIFIED_MP4_THEN_ARCHIVE_ORIGINAL; NO_DELETE_NO_OVERWRITE; CATALOG_PENDING'
    if($env:COMPUTERNAME -ine 'EX-18-5'){throw 'WRONG_PC'}
    if(-not (Test-Path -LiteralPath $root -PathType Container)){throw 'QNAP_NOT_ACCESSIBLE'}
    $inventory=Join-Path $downloads 'AZ-VIDEO-COMPAT-20261221-200040-4b36da.txt'
    if(-not (Test-Path -LiteralPath $inventory -PathType Leaf)){throw 'INVENTORY_FILE_MISSING'}
    if((Get-FileHash -LiteralPath $inventory -Algorithm SHA256).Hash -ine $inventorySha){throw 'INVENTORY_SHA256_MISMATCH'}
    $allRows=@(Get-Content -LiteralPath $inventory -Encoding UTF8|Where-Object{$_.StartsWith('{')}|ForEach-Object{$_|ConvertFrom-Json})
    $rows=@($allRows|Where-Object{$_.Category -eq 'REMUX'})
    $known=@{};foreach($r in $allRows){$known[[string]$r.Path]=$true}
    $destinations=@{};$reserved=@{};$collisionCount=0
    foreach($r in $rows){
        $dest=[IO.Path]::ChangeExtension([string]$r.Path,'.mp4')
        if($known.ContainsKey($dest)){$dest=$dest.Substring(0,$dest.Length-4)+'_web.mp4';$collisionCount++}
        if($known.ContainsKey($dest) -or $reserved.ContainsKey($dest)){throw 'INVENTORY_DESTINATION_COLLISION'}
        $destinations[[string]$r.Path]=$dest;$reserved[$dest]=$true
    }
    if($collisionCount -ne 1){throw 'DESTINATION_PLAN_GUARD'}
    Log 'KNOWN_MP4_COLLISION=1; USE_WEB_SUFFIX_FOR_ONE'
    if($rows.Count -ne 69 -or ($rows|Measure-Object -Property Bytes -Sum).Sum -ne 138808643599 -or @($rows|Where-Object{$_.Video -ne 'h264' -or $_.Audio -ne 'aac' -or $_.VideoTracks -ne 1 -or $_.AudioTracks -ne 1 -or $_.Pixel -notin @('yuv420p','yuvj420p')}).Count -ne 0){throw 'INVENTORY_QUEUE_GUARD'}
    if(@($rows.Path|Sort-Object -Unique).Count -ne 69){throw 'DUPLICATE_SOURCE'}
    Log 'INVENTORY_SHA256=PASS; QUEUE=69; INPUT_BYTES=138808643599'
    if(-not ('AZBatch.QnapSpace' -as [type])){
        Add-Type -Namespace AZBatch -Name QnapSpace -MemberDefinition '[System.Runtime.InteropServices.DllImport("kernel32.dll",CharSet=System.Runtime.InteropServices.CharSet.Unicode,SetLastError=true,ExactSpelling=true)] public static extern bool GetDiskFreeSpaceExW(string path,out ulong available,out ulong total,out ulong free);'
    }
    if(-not ('AZBatch.SafeRename' -as [type])){
        Add-Type -Namespace AZBatch -Name SafeRename -MemberDefinition '[System.Runtime.InteropServices.DllImport("kernel32.dll",CharSet=System.Runtime.InteropServices.CharSet.Unicode,SetLastError=true,ExactSpelling=true)] public static extern bool MoveFileExW(string existing,string target,uint flags);'
    }
    [uint64]$available=0;[uint64]$total=0;[uint64]$free=0
    if(-not [AZBatch.QnapSpace]::GetDiskFreeSpaceExW(($root+'\'),[ref]$available,[ref]$total,[ref]$free)){throw 'QNAP_FREE_SPACE_UNAVAILABLE'}
    if($available -lt (180GB)){throw 'QNAP_SPACE_GUARD_180_GIB'}
    Log ("QNAP_AVAILABLE_GIB={0:N1}" -f ($available/1GB))
    $toolDir=Join-Path $env:LOCALAPPDATA 'AZ-BAZE\ffprobe-9.1'
    $ffprobe=Join-Path $toolDir 'ffprobe.exe';$ffmpeg=Join-Path $toolDir 'ffmpeg.exe'
    $probeReceipt=Join-Path $toolDir 'ffprobe.sha256';$ffmpegReceipt=Join-Path $toolDir 'ffmpeg.sha256'
    if(-not (Test-Path -LiteralPath $ffprobe -PathType Leaf) -or -not (Test-Path -LiteralPath $probeReceipt -PathType Leaf) -or (Get-FileHash -LiteralPath $ffprobe -Algorithm SHA256).Hash -ine (Get-Content -LiteralPath $probeReceipt -Raw).Trim()){throw 'FFPROBE_RECEIPT_GUARD'}
    if(Test-Path -LiteralPath $ffmpeg -PathType Leaf){
        if(-not (Test-Path -LiteralPath $ffmpegReceipt -PathType Leaf) -or (Get-FileHash -LiteralPath $ffmpeg -Algorithm SHA256).Hash -ine (Get-Content -LiteralPath $ffmpegReceipt -Raw).Trim()){throw 'FFMPEG_RECEIPT_GUARD'}
        Log 'FFMPEG=REUSED_HASH_VERIFIED'
    }else{
        $temp=Join-Path ([IO.Path]::GetTempPath()) ('az-remux-'+[Guid]::NewGuid().ToString('N'))
        $null=New-Item -ItemType Directory -Path $temp
        $zip=Join-Path $temp 'ffmpeg-9.1-essentials.zip'
        Log 'PORTABLE_FFMPEG_DOWNLOAD=START'
        [Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12
        $oldProgress=$ProgressPreference
        try{
            $ProgressPreference='SilentlyContinue'
            try{Invoke-WebRequest -UseBasicParsing -Uri 'https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip' -OutFile $zip -TimeoutSec 600}catch{Log 'DOWNLOAD_MIRROR=GITHUB';Invoke-WebRequest -UseBasicParsing -Uri 'https://github.com/GyanD/codexffmpeg/releases/download/9.1/ffmpeg-9.1-essentials_build.zip' -OutFile $zip -TimeoutSec 600}
        }finally{$ProgressPreference=$oldProgress}
        if((Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash -ine $archiveSha){throw 'ARCHIVE_SHA256_MISMATCH'}
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        $arc=[IO.Compression.ZipFile]::OpenRead($zip)
        try{
            $entry=@($arc.Entries|Where-Object{$_.FullName -match '^[^/]+/bin/ffmpeg\.exe$'})
            if($entry.Count -ne 1){throw 'FFMPEG_ZIP_LAYOUT'}
            [IO.Compression.ZipFileExtensions]::ExtractToFile($entry[0],$ffmpeg,$false)
        }finally{$arc.Dispose()}
        (Get-FileHash -LiteralPath $ffmpeg -Algorithm SHA256).Hash|Set-Content -LiteralPath $ffmpegReceipt -Encoding ascii
        Log 'FFMPEG_ARCHIVE_SHA256=PASS; PORTABLE_FFMPEG=EXTRACTED'
    }
    $newStage=-not (Test-Path -LiteralPath $stage)
    if($newStage){$null=New-Item -ItemType Directory -Path $stage -ErrorAction Stop}
    $stageInfo=Get-Item -LiteralPath $stage -Force
    if(-not $stageInfo.PSIsContainer -or ($stageInfo.Attributes -band [IO.FileAttributes]::ReparsePoint)){throw 'STAGING_PATH_GUARD'}
    $lock=[IO.File]::Open((Join-Path $stage 'RUN.lock'),[IO.FileMode]::OpenOrCreate,[IO.FileAccess]::ReadWrite,[IO.FileShare]::None)
    $marker=Join-Path $stage 'BATCH.json'
    if($newStage){
        [IO.File]::WriteAllText($marker,([pscustomobject]@{InventorySHA256=$inventorySha;Count=69;Mode='REMUX_COPY_R1'}|ConvertTo-Json -Compress),[Text.UTF8Encoding]::new($false))
    }else{
        if(-not (Test-Path -LiteralPath $marker -PathType Leaf)){throw 'EXISTING_STAGING_UNVERIFIED'}
        $m=[IO.File]::ReadAllText($marker)|ConvertFrom-Json
        if($m.InventorySHA256 -cne $inventorySha -or $m.Count -ne 69 -or $m.Mode -cne 'REMUX_COPY_R1'){throw 'STAGING_BATCH_MISMATCH'}
    }
    Log ('STAGING='+$stage)
    $ok=0;$failed=0;$reused=0;$i=0
    foreach($row in $rows){
        $i++;$id=$i.ToString('000')
        $src=Join-Path $root ([string]$row.Path)
        $parent=[IO.Path]::GetDirectoryName($src)
        $archiveDir=Join-Path $parent 'оригиналы'
        $archived=Join-Path $archiveDir ([IO.Path]::GetFileName($src))
        $destRel=$destinations[[string]$row.Path]
        $dest=Join-Path $root $destRel
        $leaf=$id+'-'+[IO.Path]::GetFileNameWithoutExtension($src)+'.mp4'
        $final=Join-Path $stage $leaf
        $receipt=$final+'.receipt.json'
        $plan=$final+'.placement.json'
        $partial=Join-Path $stage ($id+'-'+[Guid]::NewGuid().ToString('N')+'.part')
        Log ("FILE={0}/69; SOURCE={1}" -f $i,$row.Path)
        try{
            Assert-Directory $parent
            $sourceNow=Find-Child $src
            $destNow=Find-Child $dest
            $archiveNow=$null
            $archiveFolder=Find-Child $archiveDir
            if($archiveFolder){
                Assert-Directory $archiveDir
                $archiveNow=Find-Child $archived
            }
            $stageNow=Find-Child $final
            $hasPlan=Test-Path -LiteralPath $plan -PathType Leaf
            $r=$null
            if($hasPlan){
                $j=[IO.File]::ReadAllText($plan)|ConvertFrom-Json
                if($j.InventorySHA256 -cne $inventorySha -or $j.Source -cne $row.Path -or $j.Destination -cne $destRel -or $j.Archive -cne $archived.Substring($root.Length+1) -or $j.ReceiptHash -cne (Get-FileHash -LiteralPath $receipt -Algorithm SHA256).Hash){throw 'PLACEMENT_JOURNAL_MISMATCH'}
                $r=[IO.File]::ReadAllText($receipt)|ConvertFrom-Json
            }else{
                if(-not $sourceNow){throw 'SOURCE_MISSING_WITHOUT_JOURNAL'}
                if($destNow -or $archiveNow){throw 'DESTINATION_OR_ARCHIVE_ALREADY_EXISTS'}
            }
            if($destNow -and $stageNow){throw 'BOTH_STAGE_AND_DEST_EXIST'}
            if($sourceNow -and $archiveNow){throw 'BOTH_SOURCE_AND_ARCHIVE_EXIST'}
            if(-not $sourceNow){
                if(-not $hasPlan -or -not $destNow -or -not $archiveNow){throw 'SOURCE_MISSING_INCOMPLETE_PLACEMENT'}
                $null=Source-Guard $row $archived
                Receipt-Guard $r $row $leaf $destNow
                $reused++
            }else{
                $null=Source-Guard $row
                if($destNow){
                    if(-not $hasPlan){throw 'DESTINATION_WITHOUT_JOURNAL'}
                    Receipt-Guard $r $row $leaf $destNow
                    # Re-read payload on interrupted completion before moving the original.
                    $null=Get-VerifiedOutput $row $dest $r.PacketHashes $ffprobe $ffmpeg
                    $reused++
                }else{
                    if($stageNow){
                        if(-not (Test-Path -LiteralPath $receipt -PathType Leaf)){throw 'EXISTING_OUTPUT_WITHOUT_RECEIPT'}
                        $r=[IO.File]::ReadAllText($receipt)|ConvertFrom-Json
                        Receipt-Guard $r $row $leaf $stageNow
                        $null=Get-VerifiedOutput $row $final $r.PacketHashes $ffprobe $ffmpeg
                        $reused++
                    }else{
                        if($hasPlan -or (Test-Path -LiteralPath $receipt)){throw 'RECEIPT_OR_PLAN_WITHOUT_OUTPUT'}
                        Write-Host 'Remuxing without transcoding...'
                        $raw=Run-Tool $ffmpeg @('-v','error','-nostdin','-n','-protocol_whitelist','file','-i',$src,'-map','0','-c','copy','-map_metadata','0','-map_chapters','0','-movflags','+faststart','-f','mp4',$partial,'-map','0:v:0','-map','0:a:0','-c','copy','-f','streamhash','-hash','sha256','pipe:1') 7200 'REMUX' $partial
                        $inputHash=Stream-Digest $raw
                        $verified=Get-VerifiedOutput $row $partial $inputHash $ffprobe $ffmpeg
                        $null=Source-Guard $row
                        Move-NoReplace $partial $final
                        $fi=Find-Child $final
                        $r=[pscustomobject]@{InventorySHA256=$inventorySha;Source=$row.Path;SourceBytes=[long]$row.Bytes;SourceModified=$row.Modified;Output=$leaf;OutputBytes=$fi.Length;OutputMtimeUtcTicks=$fi.LastWriteTimeUtc.Ticks;Duration=$verified.Duration;FastStart='YES';PacketHashes=$verified.PacketHashes;Status='PASS'}
                        Write-NewJson $receipt $r
                    }
                    $null=Source-Guard $row
                    if(-not $archiveFolder){$null=New-Item -ItemType Directory -Path $archiveDir -ErrorAction Stop}
                    Assert-Directory $archiveDir
                    if((Find-Child $archived) -or (Find-Child $dest)){throw 'PLACEMENT_COLLISION'}
                    if(-not $hasPlan){
                        Write-NewJson $plan ([pscustomobject]@{InventorySHA256=$inventorySha;Source=$row.Path;Destination=$destRel;Archive=$archived.Substring($root.Length+1);ReceiptHash=(Get-FileHash -LiteralPath $receipt -Algorithm SHA256).Hash})
                    }
                    Move-NoReplace $final $dest
                    Receipt-Guard $r $row $leaf (Find-Child $dest)
                }
                # Never remove the active source until a verified MP4 occupies its intended location.
                $null=Source-Guard $row
                if(-not (Find-Child $archiveDir)){$null=New-Item -ItemType Directory -Path $archiveDir -ErrorAction Stop}
                Assert-Directory $archiveDir
                Receipt-Guard $r $row $leaf (Find-Child $dest)
                if(Find-Child $archived){throw 'ARCHIVE_COLLISION'}
                Move-NoReplace $src $archived
                $null=Source-Guard $row $archived
                if(Find-Child $src){throw 'SOURCE_STILL_PRESENT_AFTER_RENAME'}
            }
            $outInfo=Find-Child $dest
            $record=[pscustomobject]@{InventorySHA256=$inventorySha;Source=$row.Path;Archive=$archived.Substring($root.Length+1);Destination=$destRel;SourceBytes=[long]$row.Bytes;SourceModified=$row.Modified;OutputBytes=[long]$outInfo.Length;OutputMtimeUtcTicks=$outInfo.LastWriteTimeUtc.Ticks;Duration=$r.Duration;FastStart='YES';PacketHashes=$r.PacketHashes;Status='PLACED'}
            $writer.WriteLine(($record|ConvertTo-Json -Compress));$ok++;Log ('PLACED='+$destRel)
        }catch{
            $failed++;Log ('FAILED='+$id+'; REASON='+$_.Exception.Message);if(Test-Path -LiteralPath $partial){Log ('PARTIAL_RETAINED='+[IO.Path]::GetFileName($partial))}
            Log 'NO_DELETE; EXISTING_FILES_RETAINED'
        }
    }
    Log ("SUMMARY=PLACED:{0}; FAILED:{1}; REUSED:{2}; EXPECTED:69" -f $ok,$failed,$reused)
    if($ok -eq 69 -and $failed -eq 0){Log 'REMUX69=PASS'}else{Log 'REMUX69=PARTIAL'}
    Log 'NO_SOURCE_DELETE; NO_OVERWRITE; CATALOG_PENDING; VIDEO_AUDIO_NO_TRANSCODING'
}catch{Log ('STOP='+$_.Exception.Message)}
finally{
    if($lock){$lock.Dispose()}
    if($temp -and (Test-Path -LiteralPath $temp)){Remove-Item -LiteralPath $temp -Recurse -Force -ErrorAction SilentlyContinue}
    $writer.Dispose()
    if((Get-Item -LiteralPath $report).Length -gt 0){Start-Process explorer.exe -ArgumentList ('/select,"'+$report+'"')}
}
