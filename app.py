"""Start the Chip Fantasy web app: python app.py

Serves the React site and its API on http://localhost:8000 (this computer only)
and opens it in your browser. The first run builds the site with npm.
"""

import argparse
import os
import shutil
import subprocess
import sys
import threading
import webbrowser

ROOT = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(ROOT, "web")


def build_site(force=False):
    dist = os.path.join(WEB, "dist", "index.html")
    if os.path.exists(dist) and not force:
        return
    npm = shutil.which("npm")
    if not npm:
        raise SystemExit("The site needs to be built once, which needs Node.js. Install the LTS "
                         "version from https://nodejs.org, open a new terminal and run python app.py again.")
    print("Building the site (first run only, takes a minute)...")
    if not os.path.isdir(os.path.join(WEB, "node_modules")):
        subprocess.run([npm, "install"], cwd=WEB, check=True)
    subprocess.run([npm, "run", "build"], cwd=WEB, check=True)


def main():
    ap = argparse.ArgumentParser(description="Run the Chip Fantasy web app")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--rebuild", action="store_true", help="Rebuild the site (after pulling new code)")
    ap.add_argument("--no-browser", action="store_true", help="Don't open a browser tab")
    ap.add_argument("--publish", action="store_true",
                    help="Publish the latest data to Cloudflare Pages and exit (uses Settings > Publish)")
    ap.add_argument("--api-only", action="store_true",
                    help="Only run the API (for npm run dev in web/, which serves the site)")
    args = ap.parse_args()

    try:
        import uvicorn  # noqa: F401
        import fastapi  # noqa: F401
    except ImportError:
        raise SystemExit("Missing packages. Run: pip install -r requirements.txt")

    if args.publish:
        os.chdir(ROOT)
        sys.path.insert(0, ROOT)
        from server.publish import JOB
        try:
            JOB.start(wait=True, echo=True)
        except (ValueError, RuntimeError) as e:
            raise SystemExit(str(e))
        snap = JOB.snapshot()
        print(f"\n{snap['message']} {snap['url']}".rstrip())
        raise SystemExit(0 if snap["state"] == "done" else 1)

    if not args.api_only:
        build_site(force=args.rebuild)

    os.chdir(ROOT)
    sys.path.insert(0, ROOT)
    url = f"http://localhost:{args.port}"
    if not args.no_browser and not args.api_only:
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    print(f"Chip Fantasy is running at {url}  (Ctrl+C to stop)")
    import uvicorn
    uvicorn.run("server.api:app", host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
