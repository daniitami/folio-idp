"""Open a running Folio instance or start a new foreground server."""
import subprocess
import sys
import time
import urllib.request
import webbrowser

URL = "http://127.0.0.1:8765/"


def ready():
    try:
        with urllib.request.urlopen(URL, timeout=1) as response:
            return b"<title>Folio" in response.read(1024)
    except OSError:
        return False


if __name__ == "__main__":
    if ready():
        webbrowser.open(URL)
    else:
        server = subprocess.Popen([sys.executable, "server.py"])
        for _ in range(80):
            if server.poll() is not None:
                sys.exit(server.returncode)
            if ready():
                webbrowser.open(URL)
                break
            time.sleep(0.25)
        try:
            sys.exit(server.wait())
        except KeyboardInterrupt:
            server.wait()
