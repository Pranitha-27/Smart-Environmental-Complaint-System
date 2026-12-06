"""
Entry point.

  python run.py            -> production server (waitress) on port 5000
  FLASK_DEBUG=1 python run.py   -> Flask development server with reloader

The default is waitress because the Flask development server is not meant
for real use - waitress is a small production WSGI server that works on
Windows, Linux and macOS with no extra configuration.
"""
import os

from app import create_app

app = create_app()

if __name__ == "__main__":
    # Host 0.0.0.0 so the app is reachable from other devices on your LAN
    # (e.g. a phone on the same Wi-Fi - useful to test GPS capture).
    port = int(os.environ.get("PORT", "5000"))
    host = os.environ.get("HOST", "0.0.0.0")

    if os.environ.get("FLASK_DEBUG") == "1":
        app.run(host=host, port=port, debug=True)
    else:
        try:
            from waitress import serve
            print(f"* Serving with waitress (production WSGI) "
                  f"on http://{host}:{port}")
            serve(app, host=host, port=port, threads=8)
        except ImportError:
            print("* waitress not installed - falling back to the Flask "
                  "development server (pip install waitress)")
            app.run(host=host, port=port)
