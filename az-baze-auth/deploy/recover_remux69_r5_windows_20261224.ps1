# AZ BAZE / EX-18-5: R5. Only R4's 26 rejected files. Tested MKV -copyinkf; MOV timestamp-preserving stream copy. No source deletion, no overwrite.
$ErrorActionPreference='Stop'
$root='\\192.168.0.233\обучение'
$stage=Join-Path $root '._AZ-WEB-STAGING-20261221-REMUX69'
$inventorySha='412e7e8615bb38e30f04f5f72b574fc25db8d0c7c0c9f7029efebe1f5eb22a8b'
$priorSha='64f634291f8933f8660254718455b9e2d9eea90b1ec321d55f05f92a0d1c3375'
$downloads=[Environment]::ExpandEnvironmentVariables((Get-ItemPropertyValue -LiteralPath 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders' -Name '{374DE290-123F-4565-9164-39C4925E467B}'))
if(-not (Test-Path -LiteralPath $downloads -PathType Container)){throw 'DOWNLOADS_NOT_FOUND'}
$report=Join-Path $downloads ('AZ-VIDEO-REMUX69-R5-'+(Get-Date -Format yyyyMMdd-HHmmss)+'-'+[Guid]::NewGuid().ToString('N').Substring(0,6)+'.txt')
$writer=[IO.StreamWriter]::new($report,$false,[Text.UTF8Encoding]::new($true))
$writer.AutoFlush=$true
$lock=$null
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
        if(-not [string]::IsNullOrWhiteSpace($stderr)){
            $writer.WriteLine(('NATIVE_STDERR; PHASE={0}; STDERR={1}' -f $phase,($stderr -replace '[\r\n]+',' ')))
            throw ($phase+'_STDERR')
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
    if(-not $fi -or $fi.PSIsContainer -or ($fi.Attributes -band [IO.FileAttributes]::ReparsePoint) -or $r.InventorySHA256 -cne $inventorySha -or $r.Source -cne $row.Path -or $r.Output -cne $leaf -or [long]$r.SourceBytes -ne [long]$row.Bytes -or $r.SourceModified -cne $row.Modified -or [long]$r.OutputBytes -ne $fi.Length -or [long]$r.OutputMtimeUtcTicks -ne $fi.LastWriteTimeUtc.Ticks -or $r.FastStart -ne 'YES' -or $r.Status -ne 'PASS' -or $r.PacketHashes -notmatch '^v2;0,[1-9][0-9]*,[a-f0-9]{64},[1-9][0-9]*,[a-f0-9]{64}(?:,S=[1-9][0-9]*,[0-9]+,[a-f0-9]{64})*;1,[1-9][0-9]*,[a-f0-9]{64},[1-9][0-9]*,[a-f0-9]{64}(?:,S=[1-9][0-9]*,[0-9]+,[a-f0-9]{64})*$'){throw 'OUTPUT_RECEIPT_MISMATCH'}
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
# Lavf63 streamhash format v2: compare both compressed payload byte counts/hashes AND decoder extradata.
function Stream-Digest([string]$raw){
    $lines=@($raw -split '\r?\n'|ForEach-Object{$_.Trim()}|Where-Object{$_})
    foreach($header in @('#format: stream checksums','#version: 2','#hash: SHA256','#stream#, size, hash','#media_type 0: video','#codec_id 0: h264','#media_type 1: audio','#codec_id 1: aac')){
        if(@($lines|Where-Object{$_ -ceq $header}).Count -ne 1){throw 'STREAM_HASH_V2_HEADER'}
    }
    $packets=@($lines|Where-Object{-not $_.StartsWith('#')})
    $extra=@($lines|Where-Object{$_.StartsWith('#extradata')})
    if($packets.Count -ne 2 -or $extra.Count -ne 2){throw 'STREAM_HASH_V2_COUNT'}
    $canonical=@('v2')
    foreach($n in 0..1){
        $packet=@($packets|Where-Object{$_ -match ('^'+$n+',')})
        $ed=@($extra|Where-Object{$_ -match ('^#extradata\s+'+$n+',')})
        if($packet.Count -ne 1 -or $ed.Count -ne 1){throw 'STREAM_HASH_V2_INDEX'}
        $pm=[regex]::Match($packet[0],('^'+$n+',\s*([1-9][0-9]*),\s*([a-fA-F0-9]{64})((?:,\s*S=[1-9][0-9]*,\s*[0-9]+,\s*[a-fA-F0-9]{64})*)$'))
        $em=[regex]::Match($ed[0],('^#extradata\s+'+$n+',\s*([1-9][0-9]*),\s*([a-fA-F0-9]{64})$'))
        if(-not $pm.Success -or -not $em.Success){throw 'STREAM_HASH_V2_PAYLOAD'}
        $side=$pm.Groups[3].Value -replace '\s',''
        # Normalize hex letters only; preserve uppercase S= marker for compatibility.
        $side=$side.ToLowerInvariant().Replace('s=','S=')
        $canonical+=($n.ToString()+','+$pm.Groups[1].Value+','+$pm.Groups[2].Value.ToLowerInvariant()+','+$em.Groups[1].Value+','+$em.Groups[2].Value.ToLowerInvariant()+$side)
    }
    return ($canonical -join ';')
}
function Get-SourceHash([string]$src,[string]$ffmpeg){
    $raw=Run-Tool $ffmpeg @('-v','error','-xerror','-nostdin','-protocol_whitelist','file','-i',$src,'-map','0:v:0','-map','0:a:0','-c','copy','-copyinkf','-f','streamhash','-hash','sha256','pipe:1') 7200 'VERIFY_SOURCE_HASH'
    try{return (Stream-Digest $raw)}catch{$writer.WriteLine(('HASH_RAW='+($raw -replace '[\r\n]+',' | ')));throw}
}
function Read-Media([string]$path,[string]$ffprobe,[string]$phase){
    return (Run-Tool $ffprobe @('-v','error','-protocol_whitelist','file','-count_packets','-show_entries','format=format_name,duration,start_time:stream=index,codec_type,codec_name,codec_tag_string,pix_fmt,width,height,duration,start_time,nb_read_packets,time_base,sample_rate,channels:stream_tags=handler_name:stream_disposition=attached_pic:stream_side_data=rotation','-of','json','-i',$path) 7200 $phase | ConvertFrom-Json)
}
function Video-Rotation($v){
    $rot=@($v.side_data_list|Where-Object{$null -ne $_.rotation}|ForEach-Object{[double]$_.rotation})
    if($rot.Count -gt 1){throw 'ROTATION_AMBIGUOUS'}
    if($rot.Count -eq 0){return 0}
    return (($rot[0]%360+360)%360)
}
function Source-Media($row,[string]$src,[string]$ffprobe,[bool]$coreMedia){
    $meta=Read-Media $src $ffprobe 'SOURCE_METADATA'
    $v=@($meta.streams|Where-Object{$_.codec_type -eq 'video' -and $_.disposition.attached_pic -ne 1})
    $a=@($meta.streams|Where-Object{$_.codec_type -eq 'audio'})
    if($v.Count -ne 1 -or $a.Count -ne 1 -or $v[0].codec_name -ne 'h264' -or $a[0].codec_name -ne 'aac' -or $v[0].pix_fmt -ne $row.Pixel -or [int]$v[0].width -ne [int]$row.Width -or [int]$v[0].height -ne [int]$row.Height){throw 'SOURCE_STREAM_METADATA_CHANGED'}
    if(-not $coreMedia -and @($meta.streams).Count -ne 2){throw 'SOURCE_ADDITIONAL_STREAMS_GUARD'}
    if($coreMedia){
        $data=@($meta.streams|Where-Object{$_.codec_type -eq 'data' -and $_.codec_tag_string -ceq 'mebx' -and $_.tags.handler_name -ceq 'Core Media Metadata'})
        if(@($meta.streams).Count -ne 5 -or $data.Count -ne 3 -or $v[0].index -ne 0 -or $a[0].index -ne 1 -or (@($data.index|Sort-Object) -join ',') -cne '2,3,4'){throw 'CORE_MEDIA_METADATA_GUARD'}
        Log 'CORE_MEDIA_METADATA=3; DATA_TRACKS_RETAINED_IN_ORIGINAL_ONLY'
    }
    return [pscustomobject]@{Rotation=(Video-Rotation $v[0]);Format=$meta.format;Video=$v[0];Audio=$a[0]}
}
function Read-Seconds($value){
    if($null -eq $value){return $null}
    [double]$n=0
    if(-not [double]::TryParse([string]$value,[Globalization.NumberStyles]::Float,[Globalization.CultureInfo]::InvariantCulture,[ref]$n) -or [double]::IsNaN($n) -or [double]::IsInfinity($n)){return $null}
    return $n
}
function Get-VerifiedOutput($row,[string]$partial,[string]$inputHash,[string]$ffprobe,[string]$ffmpeg,$sourceMedia,[bool]$coreMedia){
    $meta=Read-Media $partial $ffprobe 'VERIFY_METADATA'
    $v=@($meta.streams|Where-Object{$_.codec_type -eq 'video' -and $_.disposition.attached_pic -ne 1})
    $a=@($meta.streams|Where-Object{$_.codec_type -eq 'audio'})
    if($v.Count -ne 1 -or $a.Count -ne 1 -or $meta.format.format_name -notmatch '(^|,)mp4(,|$)' -or $v[0].codec_name -ne 'h264' -or $a[0].codec_name -ne 'aac' -or $v[0].pix_fmt -ne $row.Pixel -or [int]$v[0].width -ne [int]$row.Width -or [int]$v[0].height -ne [int]$row.Height){throw 'OUTPUT_STREAM_METADATA_MISMATCH'}
    if((Video-Rotation $v[0]) -ne $sourceMedia.Rotation){throw 'OUTPUT_ROTATION_MISMATCH'}
    if(@($meta.streams).Count -ne 2){throw 'OUTPUT_STREAM_COUNT'}
    if([string]$sourceMedia.Video.nb_read_packets -notmatch '^[1-9][0-9]*$' -or [string]$sourceMedia.Audio.nb_read_packets -notmatch '^[1-9][0-9]*$' -or [long]$sourceMedia.Video.nb_read_packets -ne [long]$v[0].nb_read_packets -or [long]$sourceMedia.Audio.nb_read_packets -ne [long]$a[0].nb_read_packets){throw 'AV_PACKET_COUNT_MISMATCH'}
    if($sourceMedia.Audio.sample_rate -ne $a[0].sample_rate -or $sourceMedia.Audio.channels -ne $a[0].channels){throw 'AUDIO_CONFIGURATION_MISMATCH'}
    Log ('PACKET_COUNTS_MATCH; VIDEO='+$v[0].nb_read_packets+'; AUDIO='+$a[0].nb_read_packets)
    if($coreMedia -and @($meta.streams).Count -ne 2){throw 'OUTPUT_CORE_MEDIA_STREAM_COUNT'}
    $duration=Read-Seconds $meta.format.duration
    $sourceDuration=Read-Seconds $sourceMedia.Format.duration
    $inventoryDuration=Read-Seconds $row.Duration
    if($null -eq $sourceDuration -or $null -eq $inventoryDuration -or $sourceDuration -le 0 -or [Math]::Abs($sourceDuration-$inventoryDuration) -gt 0.5){throw 'SOURCE_DURATION_INVENTORY_MISMATCH'}
    if($null -eq $duration -or $duration -le 0){throw 'OUTPUT_DURATION_INVALID'}
    # Check relative A/V start and available individual durations even if the container duration agrees.
    $ssv=Read-Seconds $sourceMedia.Video.start_time;$ssa=Read-Seconds $sourceMedia.Audio.start_time;$osv=Read-Seconds $v[0].start_time;$osa=Read-Seconds $a[0].start_time
    if($null -eq $ssv -or $null -eq $ssa -or $null -eq $osv -or $null -eq $osa -or [Math]::Abs(($ssv-$ssa)-($osv-$osa)) -gt 0.1){throw 'AV_START_OFFSET_MISMATCH'}
    $sv5=Read-Seconds $sourceMedia.Video.duration;$sa5=Read-Seconds $sourceMedia.Audio.duration;$ov5=Read-Seconds $v[0].duration;$oa5=Read-Seconds $a[0].duration
    if(($null -ne $sv5 -and $sv5 -gt 0 -and ($null -eq $ov5 -or $ov5 -le 0 -or [Math]::Abs($sv5-$ov5) -gt 0.5)) -or ($null -ne $sa5 -and $sa5 -gt 0 -and ($null -eq $oa5 -or $oa5 -le 0 -or [Math]::Abs($sa5-$oa5) -gt 0.5))){
        $timing=[pscustomobject]@{SourceFormat=$sourceMedia.Format;OutputFormat=$meta.format;SourceVideo=$sourceMedia.Video;SourceAudio=$sourceMedia.Audio;OutputVideo=$v[0];OutputAudio=$a[0]}
        $writer.WriteLine(('DURATION_DETAIL='+($timing|ConvertTo-Json -Compress -Depth 7)))
        throw 'OUTPUT_DURATION_MISMATCH_AV_TIMELINE'
    }
    if([Math]::Abs($duration-$sourceDuration) -gt 0.5){
        # A container duration may include gaps or non-A/V tracks. Accept only if the
        # actual video/audio durations and their relative starts match, and the new
        # container duration agrees with its own A/V timeline. Hash comparison below
        # remains mandatory, including extradata and packet side data.
        $timing=[pscustomobject]@{SourceFormat=$sourceMedia.Format;OutputFormat=$meta.format;SourceVideo=$sourceMedia.Video;SourceAudio=$sourceMedia.Audio;OutputVideo=$v[0];OutputAudio=$a[0]}
        $writer.WriteLine(('DURATION_DETAIL='+($timing|ConvertTo-Json -Compress -Depth 7)))
        $sv=Read-Seconds $sourceMedia.Video.duration;$sa=Read-Seconds $sourceMedia.Audio.duration
        $ov=Read-Seconds $v[0].duration;$oa=Read-Seconds $a[0].duration
        $svs=Read-Seconds $sourceMedia.Video.start_time;$sas=Read-Seconds $sourceMedia.Audio.start_time
        $ovs=Read-Seconds $v[0].start_time;$oas=Read-Seconds $a[0].start_time
        $ofs=Read-Seconds $meta.format.start_time
        if($null -eq $sv -or $null -eq $sa -or $null -eq $ov -or $null -eq $oa -or $null -eq $svs -or $null -eq $sas -or $null -eq $ovs -or $null -eq $oas -or $null -eq $ofs -or $sv -le 0 -or $sa -le 0 -or $ov -le 0 -or $oa -le 0){throw 'OUTPUT_DURATION_MISMATCH_TIMING_UNAVAILABLE'}
        $outEnd=[Math]::Max(($ovs+$ov),($oas+$oa))-$ofs
        if([Math]::Abs($sv-$ov) -gt 0.5 -or [Math]::Abs($sa-$oa) -gt 0.5 -or [Math]::Abs(($svs-$sas)-($ovs-$oas)) -gt 0.1 -or [Math]::Abs($duration-$outEnd) -gt 0.5 -or [Math]::Abs([Math]::Min($ovs,$oas)-$ofs) -gt 0.5){throw 'OUTPUT_DURATION_MISMATCH_AV_TIMELINE'}
        Log 'DURATION=AV_TIMELINE_MATCH; CONTAINER_DURATION_DIFF_RECORDED'
    }
    if(-not (FastStart $partial)){throw 'OUTPUT_FASTSTART_MISSING'}
    Write-Host 'Verifying packet hashes...'
    $raw=Run-Tool $ffmpeg @('-v','error','-xerror','-nostdin','-protocol_whitelist','file','-i',$partial,'-map','0:v:0','-map','0:a:0','-c','copy','-copyinkf','-f','streamhash','-hash','sha256','pipe:1') 7200 'VERIFY_PACKET_HASH'
    try{$outputHash=Stream-Digest $raw}catch{$writer.WriteLine(('HASH_RAW='+($raw -replace '[\r\n]+',' | ')));throw}
    if($inputHash -cne $outputHash){$writer.WriteLine(('SOURCE_HASH='+$inputHash));$writer.WriteLine(('OUTPUT_HASH='+$outputHash));throw 'STREAM_PACKET_OR_SIDE_DATA_HASH_MISMATCH'}
    return [pscustomobject]@{Duration=$duration;PacketHashes=$outputHash;FastStart='YES'}
}
try {
    Log ('START='+(Get-Date -Format o)); Log ('PC='+$env:COMPUTERNAME)
    Log 'MODE=R5_REMAINING_26_ONLY; MKV_COPYINKF; MOV_COPYTS_COPYTB; VIDEO_AUDIO_COPY_ONLY; NO_DELETE_NO_OVERWRITE; CATALOG_PENDING'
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
    $prior=Join-Path $downloads 'AZ-VIDEO-REMUX69-20261221-204245-b9cd79.txt'
    if(-not (Test-Path -LiteralPath $prior -PathType Leaf) -or (Get-FileHash -LiteralPath $prior -Algorithm SHA256).Hash -ine $priorSha){throw 'PRIOR_REPORT_SHA256_GUARD'}
    $old=Get-Content -LiteralPath $prior -Raw -Encoding UTF8
    $fileMatches=[regex]::Matches($old,'(?m)^FILE=([0-9]+)/69; SOURCE=([^\r\n]+)\r?$')
    $failMatches=[regex]::Matches($old,'(?m)^FAILED=([0-9]{3}); REASON=([^\r\n]+)\r?$')
    $partMatches=[regex]::Matches($old,'(?m)^PARTIAL_RETAINED=([0-9]{3})-([a-f0-9]{32})\.part\r?$')
    if($fileMatches.Count -ne 69 -or $failMatches.Count -ne 69 -or $partMatches.Count -ne 69 -or $old -notmatch '(?m)^SUMMARY=PLACED:0; FAILED:69; REUSED:0; EXPECTED:69\r?$'){throw 'PRIOR_REPORT_LAYOUT'}
    $priorParts=@{}
    for($k=0;$k -lt 69;$k++){
        $n=$k+1;$id=$n.ToString('000')
        $reason='STREAM_HASH_FORMAT';if($n -ge 5 -and $n -le 12){$reason='REMUX_EXIT_-22'}
        if([int]$fileMatches[$k].Groups[1].Value -ne $n -or $fileMatches[$k].Groups[2].Value -cne $rows[$k].Path -or $failMatches[$k].Groups[1].Value -cne $id -or $failMatches[$k].Groups[2].Value -cne $reason -or $partMatches[$k].Groups[1].Value -cne $id){throw 'PRIOR_REPORT_ROW_MISMATCH'}
        $priorParts[$id]=$id+'-'+$partMatches[$k].Groups[2].Value+'.part'
    }
    Log 'PRIOR_REPORT=PASS; KEEP_ALL_PREVIOUS_PARTS'
    $r3Report=Join-Path $downloads 'AZ-VIDEO-REMUX69-R3-20261222-135429-1a8417.txt'
    if(-not (Test-Path -LiteralPath $r3Report -PathType Leaf) -or (Get-FileHash -LiteralPath $r3Report -Algorithm SHA256).Hash -ine 'b30508ff09dc2701f2f7c17c6b007d2edaa82796f6936d1e08898785e5d014f7'){throw 'R3_REPORT_SHA256_GUARD'}
    Log 'R3_REPORT=PASS'
    $r4Report=Join-Path $downloads 'AZ-VIDEO-REMUX69-R4-20261223-085609-761790.txt'
    if(-not (Test-Path -LiteralPath $r4Report -PathType Leaf) -or (Get-FileHash -LiteralPath $r4Report -Algorithm SHA256).Hash -ine 'c4aae78d972a0b8e1e622b1332f6b1a3a7a43ad1603f55de211b85a47f2e0d90'){throw 'R4_REPORT_SHA256_GUARD'}
    $r4=Get-Content -LiteralPath $r4Report -Raw -Encoding UTF8
    $pending=@(3,4)+@(13..33)+@(38,42,66)
    $placed=@($r4 -split '\r?\n'|Where-Object{$_.StartsWith('{')}|ForEach-Object{$_|ConvertFrom-Json})
    $r4Failures=@([regex]::Matches($r4,'(?m)^FAILED=([0-9]{3}); REASON=([^\r\n]+)\r?$')|ForEach-Object{[int]$_.Groups[1].Value})
    if($r4 -notmatch '(?m)^SUMMARY=PLACED:43; FAILED:26; REUSED:2; EXPECTED:69\r?$' -or $placed.Count -ne 43 -or @($placed.Source|Sort-Object -Unique).Count -ne 43 -or ($r4Failures -join ',') -cne ($pending -join ',')){throw 'R4_EXACT_REMAINDER_GUARD'}
    for($k=0;$k -lt 69;$k++){if(($k+1) -in $pending){if(@($placed|Where-Object{$_.Source -ceq $rows[$k].Path}).Count -ne 0){throw 'R4_PENDING_ALREADY_PLACED'}}else{if(@($placed|Where-Object{$_.Source -ceq $rows[$k].Path -and $_.Status -ceq 'PLACED' -and $_.FastStart -ceq 'YES'}).Count -ne 1){throw 'R4_ACCEPTED_RECEIPT_GUARD'}}}
    Log 'R4_REPORT=PASS; SKIP_43_ACCEPTED; TARGET_26'
    $test=Join-Path $downloads 'AZ-OSB-TEST-20261224-135727.txt'
    if(-not (Test-Path -LiteralPath $test -PathType Leaf) -or (Get-FileHash -LiteralPath $test -Algorithm SHA256).Hash -ine '0731d704a96d5f365f08d4e96b09ca9771bcd6ed74437bd15d8299eeda5e83c5'){throw 'OSB_TEST_REPORT_GUARD'}
    Log 'OSB_SAMPLE=PASS; H264_AAC; AUDIO_PACKETS_1407; OWNER_PLAYBACK_ACCEPTED'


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
    if(-not (Test-Path -LiteralPath $ffmpeg -PathType Leaf) -or -not (Test-Path -LiteralPath $ffmpegReceipt -PathType Leaf) -or (Get-FileHash -LiteralPath $ffmpeg -Algorithm SHA256).Hash -ine (Get-Content -LiteralPath $ffmpegReceipt -Raw).Trim()){throw 'FFMPEG_RECEIPT_GUARD'}
    Log 'FFMPEG=REUSED_HASH_VERIFIED'
    Assert-Directory $stage
    $lock=[IO.File]::Open((Join-Path $stage 'RUN.lock'),[IO.FileMode]::OpenOrCreate,[IO.FileAccess]::ReadWrite,[IO.FileShare]::None)
    $marker=Join-Path $stage 'BATCH.json'
    if(-not (Test-Path -LiteralPath $marker -PathType Leaf)){throw 'EXISTING_STAGING_UNVERIFIED'}
    $m=[IO.File]::ReadAllText($marker)|ConvertFrom-Json
    if($m.InventorySHA256 -cne $inventorySha -or $m.Count -ne 69 -or $m.Mode -cne 'REMUX_COPY_R1'){throw 'STAGING_BATCH_MISMATCH'}
    Log ('STAGING='+$stage)
    $ok=0;$failed=0;$reused=0;$i=0;$visited=0;$verifiedOld=0;$newRemux=0;$lastFailure="";$sameFailure=0
    foreach($i in (@(13..33)+@(3,4,38,42,66))){
        $row=$rows[$i-1];$visited++;$id=$i.ToString('000')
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
        $coreMedia=$false
        $isMkv=($i -ge 13 -and $i -le 33)
        if(($isMkv -and [IO.Path]::GetExtension($src) -ine '.mkv') -or (-not $isMkv -and [IO.Path]::GetExtension($src) -ine '.mov')){throw 'R5_EXTENSION_SCOPE'}
        $partial=Join-Path $stage ($id+'-recovery-20261224-r5.part')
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
                $sourceMedia=Source-Media $row $src $ffprobe $coreMedia
                if($destNow){
                    if(-not $hasPlan){throw 'DESTINATION_WITHOUT_JOURNAL'}
                    Receipt-Guard $r $row $leaf $destNow
                    # Re-read payload on interrupted completion before moving the original.
                    $null=Get-VerifiedOutput $row $dest $r.PacketHashes $ffprobe $ffmpeg $sourceMedia $coreMedia
                    $reused++
                }else{
                    if($stageNow){
                        if(-not (Test-Path -LiteralPath $receipt -PathType Leaf)){throw 'EXISTING_OUTPUT_WITHOUT_RECEIPT'}
                        $r=[IO.File]::ReadAllText($receipt)|ConvertFrom-Json
                        Receipt-Guard $r $row $leaf $stageNow
                        $null=Get-VerifiedOutput $row $final $r.PacketHashes $ffprobe $ffmpeg $sourceMedia $coreMedia
                        $reused++
                    }else{
                        if($hasPlan -or (Test-Path -LiteralPath $receipt)){throw 'RECEIPT_OR_PLAN_WITHOUT_OUTPUT'}
                        $candidate=Find-Child $partial
                        if($candidate){
                            if($candidate.PSIsContainer -or ($candidate.Attributes -band [IO.FileAttributes]::ReparsePoint) -or $candidate.Length -le 0){throw 'RETAINED_OUTPUT_GUARD'}
                            $candidateLength=$candidate.Length;$candidateMtime=$candidate.LastWriteTimeUtc.Ticks
                            Log ('REUSE_PART='+[IO.Path]::GetFileName($partial))
                            $inputHash=Get-SourceHash $src $ffmpeg
                            $verified=Get-VerifiedOutput $row $partial $inputHash $ffprobe $ffmpeg $sourceMedia $coreMedia
                            $check=Find-Child $partial
                            if(-not $check -or $check.Length -ne $candidateLength -or $check.LastWriteTimeUtc.Ticks -ne $candidateMtime){throw 'STAGED_FILE_CHANGED'}
                            if(-not $coreMedia){$verifiedOld++}
                        }else{
                            $inputHash=Get-SourceHash $src $ffmpeg
                            $args5=@('-v','error','-xerror','-nostdin','-n','-protocol_whitelist','file')
                            if($isMkv){Log 'REMUX_MKV_TESTED_COPYINKF'}else{Log 'REMUX_MOV_TIMESTAMP_PRESERVING';$args5+=@('-copyts')}
                            $args5+=@('-i',$src,'-map','0:v:0','-map','0:a:0','-c','copy','-copyinkf','-map_metadata','0','-map_chapters','0')
                            if(-not $isMkv){$args5+=@('-copytb','1','-avoid_negative_ts','disabled','-use_editlist','1')}
                            $args5+=@('-movflags','+faststart','-f','mp4',$partial)
                            $null=Run-Tool $ffmpeg $args5 7200 'REMUX_R5' $partial
                            $verified=Get-VerifiedOutput $row $partial $inputHash $ffprobe $ffmpeg $sourceMedia $coreMedia
                            $newRemux++
                        }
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
            $writer.WriteLine(($record|ConvertTo-Json -Compress));$ok++;Log ('PLACED='+$destRel);$sameFailure=0;$lastFailure=''
        }catch{
            $failed++;Log ('FAILED='+$id+'; REASON='+$_.Exception.Message);if(Test-Path -LiteralPath $partial){Log ('PARTIAL_RETAINED='+[IO.Path]::GetFileName($partial))}
            Log 'NO_DELETE; EXISTING_FILES_RETAINED'
            $why=$_.Exception.Message
            if($why -ceq $lastFailure){$sameFailure++}else{$sameFailure=1;$lastFailure=$why}
            # Content differences are file-specific; continue independent courses.
            # Stop only repeated infrastructure/scope faults, not validation rejections.
            if($sameFailure -ge 3 -and $why -match '^(RENAME_FAILED_WIN32_|DIRECTORY_|MOVE_OUTSIDE_SHARE|SOURCE_ABSENT_OR_LINK|RETAINED_PART_MISSING_NO_REMUX|OUTPUT_RECEIPT_MISMATCH|PLACEMENT_JOURNAL_MISMATCH|VERIFY_SOURCE_HASH_TIMEOUT|VERIFY_PACKET_HASH_TIMEOUT)'){Log 'STOP=REPEATED_INFRASTRUCTURE_FAILURE_GUARD';break}

        }
    }
    Log ("RECOVERED_R5_PARTS:{0}; NEW_REMUX:{1}; VISITED:{2}" -f $verifiedOld,$newRemux,$visited)
    Log ("SUMMARY=PLACED:{0}; FAILED:{1}; REUSED:{2}; EXPECTED:26; PREVIOUSLY_ACCEPTED:43" -f $ok,$failed,$reused)
    if($ok -eq 26 -and $failed -eq 0){Log 'REMUX69=PASS'}else{Log 'REMUX69=PARTIAL'}
    Log 'NO_SOURCE_DELETE; NO_OVERWRITE; CATALOG_PENDING; VIDEO_AUDIO_NO_TRANSCODING'
}catch{Log ('STOP='+$_.Exception.Message)}
finally{
    if($lock){$lock.Dispose()}
    $writer.Dispose()
    if((Get-Item -LiteralPath $report).Length -gt 0){Start-Process explorer.exe -ArgumentList ('/select,"'+$report+'"')}
}
