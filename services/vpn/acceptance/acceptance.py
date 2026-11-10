#!/usr/bin/env python3
"""Throwaway Docker acceptance A0–A13 of plan vpn §8 (D439, D490) and A14–A15 of plan vpn-usability (D510–D512).

    python3 -I services/vpn/acceptance/acceptance.py --repo <checkout> [--commit HEAD] [--start pkg/vpn/start]

A fresh `git clone --no-hardlinks` of the commit in /tmp, Compose project `upbvpnaccept<hex>`, throwaway image tags,
only the project's own containers, volumes and networks, no bind mount (Docker outside of Docker). All networks are
`internal: true`; no packet leaves them, there is no contact with university systems. External downloads: only the
build of the VPN image (Alpine base by digest and its pinned packages).

The Docker host of this acceptance has no /dev/net/tun (D490). The product image runs unchanged; the test image only
replaces /etc/openvpn/upb-vpn.ovpn: `remote`, `<ca>`, `verify-x509-name` and `connect-retry` as in plan §8, plus
`dev null`, `route-noexec`, `ifconfig-noexec` and `hand-window`. The mock server is a point-to-point TLS server on
`--dev null` that pushes what a real server pushes. So the acceptance shows handshake, credentials, pushed options,
hooks, rounds, pauses, deadline, halt, signals, secrets and Compose behaviour, but not routing through a tunnel
(A2 route and HTTPS through the tunnel, A3 (c) route via eth0): those stay live checks (L-VPN2, L-VPN3).
A14 starts vpn with every input form of VPN_CERTIFICATE (PKCS#12 legacy and modern, PEM plain and encrypted, Base64
with line breaks, wrong password, garbage, cut off, expired, no key) and compares the reason in `docker compose logs`,
in logs/vpn/console-<date>.log and the class of validate-env; A15 checks owner and mode of logs/vpn.
Output: PASS/FAIL lines with counts and codes only; never a certificate or password value.
"""

import argparse
import base64
import json
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
PYTHON = "python@sha256:82abc9f53600280b0757126f83c5a7d47088592d2acb6b4c0b9e97f76865508c"
PREFIX = "[upb-sync-vpn]"
NET_ADMIN = "0000000000001000"
RESULTS = []
SLEEP = '["python3", "-c", "import time; time.sleep(10**9)"]'
HTTPS_PROBE = (
    "import ssl, sys, httpx\n"
    "context = ssl.create_default_context(cafile='/mock/ca.crt')\n"
    "transport = httpx.HTTPTransport(retries=0, trust_env=False, verify=context)\n"
    "try:\n"
    "    r = transport.handle_request(httpx.Request('GET', sys.argv[1], extensions={'timeout': {'connect': 5, "
    "'read': 5, 'write': 5, 'pool': 5}}))\n"
    "    print(r.status_code)\n"
    "except Exception as error:\n"
    "    print(type(error).__name__)\n"
)


def run(args, *, input=None, timeout=600, check=False, cwd=None):
    result = subprocess.run(args, input=input, capture_output=True, text=True, timeout=timeout, cwd=cwd,
                            stdin=None if input is not None else subprocess.DEVNULL)
    if check and result.returncode:
        raise RuntimeError(f"{args[:4]} exit {result.returncode}: {result.stderr[-600:]}")
    return result


def report(label, ok, detail=""):
    print(f"{'PASS' if ok else 'FAIL'} {label}" + (f" ({detail})" if detail else ""), flush=True)
    RESULTS.append((label, bool(ok)))
    return ok


def note(text):
    print(f"  .. {text}", flush=True)


def wait_until(check, timeout, interval=1.0):
    end = time.monotonic() + timeout
    while True:
        value = check()
        if value or time.monotonic() >= end:
            return value
        time.sleep(interval)


