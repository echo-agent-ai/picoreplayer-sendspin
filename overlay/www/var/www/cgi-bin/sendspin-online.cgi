#!/bin/sh
set -eu
umask 077
set -- "${REQUEST_METHOD:-GET}" "${CONTENT_TYPE:-}" "${CONTENT_LENGTH:-}" \
    "${HTTP_ORIGIN:-}" "${HTTP_HOST:-}" "${HTTP_SEC_FETCH_SITE:-}"
if [ -n "${SENDSPIN_UPDATE_STATE_ROOT:-}" ]; then
    exec "${SENDSPIN_UPDATE_PYTHON:-/usr/bin/micropython}" \
        "${SENDSPIN_ONLINE_HELPER:-/usr/local/share/pcp-sendspin/online.py}" "$@"
fi
exec sudo /usr/bin/micropython /usr/local/share/pcp-sendspin/online.py "$@"
