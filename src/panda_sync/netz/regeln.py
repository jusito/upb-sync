"""request-policy.md als Daten (Hosts; die Regeltabelle folgt in Schritt 3)."""

HOST_PANDA = "panda.uni-paderborn.de"
HOST_VIMP = "videos.uni-paderborn.de"
HOST_PAUL_DSF = "paul-dsf.uni-paderborn.de"
HOST_PAUL = "paul.uni-paderborn.de"
HOST_UNIWEB = "www.uni-paderborn.de"
HOSTS_YOUTUBE = ("www.youtube.com", "youtube.com", "m.youtube.com", "youtu.be")
DOMAIN_GOOGLEVIDEO = "googlevideo.com"

HOSTS_EXAKT = frozenset(
    (HOST_PANDA, HOST_VIMP, HOST_PAUL_DSF, HOST_PAUL, HOST_UNIWEB, *HOSTS_YOUTUBE)
)


def passt_platzhalter(host: str, domain: str) -> bool:
    """`*.<domain>` passt nur auf ganze DNS-Labels vor `.<domain>` (Policy §1.1)."""
    if not host.endswith("." + domain):
        return False
    labels = host[: -len(domain) - 1].split(".")
    return all(l and len(l) <= 63 and all(c.isascii() and (c.isalnum() or c == "-") for c in l) for l in labels)


def host_bekannt(host: str) -> bool:
    return host in HOSTS_EXAKT or passt_platzhalter(host, DOMAIN_GOOGLEVIDEO)
