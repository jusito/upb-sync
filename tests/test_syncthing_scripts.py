"""DS6–DS9, DS11 (plan device-sync §4–§6, §10; D393–D396, D400): the three scripts of the Syncthing service.

The tests run copies of the scripts in which only the fixed path lines point to temporary folders (plan §10). A stub
`syncthing` in the PATH keeps the state of folders, devices, options and the paused instance (as the commands
confirmed by probe P2) and logs every call with its arguments, environment and, for `generate`, stdin.
"""

import json
import os
import re
import signal
import stat
import subprocess
import sys
import time
from pathlib import Path

import pytest

from helpers.paths import ROOT

SCRIPTS = ROOT / "services" / "syncthing" / "scripts"
TEMPLATE = ROOT / "services" / "syncthing" / "config" / "stignore"
NAMES = ("initialize_syncthing.sh", "start_syncthing.sh", "configure_syncthing.sh")
PATHS = {"DATA": "/srv/upb-sync/data", "VOLUME": "/var/syncthing", "RUN_DIR": "/run/syncthing",
         "TEMPLATE": "/usr/local/share/upb-sync/stignore"}
PATH_LINES = {"initialize_syncthing.sh": ("DATA", "VOLUME", "TEMPLATE"), "start_syncthing.sh": ("DATA", "RUN_DIR"),
              "configure_syncthing.sh": ("DATA",)}
# Device IDs from probe P1 (plan §11 step 0); public identifiers, no secrets (D394).
OWN = "N3XOSHR-2VWR77S-TSUZJQS-NZ2MEP2-PJM32WI-FXFNIH6-6Z6XQSA-FS7TKAL"
LAPTOP = "J55VIPK-B4ZIHPO-7TRC4B3-LB46WJI-TA6R2SV-I2NHVNV-WJZGQO4-MKZ3UQC"
PHONE = "VPKIDQ6-R3NOKXA-LHPKE6J-ODSQHAY-3HAX47M-67UNBDK-X567SRT-DHNVFQT"
ID = r"[A-Z2-7]{7}(?:-[A-Z2-7]{7}){7}"
FOLDER_RELEASE = ["cli", "config", "folders", "upb-sync", "paused", "set", "false"]

