"""Report export: text summary tree (HWiNFO-style report file)."""


def render_summary(tree, indent=""):
    lines = []
    for k, v in tree.items():
        if isinstance(v, dict):
            lines.append(f"{indent}{k}:")
            lines += render_summary(v, indent + "  ")
        elif isinstance(v, list):
            lines.append(f"{indent}{k}:")
            for item in v:
                if isinstance(item, dict):
                    inner = ", ".join(f"{kk}={vv}" for kk, vv in item.items())
                    lines.append(f"{indent}  - {inner}")
                else:
                    lines.append(f"{indent}  - {item}")
        else:
            lines.append(f"{indent}{k}: {v}")
    return lines


def write_report(sampler, path):
    import time
    with open(path, "w") as fh:
        fh.write(f"openhwinfo report — {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
        fh.write("=" * 60 + "\n\nSYSTEM SUMMARY\n")
        fh.write("\n".join(render_summary(sampler.scan())) + "\n\n")
        fh.write("SENSORS (current / min / avg / max)\n")
        for group, items in sampler.groups().items():
            any_row = False
            for s in items:
                if s.value is None:
                    continue
                if not any_row:
                    fh.write(f"\n[{group}]\n")
                    any_row = True
                fh.write(f"  {s.name:<32} {s.fmt():>10}{s.unit_str:<8} "
                         f"min {s.fmt(s.vmin):>10}  avg {s.fmt(s.avg):>10}  "
                         f"max {s.fmt(s.vmax):>10}\n")
