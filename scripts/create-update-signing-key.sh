#!/bin/sh
set -eu

[ "$#" -eq 1 ] || { echo "usage: $0 ABSOLUTE_NEW_KEY_DIRECTORY" >&2; exit 1; }
case "$1" in
    /*) ;;
    *) echo "Key directory must be absolute" >&2; exit 1 ;;
esac
umask 077
# mkdir is the exclusive reservation; an existing directory is never reused.
mkdir -m 700 -- "$1"
openssl genpkey -algorithm ED25519 -out "$1/ed25519.pem"
chmod 600 "$1/ed25519.pem"
openssl pkey -in "$1/ed25519.pem" -pubout -out "$1/ed25519-public.pem"
echo "Created signing key and public key in $1"