STUB = r'''
import json, os, signal, sys, time, fcntl
STATE = __STATE__
LOG = __LOG__


def locked(change=None):
    with open(STATE + ".lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with open(STATE) as f:
            state = json.load(f)
        result = change(state) if change else None
        with open(STATE, "w") as f:
            json.dump(state, f)
        return state, result


def log(entry):
    with open(LOG, "a") as f:
        f.write(json.dumps(entry) + "\n")


def alive(pid):
    try:
        with open(f"/proc/{pid}/stat") as f:
            return f.read().rsplit(")", 1)[1].split()[0] != "Z"
    except (FileNotFoundError, TypeError):
        return False


argv = sys.argv[1:]
entry = {"argv": argv, "env": dict(os.environ), "pid": os.getpid()}
if argv[:1] == ["generate"]:
    entry["stdin"] = sys.stdin.read()


def count(state):
    """The index of this call among the calls after the paused serve; None before."""
    if state["paused_serve_seen"]:
        state["k"] += 1
        return state["k"]
    return None


state, k = locked(count)
entry["k"] = k
blocked = state.get("block_at") is not None and k == state["block_at"]
failing = state.get("fail_at") is not None and k == state["fail_at"]
if blocked:
    open(STATE + ".blocked", "w").close()
    end = time.monotonic() + 30
    while not os.path.exists(STATE + ".go") and time.monotonic() < end:
        time.sleep(0.05)


def done(code=0, out=None, state_after=None):
    entry["code"] = code
    if state_after is not None:
        entry["state_after"] = state_after
    log(entry)
    if out is not None:
        print(out)
    sys.exit(code)


if failing and argv[:1] != ["serve"]:
    done(1)

if argv[:1] == ["generate"]:
    done(1 if state.get("generate_fails") else 0)
if argv == ["device-id"]:
    done(0, state["own"])
if argv[:1] == ["serve"]:
    if "--paused" not in argv:
        done(1 if failing else 0)

    def start(state):
        state["paused_serve_seen"] = True
        state["instance"] = state["last_instance"] = os.getpid()
        for device in state["devices"].values():
            device["paused"] = True
        for folder in state["folders"].values():
            folder["paused"] = True
    locked(start)
    entry["code"] = None
    log(entry)
    ignore = state.get("ignore_term")

    def term(signum, frame):
        log({"signal": "TERM", "pid": os.getpid()})
        if not ignore:
            locked(lambda s: s.update(instance=None))
            sys.exit(0)
    signal.signal(signal.SIGTERM, term)
    while True:
        time.sleep(0.05)
        current, _ = locked()
        if current["shutdown"] and not ignore:
            locked(lambda s: s.update(instance=None))
            sys.exit(0)

if argv[:1] != ["cli"]:
    done(3)
cli = argv[1:]
if cli == ["show", "system"]:
    done(0 if alive(state["instance"]) else 1, "{}")
if cli == ["operations", "shutdown"]:
    done(0, state_after=locked(lambda s: s.update(shutdown=True))[0])


def apply(state):
    own, folders, devices, options = state["own"], state["folders"], state["devices"], state["options"]
    if cli == ["config", "folders", "list"]:
        return "\n".join(folders)
    if cli[:3] == ["config", "folders", "add"]:
        a = cli[3:]
        folders[a[a.index("--id") + 1]] = {"label": a[a.index("--label") + 1], "path": a[a.index("--path") + 1],
                                           "type": "sendreceive", "ignore-perms": "false",
                                           "paused": "--paused" in a, "devices": [own]}
        return ""
    if cli[:2] == ["config", "folders"] and cli[2] in folders:
        folder, rest = folders[cli[2]], cli[3:]
        if rest == ["devices", "list"]:
            return "\n".join(sorted(folder["devices"]))
        if rest[:3] == ["devices", "add", "--device-id"] and rest[3] in devices:
            folder["devices"] = sorted(set(folder["devices"]) | {rest[3]})
            return ""
        if len(rest) >= 2 and rest[0] in ("type", "path", "label", "ignore-perms", "paused"):
            if rest[1:] == ["get"]:
                value = folder[rest[0]]
                return str(value).lower() if isinstance(value, bool) else value
            if rest[1] == "set" and len(rest) == 3:
                folder[rest[0]] = rest[2] == "true" if rest[0] == "paused" else rest[2]
                return ""
    if cli == ["config", "devices", "list"]:
        return "\n".join(sorted(devices))
    if cli[:3] == ["config", "devices", "add"]:
        a = cli[3:]
        devices[a[a.index("--device-id") + 1]] = {"name": a[a.index("--name") + 1] if "--name" in a else "",
                                                  "paused": "--paused" in a}
        return ""
    if cli[:2] == ["config", "devices"] and cli[2] in devices:
        rest = cli[3:]
        if rest == ["delete"]:
            del devices[cli[2]]
            for folder in folders.values():
                folder["devices"] = [d for d in folder["devices"] if d != cli[2]]
            return ""
        if len(rest) >= 2 and rest[0] in ("name", "paused"):
            if rest[1:] == ["get"]:
                value = devices[cli[2]][rest[0]]
                return str(value).lower() if isinstance(value, bool) else value
            if rest[1] == "set" and len(rest) == 3:
                devices[cli[2]][rest[0]] = rest[2] == "true" if rest[0] == "paused" else rest[2]
                return ""
    if cli[:2] == ["config", "options"] and len(cli) >= 4 and cli[2] in options:
        if cli[3:] == ["get"]:
            return options[cli[2]]
        if cli[3:5] == ["set", "--"] and len(cli) == 6:
            options[cli[2]] = cli[5]
            return ""
    return None


state, out = locked(apply)
if out is None:
    done(3)
done(0, out if out else None, state_after=state if cli == FOLDER_RELEASE else None)
'''.replace("FOLDER_RELEASE", repr(FOLDER_RELEASE[1:]))


def _copy(name, target, paths):
    """A copy of a script in which only the fixed path lines point to `paths`."""
    text = (SCRIPTS / name).read_text(encoding="utf-8")
    for key in PATH_LINES[name]:
        text, n = re.subn(rf"^{key}=.*$", f"{key}={paths[key]}", text, flags=re.M)
        assert n == 1, (name, key)
    target.write_text(text, encoding="utf-8")
    target.chmod(0o755)


