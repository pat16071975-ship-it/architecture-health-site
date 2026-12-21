# AZ BAZE: read-only local video compatibility inventory. Windows PowerShell 5.1.
$ErrorActionPreference = 'Stop'
$root = '\\192.168.0.233\обучение'
$downloads = [Environment]::ExpandEnvironmentVariables((Get-ItemPropertyValue -LiteralPath 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders' -Name '{374DE290-123F-4565-9164-39C4925E467B}'))
if (-not (Test-Path -LiteralPath $downloads -PathType Container)) { throw 'DOWNLOADS_NOT_FOUND' }
$report = Join-Path $downloads ('AZ-VIDEO-COMPAT-' + (Get-Date -Format yyyyMMdd-HHmmss) + '-' + [Guid]::NewGuid().ToString('N').Substring(0,6) + '.txt')
$writer = [IO.StreamWriter]::new($report,$false,[Text.UTF8Encoding]::new($true))
$writer.AutoFlush = $true
$temp = $null
function Log([string]$line) { $writer.WriteLine($line); Write-Host $line }
function Probe([string]$exe, [string]$path) {
    $psi = New-Object Diagnostics.ProcessStartInfo
    $psi.FileName = $exe
    $psi.Arguments = '-v error -protocol_whitelist file -show_entries format=format_name,duration:stream=codec_type,codec_name,pix_fmt,profile,width,height,channels:stream_disposition=attached_pic -of json -i "' + $path + '"'
    $psi.UseShellExecute = $false
    $psi.CreateNoWindow = $true
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $p = New-Object Diagnostics.Process
    $p.StartInfo = $psi
    try {
        if (-not $p.Start()) { throw 'PROBE_START_FAILED' }
        $stdout = $p.StandardOutput.ReadToEndAsync()
        $stderr = $p.StandardError.ReadToEndAsync()
        if (-not $p.WaitForExit(30000)) {
            try { $p.Kill(); $p.WaitForExit() } catch {}
            throw 'PROBE_TIMEOUT'
        }
        if ($p.ExitCode -ne 0) { throw ('PROBE_EXIT_' + $p.ExitCode) }
        return ($stdout.GetAwaiter().GetResult() | ConvertFrom-Json)
    } finally { $p.Dispose() }
}
function Read-BE([byte[]]$b) {
    [uint64]$n=0
    foreach($v in $b) { $n = [uint64]($n*256 + $v) }
    return $n
}
function FastStart([string]$path) {
    $fs=$null
    try {
        $fs=[IO.File]::Open($path,[IO.FileMode]::Open,[IO.FileAccess]::Read,[IO.FileShare]::ReadWrite)
        $h=New-Object byte[] 8
        for($i=0;$i -lt 256 -and $fs.Position+8 -le $fs.Length;$i++) {
            $start=$fs.Position
            if($fs.Read($h,0,8) -ne 8) { return 'UNKNOWN' }
            $sz=Read-BE ([byte[]]$h[0..3])
            $kind=[Text.Encoding]::ASCII.GetString($h,4,4)
            $header=8
            if($sz -eq 1){ if($fs.Read($h,0,8) -ne 8){return 'UNKNOWN'}; $sz=Read-BE $h; $header=16 }
            if($sz -eq 0){$sz=[uint64]($fs.Length-$start)}
            if($sz -lt $header -or $sz -gt ($fs.Length-$start)){return 'UNKNOWN'}
            if($kind -eq 'moov'){return 'YES'}
            if($kind -eq 'mdat'){return 'NO'}
            $fs.Position=$start+[long]$sz
        }
        return 'UNKNOWN'
    } catch { return 'UNKNOWN' }
    finally { if($fs){$fs.Dispose()} }
}
try {
    Log ('START=' + (Get-Date -Format o))
    Log ('PC=' + $env:COMPUTERNAME)
    Log 'QNAP_READ_ONLY=YES; NO_CONVERSION; NO_SYSTEM_INSTALL'
    if (-not [Environment]::Is64BitOperatingSystem) { throw 'WINDOWS_X64_REQUIRED' }
    if (-not (Test-Path -LiteralPath $root -PathType Container)) { throw 'QNAP_NOT_ACCESSIBLE' }
    $toolDir=Join-Path $env:LOCALAPPDATA 'AZ-BAZE\ffprobe-9.1'
    $exe=Join-Path $toolDir 'ffprobe.exe'
    $receipt=Join-Path $toolDir 'ffprobe.sha256'
    $archiveSha='b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd'
    if(Test-Path -LiteralPath $exe -PathType Leaf) {
        if(-not (Test-Path -LiteralPath $receipt -PathType Leaf)){throw 'EXISTING_TOOL_UNVERIFIED'}
        $saved=(Get-Content -LiteralPath $receipt -Raw).Trim()
        if((Get-FileHash -LiteralPath $exe -Algorithm SHA256).Hash -ine $saved){throw 'EXISTING_TOOL_HASH_MISMATCH'}
        Log 'PORTABLE_TOOL=REUSED_HASH_VERIFIED'
    } else {
        $temp=Join-Path ([IO.Path]::GetTempPath()) ('az-ffprobe-'+[Guid]::NewGuid().ToString('N'))
        $null=New-Item -ItemType Directory -Path $temp
        $zip=Join-Path $temp 'ffmpeg-9.1-essentials.zip'
        Log 'DOWNLOAD_FFMPEG_9.1_ESSENTIALS=START (113 MB)'
        [Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12
        $oldProgress=$ProgressPreference
        try {
            $ProgressPreference='SilentlyContinue'
            try {
                Invoke-WebRequest -UseBasicParsing -Uri 'https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip' -OutFile $zip -TimeoutSec 600
            } catch {
                Log 'DOWNLOAD_MIRROR=GITHUB'
                Invoke-WebRequest -UseBasicParsing -Uri 'https://github.com/GyanD/codexffmpeg/releases/download/9.1/ffmpeg-9.1-essentials_build.zip' -OutFile $zip -TimeoutSec 600
            }
        } finally { $ProgressPreference=$oldProgress }
        if((Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash -ine $archiveSha){throw 'ARCHIVE_SHA256_MISMATCH'}
        Log 'ARCHIVE_SHA256=PASS'
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        $arc=[IO.Compression.ZipFile]::OpenRead($zip)
        try {
            $entry=@($arc.Entries | Where-Object {$_.FullName -match '^[^/]+/bin/ffprobe\.exe$'})
            if($entry.Count -ne 1){throw 'FFPROBE_ZIP_LAYOUT'}
            $null=New-Item -ItemType Directory -Path $toolDir -Force
            [IO.Compression.ZipFileExtensions]::ExtractToFile($entry[0],$exe,$false)
        } finally {$arc.Dispose()}
        (Get-FileHash -LiteralPath $exe -Algorithm SHA256).Hash | Set-Content -LiteralPath $receipt -Encoding ascii
        Log 'PORTABLE_TOOL=EXTRACTED'
    }
    Log 'ENUMERATION=START'
    $stack=New-Object 'System.Collections.Generic.Stack[string]'
    $stack.Push($root)
    $files=New-Object 'System.Collections.Generic.List[object]'
    $scanErrors=0; $clinicalExcluded=0; $wilsonSkipped=0
    $wilson='Стоматология и миотерапия\Функциональная стоматология и ортодонтия\Wilson Aragao RFA\ПРодвинутый курс РФА 2023\27.09.2023'
    $nDir=0
    while($stack.Count -gt 0) {
        $dir=$stack.Pop(); $nDir++
        if($nDir%100 -eq 0){ Write-Host ("Folders: {0}; video files: {1}" -f $nDir,$files.Count) }
        try {
            $items=@(Get-ChildItem -LiteralPath $dir -Force -ErrorAction Stop)
            foreach($x in $items) {
                if($x.Name -like '._*' -or ($x.Attributes -band [IO.FileAttributes]::ReparsePoint)){continue}
                if($x.PSIsContainer){
                    if($x.Name -in @('@Recycle','@Recently-Snapshot') -or ($dir -eq $root -and $x.Name -eq 'Скляров')){continue}
                    if($x.Name -eq 'Зуботехническое обучение'){$clinicalExcluded++;continue}
                    $stack.Push($x.FullName);continue
                }
                if($x.Extension -notin @('.mp4','.mov','.avi','.mkv','.mpeg','.mts')){continue}
                $rel=$x.FullName.Substring($root.Length+1)
                if($x.Extension -ieq '.mov' -and (Split-Path -Parent $rel) -ieq $wilson -and $x.BaseName -match '^27\.09\.2023 [1-4] часть$'){
                    $paired=@($items|Where-Object{ -not $_.PSIsContainer -and $_.Name -ieq ($x.BaseName+'.mp4') -and $_.Length -gt 0})
                    if($paired.Count -eq 1){$wilsonSkipped++;continue}
                }
                $files.Add($x)
            }
        } catch { $scanErrors++; $writer.WriteLine('SCAN_ERROR_TYPE='+$_.Exception.GetType().Name) }
    }
    Log ("VIDEO_TO_PROBE={0}; SCAN_ERRORS={1}; CLINICAL_SUBTREES_EXCLUDED={2}; WILSON_OLD_MOV_SKIPPED={3}" -f $files.Count,$scanErrors,$clinicalExcluded,$wilsonSkipped)
    $counts=[ordered]@{COMPATIBLE=0;REMUX=0;AUDIO_ONLY=0;VIDEO_TRANSCODE=0;UNKNOWN=0}
    $n=0
    foreach($x in ($files | Sort-Object FullName)) {
        $n++; $rel=$x.FullName.Substring($root.Length+1)
        $row=[ordered]@{Path=$rel;Bytes=$x.Length;Modified=$x.LastWriteTime.ToString('yyyy-MM-dd HH:mm:ss');Category='UNKNOWN';Container='';Video='';Pixel='';Profile='';Width=0;Height=0;Audio='';AudioTracks=0;VideoTracks=0;Duration=0;FastStart='NA';Error=''}
        try {
            $meta=Probe $exe $x.FullName
            $videos=@($meta.streams | Where-Object {$_.codec_type -eq 'video' -and $_.disposition.attached_pic -ne 1})
            $audios=@($meta.streams | Where-Object {$_.codec_type -eq 'audio'})
            $row.VideoTracks=$videos.Count; $row.AudioTracks=$audios.Count
            $row.Container=[string]$meta.format.format_name; $row.Duration=[string]$meta.format.duration
            if($videos.Count -eq 0){throw 'VIDEO_STREAM_ABSENT'}
            $v=$videos[0];$row.Video=[string]$v.codec_name; $row.Pixel=[string]$v.pix_fmt; $row.Profile=[string]$v.profile; $row.Width=$v.width; $row.Height=$v.height
            $row.Audio=($audios | ForEach-Object {$_.codec_name}) -join ','
            if(-not $row.Video -or -not $row.Pixel -or ($audios.Count -gt 0 -and -not $audios[0].codec_name)){throw 'CODEC_METADATA_INCOMPLETE'}
            $videoOk=($row.Video -eq 'h264' -and $row.Pixel -in @('yuv420p','yuvj420p'))
            $audioOk=($audios.Count -eq 0 -or $audios[0].codec_name -in @('aac','mp3'))
            $isMp4=$x.Extension -ieq '.mp4'
            if($isMp4){$row.FastStart=FastStart $x.FullName}
            if(-not $videoOk){$row.Category='VIDEO_TRANSCODE'}
            elseif(-not $audioOk){$row.Category='AUDIO_ONLY'}
            elseif(-not $isMp4){$row.Category='REMUX'}
            else{$row.Category='COMPATIBLE'}
        } catch {
            $row.Category='UNKNOWN'
            $m=$_.Exception.Message
            if($m -match '^(PROBE_[A-Z_0-9]+|VIDEO_STREAM_ABSENT|CODEC_METADATA_INCOMPLETE)$'){$row.Error=$m}else{$row.Error=$_.Exception.GetType().Name}
        }
        $counts[$row.Category]=[int]$counts[$row.Category]+1
        $writer.WriteLine(([pscustomobject]$row | ConvertTo-Json -Compress))
        if($n%20 -eq 0 -or $n -eq $files.Count){Log ("PROGRESS={0}/{1}" -f $n,$files.Count)}
    }
    Log ('SUMMARY='+($counts|ConvertTo-Json -Compress))
    Log ("SCANNED={0}; UNCLASSIFIED={1}" -f $n,$counts.UNKNOWN)
    if($scanErrors -eq 0 -and $n -eq $files.Count -and $n -gt 0){Log 'INVENTORY=PASS_WITH_DECLARED_EXCLUSIONS'}else{Log 'INVENTORY=PARTIAL'}
    Log 'QNAP_WRITES=NONE; CONVERSION=NONE'
} catch { Log ('STOP='+$_.Exception.Message) }
finally {
    if($temp -and (Test-Path -LiteralPath $temp)){Remove-Item -LiteralPath $temp -Recurse -Force -ErrorAction SilentlyContinue}
    $writer.Dispose()
    if((Get-Item -LiteralPath $report).Length -gt 0){Start-Process explorer.exe -ArgumentList ('/select,"'+$report+'"')}
}
