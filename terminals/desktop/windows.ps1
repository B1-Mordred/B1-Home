[CmdletBinding(DefaultParameterSetName='Install')]
param(
    [Parameter(Mandatory, ParameterSetName='Install')][string]$B1,
    [Parameter(Mandatory, ParameterSetName='Remove')][switch]$Remove,
    [Parameter(Mandatory, ParameterSetName='Run')][switch]$Run
)
$ErrorActionPreference = 'Stop'
$root = Join-Path $env:LOCALAPPDATA 'B1-Home\Terminal'
$launcher = Join-Path $root 'terminal.ps1'
$address = Join-Path $root 'address.txt'
$link = Join-Path ([Environment]::GetFolderPath('Startup')) 'JARVIS Terminal.lnk'
if ($Remove) {
    if (Test-Path -LiteralPath $link) { Remove-Item -LiteralPath $link }
    Write-Output 'Autostart entfernt. Kopplung bei Bedarf am B1 widerrufen.'
    return
}
if ($Run) { $B1 = (Get-Content -LiteralPath $address -Raw).Trim() }
$ip = [System.Net.IPAddress]::Parse($B1)
if ($ip.ToString() -cne $B1 -or $B1 -notmatch '^(10\.|192\.168\.|172\.(1[6-9]|2[0-9]|3[01])\.)[0-9.]+$') {
    throw 'Private IPv4-Adresse von B1 erforderlich'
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
    Set-Content -LiteralPath $address -Value $B1 -Encoding ASCII
    $shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut($link)
    $shortcut.TargetPath = (Get-Process -Id $PID).Path
    $shortcut.Arguments = '-NoProfile -NonInteractive -WindowStyle Hidden -File "' + $launcher + '" -Run'
    $shortcut.IconLocation = "$browser,0"
    $shortcut.Save()
    Write-Output "Autostart eingerichtet. Sofort starten mit $link"
    return
}
while ($true) {
    $tcp = [Net.Sockets.TcpClient]::new()
    try { if ($tcp.ConnectAsync($ip,8843).Wait(3000)) { break } }
    catch [System.AggregateException] { }
    finally { $tcp.Dispose() }
    Start-Sleep -Seconds 5
}
Start-Process -FilePath $browser -ArgumentList @(
    "--user-data-dir=`"$root\profile`"", '--no-first-run', '--no-default-browser-check',
    '--disable-sync', '--disable-background-networking', '--kiosk', "https://${B1}:8843/"
)