class Box:
    """Temporary folders, script copies and the stub; `start`, `configure` and `initialize` run one script."""

    def __init__(self, tmp_path):
        self.tmp = tmp_path
        self.bin = tmp_path / "bin"
        self.data = tmp_path / "data"
        self.volume = tmp_path / "volume"
        self.run_dir = tmp_path / "run"
        self.state = tmp_path / "state.json"
        self.log = tmp_path / "calls.jsonl"
        for folder in (self.bin, self.data, self.volume / "config"):
            folder.mkdir(parents=True)
        self.run_dir.mkdir(mode=0o700)
        (self.data / ".stfolder").mkdir()
        (self.data / ".stignore").write_bytes(TEMPLATE.read_bytes())
        paths = {"DATA": str(self.data), "VOLUME": str(self.volume), "RUN_DIR": str(self.run_dir),
                 "TEMPLATE": str(TEMPLATE)}
        for name in NAMES:
            _copy(name, self.bin / name, paths)
        stub = STUB.replace("__STATE__", repr(str(self.state))).replace("__LOG__", repr(str(self.log)))
        (self.bin / "syncthing").write_text(f"#!{sys.executable} -IS\n{stub}", encoding="utf-8")
        (self.bin / "syncthing").chmod(0o755)
        self.write_state(own=OWN, folders={}, devices={OWN: {"name": "upb-sync", "paused": False}},
                         options={"uraccepted": "0", "crenabled": "true"}, instance=None, last_instance=None,
                         shutdown=False, paused_serve_seen=False, k=0)

    def write_state(self, **values):
        current = json.loads(self.state.read_text()) if self.state.exists() else {}
        current.update(values)
        self.state.write_text(json.dumps(current))

    def read_state(self):
        return json.loads(self.state.read_text())

    def calls(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()] if self.log.exists() else []

    def environment(self, devices, path_first=None):
        return {"PATH": ":".join([*([str(path_first)] if path_first else []), str(self.bin), "/usr/bin", "/bin"]),
                "STGUIADDRESS": "0.0.0.0:8384", "STHOMEDIR": str(self.volume / "config"), "HOME": str(self.volume),
                "SYNCTHING_DEVICES": devices}

    def run(self, name, devices="", *args, path_first=None, timeout=60):
        self.log.unlink(missing_ok=True)
        self.write_state(paused_serve_seen=False, k=0, shutdown=False, instance=None)
        return subprocess.run([str(self.bin / name), *args], env=self.environment(devices, path_first),
                              capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)

    def start(self, devices="", *args, **kwargs):
        return self.run("start_syncthing.sh", devices, *args, **kwargs)

    def configure(self, devices="", *args):
        return self.run("configure_syncthing.sh", devices, *args)


def alive(pid):
    if pid is None:
        return False
    try:
        return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0] != "Z"
    except FileNotFoundError:
        return False


@pytest.fixture
def box(tmp_path):
    b = Box(tmp_path)
    yield b
    pid = b.read_state().get("last_instance")
    if alive(pid):
        os.kill(pid, signal.SIGKILL)


def argvs(calls):
    return [c["argv"] for c in calls if "argv" in c]


def serves(calls):
    return [c["argv"] for c in calls if c.get("argv", [None])[0] == "serve"]


def password(calls):
    (generate,) = [c for c in calls if c.get("argv", [None])[0] == "generate"]
    assert generate["stdin"].endswith("\n") and generate["stdin"].count("\n") == 1
    return generate["stdin"][:-1]


def modifying(argv):
    return argv[:1] == ["cli"] and ("add" in argv or "set" in argv or "delete" in argv or argv[1] == "operations")


def instance_ended(box):
    pid = box.read_state()["last_instance"]
    end = time.monotonic() + 3
    while alive(pid) and time.monotonic() < end:
        time.sleep(0.05)
    return pid is not None and not alive(pid)


# DS11: script style.

def test_script_style_ds11():
    modes = subprocess.run(["git", "ls-files", "-s", "services/syncthing/scripts"], cwd=ROOT, check=True,
                           capture_output=True, text=True).stdout.splitlines()
    assert sorted(line.split()[3].rsplit("/", 1)[1] for line in modes) == sorted(NAMES)
    assert all(line.split()[0] == "100755" for line in modes)
    for name in NAMES:
        path = SCRIPTS / name
        text = path.read_text(encoding="utf-8")
        assert subprocess.run(["sh", "-n", str(path)]).returncode == 0, name
        assert text.startswith("#!/bin/sh\n"), name
        assert re.search(r"^set -eu$", text, re.M), name
        assert not re.search(r"set -[a-z]*x|set -o xtrace", text), name
        assert "curl" not in text and "wget" not in text, name  # the CLI covers every step (probe P2)
        assert os.stat(path).st_mode & 0o777 == 0o755, name


def test_fixed_paths_are_the_production_paths_ds11():
    for name, keys in PATH_LINES.items():
        text = (SCRIPTS / name).read_text(encoding="utf-8")
        for key in keys:
            assert re.findall(rf"^{key}=(.*)$", text, re.M) == [PATHS[key]], (name, key)


# DS7: initialize_syncthing.sh (D393).

def test_first_setup_creates_both_markers_ds7(box):
    for entry in (box.data / ".stfolder", box.data / ".stignore"):
        entry.rmdir() if entry.is_dir() else entry.unlink()
    result = box.run("initialize_syncthing.sh", LAPTOP)
    assert result.returncode == 0 and result.stdout == "[syncthing-init] OK first setup: markers ready\n"
    assert (box.data / ".stfolder").is_dir() and not any((box.data / ".stfolder").iterdir())
    assert (box.data / ".stignore").read_bytes() == TEMPLATE.read_bytes()
    assert sorted(p.name for p in box.data.iterdir()) == [".stfolder", ".stignore"]


