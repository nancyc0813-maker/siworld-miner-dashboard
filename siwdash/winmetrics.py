"""Whole-machine metrics. Under WSL2 the Windows host load is invisible in /proc, so a single
long-running powershell.exe samples Windows performance counters and the user's idle time and
prints one JSON line per sample. GPU utilisation/temperature come from nvidia-smi when present.
All fields are optional; anything that cannot be read is reported as None."""
import json
import os
import shutil
import subprocess
import threading
import time

from .alerts import _interop_env, find_powershell, is_wsl

PS_LOOP = r"""
$ErrorActionPreference = 'SilentlyContinue'
Add-Type -TypeDefinition @"
using System; using System.Runtime.InteropServices;
public static class SiwIdle {
  [StructLayout(LayoutKind.Sequential)] struct LII { public uint cbSize; public uint dwTime; }
  [DllImport("user32.dll")] static extern bool GetLastInputInfo(ref LII p);
  public static double Seconds() { LII l = new LII(); l.cbSize = (uint)Marshal.SizeOf(l);
    if (!GetLastInputInfo(ref l)) return -1; return ((uint)Environment.TickCount - l.dwTime) / 1000.0; }
}
"@
# 1.1.5: CPU temperature without installing anything. Windows lets only drivers read the CPU's sensors, so
# this reads what a monitoring app the user ALREADY runs publishes: HWiNFO's shared memory (layout as
# documented by namazso's HWiNFOSharedMem reimplementation), AIDA64's shared memory, or LibreHardwareMonitor /
# OpenHardwareMonitor over WMI (below). Read only; nothing is installed or started.
$tempOk = $true
try { Add-Type -ReferencedAssemblies System.Core -TypeDefinition @"
using System; using System.IO.MemoryMappedFiles; using System.Text; using System.Text.RegularExpressions;
public static class SiwTemp {
  public static double Hwinfo() {
    try { using (var m = MemoryMappedFile.OpenExisting("Global\\HWiNFO_SENS_SM2", MemoryMappedFileRights.Read))
          using (var v = m.CreateViewAccessor(0, 0, MemoryMappedFileAccess.Read)) {
      if (v.ReadUInt32(0) != 0x53695748u) return -1;
      uint off = v.ReadUInt32(0x20), size = v.ReadUInt32(0x24), n = v.ReadUInt32(0x28);
      if (size < 0x13C || n > 4096) return -1;
      double best = -1; var name = new byte[128];
      for (uint i = 0; i < n; i++) {
        long e = off + (long)i * size;
        if (v.ReadUInt32(e) != 1) continue;                       // 1 = temperature
        v.ReadArray(e + 0x0C, name, 0, 128);
        string s = Encoding.ASCII.GetString(name).Split('\0')[0];
        if (!Regex.IsMatch(s, "^(CPU Package|CPU \\(Tctl/Tdie\\)|Core Max|CPU Die)", RegexOptions.IgnoreCase)) continue;
        double t = v.ReadDouble(e + 0x11C);
        if (t > 0 && t < 125 && t > best) best = t;
      }
      return best; } } catch { return -1; }
  }
  public static double Aida64() {
    try { using (var m = MemoryMappedFile.OpenExisting("AIDA64_SensorValues", MemoryMappedFileRights.Read))
          using (var v = m.CreateViewAccessor(0, 0, MemoryMappedFileAccess.Read)) {
      int len = (int)Math.Min(v.Capacity, 65536); var b = new byte[len]; v.ReadArray(0, b, 0, len);
      string x = Encoding.ASCII.GetString(b).Split('\0')[0];
      var mm = Regex.Match(x, "<temp><id>(TCPUPKG|TCPU)</id><label>[^<]*</label><value>([0-9.]+)</value>");
      if (mm.Success) return double.Parse(mm.Groups[2].Value, System.Globalization.CultureInfo.InvariantCulture);
      return -1; } } catch { return -1; }
  }
}
"@ } catch { $tempOk = $false }
$ncpu = (Get-CimInstance Win32_ComputerSystem).NumberOfLogicalProcessors
$totalMB = [math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1MB)
$paths = @('\Processor(_Total)\% Processor Time', '\Memory\Available MBytes', '\Process(vmmem*)\% Processor Time')
# With WSL2 the PC runs under Hyper-V: Windows' own "\Processor" counters only see the Windows side and miss
# most of what the Linux VM (the miner) uses. Microsoft's guidance is to measure the real CPU with the
# hypervisor's Logical Processor counters; they are readable without admin rights. Used when present.
# Read through WMI first: its class name is the same on every Windows language (counter paths are translated).
$hvClass = 'Win32_PerfFormattedData_HvStats_HyperVHypervisorLogicalProcessor'
$hvCim = $false
try { $null = Get-CimInstance -ClassName $hvClass -Filter "Name='_Total'" -ErrorAction Stop; $hvCim = $true } catch {}
$utilOk = $true
if (-not $hvCim) { $hv = '\Hyper-V Hypervisor Logical Processor(_Total)\% Total Run Time'; try { $null = Get-Counter $hv -MaxSamples 1 -ErrorAction Stop; $paths += $hv } catch {} }
$lhm = $null
foreach ($ns in 'root/LibreHardwareMonitor','root/OpenHardwareMonitor') { if (Get-CimInstance -Namespace $ns -ClassName Sensor -ErrorAction SilentlyContinue | Select-Object -First 1) { $lhm = $ns; break } }
$acpi = [bool](Get-CimInstance -Namespace root/wmi -ClassName MSAcpi_ThermalZoneTemperature -ErrorAction SilentlyContinue | Select-Object -First 1)
$interval = [int]$env:SIWDASH_WIN_INTERVAL; if ($interval -lt 2) { $interval = 4 }
# Exit when the dashboard goes away: it sends a heartbeat line on stdin every few
# seconds; EOF or 60 s of silence ends this loop (no orphaned samplers).
$in = [Console]::OpenStandardInput(); $buf = New-Object byte[] 256
$hb = $in.ReadAsync($buf, 0, 256); $lastHb = [DateTime]::UtcNow
while ($true) {
  while ($hb.IsCompleted) {
    if ($hb.IsFaulted -or $hb.Result -le 0) { exit 0 }
    $lastHb = [DateTime]::UtcNow; $hb = $in.ReadAsync($buf, 0, 256)
  }
  if (([DateTime]::UtcNow - $lastHb).TotalSeconds -gt 60) { exit 0 }
  $o = @{ ncpu = $ncpu; mem_total_mb = $totalMB }
  $s = (Get-Counter $paths -SampleInterval 1).CounterSamples
  $vm = 0
  foreach ($x in $s) {
    # the hypervisor paths also contain "processor(_total)": match them first
    if ($x.Path -like '*hypervisor logical processor(_total)*') { $o.hv_total = $x.CookedValue }
    elseif ($x.Path -like '*\processor(_total)*') { $o.cpu_total = $x.CookedValue }
    elseif ($x.Path -like '*available mbytes*') { $o.mem_avail_mb = $x.CookedValue }
    elseif ($x.Path -like '*process(vmmem*') { $vm += $x.CookedValue }
  }
  $o.vm_cpu = $vm / [math]::Max(1, $ncpu)
  if ($hvCim) { try { $o.hv_total = [double](Get-CimInstance -ClassName $hvClass -Filter "Name='_Total'" -ErrorAction Stop).PercentTotalRunTime } catch {} }
  # what Task Manager shows (frequency-scaled "utility"), for comparison in reports only
  # and whether Windows is holding the CPU below its full speed (heat or power limits): no driver needed
  if ($utilOk) { try { $pi = Get-CimInstance -ClassName Win32_PerfFormattedData_Counters_ProcessorInformation -Filter "Name='_Total'" -ErrorAction Stop
    $o.util = [double]$pi.PercentProcessorUtility; $o.perf_limit = [double]$pi.PercentPerformanceLimit; $o.max_freq_pct = [double]$pi.PercentofMaximumFrequency } catch { $utilOk = $false } }
  # Same method as Task Manager: add up the processes on EACH engine, then take the busiest engine.
  # (Summing every instance of every engine/adapter over-counts: two 3D engines or iGPU+dGPU gave >100%.)
  $g = $null; try { $g = (Get-Counter '\GPU Engine(*engtype_3D)\Utilization Percentage' -ErrorAction Stop).CounterSamples } catch {}
  if ($g) {
    # Not counted: the desktop compositor and WebView2/Edge app windows, i.e. this dashboard's own
    # animations (they made an idle PC look "GPU busy" and paused mining).
    $ex = @{}; Get-Process -Name dwm, msedgewebview2, SIWORLD-Miner -ErrorAction SilentlyContinue | ForEach-Object { $ex[[string]$_.Id] = 1 }
    $per = @{}
    foreach ($x in $g) {
      if ($x.InstanceName -match '^pid_(\d+)_' -and $ex.ContainsKey($Matches[1])) { continue }
      $k = $x.InstanceName; if ($k -match '(luid_0x[0-9a-f]+_0x[0-9a-f]+_phys_\d+_eng_\d+)') { $k = $Matches[1] }
      $per[$k] = [double]$per[$k] + [double]$x.CookedValue
    }
    $mx = ($per.Values | Measure-Object -Maximum).Maximum
    if ($null -eq $mx) { $mx = 0 }
    $o.gpu3d = [math]::Round([math]::Max(0, [math]::Min(100, [double]$mx)), 1)
  }
  $o.idle_s = [SiwIdle]::Seconds()
  $nloop = [int]$nloop + 1
  if (-not $lhm -and ($nloop % 15) -eq 0) { foreach ($ns in 'root/LibreHardwareMonitor','root/OpenHardwareMonitor') { if (Get-CimInstance -Namespace $ns -ClassName Sensor -ErrorAction SilentlyContinue | Select-Object -First 1) { $lhm = $ns; break } } }
  # 1.1.7: the dashboard's own temperature component (SYSTEM task, see siwdash/wintemp) comes first when fresh
  $own = Join-Path $env:ProgramData 'SIWORLD Miner\cpu-temp.json'
  if (Test-Path $own) { try { $j = Get-Content $own -Raw | ConvertFrom-Json; if ($j.temp -and (([DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds() - $j.ts) -lt 20000)) { $o.cpu_temp = [double]$j.temp; $o.cpu_temp_src = 'siwtemp' } } catch {} }
  if ($tempOk -and -not $o.cpu_temp) { $ht = [SiwTemp]::Hwinfo(); if ($ht -gt 0) { $o.cpu_temp = $ht; $o.cpu_temp_src = 'hwinfo' } else { $at = [SiwTemp]::Aida64(); if ($at -gt 0) { $o.cpu_temp = $at; $o.cpu_temp_src = 'aida64' } } }
  if ($o.cpu_temp) { }
  elseif ($lhm) { $t = Get-CimInstance -Namespace $lhm -ClassName Sensor -Filter "SensorType='Temperature'" | Where-Object { $_.Name -match 'CPU Package|Tctl|Core Max|CPU Core' } | Measure-Object Value -Maximum; if ($t.Count) { $o.cpu_temp = $t.Maximum; $o.cpu_temp_src = $lhm } }
  elseif ($acpi) { $t = Get-CimInstance -Namespace root/wmi -ClassName MSAcpi_ThermalZoneTemperature | Measure-Object CurrentTemperature -Maximum; if ($t.Count -and ($t.Maximum / 10 - 273.15) -ge 30) { $o.cpu_temp = [math]::Round($t.Maximum / 10 - 273.15, 1); $o.cpu_temp_src = 'acpi' } }
  $o.ts = [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds()
  [Console]::Out.WriteLine(($o | ConvertTo-Json -Compress))
  [Console]::Out.Flush()
  # between full samples, report only the input idle time once a second (cheap): the throttle then sees
  # "the user is back" within about a second instead of waiting for the next full sample
  for ($i = 0; $i -lt $interval; $i++) {
    Start-Sleep -Seconds 1
    $q = @{ idle_only = 1; idle_s = [SiwIdle]::Seconds(); ts = [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds() }
    [Console]::Out.WriteLine(($q | ConvertTo-Json -Compress))
    [Console]::Out.Flush()
  }
}
"""


