"""Writes the test realm and the suite configuration for both servers.

Usage: make-config.py <laboratory realm-import.json> <work directory>

Both realms hold the same two clients and the same user. The realm with OIDC4AC
also takes the laboratory's OIDC4AC settings and its browser flow with the
factor planner, without the laboratory's custom email authenticator.
"""

import copy
import json
import sys
from pathlib import Path

lab = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
work = Path(sys.argv[2])
EMAIL_FLOW = "oidc4ac:email"
PASSWORD = "conformance-password"

USER = {
    "username": "alice", "enabled": True, "email": "alice@example.test", "emailVerified": True,
    "firstName": "Alice", "lastName": "Example", "realmRoles": ["default-roles-conformance"],
    "credentials": [{"type": "password", "value": PASSWORD, "temporary": False}],
    "attributes": {
        "middleName": ["M"], "nickname": ["al"], "profile": ["https://example.test/alice"],
        "picture": ["https://example.test/alice.png"], "website": ["https://example.test"],
        "gender": ["female"], "birthdate": ["1990-01-01"], "zoneinfo": ["America/Sao_Paulo"],
        "locale": ["en"], "updatedAt": ["1700000000"], "phoneNumber": ["+15555550100"],
        "phoneNumberVerified": ["true"], "street": ["Example Street 1"], "locality": ["Example City"],
        "region": ["EX"], "postal_code": ["00000"], "country": ["BR"], "formatted": ["Example Street 1, Example City"],
    },
}


def secret(number: int) -> str:
    return f"conformance-secret-{number}-0123456789abcdef"


def realm(name: str) -> dict:
    callback = f"https://suite:8443/test/a/{name}/callback"
    return {
        "realm": "conformance", "enabled": True, "sslRequired": "none",
        "roles": {"realm": [
            {"name": "offline_access"}, {"name": "uma_authorization"},
            {"name": "default-roles-conformance", "composite": True,
             "composites": {"realm": ["offline_access", "uma_authorization"]}},
        ]},
        "defaultRole": {"name": "default-roles-conformance"},
        "clients": [{
            "clientId": f"conformance-{number}", "enabled": True, "protocol": "openid-connect",
            "publicClient": False, "secret": secret(number), "standardFlowEnabled": True,
            "redirectUris": [callback, f"{callback}?dummy1=lorem&dummy2=ipsum"], "webOrigins": [],
        } for number in (1, 2)],
        "users": [USER],
    }


def suite_config(name: str) -> dict:
    base = f"https://keycloak-{name}:8443/realms/conformance/"
    authorization = f"{base}protocol/openid-connect/auth*"

    def login(placeholder: str | None = None) -> list:
        capture = [["wait", "xpath", "//*", 10, "Sign in", placeholder]] if placeholder else []
        return [{"match": authorization, "tasks": [
            {"task": "Login", "optional": True, "match": f"{base}*", "commands": capture + [
                ["text", "id", "username", "alice", "optional"],
                ["text", "id", "password", PASSWORD, "optional"],
                ["click", "id", "kc-login"]]},
            # The laboratory's flow asks for the password on a second page.
            {"task": "Password page", "optional": True, "match": f"{base}*", "commands": [
                ["text", "id", "password", PASSWORD, "optional"],
                ["click", "id", "kc-login"]]},
            {"task": "Verify complete", "match": "*/test/*/callback*", "commands": [
                ["wait", "id", "submission_complete", 10]]},
        ]}]

    second_login = {"browser": login("update-image-placeholder-optional")}
    error_page = {"browser": [{"match": authorization, "tasks": [
        {"task": "Expect error page", "match": f"{base}*", "commands": [
            ["wait", "xpath", "//*", 10, "Invalid parameter: redirect_uri", "update-image-placeholder"]]}]}]}
    client = [{"client_id": f"conformance-{number}", "client_secret": secret(number)} for number in (1, 2)]
    return {
        "description": f"keycloak-{name}", "alias": name,
        "server": {"discoveryUrl": f"{base}.well-known/openid-configuration", "login_hint": "alice"},
        "client": client[0], "client2": client[1], "client_secret_post": client[0],
        "browser": login(),
        "override": {"oidcc-prompt-login": second_login, "oidcc-max-age-1": second_login,
                     "oidcc-ensure-registered-redirect-uri": error_page},
    }


def without_email(flows: list) -> list:
    kept = [copy.deepcopy(flow) for flow in flows if flow["alias"] != EMAIL_FLOW]
    for flow in kept:
        flow["authenticationExecutions"] = [
            execution for execution in flow["authenticationExecutions"] if execution.get("flowAlias") != EMAIL_FLOW]
    return kept


for name in ("official", "oidc4ac"):
    content = realm(name)
    if name == "oidc4ac":
        content |= {
            "attributes": lab["attributes"], "browserFlow": lab["browserFlow"],
            "authenticationFlows": without_email(lab["authenticationFlows"]),
            "authenticatorConfig": lab["authenticatorConfig"],
        }
    directory = work / name
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "realm.json").write_text(json.dumps(content, indent=1), encoding="utf-8")
    (directory / "suite.json").write_text(json.dumps(suite_config(name), indent=1), encoding="utf-8")
