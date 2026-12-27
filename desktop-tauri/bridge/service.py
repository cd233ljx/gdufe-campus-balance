"""Private stdio adapter for the existing campus integrations. No HTTP listener."""
import asyncio
import contextlib
import json
import sys
import threading
import time

from pathlib import Path

if not getattr(sys, "frozen", False):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from cardsclaim.api import QueryError
from cardsclaim.common import ITEMS
from cardsclaim.desktop import app, email_alerts, updater
from cardsclaim.desktop.lifecycle import hold_install_mutex
from cardsclaim.desktop.catalog import FIELDS, selection_params
from cardsclaim.desktop.controller import Controller, default_config
from cardsclaim.desktop.electricity import load_analysis
from cardsclaim.desktop.history import HistoryReader, query_range
from cardsclaim.desktop.model import due
from cardsclaim.desktop.network import NetworkMonitor, DEFAULT, validate as validate_network
from cardsclaim.desktop.network_core import Reconnector
from cardsclaim.desktop.store import DesktopStore, installation


class DesktopController(Controller):
    # Scheduling belongs to the Rust host. Never launch the legacy background EXE.
    def resume(self):
        pass


class NetworkSettings:
    def __init__(self, store):
        self.store = store

    def save(self, cfg):
        self.store.write("campus-network", validate_network(cfg))

    def load(self, legacy):
        saved = self.store.read("campus-network")
        if saved is not None:
            return validate_network(saved)
        if not legacy.path.is_file():
            return DEFAULT.copy()
        # Only retire a v0.5 plaintext file after a verified DPAPI round trip.
        cfg = legacy.load()
        self.save(cfg)
        if self.store.read("campus-network") == cfg and legacy.load() == cfg:
            with contextlib.suppress(OSError):
                legacy.path.unlink()
        return cfg