def find_nvidia_smi():
    for p in ("/usr/lib/wsl/lib/nvidia-smi", shutil.which("nvidia-smi") or ""):
        if p and os.path.exists(p):
            return p
    return None


class MachineMetrics:
    def __init__(self, cfg):
        self.cfg = cfg
        self.win = None          # latest Windows sample
        self.idle = (None, 0)    # (input idle seconds, received) from the once-a-second idle line
        self.gpu_hist = []       # last Windows GPU readings: a single spike must not pause mining
        self.win_error = None
        self.gpu = None          # {util, temp, name}
        self.proc = None
        self.stop = threading.Event()
        self.nvsmi = find_nvidia_smi()
        self.wsl = is_wsl()

    def start(self):
        if self.wsl and self.cfg["throttle"].get("windows_metrics", True) and find_powershell():
            threading.Thread(target=self._win_loop, daemon=True).start()
        if self.nvsmi:
            threading.Thread(target=self._gpu_loop, daemon=True).start()

    def _heartbeat(self, proc):
        while proc.poll() is None and not self.stop.is_set():
            try:
                proc.stdin.write("hb\n")
                proc.stdin.flush()
            except (OSError, ValueError):
                return
            self.stop.wait(10)

    def shutdown(self):
        self.stop.set()
        p = self.proc
        if p and p.poll() is None:
            try:
                p.stdin.close()
            except Exception:
                pass
            try:
                p.terminate()
            except Exception:
                pass

    def _win_loop(self):
        while not self.stop.is_set():
            env = _interop_env()
            env["SIWDASH_WIN_INTERVAL"] = "4"
            env["WSLENV"] = ":".join(filter(None, [env.get("WSLENV", ""), "SIWDASH_WIN_INTERVAL"]))
            try:
                self.proc = subprocess.Popen([find_powershell(), "-NoProfile", "-NonInteractive", "-Command", PS_LOOP],
                                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.PIPE,
                                             env=env, text=True, bufsize=1)
                threading.Thread(target=self._heartbeat, args=(self.proc,), daemon=True).start()
                for line in self.proc.stdout:
                    line = line.strip()
                    if line.startswith("{"):
                        try:
                            d = json.loads(line)
                        except ValueError:
                            continue
                        d["received"] = time.time()
                        if isinstance(d.get("idle_s"), (int, float)) and d["idle_s"] < 0:
                            d["idle_s"] = None
                        self.idle = (d.get("idle_s"), d["received"])
                        if d.get("idle_only"):
                            continue
                        if isinstance(d.get("gpu3d"), (int, float)):
                            self.gpu_hist = (self.gpu_hist + [float(d["gpu3d"])])[-3:]
                            d["gpu3d_raw"] = d["gpu3d"]
                            d["gpu3d"] = sorted(self.gpu_hist)[len(self.gpu_hist) // 2]  # median of last 3
                        self.win, self.win_error = d, None
                self.win_error = "powershell sampler exited (%s)" % self.proc.wait()
            except OSError as e:
                self.win_error = str(e)
            self.stop.wait(30)

    def _gpu_loop(self):
        while not self.stop.is_set():
            try:
                p = subprocess.run([self.nvsmi, "--query-gpu=utilization.gpu,temperature.gpu,name", "--format=csv,noheader,nounits"],
                                   capture_output=True, text=True, timeout=10, stdin=subprocess.DEVNULL)
                if p.returncode == 0 and p.stdout.strip():
                    rows = [r.split(",") for r in p.stdout.strip().splitlines()]
                    util = max(float(r[0]) for r in rows if r[0].strip().replace(".", "").isdigit())
                    temp = max(float(r[1]) for r in rows if r[1].strip().replace(".", "").isdigit())
                    self.gpu = {"util": util, "temp": temp, "name": rows[0][2].strip(), "ts": time.time()}
            except (OSError, ValueError, subprocess.TimeoutExpired):
                pass
            self.stop.wait(10)

    def snapshot(self, linux_system):
        """Merge Windows (if fresh) and Linux numbers into one view, percentages of the whole machine."""
        now = time.time()
        w = self.win if self.win and now - self.win.get("received", 0) < 30 else None
        proc = (linux_system or {}).get("proc") or {}
        mem = (linux_system or {}).get("mem") or {}
        out = {"source": "windows" if w else "linux", "windows_error": self.win_error if self.wsl else None}
        if w:
            out["cpu_total"] = w.get("cpu_total")
            out["miner_cpu"] = w.get("vm_cpu")
            out["cpu_src"] = "windows"
            out["win_cpu_total"] = w.get("cpu_total")
            out["win_util"] = w.get("util")
            hv = w.get("hv_total")
            if isinstance(hv, (int, float)) and 0 <= hv <= 105:
                # 1.1.4: real whole-PC CPU from the hypervisor (what Microsoft says to use under Hyper-V/WSL2);
                # the miner's share measured inside Linux, where its limit is applied. Both are % of the PC.
                lin = len((linux_system or {}).get("cores") or []) or os.cpu_count() or 1
                win = w.get("ncpu") or lin           # WSL may be given fewer CPUs than Windows has
                out["cpu_total"] = min(100.0, float(hv))
                out["miner_cpu"] = min(out["cpu_total"], float(proc.get("cpu_pct") or 0.0) * lin / max(1, win))
                out["cpu_src"] = "hyperv"
                # other programs = Windows' own busy time minus the Linux VM (as before 1.1.4, so the yield rule
                # behaves the same); the rest of the whole-PC figure is the VM's own overhead, shown on its own
                if w.get("cpu_total") is not None:
                    out["others_cpu"] = max(0.0, float(w["cpu_total"]) - float(w.get("vm_cpu") or 0.0))
                    out["vm_overhead_cpu"] = max(0.0, out["cpu_total"] - out["miner_cpu"] - out["others_cpu"])
            out["mem_avail_bytes"] = (w.get("mem_avail_mb") or 0) * 1024 * 1024 if w.get("mem_avail_mb") is not None else None
            out["mem_total_bytes"] = (w.get("mem_total_mb") or 0) * 1024 * 1024 if w.get("mem_total_mb") else None
            out["idle_s"] = w.get("idle_s")
            iv, it = getattr(self, "idle", (None, 0))
            if now - it < 10:   # the once-a-second idle line is newer than the full sample
                out["idle_s"] = iv
            out["gpu"] = w.get("gpu3d")
            out["ncpu"] = w.get("ncpu")
        else:
            out["cpu_total"] = (linux_system or {}).get("cpu_total")
            out["miner_cpu"] = proc.get("cpu_pct")
            out["mem_avail_bytes"] = mem.get("available")
            out["mem_total_bytes"] = mem.get("total")
            out["idle_s"] = None
            out["gpu"] = None
            out["cpu_src"] = "linux"
            out["ncpu"] = len((linux_system or {}).get("cores") or []) or os.cpu_count()
        if "others_cpu" in out:
            pass
        elif out.get("cpu_total") is not None:
            out["others_cpu"] = max(0.0, out["cpu_total"] - (out.get("miner_cpu") or 0.0))
        else:
            out["others_cpu"] = None
        if self.gpu and now - self.gpu["ts"] < 60:
            # nvidia-smi counts the whole card (including this dashboard's own animations); use it for the
            # GPU load only when the per-process Windows counter is not available.
            if out.get("gpu") is None:
                out["gpu"] = self.gpu["util"]
            out["gpu_temp"] = self.gpu["temp"]
            out["gpu_name"] = self.gpu["name"]
        out["cpu_temp"] = (w or {}).get("cpu_temp") if (w or {}).get("cpu_temp") is not None else (linux_system or {}).get("temp_c")
        out["cpu_temp_src"] = (w or {}).get("cpu_temp_src") if (w or {}).get("cpu_temp") is not None else (
            "linux" if (linux_system or {}).get("temp_c") is not None else None)
        pl = (w or {}).get("perf_limit")
        out["perf_limit"] = float(pl) if isinstance(pl, (int, float)) and 0 <= pl <= 100 else None
        mf = (w or {}).get("max_freq_pct")
        out["max_freq_pct"] = float(mf) if isinstance(mf, (int, float)) and 0 <= mf <= 400 else None
        # measured inside Linux, where the CPU limit is applied: used to check that the limit really holds
        out["miner_proc_pct"] = proc.get("cpu_pct")
        out["linux_ncpu"] = len((linux_system or {}).get("cores") or []) or os.cpu_count()
        return out
