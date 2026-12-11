"""Run Bastion verification through SSH without adding Bastion to the service LAN.

Only the lab VIP uses the SSH forward. Other HTTPS destinations retain their
normal route. The temporary CONNECT proxy binds localhost and exits with its child.
"""
import contextlib
import json
import os
from pathlib import Path
import selectors
import socket
import socketserver
import subprocess
import sys
import threading
import time

ROOT = Path(__file__).resolve().parent

class Proxy(socketserver.BaseRequestHandler):
    def handle(self):
        self.request.settimeout(60)
        header = b''
        while b'\r\n\r\n' not in header:
            chunk = self.request.recv(4096)
            if not chunk or len(header) + len(chunk) > 16384:
                return
            header += chunk
        first = header.split(b'\r\n', 1)[0].decode('ascii')
        method, authority, _ = first.split(' ', 2)
        if method != 'CONNECT':
            self.request.sendall(b'HTTP/1.1 405 Method Not Allowed\r\n\r\n')
            return
        host, port = authority.rsplit(':', 1)
        destination = ('127.0.0.1', self.server.forward_port) if host == self.server.vip and port == '443' else (host, int(port))
        try:
            peer = socket.create_connection(destination, timeout=15)
        except OSError:
            self.request.sendall(b'HTTP/1.1 502 Bad Gateway\r\n\r\n')
            return
        with peer, selectors.DefaultSelector() as selector:
            self.request.sendall(b'HTTP/1.1 200 Connection Established\r\n\r\n')
            selector.register(self.request, selectors.EVENT_READ, peer)
            selector.register(peer, selectors.EVENT_READ, self.request)
            while True:
                events = selector.select(60)
                if not events:
                    return
                for key, _ in events:
                    try:
                        data = key.fileobj.recv(65536)
                        if not data:
                            return
                        key.data.sendall(data)
                    except OSError:
                        return

class Server(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = False

def main():
    lab = json.loads((ROOT / 'lab.json').read_text())
    command = [sys.executable, *sys.argv[1:]]
    if not lab.get('service_network'):
        return subprocess.call(command)
    vip = lab['service_network']['vip']
    with socket.socket() as reserve:
        reserve.bind(('127.0.0.1', 0))
        port = reserve.getsockname()[1]
    tunnel = None
    for node in ('worker1', 'worker2'):
        args = ['ssh', '-N', '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes',
                '-o', 'ExitOnForwardFailure=yes', '-o', 'ConnectTimeout=5',
                '-o', 'ServerAliveInterval=15', '-o', 'ServerAliveCountMax=2',
                '-i', lab['ssh_key'], '-L', f'127.0.0.1:{port}:{vip}:443',
                lab['ssh_user'] + '@' + lab['nodes'][node]['ip']]
        tunnel = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        ready = False
        for _ in range(35):
            if tunnel.poll() is not None:
                break
            try:
                with socket.create_connection(('127.0.0.1', port), timeout=0.1):
                    ready = True
                    break
            except OSError:
                time.sleep(0.2)
        if ready:
            break
        tunnel.terminate()
        tunnel.wait(timeout=10)
    if not ready:
        raise RuntimeError('Cannot establish the lab service verification tunnel')
    try:
        with Server(('127.0.0.1', 0), Proxy) as server:
            server.forward_port, server.vip = port, vip
            threading.Thread(target=server.serve_forever, daemon=True).start()
            env = os.environ.copy()
            proxy = 'http://127.0.0.1:' + str(server.server_address[1])
            env['HTTPS_PROXY'] = env['https_proxy'] = proxy
            bypass = ','.join(['localhost', '127.0.0.1', '.svc', '.cluster.local', *[n['ip'] for n in lab['nodes'].values()]])
            env['NO_PROXY'] = env['no_proxy'] = bypass
            try:
                return subprocess.call(command, env=env)
            finally:
                server.shutdown()
    finally:
        tunnel.terminate()
        with contextlib.suppress(subprocess.TimeoutExpired):
            tunnel.wait(timeout=10)
        if tunnel.poll() is None:
            tunnel.kill()

if __name__ == '__main__':
    raise SystemExit(main())
