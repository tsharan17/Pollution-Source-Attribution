"""Small standard-library server with client-route fallback for the website."""
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import argparse
import os
from urllib.parse import urlsplit


class WebsiteHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(Path(__file__).resolve().parent), **kwargs)

    def translate_path(self, path):
        translated = Path(super().translate_path(path))
        root = Path(__file__).resolve().parent
        try:
            relative = translated.relative_to(root)
        except ValueError:
            return str(translated)
        request_parts = Path(urlsplit(path).path.lstrip("/ ")).parts
        if request_parts and request_parts[0] in {"data", "simulation"}:
            public_root = (root / "public").resolve()
            target = (public_root / Path(*request_parts)).resolve()
            if not target.is_relative_to(public_root):
                return str(public_root / "__missing__")
            return str(target)
        return str(translated)

    def send_head(self):
        path = self.translate_path(self.path)
        if not os.path.exists(path) and not self.path.split("?", 1)[0].rsplit("/", 1)[-1].count("."):
            self.path = "/index.html"
        return super().send_head()

    def log_message(self, fmt, *args):
        print("[%s] %s" % (self.log_date_time_string(), fmt % args), flush=True)


def main():
    parser = argparse.ArgumentParser(description="PolSo-19 Website Studio preview server")
    parser.add_argument("--port", type=int, required=True)
    args = parser.parse_args()
    server = ThreadingHTTPServer(("127.0.0.1", args.port), WebsiteHandler)
    print("PolSo-19 Website Studio listening on http://127.0.0.1:%s" % args.port, flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
