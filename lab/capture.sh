#!/bin/sh
set -eu

printf '%s\n' "$$" > /tmp/netrunner-capture.pid
cleanup() {
    if [ -n "${capture_pid:-}" ]; then
        su-exec nobody kill -TERM "$capture_pid" 2>/dev/null || true
        wait "$capture_pid" 2>/dev/null || true
    fi
    rm -f /tmp/netrunner-capture.pid
}
trap cleanup EXIT
trap 'exit 143' INT TERM

timeout=${3:-5}
attempts=${4:-1}
resolve=${5:-}
printf '%s\n' 'netrunner-capture-v2'

tcpdump --immediate-mode -i eth0 -nn -U -Z nobody -w "$1" 'tcp port 80 or tcp port 443 or port 53' > /tmp/netrunner-tcpdump.log 2>&1 &
capture_pid=$!
sleep 1
su-exec nobody kill -0 "$capture_pid" || { cat /tmp/netrunner-tcpdump.log >&2; exit 1; }
attempt=0
while [ "$attempt" -lt "$attempts" ]; do
    if [ -n "$resolve" ]; then
        su-exec nobody curl --noproxy '*' --max-time "$timeout" --resolve "$resolve" \
            -sS -o /dev/null "$2" || true
    else
        su-exec nobody curl --noproxy '*' --max-time "$timeout" -sS -o /dev/null "$2" || true
    fi
    attempt=$((attempt + 1))
done
sleep 1
su-exec nobody kill -TERM "$capture_pid"
wait "$capture_pid"
capture_pid=
su-exec nobody tcpdump --number -nn -r "$1"
