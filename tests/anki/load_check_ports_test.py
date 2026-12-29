"""
Checks that the load check stops before it starts an Anki when a program already listens on one of the add-on's ports,
and names that port, and that it reaches the add-on on any of them. Starts no Anki itself.
Run it with `python tests/anki/load_check_ports_test.py`.
"""

import contextlib
import http.server
import io
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import load_check  # noqa: E402

assert load_check.PORTS == (44432, 34432, 24432), load_check.PORTS


class Addon(http.server.BaseHTTPRequestHandler):
    """
    Answers as the add-on's server does.
    """

    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps({"path": self.path}).encode())

    def log_message(self, *args):
        pass


# An outgoing connection can hold the first port, so the add-on listens on the next one and nothing answers on the first.
result_path = os.path.join(tempfile.mkdtemp(), "result.json")
with http.server.HTTPServer(("127.0.0.1", 0), Addon) as server, socket.socket() as held:
    held.bind(("127.0.0.1", 0))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    ports = [held.getsockname()[1], server.server_port]
    env = {**os.environ, "MIGAKU_LOAD_CHECK_RESULT": result_path, "MIGAKU_LOAD_CHECK_PORTS": json.dumps(ports)}
    subprocess.run([sys.executable, "-c", load_check.CHECKER + "\ntime.sleep(60)"], env=env, timeout=50, check=True)
    server.shutdown()
result = json.loads(Path(result_path).read_text())
assert result["status"] == 200 and result["body"] == {"path": "/srs-check"}, result


class WentOn(Exception):
    """
    Raised where the load check would make its Anki folder, so this test never gets as far as starting Anki.
    """


def go_on(*args, **kwargs):
    raise WentOn


tempfile.mkdtemp = go_on
sys.argv = ["load_check.py", "--expect-tested", "any"]

with socket.create_server(("127.0.0.1", 0)) as other_program, socket.socket() as unused:
    # Bound without listening, so nothing answers on this port and no other program can take it during the test
    unused.bind(("127.0.0.1", 0))
    free_port, taken_port = unused.getsockname()[1], other_program.getsockname()[1]

    load_check.PORTS = (free_port, taken_port)
    output = io.StringIO()
    try:
        with contextlib.redirect_stdout(output):
            load_check.main()
    except SystemExit as stopped:
        assert stopped.code == 1, stopped.code
    else:
        raise AssertionError("the load check went on with a taken port")
    assert f"already listens on port {taken_port}," in output.getvalue(), output.getvalue()

    load_check.PORTS = (free_port,)
    try:
        load_check.main()
    except WentOn:
        pass
    else:
        raise AssertionError("the load check stopped although its port is free")

print("load_check_ports_test passed")
