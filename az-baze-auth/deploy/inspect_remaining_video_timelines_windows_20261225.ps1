# AZ BAZE / EX-18-5: read-only presentation timeline and container diagnostics for exactly three remaining MOV.
$ErrorActionPreference='Stop'
$root='\\192.168.0.233\обучение'
$stage=Join-Path $root '._AZ-WEB-STAGING-20261221-REMUX69'
$inventorySha='412e7e8615bb38e30f04f5f72b574fc25db8d0c7c0c9f7029efebe1f5eb22a8b'
$priorSha='64f634291f8933f8660254718455b9e2d9eea90b1ec321d55f05f92a0d1c3375'
$downloads=[Environment]::ExpandEnvironmentVariables((Get-ItemPropertyValue -LiteralPath 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders' -Name '{374DE290-123F-4565-9164-39C4925E467B}'))
if(-not (Test-Path -LiteralPath $downloads -PathType Container)){throw 'DOWNLOADS_NOT_FOUND'}
$report=Join-Path $downloads ('AZ-VIDEO-TIMELINE3-'+(Get-Date -Format yyyyMMdd-HHmmss)+'-'+[Guid]::NewGuid().ToString('N').Substring(0,6)+'.txt')
$writer=[IO.StreamWriter]::new($report,$false,[Text.UTF8Encoding]::new($true))
$writer.AutoFlush=$true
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

function Hash-File([string]$path){return (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLowerInvariant()}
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
try{
    Log ('START='+(Get-Date -Format o));Log ('PC='+$env:COMPUTERNAME);Log 'MODE=READ_ONLY; NO_ENCODING; NO_MOVE; NO_CATALOG'
    if($env:COMPUTERNAME -ine 'EX-18-5'){throw 'WRONG_PC'}
    $prior=Join-Path $downloads 'AZ-VIDEO-TRANSCODE5-R7-20261225-145034-c81305.txt'
    if(-not (Test-Path -LiteralPath $prior -PathType Leaf) -or (Hash-File $prior) -cne 'b81487f4d41e869588434ef8aac3b83f7c2bfceb6807441fb0728a827731e982'){throw 'R7_REPORT_SHA256_GUARD'}
    $text=Get-Content -LiteralPath $prior -Raw -Encoding UTF8
    if($text -notmatch '(?m)^SUMMARY=PLACED:2; FAILED:3; EXPECTED:5; PREVIOUSLY_ACCEPTED:64\r?$'){throw 'R7_REPORT_SCOPE'}
    $toolDir=Join-Path $env:LOCALAPPDATA 'AZ-BAZE\ffprobe-9.1';$ffprobe=Join-Path $toolDir 'ffprobe.exe';$probeReceipt=Join-Path $toolDir 'ffprobe.sha256'
    if(-not (Test-Path -LiteralPath $ffprobe -PathType Leaf) -or -not (Test-Path -LiteralPath $probeReceipt -PathType Leaf) -or (Hash-File $ffprobe) -ine (Get-Content -LiteralPath $probeReceipt -Raw).Trim()){throw 'FFPROBE_RECEIPT_GUARD'}
    $hashes=@{4='70d883d536eac6f4541c30b6264b12f6632cf7f573081e66ad640c2d53559fe2';38='b7f117507a10fce4de5de6a8e2888a1085c007021f6d1f57fd88b55e562bf347';42='b7f117507a10fce4de5de6a8e2888a1085c007021f6d1f57fd88b55e562bf347'}
    $cache=@{};$checked=0
    foreach($id in @(38,42,4)){
        $n=$id.ToString('000')
        Log ('FILE='+$n)
        try{
            $m=[regex]::Matches($text,('(?m)^FILE='+$id+'/69; SOURCE=([^\r\n]+)\r?$'))
            if($m.Count -ne 1){throw 'R7_SOURCE_PATH_SCOPE'}
            $rel=$m[0].Groups[1].Value
            if([IO.Path]::IsPathRooted($rel) -or $rel -match '(^|\\)\.\.?(\\|$)' -or [IO.Path]::GetExtension($rel) -ine '.mov'){throw 'SOURCE_PATH_GUARD'}
            $src=Join-Path $root $rel;$out=Join-Path $stage ($n+'-transcode-20261225-r6.part')
            Log ('SOURCE='+$rel)
            if(-not (Test-Path -LiteralPath $src -PathType Leaf) -or -not (Test-Path -LiteralPath $out -PathType Leaf)){throw 'SOURCE_OR_RETAINED_PART_MISSING'}
            $sh=Hash-File $src;$oh=Hash-File $out
            if($sh -cne $hashes[$id]){throw 'SOURCE_HASH_CHANGED'}
            Log ('SOURCE_SHA256='+$sh);Log ('OUTPUT_SHA256='+$oh)
            $key=$sh+':'+$oh
            if($cache.ContainsKey($key)){Log ('IDENTICAL_INPUT_OUTPUT_PAIR='+$cache[$key]);Log 'RESULT=REUSED_EXACT_PAIR';$checked++;continue}
            $sa=Inspect-Atoms $src;$oa=Inspect-Atoms $out
            Log ('SOURCE_ATOMS='+($sa|ConvertTo-Json -Compress -Depth 10));Log ('OUTPUT_ATOMS='+($oa|ConvertTo-Json -Compress -Depth 10))
            $sp=Presentation $src $ffprobe 'SOURCE';$op=Presentation $out $ffprobe 'OUTPUT'
            $mismatches=[System.Collections.Generic.List[object]]::new();[long]$count=0;[long]$max=0
            $limit=[Math]::Min($sp.PTS.Count,$op.PTS.Count)
            for($i=0;$i -lt $limit;$i++){
                $diff=[Math]::Abs($sp.PTS[$i]-$op.PTS[$i])
                if($diff -ne 0){$count++;if($diff -gt $max){$max=$diff};if($mismatches.Count -lt 10){$mismatches.Add([pscustomobject]@{Frame=$i+1;Source=$sp.PTS[$i];Output=$op.PTS[$i]})}}
            }
            $match=($sp.Summary.Frames -eq $op.Summary.Frames -and $count -eq 0 -and $sp.Summary.BestEffort_SHA256 -ceq $op.Summary.BestEffort_SHA256)
            $result=[pscustomobject]@{ExactPresentationMatch=$match;SourceFrames=$sp.Summary.Frames;OutputFrames=$op.Summary.Frames;PTSPositionMismatches=$count;MaxDifferenceTicks=$max;FirstDifferences=@($mismatches.ToArray())}
            Log ('PRESENTATION_COMPARISON='+($result|ConvertTo-Json -Compress -Depth 5))
            if((Hash-File $src) -cne $sh -or (Hash-File $out) -cne $oh){throw 'FILE_CHANGED_DURING_DIAGNOSTIC'}
            $cache[$key]=$n;Log 'RESULT=DIAGNOSTIC_COMPLETE_NOT_ACCEPTED';$checked++
        }catch{Log ('FAILED='+$n+'; REASON='+$_.Exception.Message)}
    }
    Log ('DIAGNOSTIC_FILES='+$checked+'/3');Log 'READ_ONLY=PASS; NO_ENCODE; NO_SOURCE_MOVE; NO_CATALOG_WRITE'
}catch{Log ('STOP='+$_.Exception.Message)}
finally{$writer.Dispose();Start-Process explorer.exe -ArgumentList ('/select,"'+$report+'"')}
