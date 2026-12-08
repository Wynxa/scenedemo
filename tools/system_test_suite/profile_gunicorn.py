"""Optional test-only Gunicorn configuration. Start the existing backend manually with --config PATH."""
from pathlib import Path
import sys
def post_worker_init(worker):
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    from system_tests.instrumentation import install
    install()