def test_first_setup_keeps_existing_entries_ds7(box):
    (box.data / ".stignore").write_bytes(b"// mine\r\n(?d).tmp-*\r\nfoo\r\n")
    (box.data / ".stfolder").rmdir()
    (box.data / ".stfolder").write_text("a file")
    (box.data / ".stignore.tmp-init").write_text("rest of an abort")
    result = box.run("initialize_syncthing.sh", LAPTOP)
    assert result.returncode == 0
    assert (box.data / ".stignore").read_bytes() == b"// mine\r\n(?d).tmp-*\r\nfoo\r\n"
    assert (box.data / ".stfolder").read_text() == "a file"


def test_rest_of_an_aborted_first_setup_is_replaced_ds7(box):
    (box.data / ".stignore").unlink()
    (box.data / ".stignore.tmp-init").write_text("half")
    assert box.run("initialize_syncthing.sh", LAPTOP).returncode == 0
    assert (box.data / ".stignore").read_bytes() == TEMPLATE.read_bytes()
    assert not (box.data / ".stignore.tmp-init").exists()


def _picture(folder):
    return {p.relative_to(folder).as_posix(): (p.is_dir(), p.read_bytes() if p.is_file() else None,
                                               p.stat().st_mtime_ns) for p in sorted(folder.rglob("*"))} | {
        ".": folder.stat().st_mtime_ns}


def test_with_config_data_stays_unchanged_ds7(box):
    (box.volume / "config" / "config.xml").write_text("<configuration/>")
    (box.data / ".stignore").unlink()
    (box.data / "course").mkdir()
    (box.data / "course" / "a.pdf").write_bytes(b"%PDF")
    before = _picture(box.data)
    result = box.run("initialize_syncthing.sh", LAPTOP)
    assert result.returncode == 0 and result.stdout == "[syncthing-init] OK already set up\n"
    assert _picture(box.data) == before


@pytest.mark.skipif(os.geteuid() == 0, reason="root owns every folder")
def test_foreign_owner_or_argument_refused_ds7(box, tmp_path):
    foreign = Path("/usr/share")
    text = (box.bin / "initialize_syncthing.sh").read_text().replace(f"DATA={box.data}", f"DATA={foreign}")
    (box.bin / "initialize_syncthing.sh").write_text(text)
    result = box.run("initialize_syncthing.sh", LAPTOP)
    assert result.returncode == 4 and result.stderr == "[syncthing-init] ERROR data not writable\n"


def _without_devices(box, name, unset):
    """One script with SYNCTHING_DEVICES empty or not in the environment at all."""
    environment = box.environment("")
    if unset:
        del environment["SYNCTHING_DEVICES"]
    box.log.unlink(missing_ok=True)
    return subprocess.run([str(box.bin / name)], env=environment, capture_output=True, text=True, timeout=60,
                          stdin=subprocess.DEVNULL)


@pytest.mark.parametrize("unset", [False, True])
def test_without_devices_no_markers_ds7(box, unset):
    """D426: an empty SYNCTHING_DEVICES switches the device sync off; data/ gets no markers."""
    for entry in (box.data / ".stfolder", box.data / ".stignore"):
        entry.rmdir() if entry.is_dir() else entry.unlink()
    before = _picture(box.data)
    result = _without_devices(box, "initialize_syncthing.sh", unset)
    assert result.returncode == 0 and result.stderr == ""
    assert result.stdout == "[syncthing-init] OK disabled: SYNCTHING_DEVICES is empty\n"
    assert _picture(box.data) == before and list(box.volume.rglob("*")) == [box.volume / "config"]


def test_argument_refused_ds7(box):
    before = _picture(box.data)
    result = box.run("initialize_syncthing.sh", "", "--x")
    assert result.returncode == 4 and result.stderr == "[syncthing-init] ERROR call: takes no arguments\n"
    assert _picture(box.data) == before


# DS8: configure_syncthing.sh (D394, D395).

LINE = re.compile(rf"\[syncthing\] (server device ID: {ID}|changed: (folder added \(paused\)|folder (type|path|label|"
                  rf"ignore-perms)|device (removed|added|name): {ID}|folder shared: {ID}|option (uraccepted|"
                  rf"crenabled))|OK reconciled devices=\d+ changes=\d+)")


def test_empty_start_creates_folder_devices_shares_and_options_ds8(box):
    result = box.configure(f"laptop={LAPTOP},{PHONE}")
    assert result.returncode == 0, result.stderr
    state = box.read_state()
    folder = state["folders"]["upb-sync"]
    assert folder == {"label": "UPB Sync", "path": str(box.data), "type": "sendonly", "ignore-perms": "true",
                      "paused": True, "devices": sorted([OWN, LAPTOP, PHONE])}
    assert state["devices"] == {OWN: {"name": "upb-sync", "paused": False}, LAPTOP: {"name": "laptop", "paused": True},
                                PHONE: {"name": "", "paused": True}}
    assert state["options"] == {"uraccepted": "-1", "crenabled": "false"}
    lines = result.stdout.splitlines()
    assert lines[0] == f"[syncthing] server device ID: {OWN}"
    assert lines[-1] == "[syncthing] OK reconciled devices=2 changes=9"
    assert all(LINE.fullmatch(line) for line in lines), lines
    assert result.stderr == ""


