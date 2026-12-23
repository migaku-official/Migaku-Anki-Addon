"""
Checks that the load check stops before it starts an Anki when a program already listens on one of the add-on's ports,
and names that port. Starts no Anki itself. Run it with `python tests/anki/load_check_ports_test.py`.
"""

import contextlib
import io
import socket
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import load_check  # noqa: E402

assert load_check.PORTS == (44432, 34432, 24432), load_check.PORTS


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
