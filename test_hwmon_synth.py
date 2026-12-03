# Synthetic hwmon tree test: k10temp/amdgpu power labels + amd_energy->W delta
import os, sys, time

root = os.path.join(os.path.dirname(__file__), "fakehwmon")
h3 = os.path.join(root, "hwmon3")   # k10temp with power (kernel >= 6.13 case)
h6 = os.path.join(root, "hwmon6")   # amdgpu power, unlabeled
h7 = os.path.join(root, "hwmon7")   # amd_energy energy counter
for d in (h3, h6, h7):
    os.makedirs(d, exist_ok=True)

def w(d, fn, val):
    with open(os.path.join(d, fn), "w") as f:
        f.write(str(val))

w(h3, "name", "k10temp"); w(h3, "temp1_input", 41000); w(h3, "temp1_label", "Tdie")
w(h3, "power1_input", 65000000)                       # 65 W
w(h6, "name", "amdgpu"); w(h6, "temp1_input", 44000)
w(h6, "power1_input", 85000000)                       # 85 W
w(h7, "name", "amd_energy"); w(h7, "energy1_input", 1_000_000)  # 1000 J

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
print("SYNTH-HWMON-TEST-PASS")