def test_second_run_changes_nothing_ds8(box):
    box.configure(f"laptop={LAPTOP},{PHONE}")
    result = box.configure(f"laptop={LAPTOP},{PHONE}")
    assert result.returncode == 0
    assert not [a for a in argvs(box.calls()) if modifying(a)]
    assert result.stdout.splitlines() == [f"[syncthing] server device ID: {OWN}",
                                          "[syncthing] OK reconciled devices=2 changes=0"]


def test_removed_device_is_deleted_before_adding_and_name_is_set_ds8(box):
    box.configure(f"laptop={LAPTOP}")
    result = box.configure(f"notebook={LAPTOP},{PHONE}")
    assert result.returncode == 0
    box.configure(f"{PHONE}")
    calls = argvs(box.calls())
    assert ["cli", "config", "devices", LAPTOP, "delete"] in calls
    state = box.read_state()
    assert set(state["devices"]) == {OWN, PHONE} and state["folders"]["upb-sync"]["devices"] == sorted([OWN, PHONE])
    # one run that removes and adds: every delete before the first add
    box.configure(f"laptop={LAPTOP}")
    calls = argvs(box.calls())
    delete = calls.index(["cli", "config", "devices", PHONE, "delete"])
    add = next(i for i, a in enumerate(calls) if a[:4] == ["cli", "config", "devices", "add"])
    assert delete < add


def test_changed_name_is_set_ds8(box):
    box.configure(f"laptop={LAPTOP}")
    result = box.configure(f"notebook={LAPTOP}")
    assert ["cli", "config", "devices", LAPTOP, "name", "set", "notebook"] in argvs(box.calls())
    assert f"[syncthing] changed: device name: {LAPTOP}" in result.stdout.splitlines()
    box.configure(f"{LAPTOP}")
    assert not [a for a in argvs(box.calls()) if modifying(a)]  # without a name the name stays


def test_own_id_stops_before_any_change_ds8(box):
    box.configure(f"laptop={LAPTOP}")
    result = box.configure(f"{PHONE},{OWN}")
    assert result.returncode == 4
    assert result.stderr == "[syncthing] ERROR SYNCTHING_DEVICES: contains the server's own ID\n"
    assert not [a for a in argvs(box.calls()) if modifying(a)]


@pytest.mark.parametrize("devices", ["laptop=" + LAPTOP.lower(), "x y=" + LAPTOP, LAPTOP[:-1], "a=b=" + LAPTOP])
def test_second_line_of_the_list_check_ds8(box, devices):
    result = box.configure(devices)
    assert result.returncode == 4 and result.stderr == "[syncthing] ERROR SYNCTHING_DEVICES: not a list of device IDs\n"
    assert not [a for a in argvs(box.calls()) if modifying(a)]


def test_paused_only_at_creation_and_no_gui_address_ds8(box):
    box.write_state(devices={OWN: {"name": "upb-sync", "paused": False}, PHONE: {"name": "", "paused": True}})
    box.configure(f"laptop={LAPTOP}")
    box.write_state(folders={"upb-sync": {**box.read_state()["folders"]["upb-sync"], "type": "sendreceive",
                                          "path": "/elsewhere", "label": "X", "ignore-perms": "false", "paused": False}})
    result = box.configure(f"laptop={LAPTOP}")
    assert result.stdout.count("changed: folder") == 4
    for run in (argvs(box.calls()),):
        assert not [a for a in run if "paused" in a and "set" in a]
    assert box.read_state()["folders"]["upb-sync"]["paused"] is False
    box.configure(f"laptop={LAPTOP}")
    for call in box.calls():
        if call["argv"][:1] == ["cli"]:
            assert "STGUIADDRESS" not in call["env"], call["argv"]


def test_cli_error_exits_with_1_ds8(box):
    box.write_state(options={"uraccepted": "0"})  # crenabled unknown to the stub: exit 3 like the real CLI
    result = box.configure(f"laptop={LAPTOP}")
    assert result.returncode == 1 and result.stderr == "[syncthing] ERROR syncthing cli failed: get option crenabled\n"


def test_argument_refused_ds8(box):
    result = box.run("configure_syncthing.sh", "", "--x")
    assert result.returncode == 4 and box.calls() == []


# DS6: start_syncthing.sh (D395, D396, D400).

