[CmdletBinding(DefaultParameterSetName='Install')]
param(
    [Parameter(ParameterSetName='Install')][string]$B1 = '',
    [Parameter(ParameterSetName='Install')][string]$Station = '',
    [Parameter(ParameterSetName='Install')][string]$CaHash = '',
    [Parameter(Mandatory, ParameterSetName='Remove')][switch]$Remove,
    [Parameter(Mandatory, ParameterSetName='Run')][switch]$Run
)
$ErrorActionPreference = 'Stop'
$root = Join-Path $env:LOCALAPPDATA 'B1-Home\Terminal'
$launcher = Join-Path $root 'terminal.ps1'
$address = Join-Path $root 'address.txt'
$identity = Join-Path $root 'station.txt'
$screen = Join-Path $root 'search.html'
$link = Join-Path ([Environment]::GetFolderPath('Startup')) 'JARVIS Terminal.lnk'
if ($Remove) {
    if (Test-Path -LiteralPath $link) { Remove-Item -LiteralPath $link }
    Write-Output 'Autostart entfernt. Kopplung bei Bedarf am B1 widerrufen.'
    return
}
function Test-PrivateIPv4([string]$Value) {
    $ip = $null
    return [Net.IPAddress]::TryParse($Value,[ref]$ip) -and $ip.ToString() -ceq $Value -and
        $Value -cmatch '^(10\.|192\.168\.|172\.(1[6-9]|2[0-9]|3[01])\.)[0-9.]+$'
}
if ($Run) {
    $B1 = ([string](Get-Content -LiteralPath $address -Raw)).Trim()
    $Station = ([string](Get-Content -LiteralPath $identity -Raw)).Trim()
}
if (($B1 -and !(Test-PrivateIPv4 $B1)) -or ($Station -and $Station -cnotmatch '^jarvis-[a-f0-9]{16}\.local\z')) {
    throw 'Private IPv4-Adresse oder lokaler JARVIS-Name erforderlich'
}
if (!$CaHash -and (Test-Path -LiteralPath (Join-Path $PSScriptRoot 'ca.crt'))) {
    throw 'Bitte Installieren.cmd aus dem Paket verwenden.'
}
if ($CaHash) {
    if ($CaHash -cnotmatch '^[a-f0-9]{64}\z' -or $Station -cne ('jarvis-' + $CaHash.Substring(0,16) + '.local')) {
        throw 'Falsche Terminal-CA'
    }
    $runtime = Get-Command py.exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if (!$runtime) { $runtime = Get-Command python.exe -CommandType Application | Select-Object -First 1 }
    $python = & $runtime.Source -I -B -c "import sys; print(sys.executable)"
    if ($LASTEXITCODE -ne 0 -or !$python) { throw 'Python 3 erforderlich. Siehe Anleitung.md.' }
    $gui = Join-Path (Split-Path -Parent $python) 'pythonw.exe'
    if (!(Test-Path -LiteralPath $gui -PathType Leaf)) { throw 'pythonw.exe fehlt' }
    $sites = Join-Path $root 'sites'
    & $python -I -B (Join-Path $PSScriptRoot 'room.py') --install $sites $Station $CaHash
    if ($LASTEXITCODE -ne 0) { throw 'Installation abgebrochen. Siehe Anleitung.md.' }
    $program = Join-Path (Join-Path $sites $CaHash) 'room.py'
    $shell = New-Object -ComObject WScript.Shell
    $menu = Join-Path ([Environment]::GetFolderPath('Programs')) 'JARVIS Terminal.lnk'
    foreach ($path in @($link, $menu)) {
        $shortcut = $shell.CreateShortcut($path)
        $shortcut.TargetPath = $gui
        $shortcut.Arguments = '-I -B "' + $program + '" --run ' + $CaHash
        $shortcut.Save()
    }
    Write-Output 'JARVIS mit lokaler Terminal-CA im Startmenue und Autostart eingerichtet.'
    return
}
if (!$Run -and (Test-Path -LiteralPath (Join-Path $root 'sites'))) {
    throw 'Bereits an B1 gebunden. Bitte ein Paket mit Terminal-CA verwenden.'
}
$paths = @(
    "$env:ProgramFiles\Google\Chrome\Application\chrome.exe",
    "$env:LOCALAPPDATA\Google\Chrome\Application\chrome.exe",
    "${env:ProgramFiles(x86)}\Google\Chrome\Application\chrome.exe",
    "$env:ProgramFiles\Chromium\Application\chrome.exe"
)
$browser = $paths | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
if (!$browser) { throw 'Chrome oder Chromium fehlt. Alternativ die Web-App in Edge installieren.' }
if (!$Run) {
    New-Item -ItemType Directory -Force -Path $root | Out-Null
    Copy-Item -LiteralPath $PSCommandPath -Destination $launcher -Force
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'search.html') -Destination $screen -Force
    Set-Content -LiteralPath $identity -Value $Station -Encoding ASCII
    Set-Content -LiteralPath $address -Value $B1 -Encoding ASCII
    $shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut($link)
    $shortcut.TargetPath = (Get-Process -Id $PID).Path
    $shortcut.Arguments = '-NoProfile -NonInteractive -WindowStyle Hidden -File "' + $launcher + '" -Run'
    $shortcut.IconLocation = "$browser,0"
    $shortcut.Save()
    Write-Output "Autostart eingerichtet. Sofort starten mit $link"
    return
}
# Legacy unicast replies to one DNS-SD PTR question. Only the constrained
# instance label is used, never a URL, port or TXT value from the network.
function Read-JarvisReply([byte[]]$Packet, [byte[]]$Query) {
    if ($Packet.Length -lt $Query.Length -or $Packet.Length -gt 8192 -or
        $Packet[0] -ne $Query[0] -or $Packet[1] -ne $Query[1] -or
        ($Packet[2] -band 128) -eq 0 -or ($Packet[3] -band 15) -ne 0 -or
        $Packet[4] -ne 0 -or $Packet[5] -ne 1) { return }
    for ($i=12; $i -lt $Query.Length; $i++) {
        if ($Packet[$i] -ne $Query[$i]) { return }
    }
    $i=$Query.Length
    $count=[Math]::Min(32,256*$Packet[6]+$Packet[7])
    for ($r=0; $r -lt $count; $r++) {
        while ($i -lt $Packet.Length) {
            $length=[int]$Packet[$i]; $i++
            if ($length -ge 192) { $i++; break }
            if ($length -eq 0) { break }
            if ($length -gt 63) { return }
            $i+=$length
        }
        if ($i+10 -gt $Packet.Length) { return }
        $type=256*$Packet[$i]+$Packet[$i+1]
        $size=256*$Packet[$i+8]+$Packet[$i+9]
        $i+=10
        if ($i+$size -gt $Packet.Length) { return }
        if ($type -eq 12 -and $size -ge 25 -and $Packet[$i] -eq 23) {
            $label=[Text.Encoding]::ASCII.GetString($Packet,$i+1,23)
            if ($label -cmatch '^jarvis-[0-9a-f]{16}$') { "$label.local" }
        }
        $i+=$size
    }
}
function Find-Jarvis {
    $udp=[Net.Sockets.UdpClient]::new(0)
    try {
        $udp.Ttl=255
        $udp.Client.ReceiveTimeout=400
        $id=Get-Random -Minimum 1 -Maximum 65536
        [byte[]]$query=@(($id -shr 8),($id -band 255),0,0,0,1,0,0,0,0,0,0)
        foreach ($part in '_b1-jarvis','_tcp','local') {
            $query+=[byte]$part.Length
            $query+=[Text.Encoding]::ASCII.GetBytes($part)
        }
        $query+=@(0,0,12,0,1)
        $null=$udp.Send($query,$query.Length,'224.0.0.251',5353)
        $peer=[Net.IPEndPoint]::new([Net.IPAddress]::Any,0)
        $clock=[Diagnostics.Stopwatch]::StartNew()
        while ($clock.ElapsedMilliseconds -lt 1800) {
            try { $packet=$udp.Receive([ref]$peer) }
            catch [Net.Sockets.SocketException] { continue }
            if ($peer.Port -eq 5353 -and (Test-PrivateIPv4 $peer.Address.ToString())) {
                Read-JarvisReply $packet $query
            }
        }
    } catch [Net.Sockets.SocketException] {
        # OS name resolution and manual entry remain available.
    } finally { $udp.Dispose() }
}
$target=if ($Station) { $Station } else { $B1 }
$routes=Join-Path $root 'routes.js'
function Write-Routes([string[]]$Names) {
    $json=ConvertTo-Json -Compress -InputObject @($target,$B1,@($Names))
    [IO.File]::WriteAllText($routes, "stations.apply(null,$json);")
}
Write-Routes @()
$window=Start-Process -PassThru -FilePath $browser -ArgumentList @(
    "--user-data-dir=`"$root\profile`"", '--no-first-run', '--no-default-browser-check',
    '--disable-sync', '--disable-background-networking', '--kiosk', ([Uri]$screen).AbsoluteUri
)
while (!$window.HasExited) {
    $names=@(Find-Jarvis | Sort-Object -Unique | Select-Object -First 16)
    if ($target -and $target -notin $names) {
        try {
            foreach ($ip in [Net.Dns]::GetHostAddresses($target)) {
                if (!(Test-PrivateIPv4 $ip.ToString())) { continue }
                $tcp=[Net.Sockets.TcpClient]::new()
                try {
                    if ($tcp.ConnectAsync($ip,8843).Wait(2000)) { $names+=$target; break }
                } catch [System.AggregateException] { }
                finally { $tcp.Dispose() }
            }
        } catch [Net.Sockets.SocketException] { }
    }
    Write-Routes $names
    $null=$window.WaitForExit(6000)
}
