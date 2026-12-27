# Vexmate setup (Windows ARM64). Downloads everything once, then the coach works offline.
param([switch]$NoWindow)
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Marker = Join-Path $Root 'installed.ok'
$PyW = Join-Path $Root 'python\pythonw.exe'
$App = Join-Path $Root 'app\Vexmate.pyw'

function Start-Coach { Start-Process -FilePath $PyW -ArgumentList "`"$App`"" -WorkingDirectory (Join-Path $Root 'app') }

if ((Test-Path $Marker) -and (Test-Path $PyW)) { Start-Coach; exit }

Add-Type -AssemblyName PresentationFramework, PresentationCore, WindowsBase
$arch = (Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\Session Manager\Environment').PROCESSOR_ARCHITECTURE
if ($arch -ne 'ARM64') {
    [System.Windows.MessageBox]::Show("This version of Vexmate is for Windows on ARM64 only. This computer is $arch.", 'Vexmate') | Out-Null
    exit 1
}

# only one setup at a time
$first = $false
$mutex = New-Object System.Threading.Mutex($true, 'Local\VexmateSetup', [ref]$first)
if (-not $first) { exit }

$items = @(Get-Content (Join-Path $PSScriptRoot 'manifest.json') -Raw | ConvertFrom-Json | ForEach-Object { $_ })

# Microsoft's C++ runtime, which PyTorch needs
$vc = Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\arm64' -ErrorAction SilentlyContinue
if (-not ($vc -and $vc.Installed -eq 1)) {
    $items += [pscustomobject]@{ group = 'vc'; name = 'vc_redist.arm64.exe'; url = 'https://aka.ms/vs/17/release/vc_redist.arm64.exe'; size = 0; sha256 = '' }
}

$sync = [hashtable]::Synchronized(@{ items = $items; done = @{}; size = @{}; status = 'Ready'; stage = 'ready'; error = ''; root = $Root })
foreach ($i in $items) { $sync.done[$i.name] = [long]0; $sync.size[$i.name] = [long]$i.size }

$worker = {
    param($sync)
    $ErrorActionPreference = 'Stop'
    try {
        [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
        $root = $sync.root
        $dl = Join-Path $root 'downloads'
        New-Item -ItemType Directory -Force $dl | Out-Null

        function Request($url) {
            $r = [Net.HttpWebRequest]::Create($url)
            $r.UserAgent = 'VexmateSetup/1.0'
            $r.Timeout = 30000
            $r.ReadWriteTimeout = 30000
            return $r
        }

        $sync.stage = 'check'; $sync.status = 'Checking download sizes...'
        foreach ($i in $sync.items) {
            if ($sync.size[$i.name] -gt 0) { continue }
            try {
                $r = Request $i.url; $r.Method = 'HEAD'
                $a = $r.GetResponse(); $sync.size[$i.name] = [long][Math]::Max(0, $a.ContentLength); $a.Close()
            } catch { }
        }

        $sync.stage = 'download'
        foreach ($i in $sync.items) {
            $final = Join-Path $dl $i.name
            $part = "$final.part"
            $sync.status = "Downloading $($i.name)"
            if (-not (Test-Path $final)) {
                for ($try = 1; ; $try++) {
                    try {
                        $have = [long]0
                        if (Test-Path $part) { $have = (Get-Item $part).Length }
                        if ($i.size -gt 0 -and $have -ge $i.size) { Remove-Item $part; $have = 0 }
                        $r = Request $i.url
                        if ($have -gt 0) { $r.AddRange([long]$have) }     # carry on where it stopped
                        $a = $r.GetResponse()
                        if ($have -gt 0 -and [int]$a.StatusCode -ne 206) { $have = 0 }
                        $total = [long]-1
                        if ($a.ContentLength -ge 0) { $total = $have + $a.ContentLength; $sync.size[$i.name] = $total }
                        $mode = [IO.FileMode]::Create
                        if ($have -gt 0) { $mode = [IO.FileMode]::Append }
                        $out = New-Object IO.FileStream($part, $mode)
                        try {
                            $in = $a.GetResponseStream()
                            $buffer = New-Object byte[] 131072
                            $sync.done[$i.name] = $have
                            while (($n = $in.Read($buffer, 0, $buffer.Length)) -gt 0) {
                                $out.Write($buffer, 0, $n)
                                $have += $n
                                $sync.done[$i.name] = $have
                            }
                        } finally { $out.Close(); $a.Close() }
                        if ($total -ge 0 -and $have -ne $total) { throw "The connection closed early." }
                        if ($i.sha256 -and (Get-FileHash $part -Algorithm SHA256).Hash -ne $i.sha256) {
                            Remove-Item $part
                            throw "The downloaded file is damaged."
                        }
                        Move-Item -Force $part $final
                        break
                    } catch {
                        if ($try -ge 4) { throw "Could not download $($i.name). $($_.Exception.Message)" }
                        $sync.status = "Connection problem, trying again ($try of 3)..."
                        Start-Sleep -Seconds (2 * $try)
                        $sync.status = "Downloading $($i.name)"
                    }
                }
            }
            $length = (Get-Item $final).Length
            $sync.size[$i.name] = $length
            $sync.done[$i.name] = $length
        }

        $sync.stage = 'install'
        if (Test-Path (Join-Path $dl 'vc_redist.arm64.exe')) {
            $sync.status = 'Installing the Microsoft C++ runtime (Windows may ask you to allow it)...'
            $p = Start-Process (Join-Path $dl 'vc_redist.arm64.exe') -ArgumentList '/install', '/quiet', '/norestart' -Verb RunAs -Wait -PassThru
            if (@(0, 1638, 3010) -notcontains $p.ExitCode) { throw "The Microsoft C++ runtime did not install (code $($p.ExitCode))." }
        }

        function Run($exe, $arguments) {
            $log = Join-Path $root 'setup.log'
            $p = Start-Process $exe -ArgumentList $arguments -Wait -PassThru -WindowStyle Hidden -RedirectStandardOutput "$log.out" -RedirectStandardError $log
            if ($p.ExitCode -ne 0) { throw "Setup step failed. $((Get-Content $log -Tail 8) -join ' ')" }
        }

        $sync.status = 'Unpacking Python...'
        Run "$env:SystemRoot\System32\tar.exe" "-xzf `"$dl\python.tar.gz`" -C `"$root`""
        $py = Join-Path $root 'python\python.exe'

        $sync.status = 'Installing libraries and PyTorch (a few minutes)...'
        $wheels = @($sync.items | Where-Object { $_.name -like '*.whl' } | ForEach-Object { "`"$dl\$($_.name)`"" })
        $wheels += Get-ChildItem (Join-Path $root 'installer\wheels\*.whl') | ForEach-Object { "`"$($_.FullName)`"" }
        Run $py ("-m pip install --no-index --no-deps --no-warn-script-location --disable-pip-version-check " + ($wheels -join ' '))

        $sync.status = 'Setting up Stockfish...'
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        $engine = Join-Path $root 'engine'
        if (Test-Path $engine) { Remove-Item -Recurse -Force $engine }
        [IO.Compression.ZipFile]::ExtractToDirectory("$dl\stockfish.zip", $engine)

        $sync.status = 'Setting up the Maia brain...'
        New-Item -ItemType Directory -Force (Join-Path $root 'user\maia_model') | Out-Null
        Move-Item -Force "$dl\maia3-5m.pt" (Join-Path $root 'user\maia_model\maia3-5m.pt')

        $sync.status = 'Testing that everything works...'
        $env:PYTHONPATH = Join-Path $root 'app'
        Run $py '-c "import tkinter, cv2, numpy, PIL, mss, chess, torch, maia3.uci"'

        $memory = Join-Path $env:LOCALAPPDATA 'Vexmate'
        New-Item -ItemType Directory -Force $memory | Out-Null
        Set-Content (Join-Path $memory 'maia.ok') 'ok'

        $sync.status = 'Creating shortcuts...'
        $shell = New-Object -ComObject WScript.Shell
        $places = @([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs'))
        foreach ($place in $places) {
            $link = $shell.CreateShortcut((Join-Path $place 'Vexmate.lnk'))
            $link.TargetPath = Join-Path $root 'python\pythonw.exe'
            $link.Arguments = "`"$root\app\Vexmate.pyw`""
            $link.WorkingDirectory = Join-Path $root 'app'
            $link.IconLocation = Join-Path $root 'installer\vexmate.ico'
            $link.Save()
        }
        $key = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\Vexmate'
        New-Item -Force $key | Out-Null
        Set-ItemProperty $key DisplayName 'Vexmate (ARM64)'
        Set-ItemProperty $key DisplayVersion '1.0'
        Set-ItemProperty $key DisplayIcon (Join-Path $root 'installer\vexmate.ico')
        Set-ItemProperty $key UninstallString "powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$root\installer\uninstall.ps1`""

        Remove-Item -Recurse -Force $dl
        Set-Content (Join-Path $root 'installed.ok') '1.0'
        $sync.status = 'Everything is ready.'
        $sync.stage = 'done'
    } catch {
        $sync.error = $_.Exception.Message
        $sync.stage = 'failed'
    }
}

[xml]$xaml = Get-Content (Join-Path $PSScriptRoot 'window.xaml') -Raw
$window = [Windows.Markup.XamlReader]::Load((New-Object System.Xml.XmlNodeReader $xaml))
function ui($name) { $window.FindName($name) }
$logo = New-Object Windows.Media.Imaging.BitmapImage (New-Object Uri (Join-Path $PSScriptRoot 'vexmate.png'))
(ui 'logo').Source = $logo
$window.Icon = $logo

$groups = 'python', 'engine', 'libs', 'torch', 'model', 'vc'
if (-not ($items | Where-Object group -eq 'vc')) { (ui 'row_vc').Visibility = 'Collapsed' }

function MB($bytes) { '{0:N1} MB' -f ($bytes / 1MB) }

$script:shell = $null
$script:lastBytes = 0.0
$script:lastTime = [DateTime]::UtcNow
$script:speed = 0.0

function Refresh {
    $allDone = 0.0; $allSize = 0.0; $unknown = $false
    foreach ($g in $groups) {
        $done = 0.0; $size = 0.0; $open = $false
        foreach ($i in $sync.items) {
            if ($i.group -ne $g) { continue }
            $done += $sync.done[$i.name]; $size += $sync.size[$i.name]
            if ($sync.size[$i.name] -le 0) { $open = $true }
        }
        $allDone += $done; $allSize += [Math]::Max($size, $done); if ($open) { $unknown = $true }
        $percent = 0
        if ($size -gt 0 -and -not $open) { $percent = [Math]::Min(100, 100 * $done / $size) }
        (ui "bar_$g").Value = $percent
        $text = "$(MB $done) / $(MB $size)"
        if ($open) { $text = "$(MB $done)" }
        if ($sync.stage -eq 'ready' -and $open) { $text = 'size checked at start' }
        if ($percent -ge 100) { $text = "Done  $(MB $size)" }
        (ui "text_$g").Text = $text
    }
    $now = [DateTime]::UtcNow
    $seconds = ($now - $script:lastTime).TotalSeconds
    if ($seconds -ge 0.5) {
        $rate = [Math]::Max(0, ($allDone - $script:lastBytes) / $seconds)
        $script:speed = 0.6 * $script:speed + 0.4 * $rate
        $script:lastBytes = $allDone; $script:lastTime = $now
    }
    $total = 0
    if ($allSize -gt 0) { $total = [Math]::Min(100, 100 * $allDone / $allSize) }
    (ui 'bar_all').Value = $total
    (ui 'percent').Text = ('{0:N0}%' -f [Math]::Floor($total))
    $more = ''; if ($unknown) { $more = '+' }
    (ui 'amount').Text = "$(MB $allDone) of $(MB $allSize)$more downloaded"
    (ui 'speed').Text = ''
    if ($sync.stage -eq 'download' -and $script:speed -gt 1KB) {
        $left = [TimeSpan]::FromSeconds([Math]::Max(0, ($allSize - $allDone) / $script:speed))
        (ui 'speed').Text = "$(MB $script:speed)/s   about $([int]$left.TotalMinutes) min $($left.Seconds) s left"
    }
    (ui 'status').Text = $sync.status
    (ui 'bar_all').IsIndeterminate = ($sync.stage -eq 'install' -or $sync.stage -eq 'check')

    if ($sync.stage -eq 'done') {
        (ui 'percent').Text = '100%'
        (ui 'go').Content = 'PLAY'
        (ui 'go').IsEnabled = $true
    }
    if ($sync.stage -eq 'failed') {
        (ui 'status').Text = $sync.error
        (ui 'go').Content = 'TRY AGAIN'
        (ui 'go').IsEnabled = $true
    }
}

function Begin-Install {
    $sync.stage = 'check'; $sync.error = ''
    (ui 'go').IsEnabled = $false
    (ui 'go').Content = 'INSTALLING...'
    $script:shell = [PowerShell]::Create()
    [void]$script:shell.AddScript($worker.ToString()).AddArgument($sync)
    [void]$script:shell.BeginInvoke()
}

(ui 'go').Add_Click({
    if ($sync.stage -eq 'done') { Start-Coach; $window.Close() } else { Begin-Install }
})
(ui 'agree').Add_Click({ if ($sync.stage -eq 'ready') { (ui 'go').IsEnabled = [bool](ui 'agree').IsChecked } })
(ui 'close').Add_Click({ $window.Close() })
(ui 'header').Add_MouseLeftButtonDown({ $window.DragMove() })
$window.Add_Closing({
    if (@('check', 'download', 'install') -contains $sync.stage) {
        if ($sync.stage -eq 'install') { $_.Cancel = $true; return }
        $answer = [System.Windows.MessageBox]::Show('Stop the setup? It will continue from here next time.', 'Vexmate', 'YesNo')
        if ($answer -ne 'Yes') { $_.Cancel = $true }
    }
})

$timer = New-Object Windows.Threading.DispatcherTimer
$timer.Interval = [TimeSpan]::FromMilliseconds(100)
$timer.Add_Tick({ Refresh })
$timer.Start()
Refresh
[void]$window.ShowDialog()
$timer.Stop()
[Environment]::Exit(0)    # also ends a download that is still running
