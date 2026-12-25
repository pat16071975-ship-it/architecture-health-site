# AZ BAZE / EX-18-5: R7. Owner-approved transcode of five rejected MOV; RF18 medium High AAC160; preserve originals; no deletion or overwrite.
$ErrorActionPreference='Stop'
$root='\\192.168.0.233\обучение'
$stage=Join-Path $root '._AZ-WEB-STAGING-20261221-REMUX69'
$inventorySha='412e7e8615bb38e30f04f5f72b574fc25db8d0c7c0c9f7029efebe1f5eb22a8b'
$priorSha='64f634291f8933f8660254718455b9e2d9eea90b1ec321d55f05f92a0d1c3375'
$downloads=[Environment]::ExpandEnvironmentVariables((Get-ItemPropertyValue -LiteralPath 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders' -Name '{374DE290-123F-4565-9164-39C4925E467B}'))
if(-not (Test-Path -LiteralPath $downloads -PathType Container)){throw 'DOWNLOADS_NOT_FOUND'}
$report=Join-Path $downloads ('AZ-VIDEO-TRANSCODE5-R7-'+(Get-Date -Format yyyyMMdd-HHmmss)+'-'+[Guid]::NewGuid().ToString('N').Substring(0,6)+'.txt')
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
function Read-Media([string]$path,[string]$ffprobe,[string]$phase,[bool]$full=$false){
    $argv=@('-v','error','-protocol_whitelist','file')
    if($full){$argv+=@('-count_packets','-count_frames')}
    $argv+=@('-show_entries','format=format_name,duration,start_time:stream=index,codec_type,codec_name,codec_tag_string,profile,pix_fmt,color_range,color_space,width,height,duration,start_time,nb_read_packets,nb_read_frames,time_base,sample_rate,channels,sample_aspect_ratio:stream_tags=handler_name:stream_disposition=attached_pic:stream_side_data=rotation','-of','json','-i',$path)
    return (Run-Tool $ffprobe $argv 86400 $phase | ConvertFrom-Json)
}
function Video-Rotation($v){
    $rot=@($v.side_data_list|Where-Object{$null -ne $_.rotation}|ForEach-Object{[double]$_.rotation})
    if($rot.Count -gt 1){throw 'ROTATION_AMBIGUOUS'}
    if($rot.Count -eq 0){return 0}
    return (($rot[0]%360+360)%360)
}
function Source-Media($row,[string]$src,[string]$ffprobe,[bool]$coreMedia){
    $meta=Read-Media $src $ffprobe 'SOURCE_METADATA'
    $writer.WriteLine(('SOURCE_METADATA='+($meta|ConvertTo-Json -Compress -Depth 7)))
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

$encoding='H264_RF18_MEDIUM_HIGH_AAC160'
function Hash-File([string]$path){
    return (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLowerInvariant()
}
function Log-VideoPacketTail([string]$path,[string]$ffprobe,[double]$duration,[string]$label){
    try{
        $start=([Math]::Max(0,[Math]::Floor($duration)-90)).ToString([Globalization.CultureInfo]::InvariantCulture)
        $raw=Run-Tool $ffprobe @('-v','error','-protocol_whitelist','file','-select_streams','v:0','-read_intervals',($start+'%'),'-show_packets','-show_entries','packet=pts_time,dts_time,duration_time,flags','-of','csv=p=0','-i',$path) 600 'TAIL_PACKET_DIAGNOSTIC'
        $lines=@($raw -split '\r?\n'|Where-Object{$_})
        $writer.WriteLine(('PACKET_TAIL='+(([pscustomobject]@{Label=$label;SeekSeconds=$start;Count=$lines.Count;First=@($lines|Select-Object -First 4);Last=@($lines|Select-Object -Last 8)})|ConvertTo-Json -Compress -Depth 4)))
    }catch{$writer.WriteLine(('PACKET_TAIL_DIAGNOSTIC_FAILED='+$label+'; '+$_.Exception.Message))}
}
function Get-VerifiedOutput($row,[string]$src,[string]$partial,[string]$ffprobe,$sourceMedia){
    $meta=Read-Media $partial $ffprobe 'VERIFY_OUTPUT_METADATA'
    $writer.WriteLine(('OUTPUT_METADATA='+($meta|ConvertTo-Json -Compress -Depth 7)))
    $v=@($meta.streams|Where-Object{$_.codec_type -eq 'video' -and $_.disposition.attached_pic -ne 1})
    $a=@($meta.streams|Where-Object{$_.codec_type -eq 'audio'})
    if(@($meta.streams).Count -ne 2 -or $v.Count -ne 1 -or $a.Count -ne 1 -or $v[0].codec_name -ne 'h264' -or $v[0].profile -ne 'High' -or $a[0].codec_name -ne 'aac' -or $a[0].profile -ne 'LC' -or $v[0].pix_fmt -notin @('yuv420p','yuvj420p') -or $meta.format.format_name -notmatch '(^|,)mp4(,|$)'){throw 'OUTPUT_CODEC_PROFILE_GUARD'}
    $w=[int]$sourceMedia.Video.width;$h=[int]$sourceMedia.Video.height
    if($sourceMedia.Rotation -in @(90,270)){$temp=$w;$w=$h;$h=$temp}
    if($sourceMedia.Rotation -notin @(0,90,180,270) -or [Math]::Max($w,$h) -gt 1920 -or [Math]::Min($w,$h) -gt 1080 -or $w%2 -ne 0 -or $h%2 -ne 0){throw 'SOURCE_DISPLAY_GEOMETRY_GUARD'}
    if([int]$v[0].width -ne $w -or [int]$v[0].height -ne $h -or (Video-Rotation $v[0]) -ne 0 -or $v[0].sample_aspect_ratio -ne '1:1'){throw 'OUTPUT_DISPLAY_GEOMETRY_GUARD'}
    if($sourceMedia.Audio.sample_rate -ne $a[0].sample_rate -or $sourceMedia.Audio.channels -ne $a[0].channels){throw 'AUDIO_CONFIGURATION_MISMATCH'}
    $duration=Read-Seconds $meta.format.duration;$sd=Read-Seconds $sourceMedia.Format.duration;$id=Read-Seconds $row.Duration
    $sv=Read-Seconds $sourceMedia.Video.duration;$sa=Read-Seconds $sourceMedia.Audio.duration
    $ov=Read-Seconds $v[0].duration;$oa=Read-Seconds $a[0].duration
    $svs=Read-Seconds $sourceMedia.Video.start_time;$sas=Read-Seconds $sourceMedia.Audio.start_time
    $ovs=Read-Seconds $v[0].start_time;$oas=Read-Seconds $a[0].start_time
    $ofs=Read-Seconds $meta.format.start_time
    $timing=[pscustomobject]@{SourceFormat=$sourceMedia.Format;OutputFormat=$meta.format;SourceVideo=$sourceMedia.Video;SourceAudio=$sourceMedia.Audio;OutputVideo=$v[0];OutputAudio=$a[0]}
    $writer.WriteLine(('TRANSCODE_TIMING='+($timing|ConvertTo-Json -Compress -Depth 7)))
    if($null -eq $duration -or $null -eq $sd -or $null -eq $id -or $null -eq $sv -or $null -eq $sa -or $null -eq $ov -or $null -eq $oa -or $null -eq $svs -or $null -eq $sas -or $null -eq $ovs -or $null -eq $oas -or $null -eq $ofs -or $duration -le 0 -or $sd -le 0 -or $sv -le 0 -or $sa -le 0 -or $ov -le 0 -or $oa -le 0){throw 'OUTPUT_TIMING_UNAVAILABLE'}
    if([Math]::Abs($sd-$id) -gt 0.5 -or [Math]::Abs($duration-$sd) -gt 0.5 -or [Math]::Abs($sv-$ov) -gt 0.5 -or [Math]::Abs($sa-$oa) -gt 0.5 -or [Math]::Abs(($svs-$sas)-($ovs-$oas)) -gt 0.1){
        if([Math]::Abs($sv-$ov) -gt 0.5){Log-VideoPacketTail $src $ffprobe $sv 'SOURCE';Log-VideoPacketTail $partial $ffprobe $ov 'OUTPUT'}
        throw 'TRANSCODE_AV_TIMELINE_MISMATCH'
    }
    $end=[Math]::Max(($ovs+$ov),($oas+$oa))-$ofs
    if([Math]::Abs($duration-$end) -gt 0.5 -or [Math]::Abs([Math]::Min($ovs,$oas)-$ofs) -gt 0.5){throw 'OUTPUT_CONTAINER_TIMELINE_MISMATCH'}
    if(-not (FastStart $partial)){throw 'OUTPUT_FASTSTART_MISSING'}
    # Metadata failures stop before slow full decoding. No duration/profile exceptions are granted.
    Log 'OUTPUT_METADATA_TIMELINE=PASS; FULL_DECODE_NEXT'
    $sourceFull=Read-Media $src $ffprobe 'VERIFY_SOURCE_FULL_DECODE' $true
    $outputFull=Read-Media $partial $ffprobe 'VERIFY_OUTPUT_FULL_DECODE' $true
    $sfv=@($sourceFull.streams|Where-Object{$_.codec_type -eq 'video'})
    $sfa=@($sourceFull.streams|Where-Object{$_.codec_type -eq 'audio'})
    $ofv=@($outputFull.streams|Where-Object{$_.codec_type -eq 'video'})
    $ofa=@($outputFull.streams|Where-Object{$_.codec_type -eq 'audio'})
    if($sfv.Count -ne 1 -or $sfa.Count -ne 1 -or $ofv.Count -ne 1 -or $ofa.Count -ne 1){throw 'DECODE_STREAM_COUNT_MISMATCH'}
    $writer.WriteLine(('DECODE_COUNTS='+(([pscustomobject]@{SourceVideo=$sfv[0].nb_read_frames;SourceAudio=$sfa[0].nb_read_frames;OutputVideo=$ofv[0].nb_read_frames;OutputAudio=$ofa[0].nb_read_frames})|ConvertTo-Json -Compress)))
    if([string]$sfv[0].nb_read_frames -notmatch '^[1-9][0-9]*$' -or [string]$ofv[0].nb_read_frames -notmatch '^[1-9][0-9]*$' -or [long]$sfv[0].nb_read_frames -ne [long]$ofv[0].nb_read_frames){throw 'VIDEO_DECODED_FRAME_COUNT_MISMATCH'}
    if([string]$sfa[0].nb_read_frames -notmatch '^[1-9][0-9]*$' -or [string]$ofa[0].nb_read_frames -notmatch '^[1-9][0-9]*$' -or [string]$ofa[0].nb_read_packets -notmatch '^[1-9][0-9]*$'){throw 'AUDIO_DECODE_EMPTY'}
    $hash=Hash-File $partial
    Log ('TRANSCODE_VALIDATION=PASS; VIDEO_FRAMES='+$ofv[0].nb_read_frames+'; AUDIO_FRAMES='+$ofa[0].nb_read_frames+'; FASTSTART=YES')
    return [pscustomobject]@{Duration=$duration;VideoDuration=$ov;AudioDuration=$oa;VideoFrames=[long]$ofv[0].nb_read_frames;AudioFrames=[long]$ofa[0].nb_read_frames;Width=$w;Height=$h;OutputSHA256=$hash}
}
function Receipt-Guard($r,$row,[string]$srcHash,$fi,[string]$path){
    if(-not $fi -or $fi.PSIsContainer -or ($fi.Attributes -band [IO.FileAttributes]::ReparsePoint) -or $r.InventorySHA256 -cne $inventorySha -or $r.Source -cne $row.Path -or $r.SourceSHA256 -cne $srcHash -or $r.Encoding -cne $encoding -or [long]$r.SourceBytes -ne [long]$row.Bytes -or $r.SourceModified -cne $row.Modified -or [long]$r.OutputBytes -ne $fi.Length -or [long]$r.OutputMtimeUtcTicks -ne $fi.LastWriteTimeUtc.Ticks -or $r.FastStart -ne 'YES' -or $r.Status -ne 'PASS' -or $r.OutputSHA256 -notmatch '^[a-f0-9]{64}$' -or [long]$r.VideoFrames -le 0 -or [long]$r.AudioFrames -le 0){throw 'TRANSCODE_RECEIPT_MISMATCH'}
    if((Hash-File $path) -cne $r.OutputSHA256){throw 'TRANSCODE_OUTPUT_HASH_MISMATCH'}
}

try {
    Log ('START='+(Get-Date -Format o)); Log ('PC='+$env:COMPUTERNAME)
    Log 'MODE=R7_REMAINING_5_ONLY; R6_PARTS_VERIFY_FIRST; PORTRAIT_1080P; H264_RF18_MEDIUM_HIGH_AAC160; NO_DELETE_NO_OVERWRITE; CATALOG_PENDING'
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
    $r5Report=Join-Path $downloads 'AZ-VIDEO-REMUX69-R5-20261224-141835-5441f9.txt'
    foreach($check in @(@{Path=$r4Report;Hash='c4aae78d972a0b8e1e622b1332f6b1a3a7a43ad1603f55de211b85a47f2e0d90'},@{Path=$r5Report;Hash='5f2d4a57c16ffd99e7581139590f910961ea11ee79a2f9e3b2ea2ab80734432b'})){
        if(-not (Test-Path -LiteralPath $check.Path -PathType Leaf) -or (Hash-File $check.Path) -cne $check.Hash){throw 'R4_R5_REPORT_SHA256_GUARD'}
    }
    $r4=Get-Content -LiteralPath $r4Report -Raw -Encoding UTF8
    $r5=Get-Content -LiteralPath $r5Report -Raw -Encoding UTF8
    $pending=@(3,4,38,42,66)
    $placed4=@($r4 -split '\r?\n'|Where-Object{$_.StartsWith('{')}|ForEach-Object{$_|ConvertFrom-Json})
    $placed5=@($r5 -split '\r?\n'|Where-Object{$_.StartsWith('{')}|ForEach-Object{$_|ConvertFrom-Json})
    $placed=$placed4+$placed5
    $r5Failures=@([regex]::Matches($r5,'(?m)^FAILED=([0-9]{3}); REASON=OUTPUT_DURATION_MISMATCH_AV_TIMELINE\r?$')|ForEach-Object{[int]$_.Groups[1].Value})
    if($r4 -notmatch '(?m)^SUMMARY=PLACED:43; FAILED:26; REUSED:2; EXPECTED:69\r?$' -or $r5 -notmatch '(?m)^SUMMARY=PLACED:21; FAILED:5; REUSED:0; EXPECTED:26; PREVIOUSLY_ACCEPTED:43\r?$' -or $placed4.Count -ne 43 -or $placed5.Count -ne 21 -or @($placed.Source|Sort-Object -Unique).Count -ne 64 -or ($r5Failures -join ',') -cne ($pending -join ',')){throw 'EXACT_FIVE_REMAINDER_GUARD'}
    for($k=0;$k -lt 69;$k++){if(($k+1) -in $pending){if(@($placed|Where-Object{$_.Source -ceq $rows[$k].Path}).Count -ne 0){throw 'PENDING_ALREADY_PLACED'}}else{if(@($placed|Where-Object{$_.Source -ceq $rows[$k].Path -and $_.Status -ceq 'PLACED' -and $_.FastStart -ceq 'YES'}).Count -ne 1){throw 'ACCEPTED_64_RECEIPT_GUARD'}}}
    Log 'R4_R5_REPORT=PASS; SKIP_64_ACCEPTED; TARGET_5'
    $r6Report=Join-Path $downloads 'AZ-VIDEO-TRANSCODE5-R6-20261225-093204-16a7e4.txt'
    if(-not (Test-Path -LiteralPath $r6Report -PathType Leaf) -or (Hash-File $r6Report) -cne '34ec16dd159319697f9516633a7ea7e9bcdddab251d8e59e1ba659e7e1948347'){throw 'R6_REPORT_SHA256_GUARD'}
    $r6=Get-Content -LiteralPath $r6Report -Raw -Encoding UTF8
    if($r6 -notmatch '(?m)^SUMMARY=PLACED:0; FAILED:5; EXPECTED:5; PREVIOUSLY_ACCEPTED:64\r?$'){throw 'R6_REPORT_LAYOUT'}
    $r6Hashes=@{3='eddffb051f716932afb502dc79f76faf1e82d1eb91726c6d67c4e197d28df0e8';4='70d883d536eac6f4541c30b6264b12f6632cf7f573081e66ad640c2d53559fe2';38='b7f117507a10fce4de5de6a8e2888a1085c007021f6d1f57fd88b55e562bf347';42='b7f117507a10fce4de5de6a8e2888a1085c007021f6d1f57fd88b55e562bf347';66='8cd02bec9f0b44c9b9cd080f6cb8a04c4ca415ef6bbb599386479406cd6ca07d'}
    $retainedR6=@(38,42,66)
    Log 'R6_REPORT=PASS; THREE_EXISTING_TRANSCODES_VERIFY_ONLY; TWO_NOT_ENCODED'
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
    $ok=0;$failed=0;$visited=0;$reused=0;$newEncodes=0;$cacheCopies=0
    $encodedBySourceHash=@{}
    # Only the five authorized MOV; R4/R5 outputs and failed parts remain untouched.
    foreach($i in (@(38,42,66,3,4))){
        $row=$rows[$i-1];$visited++;$id=$i.ToString('000')
        $src=Join-Path $root ([string]$row.Path)
        $parent=[IO.Path]::GetDirectoryName($src)
        $archiveDir=Join-Path $parent 'оригиналы'
        $archived=Join-Path $archiveDir ([IO.Path]::GetFileName($src))
        $destRel=$destinations[[string]$row.Path];$dest=Join-Path $root $destRel
        $partial=Join-Path $stage ($id+'-transcode-20261225-r6.part')
        $work=$partial+'.work.json';$receipt=$partial+'.receipt.json';$plan=$partial+'.placement.json'
        Log ("FILE={0}/69; SOURCE={1}" -f $i,$row.Path)
        try{
            if([IO.Path]::GetExtension($src) -ine '.mov'){throw 'TRANSCODE_SCOPE_EXTENSION'}
            Assert-Directory $parent
            $sourceNow=Find-Child $src;$destNow=Find-Child $dest
            $archiveNow=$null
            if(Find-Child $archiveDir){Assert-Directory $archiveDir;$archiveNow=Find-Child $archived}
            if($sourceNow -and $archiveNow){throw 'BOTH_SOURCE_AND_ARCHIVE_EXIST'}
            if(-not $sourceNow -and -not $archiveNow){throw 'SOURCE_AND_ARCHIVE_MISSING'}
            if($destNow -and (Find-Child $partial)){throw 'BOTH_STAGE_AND_DEST_EXIST'}
            $actualSource=$src;if(-not $sourceNow){$actualSource=$archived}
            $null=Source-Guard $row $actualSource
            $srcHash=Hash-File $actualSource
            $null=Source-Guard $row $actualSource
            Log ('SOURCE_SHA256='+$srcHash)
            if($srcHash -cne $r6Hashes[$i]){throw 'R6_SOURCE_SHA256_CHANGED'}
            $r=$null
            if(Test-Path -LiteralPath $receipt -PathType Leaf){
                $r=[IO.File]::ReadAllText($receipt)|ConvertFrom-Json
                if(-not (Test-Path -LiteralPath $work -PathType Leaf)){throw 'RECEIPT_WITHOUT_WORK'}
            }
            if(Test-Path -LiteralPath $work -PathType Leaf){
                $j=[IO.File]::ReadAllText($work)|ConvertFrom-Json
                if($j.InventorySHA256 -cne $inventorySha -or $j.Source -cne $row.Path -or $j.SourceSHA256 -cne $srcHash -or $j.Encoding -cne $encoding){throw 'WORK_JOURNAL_MISMATCH'}
            }elseif($destNow -or (Find-Child $partial) -or $r -or (Test-Path -LiteralPath $plan)){throw 'EXISTING_FILE_WITHOUT_WORK'}
            if(Test-Path -LiteralPath $plan -PathType Leaf){
                $j=[IO.File]::ReadAllText($plan)|ConvertFrom-Json
                if(-not $r -or $j.InventorySHA256 -cne $inventorySha -or $j.Source -cne $row.Path -or $j.Destination -cne $destRel -or $j.Archive -cne $archived.Substring($root.Length+1) -or $j.ReceiptHash -cne (Hash-File $receipt)){throw 'PLACEMENT_JOURNAL_MISMATCH'}
            }elseif($destNow -or -not $sourceNow){throw 'PLACED_WITHOUT_JOURNAL'}
            if(-not $destNow){
                if(-not $sourceNow -or $archiveNow){throw 'SOURCE_MISSING_BEFORE_OUTPUT'}
                if(-not $r){
                    $sourceMedia=Source-Media $row $src $ffprobe $false
                    if($sourceMedia.Rotation -notin @(0,90,180,270) -or $sourceMedia.Video.sample_aspect_ratio -notin @('1:1','N/A',$null) -or $sourceMedia.Video.time_base -cne '1/600'){throw 'SOURCE_DECODE_TIMING_GUARD'}
                    $w=[int]$sourceMedia.Video.width;$h=[int]$sourceMedia.Video.height
                    if($sourceMedia.Rotation -in @(90,270)){$temp=$w;$w=$h;$h=$temp}
                    if([Math]::Max($w,$h) -gt 1920 -or [Math]::Min($w,$h) -gt 1080 -or $w%2 -ne 0 -or $h%2 -ne 0){throw 'SOURCE_DISPLAY_GEOMETRY_GUARD'}
                    if(-not (Test-Path -LiteralPath $work -PathType Leaf)){Write-NewJson $work ([pscustomobject]@{InventorySHA256=$inventorySha;Source=$row.Path;SourceSHA256=$srcHash;Encoding=$encoding})}
                    if(Find-Child $partial){
                        Log 'EXISTING_R6_PART_VERIFY_ONLY'
                    }elseif($i -in $retainedR6){throw 'R6_RETAINED_PART_MISSING_NO_REENCODE'}elseif($encodedBySourceHash.ContainsKey($srcHash)){
                        $cached=$encodedBySourceHash[$srcHash]
                        if((Hash-File $cached.Path) -cne $cached.Hash){throw 'IDENTICAL_SOURCE_CACHE_HASH_MISMATCH'}
                        [IO.File]::Copy($cached.Path,$partial,$false)
                        if((Hash-File $partial) -cne $cached.Hash){throw 'IDENTICAL_SOURCE_COPY_HASH_MISMATCH'}
                        $cacheCopies++;Log 'BYTE_IDENTICAL_SOURCE_REUSE; NO_SECOND_ENCODE'
                    }else{
                        Log 'ENCODE_RF18_MEDIUM_HIGH_AAC160; NATIVE_FRAME_TIMESTAMPS; AUTO_ROTATION; NO_TRIM'
                        $args6=@('-v','error','-xerror','-nostdin','-n','-protocol_whitelist','file','-copyts','-start_at_zero','-i',$src,'-map','0:v:0','-map','0:a:0','-c:v','libx264','-preset','medium','-crf','18','-profile:v','high','-pix_fmt','yuv420p','-vf','setsar=1','-fps_mode:v','passthrough','-enc_time_base:v','1/600','-video_track_timescale','600','-c:a','aac','-profile:a','aac_low','-b:a','160k','-map_metadata','0','-map_chapters','0','-metadata:s:v:0','rotate=0','-avoid_negative_ts','disabled','-use_editlist','1','-movflags','+faststart','-f','mp4',$partial)
                        $null=Run-Tool $ffmpeg $args6 86400 'ENCODE_RF18' $partial
                        $newEncodes++
                    }
                    $candidate=Find-Child $partial
                    if(-not $candidate -or $candidate.PSIsContainer -or ($candidate.Attributes -band [IO.FileAttributes]::ReparsePoint) -or $candidate.Length -le 0){throw 'STAGED_TRANSCODE_GUARD'}
                    $length=$candidate.Length;$mtime=$candidate.LastWriteTimeUtc.Ticks
                    $verified=Get-VerifiedOutput $row $src $partial $ffprobe $sourceMedia
                    $candidate=Find-Child $partial
                    if(-not $candidate -or $candidate.Length -ne $length -or $candidate.LastWriteTimeUtc.Ticks -ne $mtime){throw 'STAGED_FILE_CHANGED'}
                    $null=Source-Guard $row
                    if((Hash-File $src) -cne $srcHash){throw 'SOURCE_CONTENT_CHANGED'}
                    $r=[pscustomobject]@{InventorySHA256=$inventorySha;Source=$row.Path;SourceBytes=[long]$row.Bytes;SourceModified=$row.Modified;SourceSHA256=$srcHash;OutputBytes=$length;OutputMtimeUtcTicks=$mtime;OutputSHA256=$verified.OutputSHA256;Encoding=$encoding;Duration=$verified.Duration;VideoDuration=$verified.VideoDuration;AudioDuration=$verified.AudioDuration;VideoFrames=$verified.VideoFrames;AudioFrames=$verified.AudioFrames;Width=$verified.Width;Height=$verified.Height;FastStart='YES';Status='PASS'}
                    Write-NewJson $receipt $r
                }else{$reused++}
                Receipt-Guard $r $row $srcHash (Find-Child $partial) $partial
                if(-not (Find-Child $archiveDir)){$null=New-Item -ItemType Directory -Path $archiveDir -ErrorAction Stop}
                Assert-Directory $archiveDir
                if((Find-Child $archived) -or (Find-Child $dest)){throw 'PLACEMENT_COLLISION'}
                if(-not (Test-Path -LiteralPath $plan)){Write-NewJson $plan ([pscustomobject]@{InventorySHA256=$inventorySha;Source=$row.Path;Destination=$destRel;Archive=$archived.Substring($root.Length+1);ReceiptHash=(Hash-File $receipt)})}
                Move-NoReplace $partial $dest
            }else{$reused++}
            Receipt-Guard $r $row $srcHash (Find-Child $dest) $dest
            if($sourceNow){
                $null=Source-Guard $row
                if((Hash-File $src) -cne $srcHash){throw 'SOURCE_CONTENT_CHANGED_BEFORE_ARCHIVE'}
                if(-not (Find-Child $archiveDir)){$null=New-Item -ItemType Directory -Path $archiveDir -ErrorAction Stop}
                Assert-Directory $archiveDir
                if(Find-Child $archived){throw 'ARCHIVE_COLLISION'}
                Move-NoReplace $src $archived
            }
            $null=Source-Guard $row $archived
            if(Find-Child $src){throw 'SOURCE_STILL_PRESENT_AFTER_RENAME'}
            $encodedBySourceHash[$srcHash]=@{Path=$dest;Hash=$r.OutputSHA256}
            $record=[pscustomobject]@{InventorySHA256=$inventorySha;Source=$row.Path;Archive=$archived.Substring($root.Length+1);Destination=$destRel;SourceBytes=[long]$row.Bytes;SourceModified=$row.Modified;SourceSHA256=$srcHash;OutputBytes=[long]$r.OutputBytes;OutputMtimeUtcTicks=[long]$r.OutputMtimeUtcTicks;OutputSHA256=$r.OutputSHA256;Encoding=$encoding;Duration=$r.Duration;VideoDuration=$r.VideoDuration;AudioDuration=$r.AudioDuration;VideoFrames=$r.VideoFrames;AudioFrames=$r.AudioFrames;FastStart='YES';Status='PLACED'}
            $writer.WriteLine(($record|ConvertTo-Json -Compress));$ok++;Log ('PLACED='+$destRel)
        }catch{
            $failed++;Log ('FAILED='+$id+'; REASON='+$_.Exception.Message)
            if(Test-Path -LiteralPath $partial){Log ('PARTIAL_RETAINED='+[IO.Path]::GetFileName($partial))}
            Log 'NO_DELETE; EXISTING_FILES_RETAINED'
        }
    }
    Log ("NEW_ENCODES:{0}; IDENTICAL_INPUT_COPIES:{1}; REUSED:{2}; VISITED:{3}" -f $newEncodes,$cacheCopies,$reused,$visited)
    Log ("SUMMARY=PLACED:{0}; FAILED:{1}; EXPECTED:5; PREVIOUSLY_ACCEPTED:64" -f $ok,$failed)
    if($ok -eq 5 -and $failed -eq 0){Log 'REMUX69=PASS'}else{Log 'REMUX69=PARTIAL'}
    Log 'NO_SOURCE_DELETE; NO_OVERWRITE; CATALOG_PENDING'
}catch{Log ('STOP='+$_.Exception.Message)}
finally{
    if($lock){$lock.Dispose()}
    $writer.Dispose()
    if((Get-Item -LiteralPath $report).Length -gt 0){Start-Process explorer.exe -ArgumentList ('/select,"'+$report+'"')}
}
