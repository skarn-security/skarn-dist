#!/bin/sh
set -eu

python_path='__PYTHON_PATH__'
export_py='__EXPORT_PY__'
keychain_service='__KEYCHAIN_SERVICE__'
keychain_account='__KEYCHAIN_ACCOUNT__'

jitter="${SKARN_COMPLIANCE_EXPORT_JITTER_SECONDS:-0}"
case "$jitter" in
  ''|*[!0-9]*)
    printf 'run-export: SKARN_COMPLIANCE_EXPORT_JITTER_SECONDS must be a whole number of seconds\n' >&2
    exit 2
    ;;
esac
if [ "$jitter" -gt 0 ]; then
  sleep "$(( $(od -An -N2 -tu2 /dev/urandom | tr -d ' ') % jitter ))"
fi

credential_file="${CREDENTIALS_DIRECTORY:-}/anthropic-compliance-access-key"
if [ -n "${CREDENTIALS_DIRECTORY:-}" ] && [ -f "$credential_file" ] && [ -r "$credential_file" ]; then
  ANTHROPIC_COMPLIANCE_ACCESS_KEY="$(cat "$credential_file")" || {
    printf 'run-export: could not read anthropic-compliance-access-key under CREDENTIALS_DIRECTORY\n' >&2
    exit 2
  }
elif command -v security >/dev/null 2>&1; then
  ANTHROPIC_COMPLIANCE_ACCESS_KEY="$(security find-generic-password -s "$keychain_service" -a "$keychain_account" -w 2>/dev/null)" || {
    printf 'run-export: no readable anthropic-compliance-access-key under CREDENTIALS_DIRECTORY and no Keychain item for service %s and account %s\n' "$keychain_service" "$keychain_account" >&2
    exit 2
  }
else
  printf 'run-export: no readable anthropic-compliance-access-key under CREDENTIALS_DIRECTORY and no security command for the Keychain lookup of service %s\n' "$keychain_service" >&2
  exit 2
fi
if [ -z "$ANTHROPIC_COMPLIANCE_ACCESS_KEY" ]; then
  printf 'run-export: the credential source for anthropic-compliance-access-key returned an empty value\n' >&2
  exit 2
fi
export ANTHROPIC_COMPLIANCE_ACCESS_KEY
exec "$python_path" "$export_py" "$@"