def _kinds(calls):
    """The calls in order as short kinds: generate, paused, cli-…, release-device, release-folder, shutdown, main."""
    kinds = []
    for argv in argvs(calls):
        if argv[0] == "generate":
            kinds.append("generate")
        elif argv[0] == "serve":
            kinds.append("paused" if "--paused" in argv else "main")
        elif argv[-3:] == ["paused", "set", "false"]:
            kinds.append("release-folder" if argv[:4] == ["cli", "config", "folders", "upb-sync"] else "release-device")
        elif argv[:2] == ["cli", "operations"]:
            kinds.append("shutdown")
        elif argv == ["cli", "show", "system"]:
            kinds.append("ready")
        else:
            kinds.append("modify" if modifying(argv) else "read")
    return kinds


def _released_only_list_devices(calls, devices):
    """The folder release comes after the last modifying call of the reconciliation and shares only the list."""
    kinds = _kinds(calls)
    if "release-folder" not in kinds:
        return True
    at = kinds.index("release-folder")
    (release,) = [c for c in calls if c.get("argv") == FOLDER_RELEASE]
    state = release.get("state_after") or {}
    expected = sorted([OWN, *devices])
    return ("modify" not in kinds[at + 1:] and state.get("folders", {}).get("upb-sync", {}).get("devices") in (
        None, expected) and set(state.get("devices", {})) <= set(expected))


def test_start_order_and_password_ds6(box):
    result = box.start(f"laptop={LAPTOP},{PHONE}")
    assert result.returncode == 0, result.stderr
    calls = box.calls()
    kinds = [k for k in _kinds(calls) if k not in ("ready", "read")]
    assert kinds[:2] == ["generate", "paused"]
    assert kinds[-5:] == ["release-device", "release-device", "release-folder", "shutdown", "main"]
    assert set(kinds[2:-5]) == {"modify"}
    paused, main = serves(calls)
    assert paused == ["serve", "--paused", "--no-restart", "--no-upgrade", "--no-browser",
                      "--gui-address=127.0.0.1:8384"]
    assert main == ["serve", "--no-restart", "--no-upgrade", "--no-browser"]
    assert _released_only_list_devices(calls, [LAPTOP, PHONE])
    assert box.read_state()["folders"]["upb-sync"]["paused"] is False
    assert instance_ended(box)
    pw = password(calls)
    assert re.fullmatch(r"[A-Za-z0-9]{32}", pw)
    generate = [c for c in calls if c.get("argv", [None])[0] == "generate"][0]
    assert generate["argv"] == ["generate", "--no-port-probing", "--gui-user=upb-sync", "--gui-password=-"]
    for call in calls:
        if "argv" in call:
            assert not any(pw in a for a in call["argv"]) and not any(pw in v for v in call["env"].values())
            assert "SYNCTHING_GUI_PASSWORD" not in call["env"]
    assert pw not in result.stdout + result.stderr
    stored = box.run_dir / "gui-password"
    assert stored.read_text() == pw and stat.S_IMODE(stored.stat().st_mode) == 0o600
    assert stored.stat().st_uid == os.getuid() and [p.name for p in box.run_dir.iterdir()] == ["gui-password"]
    assert result.stdout.splitlines()[-1] == "[syncthing] OK released" and result.stderr == ""


def test_every_start_sets_a_new_password_ds6(box):
    values = []
    for _ in range(2):
        assert box.start(f"{LAPTOP}").returncode == 0
        values.append(password(box.calls()))
        assert (box.run_dir / "gui-password").read_text() == values[-1]
    assert values[0] != values[1]


def _fake(tmp_path, name, body):
    folder = tmp_path / f"fake-{name}"
    folder.mkdir()
    (folder / name).write_text(f"#!/bin/sh\n{body}\n")
    (folder / name).chmod(0o755)
    return folder


@pytest.mark.parametrize("case", ["short", "generate", "store", "store-move"])
def test_password_failure_exits_1_without_serve_ds6(box, tmp_path, case):
    path_first = None
    if case == "short":
        path_first = _fake(tmp_path, "tr", "printf abcdefghij")
    elif case == "generate":
        box.write_state(generate_fails=True)
    elif case == "store":
        box.run_dir.rmdir()
    else:
        path_first = _fake(tmp_path, "mv", "exit 1")
    result = box.start(f"{LAPTOP}", path_first=path_first)
    assert result.returncode == 1 and result.stderr == "[syncthing] ERROR gui password failed\n"
    assert serves(box.calls()) == []
    if box.run_dir.exists():
        assert list(box.run_dir.iterdir()) == []


def _group_alive(pgid):
    """Processes of the session group pgid that still run (not zombies)."""
    found = []
    for stat_file in Path("/proc").glob("[0-9]*/stat"):
        try:
            fields = stat_file.read_text().rsplit(")", 1)[1].split()
        except (FileNotFoundError, ProcessLookupError):
            continue
        if fields[0] != "Z" and int(fields[2]) == pgid:
            found.append(stat_file.parent.name)
    return found


