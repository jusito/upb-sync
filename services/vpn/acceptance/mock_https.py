"""UPB Sync, Docker-Abnahme vpn (plan vpn §8): HTTPS-Mock (Mock-ViMP, Mock-PANDA) mit Test-Zertifikat.

Usage: python3 -I mock_https.py <address> <name>   (Zertifikat /mock/<name>.crt, Schlüssel /mock/<name>.key)
Schreibt je Verbindung `peer <adresse>` nach stdout und antwortet auf jeden GET mit 200.
"""

import http.server
import ssl
import sys
import time


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = b"ok\n"
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class Server(http.server.ThreadingHTTPServer):
    def get_request(self):
        sock, peer = super().get_request()
        print(f"peer {peer[0]}", flush=True)
        return sock, peer


def main(argv):
    if len(argv) != 2:
        print("[mock-https] ERROR call: mock_https.py <address> <name>", file=sys.stderr)
        return 4
    address, name = argv
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(f"/mock/{name}.crt", f"/mock/{name}.key")
    for _ in range(100):  # the mock server adds 10.98.0.10 to lo when it starts
        try:
            server = Server((address, 443), Handler)
            break
        except OSError:
            time.sleep(0.1)
    else:
        print("[mock-https] ERROR bind", file=sys.stderr)
        return 1
    server.socket = context.wrap_socket(server.socket, server_side=True)
    print(f"listening {name}", flush=True)
    server.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