class Service:
    def __init__(self, store, host_pid=None):
        self.store = store
        self.host_pid = host_pid
        self.release = None
        self.controller = DesktopController(store)
        self.reader = HistoryReader(store)
        self.net_status = "尚未检测"
        self.recovered = False
        self.network = NetworkMonitor(store.root, self.on_network)
        legacy = self.network.settings
        self.network.settings = NetworkSettings(store)
        try:
            self.network.config = self.network.settings.load(legacy)
            self.network.error = False
        except (OSError, ValueError):
            self.network.config = DEFAULT.copy()
            self.net_status = "校园网配置读取失败，请重新设置"
        self.network_started = False
        self.last_email = -120
        if self.network.config["auto_login"]:
            self.start_network()

    def on_network(self, event):
        revision, _, text, recovered = event
        if revision == self.network.revision:
            self.net_status = text
            self.recovered |= recovered

    def start_network(self):
        if not self.network_started:
            self.network.start()
            self.network_started = True

    def snapshot(self):
        account = self.store.read("account", {})
        cfg = account.get("config", default_config())
        state = self.store.read("state", {})
        net = self.network.snapshot()
        mail = self.store.read("email", {})
        return dict(
            connected=self.controller.ready(),
            draft=bool(self.store.read("login-draft", {}).get("token")),
            items=cfg["items"], rooms=cfg.get("room_labels", {}),
            thresholds=cfg["thresholds"],
            status=state.get("status", "empty"), updated=state.get("last_success"),
            balances={k: str(v["amount"]) for k, v in state.get("balances", {}).items()
                      if k in cfg["items"]},
            email=mail.get("address", "") if mail.get("enabled") else "",
            mailError=bool(self.store.read("email-state", {}).get("error")),
            network=dict(enabled=net["auto_login"], configured=bool(net["student_id"] and net["password"]),
                         interval=net["check_interval"], status=self.net_status),
        )

    def trend(self, days):
        if days not in (7, 30, 90):
            raise ValueError()
        cfg = app.account_ready(self.store)["config"]
        if "electricity" not in cfg["items"]:
            return None
        data = load_analysis(self.store, cfg, days=days, reader=self.reader)
        def point(p):
            return [int(p.time.timestamp() * 1000), p.amount]
        history = []
        for i, p in enumerate(data["points"]):
            if p.time < data["display_start"]:
                continue
            if history and i:
                interval = data["intervals"][i - 1]
                if interval.kind != "normal" or interval.hours > 6:
                    history.append([point(p)[0] - 1, None])
            history.append(point(p))
        return dict(points=history, forecast=list(map(point, data["forecast"])),
                    rate=data["rate"], tomorrow=data["tomorrow"], threeDay=data["three_day"],
                    crossing=data["crossing"].isoformat() if data["crossing"] else None,
                    reason=data["reason"], basis=data["prediction_method"])

    def tick(self):
        recovered, self.recovered = self.recovered, False
        if self.controller.ready():
            account = app.account_ready(self.store)
            cfg = account["config"]
            state = self.store.read("state", {})
            if due(cfg, state) or (recovered and state.get("status") == "network"):
                with self.store.lock():
                    asyncio.run(app.check(self.store, cfg, account["token"], state, "automatic"))
            if time.monotonic() - self.last_email >= 60:
                asyncio.run(email_alerts.deliver(self.store))
                self.last_email = time.monotonic()
        return {"snapshot": self.snapshot(), "notices": self.store.read("state", {}).get("pending", {})}

    def rooms(self, args):
        cfg = self.store.read("account", {}).get("config", default_config())
        cfg["items"] = [k for k in ITEMS if k in args["items"]]
        if not cfg["items"]:
            raise ValueError()
        if args.get("login"):
            self.controller.prepare_login(cfg, True, lambda _: None)
        return self.controller.load_rooms(cfg)[1]

    def confirm(self, args):
        cfg = self.store.read("account", {}).get("config", default_config())
        rows = args["rows"]
        cfg["items"] = [k for k in ITEMS if k in rows]
        cfg["params"], cfg["room_labels"] = {}, {}
        for item in cfg["items"]:
            values = rows[item]["selected"]
            cfg["params"][item] = selection_params(item, values)
            if item == "liwang":
                label = "手机号尾号 " + values["telPhone"][-4:]
            else:
                label = str(rows[item]["label"])[:120]
            cfg["room_labels"][item] = label
        self.controller.finish_rooms(cfg)
        return self.snapshot()

    def dispatch(self, op, args):
        if op == "check_update":
            self.release = None
            self.release = updater.check_update(updater.current_version())
            if self.release:
                return dict(version=self.release["version"], notes=self.release["notes"],
                            installed=bool(self.host_pid and installation()))
            return None
        if op == "install_update":
            # Only the release checked by this service may supply a URL or digest.
            if not self.host_pid or not self.release or args.get("version") != self.release["version"]:
                raise ValueError()
            prepared = updater.prepare(self.release, threading.Event(), lambda *_: None,
                                       host_pid=self.host_pid)
            updater.launch(prepared)
            self.release = None
            return True
        if op == "snapshot":
            return self.snapshot()
        if op == "tick":
            return self.tick()
        if op == "ack":
            state = self.store.read("state", {})
            pending = state.get("pending", {})
            for k, v in args.items():
                if pending.get(k) == v:
                    del pending[k]
            self.store.write("state", state)
            return True
        if op == "rooms":
            return self.rooms(args)
        if op == "choices":
            if args["item"] not in ITEMS[:2] or args["field"] not in FIELDS[1:]:
                raise ValueError()
            return self.controller.load_choices(args["item"], args["field"], args["parents"])
        if op == "confirm":
            return self.confirm(args)
        if op == "refresh":
            self.controller.refresh()
        elif op == "card":
            return self.controller.card_overview()
        elif op == "trend":
            return self.trend(args["days"])
        elif op == "history":
            if args.get("item") not in (*ITEMS, None) or not 0 <= args["page"] < 100000:
                raise ValueError()
            records, total = query_range(self.store, args["start"], args["end"],
                                         args["page"], 12, args.get("item"), reader=self.reader)
            return dict(total=total, records=[dict(time=e["time"], source=e["source"],
                        rows=[{k: row[k] for k in ("item","room","amount","unit","change","status")
                               if k in row} for row in e["rows"]]) for e in records])
        elif op == "settings":
            cfg = app.account_ready(self.store)["config"]
            cfg["thresholds"].update({k: (str(args[k]).strip() or None) if args[k] is not None else None
                                      for k in cfg["items"]})
            self.controller.save_settings(cfg)
        elif op == "bind":
            self.controller.bind_email(args["address"], args["code"])
        elif op == "unbind":
            self.controller.disable_email()
        elif op == "network":
            net = self.network.snapshot()
            if args.get("account") or args.get("password"):
                if not args.get("account", "").strip() or not args.get("password"):
                    raise ValueError()
                net.update(student_id=args["account"].strip(), password=args["password"])
            net.update(check_interval=args["interval"], auto_login=args["enabled"])
            self.net_status = "正在检测" if net["auto_login"] else "自动登录已关闭"
            self.network.configure(net)
            if net["auto_login"]:
                self.start_network()
        elif op == "diagnose":
            self.net_status = Reconnector().tick({}, diagnose=True).message
        elif op == "retry":
            if not self.network.snapshot()["auto_login"]:
                raise ValueError()
            self.net_status = "正在重新检测"
            self.network.retry()
        else:
            raise ValueError()
        return self.snapshot()


def main():
    if sys.argv[1] == "--apply-update":
        updater.apply_plan(sys.argv[2])
        return
    stdin, stdout = sys.stdin, sys.stdout
    stdin.reconfigure(encoding="utf-8")
    stdout.reconfigure(encoding="utf-8")
    # Old CLI diagnostics must never interleave with protocol messages.
    with contextlib.redirect_stdout(sys.stderr):
        if sys.argv[1] == "--desktop":
            hold_install_mutex()
            service = Service(DesktopStore(), host_pid=int(sys.argv[2]))
        else:
            service = Service(DesktopStore(root=Path(sys.argv[1])))
        try:
            for line in stdin:
                msg = None
                try:
                    msg = json.loads(line)
                    data = service.dispatch(msg["op"], msg.get("args", {}))
                    reply = {"ok": True, "data": data}
                except QueryError as error:
                    reply = {"error": app.ERRORS.get(error.kind, "查询失败，请重试。")}
                except ValueError as error:
                    if isinstance(msg, dict) and msg.get("op") in ("check_update", "install_update"):
                        reply = {"error": str(error) or "请重新检查版本后再试。"}
                    else:
                        reply = {"error": "操作未完成，请检查填写的内容、学校登录状态或邮箱授权码。"}
                except (KeyError, TypeError):
                    reply = {"error": "操作未完成，请检查填写的内容、学校登录状态或邮箱授权码。"}
                except Exception:
                    reply = {"error": "服务暂时不可用，请检查网络和浏览器后再试。"}
                print(json.dumps(reply, allow_nan=False), file=stdout, flush=True)
        finally:
            service.network.close()


if __name__ == "__main__":
    main()
