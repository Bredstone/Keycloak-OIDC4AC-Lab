"""Compares the exported results of both servers, module by module.

Usage: compare.py <official export.zip> <oidc4ac export.zip>
Prints a summary and exits with 1 if a module failed or the results differ.
"""

import json
import sys
import zipfile
from collections import Counter


def load(path: str) -> dict:
    modules = {}
    with zipfile.ZipFile(path) as export:
        for name in export.namelist():
            log = json.loads(export.read(name)) if name.endswith(".json") else {}
            if "results" not in log:
                continue
            info = log["testInfo"]
            # Scripted browser steps differ, since the laboratory's flow logs in on two pages.
            conditions = Counter((entry["src"], entry["result"]) for entry in log["results"]
                                 if entry.get("result") and entry.get("src") not in ("WebRunner", "BROWSER"))
            modules[f"{info['testName']} ({info['variant']['client_auth_type']})"] = (
                info["status"], info["result"], conditions)
    return modules


official, oidc4ac = load(sys.argv[1]), load(sys.argv[2])
assert official and official.keys() == oidc4ac.keys(), "The exports do not cover the same test modules."
different = [name for name in official if official[name] != oidc4ac[name]]
unsuccessful = [name for modules in (official, oidc4ac) for name, module in modules.items()
                if module[0] != "FINISHED" or module[1] not in ("PASSED", "WARNING", "REVIEW")]
for label, modules in (("official", official), ("oidc4ac", oidc4ac)):
    print(f"{label}: {len(modules)} modules,", dict(sorted(Counter(module[1] for module in modules.values()).items())))
for name in sorted(official):
    print(f"{official[name][1]:8} {oidc4ac[name][1]:8} {name}")
print("different conditions:", different or "none")
print("unsuccessful modules:", unsuccessful or "none")
sys.exit(bool(different or unsuccessful))
