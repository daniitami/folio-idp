"""Open a running Folio instance or start a new foreground server."""
import subprocess
import sys
import time
import urllib.request
import webbrowser

URL = "http://127.0.0.1:8765/"


def ready():
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(URL, timeout=1) as response:
            return response.url == URL and b"<title>Folio" in response.read(1024)
    except OSError:
        return False


if __name__ == "__main__":
    if ready():
        webbrowser.open(URL)
    else:
        server = subprocess.Popen([sys.executable, "server.py"])
        for _ in range(480):
            if server.poll() is not None:
                sys.exit(server.returncode)
            if ready():
                webbrowser.open(URL)
                break
            time.sleep(0.25)
        else:
            print("Folio is still starting. Run the launcher again when startup finishes.")
        try:
            sys.exit(server.wait())
        except KeyboardInterrupt:
            server.wait()