def stamp(text):
    """Seconds since the epoch of a `docker compose logs -t` timestamp (nanoseconds cut to microseconds)."""
    match = re.match(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(\.\d+)?(Z|[+-]\d\d:\d\d)", text)
    fraction = (match[2] or ".0")[:7]
    zone = "+00:00" if match[3] == "Z" else match[3]
    return datetime.fromisoformat(match[1] + fraction + zone).timestamp()


class Acceptance:
    def __init__(self, repo: Path, commit: str, start: str):
        self.id = secrets.token_hex(4)
        self.name = f"upbvpnaccept{self.id}"
        self.dir = Path(tempfile.mkdtemp(prefix=f"upb-vpn-accept-{self.id}-"))
        self.clone = self.dir / "clone"
        self.before = self.dir / "before"
        for target, rev in ((self.clone, commit), (self.before, start)):
            run(["git", "clone", "-q", "--no-hardlinks", str(repo), str(target)], check=True)
            run(["git", "-C", str(target), "checkout", "-q", "--detach", rev], check=True)
        self.repo = repo
        self.commit = run(["git", "-C", str(self.clone), "rev-parse", "HEAD"], check=True).stdout.strip()
        self.images = {k: f"{self.name}-{k}:throwaway" for k in ("vpn", "test", "slow", "mock", "py")}
        self.secret = secrets.token_urlsafe(18)
        self.env = {}

    # ---- setup -----------------------------------------------------------------------------------------------
    def build(self):
        vpn = run(["docker", "build", "-q", "--target", "runtime", "-t", self.images["vpn"], "-f",
                   str(self.clone / "services/vpn/Dockerfile"), str(self.clone)], timeout=900)
        if vpn.returncode:
            return vpn
        pki = self.dir / "pki"
        helper = f"{self.name}-pki"
        run(["docker", "create", "--name", helper, "-i", "--network", "none", "--label",
             f"com.docker.compose.project={self.name}", "--entrypoint", "/bin/sh", self.images["vpn"],
             "/generate_pki.sh", "/pki"], check=True)
        try:
            run(["docker", "cp", str(HERE / "generate_pki.sh"), f"{helper}:/generate_pki.sh"], check=True)
            run(["docker", "start", "-ai", helper], input=self.secret + "\n", check=True, timeout=300)
            run(["docker", "cp", f"{helper}:/pki/.", str(pki)], check=True)
        finally:
            run(["docker", "rm", "-f", helper])
        product = (self.clone / "services/vpn/config/upb-vpn.ovpn").read_text(encoding="utf-8")
        ca = (pki / "ca.crt").read_text(encoding="utf-8")
        test = re.sub(r"<ca>\n.*</ca>\n", lambda _: f"<ca>\n{ca}</ca>\n", product, flags=re.S)
        replacements = (("remote vpn.uni-paderborn.de 1194 udp", "remote vpn.test 1194 udp"),
                        ("verify-x509-name vpn.uni-paderborn.de name", "verify-x509-name vpn.test name"),
                        ("connect-retry 60 600", "connect-retry 2 4"), ("dev tun", "dev null"))
        for old, new in replacements:  # active lines only
            test, n = re.subn(rf"^{re.escape(old)}$", new, test, flags=re.M)
            assert n == 1, old
        test += "# Abnahme ohne tun (D490)\nroute-noexec\nifconfig-noexec\n"
        for key, window in (("test", 5), ("slow", 40)):
            context = self.dir / f"ctx-{key}"
            context.mkdir()
            (context / "upb-vpn.ovpn").write_text(test + f"hand-window {window}\n", encoding="utf-8")
            (context / "Dockerfile").write_text(f"FROM {self.images['vpn']}\nCOPY upb-vpn.ovpn /etc/openvpn/upb-vpn.ovpn\n")
            run(["docker", "build", "-q", "--network", "none", "--pull=false", "-t", self.images[key], str(context)],
                check=True)
        context = self.dir / "ctx-mock"
        shutil.copytree(pki, context / "pki")
        shutil.copy(HERE / "mock_server.sh", context / "mock_server.sh")
        (context / "Dockerfile").write_text(f"FROM {self.images['vpn']}\nCOPY pki/ /mock/\n"
                                            "COPY --chmod=0755 mock_server.sh /usr/local/bin/mock_server.sh\n")
        run(["docker", "build", "-q", "--network", "none", "--pull=false", "-t", self.images["mock"], str(context)],
            check=True)
        context = self.dir / "ctx-py"
        site = self.repo / ".venv/lib/python3.14/site-packages"
        shutil.copytree(site, context / "site", ignore=shutil.ignore_patterns(
            "upb_sync*", "__editable__*", "*.pth", "__pycache__", "_pytest", "pytest*", "pluggy*", "iniconfig*",
            "py.py", "pygments*"))
        for rel in ("packages/core/src/upb_sync_core", "services/util/src/upb_sync_util", "services/sync/src/upb_sync"):
            shutil.copytree(self.clone / rel, context / "src" / Path(rel).name)
        shutil.copytree(pki, context / "pki")
        shutil.copy(HERE / "mock_https.py", context / "mock_https.py")
        (context / "bin").mkdir()
        for name, target in (("validate-env", "upb_sync_util.validate_env"),
                             ("initialize-storage", "upb_sync_util.initialize_storage")):
            (context / "bin" / name).write_text(f"#!/usr/local/bin/python3\nfrom {target} import main\n"
                                                "raise SystemExit(main())\n")
            (context / "bin" / name).chmod(0o755)
        (context / "Dockerfile").write_text(f"""FROM {PYTHON}
COPY site/ /opt/site/
COPY src/ /opt/src/
COPY pki/ /mock/
COPY mock_https.py /harness/mock_https.py
COPY bin/ /usr/local/bin/
ENV PYTHONPATH=/opt/src:/opt/site PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 SYNC_ROOT=/srv/upb-sync
""")
        run(["docker", "build", "-q", "--network", "none", "--pull=false", "-t", self.images["py"], str(context)],
            check=True, timeout=900)
        self.pki = pki
        return vpn

    def write_overrides(self):
        """images.yaml: throwaway images and internal networks for the project; acceptance.yaml: vpn and mocks."""
        py = self.images["py"]
        services = json.loads(run(["docker", "compose", "-p", self.name, "--env-file", str(self.dir / "base.env"),
                                   "config", "--format", "json"], cwd=self.clone, check=True).stdout)["services"]
        lines = ["services:"]
        for name in sorted(services):
            lines += [f"  {name}:", f"    image: {py}", "    pull_policy: never"]
            if name in ("sync", "encode-videos", "calendar-sync", "syncthing"):
                lines.append(f"    entrypoint: {SLEEP}")
        lines += ["networks:", "  default:", "    internal: true", "  syncthing:", "    internal: true", ""]
        (self.clone / "images.yaml").write_text("\n".join(lines))
        (self.clone / "acceptance.yaml").write_text(f"""services:
  vpn-init:
    image: {self.images['vpn']}
    pull_policy: never
  vpn:
    image: ${{ACCEPT_VPN_IMAGE}}
    pull_policy: never
    devices: !reset []
    command: [--first-pause, "${{ACCEPT_FIRST_PAUSE}}", --max-pause, "${{ACCEPT_MAX_PAUSE}}", --give-up-after,
              "${{ACCEPT_GIVE_UP}}", vimp.test]
    extra_hosts:
      - vimp.test:10.98.0.10
  mock-vpn:
    image: {self.images['mock']}
    pull_policy: never
    cap_drop: [ALL]
    cap_add: [NET_ADMIN]
    entrypoint: [mock_server.sh]
    networks:
      default:
        aliases: [vpn.test]
  mock-vimp:
    image: {py}
    pull_policy: never
    network_mode: service:mock-vpn
    entrypoint: [python3, -I, /harness/mock_https.py, 10.98.0.10, vimp]
    depends_on: [mock-vpn]
  mock-panda:
    image: {py}
    pull_policy: never
    entrypoint: [python3, -I, /harness/mock_https.py, 0.0.0.0, panda]
    networks:
      default:
        aliases: [panda.test]
""")

    def set_env(self, **values):
        self.env.update(values)
        text = "".join(f"{k}={v}\n" for k, v in self.env.items() if v is not None)
        (self.clone / ".env").write_text(text)

    def certificate(self, name):
        """Base64 of a file of the test PKI; a name without suffix is a .p12."""
        return base64.b64encode((self.pki / (name if "." in name else f"{name}.p12")).read_bytes()).decode()

    def vpn_log(self):
        """The lines of logs/vpn/console-*.log in the volume logs, without time stamp (D510)."""
        out = run(["docker", "run", "--rm", "--network", "none", "-v", f"{self.name}_logs:/logs:ro", "--entrypoint",
                   "sh", self.images["vpn"], "-c", "cat /logs/vpn/console-*.log 2>/dev/null"]).stdout
        return [entry.split(" ", 1)[1] for entry in out.splitlines() if " " in entry]

    def validate(self):
        """Exit code and the error lines of a one-off validate-env with the current .env."""
        result = self.compose("run", "--rm", "--no-deps", "-T", "validate-env", timeout=120)
        return result.returncode, [e for e in result.stderr.splitlines() if e.startswith("[validate-env] ERROR")]

    # ---- Compose and Docker ----------------------------------------------------------------------------------
    def compose(self, *args, timeout=600, env_file=None):
        extra = ["--env-file", str(env_file)] if env_file else []
        return run(["docker", "compose", "-p", self.name, *extra, *args], cwd=self.clone, timeout=timeout)

    def config(self, env_file, clone=None):
        result = run(["docker", "compose", "-p", self.name, "--env-file", str(env_file), "config", "--format",
                      "json"], cwd=clone or self.clone, check=True)
        return json.loads(result.stdout.replace(str(clone or self.clone), "<ROOT>"))

    def up(self, *services, timeout=600):
        return self.compose("up", "-d", "--no-build", *services, timeout=timeout)

    def cid(self, service):
        return self.compose("ps", "-q", service).stdout.strip()

    def inspect(self, container):
        result = run(["docker", "inspect", container])
        return json.loads(result.stdout)[0] if result.returncode == 0 else {}

    def health(self):
        return self.inspect(self.cid("vpn")).get("State", {}).get("Health", {}).get("Status")

    def exec(self, service, *command, user=None):
        extra = ["-u", user] if user else []
        return self.compose("exec", "-T", *extra, service, *command, timeout=120)

    def lines(self, service="vpn", since=None):
        """(timestamp, text) of the own lines of `service` (log timestamps of Docker)."""
        args = ["logs", "--no-color", "--no-log-prefix", "-t"] + (["--since", since] if since else []) + [service]
        out = []
        for entry in self.compose(*args).stdout.splitlines():
            stamp_text, _, text = entry.partition(" ")
            if text.startswith(PREFIX):
                out.append((stamp(stamp_text), text))
        return out

    def texts(self, since=None):
        return [text for _, text in self.lines(since=since)]

    def seen(self, text, since=None, count=1):
        return sum(t == text for t in self.texts(since)) >= count

    def first(self, text, since=None):
        return next((s for s, t in self.lines(since=since) if t == text), None)

    def marker(self):
        return self.exec("vpn", "test", "-e", "/run/vpn/connected").returncode == 0

    def https(self, url):
        return self.exec("sync", "python3", "-c", HTTPS_PROBE, url).stdout.strip()

    def peers(self, service):
        return [line.split()[1] for line in self.compose("logs", "--no-color", "--no-log-prefix", service).stdout
                .splitlines() if line.startswith("peer ")]

    def server_attempts(self):
        return self.compose("logs", "--no-color", "mock-vpn").stdout.count("TLS: Initial packet from")

    def netns(self, service):
        return self.exec(service, "python3" if service != "vpn" else "readlink", *(
            ["-c", "import os; print(os.readlink('/proc/1/ns/net'))"] if service != "vpn" else ["/proc/1/ns/net"]
        )).stdout.strip()

    def interfaces(self, service):
        return self.exec(service, "python3", "-c", "import socket; print(' '.join(n for _, n in "
                         "socket.if_nameindex()))").stdout.split()

    def openvpn_pids(self):
        return self.exec("vpn", "pgrep", "-x", "openvpn").stdout.split()

    def ip_of(self, service):
        info = self.inspect(self.cid(service))
        return [n["IPAddress"] for n in info.get("NetworkSettings", {}).get("Networks", {}).values()]

    def recreate(self, **env):
        self.set_env(**env)
        since = str(int(time.time()) - 1)
        result = self.up("--force-recreate", "vpn", "sync")
        return result, since

    def cleanup(self):
        self.compose("down", "-v", "--remove-orphans", "-t", "2", timeout=300)
        run(["docker", "rm", "-f", f"{self.name}-pki"])
        for image in self.images.values():
            run(["docker", "image", "rm", "-f", image])
        leftovers = run(["docker", "ps", "-aq", "--filter", f"label=com.docker.compose.project={self.name}"])
        volumes = run(["docker", "volume", "ls", "-q", "--filter", f"label=com.docker.compose.project={self.name}"])
        networks = run(["docker", "network", "ls", "-q", "--filter", f"label=com.docker.compose.project={self.name}"])
        shutil.rmtree(self.dir, ignore_errors=True)
        return [x for r in (leftovers, volumes, networks) for x in r.stdout.split()]


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--commit", default="HEAD")
    parser.add_argument("--start", default="pkg/vpn/start")
    args = parser.parse_args(argv)
    begin = time.monotonic()
    a = Acceptance(args.repo.resolve(), args.commit, args.start)
    note(f"project {a.name}, commit {a.commit[:12]}, dir {a.dir}")
    try:
        accept(a)
    finally:
        rest = a.cleanup()
        report("cleanup: no container, volume or network of the project left", not rest, f"{len(rest)} left")
    failed = [label for label, ok in RESULTS if not ok]
    print(f"RESULT {len(RESULTS) - len(failed)}/{len(RESULTS)} passed in {int(time.monotonic() - begin)} s", flush=True)
    return 1 if failed else 0


def accept(a: Acceptance):
    base = {"IMT_USER": '"synthetic-user"', "IMT_PASS": '"synthetic-pass"'}
    (a.dir / "base.env").write_text("".join(f"{k}={v}\n" for k, v in base.items()))
    (a.dir / "vpn.env").write_text((a.dir / "base.env").read_text() + "COMPOSE_FILE=compose.yaml:services/vpn/compose.yaml\n")
    (a.dir / "override.env").write_text((a.dir / "base.env").read_text()
                                        + "COMPOSE_FILE=compose.yaml:compose.override.yaml:services/vpn/compose.yaml\n")

    # A0: without the extra file the configuration equals the one before the package, apart from validate-env.
    now, before = a.config(a.dir / "base.env"), a.config(a.dir / "base.env", a.before)
    validate = now["services"]["validate-env"]["environment"]
    added = {k: validate.pop(k) for k in ("VPN_CERTIFICATE", "VPN_CERTIFICATE_PASSWORD") if k in validate}
    report("A0 without COMPOSE_FILE: config equal to pkg/vpn/start apart from the two validate-env values",
           now == before and added == {"VPN_CERTIFICATE": "", "VPN_CERTIFICATE_PASSWORD": ""})
    report("A0 no service vpn, sync without network_mode",
           "vpn" not in now["services"] and "network_mode" not in now["services"]["sync"])

    # A1: with the extra file only sync moves; vpn least privilege; the override stays effective in COMPOSE_FILE.
    on = a.config(a.dir / "vpn.env")
    vpn, sync = on["services"]["vpn"], on["services"]["sync"]
    others = all(on["services"][s] == before["services"][s] or s == "validate-env"
                 for s in before["services"] if s != "sync")
    moved = [s for s, d in on["services"].items() if str(d.get("network_mode", "")).startswith("service:")]
    report("A1 only sync has network_mode service:vpn; the other services unchanged",
           moved == ["sync"] and sync["network_mode"] == "service:vpn" and others and "networks" not in sync)
    report("A1 vpn: cap_add NET_ADMIN, devices tun, read_only, tmpfs /run/vpn, environment exactly the two values",
           vpn["cap_add"] == ["NET_ADMIN"] and vpn["cap_drop"] == ["ALL"] and vpn["read_only"] is True
           and len(vpn["devices"]) == 1 and json.dumps(vpn["devices"]).count("/dev/net/tun") == 2,
           f"devices {vpn['devices']}")
    report("A1 vpn environment", set(vpn["environment"]) == {"VPN_CERTIFICATE", "VPN_CERTIFICATE_PASSWORD"}
           and vpn["tmpfs"] == ["/run/vpn:mode=0700"] and vpn["build"]["context"] == "<ROOT>")
    shutil.copy(a.clone / "docs/examples/compose.override.yaml", a.clone / "compose.override.yaml")
    with_override = a.config(a.dir / "override.env")
    (a.clone / "compose.override.yaml").unlink()
    report("A1 with compose.override.yaml in COMPOSE_FILE its bind mounts stay (R10)",
           all(v["type"] == "bind" for v in with_override["services"]["sync"]["volumes"])
           and with_override["services"]["sync"]["network_mode"] == "service:vpn")

    # Images and test PKI.
    built = a.build()
    if not report("build: VPN image from its Dockerfile, test, mock and offline Python images", built.returncode == 0,
                  built.stderr[-300:] if built.returncode else ""):
        return
    a.write_overrides()
    pkgs = run(["docker", "run", "--rm", "--network", "none", "--entrypoint", "apk", a.images["vpn"], "info", "-v"])
    versions = {line.rsplit("-", 2)[0]: line for line in pkgs.stdout.split()}
    report("build: pinned packages in the image", [versions.get(p) for p in ("openvpn", "iproute2", "openssl")] == [
        "openvpn-2.6.20-r0", "iproute2-6.15.0-r0", "openssl-3.5.9-r0"])

    common = dict(IMT_USER='"synthetic-user"', IMT_PASS='"synthetic-pass"',
                  COMPOSE_FILE="compose.yaml:services/vpn/compose.yaml:images.yaml:acceptance.yaml",
                  VPN_CERTIFICATE=a.certificate("client"), VPN_CERTIFICATE_PASSWORD=f'"{a.secret}"',
                  ACCEPT_VPN_IMAGE=a.images["test"], ACCEPT_FIRST_PAUSE="5", ACCEPT_MAX_PAUSE="10", ACCEPT_GIVE_UP="600")

    # R9: the product device on this host (no /dev/net/tun) stops the start with a Docker message.
    a.set_env(**common)
    (a.clone / "r9.yaml").write_text(f"services:\n  vpn:\n    image: {a.images['vpn']}\n    pull_policy: never\n"
                                     f"  vpn-init:\n    image: {a.images['vpn']}\n    pull_policy: never\n")
    r9 = a.compose("-f", "compose.yaml", "-f", "services/vpn/compose.yaml", "-f", "images.yaml", "-f", "r9.yaml",
                   "up", "-d", "--no-build", "vpn")
    report("R9 without /dev/net/tun on the host the start fails with a Docker message",
           r9.returncode != 0 and "/dev/net/tun" in r9.stderr, r9.stderr.strip().splitlines()[-1][-160:] if r9.stderr else "")
    a.compose("-f", "compose.yaml", "-f", "services/vpn/compose.yaml", "-f", "images.yaml", "-f", "r9.yaml",
              "rm", "-f", "-s", "vpn")

    # A2: connection.
    a.up("mock-vpn", "mock-vimp", "mock-panda")
    wait_until(lambda: "listening vimp" in a.compose("logs", "mock-vimp").stdout, 30)
    start = time.time()
    result = a.up("vpn", "sync")
    report("A2 up -d vpn sync", result.returncode == 0, result.stderr.strip()[-200:] if result.returncode else "")
    connected = wait_until(lambda: a.first(f"{PREFIX}[INFO] vpn_connected routes=1"), 60)
    marker_at = time.time() if a.marker() else None
    report("A2 line vpn_connected routes=1 and marker within 30 s",
           connected and connected - start <= 30 and marker_at, f"{connected - start:.1f} s" if connected else "")
    healthy = wait_until(lambda: a.health() == "healthy", 80, 2)
    report("A2 healthy within interval + timeout + 5 s = 70 s after the marker",
           healthy and time.time() - marker_at <= 72, f"{time.time() - marker_at:.0f} s")
    hc = a.inspect(a.cid("vpn"))["Config"]["Healthcheck"]
    report("A2 health check of the image: 60 s, 5 s, 3 retries, test -e /run/vpn/connected",
           hc["Interval"] == 60e9 and hc["Timeout"] == 5e9 and hc["Retries"] == 3
           and hc["Test"] == ["CMD", "test", "-e", "/run/vpn/connected"])
    logs = a.compose("logs", "--no-color", "vpn").stdout
    report("A2 pushed route, redirect-gateway and DNS dropped (route-nopull, P3)",
           all(f"option '{o}' cannot be used in this context ([PUSH-OPTIONS])" in logs
               for o in ("route", "redirect-gateway", "dhcp-option")))
    cmdline = a.exec("vpn", "sh", "-c", "tr '\\0' ' ' </proc/$(pgrep -x openvpn)/cmdline").stdout
    report("A2 openvpn with one host route for vimp.test via vpn_gateway",
           "--route 10.98.0.10 255.255.255.255 vpn_gateway" in cmdline and cmdline.count("--route ") == 1)
    same = a.netns("vpn") == a.netns("sync") != ""
    report("A2 sync shares the network namespace of vpn", same)
    panda = a.https("https://panda.test/")
    report("A2 HTTPS from sync to mock PANDA: 200 directly, sender = address of vpn",
           panda == "200" and a.peers("mock-panda")[-1:] == a.ip_of("vpn")[:1], f"{panda}")
    vimp = a.https("https://vimp.test/")
    route = a.exec("vpn", "ip", "route", "get", "10.98.0.10")
    report("A2 (no tun, D490) vimp.test not through a tunnel here: ConnectError, no tun route, mock ViMP unseen",
           vimp == "ConnectError" and "tun" not in route.stdout and a.peers("mock-vimp") == [],
           f"{vimp}; route exit {route.returncode}")

    # A3: the server stops answering (frozen); A4 rounds and pauses follow from the same outage.
    a.compose("pause", "mock-vpn")
    paused = time.time()
    since = str(int(paused) - 1)
    lost = wait_until(lambda: not a.marker() and a.seen(f"{PREFIX}[WARN] vpn_disconnected", since), 40)
    lost_at = a.exec("vpn", "cat", "/run/vpn/lost-at").stdout.strip()
    report("A3 (a) marker gone, lost-at set, vpn_disconnected within ping-restart 15 s + 10 s",
           lost and lost_at.isdigit() and time.time() - paused <= 27, f"{time.time() - paused:.0f} s")
    removed = time.time()
    unhealthy = wait_until(lambda: a.health() == "unhealthy", 200, 3)
    report("A3 (b) unhealthy within retries × interval + timeout + 10 s = 195 s after the marker",
           unhealthy and time.time() - removed <= 197, f"{time.time() - removed:.0f} s")
    vimp, panda = a.https("https://vimp.test/"), a.https("https://panda.test/")
    report("A3 (c) ViMP like without VPN (ConnectError here), mock PANDA 200, vpn and sync running",
           vimp == "ConnectError" and panda == "200"
           and all(a.inspect(a.cid(s))["State"]["Running"] for s in ("vpn", "sync")), f"{vimp}, {panda}")
    failed = wait_until(lambda: [t for t in a.texts(since) if "vpn_round_failed" in t][:3]
                        if len([t for t in a.texts(since) if "vpn_round_failed" in t]) >= 3 else None, 120, 2)
    report("A4 rounds with doubled, capped pauses 5/10/10 s",
           failed == [f"{PREFIX}[WARN] vpn_round_failed pause={p}" for p in (5, 10, 10)], f"{failed}")
    a.compose("unpause", "mock-vpn")
    since2 = str(int(time.time()) - 1)
    back = wait_until(lambda: a.seen(f"{PREFIX}[INFO] vpn_connected routes=1", since2), 60)
    report("A4 server back: the next round connects", back)
    a.compose("pause", "mock-vpn")
    since3 = str(int(time.time()) - 1)
    reset = wait_until(lambda: [t for t in a.texts(since3) if "vpn_round_failed" in t][:1], 80, 2)
    report("A4 after a connection the pause starts again at 5 s", reset == [f"{PREFIX}[WARN] vpn_round_failed pause=5"],
           f"{reset}")

    # A5 (a): never connected, server frozen from the start, deadline 30 s.
    result, since = a.recreate(ACCEPT_GIVE_UP="30")
    started = stamp(a.inspect(a.cid("vpn"))["State"]["StartedAt"])
    halted = wait_until(lambda: a.first(f"{PREFIX}[ERROR] vpn_halted reason=no_connection", since), 70)
    report("A5 (a) never connected: vpn_halted reason=no_connection 30–45 s after the start",
           halted and 30 <= halted - started <= 45, f"{halted - started:.1f} s" if halted else "no halt")
    # A5 (c): after the halt 60 s without a new line and without openvpn.
    count = len(a.lines(since=since))
    time.sleep(60)
    route = a.exec("vpn", "ip", "route", "get", "10.98.0.10")
    report("A5 (c) after the halt 60 s no new line, no openvpn, no tunnel route",
           len(a.lines(since=since)) == count and not a.openvpn_pids() and "tun" not in route.stdout)
    # A6: HUP in the halt with the server back.
    a.compose("unpause", "mock-vpn")
    since = str(int(time.time()) - 1)
    a.compose("kill", "-s", "HUP", "vpn")
    report("A6 HUP in the halt: vpn_retry_requested, then connected",
           wait_until(lambda: a.seen(f"{PREFIX}[INFO] vpn_retry_requested", since)
                      and a.seen(f"{PREFIX}[INFO] vpn_connected routes=1", since), 60))
    # A5 (b): connected 40 s with deadline 20 s, then the server freezes; openvpn still tries when the halt comes.
    result, since = a.recreate(ACCEPT_GIVE_UP="20", ACCEPT_VPN_IMAGE=a.images["slow"])
    up = wait_until(lambda: a.first(f"{PREFIX}[INFO] vpn_connected routes=1", since), 60)
    time.sleep(40)
    standing = not a.seen(f"{PREFIX}[ERROR] vpn_halted reason=no_connection", since) and a.marker()
    a.compose("pause", "mock-vpn")
    halted = wait_until(lambda: a.first(f"{PREFIX}[ERROR] vpn_halted reason=no_connection", since), 80, 2)
    lost_at = a.exec("vpn", "cat", "/run/vpn/lost-at").stdout.strip()
    delay = halted - int(lost_at) if halted and lost_at.isdigit() else None
    after = a.texts(since)
    report("A5 (b) no halt while the tunnel stands 40 s (deadline 20 s)", up and standing)
    # P8: openvpn ends after the loss (auth-nocache); the next round's handshake (hand-window 40 s) still runs when
    # the deadline passes, so the halt follows a disconnect without a failed round in between.
    report("A5 (b) halt 20–35 s after lost-at while openvpn was still trying; openvpn ended afterwards",
           delay is not None and 20 <= delay <= 35 and not a.openvpn_pids()
           and after[-2:] == [f"{PREFIX}[WARN] vpn_disconnected", f"{PREFIX}[ERROR] vpn_halted reason=no_connection"],
           f"{delay:.1f} s; {after[-3:]}" if delay is not None else f"no halt; {after[-3:]}")

    # A7: expired certificate, missing values; the server sees no attempt (wrong password and more: A14).
    a.compose("unpause", "mock-vpn")
    for label, env, reason in (
            ("expired certificate", dict(VPN_CERTIFICATE=a.certificate("expired")), "certificate_expired"),
            ("both values empty", dict(VPN_CERTIFICATE="", VPN_CERTIFICATE_PASSWORD='""'), "credentials_missing")):
        attempts = a.server_attempts()
        result, since = a.recreate(**{**common, "ACCEPT_GIVE_UP": "600", **env})
        halt = wait_until(lambda: a.seen(f"{PREFIX}[ERROR] vpn_halted reason={reason}", since), 40)
        time.sleep(5)
        running = all(a.inspect(a.cid(s)).get("State", {}).get("Running") for s in ("vpn", "sync"))
        report(f"A7 {label}: halt {reason}, no attempt at the server, vpn and sync running",
               halt and a.server_attempts() == attempts and running and not a.openvpn_pids())
    a.compose("rm", "-f", "-s", "vpn", "sync")
    for label, env in (("only the certificate", dict(VPN_CERTIFICATE=a.certificate("client"), VPN_CERTIFICATE_PASSWORD='""')),
                       ("only the password", dict(VPN_CERTIFICATE="", VPN_CERTIFICATE_PASSWORD=f'"{a.secret}"'))):
        a.set_env(**{**common, **env})
        result = a.up("vpn", "sync")
        code = a.inspect(a.compose("ps", "-aq", "validate-env").stdout.strip()).get("State", {}).get("ExitCode")
        report(f"A7 {label}: validate-env exit 4, vpn and sync not started",
               result.returncode != 0 and code == 4 and not a.cid("vpn") and not a.cid("sync"), f"exit {code}")

    # A8: a legacy .p12 (RC2) connects (P9: -legacy and --providers legacy default).
    result, since = a.recreate(**{**common, "VPN_CERTIFICATE": a.certificate("legacy")})
    report("A8 legacy .p12 connects", wait_until(lambda: a.seen(f"{PREFIX}[INFO] vpn_connected routes=1", since), 60))

    # A9: secrets.
    result, since = a.recreate(**common)
    wait_until(lambda: a.seen(f"{PREFIX}[INFO] vpn_connected routes=1", since), 60)
    certificate = common["VPN_CERTIFICATE"]
    pieces = [a.secret, certificate, certificate[len(certificate) // 2:len(certificate) // 2 + 24]]
    all_logs = a.compose("logs", "--no-color").stdout
    console = run(["docker", "run", "--rm", "--network", "none", "-v", f"{a.name}_logs:/logs:ro", "--entrypoint",
                   "sh", a.images["vpn"], "-c", "find /logs -type f -exec cat {} +"]).stdout
    proc = a.exec("vpn", "sh", "-c", "for p in /proc/[0-9]*; do tr '\\0' ' ' <$p/cmdline; echo; done; "
                  "tr '\\0' '\\n' </proc/$(pgrep -x openvpn)/environ").stdout
    modes = a.exec("vpn", "stat", "-c", "%a %n", *[f"/run/vpn/{n}" for n in (
        "certificate.p12", "certificate-password", "connected", "connected-once")]).stdout.split("\n")
    sync_env = json.dumps(a.inspect(a.cid("sync"))["Config"]["Env"])
    report("A9 password, Base64 value and a piece of it in no Compose log and not under logs/",
           not any(p in all_logs or p in console for p in pieces), f"console {len(console)} bytes")
    report("A9 not in any /proc/*/cmdline of vpn nor in the environment of openvpn",
           not any(p in proc for p in pieces) and "VPN_CERTIFICATE" not in proc)
    report("A9 files under /run/vpn 0600", all(m.startswith("600 ") for m in modes if m), f"{modes}")
    report("A9 docker inspect of sync shows no VPN value", "VPN_" not in sync_env and a.secret not in sync_env)
    vpn_env = json.dumps(a.inspect(a.cid("vpn"))["Config"]["Env"])
    note(f"known limit (D114, D434): docker inspect of vpn shows the values: {a.secret in vpn_env}")

    # A12: rights.
    caps = a.exec("vpn", "sh", "-c", "grep CapEff /proc/$(pgrep -f start_vpn.sh | head -n 1)/status; "
                  "grep CapEff /proc/$(pgrep -x openvpn)/status").stdout.split()
    sync_caps = a.exec("sync", "sh", "-c", "grep CapEff /proc/1/status").stdout.split()
    info = a.inspect(a.cid("vpn"))
    report("A12 CapEff of start_vpn.sh and openvpn exactly NET_ADMIN, sync 0, vpn read-only root",
           caps == ["CapEff:", NET_ADMIN, "CapEff:", NET_ADMIN] and sync_caps == ["CapEff:", "0" * 16]
           and info["HostConfig"]["ReadonlyRootfs"] is True and info["HostConfig"]["CapAdd"] == ["CAP_NET_ADMIN"],
           f"{caps} {sync_caps}")

    # A10: recreate and restart (P4).
    a.up("--force-recreate", "vpn")
    lone = a.interfaces("sync")
    note(f"P4: after up -d --force-recreate vpn alone, sync has the interfaces {lone}")
    a.up("vpn", "sync")
    report("A10 after up -d --force-recreate vpn: sync without network until the next up -d, then recreated with "
           "network (A2 again: same namespace, PANDA 200)",
           lone == ["lo"] and a.netns("vpn") == a.netns("sync") != "" and a.https("https://panda.test/") == "200"
           and wait_until(lambda: a.marker(), 60))
    sync_before = a.cid("sync")
    restart = a.compose("restart", "vpn")
    report("A10 docker compose restart vpn restarts sync too; afterwards same namespace and PANDA 200",
           restart.returncode == 0 and a.cid("sync") == sync_before and a.netns("vpn") == a.netns("sync") != ""
           and a.https("https://panda.test/") == "200")

    # A11: no other service in the tunnel.
    created = a.compose("create", "--no-build", "calendar-sync", "encode-videos")
    modes = {s: a.inspect(a.compose("ps", "-aq", s).stdout.strip()).get("HostConfig", {}).get("NetworkMode")
             for s in ("sync", "calendar-sync", "encode-videos", "validate-env", "initialize-storage")}
    vpn_id = a.cid("vpn")
    report("A11 only sync shares vpn; calendar-sync in the default network, encode-videos and the one-shots without",
           modes["sync"] == f"container:{vpn_id}" and modes["calendar-sync"] == f"{a.name}_default"
           and modes["encode-videos"] == modes["validate-env"] == modes["initialize-storage"] == "none",
           f"{modes}; create exit {created.returncode}")

    # A14 (D511, D512): every input form; vpn started without validate-env, which runs on its own.
    accept_input_forms(a, common)

    # A15 (D510): logs/vpn/ belongs to SYNC_UID with group SYNC_GID, setgid and group-writable; the file 0640.
    modes = run(["docker", "run", "--rm", "--network", "none", "-v", f"{a.name}_logs:/logs:ro", "--entrypoint", "sh",
                 a.images["vpn"], "-c", "stat -c '%a %u %g' /logs/vpn; stat -c '%a %u %g' /logs/vpn/console-*.log"
                 ]).stdout.split("\n")
    report("A15 logs/vpn 2770 1000:1000, files 640 root:1000", modes[0] == "2770 1000 1000"
           and all(m == "640 0 1000" for m in modes[1:] if m), f"{modes}")

    # A13: switch off.
    a.set_env(COMPOSE_FILE="compose.yaml:images.yaml")
    off = a.up("--remove-orphans", "sync")
    mode = a.inspect(a.cid("sync")).get("HostConfig", {}).get("NetworkMode")
    report("A13 without the extra file and with --remove-orphans: no vpn, sync in the default network",
           off.returncode == 0 and not a.compose("ps", "-aq", "vpn").stdout.strip() and mode == f"{a.name}_default",
           f"{mode}")


def accept_input_forms(a: Acceptance, common):
    wrong = '"synthetic-wrong-pass"'
    wrapped = a.certificate("legacy")
    wrapped = '"' + "\n".join(wrapped[i:i + 76] for i in range(0, len(wrapped), 76)) + '\n"'
    connected = f"{PREFIX}[INFO] vpn_connected routes=1"
    cases = (  # label, VPN_CERTIFICATE, VPN_CERTIFICATE_PASSWORD, own line of vpn, class of validate-env or None
        ("p12 legacy", a.certificate("legacy"), None, connected, None),
        ("p12 modern", a.certificate("client"), None, connected, None),
        ("PEM unencrypted, no password", a.certificate("plain.pem"), '""', connected, None),
        ("PEM encrypted", a.certificate("encrypted.pem"), None, connected, None),
        ("Base64 with line breaks in double quotes", wrapped, None, connected, None),
        ("p12 wrong password", a.certificate("client"), wrong, "certificate_password_wrong",
         "certificate_password_wrong"),
        ("PEM wrong password", a.certificate("encrypted.pem"), wrong, "certificate_password_wrong", None),
        ("not Base64", '"synthetic-not-base64!"', None, "certificate_not_base64", "certificate_not_base64"),
        ("Base64 of garbage", a.certificate("garbage.bin"), None, "certificate_format_unknown",
         "certificate_format_unknown"),
        ("cut off after the first line", a.certificate("client")[:76], None, "certificate_truncated",
         "certificate_truncated"),
        ("expired", a.certificate("expired"), None, "certificate_expired", None),
        ("PEM without key", a.certificate("certonly.pem"), None, "certificate_key_missing", "certificate_key_missing"),
    )
    pieces = [a.secret, "synthetic-wrong-pass", "PRIVATE KEY", "BEGIN CERTIFICATE"]
    a.up("vpn-init")
    for label, certificate, secret, expected, validation in cases:
        a.set_env(**{**common, "VPN_CERTIFICATE": certificate,
                     "VPN_CERTIFICATE_PASSWORD": secret or common["VPN_CERTIFICATE_PASSWORD"]})
        pieces += [certificate.strip('"')[20:44]] if len(certificate) > 60 else []
        code, errors = a.validate()
        validated = code == 0 and not errors if validation is None else (
            code == 4 and any(e.endswith(f"({validation})") and e.startswith("[validate-env] ERROR VPN_CERTIFICATE")
                              for e in errors))
        since = str(int(time.time()) - 1)
        before = len(a.vpn_log())
        a.compose("up", "-d", "--no-build", "--no-deps", "--force-recreate", "vpn")
        line = expected if expected.startswith(PREFIX) else f"{PREFIX}[ERROR] vpn_halted reason={expected}"
        seen = wait_until(lambda: a.seen(line, since), 60)
        in_file = wait_until(lambda: line in a.vpn_log()[before:], 10)
        report(f"A14 {label}: '{line.removeprefix(PREFIX)}' in docker compose logs vpn and in logs/vpn; validate-env "
               f"{'OK' if validation is None else validation}", seen and in_file and validated,
               f"validate-env exit {code}, {len(errors)} error line(s)")
    logs = a.compose("logs", "--no-color").stdout + "\n".join(a.vpn_log())
    report("A14 no password, certificate piece or key text in any Compose log or in logs/vpn",
           not any(p and p in logs for p in pieces), f"{len(pieces)} pieces")
    a.recreate(**common)  # vpn and sync back together in one namespace for A13 (P4)


if __name__ == "__main__":
    sys.exit(main())
