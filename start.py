"""Sets Axiom up the first time and starts it: python3 start.py [--port 8787]   (Windows: py start.py)"""
import os, subprocess, sys, venv

HERE = os.path.dirname(os.path.abspath(__file__))
HOME = os.path.join(HERE, ".venv")
PYTHON = os.path.join(HOME, *(("Scripts", "python.exe") if os.name == "nt" else ("bin", "python")))
READY = os.path.join(HOME, "ready")


def run(*args):
    return subprocess.run([PYTHON, "-m", *args], cwd=HERE).returncode


if __name__ == "__main__":
    if sys.version_info < (3, 11):
        sys.exit(f"Axiom needs Python 3.11 or newer, and this is {sys.version.split()[0]}. Get it from https://www.python.org/downloads/")
    needs = open(os.path.join(HERE, "requirements.txt")).read()
    if not os.path.exists(READY) or open(READY).read() != needs:
        print("First start: setting up. This takes a few minutes.", flush=True)
        if not os.path.exists(PYTHON):
            venv.create(HOME, with_pip=True)
        if run("pip", "install", "-q", "--disable-pip-version-check", "-r", "requirements.txt"):
            sys.exit("The packages could not be installed. Check the internet connection and run this again.")
        if run("playwright", "install", "--only-shell", "chromium"):
            print("The small browser could not be installed. Axiom still works, but pages built by scripts may come back short.", flush=True)
        with open(READY, "w") as f:
            f.write(needs)
    try:
        sys.exit(subprocess.run([PYTHON, os.path.join(HERE, "server.py"), *sys.argv[1:]], cwd=HERE).returncode)
    except KeyboardInterrupt:
        pass
