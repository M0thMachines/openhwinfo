# Synthetic hwmon tree test: k10temp/amdgpu power labels + amd_energy->W delta
import os, sys, time

root = os.path.join(os.path.dirname(__file__), "fakehwmon")
h3 = os.path.join(root, "hwmon3")   # k10temp with power (kernel >= 6.13 case)
h6 = os.path.join(root, "hwmon6")   # amdgpu power, unlabeled
h7 = os.path.join(root, "hwmon7")   # amd_energy energy counter
h8 = os.path.join(root, "hwmon8")   # fan controller with pwm duty
for d in (h3, h6, h7, h8):
    os.makedirs(d, exist_ok=True)

def w(d, fn, val):
    with open(os.path.join(d, fn), "w") as f:
        f.write(str(val))

w(h3, "name", "k10temp"); w(h3, "temp1_input", 41000); w(h3, "temp1_label", "Tdie")
w(h3, "power1_input", 65000000)                       # 65 W
w(h6, "name", "amdgpu"); w(h6, "temp1_input", 44000)
w(h6, "power1_input", 85000000)                       # 85 W
w(h7, "name", "amd_energy"); w(h7, "energy1_input", 1_000_000)  # 1000 J
w(h8, "name", "nct6798"); w(h8, "fan1_input", 1200)
w(h8, "pwm1", 128); w(h8, "pwm1_max", 255)           # ~50% duty

os.environ["OPENHWINFO_HWMON"] = root
sys.path.insert(0, os.path.dirname(__file__))
from ohi import sources

out = {}
sources._hwmon_sensors(out)
print("tick1:")
for k in sorted(out):
    g, n, u, v = out[k]
    print(f"  [{g}] {n} = {v:.2f} {u}")

w(h7, "energy1_input", 1_000_000 + 75_000)            # +75 J
time.sleep(1.05)
out2 = {}
sources._hwmon_sensors(out2)
amd = [f"[{g}] {n} = {v:.1f} {u}" for g, n, u, v in out2.values()
       if n.startswith("amd_energy")]
print("tick2 amd_energy:", amd)
assert not any("Energy #" in n for _, n, _, _ in out2.values()), "unlabeled energy leaked"
assert any("CPU Package Power" in n and u == "W" and g == "CPU"
           for g, n, u, _ in out2.values() if n.startswith("k10temp")), "k10temp power"
assert any("GPU Power" in n and u == "W" and g == "GPU"
           for g, n, u, _ in out2.values() if n.startswith("amdgpu")), "gpu power"
p = [v for g, n, u, v in out2.values() if n.startswith("amd_energy")]
assert p and 50 < p[0] < 100, f"energy delta {p}"
pwm = [(n, v) for _, n, u, v in out2.values() if "PWM duty" in n]
assert pwm and 49 < pwm[0][1] < 52, f"pwm duty {pwm}"

# SMART deep decode via mocked smartctl JSON (NVMe + ATA shapes)
NVME = {"json_format_version": [1, 0], "smart_status": {"passed": True},
        "nvme_smart_health_information_log": {
            "temperature": 48, "available_spare": 96, "percentage_used": 3,
            "data_units_written": 12_345_678, "data_units_read": 87_654_321,
            "power_on_hours": 1234, "unsafe_shutdowns": 5, "media_errors": 0,
            "critical_warning": 0, "num_error_info_log_entries": 2}}
ATA = {"json_format_version": [1, 0], "smart_status": {"passed": True},
       "power_on_time": {"hours": 9999}, "temperature": {"current": 33},
       "smart_attributes": {"table": [
           {"attribute_name": "Reallocated_Sector_Ct", "raw_value": 4,
            "value": 96, "thresh": 10, "when_failed": ""},
           {"attribute_name": "Temperature_Celsius", "raw_value": 33,
            "value": 67, "thresh": 0, "when_failed": ""},
           {"attribute_name": "Seek_Error_Rate", "raw_value": "0;0;0",
            "value": 26, "thresh": 0, "when_failed": "In_the_past"}]},
       "smart_self_test_log": {"table": [
           {"status": {"string": "Completed without error"}},
           {"status": {"string": "FAILED: read scan error"}},
           {"status": {"string": "Completed without error"}}]}}
calls = {"n": 0}
_real_run = sources._run
def _fake_run(cmd, *a, **k):
    import json as _j
    r = _j.dumps(NVME if calls["n"] % 2 == 0 else ATA)
    calls["n"] += 1
    return r
sources._run = _fake_run
nv = sources._smart_deep("/dev/nvme0n1")
at = sources._smart_deep("/dev/sda")
sources._run = _real_run
assert nv.get("Wear") == "3%" and nv.get("Avail Spare") == "96%", nv
assert nv.get("SMART Health") == "PASSED" and "Host Writes" in nv, nv
assert nv.get("Unsafe Shutdowns") == "5", nv
assert at.get("Reallocated Sectors") == "4", at
assert at.get("SMART Attention") and "Seek_Error_Rate" in at["SMART Attention"], at
assert "FAILED" in at.get("Self-Tests", ""), at
print("SMART-DECODE: nvme keys", len(nv), "| ata keys", len(at))
print("SYNTH-HWMON-TEST-PASS")
