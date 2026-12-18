"""Forward Pod-local TLS connections to the existing Windows test SMTP service."""

import selectors
import socket
from socketserver import BaseRequestHandler, ThreadingTCPServer


class Relay(BaseRequestHandler):
    def handle(self):
        with socket.create_connection(('host.docker.internal', 8465), timeout=5) as upstream:
            upstream.settimeout(20)
            self.request.settimeout(20)
            with selectors.DefaultSelector() as ready:
                ready.register(self.request, selectors.EVENT_READ, upstream)
                ready.register(upstream, selectors.EVENT_READ, self.request)
                while connections := ready.select(timeout=30):
                    for source, _ in connections:
                        chunk = source.fileobj.recv(65536)
                        if not chunk:
                            return
                        source.data.sendall(chunk)


class Server(ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


if __name__ == '__main__':
    with Server(('127.0.0.1', 8465), Relay) as server:
        server.serve_forever()
