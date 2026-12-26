#!/usr/bin/env bash
# Changes the project's name everywhere it is shown: bash rename.sh "New name"
set -euo pipefail
cd "$(dirname "$0")"
[[ $# == 1 && -n "${1// }" ]] || { echo 'Usage: bash rename.sh "New name"' >&2; exit 2; }
python3 - "$1" <<'PY'
import json, re, sys
new, dom = sys.argv[1].strip(), "web/dom.js"
if not re.fullmatch(r"[\w .&!+-]{1,40}", new):
    sys.exit("Use up to 40 letters, numbers, spaces or simple marks.")
old = json.loads(re.search(r'NAME = (".*?")', open(dom).read())[1])
for path in (dom, "README.md", "docs/write-up.md", "docs/video-script.md"):
    text = open(path).read()
    text = re.sub(rf"(?<!\w){re.escape(old)}(?!\w)", lambda m: new, text)
    open(path, "w").write(text)
print(f"{old} is now {new}. Reload the demo page to see it.")
PY
