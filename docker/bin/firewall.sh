#!/bin/bash
# ---------------------------------------------------------------------------------------
# azura container firewall - a default-deny input policy in the container's own netns.
#
# Usage: firewall.sh [auto|on|required|off]      (default: auto)
#
# Exit codes:
#   0  ruleset installed, or deliberately disabled ("off")
#   3  could not install it - the caller decides whether that is fatal
#      (docker/bin/entrypoint.sh treats AZURA_FIREWALL=required as fatal)
#
# What this is for, honestly:
#
# The container's exposure is already narrow by construction. uwsgi binds 127.0.0.1:8000,
# the auth gate binds 127.0.0.1:8124, nginx is the only thing on 0.0.0.0, and
# docker-compose.yml publishes nothing else. Anyone who reaches this container's network
# namespace can already talk to nginx; the point of the ruleset is the case that matters -
# something inside the container is compromised and tries to be reached from, or to reach,
# the outside on a port nobody published.
#
# Two properties are load-bearing:
#   * `policy drop` on INPUT: only the published ports answer, everything else is silent.
#   * the loopback-destination rule: a packet that arrives on eth0 while addressed to
#     127.0.0.0/8 is either a spoofing attempt or a mis-DNATed request for one of the two
#     internal services, and neither should be answered.
#
# OUTPUT is deliberately not filtered. This application makes outbound connections the
# operator configures at runtime (PostgreSQL, SMTP relay, TLS/notary endpoints, DNS), and
# an egress allow-list maintained by hand inside an image goes stale in exactly the way
# that produces a 3 a.m. incident. If you want egress control, do it on the host with a
# dedicated Docker network plus nftables there, where the list of destinations actually
# lives.
# ---------------------------------------------------------------------------------------
set -u

MODE=${1:-auto}
TABLE=azura
# Ports nginx actually listens on, from the same variables the proxy config uses.
PORTS=${AZURA_LISTEN_PORTS:-"80 443"}

log() { printf '[firewall] %s\n' "$*"; }
warn() { printf '[firewall] WARNING: %s\n' "$*" >&2; }

skip() {
    warn "$1"
    case $MODE in
        auto|on) exit 3 ;;
        required) exit 3 ;;   # the entrypoint turns this into a refusal to start
        *) exit 0 ;;
    esac
}

case $MODE in
    off)
        # "off" is a statement about WHOSE firewall this is, and the docs (README's
        # firewall table, conf/azura.env.example) promise it is refused without an
        # explicit opt-in - a typo in AZURA_FIREWALL must not be a way to run without
        # the ruleset. AZURA_ALLOW_NO_FIREWALL=yes is that opt-in: it says the host's
        # rules or the network's own policy own this job.
        if [[ ${AZURA_ALLOW_NO_FIREWALL:-} != yes ]]; then
            warn "AZURA_FIREWALL=off but AZURA_ALLOW_NO_FIREWALL is not 'yes'. Refusing: set AZURA_ALLOW_NO_FIREWALL=yes when the host firewall owns filtering, or pick auto/on/required."
            exit 2
        fi
        log "AZURA_FIREWALL=off (AZURA_ALLOW_NO_FIREWALL=yes): no ruleset applied. Loopback-only binds and the published-port list still apply."
        exit 0
        ;;
    auto|on|required) ;;
    *) warn "unknown mode '$MODE' (expected auto, on, required, off)"; exit 2 ;;
esac

command -v nft >/dev/null 2>&1 || skip "nft is not installed in this image; cannot apply the firewall."

# Talking to the kernel is the actual capability test; `nft list ruleset` fails with EPERM
# without CAP_NET_ADMIN.
if ! nft --version >/dev/null 2>&1; then
    skip "nft could not run."
fi
if ! nft list ruleset >/dev/null 2>&1; then
    skip "no permission to read netfilter (missing CAP_NET_ADMIN?). Add it to cap_add in docker-compose.yml, or set AZURA_FIREWALL=off."
fi

# Idempotent: flush the table if a previous run left one behind, then load.
nft delete table inet $TABLE >/dev/null 2>&1 || true

rules=$(
    printf 'table inet %s {\n' "$TABLE"
    printf '  chain input {\n'
    printf '    type filter hook input priority filter; policy drop;\n\n'
    printf '    iif "lo" accept;\n'
    printf '    ct state established,related accept;\n'
    printf '    ct state invalid drop;\n\n'
    printf '    # Anything arriving on a real interface that is addressed to loopback is\n'
    printf '    # either spoofed or a mis-DNATed attempt at uwsgi/the auth gate.\n'
    printf '    iif != "lo" ip daddr 127.0.0.0/8 drop;\n'
    printf '    iif != "lo" ip6 daddr ::1 drop;\n\n'
    printf '    # The published ports, and only those.\n'
    printf '    tcp dport { %s } ct state new limit rate 200/second burst 100 packets accept;\n' \
        "$(printf '%s' "$PORTS" | tr ' ' ',')"
    printf '    tcp dport { %s } ct state new log prefix "azura-flood: " drop;\n' \
        "$(printf '%s' "$PORTS" | tr ' ' ',')"
    printf '\n    # Everything else: count it, log a trickle of it, drop it.\n'
    printf '    counter limit rate 5/minute log prefix "azura-dropped: " drop\n'
    printf '  }\n'
    printf '}\n'
)

if ! printf '%s\n' "$rules" | nft -f -; then
    skip "loading the nftables ruleset failed (see the kernel message above)."
fi

log "applied: default-deny input; accepting tcp/$(printf '%s' "$PORTS" | tr ' ' ',') on the published interface"
exit 0
