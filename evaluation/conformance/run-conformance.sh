#!/usr/bin/env bash
# Runs the OpenID Foundation conformance suite's Basic OP plan against the
# official Keycloak 26.7.0 and the implementation with OIDC4AC enabled.
# Usage: evaluation/conformance/run-conformance.sh [output-dir]
set -euo pipefail
export CONFORMANCE=$(cd "$(dirname "$0")" && pwd)
LAB=$(cd "$CONFORMANCE/../.." && pwd)
OUT=$(mkdir -p "${1:-$LAB/.runtime/evaluation/conformance}" && cd "${1:-$LAB/.runtime/evaluation/conformance}" && pwd)
export WORK=$OUT/work SUITE_TAG=release-v5.3.5
export RUN_AS=$(id -u):$(id -g)
PLAN='oidcc-basic-certification-test-plan[server_metadata=discovery][client_registration=static_client]'

# The implementation's distribution, prepared by ./dev.sh.
[[ -f "$LAB/.build/keycloak.tar.gz" ]] || { echo "Run ./dev.sh test-http first to build the implementation."; exit 1; }
# Official Keycloak 26.7.0 distribution, verified against its published SHA-1.
OFFICIAL=$LAB/.build/keycloak-26.7.0.tar.gz
[[ -f "$OFFICIAL" ]] || curl -fsSL -o "$OFFICIAL" https://github.com/keycloak/keycloak/releases/download/26.7.0/keycloak-26.7.0.tar.gz
echo "d0525120aa3073486bc54a66760cab0cbeedf0dd  $OFFICIAL" | sha1sum -c --quiet

mkdir -p "$WORK"/{certs,official,oidc4ac,results/official,results/oidc4ac}
rm -f "$WORK"/results/*/*.zip
cp "$OFFICIAL" "$WORK/official/keycloak.tar.gz"
cp "$LAB/.build/keycloak.tar.gz" "$WORK/oidc4ac/keycloak.tar.gz"
python3 "$CONFORMANCE/make-config.py" "$LAB/config/realm-import.json" "$WORK"
openssl req -x509 -newkey rsa:2048 -nodes -days 30 -keyout "$WORK/certs/key.pem" -out "$WORK/certs/cert.pem" \
  -subj "/CN=keycloak" -addext "subjectAltName=DNS:keycloak-official,DNS:keycloak-oidc4ac" 2>/dev/null
chmod 644 "$WORK"/certs/*.pem
[[ -d "$WORK/suite" ]] || git clone -q --depth 1 --branch "$SUITE_TAG" https://gitlab.com/openid/conformance-suite.git "$WORK/suite"

dc() { docker compose -f "$CONFORMANCE/compose.yml" "$@"; }
trap 'dc --profile run down -v >/dev/null 2>&1' EXIT
dc --profile run build -q
dc up -d
dc run --rm -T runner python - <<'PY'
import time, httpx
client = httpx.Client(verify=False)
for url in ["https://suite:8443/api/runner/available"] + [
        f"https://keycloak-{name}:8443/realms/conformance/.well-known/openid-configuration" for name in ("official", "oidc4ac")]:
    for _ in range(180):
        try:
            if client.get(url).status_code == 200:
                break
        except httpx.HTTPError:
            pass
        time.sleep(1)
    else:
        raise SystemExit(f"not ready: {url}")
PY
# Warnings make the suite's script exit with an error, so compare.py decides.
for name in official oidc4ac; do
  dc run --rm -T runner python run-test-plan.py --no-parallel --verbose --export-dir "/work/results/$name" \
    "$PLAN" "/work/$name/suite.json" > "$OUT/$name.log" 2>&1 &
done
wait
for name in official oidc4ac; do cp "$WORK/results/$name"/*.zip "$OUT/$name.zip"; done
python3 "$CONFORMANCE/compare.py" "$OUT/official.zip" "$OUT/oidc4ac.zip" | tee "$OUT/summary.txt"
