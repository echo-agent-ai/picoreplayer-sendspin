#!/bin/sh
set -eu
# Forward bounded request metadata; never source replaceable web/player helpers.
set -- web "${REQUEST_METHOD:-GET}" "${CONTENT_TYPE:-}" "${CONTENT_LENGTH:-}" \
    "${HTTP_ORIGIN:-}" "${HTTP_HOST:-}" "${HTTP_SEC_FETCH_SITE:-}"
if [ -n "${SENDSPIN_UPDATE_STATE_ROOT:-}" ]; then
    exec "${SENDSPIN_UPDATE_COMMAND:-/usr/local/bin/pcp-sendspin-update}" "$@"
fi
exec sudo /usr/local/bin/pcp-sendspin-update "$@"
