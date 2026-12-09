"""1.1.4: under WSL2 the real whole-PC CPU comes from the hypervisor counters (Microsoft's guidance),
the miner's share from Linux; Windows' own Processor counter misses most of the VM's load."""
import time
import unittest

from siwdash.winmetrics import MachineMetrics


def mm(win):
    m = MachineMetrics.__new__(MachineMetrics)
    m.win, m.win_error, m.wsl, m.gpu, m.idle = dict(win, received=time.time()), None, True, None, (None, 0)
    return m


LINUX = {"proc": {"cpu_pct": 39.6}, "cores": [0] * 12, "mem": {}}


class HyperVTests(unittest.TestCase):
    def test_uses_hypervisor_total_and_linux_miner_share(self):
        # numbers read on Nancy's PC on 2026-12-10 05:44 (Processor time 27 %, VmmemWSL 290 % of one CPU,
        # hypervisor total 55 %, root VPs 14 %), miner limited to 4.8 of 12 CPUs
        out = mm({"ncpu": 12, "cpu_total": 27.4, "vm_cpu": 24.2, "hv_total": 55.4, "hv_root": 14.5}).snapshot(LINUX)
        self.assertEqual(out["cpu_src"], "hyperv")
        self.assertAlmostEqual(out["cpu_total"], 55.4)
        self.assertAlmostEqual(out["miner_cpu"], 39.6)
        self.assertAlmostEqual(out["others_cpu"], 3.2, places=1)     # Windows programs, same rule as before 1.1.4
        self.assertAlmostEqual(out["vm_overhead_cpu"], 12.6, places=1)   # the rest: the Linux VM's own overhead
        self.assertAlmostEqual(out["miner_cpu"] + out["others_cpu"] + out["vm_overhead_cpu"], out["cpu_total"], places=6)

    def test_failure_control_without_hypervisor_counters_falls_back(self):
        out = mm({"ncpu": 12, "cpu_total": 27.4, "vm_cpu": 24.2}).snapshot(LINUX)
        self.assertEqual(out["cpu_src"], "windows")
        self.assertAlmostEqual(out["cpu_total"], 27.4)

    def test_wsl_with_fewer_cpus_is_converted_to_the_whole_pc(self):
        lin = {"proc": {"cpu_pct": 50.0}, "cores": [0] * 8, "mem": {}}   # 4 of 8 WSL CPUs = 4 of 16 PC CPUs
        out = mm({"ncpu": 16, "hv_total": 40.0}).snapshot(lin)
        self.assertAlmostEqual(out["miner_cpu"], 25.0)

    def test_bad_value_is_ignored(self):
        out = mm({"ncpu": 12, "cpu_total": 27.4, "vm_cpu": 24.2, "hv_total": 900}).snapshot(LINUX)
        self.assertEqual(out["cpu_src"], "windows")


class SamplerScriptTests(unittest.TestCase):
    def test_hypervisor_paths_are_matched_before_the_generic_processor_path(self):
        # the first 1.1.4 build matched the hypervisor counter with '*processor(_total)*' and lost it
        from siwdash.winmetrics import PS_LOOP
        self.assertLess(PS_LOOP.index("hypervisor logical processor(_total)"), PS_LOOP.index("'*\\processor(_total)*'"))

    def test_language_neutral_wmi_class_is_tried_first(self):
        from siwdash.winmetrics import PS_LOOP
        self.assertLess(PS_LOOP.index("Win32_PerfFormattedData_HvStats_HyperVHypervisorLogicalProcessor"),
                        PS_LOOP.index("Get-Counter $hv"))

    def test_miner_stopped_still_shows_the_real_total(self):
        out = mm({"ncpu": 12, "cpu_total": 3.0, "vm_cpu": 0.5, "hv_total": 6.0}).snapshot({"proc": {}, "cores": [0] * 12, "mem": {}})
        self.assertEqual(out["cpu_src"], "hyperv")
        self.assertAlmostEqual(out["cpu_total"], 6.0)
        self.assertAlmostEqual(out["miner_cpu"], 0.0)