@pytest.mark.parametrize("unset", [False, True])
def test_without_devices_waits_idle_and_ends_with_0_on_term_ds6(box, tmp_path, unset):
    """D426: an empty SYNCTHING_DEVICES writes one line and then waits idle, before the .stignore check, the password
    and any call of syncthing (no keys, no config); SIGTERM (docker stop) ends it at once with exit 0."""
    (box.data / ".stignore").unlink()
    environment = box.environment("")
    if unset:
        del environment["SYNCTHING_DEVICES"]
    box.log.unlink(missing_ok=True)
    out, err = tmp_path / "out", tmp_path / "err"
    with out.open("w") as stdout, err.open("w") as stderr:
        process = subprocess.Popen([str(box.bin / "start_syncthing.sh")], env=environment, stdout=stdout,
                                   stderr=stderr, stdin=subprocess.DEVNULL, start_new_session=True)
    try:
        end = time.monotonic() + 10
        while not out.read_text() and time.monotonic() < end:
            time.sleep(0.05)
        time.sleep(1.5)
        assert process.poll() is None, "idle, not ended"
        assert out.read_text() == "[syncthing] OK disabled: SYNCTHING_DEVICES is empty\n" and err.read_text() == ""
        assert box.calls() == [] and list(box.run_dir.iterdir()) == []
        assert list(box.volume.rglob("*")) == [box.volume / "config"]
        started = time.monotonic()
        process.send_signal(signal.SIGTERM)
        assert process.wait(timeout=5) == 0 and time.monotonic() - started < 2
        assert out.read_text() == "[syncthing] OK disabled: SYNCTHING_DEVICES is empty\n" and err.read_text() == ""
        assert _group_alive(process.pid) == []  # no waiting child left behind
    finally:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.wait()


BASE_HEALTH = "curl -fkLsS -m 2 127.0.0.1:8384/rest/noauth/health | grep -o --color=never OK || exit 1"  # B2


def _healthcheck():
    """Options and command of the single HEALTHCHECK of the image (continuation lines joined)."""
    text = (ROOT / "services" / "syncthing" / "Dockerfile").read_text(encoding="utf-8").replace("\\\n", " ")
    (line,) = re.findall(r"^HEALTHCHECK (.*)$", text, re.M)
    options, command = re.fullmatch(r"(.*?) CMD (.*)", line).groups()
    return options.split(), " ".join(command.split())


@pytest.mark.parametrize("devices, curl, healthy, polled", [
    ("", "exit 7", True, False), (None, "exit 7", True, False),
    (LAPTOP, "printf '{\"status\": \"OK\"}'", True, True), (LAPTOP, "exit 7", False, True)])
def test_healthcheck_idle_without_gui_running_with_gui_ds6(tmp_path, devices, curl, healthy, polled):
    """DS-R1 (Codex round 3): idle (empty or unset list, D426) runs no GUI and is healthy; with devices the check of
    the base image (B2) on the GUI decides, with its interval and timeout."""
    options, command = _healthcheck()
    assert options == ["--interval=1m", "--timeout=10s"]
    assert command.endswith(BASE_HEALTH)
    fake = _fake(tmp_path, "curl", f'printf "%s\\n" "$*" >>"{tmp_path}/curl-calls"\n{curl}')
    environment = {"PATH": f"{fake}:/usr/bin:/bin"}
    if devices is not None:
        environment["SYNCTHING_DEVICES"] = devices
    result = subprocess.run(["sh", "-c", command], env=environment, capture_output=True, text=True, timeout=10)
    assert (result.returncode == 0) is healthy
    calls = tmp_path / "curl-calls"
    assert (calls.read_text() if calls.exists() else "") == (
        "-fkLsS -m 2 127.0.0.1:8384/rest/noauth/health\n" if polled else "")


def test_argument_refused_without_serve_ds6(box):
    result = box.start("", "--x")
    assert result.returncode == 4 and box.calls() == []


def _injection_points(box, devices):
    """Every call after the paused serve that a failure can hit: not the readiness probe (repeated by design) and
    not the main serve (exec)."""
    assert box.start(devices).returncode == 0
    return [c["k"] for c in box.calls() if c.get("k") and c["argv"] != ["cli", "show", "system"]
            and c["argv"][0] != "serve"]


