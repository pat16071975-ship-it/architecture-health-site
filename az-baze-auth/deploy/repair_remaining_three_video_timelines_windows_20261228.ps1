# AZ BAZE / EX-18-5: R8 exact container-only timing repair of three verified staged encodes. No re-encode, no overwrite/delete.
$ErrorActionPreference='Stop'
$root='\\192.168.0.233\обучение'
$stage=Join-Path $root '._AZ-WEB-STAGING-20261221-REMUX69'
$inventorySha='412e7e8615bb38e30f04f5f72b574fc25db8d0c7c0c9f7029efebe1f5eb22a8b'
$priorSha='64f634291f8933f8660254718455b9e2d9eea90b1ec321d55f05f92a0d1c3375'
$downloads=[Environment]::ExpandEnvironmentVariables((Get-ItemPropertyValue -LiteralPath 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders' -Name '{374DE290-123F-4565-9164-39C4925E467B}'))
if(-not (Test-Path -LiteralPath $downloads -PathType Container)){throw 'DOWNLOADS_NOT_FOUND'}
$report=Join-Path $downloads ('AZ-VIDEO-REPAIR3-R8-'+(Get-Date -Format yyyyMMdd-HHmmss)+'-'+[Guid]::NewGuid().ToString('N').Substring(0,6)+'.txt')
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
function Read-At([IO.Stream]$f,[long]$offset,[int]$n){
    if($offset -lt 0 -or $n -lt 0 -or $offset+$n -gt $f.Length){throw 'ATOM_RANGE'}
    $buf=New-Object byte[] $n;$f.Position=$offset;$got=0
    while($got -lt $n){$k=$f.Read($buf,$got,$n-$got);if($k -le 0){throw 'ATOM_EOF'};$got+=$k}
    return ,$buf
}
function U32([byte[]]$b,[int]$o){return [uint64]([uint64]$b[$o]*16777216+[uint64]$b[$o+1]*65536+[uint64]$b[$o+2]*256+[uint64]$b[$o+3])}
function Number([IO.Stream]$f,[long]$p,[int]$n,[bool]$signed=$false){
    $b=Read-At $f $p $n;[Array]::Reverse($b)
    if($n -eq 4){if($signed){return [BitConverter]::ToInt32($b,0)}else{return [BitConverter]::ToUInt32($b,0)}}
    if($n -eq 8){if($signed){return [BitConverter]::ToInt64($b,0)}else{return [BitConverter]::ToUInt64($b,0)}}
    throw 'BAD_INTEGER_WIDTH'
}
function Boxes([IO.Stream]$f,[long]$start,[long]$end){
    $list=[System.Collections.Generic.List[object]]::new();$p=$start
    while($p -lt $end){
        if($end-$p -lt 8 -or $list.Count -ge 100000){throw 'ATOM_CHILDREN_GUARD'}
        $b=Read-At $f $p 8;$size=U32 $b 0;$kind=[Text.Encoding]::ASCII.GetString($b,4,4);$head=8
        if($size -eq 1){$size=Number $f ($p+8) 8;$head=16}elseif($size -eq 0){$size=$end-$p}
        if($size -lt $head -or $size -gt ($end-$p)){throw 'ATOM_SIZE_GUARD'}
        $list.Add([pscustomobject]@{Kind=$kind;Start=$p;Data=($p+$head);End=($p+[long]$size)})
        $p+=[long]$size
    }
    return $list.ToArray()
}
function One($items,[string]$kind,[bool]$required=$true){
    $a=@($items|Where-Object{$_.Kind -ceq $kind})
    if($a.Count -gt 1 -or ($required -and $a.Count -ne 1)){throw ('ATOM_COUNT_'+$kind)}
    if($a.Count -eq 1){return $a[0]}
    return $null
}
function TimeHeader([IO.Stream]$f,$box,[bool]$track=$false){
    $p=[long]$box.Data;$v=(Read-At $f $p 1)[0]
    if($v -eq 0){$scaleOff=12;$durOff=16;$width=4;if($track){$durOff=20}}
    elseif($v -eq 1){$scaleOff=20;$durOff=24;$width=8;if($track){$durOff=28}}
    else{throw 'TIME_HEADER_VERSION'}
    if($p+$durOff+$width -gt $box.End){throw 'TIME_HEADER_SIZE'}
    $scale=Number $f ($p+$scaleOff) 4;$dur=Number $f ($p+$durOff) $width
    if($track){return [pscustomobject]@{Version=$v;TrackId=$scale;DurationMovieTicks=$dur}}
    return [pscustomobject]@{Version=$v;Timescale=$scale;DurationTicks=$dur}
}
function EditList([IO.Stream]$f,$box){
    if(-not $box){return @()}
    $p=[long]$box.Data;$v=(Read-At $f $p 1)[0];$n=Number $f ($p+4) 4
    if($v -eq 0){$w=4}elseif($v -eq 1){$w=8}else{throw 'ELST_VERSION'}
    if($n -gt 1000 -or $p+8+$n*(2*$w+4) -gt $box.End){throw 'ELST_SIZE'}
    $entries=[System.Collections.Generic.List[object]]::new()
    for($i=0;$i -lt $n;$i++){
        $q=$p+8+$i*(2*$w+4)
        $entries.Add([pscustomobject]@{SegmentMovieTicks=(Number $f $q $w);MediaTimeTicks=(Number $f ($q+$w) $w $true);RateFixed16=(Number $f ($q+2*$w) 4 $true)})
    }
    return $entries.ToArray()
}
function TimingTable([IO.Stream]$f,$box,[bool]$composition=$false){
    if(-not $box){return $null}
    $p=[long]$box.Data;$v=(Read-At $f $p 1)[0];$n=Number $f ($p+4) 4
    if($v -notin @(0,1) -or $n -gt 2000000 -or $p+8+8*$n -gt $box.End){throw 'TIMING_TABLE_GUARD'}
    $b=Read-At $f ($p+8) ([int](8*$n));[long]$samples=0;[long]$sum=0;[long]$min=[long]::MaxValue;[long]$max=[long]::MinValue
    $last=[System.Collections.Generic.List[object]]::new()
    for($i=0;$i -lt $n;$i++){
        [long]$c=U32 $b (8*$i);[long]$d=U32 $b (8*$i+4)
        if($composition -and $v -eq 1 -and $d -ge 2147483648){$d-=4294967296}
        $samples+=$c;$sum+=$c*$d;if($d -lt $min){$min=$d};if($d -gt $max){$max=$d}
        if($i -ge $n-6){$last.Add([pscustomobject]@{Count=$c;Ticks=$d})}
    }
    return [pscustomobject]@{Version=$v;EntryCount=$n;SampleCount=$samples;SumTicks=$sum;MinTicks=$min;MaxTicks=$max;LastEntries=@($last.ToArray())}
}
function Inspect-Atoms([string]$path){
    $f=[IO.File]::Open($path,[IO.FileMode]::Open,[IO.FileAccess]::Read,[IO.FileShare]::Read)
    try{
        $top=@(Boxes $f 0 $f.Length);$moov=One $top 'moov';$mdat=@($top|Where-Object{$_.Kind -ceq 'mdat'}|Sort-Object Start|Select-Object -First 1)[0]
        $m=@(Boxes $f $moov.Data $moov.End);$mvhd=TimeHeader $f (One $m 'mvhd')
        $tracks=[System.Collections.Generic.List[object]]::new()
        foreach($trak in @($m|Where-Object{$_.Kind -ceq 'trak'})){
            $t=@(Boxes $f $trak.Data $trak.End);$tkhd=TimeHeader $f (One $t 'tkhd') $true
            $mdia=One $t 'mdia';$d=@(Boxes $f $mdia.Data $mdia.End);$mdhd=TimeHeader $f (One $d 'mdhd')
            $hdlr=One $d 'hdlr';$handler=[Text.Encoding]::ASCII.GetString((Read-At $f ($hdlr.Data+8) 4))
            $elst=@();$edts=One $t 'edts' $false
            if($edts){$elst=@(EditList $f (One @(Boxes $f $edts.Data $edts.End) 'elst' $false))}
            $minf=One $d 'minf';$stbl=One @(Boxes $f $minf.Data $minf.End) 'stbl';$st=@(Boxes $f $stbl.Data $stbl.End)
            $stts=TimingTable $f (One $st 'stts');$ctts=TimingTable $f (One $st 'ctts' $false) $true
            $tracks.Add([pscustomobject]@{Handler=$handler;Track=$tkhd;Media=$mdhd;Edits=$elst;DecodeTable=$stts;CompositionTable=$ctts})
        }
        return [pscustomobject]@{Movie=$mvhd;MoovBeforeMdat=($mdat -and $moov.Start -lt $mdat.Start);Tracks=@($tracks.ToArray())}
    }finally{$f.Dispose()}
}
function Presentation([string]$path,[string]$ffprobe,[string]$label){
    $meta=Run-Tool $ffprobe @('-v','error','-select_streams','v:0','-show_entries','stream=time_base,start_time,duration','-of','json','-i',$path) 120 'VIDEO_METADATA'|ConvertFrom-Json
    if(@($meta.streams).Count -ne 1 -or $meta.streams[0].time_base -cne '1/600'){throw 'VIDEO_TIMEBASE_GUARD'}
    $raw=Run-Tool $ffprobe @('-v','error','-protocol_whitelist','file','-select_streams','v:0','-show_frames','-show_entries','frame=pts,best_effort_timestamp','-of','compact=p=0:nk=0','-i',$path) 86400 ('DECODE_FRAME_TIMELINE_'+$label)
    $lines=@($raw -split '\r?\n'|Where-Object{$_ -match '(?:^|\|)(?:pts|best_effort_timestamp)='})
    if($lines.Count -le 0){throw 'FRAME_TIMELINE_EMPTY'}
    $pts=[System.Collections.Generic.List[long]]::new();$best=[System.Collections.Generic.List[long]]::new();[long]$different=0
    foreach($line in $lines){
        $p=[regex]::Match($line,'(?:^|\|)pts=(-?[0-9]+)(?=\||$)');$b=[regex]::Match($line,'(?:^|\|)best_effort_timestamp=(-?[0-9]+)(?=\||$)')
        if(-not $p.Success -or -not $b.Success){throw 'FRAME_TIMESTAMP_MISSING'}
        $pt=[long]$p.Groups[1].Value;$bt=[long]$b.Groups[1].Value
        $pts.Add($pt);$best.Add($bt);if($pt -ne $bt){$different++}
    }
    $h=[Security.Cryptography.SHA256]::Create()
    try{$digest=[BitConverter]::ToString($h.ComputeHash([Text.Encoding]::ASCII.GetBytes(($pts.ToArray() -join ',')))).Replace('-','').ToLowerInvariant();$digestBest=[BitConverter]::ToString($h.ComputeHash([Text.Encoding]::ASCII.GetBytes(($best.ToArray() -join ',')))).Replace('-','').ToLowerInvariant()}finally{$h.Dispose()}
    $summary=[pscustomobject]@{TimeBase='1/600';DeclaredDuration=$meta.streams[0].duration;Frames=$pts.Count;First=$pts[0];Last=$pts[$pts.Count-1];PTS_SHA256=$digest;BestEffort_SHA256=$digestBest;PTS_vs_BestEffortDifferences=$different;LastTen=@($pts.ToArray()|Select-Object -Last 10)}
    Log ('FRAME_TIMELINE_'+$label+'='+($summary|ConvertTo-Json -Compress))
    return [pscustomobject]@{Summary=$summary;PTS=$pts.ToArray();Best=$best.ToArray()}
}
function Receipt-Guard($r,$row,[string]$srcHash,$fi,[string]$path){
    if(-not $fi -or $fi.PSIsContainer -or ($fi.Attributes -band [IO.FileAttributes]::ReparsePoint) -or $r.InventorySHA256 -cne $inventorySha -or $r.Source -cne $row.Path -or $r.SourceSHA256 -cne $srcHash -or $r.Encoding -cne $encoding -or [long]$r.SourceBytes -ne [long]$row.Bytes -or $r.SourceModified -cne $row.Modified -or [long]$r.OutputBytes -ne $fi.Length -or [long]$r.OutputMtimeUtcTicks -ne $fi.LastWriteTimeUtc.Ticks -or $r.FastStart -ne 'YES' -or $r.Status -ne 'PASS' -or $r.OutputSHA256 -notmatch '^[a-f0-9]{64}$' -or [long]$r.VideoFrames -le 0 -or [long]$r.AudioFrames -le 0){throw 'TRANSCODE_RECEIPT_MISMATCH'}
    if((Hash-File $path) -cne $r.OutputSHA256){throw 'TRANSCODE_OUTPUT_HASH_MISMATCH'}
}

function U32-Bytes([uint64]$v){
    if($v -gt [uint32]::MaxValue){throw 'PATCH_UINT32_RANGE'}
    $b=[BitConverter]::GetBytes([uint32]$v);[Array]::Reverse($b);return ,$b
}
function RepairPlan([string]$path,$e){
    $f=[IO.File]::Open($path,[IO.FileMode]::Open,[IO.FileAccess]::Read,[IO.FileShare]::Read)
    try{
        $top=@(Boxes $f 0 $f.Length);$moov=One $top 'moov';$mdat=@($top|Where-Object{$_.Kind -ceq 'mdat'}|Sort-Object Start|Select-Object -First 1)[0]
        if(-not $mdat -or $moov.Start -ge $mdat.Start){throw 'PATCH_FASTSTART_GUARD'}
        $m=@(Boxes $f $moov.Data $moov.End);$mv=One $m 'mvhd';$movie=TimeHeader $f $mv
        if($movie.Version -ne 0 -or $movie.Timescale -ne 88200 -or $movie.DurationTicks -ne $e.OldMovie){throw 'PATCH_MOVIE_GUARD'}
        $video=$null;$audio=$null
        foreach($trak in @($m|Where-Object{$_.Kind -ceq 'trak'})){
            $t=@(Boxes $f $trak.Data $trak.End);$tk=One $t 'tkhd';$mdia=One $t 'mdia';$dir=@(Boxes $f $mdia.Data $mdia.End);$mh=One $dir 'mdhd';$hd=One $dir 'hdlr'
            $handler=[Text.Encoding]::ASCII.GetString((Read-At $f ($hd.Data+8) 4))
            $obj=[pscustomobject]@{Track=(TimeHeader $f $tk $true);Media=(TimeHeader $f $mh);Tk=$tk;Mh=$mh;T=$t;D=$dir}
            if($handler -ceq 'vide'){if($video){throw 'PATCH_DUPLICATE_VIDEO'};$video=$obj}elseif($handler -ceq 'soun'){if($audio){throw 'PATCH_DUPLICATE_AUDIO'};$audio=$obj}else{throw 'PATCH_OTHER_TRACK'}
        }
        if(-not $video -or -not $audio -or $video.Track.Version -ne 0 -or $video.Media.Version -ne 0 -or $video.Track.DurationMovieTicks -ne $e.OldMovie -or $video.Media.Timescale -ne 600 -or $video.Media.DurationTicks -ne $e.OldMedia -or $audio.Track.DurationMovieTicks -ne $e.NewMovie -or $e.NewVideo -gt $e.NewMovie){throw 'PATCH_TRACK_HEADER_GUARD'}
        $ed=One $video.T 'edts';$el=One @(Boxes $f $ed.Data $ed.End) 'elst';$edits=@(EditList $f $el)
        if((Read-At $f $el.Data 1)[0] -ne 0 -or $edits.Count -ne 1 -or $edits[0].SegmentMovieTicks -ne $e.OldMovie -or $edits[0].MediaTimeTicks -ne $e.EditOffset -or $edits[0].RateFixed16 -ne 65536){throw 'PATCH_EDIT_LIST_GUARD'}
        $mi=One $video.D 'minf';$stbl=One @(Boxes $f $mi.Data $mi.End) 'stbl';$st=One @(Boxes $f $stbl.Data $stbl.End) 'stts';$table=TimingTable $f $st
        if($table.Version -ne 0 -or $table.SampleCount -ne $e.Frames -or $table.SumTicks -ne $e.OldMedia -or $table.LastEntries[-1].Count -ne 1 -or $table.LastEntries[-1].Ticks -ne $e.OldLast -or ($e.NewMedia-$e.OldMedia) -ne ($e.NewLast-$e.OldLast) -or ($e.NewMedia-$e.EditOffset)*147 -ne $e.NewVideo){throw 'PATCH_DECODE_TABLE_GUARD'}
        $last=$st.Data+12+8*($table.EntryCount-1)
        $plan=@(
            [pscustomobject]@{Field='mvhd.duration';Offset=[long]($mv.Data+16);Old=[uint64]$e.OldMovie;New=[uint64]$e.NewMovie},
            [pscustomobject]@{Field='video.tkhd.duration';Offset=[long]($video.Tk.Data+20);Old=[uint64]$e.OldMovie;New=[uint64]$e.NewVideo},
            [pscustomobject]@{Field='video.mdhd.duration';Offset=[long]($video.Mh.Data+16);Old=[uint64]$e.OldMedia;New=[uint64]$e.NewMedia},
            [pscustomobject]@{Field='video.elst.segment_duration';Offset=[long]($el.Data+8);Old=[uint64]$e.OldMovie;New=[uint64]$e.NewVideo},
            [pscustomobject]@{Field='video.stts.last_delta';Offset=[long]$last;Old=[uint64]$e.OldLast;New=[uint64]$e.NewLast}
        )
        foreach($p in $plan){if($p.Offset -lt $moov.Data -or $p.Offset+4 -gt $moov.End -or (Number $f $p.Offset 4) -ne $p.Old){throw 'PATCH_FIELD_OFFSET_GUARD'}}
        if(@($plan.Offset|Sort-Object -Unique).Count -ne 5){throw 'PATCH_FIELD_DUPLICATE'}
        return $plan
    }finally{$f.Dispose()}
}
function Normalized-Hash([string]$path,$plan){
    $f=[IO.File]::Open($path,[IO.FileMode]::Open,[IO.FileAccess]::Read,[IO.FileShare]::Read);$h=[Security.Cryptography.SHA256]::Create()
    try{
        $buffer=New-Object byte[] (1MB);[long]$pos=0
        while(($n=$f.Read($buffer,0,$buffer.Length)) -gt 0){
            foreach($p in $plan){
                if($p.Offset -lt $pos+$n -and $p.Offset+4 -gt $pos){
                    $old=U32-Bytes $p.Old
                    for($i=0;$i -lt 4;$i++){$at=$p.Offset+$i;if($at -ge $pos -and $at -lt $pos+$n){$buffer[[int]($at-$pos)]=$old[$i]}}
                }
            }
            $null=$h.TransformBlock($buffer,0,$n,$buffer,0);$pos+=$n
        }
        $null=$h.TransformFinalBlock([byte[]]@(),0,0)
        return [BitConverter]::ToString($h.Hash).Replace('-','').ToLowerInvariant()
    }finally{$h.Dispose();$f.Dispose()}
}
function Repair-Copy([string]$prior,[string]$candidate,$plan,[string]$priorHash){
    if(-not (Find-Child $candidate)){[IO.File]::Copy($prior,$candidate,$false)}
    $fi=Find-Child $candidate;$old=Find-Child $prior
    if(-not $fi -or $fi.PSIsContainer -or ($fi.Attributes -band [IO.FileAttributes]::ReparsePoint) -or $fi.Length -ne $old.Length -or (Normalized-Hash $candidate $plan) -cne $priorHash){throw 'PATCH_COPY_CONTENT_GUARD'}
    $f=[IO.File]::Open($candidate,[IO.FileMode]::Open,[IO.FileAccess]::ReadWrite,[IO.FileShare]::None)
    try{
        foreach($p in $plan){$v=Number $f $p.Offset 4;if($v -ne $p.Old -and $v -ne $p.New){throw 'PATCH_FIELD_CHANGED'}}
        foreach($p in $plan){$b=U32-Bytes $p.New;$f.Position=$p.Offset;$f.Write($b,0,4)}
        $f.Flush($true)
        foreach($p in $plan){if((Number $f $p.Offset 4) -ne $p.New){throw 'PATCH_FIELD_READBACK'}}
    }finally{$f.Dispose()}
    if((Normalized-Hash $candidate $plan) -cne $priorHash){throw 'PATCH_NONHEADER_BYTES_CHANGED'}
    Log 'ONLY_FIVE_HEADER_FIELDS_CHANGED; ALL_OTHER_BYTES_IDENTICAL'
}
function Verify-Repaired($row,[string]$src,[string]$candidate,[string]$ffprobe,$e,$plan){
    $sourceMedia=Source-Media $row $src $ffprobe $false
    $meta=Read-Media $candidate $ffprobe 'VERIFY_REPAIRED_METADATA'
    $writer.WriteLine(('REPAIRED_METADATA='+($meta|ConvertTo-Json -Compress -Depth 7)))
    $v=@($meta.streams|Where-Object{$_.codec_type -eq 'video'});$a=@($meta.streams|Where-Object{$_.codec_type -eq 'audio'})
    if(@($meta.streams).Count -ne 2 -or $v.Count -ne 1 -or $a.Count -ne 1 -or $v[0].codec_name -ne 'h264' -or $v[0].profile -ne 'High' -or $a[0].codec_name -ne 'aac' -or $a[0].profile -ne 'LC' -or $v[0].pix_fmt -notin @('yuv420p','yuvj420p') -or $meta.format.format_name -notmatch '(^|,)mp4(,|$)'){throw 'REPAIR_CODEC_GUARD'}
    $w=[int]$sourceMedia.Video.width;$h=[int]$sourceMedia.Video.height
    if($sourceMedia.Rotation -in @(90,270)){$temp=$w;$w=$h;$h=$temp}
    if([int]$v[0].width -ne $w -or [int]$v[0].height -ne $h -or (Video-Rotation $v[0]) -ne 0 -or $v[0].sample_aspect_ratio -ne '1:1' -or $sourceMedia.Audio.sample_rate -ne $a[0].sample_rate -or $sourceMedia.Audio.channels -ne $a[0].channels){throw 'REPAIR_GEOMETRY_AUDIO_GUARD'}
    $sd=Read-Seconds $sourceMedia.Format.duration;$dur=Read-Seconds $meta.format.duration;$sv=Read-Seconds $sourceMedia.Video.duration;$ov=Read-Seconds $v[0].duration;$sa=Read-Seconds $sourceMedia.Audio.duration;$oa=Read-Seconds $a[0].duration
    $svs=Read-Seconds $sourceMedia.Video.start_time;$ovs=Read-Seconds $v[0].start_time;$sas=Read-Seconds $sourceMedia.Audio.start_time;$oas=Read-Seconds $a[0].start_time
    if($null -eq $sd -or $null -eq $dur -or $null -eq $sv -or $null -eq $ov -or $null -eq $sa -or $null -eq $oa -or $null -eq $svs -or $null -eq $ovs -or $null -eq $sas -or $null -eq $oas -or [Math]::Abs($sd-$dur) -gt 0.5 -or [Math]::Abs($sv-$ov) -gt 0.5 -or [Math]::Abs($sa-$oa) -gt 0.5 -or [Math]::Abs(($svs-$sas)-($ovs-$oas)) -gt 0.1){throw 'REPAIRED_DURATION_OR_SYNC_MISMATCH'}
    if(-not (FastStart $candidate)){throw 'REPAIRED_FASTSTART_GUARD'}
    $atoms=Inspect-Atoms $candidate;$av=@($atoms.Tracks|Where-Object{$_.Handler -ceq 'vide'})
    if($atoms.Movie.DurationTicks -ne $e.NewMovie -or $av.Count -ne 1 -or $av[0].Track.DurationMovieTicks -ne $e.NewVideo -or $av[0].Media.DurationTicks -ne $e.NewMedia -or $av[0].Edits.Count -ne 1 -or $av[0].Edits[0].SegmentMovieTicks -ne $e.NewVideo -or $av[0].DecodeTable.SampleCount -ne $e.Frames -or $av[0].DecodeTable.SumTicks -ne $e.NewMedia -or $av[0].DecodeTable.LastEntries[-1].Ticks -ne $e.NewLast){throw 'REPAIRED_ATOM_GUARD'}
    $p=Presentation $candidate $ffprobe 'REPAIRED'
    if($p.Summary.Frames -ne $e.Frames -or $p.Summary.PTS_SHA256 -cne $e.PTS -or $p.Summary.BestEffort_SHA256 -cne $e.PTS -or $p.Summary.PTS_vs_BestEffortDifferences -ne 0){throw 'REPAIRED_PRESENTATION_CHANGED'}
    $audioRaw=Run-Tool $ffprobe @('-v','error','-protocol_whitelist','file','-select_streams','a:0','-count_packets','-count_frames','-show_entries','stream=nb_read_packets,nb_read_frames','-of','json','-i',$candidate) 86400 'VERIFY_REPAIRED_AUDIO_DECODE'
    $am=$audioRaw|ConvertFrom-Json
    if(@($am.streams).Count -ne 1 -or [string]$am.streams[0].nb_read_frames -notmatch '^[1-9][0-9]*$' -or [string]$am.streams[0].nb_read_packets -notmatch '^[1-9][0-9]*$'){throw 'REPAIRED_AUDIO_DECODE_EMPTY'}
    if((Normalized-Hash $candidate $plan) -cne $e.OutputHash){throw 'REPAIRED_CONTENT_CHANGED'}
    Log ('REPAIRED_VALIDATION=PASS; VIDEO='+$e.Frames+'; AUDIO='+$am.streams[0].nb_read_frames+'; EXACT_PTS_SHA256='+$e.PTS)
    return [pscustomobject]@{Duration=$dur;VideoDuration=$ov;AudioDuration=$oa;VideoFrames=[long]$e.Frames;AudioFrames=[long]$am.streams[0].nb_read_frames;Width=$w;Height=$h;OutputSHA256=(Hash-File $candidate)}
}

try {
    Log ('START='+(Get-Date -Format o)); Log ('PC='+$env:COMPUTERNAME)
    Log 'MODE=R8_CONTAINER_ONLY_REPAIR_3; NO_REENCODE; NO_DELETE_NO_OVERWRITE; CATALOG_PENDING'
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

    $r7Report=Join-Path $downloads 'AZ-VIDEO-TRANSCODE5-R7-20261225-145034-c81305.txt'
    $diagReport=Join-Path $downloads 'AZ-VIDEO-TIMELINE3-20261227-201220-6d073a.txt'
    if((Hash-File $r7Report) -cne 'b81487f4d41e869588434ef8aac3b83f7c2bfceb6807441fb0728a827731e982' -or (Hash-File $diagReport) -cne 'd03f8dc0820a53b3ae468855e943b41987e7392280548a3df01b74e3d8dcbff4'){throw 'R7_DIAG_SHA256_GUARD'}
    $r7=Get-Content -LiteralPath $r7Report -Raw -Encoding UTF8;$diag=Get-Content -LiteralPath $diagReport -Raw -Encoding UTF8
    $placed7=@($r7 -split '\r?\n'|Where-Object{$_.StartsWith('{')}|ForEach-Object{$_|ConvertFrom-Json})
    if($r7 -notmatch '(?m)^SUMMARY=PLACED:2; FAILED:3; EXPECTED:5; PREVIOUSLY_ACCEPTED:64\r?$' -or $placed7.Count -ne 2 -or @($placed7|Where-Object{$_.Status -ceq 'PLACED' -and $_.FastStart -ceq 'YES' -and ($_.Source -ceq $rows[2].Path -or $_.Source -ceq $rows[65].Path)}).Count -ne 2){throw 'R7_ACCEPTED_SCOPE'}
    if($diag -notmatch '(?m)^DIAGNOSTIC_FILES=3/3\r?$' -or @([regex]::Matches($diag,'PRESENTATION_COMPARISON=\{"ExactPresentationMatch":true,')).Count -ne 3){throw 'DIAG_PRESENTATION_SCOPE'}
    $pending=@(38,42,4)
    Log 'R7_DIAG_PASS; SKIP_66; EXACT_THREE_PRESENTATION_MATCHES'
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
    $expect=@{
        38=@{SourceHash='b7f117507a10fce4de5de6a8e2888a1085c007021f6d1f57fd88b55e562bf347';OutputHash='1cf9695daa0c9b32cb335f88f269f4739f316c7920fd135c140d13d60d34d109';PTS='4e99e8a6038988a4759ca423d6fdcf9087d21c6ef2b9dc8a671d3f794ea7c7af';Frames=102688;OldMovie=368625579;NewMovie=366789118;NewVideo=365020551;OldMedia=2458559;NewMedia=2483173;EditOffset=40;OldLast=90;NewLast=24704}
        42=@{SourceHash='b7f117507a10fce4de5de6a8e2888a1085c007021f6d1f57fd88b55e562bf347';OutputHash='b8bc2a68688b7cac79bcce31e030ab3555a382e089f93b327e4cfd256eb252be';PTS='4e99e8a6038988a4759ca423d6fdcf9087d21c6ef2b9dc8a671d3f794ea7c7af';Frames=102688;OldMovie=368625579;NewMovie=366789118;NewVideo=365020551;OldMedia=2458559;NewMedia=2483173;EditOffset=40;OldLast=90;NewLast=24704}
        4=@{SourceHash='70d883d536eac6f4541c30b6264b12f6632cf7f573081e66ad640c2d53559fe2';OutputHash='be76846530a9f21473cbfdca82ca64535a664e2b1056fc34488ee776e1f4bb31';PTS='b3a29ee994c530ccb7acc3479065c5ca923adf3a1853041d1d94f432997f0cd7';Frames=98451;OldMovie=294865683;NewMovie=293740692;NewVideo=291987129;OldMedia=1966685;NewMedia=1986337;EditOffset=30;OldLast=70;NewLast=19722}
    }
    $ok=0;$failed=0
    foreach($i in @(38,42,4)){
        $row=$rows[$i-1];$id=$i.ToString('000');$e=$expect[$i]
        $src=Join-Path $root ([string]$row.Path);$parent=[IO.Path]::GetDirectoryName($src)
        $archiveDir=Join-Path $parent 'оригиналы';$archived=Join-Path $archiveDir ([IO.Path]::GetFileName($src))
        $destRel=$destinations[[string]$row.Path];$dest=Join-Path $root $destRel
        $old=Join-Path $stage ($id+'-transcode-20261225-r6.part')
        $candidate=Join-Path $stage ($id+'-timing-repair-20261228-r8.part')
        $work=$candidate+'.work.json';$receipt=$candidate+'.receipt.json';$placement=$candidate+'.placement.json'
        Log ("FILE={0}/69; SOURCE={1}" -f $i,$row.Path)
        try{
            if([IO.Path]::GetExtension($src) -ine '.mov'){throw 'REPAIR_SCOPE_EXTENSION'}
            Assert-Directory $parent
            $sourceNow=Find-Child $src;$destNow=Find-Child $dest;$archiveNow=$null
            if(Find-Child $archiveDir){Assert-Directory $archiveDir;$archiveNow=Find-Child $archived}
            if($sourceNow -and $archiveNow){throw 'BOTH_SOURCE_AND_ARCHIVE_EXIST'}
            if(-not $sourceNow -and -not $archiveNow){throw 'SOURCE_AND_ARCHIVE_MISSING'}
            if($destNow -and (Find-Child $candidate)){throw 'BOTH_STAGE_AND_DEST_EXIST'}
            $actualSource=$src;if(-not $sourceNow){$actualSource=$archived}
            $null=Source-Guard $row $actualSource
            $srcHash=Hash-File $actualSource
            if($srcHash -cne $e.SourceHash){throw 'DIAG_SOURCE_HASH_CHANGED'}
            $oldInfo=Find-Child $old
            if(-not $oldInfo -or $oldInfo.PSIsContainer -or ($oldInfo.Attributes -band [IO.FileAttributes]::ReparsePoint) -or (Hash-File $old) -cne $e.OutputHash){throw 'DIAG_OUTPUT_HASH_CHANGED'}
            $patches=@(RepairPlan $old $e)
            $writer.WriteLine(('EXACT_PATCH_PLAN='+($patches|ConvertTo-Json -Compress -Depth 4)))
            $r=$null
            if(Test-Path -LiteralPath $receipt -PathType Leaf){$r=[IO.File]::ReadAllText($receipt)|ConvertFrom-Json}
            if(Test-Path -LiteralPath $work -PathType Leaf){
                $j=[IO.File]::ReadAllText($work)|ConvertFrom-Json
                if($j.InventorySHA256 -cne $inventorySha -or $j.Source -cne $row.Path -or $j.SourceSHA256 -cne $srcHash -or $j.PriorOutputSHA256 -cne $e.OutputHash -or $j.Method -cne 'R8_HEADER_REPAIR_5_U32'){throw 'REPAIR_WORK_MISMATCH'}
            }elseif($destNow -or (Find-Child $candidate) -or $r -or (Test-Path -LiteralPath $placement)){throw 'REPAIR_EXISTING_WITHOUT_WORK'}
            if(Test-Path -LiteralPath $placement -PathType Leaf){
                $j=[IO.File]::ReadAllText($placement)|ConvertFrom-Json
                if(-not $r -or $j.InventorySHA256 -cne $inventorySha -or $j.Source -cne $row.Path -or $j.Destination -cne $destRel -or $j.Archive -cne $archived.Substring($root.Length+1) -or $j.ReceiptHash -cne (Hash-File $receipt)){throw 'REPAIR_PLACEMENT_MISMATCH'}
            }elseif($destNow -or -not $sourceNow){throw 'PLACED_WITHOUT_REPAIR_JOURNAL'}
            if(-not $destNow){
                if(-not $sourceNow -or $archiveNow){throw 'SOURCE_MISSING_BEFORE_REPAIR'}
                if(-not $r){
                    if(-not (Test-Path -LiteralPath $work -PathType Leaf)){Write-NewJson $work ([pscustomobject]@{InventorySHA256=$inventorySha;Source=$row.Path;SourceSHA256=$srcHash;PriorOutputSHA256=$e.OutputHash;Method='R8_HEADER_REPAIR_5_U32'})}
                    Repair-Copy $old $candidate $patches $e.OutputHash
                    $fi=Find-Child $candidate;$length=$fi.Length;$mtime=$fi.LastWriteTimeUtc.Ticks
                    $verified=Verify-Repaired $row $src $candidate $ffprobe $e $patches
                    $fi=Find-Child $candidate
                    if(-not $fi -or $fi.Length -ne $length -or $fi.LastWriteTimeUtc.Ticks -ne $mtime){throw 'REPAIR_CANDIDATE_CHANGED'}
                    $null=Source-Guard $row
                    if((Hash-File $src) -cne $srcHash){throw 'SOURCE_CONTENT_CHANGED'}
                    $r=[pscustomobject]@{InventorySHA256=$inventorySha;Source=$row.Path;SourceBytes=[long]$row.Bytes;SourceModified=$row.Modified;SourceSHA256=$srcHash;OutputBytes=$length;OutputMtimeUtcTicks=$mtime;OutputSHA256=$verified.OutputSHA256;Encoding=$encoding;ContainerRepair='R8_HEADER_REPAIR_5_U32';PriorOutputSHA256=$e.OutputHash;PresentationSHA256=$e.PTS;Duration=$verified.Duration;VideoDuration=$verified.VideoDuration;AudioDuration=$verified.AudioDuration;VideoFrames=$verified.VideoFrames;AudioFrames=$verified.AudioFrames;Width=$verified.Width;Height=$verified.Height;FastStart='YES';Status='PASS'}
                    Write-NewJson $receipt $r
                }
                if($r.ContainerRepair -cne 'R8_HEADER_REPAIR_5_U32' -or $r.PriorOutputSHA256 -cne $e.OutputHash -or $r.PresentationSHA256 -cne $e.PTS){throw 'REPAIR_RECEIPT_EVIDENCE_GUARD'}
                Receipt-Guard $r $row $srcHash (Find-Child $candidate) $candidate
                if(-not (Find-Child $archiveDir)){$null=New-Item -ItemType Directory -Path $archiveDir -ErrorAction Stop}
                Assert-Directory $archiveDir
                if((Find-Child $archived) -or (Find-Child $dest)){throw 'PLACEMENT_COLLISION'}
                if(-not (Test-Path -LiteralPath $placement)){Write-NewJson $placement ([pscustomobject]@{InventorySHA256=$inventorySha;Source=$row.Path;Destination=$destRel;Archive=$archived.Substring($root.Length+1);ReceiptHash=(Hash-File $receipt)})}
                Move-NoReplace $candidate $dest
            }
            if($r.ContainerRepair -cne 'R8_HEADER_REPAIR_5_U32' -or $r.PriorOutputSHA256 -cne $e.OutputHash -or $r.PresentationSHA256 -cne $e.PTS){throw 'REPAIR_RECEIPT_EVIDENCE_GUARD'}
            Receipt-Guard $r $row $srcHash (Find-Child $dest) $dest
            if($sourceNow){
                $null=Source-Guard $row
                if((Hash-File $src) -cne $srcHash){throw 'SOURCE_CHANGED_BEFORE_ARCHIVE'}
                if(-not (Find-Child $archiveDir)){$null=New-Item -ItemType Directory -Path $archiveDir -ErrorAction Stop}
                Assert-Directory $archiveDir
                if(Find-Child $archived){throw 'ARCHIVE_COLLISION'}
                Move-NoReplace $src $archived
            }
            $null=Source-Guard $row $archived
            if(Find-Child $src){throw 'SOURCE_STILL_PRESENT_AFTER_RENAME'}
            $record=[pscustomobject]@{InventorySHA256=$inventorySha;Source=$row.Path;Archive=$archived.Substring($root.Length+1);Destination=$destRel;SourceBytes=[long]$row.Bytes;SourceModified=$row.Modified;SourceSHA256=$srcHash;OutputBytes=[long]$r.OutputBytes;OutputMtimeUtcTicks=[long]$r.OutputMtimeUtcTicks;OutputSHA256=$r.OutputSHA256;Encoding=$encoding;ContainerRepair=$r.ContainerRepair;PriorOutputSHA256=$r.PriorOutputSHA256;PresentationSHA256=$r.PresentationSHA256;Duration=$r.Duration;VideoDuration=$r.VideoDuration;AudioDuration=$r.AudioDuration;VideoFrames=$r.VideoFrames;AudioFrames=$r.AudioFrames;FastStart='YES';Status='PLACED'}
            $writer.WriteLine(($record|ConvertTo-Json -Compress));$ok++;Log ('PLACED='+$destRel)
        }catch{
            $failed++;Log ('FAILED='+$id+'; REASON='+$_.Exception.Message);if(Test-Path -LiteralPath $candidate){Log ('PARTIAL_RETAINED='+[IO.Path]::GetFileName($candidate))}
            Log 'NO_DELETE; EXISTING_FILES_RETAINED'
        }
    }
    Log ("SUMMARY=PLACED:{0}; FAILED:{1}; EXPECTED:3; PREVIOUSLY_ACCEPTED:66" -f $ok,$failed)
    if($ok -eq 3 -and $failed -eq 0){Log 'REMUX69=PASS'}else{Log 'REMUX69=PARTIAL'}
    Log 'NO_REENCODE; NO_SOURCE_DELETE; NO_OVERWRITE; CATALOG_PENDING'
}catch{Log ('STOP='+$_.Exception.Message)}
finally{
    if($lock){$lock.Dispose()}
    $writer.Dispose()
    if((Get-Item -LiteralPath $report).Length -gt 0){Start-Process explorer.exe -ArgumentList ('/select,"'+$report+'"')}
}
