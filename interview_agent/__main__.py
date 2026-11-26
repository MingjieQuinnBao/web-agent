"""python -m interview_agent --port 8788"""

import argparse
import logging

from .bootstrap import create_application
from .config import Settings
from .web.server import create_server


def main():
    parser = argparse.ArgumentParser(description="Interview Agent")
    parser.add_argument("--port", type=int)
    args = parser.parse_args()
    settings = Settings.load()
    app = create_application(settings)
    logging.basicConfig(filename=settings.data_dir / "server.log", level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s %(message)s", encoding="utf-8")
    with create_server(app, args.port if args.port is not None else settings.port) as server:
        print(f"Interview Agent: http://127.0.0.1:{server.server_port} (model: {app.model_name})", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
