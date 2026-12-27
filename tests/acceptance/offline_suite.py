"""Run from repository root. Restricts audited Python sockets in this process only."""
from pathlib import Path
import sys
import unittest

if __name__ == "__main__":
    attempts = []
    local_queries = []

    def deny_network(event, args):
        if event == 'socket.gethostname':
            local_queries.append(event)
            return
        if event.startswith("socket."):
            attempts.append(event)
            raise PermissionError(event)

    sys.addaudithook(deny_network)
    root = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(root))
    suite = unittest.defaultTestLoader.discover(str(root / "tests"))
    result = unittest.TextTestRunner().run(suite)
    print('Local hostname reads', len(local_queries), 'Blocked socket events', attempts)
    sys.exit(int(bool(attempts) or not result.wasSuccessful() or not result.testsRun))

