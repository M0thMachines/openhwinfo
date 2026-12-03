"""openhwinfo CLI:  python3 -m ohi {scan|tui|gui|sensors} [options]"""
import argparse
import json
import sys
import time


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="openhwinfo",
        description="HWiNFO-style hardware information & sensors for Linux x86-64")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_scan = sub.add_parser("scan", help="one-shot system scan (summary + sensors)")
    p_scan.add_argument("--json", action="store_true", help="dump scan tree as JSON")
    p_scan.add_argument("--report", metavar="FILE", help="write text report")
    p_scan.add_argument("--csv", metavar="FILE", help="write sensor snapshot CSV")
    p_scan.add_argument("--seconds", type=float, default=3.0,
                        help="sampling window (default 3s)")
    p_scan.add_argument("--interval", type=float, default=1.0)

    p_tui = sub.add_parser("tui", help="live terminal dashboard")
    p_tui.add_argument("--interval", type=float, default=1.0)
    p_tui.add_argument("--log", action="store_true", help="start CSV logging")

    p_gui = sub.add_parser("gui", help="PyQt5 graphical interface")
    p_gui.add_argument("--interval", type=float, default=1.0)
    p_gui.add_argument("--log", action="store_true", help="start CSV logging")
    p_gui.add_argument("--shot", metavar="FILE",
                       help="screenshot the window after a few ticks and exit "
                            "(headless test)")
    p_gui.add_argument("--ticks", type=int, default=4,
                       help="with --shot: number of 1 s ticks before capture")
    p_gui.add_argument("--theme", choices=("dark", "light", "system"),
                       help="GUI palette (default: saved choice, else system)")

    p_sen = sub.add_parser("sensors", help="headless: sample N seconds, print table")
    p_sen.add_argument("--seconds", type=float, default=10.0)
    p_sen.add_argument("--interval", type=float, default=1.0)
    p_sen.add_argument("--csv", metavar="FILE", help="log CSV at every tick")
    p_sen.add_argument("--alerts", action="store_true",
                       help="threshold alerts (config: openhwinfo_alerts.json)")

    p_srv = sub.add_parser(
        "serve", help="HTTP export: /scan.json /sensors.json /sensors.csv")
    p_srv.add_argument("--host", default="0.0.0.0")
    p_srv.add_argument("--port", type=int, default=18080)
    p_srv.add_argument("--interval", type=float, default=1.0)

    p_alert = sub.add_parser("alerts", help="alert threshold config helper")
    p_alert.add_argument("--init", action="store_true",
                         help="write an example openhwinfo_alerts.json")
    p_alert.add_argument("--file", default="openhwinfo_alerts.json")

    args = ap.parse_args(argv)

    if args.cmd == "scan":
        from . import report
        from .logging_csv import snapshot_csv
        from .sampler import Sampler
        s = Sampler(args.interval)
        tree = s.scan()
        end = time.time() + args.seconds
        while time.time() < end:
            s.update()
            time.sleep(args.interval)
        if args.json:
            print(json.dumps(tree, indent=2))
        else:
            print("\n".join(report.render_summary(tree)))
        if args.report:
            report.write_report(s, args.report)
            print(f"\nreport: {args.report}")
        if args.csv:
            snapshot_csv(s, args.csv)
            print(f"snapshot: {args.csv}")
        return 0

    if args.cmd == "tui":
        from .tui import run_tui
        log = (f"openhwinfo_log_{time.strftime('%Y%m%d_%H%M%S')}.csv"
               if args.log else None)
        return run_tui(args.interval, log)

    if args.cmd == "gui":
        from .gui import run_gui
        log = (f"openhwinfo_log_{time.strftime('%Y%m%d_%H%M%S')}.csv"
               if args.log else None)
        return run_gui(args.interval, log, shot=args.shot, ticks=args.ticks,
                       theme=args.theme)

    if args.cmd == "serve":
        from .serve import run_serve
        return run_serve(args.host, args.port, args.interval)

    if args.cmd == "alerts":
        from . import alerts
        if args.init:
            print(f"example config written: {alerts.init_config(args.file)}")
        else:
            rules = alerts.load()
            print(f"{len(rules)} active alert rule(s):")
            for r in rules:
                print(f"  {r}")
        return 0

    if args.cmd == "sensors":
        from .logging_csv import CsvLogger, snapshot_csv
        from .sampler import Sampler
        s = Sampler(args.interval)
        s.scan()
        log = CsvLogger(args.csv) if args.csv else None
        if log:
            log.start()
        eng = None
        if args.alerts:
            from .alerts import AlertEngine
            eng = AlertEngine()
        end = time.time() + args.seconds
        while time.time() < end:
            s.update()
            if log:
                log.log(s)
            if eng:
                eng.report_events(eng.check(s))
            time.sleep(args.interval)
        if log:
            log.stop()
        for group, items in s.groups().items():
            any_row = False
            for sen in items:
                if sen.value is None:
                    continue
                if not any_row:
                    print(f"\n[{group}]")
                    any_row = True
                print(f"  {sen.name:<34} {sen.fmt():>10}{sen.unit_str:<8} "
                      f"min {sen.fmt(sen.vmin):>9}  max {sen.fmt(sen.vmax):>9}")
        print(f"\n{s.tick} samples, {len(s.sensors)} sensors")
        if args.csv:
            print(f"csv: {args.csv}")
        return 0


if __name__ == "__main__":
    sys.exit(main())
