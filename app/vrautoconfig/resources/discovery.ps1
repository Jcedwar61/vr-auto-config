#requires -Version 5.1
<#
  VR Auto-Config, milestone 0: read-only discovery.

  What it does: looks around your PC and writes a report.
  What it never does: change a setting, a registry value, a game file or a service.

  The ONLY place it writes is its own report folder:
      %LOCALAPPDATA%\VRAutoConfig\discovery\<date-time>\
  In there you get report.md, plus copies of the config files it found (in files\)
  and full file listings (in listings\). Your originals are only read, never moved.

  Tip: run it twice, once with the Crystal Light on and once with the Quest 3
  connected through Virtual Desktop. Comparing the two reports shows how to tell
  the headsets apart.
#>
[CmdletBinding()]
param(
    [string]$OutRoot = (Join-Path $env:LOCALAPPDATA 'VRAutoConfig\discovery'),
    [switch]$NoOpen   # set by the app, which shows the report itself
)

$ErrorActionPreference = 'Continue'
$Out      = Join-Path $OutRoot (Get-Date -Format 'yyyy-MM-dd_HHmmss')
$Copies   = Join-Path $Out 'files'
$Listings = Join-Path $Out 'listings'
# The only folders this script creates. Everything below writes inside $Out.
New-Item -ItemType Directory -Force -Path $Copies, $Listings | Out-Null

$Rpt = New-Object System.Text.StringBuilder          # report body
$Checks = New-Object System.Collections.Generic.List[object]   # checklist answers
function W([string]$s = '') { [void]$Rpt.AppendLine($s) }
function Hd([string]$t) { W; W "## $t"; W }
function Ans([string]$item, [string]$status, [string]$detail) {
    $Checks.Add([pscustomobject]@{ Item = $item; Status = $status; Detail = $detail })
}
function Step([string]$t) { Write-Host "STEP: $t" }
function Safe([string]$s) { ($s -replace '[\\/:*?"<>|]', '_').Trim() }

# ---------- helpers (all read-only, except writes into $Out) ----------

$ConfigExt = '\.(ini|json|xml|cfg|txt|toml|ya?ml|config|vrsettings|vrpath|conf|lua|sii)$'
# Folders we don't copy from: big, personal, or not settings.
$SkipDirs  = '\\(setups?|saves?|savegames?|liveries|livery|skins|replays?|cars|tracks|content|mods|levels|vehicles|cache|caches|shadercache|crashdumps?|crashes|screenshots?|temp|tmp|logs?|binaries|engine|movies|music|sounds?|steamapps)(\\|$)'
# Files we don't copy because they could hold sign-in details.
$Private   = '(credential|token|auth|login|passw|cookie|session|account|licen[cs]e|secret)'

