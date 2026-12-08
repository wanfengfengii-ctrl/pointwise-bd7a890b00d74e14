"""Serve both workday APIs with independent SQLite files."""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from listening.service import run_listening_service
from release.service import HallRequestHandler, run_hall_service


class ReadyHall(HallRequestHandler):
    def do_GET(self):
        if self.path == '/healthz':
            self.send_json(200, {'hall': 'ready', 'listening': self.server.peer})
        else:
            self.send_json(404, {'error': 'route_missing'})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--host', default='127.0.0.1', choices=['127.0.0.1'])
    parser.add_argument('--port', type=int, default=8765)
    args = parser.parse_args()
    with TemporaryDirectory(prefix='oral-history-') as directory:
        root = Path(directory)
        with run_hall_service(root / 'hall.sqlite', args.host, args.port, '') as hall:
            hall_base = f'http://{args.host}:{hall.server_address[1]}'
            with run_listening_service(root / 'listening.sqlite', args.host, 0, hall_base) as listening:
                hall.peer = f'http://{args.host}:{listening.server_address[1]}'
                hall.RequestHandlerClass = ReadyHall
                listener = Thread(target=listening.serve_forever, daemon=True)
                listener.start()
                try:
                    hall.serve_forever()
                except KeyboardInterrupt:
                    pass
                finally:
                    listening.shutdown()
                    listener.join()


if __name__ == '__main__':
    main()
