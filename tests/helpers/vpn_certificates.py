"""Synthetic test PKI for the VPN certificate checks (plan vpn-usability; D511, D512).

`make(folder, secret)` creates with the local `openssl` a throwaway CA, a client certificate and key, and every input
form of VPN_CERTIFICATE: PKCS#12 modern and legacy (RC2), PEM with an unencrypted, a PKCS#8-encrypted and a
traditionally encrypted key, and the broken forms (no key, no certificate, key without its certificate, expired,
a DER certificate, random bytes). Returns name -> file bytes. Self-made values only; nothing leaves the folder.
"""

import os
import shutil
import subprocess
from pathlib import Path

NAMES = ("modern.p12", "legacy.p12", "expired.p12", "certonly.p12", "plain.pem", "encrypted.pem", "traditional.pem",
         "expired.pem", "certonly.pem", "keyonly.pem", "mismatch.pem", "client.der", "garbage")


def available() -> bool:
    return shutil.which("openssl") is not None


def _openssl(folder: Path, *args: str) -> None:
    subprocess.run(["openssl", *args], cwd=folder, check=True, capture_output=True, stdin=subprocess.DEVNULL)


def make(folder: Path, secret: str) -> dict[str, bytes]:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "secret").write_text(secret, encoding="utf-8")
    run = lambda *args: _openssl(folder, *args)  # noqa: E731
    run("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", "ca.key", "-out", "ca.crt", "-subj",
        "/CN=UPB-Sync-Test-CA", "-days", "30", "-addext", "basicConstraints=critical,CA:TRUE")
    run("req", "-newkey", "rsa:2048", "-nodes", "-keyout", "client.key", "-out", "client.csr", "-subj",
        "/CN=synthetic-client")
    run("x509", "-req", "-in", "client.csr", "-CA", "ca.crt", "-CAkey", "ca.key", "-CAcreateserial", "-days", "30",
        "-out", "client.crt")
    run("x509", "-req", "-in", "client.csr", "-CA", "ca.crt", "-CAkey", "ca.key", "-days", "-1", "-out", "expired.crt")
    common = ("-passout", "file:secret")
    run("pkcs12", "-export", "-inkey", "client.key", "-in", "client.crt", "-certfile", "ca.crt", "-out", "modern.p12",
        *common)
    run("pkcs12", "-export", "-legacy", "-inkey", "client.key", "-in", "client.crt", "-certfile", "ca.crt", "-out",
        "legacy.p12", *common)
    run("pkcs12", "-export", "-inkey", "client.key", "-in", "expired.crt", "-out", "expired.p12", *common)
    run("pkcs12", "-export", "-nokeys", "-in", "client.crt", "-out", "certonly.p12", *common)
    # As `openssl pkcs12 -nodes` writes it: bag attributes, certificates, then the key.
    run("pkcs12", "-in", "modern.p12", "-passin", "file:secret", "-nodes", "-out", "plain.pem")
    run("pkcs8", "-topk8", "-in", "client.key", "-passout", "file:secret", "-out", "client-pkcs8.key")
    run("pkey", "-in", "client.key", "-traditional", "-aes256", "-passout", "file:secret", "-out", "client-trad.key")
    run("x509", "-in", "client.crt", "-outform", "DER", "-out", "client.der")
    text = {name: (folder / name).read_bytes() for name in ("ca.crt", "client.crt", "client.key", "expired.crt",
                                                            "client-pkcs8.key", "client-trad.key")}
    for name, parts in (("encrypted.pem", ("client.crt", "ca.crt", "client-pkcs8.key")),
                        ("traditional.pem", ("ca.crt", "client.crt", "client-trad.key")),
                        ("expired.pem", ("expired.crt", "client.key")), ("certonly.pem", ("client.crt", "ca.crt")),
                        ("keyonly.pem", ("client.key",)), ("mismatch.pem", ("ca.crt", "client.key"))):
        (folder / name).write_bytes(b"".join(text[p] for p in parts))
    (folder / "garbage").write_bytes(bytes((n * 37 + 11) % 256 for n in range(300)))
    os.unlink(folder / "secret")
    return {name: (folder / name).read_bytes() for name in NAMES}