function Copy-Configs([string]$base, [string]$label, [int]$depth = 4, [int]$max = 300) {
    if (-not $base -or -not (Test-Path -LiteralPath $base)) { return @() }
    $b = $base.TrimEnd('\')
    $files = @(Get-ChildItem -LiteralPath $b -Recurse -Depth $depth -File -Force -ErrorAction SilentlyContinue |
        Where-Object {
            $_.Name -match $ConfigExt -and $_.Length -lt 2MB -and
            $_.FullName.Substring($b.Length) -notmatch $SkipDirs -and
            $_.Name -notmatch $Private -and
            $_.Name -notmatch '(^|[_.-])log([_.-]|$)'    # log files, not settings
        } | Select-Object -First $max)
    foreach ($f in $files) {
        $rel  = $f.FullName.Substring($b.Length).TrimStart('\')
        $dest = Join-Path (Join-Path $Copies (Safe $label)) $rel
        New-Item -ItemType Directory -Force -Path (Split-Path $dest) -ErrorAction SilentlyContinue | Out-Null
        Copy-Item -LiteralPath $f.FullName -Destination $dest -Force -ErrorAction SilentlyContinue
    }
    return $files
}

function Copy-One([string]$path, [string]$label) {
    if (-not $path -or -not (Test-Path -LiteralPath $path -PathType Leaf)) { return $false }
    $dir = Join-Path $Copies (Safe $label)
    New-Item -ItemType Directory -Force -Path $dir | Out-Null
    Copy-Item -LiteralPath $path -Destination $dir -Force -ErrorAction SilentlyContinue
    return $true
}

function Save-Listing([string]$base, [string]$label, [int]$depth = 4) {
    if (-not $base -or -not (Test-Path -LiteralPath $base)) { return $null }
    $b = $base.TrimEnd('\')
    $file = Join-Path $Listings ((Safe $label) + '.txt')
    $lines = Get-ChildItem -LiteralPath $b -Recurse -Depth $depth -Force -ErrorAction SilentlyContinue |
        ForEach-Object {
            $rel = $_.FullName.Substring($b.Length).TrimStart('\')
            if ($_.PSIsContainer) { "[dir]  $rel" }
            else { '{0,10:N0} KB  {1:yyyy-MM-dd HH:mm}  {2}' -f [math]::Ceiling($_.Length / 1KB), $_.LastWriteTime, $rel }
        }
    @("Listing of $b", '') + @($lines) | Set-Content -LiteralPath $file -Encoding UTF8
    return "listings\$(Split-Path $file -Leaf)"
}

# Which copied files mention these words? Helps find where a setting lives.
function Find-Keywords([string]$label, [string]$pattern) {
    $dir = Join-Path $Copies (Safe $label)
    if (-not (Test-Path -LiteralPath $dir)) { return @() }
    @(Get-ChildItem -LiteralPath $dir -Recurse -File -ErrorAction SilentlyContinue |
        Select-String -Pattern $pattern -List -ErrorAction SilentlyContinue |
        ForEach-Object { $_.Path.Substring($Copies.Length + 1) })
}

function Get-RegValueMap([string]$path) {
    $k = Get-Item -LiteralPath $path -ErrorAction SilentlyContinue
    if (-not $k) { return @() }
    foreach ($n in $k.GetValueNames()) { [pscustomobject]@{ Name = $n; Value = $k.GetValue($n) } }
}

function Get-RegValue([string]$path, [string]$name) {
    $p = Get-ItemProperty -LiteralPath $path -Name $name -ErrorAction SilentlyContinue
    if ($p) { $p.$name } else { $null }
}

function Read-Json([string]$path) {
    try { Get-Content -LiteralPath $path -Raw -ErrorAction Stop | ConvertFrom-Json -ErrorAction Stop } catch { $null }
}

function Get-Ver([string]$path) {
    try {
        $v = (Get-Item -LiteralPath $path -ErrorAction Stop).VersionInfo
        "product '$($v.ProductName)' $($v.ProductVersion), file $($v.FileVersion)"
    } catch { 'version unreadable' }
}

function Yes($b) { if ($b) { 'yes' } else { 'no' } }

$Docs  = [Environment]::GetFolderPath('MyDocuments')
$Local = $env:LOCALAPPDATA
$Roam  = $env:APPDATA
$PData = $env:ProgramData

Write-Host ''
Write-Host 'VR Auto-Config discovery (read-only). This takes a minute or two.'
Write-Host "Report folder: $Out"
Write-Host ''

# ---------- installed programs ----------
Step 'Installed programs'
$Installed = @(foreach ($r in 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*',
                         'HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*',
                         'HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*') {
    Get-ItemProperty -Path $r -ErrorAction SilentlyContinue | Where-Object { $_.DisplayName } |
        Select-Object DisplayName, DisplayVersion, Publisher, InstallLocation
})
$Procs = @(Get-Process -ErrorAction SilentlyContinue)

# ---------- system ----------
Step 'System, CPU, RAM, GPU'
Hd 'System'
$os  = Get-CimInstance Win32_OperatingSystem -ErrorAction SilentlyContinue
$cpu = Get-CimInstance Win32_Processor -ErrorAction SilentlyContinue | Select-Object -First 1
W "- Windows: $($os.Caption) build $($os.BuildNumber)"
W "- CPU: $("$($cpu.Name)".Trim()), $($cpu.NumberOfCores) cores, $($cpu.NumberOfLogicalProcessors) threads"
foreach ($g in Get-CimInstance Win32_VideoController -ErrorAction SilentlyContinue) { W "- GPU: $($g.Name), driver $($g.DriverVersion)" }
$nvsmi = Get-Command nvidia-smi -ErrorAction SilentlyContinue
if ($nvsmi) {
    $nv = & $nvsmi.Source --query-gpu=name,driver_version,utilization.gpu --format=csv,noheader 2>&1
    W "- nvidia-smi: available ($($nv -join '; '))"
} else { W '- nvidia-smi: not found on PATH' }
$ram = @(Get-CimInstance Win32_PhysicalMemory -ErrorAction SilentlyContinue)
foreach ($m in $ram) {
    W ("- RAM stick: {0} GB, rated {1} MT/s, running {2} MT/s" -f [math]::Round($m.Capacity / 1GB), $m.Speed, $m.ConfiguredClockSpeed)
}
$ramRun = ($ram | Measure-Object ConfiguredClockSpeed -Minimum).Minimum
if ($ramRun) {
    if ($ramRun -ge 6000) { Ans 'RAM running speed (EXPO on?)' 'Answered' "Running at $ramRun MT/s, so EXPO looks on." }
    else { Ans 'RAM running speed (EXPO on?)' 'Answered' "Running at $ramRun MT/s, below 6000, so EXPO looks off in the BIOS." }
} else { Ans 'RAM running speed (EXPO on?)' 'Unclear' 'Windows did not report the running speed.' }

# ---------- CPU cache cores ----------
Step 'Which cores have the big cache'
Hd 'CPU: V-Cache cores'
$cacheCode = @'
using System; using System.Runtime.InteropServices; using System.Collections.Generic;
public static class VrAutoCfgCache {
  [DllImport("kernel32.dll", SetLastError = true)]
  static extern bool GetLogicalProcessorInformationEx(int rel, IntPtr buf, ref uint len);
  public static List<string> L3() {
    var res = new List<string>(); uint len = 0;
    GetLogicalProcessorInformationEx(2, IntPtr.Zero, ref len);
    if (len == 0) return res;
    IntPtr buf = Marshal.AllocHGlobal((int)len);
    try {
      if (!GetLogicalProcessorInformationEx(2, buf, ref len)) return res;
      int off = 0;
      while (off < len) {
        IntPtr p = IntPtr.Add(buf, off);
        int rel = Marshal.ReadInt32(p, 0); int size = Marshal.ReadInt32(p, 4);
        if (size <= 0) break;
        if (rel == 2 && Marshal.ReadByte(p, 8) == 3) {
          uint cacheSize = (uint)Marshal.ReadInt32(p, 12);
          long mask = Marshal.ReadInt64(p, 40);
          ushort grp = (ushort)Marshal.ReadInt16(p, 48);
          res.Add(cacheSize + "|" + grp + "|" + mask);
        }
        off += size;
      }
    } finally { Marshal.FreeHGlobal(buf); }
    return res;
  }
}
'@
$l3 = @()
try {
    if (-not ('VrAutoCfgCache' -as [type])) { Add-Type -TypeDefinition $cacheCode -ErrorAction Stop }
    $l3 = @([VrAutoCfgCache]::L3() | ForEach-Object {
        $p = $_ -split '\|'; $mask = [int64]$p[2]
        $cpus = @(0..63 | Where-Object { ($mask -shr $_) -band 1 })
        [pscustomobject]@{ MB = [math]::Round([double]$p[0] / 1MB); Group = $p[1]; Cpus = $cpus }
    })
} catch { W "- Could not read the cache layout: $($_.Exception.Message)" }
foreach ($c in $l3) { W ("- L3 cache {0} MB on logical CPUs {1}" -f $c.MB, ($c.Cpus -join ',')) }
if ($l3.Count -ge 2) {
    $big = $l3 | Sort-Object MB -Descending | Select-Object -First 1
    Ans 'Which core group has the large cache' 'Answered' ("Logical CPUs {0}-{1} ({2} MB L3)." -f $big.Cpus[0], $big.Cpus[-1], $big.MB)
} elseif ($l3.Count -eq 1) {
    Ans 'Which core group has the large cache' 'Answered' 'Only one L3 cache group shows. If only 8 cores show, a BIOS setting (like X3D Turbo Mode) has one group off.'
} else { Ans 'Which core group has the large cache' 'Unclear' 'Cache layout could not be read.' }
if ($cpu.NumberOfCores -and $cpu.NumberOfCores -lt 16 -and $cpu.Name -match '7950X3D') { W '- Warning: fewer than 16 cores visible. A BIOS setting may have turned one core group off.' }

$vsvc = Get-Service -Name amd3dvcacheSvc -ErrorAction SilentlyContinue
$vdev = @(Get-PnpDevice -PresentOnly -ErrorAction SilentlyContinue | Where-Object { $_.FriendlyName -match 'V-Cache' })
W "- AMD 3D V-Cache Performance Optimizer device: $(if ($vdev) { $vdev[0].FriendlyName + ' (' + $vdev[0].Status + ')' } else { 'not found' })"
W "- amd3dvcacheSvc service: $(if ($vsvc) { "$($vsvc.Status), start type $($vsvc.StartType)" } else { 'not found' })"

Hd 'Power plan, Game Mode, Game Bar'
$plan = (& powercfg /getactivescheme 2>&1) -join ' '    # read-only query
W "- Active power plan: $plan"
W '- All power plans:'
foreach ($l in (& powercfg /list 2>&1)) { if ($l -match 'GUID') { W "    - $($l.Trim())" } }
$gm = Get-RegValue 'HKCU:\Software\Microsoft\GameBar' 'AutoGameModeEnabled'
W "- Game Mode: $(if ($gm -eq 0) { 'off' } else { 'on (or default on)' })"
$gb = Get-AppxPackage -Name Microsoft.XboxGamingOverlay -ErrorAction SilentlyContinue
W "- Xbox Game Bar: $(if ($gb) { "installed, version $($gb.Version)" } else { 'not installed' })"
$gameCfg = @(Get-ChildItem 'HKCU:\System\GameConfigStore\Children' -ErrorAction SilentlyContinue |
    ForEach-Object { (Get-ItemProperty -LiteralPath $_.PSPath -ErrorAction SilentlyContinue).MatchedExeFullPath } |
    Where-Object { $_ } | Sort-Object -Unique)
W "- Games Windows has recognised (GameConfigStore): $($gameCfg.Count) (full list in listings\game-bar-games.txt)"
$gameCfg | Set-Content -LiteralPath (Join-Path $Listings 'game-bar-games.txt') -Encoding UTF8
Ans 'Whether switching power plans needs admin' 'Answered' 'Switching the plan with powercfg does not normally need admin on Windows 11. Not tested here, because this script changes nothing.'
Ans 'Whether SteamVR switches your power plan' 'Needs a live test' "Current plan: $plan. Run this again while SteamVR is running (once per headset) and compare."

# ---------- OpenXR ----------
Step 'OpenXR runtimes and layers'
Hd 'OpenXR'
$xrKey = 'HKLM:\SOFTWARE\Khronos\OpenXR\1'
$active = Get-RegValue $xrKey 'ActiveRuntime'
$activeUser = Get-RegValue 'HKCU:\SOFTWARE\Khronos\OpenXR\1' 'ActiveRuntime'
W "- Active runtime (system): $active"
if ($activeUser) { W "- Active runtime (per user, HKCU): $activeUser" }
if ($active) { Copy-One $active 'openxr\active-runtime' | Out-Null }
W '- Installed runtimes (from the registry list; 0 = enabled):'
$runtimes = @(Get-RegValueMap "$xrKey\AvailableRuntimes")
$vdxr = $null; $pimaxXr = $null; $steamXr = $null
foreach ($rt in $runtimes) {
    $j = Read-Json $rt.Name
    $nm = if ($j) { $j.runtime.name } else { '(json unreadable or missing)' }
    W "    - $nm  |  $($rt.Name)  |  value $($rt.Value)"
    Copy-One $rt.Name 'openxr\runtimes' | Out-Null
    if ($rt.Name -match 'VirtualDesktop|vdxr') { $vdxr = $rt.Name }
    if ($rt.Name -match 'pimax' -or $nm -match 'pimax') { $pimaxXr = $rt.Name }
    if ($rt.Name -match 'steamxr|SteamVR') { $steamXr = $rt.Name }
}
$layers = @()
foreach ($kind in 'Implicit', 'Explicit') {
    foreach ($root in 'HKLM:\SOFTWARE\Khronos\OpenXR\1\ApiLayers', 'HKCU:\SOFTWARE\Khronos\OpenXR\1\ApiLayers', 'HKLM:\SOFTWARE\WOW6432Node\Khronos\OpenXR\1\ApiLayers') {
        foreach ($l in Get-RegValueMap "$root\$kind") {
            $j = Read-Json $l.Name
            $layers += [pscustomobject]@{
                Kind = $kind; Where = $root.Split('\')[0]; Json = $l.Name; Off = $l.Value
                Name = if ($j) { $j.api_layer.name } else { '(unreadable)' }
                Disable = if ($j) { $j.api_layer.disable_environment } else { '' }
            }
            Copy-One $l.Name "openxr\layers-$kind" | Out-Null
        }
    }
}
W '- API layers (value 0 = enabled):'
foreach ($l in $layers) { W "    - [$($l.Kind), $($l.Where)] $($l.Name) | value $($l.Off) | disable env: $($l.Disable) | $($l.Json)" }
if (-not $layers) { W '    - none' }
foreach ($v in 'XR_RUNTIME_JSON', 'VR_OVERRIDE', 'XR_ENABLE_API_LAYERS') {
    $u = [Environment]::GetEnvironmentVariable($v, 'User'); $m = [Environment]::GetEnvironmentVariable($v, 'Machine')
    W "- Environment variable ${v}: user '$u', machine '$m'"
}
Ans 'Pimax OpenXR as system runtime, WRC exception to SteamVR OpenXR' 'Partly' "Active now: $active. Pimax OpenXR registered: $(Yes $pimaxXr). SteamVR OpenXR registered: $(Yes $steamXr). The WRC switch itself needs a live test."
Ans 'VDXR registers, stays after disconnect, runtime file location' 'Partly' "VDXR file: $(if ($vdxr) { $vdxr } else { 'not in the registry list' }). Run once with VD connected and once after disconnecting to see if the active runtime changes back."
Ans 'VR_OVERRIDE on Windows' 'Needs a live test' 'Current value is in the OpenXR section. Trying it means changing something, so it waits for milestone 2.'

# ---------- OpenVR / OpenComposite ----------
Step 'OpenVR and OpenComposite'
Hd 'OpenVR (SteamVR) and OpenComposite'
$vrpath = Join-Path $Local 'openvr\openvrpaths.vrpath'
$ocSystem = $false
if (Test-Path -LiteralPath $vrpath) {
    Copy-One $vrpath 'openvr' | Out-Null
    $j = Read-Json $vrpath
    W "- openvrpaths.vrpath: $vrpath"
    foreach ($p in @($j.runtime)) { W "    - runtime: $p"; if ($p -match 'opencomposite') { $ocSystem = $true } }
    foreach ($p in @($j.config)) { W "    - config: $p" }
} else { W '- openvrpaths.vrpath: not found' }
W "- System-wide OpenComposite on: $(Yes $ocSystem)"
Ans 'Is OpenComposite on system-wide right now' 'Answered' $(if ($ocSystem) { 'Yes. The first runtime in openvrpaths.vrpath is OpenComposite. Milestone 2 switches it off, with a backup.' } else { 'No. openvrpaths.vrpath points at SteamVR (or is missing).' })

# ---------- Headsets ----------
Step 'Headsets: Pimax and Virtual Desktop'
Hd 'Headset detection'
$vrProcPattern = 'pimax|piservice|pi_server|pitool|devicesetting|vrserver|vrmonitor|vrcompositor|virtualdesktop|openkneeboard|simhub|racelab|xrframe|rtss|overwolf|razer|content manager|simcoach'
W '- VR-related processes running now:'
foreach ($p in $Procs | Where-Object { $_.ProcessName -match $vrProcPattern } | Sort-Object ProcessName -Unique) {
    W "    - $($p.ProcessName)  $($p.Path)"
}
W '- Pimax / VR / Oculus-like services:'
foreach ($s in Get-Service -ErrorAction SilentlyContinue | Where-Object { $_.Name -match 'pimax|pvr|piservice' -or $_.DisplayName -match 'pimax|virtual desktop' }) {
    W "    - $($s.Name) ($($s.DisplayName)): $($s.Status), start $($s.StartType)"
}
W '- Plugged-in devices that look like a headset (name, maker, hardware ID):'
$hmd = @(Get-PnpDevice -PresentOnly -ErrorAction SilentlyContinue | Where-Object {
    $_.FriendlyName -match 'pimax|crystal|hmd|headset|\bVR\b|quest|oculus' -or $_.Manufacturer -match 'pimax|oculus|meta' -or $_.InstanceId -match 'VID_34A4|VID_0483&PID_0101|VID_2833'
})
foreach ($d in $hmd) { W "    - $($d.FriendlyName) | $($d.Manufacturer) | $($d.Class) | $($d.InstanceId)" }
if (-not $hmd) { W '    - none matched' }
Get-PnpDevice -PresentOnly -ErrorAction SilentlyContinue | Where-Object { $_.InstanceId -match '^USB' } |
    Sort-Object FriendlyName | ForEach-Object { "$($_.FriendlyName) | $($_.Manufacturer) | $($_.InstanceId)" } |
    Set-Content -LiteralPath (Join-Path $Listings 'usb-devices.txt') -Encoding UTF8
W '- Every USB device: listings\usb-devices.txt (compare the two runs to find the Crystal Light)'
$adapters = Get-NetAdapter -ErrorAction SilentlyContinue | Where-Object Status -eq 'Up'
foreach ($n in $adapters) { W "- Network adapter up: $($n.Name) ($($n.InterfaceDescription)), $($n.LinkSpeed)" }
Ans 'How to detect each headset' 'Partly' 'Processes, services and USB devices are listed. Run once per headset and compare the two reports to pin down the USB IDs and the VD Streamer signals.'

# Pimax Play
Hd 'Pimax Play'
foreach ($i in $Installed | Where-Object { $_.DisplayName -match 'pimax' }) { W "- Installed: $($i.DisplayName) $($i.DisplayVersion) at $($i.InstallLocation)" }
$pimaxDirs = @()
foreach ($root in $Local, $Roam, $PData, (Join-Path $env:USERPROFILE 'AppData\LocalLow'), $Docs) {
    $pimaxDirs += @(Get-ChildItem -LiteralPath $root -Directory -Force -ErrorAction SilentlyContinue | Where-Object { $_.Name -match 'pimax|pvr' } | ForEach-Object FullName)
}
foreach ($i in $Installed | Where-Object { $_.DisplayName -match 'pimax' -and $_.InstallLocation }) { $pimaxDirs += $i.InstallLocation }
$pimaxDirs = @($pimaxDirs | Sort-Object -Unique)
foreach ($d in $pimaxDirs) {
    $lbl = 'pimax\' + (Safe $d)
    $n = (Copy-Configs $d $lbl 5).Count
    $lst = Save-Listing $d $lbl 5
    W "- Folder: $d ($n config files copied, listing in $lst)"
}
$pimaxHits = @(foreach ($d in $pimaxDirs) { Find-Keywords ('pimax\' + (Safe $d)) 'render.?quality|foveat|quad.?view|smart.?smooth|refresh.?rate|supersampl' })
W '- Copied Pimax files that mention render quality, foveation, Quad Views, smoothing or refresh:'
foreach ($h in $pimaxHits) { W "    - $h" }
if (-not $pimaxHits) { W '    - none' }
$pimaxVer = ($Installed | Where-Object { $_.DisplayName -match 'pimax' } | Select-Object -First 1).DisplayVersion
Ans 'Where Pimax Play stores per-game Render Quality, FFR and Quad Views' $(if ($pimaxHits) { 'Partly' } else { 'Unclear' }) $(if ($pimaxHits) { "Candidate files: $($pimaxHits -join '; '). Change one game's setting in Pimax Play, run again, and the file that changes is the one." } else { 'No Pimax file mentions those settings. They may live in a database or on the service side.' })
Ans 'Pimax runtime works with the Pimax Play window closed' 'Needs a live test' 'Close the Pimax Play window (leave the service), start a native OpenXR sim, and see if it reaches the headset.'
Ans 'AC OpenComposite hand-tracking crash: fixed by Pimax Play 2.0.2?' 'Partly' "Pimax Play version: $pimaxVer. If 2.0.2 or newer, test AC once on the Crystal Light."

# Virtual Desktop
Hd 'Virtual Desktop'
foreach ($i in $Installed | Where-Object { $_.DisplayName -match 'virtual desktop' }) { W "- Installed: $($i.DisplayName) $($i.DisplayVersion) at $($i.InstallLocation)" }
$vdDirs = @()
foreach ($root in $Local, $Roam, $PData, $Docs) {
    $vdDirs += @(Get-ChildItem -LiteralPath $root -Directory -Force -ErrorAction SilentlyContinue | Where-Object { $_.Name -match 'virtual ?desktop' } | ForEach-Object FullName)
}
foreach ($i in $Installed | Where-Object { $_.DisplayName -match 'virtual desktop' -and $_.InstallLocation }) { $vdDirs += $i.InstallLocation }
$vdDirs = @($vdDirs | Sort-Object -Unique)
foreach ($d in $vdDirs) {
    $lbl = 'virtual-desktop\' + (Safe $d)
    $n = (Copy-Configs $d $lbl 4).Count
    $lst = Save-Listing $d $lbl 4
    W "- Folder: $d ($n config files copied, listing in $lst)"
}
$vdHits = @(foreach ($d in $vdDirs) { Find-Keywords ('virtual-desktop\' + (Safe $d)) 'codec|encoder|hevc|av1|h264|openxr|vdxr|runtime' })
W '- Copied VD files that mention codec, encoder or runtime:'
foreach ($h in $vdHits) { W "    - $h" }
if (-not $vdHits) { W '    - none' }
$vdRunning = [bool]($Procs | Where-Object { $_.ProcessName -match 'VirtualDesktop' })
W "- VD Streamer running now: $(Yes $vdRunning)"
Ans 'VD Streamer settings in a file the app can set' $(if ($vdHits) { 'Partly' } else { 'Unclear' }) $(if ($vdHits) { "Candidate files: $($vdHits -join '; ')." } else { 'No VD file mentions codec or runtime. The Streamer may keep them in the registry or encrypted.' })

# Quest / ADB
Hd 'Quest 3 over ADB'
$adb = Get-Command adb -ErrorAction SilentlyContinue
if ($adb) {
    W "- adb found: $($adb.Source)"
    $dev = & $adb.Source devices -l 2>&1      # read-only: lists connected devices
    foreach ($l in $dev) { W "    - $l" }
    Ans 'ADB reaches the Quest over the network' 'Partly' "adb is installed. Devices it sees now: $((@($dev) | Select-Object -Skip 1 | Where-Object { $_ }) -join '; ')"
} else {
    W '- adb not found on PATH'
    Ans 'ADB reaches the Quest over the network' 'Needs a live test' 'adb is not installed. Google''s platform-tools are needed first.'
}
Ans 'Quest helper works on your normal account' 'Needs a live test' 'Needs adb and the headset; milestone 3.'

# ---------- Steam and other launchers ----------
Step 'Steam libraries and installed games'
Hd 'Steam'
$steam = Get-RegValue 'HKCU:\Software\Valve\Steam' 'SteamPath'
if ($steam) { $steam = $steam -replace '/', '\' }
W "- Steam folder: $steam"
W "- Steam running now: $(Yes ($Procs | Where-Object ProcessName -eq 'steam'))"
$libs = @()
$lf = if ($steam) { Join-Path $steam 'steamapps\libraryfolders.vdf' } else { $null }
if ($lf -and (Test-Path -LiteralPath $lf)) {
    $libs = @(Select-String -LiteralPath $lf -Pattern '"path"\s+"(.+?)"' | ForEach-Object { $_.Matches[0].Groups[1].Value -replace '\\\\', '\' })
}
if ($steam -and -not $libs) { $libs = @($steam) }
$Games = New-Object System.Collections.Generic.List[object]
foreach ($lib in $libs) {
    W "- Library: $lib"
    foreach ($acf in Get-ChildItem -LiteralPath (Join-Path $lib 'steamapps') -Filter 'appmanifest_*.acf' -ErrorAction SilentlyContinue) {
        $t = Get-Content -LiteralPath $acf.FullName -Raw -Encoding UTF8 -ErrorAction SilentlyContinue
        $id = [regex]::Match($t, '"appid"\s+"(\d+)"').Groups[1].Value
        $nm = [regex]::Match($t, '"name"\s+"(.+?)"').Groups[1].Value
        $dir = [regex]::Match($t, '"installdir"\s+"(.+?)"').Groups[1].Value
        $Games.Add([pscustomobject]@{ Source = 'Steam'; Id = $id; Name = $nm; Path = (Join-Path $lib "steamapps\common\$dir") })
    }
}
$lc = @(if ($steam) { Get-ChildItem -LiteralPath (Join-Path $steam 'userdata') -Directory -ErrorAction SilentlyContinue |
    ForEach-Object { Join-Path $_.FullName 'config\localconfig.vdf' } | Where-Object { Test-Path -LiteralPath $_ } })
foreach ($f in $lc) { $i = Get-Item -LiteralPath $f; W "- localconfig.vdf: $f ($([math]::Ceiling($i.Length / 1KB)) KB, changed $($i.LastWriteTime)). Not copied: it holds personal account data." }
Ans 'Steam localconfig.vdf can be edited safely with Steam closed' 'Needs a live test' "File found: $(Yes $lc). Editing is a change, so it waits for the milestone that needs it (the plan has cut it from version 1)."

Step 'Epic and GOG'
foreach ($item in Get-ChildItem -LiteralPath (Join-Path $PData 'Epic\EpicGamesLauncher\Data\Manifests') -Filter '*.item' -ErrorAction SilentlyContinue) {
    $j = Read-Json $item.FullName
    if ($j) { $Games.Add([pscustomobject]@{ Source = 'Epic'; Id = $j.AppName; Name = $j.DisplayName; Path = $j.InstallLocation }) }
}
foreach ($k in Get-ChildItem 'HKLM:\SOFTWARE\WOW6432Node\GOG.com\Games' -ErrorAction SilentlyContinue) {
    $p = Get-ItemProperty -LiteralPath $k.PSPath -ErrorAction SilentlyContinue
    if ($p.path) { $Games.Add([pscustomobject]@{ Source = 'GOG'; Id = $p.gameID; Name = $p.gameName; Path = $p.path }) }
}
foreach ($i in $Installed | Where-Object { $_.InstallLocation -and $_.Publisher -match 'Electronic Arts|EA Swiss|Codemasters|iRacing|Sector3|KW Studios|BeamNG|Kunos|Reiza|Studio 397|Motorsport Games|Straight4' }) {
    $Games.Add([pscustomobject]@{ Source = 'Uninstall list'; Id = ''; Name = $i.DisplayName; Path = $i.InstallLocation.Trim('"') })
}
W "- Games found through launchers: $($Games.Count) (full list in listings\games.txt)"
$Games | Sort-Object Name | ForEach-Object { "{0,-16} {1,-10} {2}  |  {3}" -f $_.Source, $_.Id, $_.Name, $_.Path } |
    Set-Content -LiteralPath (Join-Path $Listings 'games.txt') -Encoding UTF8
Ans 'Steam store data reports VR support for your games' 'Not covered' 'This needs Steam''s online store data; milestone 1 reads it. The installed list is in listings\games.txt.'

# ---------- Sims ----------
Step 'Sims: install folders, anti-cheat, config files'
Hd 'Sims'
$AntiCheat = 'easyanticheat|eaanticheat|battleye|anticheat|javelin|vanguard'
$Sims = @(
    @{ Name = 'Assetto Corsa';        Match = '^Assetto Corsa$|^assettocorsa$';   Docs = @('Assetto Corsa') },
    @{ Name = 'ACC';                  Match = 'Competizione';                     Docs = @('Assetto Corsa Competizione') },
    @{ Name = 'Le Mans Ultimate';     Match = 'Le Mans Ultimate';                 Docs = @(); Game = @('UserData') },
    @{ Name = 'Automobilista 2';      Match = 'Automobilista 2';                  Docs = @('Automobilista 2') },
    @{ Name = 'EA Sports WRC';        Match = 'EA SPORTS.{0,3} WRC|^WRC$';         Docs = @('My Games\WRC', 'My Games\EA SPORTS WRC') },
    @{ Name = 'RaceRoom';             Match = 'RaceRoom';                         Docs = @('My Games\SimBin') },
    @{ Name = 'iRacing';              Match = '^iRacing';                         Docs = @('iRacing') },
    @{ Name = 'AC EVO';               Match = 'Assetto Corsa EVO';                Docs = @('ACE', 'Assetto Corsa EVO', 'ACEVO'); Local = @('ACE', 'AC2', 'acevo') },
    @{ Name = 'rFactor 2';            Match = '^rFactor 2$';                      Docs = @(); Game = @('UserData\player', 'UserData\Config') },
    @{ Name = 'DiRT Rally 2.0';       Match = 'DiRT Rally 2\.0';                  Docs = @('My Games\DiRT Rally 2.0') },
    @{ Name = 'F1 25';                Match = '^F1.{0,3} 25';                      Docs = @('My Games\F1 25') },
    @{ Name = 'BeamNG.drive';         Match = 'BeamNG';                           Docs = @(); Local = @('BeamNG.drive', 'BeamNG') },
    @{ Name = 'Project Motor Racing'; Match = 'Project Motor Racing';             Docs = @('My Games\ProjectMotorRacing', 'My Games\Project Motor Racing') }
)
$simTable = New-Object System.Collections.Generic.List[string]
$cfgNotes = New-Object System.Collections.Generic.List[string]
$acNotes  = New-Object System.Collections.Generic.List[string]
$SimDirs  = @{}
foreach ($s in $Sims) {
    $hits = @($Games | Where-Object { $_.Path -and (Test-Path -LiteralPath $_.Path) } |
        Where-Object { $_.Name -match $s.Match -or (Split-Path $_.Path -Leaf) -match $s.Match })
    if ($s.Name -eq 'iRacing' -and -not $hits) {
        $def = 'C:\Program Files (x86)\iRacing'
        if (Test-Path -LiteralPath $def) { $hits = @([pscustomobject]@{ Source = 'Default folder'; Path = $def }) }
    }
    $paths = @($hits | ForEach-Object Path | Sort-Object -Unique)
    $SimDirs[$s.Name] = $paths
    $ac = @(); $oc = @(); $copied = 0
    foreach ($p in $paths) {
        $ac += @(Get-ChildItem -LiteralPath $p -Recurse -Depth 3 -Force -ErrorAction SilentlyContinue | Where-Object { $_.Name -match $AntiCheat } | ForEach-Object { $_.Name } | Sort-Object -Unique)
        foreach ($dll in Get-ChildItem -LiteralPath $p -Recurse -Depth 4 -Filter 'openvr_api.dll' -File -ErrorAction SilentlyContinue) {
            $oc += "$($dll.FullName.Substring($p.Length)) [$(Get-Ver $dll.FullName)]"
        }
        foreach ($ini in Get-ChildItem -LiteralPath $p -Recurse -Depth 4 -Filter 'opencomposite.ini' -File -ErrorAction SilentlyContinue) {
            Copy-One $ini.FullName "sims\$($s.Name)\opencomposite" | Out-Null; $oc += "opencomposite.ini at $($ini.FullName.Substring($p.Length))"
        }
        foreach ($sub in @($s.Game)) {
            if (-not $sub) { continue }
            $d = Join-Path $p $sub
            $copied += (Copy-Configs $d "sims\$($s.Name)\game\$sub" 4).Count
            if (Test-Path -LiteralPath $d) { $cfgNotes.Add("- $($s.Name): $d") }
        }
        Save-Listing $p "sim-$($s.Name)-install" 2 | Out-Null
    }
    foreach ($doc in @($s.Docs)) {
        $d = Join-Path $Docs $doc
        if (Test-Path -LiteralPath $d) {
            $copied += (Copy-Configs $d "sims\$($s.Name)\documents\$doc" 4).Count
            Save-Listing $d "sim-$($s.Name)-documents-$doc" 4 | Out-Null
            $cfgNotes.Add("- $($s.Name): $d")
        }
    }
    foreach ($loc in @($s.Local)) {
        if (-not $loc) { continue }
        $d = Join-Path $Local $loc
        if (Test-Path -LiteralPath $d) {
            $copied += (Copy-Configs $d "sims\$($s.Name)\localappdata\$loc" 5).Count
            Save-Listing $d "sim-$($s.Name)-localappdata-$loc" 4 | Out-Null
            $cfgNotes.Add("- $($s.Name): $d")
        }
    }
    $state = if ($paths) { $paths -join '; ' } else { 'not found' }
    $acTxt = if ($ac) { ($ac | Sort-Object -Unique) -join ', ' } else { 'none found' }
    $ocTxt = if ($oc) { $oc -join '; ' } else { 'none' }
    $simTable.Add("| $($s.Name) | $state | $acTxt | $ocTxt | $copied |")
}
W '| Sim | Install folder | Anti-cheat files | openvr_api.dll / OpenComposite | Config files copied |'
W '| --- | --- | --- | --- | --- |'
foreach ($row in $simTable) { W $row }
W
W 'Config folders found (copies are in files\sims\):'
foreach ($c in $cfgNotes) { W $c }
W
W "Top-level folders in Documents\My Games and in LOCALAPPDATA are in listings\ (useful if a sim keeps settings somewhere unexpected)."
Get-ChildItem -LiteralPath (Join-Path $Docs 'My Games') -Directory -ErrorAction SilentlyContinue | ForEach-Object Name | Set-Content -LiteralPath (Join-Path $Listings 'documents-my-games.txt') -Encoding UTF8
Get-ChildItem -LiteralPath $Docs -Directory -ErrorAction SilentlyContinue | ForEach-Object Name | Set-Content -LiteralPath (Join-Path $Listings 'documents-top.txt') -Encoding UTF8
Get-ChildItem -LiteralPath $Local -Directory -ErrorAction SilentlyContinue | ForEach-Object Name | Set-Content -LiteralPath (Join-Path $Listings 'localappdata-top.txt') -Encoding UTF8

# Game Bar recognition per sim
W
W 'Does Windows (Game Bar) recognise each sim as a game?'
foreach ($s in $Sims) {
    $dirs = @($SimDirs[$s.Name])
    if (-not $dirs) { continue }
    $seen = @($gameCfg | Where-Object { $g = $_; $dirs | Where-Object { $g -like "$_*" } })
    W "- $($s.Name): $(if ($seen) { 'yes (' + (($seen | ForEach-Object { Split-Path $_ -Leaf }) -join ', ') + ')' } else { 'not yet' })"
}
Ans 'Whether Game Bar recognises each of your sims as a game' 'Answered' 'See the Sims section. Not yet usually means the sim has not been played since Game Bar was installed.'
Ans 'Each sim''s real config paths and keys' 'Partly' 'Paths and copies are in the Sims section and files\sims\. Keys come from reading those copies; I''ll go through them with you.'
Ans 'Which LMU files mix graphics with controls' 'Partly' 'LMU''s UserData copies are in files\sims\Le Mans Ultimate\. Reading them answers this.'
Ans 'Anti-cheat status for iRacing, AC EVO, RaceRoom, PMR' 'Partly' 'Anti-cheat files found in each install folder are in the Sims table. Whether XRFrameTools or VDXR load under LMU''s EAC needs a live test.'
Ans 'Pinning a sim to the cache cores is safe under LMU and iRacing anti-cheat' 'Needs research' 'Not something a scan can answer.'

# ---------- Assetto Corsa stack ----------
Step 'Assetto Corsa: Content Manager, CSP, Pure'
Hd 'Assetto Corsa stack'
$acRoot = @($SimDirs['Assetto Corsa'])[0]
$acDocs = Join-Path $Docs 'Assetto Corsa'
W "- Documents folder: $Docs (moved by OneDrive: $(Yes ($Docs -match 'OneDrive')))"
if ($acRoot) {
    W "- AC root: $acRoot"
    $dw = Join-Path $acRoot 'dwrite.dll'
    W "- CSP dwrite.dll: $(if (Test-Path -LiteralPath $dw) { Get-Ver $dw } else { 'not found' })"
    W "- CSP extension folder: $(Yes (Test-Path -LiteralPath (Join-Path $acRoot 'extension')))"
    $pure = @(Get-ChildItem -LiteralPath (Join-Path $acRoot 'extension') -Recurse -Depth 4 -Filter 'pure_config.ini' -File -ErrorAction SilentlyContinue)
    foreach ($p in $pure) { W "- Pure config: $($p.FullName)"; Copy-One $p.FullName 'sims\Assetto Corsa\pure' | Out-Null }
    if (-not $pure) { W '- Pure config: not found' }
    $pureDirs = @(Get-ChildItem -LiteralPath (Join-Path $acRoot 'extension') -Recurse -Depth 3 -Directory -ErrorAction SilentlyContinue | Where-Object Name -match '^pure$')
    foreach ($d in $pureDirs) { Save-Listing $d.FullName "ac-pure-$(Safe $d.Parent.Name)" 3 | Out-Null; W "- Pure folder: $($d.FullName) (listing saved)" }
    $pp = Join-Path $acRoot 'system\cfg\ppfilters'
    $filters = @(Get-ChildItem -LiteralPath $pp -Filter '*.ini' -File -ErrorAction SilentlyContinue | ForEach-Object BaseName)
    W "- PP filters installed: $($filters.Count) ($($filters -join ', '))"
} else { W '- AC root not found' }
$cspLog = Join-Path $acDocs 'logs\custom_shaders_patch.log'
if (Test-Path -LiteralPath $cspLog) {
    W '- CSP log, first lines:'
    foreach ($l in Get-Content -LiteralPath $cspLog -TotalCount 5 -Encoding UTF8 -ErrorAction SilentlyContinue) { W "    $l" }
} else { W '- CSP log: not found yet (it appears after the first run with CSP)' }
$cmData = Join-Path $Local 'AcTools Content Manager'
if (Test-Path -LiteralPath $cmData) {
    $n = (Copy-Configs $cmData 'content-manager' 3 400).Count
    W "- Content Manager data: $cmData ($n settings files copied; listing in $(Save-Listing $cmData 'content-manager' 3))"
} else { W '- Content Manager data folder: not found' }
$cmExe = @($Procs | Where-Object { $_.ProcessName -eq 'Content Manager' -and $_.Path } | ForEach-Object Path)
$drives = @(Get-PSDrive -PSProvider FileSystem -ErrorAction SilentlyContinue | Where-Object { $_.Root -match '^[A-Z]:\\$' -and $_.Used } | ForEach-Object Root)
foreach ($root in @($acRoot, (Join-Path $env:USERPROFILE 'Desktop'), (Join-Path $env:USERPROFILE 'Downloads'), $Docs) + $drives) {
    if ($root -and (Test-Path -LiteralPath $root)) {
        $cmExe += @(Get-ChildItem -LiteralPath $root -Recurse -Depth 2 -Filter 'Content Manager*.exe' -File -ErrorAction SilentlyContinue | ForEach-Object FullName)
    }
}
foreach ($e in ($cmExe | Sort-Object -Unique)) { W "- Content Manager.exe: $e [$(Get-Ver $e)]" }
if (-not $cmExe) { W '- Content Manager.exe: not found in the usual places (it is portable; the full drive scan comes in milestone 1)' }
Ans 'Where CM keeps its Video and CSP presets, and their format' 'Partly' 'CM''s data folder is copied to files\content-manager\ with a full listing. Presets folders show there.'
Ans 'Where Pure records its version, and CSP versions each Pure supports' 'Partly' 'Pure''s config and folder listing are saved. The supported CSP range needs Pure''s release notes.'
Ans 'Where CM stores the selected PP filter' 'Partly' 'Likely video.ini in Documents\Assetto Corsa\cfg (copied). Confirm by switching filter in CM and running again.'
Ans 'Whether CM rewrites video.ini or CSP settings on start' 'Needs a live test' 'Run this before and after opening CM and compare the copies.'
Ans 'Which pages CM Lite hides; CSP preview from zip; CSP OpenXR output' 'Needs a live test' 'These need CM open.'

# ---------- XRFrameTools ----------
Step 'XRFrameTools'
Hd 'XRFrameTools'
$xft = @($layers | Where-Object { $_.Name -match 'frametools|XRFrameTools' -or $_.Json -match 'XRFrameTools' })
foreach ($l in $xft) { W "- Layer: $($l.Name) at $($l.Json) (value $($l.Off))" }
foreach ($i in $Installed | Where-Object { $_.DisplayName -match 'XRFrameTools' }) { W "- Installed: $($i.DisplayName) $($i.DisplayVersion)" }
$xftDirs = @()
foreach ($root in $Local, $Roam, $Docs, $PData) {
    $xftDirs += @(Get-ChildItem -LiteralPath $root -Directory -Force -ErrorAction SilentlyContinue | Where-Object Name -match 'XRFrameTools' | ForEach-Object FullName)
}
if (-not $xft -and -not $xftDirs) { W '- Not found (no layer, no folder)' }
foreach ($d in $xftDirs) {
    $logs = @(Get-ChildItem -LiteralPath $d -Recurse -Depth 3 -File -ErrorAction SilentlyContinue | Where-Object { $_.Extension -match 'bin|csv|log|xrft' } | Sort-Object LastWriteTime -Descending)
    W "- Folder: $d, $($logs.Count) log files (types: $((($logs | ForEach-Object Extension) | Sort-Object -Unique) -join ', '))"
    $newest = $logs | Select-Object -First 1
    if ($newest -and $newest.Length -lt 5MB) { Copy-One $newest.FullName 'xrframetools-newest-log' | Out-Null; W "    - newest copied: $($newest.Name)" }
    Save-Listing $d ('xrframetools-' + (Safe (Split-Path $d -Leaf))) 3 | Out-Null
}
Ans 'Where XRFrameTools keeps its logs; readable without Convert to CSV; which titles report GPU time' $(if ($xftDirs) { 'Partly' } else { 'Unclear' }) $(if ($xftDirs) { "Log folders: $($xftDirs -join '; '). The newest log is copied so I can check its format." } else { 'No XRFrameTools folder found. It may not be installed yet.' })

# ---------- UEVR and Unreal games ----------
Step 'UEVR profiles and Unreal games'
Hd 'UEVR'
$uevr = Join-Path $Roam 'UnrealVRMod'
if (Test-Path -LiteralPath $uevr) {
    $profiles = @(Get-ChildItem -LiteralPath $uevr -Directory -ErrorAction SilentlyContinue)
    W "- Profile folders in $($uevr): $($profiles.Count)"
    $keys = @()
    foreach ($p in $profiles) {
        $cfg = Join-Path $p.FullName 'config.txt'
        if (Copy-One $cfg "uevr\$($p.Name)") {
            $keys += @(Get-Content -LiteralPath $cfg -ErrorAction SilentlyContinue | ForEach-Object { if ($_ -match '^\s*([^=]*(resolution|scale)[^=]*)=') { $Matches[1].Trim() } })
        }
        W "    - $($p.Name)"
    }
    $keys = @($keys | Sort-Object -Unique)
    W "- Keys mentioning resolution or scale: $($keys -join ', ')"
    Ans 'UEVR resolution-scale key in config.txt' $(if ($keys) { 'Answered' } else { 'Unclear' }) $(if ($keys) { "Keys seen: $($keys -join ', ')." } else { 'No profile config.txt mentions resolution or scale yet.' })
} else {
    W '- No UEVR profile folder yet'
    Ans 'UEVR resolution-scale key in config.txt' 'Unclear' 'No UEVR profiles on this PC yet.'
}
Hd 'Unreal Engine games (launcher folders only; every drive comes in milestone 1)'
$ue = New-Object System.Collections.Generic.List[string]
foreach ($g in $Games | Where-Object { $_.Path -and (Test-Path -LiteralPath $_.Path) } | Sort-Object Path -Unique) {
    foreach ($exe in Get-ChildItem -LiteralPath $g.Path -Recurse -Depth 5 -Filter '*-Win64-Shipping.exe' -File -ErrorAction SilentlyContinue) {
        $v = (Get-Item -LiteralPath $exe.FullName).VersionInfo
        $ue.Add("| $($g.Name) | $($exe.Name) | $($v.FileVersion) | $($v.ProductVersion) |")
    }
}
if ($ue.Count) {
    W '| Game | Shipping exe | File version | Product version |'
    W '| --- | --- | --- | --- |'
    foreach ($row in $ue) { W $row }
} else { W '- No Unreal shipping exes found in launcher folders.' }
Ans 'Reading each Unreal game''s engine version from its .exe' $(if ($ue.Count) { 'Partly' } else { 'Unclear' }) "$($ue.Count) Unreal games found. Check the table: if the versions look like 4.xx or 5.x, the .exe gives the engine version."
Ans 'Permission or a feed from uevr-profiles.com' 'Not covered' 'Needs an email to the site maintainer, not a scan.'

# ---------- write the report ----------
Step 'Writing report'
$top = New-Object System.Text.StringBuilder
[void]$top.AppendLine('# VR Auto-Config discovery report')
[void]$top.AppendLine()
[void]$top.AppendLine("Run on $(Get-Date -Format 'yyyy-MM-dd HH:mm') on $env:COMPUTERNAME. Read-only: nothing on this PC was changed.")
[void]$top.AppendLine()
[void]$top.AppendLine('Note: copies of your config files are in files\. Files that might hold sign-in details were skipped, but look before sharing the folder.')
[void]$top.AppendLine()
[void]$top.AppendLine('## Checklist from the plan')
[void]$top.AppendLine()
[void]$top.AppendLine('| Item | Status | What this run found |')
[void]$top.AppendLine('| --- | --- | --- |')
foreach ($chk in $Checks) { [void]$top.AppendLine("| $($chk.Item) | $($chk.Status) | $(($chk.Detail -replace '\|', '/') -replace "`r?`n", ' ') |") }
$reportFile = Join-Path $Out 'report.md'
($top.ToString() + $Rpt.ToString()) | Set-Content -LiteralPath $reportFile -Encoding UTF8

Write-Host ''
Write-Host "Done. Report: $reportFile"
Write-Host 'Nothing on your PC was changed.'
Write-Host "REPORT: $reportFile"   # the app reads this line
if (-not $NoOpen) { Invoke-Item -LiteralPath $Out }   # opens the report folder in Explorer