def test_failure_at_every_call_after_the_paused_serve_ds6(box):
    devices = f"laptop={LAPTOP},{PHONE}"
    points = _injection_points(box, devices)
    assert len(points) > 15
    seen = set()
    for k in points:
        box.write_state(fail_at=k, folders={}, devices={OWN: {"name": "upb-sync", "paused": False}},
                        options={"uraccepted": "0", "crenabled": "true"})
        result = box.start(devices)
        calls = box.calls()
        kinds = _kinds(calls)
        failed = next(c for c in calls if c.get("k") == k)
        when = ("before" if "release-folder" not in kinds else
                "during" if failed["argv"] == FOLDER_RELEASE else "after")
        seen.add(when)
        assert result.returncode != 0, k
        assert serves(calls) == [serves(calls)[0]] and "--paused" in serves(calls)[0], k
        assert instance_ended(box), k
        assert any(c.get("signal") == "TERM" for c in calls), k
        assert _released_only_list_devices(calls, [LAPTOP, PHONE]), k
        if when == "before":
            assert box.read_state()["folders"].get("upb-sync", {"paused": True})["paused"] is True, k
        assert password(calls) not in result.stdout + result.stderr
    assert seen == {"before", "during", "after"}


def test_instance_that_does_not_end_gets_term_and_kill_ds6(box):
    box.write_state(ignore_term=True)
    started = time.monotonic()
    result = box.start(f"{LAPTOP}", timeout=90)
    assert result.returncode == 1 and result.stderr == "[syncthing] ERROR syncthing did not stop\n"
    calls = box.calls()
    assert [c for c in calls if c.get("signal") == "TERM"] and len(serves(calls)) == 1
    assert instance_ended(box) and time.monotonic() - started >= 20  # 10 s for the end, 10 s after TERM


def test_sigterm_during_reconciliation_ds6(box):
    assert box.start(f"{LAPTOP}").returncode == 0
    k = next(c["k"] for c in box.calls() if c.get("argv", [])[:3] == ["cli", "config", "folders"])
    box.write_state(block_at=k, folders={}, devices={OWN: {"name": "upb-sync", "paused": False}})
    box.log.unlink()
    box.write_state(paused_serve_seen=False, k=0, shutdown=False, instance=None)
    process = subprocess.Popen([str(box.bin / "start_syncthing.sh")], env=box.environment(f"{LAPTOP}"),
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, stdin=subprocess.DEVNULL)
    blocked = Path(str(box.state) + ".blocked")
    end = time.monotonic() + 30
    while not blocked.exists() and time.monotonic() < end:
        time.sleep(0.05)
    assert blocked.exists()
    process.send_signal(signal.SIGTERM)
    Path(str(box.state) + ".go").touch()
    out, err = process.communicate(timeout=60)
    assert process.returncode == 143
    calls = box.calls()
    assert "release-folder" not in _kinds(calls) and len(serves(calls)) == 1 and instance_ended(box)
    assert password(calls) not in out + err


# DS9: the .stignore check before any instance (D393, DSS-R3).

PASSING = [
    TEMPLATE.read_bytes(),
    TEMPLATE.read_bytes().replace(b"\n", b"\r\n"),
    b"\n// a comment\n\n//(?d).tmp-x\n(?d).tmp-*\n",
    b"(?d).tmp-*\nmine/\n!.tmp-x\n#include x\n",
]
BLOCKED = [
    b"",
    b"// only\n\n// comments\n",
    b"*.pdf\n(?d).tmp-*\n",
    b"!.tmp-x\n(?d).tmp-*\n",
    b"#include x\n(?d).tmp-*\n",
    b" (?d).tmp-*\n",
    b"(?d).tmp-* \n",
    b"(?d).tmp-*x\n",
    b"\xef\xbb\xbf(?d).tmp-*\n",
    b".tmp-*\n",
]


@pytest.mark.parametrize("content", PASSING)
def test_effective_stignore_passes_ds9(box, content):
    (box.data / ".stignore").write_bytes(content)
    assert box.start(f"{LAPTOP}").returncode == 0
    assert (box.data / ".stignore").read_bytes() == content


def _blocked(box, before):
    result = box.start(f"{LAPTOP}")
    assert result.returncode == 4
    assert result.stderr == "[syncthing] ERROR .stignore: first rule must be (?d).tmp-*\n"
    assert box.calls() == [] and before()


@pytest.mark.parametrize("content", BLOCKED)
def test_ineffective_stignore_blocks_ds9(box, content):
    (box.data / ".stignore").write_bytes(content)
    _blocked(box, lambda: (box.data / ".stignore").read_bytes() == content)


@pytest.mark.parametrize("case", ["missing", "symlink", "folder"])
def test_stignore_not_a_regular_file_blocks_ds9(box, tmp_path, case):
    target = box.data / ".stignore"
    target.unlink()
    if case == "symlink":
        (tmp_path / "elsewhere").write_bytes(TEMPLATE.read_bytes())
        target.symlink_to(tmp_path / "elsewhere")
    elif case == "folder":
        target.mkdir()
    _blocked(box, lambda: case != "symlink" or target.is_symlink())
