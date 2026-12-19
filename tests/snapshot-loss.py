"""Refresh behavior after Keycloak restarts and loses its in-memory grant snapshots."""

from __future__ import annotations

import importlib.util
import os
import pathlib
import subprocess
import sys
import time
from types import ModuleType

import requests


ROOT = pathlib.Path(__file__).resolve().parent.parent
os.environ.setdefault("OIDC4AC_E2E_CLIENT_URL", "http://localhost:5003")
os.environ.setdefault("OIDC4AC_E2E_ISSUER", "http://localhost:8186/realms/oidc4ac")


def load_http_suite() -> ModuleType:
    """Reuse the login and result-page helpers of the HTTP suite."""
    specification = importlib.util.spec_from_file_location("oidc4ac_http_suite", ROOT / "e2e/http/run.py")
    module = importlib.util.module_from_spec(specification)
    sys.modules[specification.name] = module
    specification.loader.exec_module(module)
    return module


lab = load_http_suite()


def restart_keycloak() -> None:
    """Restart the same container: its database survives, its caches do not."""
    subprocess.run(["docker", "compose", "-f", str(ROOT / "docker-compose.yml"), "--profile", "browser-e2e",
                    "restart", "keycloak"], check=True)
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        try:
            if requests.get(lab.ISSUER, timeout=3).status_code == 200:
                return
        except requests.RequestException:
            pass
        time.sleep(1)
    raise lab.CheckFailure("Keycloak did not become ready after the restart.")


def refresh(grant: lab.AuthorizationResult) -> lab.AuthorizationResult:
    response = grant.session.post(f"{lab.CLIENT}/refresh", allow_redirects=True, timeout=30)
    return lab.AuthorizationResult(grant.session, response, []).require_success()


def main() -> int:
    grants = {
        "online": lab.authorize(lab.claims(lab.method("pwd"))).require_success(),
        "offline": lab.authorize(lab.claims(lab.method("pwd")), offline_access=True).require_success(),
    }
    sections = ("Verified ID Token", "Access-token-bound UserInfo")
    for label, grant in grants.items():
        refreshed = refresh(grant)
        for section in sections:
            lab.check(lab.detail_list(refreshed.json_section(section)) == lab.detail_list(grant.json_section(section)),
                      f"The {label} refresh changed the event before the restart.")

    restart_keycloak()

    for label, grant in grants.items():
        refreshed = refresh(grant)
        for section in sections:
            lab.check("amr_details" not in refreshed.json_section(section),
                      f"The {label} refresh returned amr_details without its snapshot ({section}).")
        print(f"PASS {label} refresh succeeds and omits amr_details after the snapshot is lost")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
