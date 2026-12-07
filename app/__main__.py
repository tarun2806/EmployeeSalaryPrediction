"""`python -m app` — development server and one-shot cleanup CLI.

    python -m app            # dev server on 127.0.0.1:5000
    python -m app sweep      # bounded cleanup for schedulers (see
                             # docs/release/SCHEDULED_CLEANUP_SETUP.md)
"""
import json
import sys

from .main import app, run_cleanup

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "sweep":
        # One-shot bounded cleanup for schedulers (cron / Task Scheduler).
        # Vercel Cron hitting a protected endpoint is NOT used — jobs are
        # ephemeral so an always-on worker is unnecessary; see docs.
        with app.app_context():
            print(json.dumps(run_cleanup(), indent=2))
    else:
        app.run(host="127.0.0.1", port=5000, debug=False)
