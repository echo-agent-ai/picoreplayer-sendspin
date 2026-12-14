#!/bin/sh

# Version: 0.1.0

set -f

. ./pcp-functions

CONFIG_TOOL="${SENDSPIN_CONFIG_TOOL:-/usr/local/bin/pcp-sendspin-config}"
SERVICE="${SENDSPIN_SERVICE:-/usr/local/etc/init.d/sendspin}"
PLAYER="${SENDSPIN_PLAYER:-/usr/local/bin/sendspin-cli}"
URL_DECODER="${SENDSPIN_HTTPD:-$HTTPD}"
REQUEST_METHOD="${REQUEST_METHOD:-GET}"
FORM_DATA=""
REQUEST_ERROR=""
TAB=$(printf '\t')
CR=$(printf '\r')

case "$REQUEST_METHOD" in
    GET) ;;
    POST)
        case "${CONTENT_TYPE:-}" in application/x-www-form-urlencoded*) ;; *) REQUEST_ERROR="Unsupported request content type." ;; esac
        case "${CONTENT_LENGTH:-}" in *[!0-9]*|'') REQUEST_ERROR="Invalid request length." ;; esac
        if [ -z "$REQUEST_ERROR" ] && { [ "${#CONTENT_LENGTH}" -gt 4 ] || [ "$CONTENT_LENGTH" -gt 8192 ]; }; then
            REQUEST_ERROR="Request body is too large."
        fi
        if [ -z "$REQUEST_ERROR" ]; then
            FORM_DATA=$(dd bs=1 count="$CONTENT_LENGTH" 2>/dev/null)
        fi
        ;;
    *) REQUEST_ERROR="Unsupported request method." ;;
esac

run_privileged() {
    if [ -n "${SENDSPIN_STATE_DIR:-}" ]; then
        "$@"
    else
        sudo "$@"
    fi
}

query_value() {
    wanted=$1
    old_ifs=$IFS
    IFS='&'
    set -- ${FORM_DATA:-}
    IFS=$old_ifs
    for pair in "$@"; do
        key=${pair%%=*}
        [ "$key" = "$wanted" ] || continue
        if [ "$pair" = "$key" ]; then
            encoded=""
        else
            encoded=${pair#*=}
        fi
        "$URL_DECODER" -d "$encoded"
        return 0
    done
    return 1
}

html_escape() {
    printf '%s' "$1" | sed \
        -e 's/&/\&amp;/g' \
        -e 's/</\&lt;/g' \
        -e 's/>/\&gt;/g' \
        -e 's/"/\&quot;/g' \
        -e "s/'/\&#39;/g"
}

render_save_hidden_fields() {
    omitted=$1
    if [ "$omitted" != ENABLED ]; then
        printf '        <input type="hidden" name="ENABLED" value="%s">\n' "$ESC_ENABLED"
    fi
    if [ "$omitted" != NAME ]; then
        printf '        <input type="hidden" name="NAME" value="%s">\n' "$ESC_NAME"
    fi
    if [ "$omitted" != SERVER ]; then
        printf '        <input type="hidden" name="SERVER" value="%s">\n' "$ESC_SERVER"
    fi
    if [ "$omitted" != AUDIO_DEVICE ]; then
        printf '        <input type="hidden" name="AUDIO_DEVICE" value="%s">\n' "$ESC_AUDIO_DEVICE"
    fi
    if [ "$omitted" != CODEC ]; then
        printf '        <input type="hidden" name="CODEC" value="%s">\n' "$ESC_CODEC"
    fi
    if [ "$omitted" != BUFFER_MS ]; then
        printf '        <input type="hidden" name="BUFFER_MS" value="%s">\n' "$ESC_BUFFER_MS"
    fi
    if [ "$omitted" != OUTPUT_DELAY_MS ]; then
        printf '        <input type="hidden" name="OUTPUT_DELAY_MS" value="%s">\n' "$ESC_OUTPUT_DELAY_MS"
    fi
    if [ "$omitted" != MAX_SAMPLE_RATE ]; then
        printf '        <input type="hidden" name="MAX_SAMPLE_RATE" value="%s">\n' "$ESC_MAX_SAMPLE_RATE"
    fi
    if [ "$omitted" != MAX_BIT_DEPTH ]; then
        printf '        <input type="hidden" name="MAX_BIT_DEPTH" value="%s">\n' "$ESC_MAX_BIT_DEPTH"
    fi
}

config_get() {
    run_privileged "$CONFIG_TOOL" get "$1" 2>/dev/null || true
}

DEVICE_CATALOG_FILE=""
DEVICE_CATALOG_OK="no"
DEVICE_CATALOG_WARNING=""

cleanup_device_catalog() {
    [ -n "$DEVICE_CATALOG_FILE" ] && rm -f "$DEVICE_CATALOG_FILE"
}

load_device_catalog() {
    umask 077
    DEVICE_CATALOG_FILE=$(mktemp "${TMPDIR:-/tmp}/pcp-sendspin-devices.XXXXXX" 2>/dev/null || true)
    if [ -z "$DEVICE_CATALOG_FILE" ]; then
        DEVICE_CATALOG_WARNING="Could not enumerate playback devices."
        return
    fi
    trap cleanup_device_catalog 0

    if run_privileged "$SERVICE" devices > "$DEVICE_CATALOG_FILE" 2>/dev/null; then
        CATALOG_HEADER=""
        IFS= read -r CATALOG_HEADER < "$DEVICE_CATALOG_FILE" || true
        if [ "$CATALOG_HEADER" = "sendspin-audio-devices-v1" ]; then
            DEVICE_CATALOG_OK="yes"
        else
            DEVICE_CATALOG_WARNING="Could not enumerate playback devices: unsupported response format."
        fi
    else
        DEVICE_CATALOG_WARNING="Could not enumerate playback devices."
    fi
}

scan_saved_device() {
    CURRENT_DEVICE_FOUND="no"
    [ "$DEVICE_CATALOG_OK" = yes ] || return 0
    [ -n "$SS_AUDIO_DEVICE" ] || return 0
    {
        IFS= read -r CATALOG_HEADER || true
        while IFS="$TAB" read -r IS_DEFAULT ENCODED_IDENTIFIER ENCODED_LABEL EXTRA; do
            [ -n "$ENCODED_IDENTIFIER" ] || continue
            [ -n "$ENCODED_LABEL" ] || continue
            [ -z "$EXTRA" ] || continue
            case "$IS_DEFAULT" in 0|1) ;; *) continue ;; esac

            IDENTIFIER=$("$URL_DECODER" -d "$ENCODED_IDENTIFIER") || continue
            [ -n "$IDENTIFIER" ] || continue
            if [ "$IDENTIFIER" = "$SS_AUDIO_DEVICE" ]; then
                CURRENT_DEVICE_FOUND="yes"
                return 0
            fi
        done
    } < "$DEVICE_CATALOG_FILE"
}

render_device_options() {
    if [ -z "$SS_AUDIO_DEVICE" ]; then
        echo '          <option value="" selected>System default (no explicit device)</option>'
    else
        echo '          <option value="">System default (no explicit device)</option>'
    fi

    CURRENT_DEVICE_FOUND="no"
    if [ "$DEVICE_CATALOG_OK" = yes ]; then
        {
            IFS= read -r CATALOG_HEADER || true
            while IFS="$TAB" read -r IS_DEFAULT ENCODED_IDENTIFIER ENCODED_LABEL EXTRA; do
                [ -n "$ENCODED_IDENTIFIER" ] || continue
                [ -n "$ENCODED_LABEL" ] || continue
                [ -z "$EXTRA" ] || continue
                case "$IS_DEFAULT" in 0|1) ;; *) continue ;; esac

                IDENTIFIER=$("$URL_DECODER" -d "$ENCODED_IDENTIFIER") || continue
                LABEL=$("$URL_DECODER" -d "$ENCODED_LABEL") || continue
                [ -n "$IDENTIFIER" ] || continue
                case "$IDENTIFIER$LABEL" in *"$CR"*) continue ;; esac
                case "$IDENTIFIER$LABEL" in
                    *'
'*) continue ;;
                esac

                IDENTIFIER_HTML=$(html_escape "$IDENTIFIER")
                LABEL_HTML=$(html_escape "$LABEL")
                SELECTED=""
                if [ "$IDENTIFIER" = "$SS_AUDIO_DEVICE" ]; then
                    SELECTED=" selected"
                    CURRENT_DEVICE_FOUND="yes"
                fi
                DEFAULT_NOTE=""
                [ "$IS_DEFAULT" = 1 ] && DEFAULT_NOTE=" [system default]"
                printf '          <option value="%s"%s>%s (%s)%s</option>\n' \
                    "$IDENTIFIER_HTML" "$SELECTED" "$LABEL_HTML" "$IDENTIFIER_HTML" "$DEFAULT_NOTE"
            done
        } < "$DEVICE_CATALOG_FILE"
    fi

    if [ -n "$SS_AUDIO_DEVICE" ] && [ "$CURRENT_DEVICE_FOUND" != yes ]; then
        AUDIO_DEVICE_HTML=$(html_escape "$SS_AUDIO_DEVICE")
        printf '          <option value="%s" selected>Saved device currently unavailable (%s)</option>\n' \
            "$AUDIO_DEVICE_HTML" "$AUDIO_DEVICE_HTML"
    fi
}

MESSAGE=""
MESSAGE_CLASS="info"
PAIRING_TOKEN=""
PAIRING_CODE=""
CSRF_TOKEN=$(run_privileged "$CONFIG_TOOL" web-token 2>/dev/null || true)
ACTION=$(query_value ACTION 2>/dev/null || true)
REQUEST_ACTION=$ACTION

if [ -n "$REQUEST_ERROR" ]; then
    MESSAGE="$REQUEST_ERROR"
    MESSAGE_CLASS="error"
    ACTION=""
elif [ -n "$ACTION" ]; then
    REQUEST_TOKEN=$(query_value CSRF_TOKEN 2>/dev/null || true)
    if [ "$REQUEST_METHOD" != POST ] || [ -z "$CSRF_TOKEN" ] || [ "$REQUEST_TOKEN" != "$CSRF_TOKEN" ]; then
        MESSAGE="Invalid request token; reload the page and try again."
        MESSAGE_CLASS="error"
        ACTION=""
    fi
fi

if [ "$REQUEST_ACTION" = "Pairing status" ]; then
    printf 'Cache-Control: no-store\r\n'
    PAIRING_SNAPSHOT='{"state":"unavailable","code":"","trust":"unknown"}'
    if [ "$ACTION" != "Pairing status" ]; then
        printf 'Status: 403 Forbidden\r\n'
    elif SNAPSHOT_RESULT=$(run_privileged "$SERVICE" pairing-status 2>/dev/null) && \
         printf '%s\n' "$SNAPSHOT_RESULT" | grep -Eq '^\{"state":"(active|idle|paired|stopped|unavailable)","code":"([0-9]{6})?","trust":"(paired|unpaired|unknown)"\}$'; then
        PAIRING_SNAPSHOT=$SNAPSHOT_RESULT
    else
        printf 'Status: 503 Service Unavailable\r\n'
    fi
    printf 'Content-Type: application/json\r\n\r\n%s\n' "$PAIRING_SNAPSHOT"
    exit 0
fi

case "$ACTION" in
    Save)
        SS_ENABLED=$(query_value ENABLED 2>/dev/null || echo no)
        SS_NAME=$(query_value NAME 2>/dev/null || true)
        SS_SERVER=$(query_value SERVER 2>/dev/null || true)
        SS_AUDIO_DEVICE=$(query_value AUDIO_DEVICE 2>/dev/null || true)
        SS_CODEC=$(query_value CODEC 2>/dev/null || true)
        SS_BUFFER_MS=$(query_value BUFFER_MS 2>/dev/null || true)
        SS_OUTPUT_DELAY_MS=$(query_value OUTPUT_DELAY_MS 2>/dev/null || true)
        SS_MAX_SAMPLE_RATE=$(query_value MAX_SAMPLE_RATE 2>/dev/null || true)
        SS_MAX_BIT_DEPTH=$(query_value MAX_BIT_DEPTH 2>/dev/null || true)
        if MESSAGE=$(run_privileged "$CONFIG_TOOL" set \
            "$SS_ENABLED" "$SS_NAME" "$SS_SERVER" "$SS_AUDIO_DEVICE" \
            "$SS_CODEC" "$SS_BUFFER_MS" "$SS_OUTPUT_DELAY_MS" \
            "$SS_MAX_SAMPLE_RATE" "$SS_MAX_BIT_DEPTH" 2>&1); then
            if [ "$SS_ENABLED" = yes ]; then
                SERVICE_ACTION=restart
            else
                SERVICE_ACTION=stop
            fi
            if SERVICE_RESULT=$(run_privileged "$SERVICE" "$SERVICE_ACTION" 2>&1); then
                MESSAGE_CLASS="ok"
            else
                MESSAGE_CLASS="error"
            fi
            [ -n "$SERVICE_RESULT" ] && MESSAGE="$MESSAGE $SERVICE_RESULT"
        else
            MESSAGE_CLASS="error"
        fi
        ;;
    Start|Stop|Restart)
        service_action=$(printf '%s' "$ACTION" | tr '[:upper:]' '[:lower:]')
        if MESSAGE=$(run_privileged "$SERVICE" "$service_action" 2>&1); then
            MESSAGE_CLASS="ok"
        else
            MESSAGE_CLASS="error"
        fi
        ;;
    "Show pairing code")
        if PAIRING_CODE_RESULT=$(run_privileged "$SERVICE" pairing-code 2>/dev/null); then
            if [ -n "$PAIRING_CODE_RESULT" ]; then
                PAIRING_CODE=$PAIRING_CODE_RESULT
                MESSAGE="Enter the six-digit code shown under Sendspin Pairing in Music Assistant."
                MESSAGE_CLASS="ok"
            else
                MESSAGE="No pairing request is active. Start pairing in Music Assistant, then click Show pairing code."
            fi
        else
            case "$?" in
                3) MESSAGE="Player is stopped. Start Sendspin, then start pairing in Music Assistant." ;;
                *) MESSAGE="Could not read the pairing code; check service status and try again." ;;
            esac
            MESSAGE_CLASS="error"
        fi
        PAIRING_CODE_RESULT=""
        ;;
    "Pairing token"|"Reset pairings"|"Require pairing"|"Allow unpaired")
        case "$ACTION" in
            "Pairing token") security_action=pairing-token ;;
            "Reset pairings") security_action=reset-pairings ;;
            "Require pairing") security_action=require-pairing ;;
            "Allow unpaired") security_action=allow-unpaired ;;
        esac
        if SECURITY_RESULT=$(run_privileged "$SERVICE" "$security_action" 2>/dev/null); then
            if [ "$security_action" = pairing-token ]; then
                PAIRING_TOKEN=$SECURITY_RESULT
                MESSAGE="Pairing token created. Treat it as a secret and enter it in your server's pairing controls."
            else
                MESSAGE="Security settings updated."
            fi
            MESSAGE_CLASS="ok"
        else
            MESSAGE="Security operation failed; check service status before retrying."
            MESSAGE_CLASS="error"
        fi
        SECURITY_RESULT=""
        ;;
    "") ;;
    *)
        MESSAGE="Unknown action."
        MESSAGE_CLASS="error"
        ;;
esac

SS_ENABLED=$(config_get enabled)
SS_NAME=$(config_get name)
SS_SERVER=$(config_get server)
SS_AUDIO_DEVICE=$(config_get audio_device)
SS_CODEC=$(config_get preferred_codec)
SS_BUFFER_MS=$(config_get buffer_ms)
SS_OUTPUT_DELAY_MS=$(config_get output_delay_ms)
SS_MAX_SAMPLE_RATE=$(config_get max_sample_rate)
SS_MAX_BIT_DEPTH=$(config_get max_bit_depth)

[ -n "$SS_ENABLED" ] || SS_ENABLED=no
[ -n "$SS_NAME" ] || SS_NAME="${HOST:-piCorePlayer}-sendspin-player"
[ -n "$SS_CODEC" ] || SS_CODEC=flac
[ -n "$SS_BUFFER_MS" ] || SS_BUFFER_MS=150
[ -n "$SS_OUTPUT_DELAY_MS" ] || SS_OUTPUT_DELAY_MS=0
[ -n "$SS_MAX_SAMPLE_RATE" ] || SS_MAX_SAMPLE_RATE=48000
[ -n "$SS_MAX_BIT_DEPTH" ] || SS_MAX_BIT_DEPTH=16

load_device_catalog
scan_saved_device
DEVICE_OPTIONS=$(render_device_options)

ESC_NAME=$(html_escape "$SS_NAME")
ESC_SERVER=$(html_escape "$SS_SERVER")
ESC_AUDIO_DEVICE=$(html_escape "$SS_AUDIO_DEVICE")
ESC_CODEC=$(html_escape "$SS_CODEC")
ESC_ENABLED=$(html_escape "$SS_ENABLED")
ESC_DEVICE_CATALOG_WARNING=$(html_escape "$DEVICE_CATALOG_WARNING")
ESC_MESSAGE=$(html_escape "$MESSAGE")
ESC_CSRF_TOKEN=$(html_escape "$CSRF_TOKEN")
ESC_BUFFER_MS=$(html_escape "$SS_BUFFER_MS")
ESC_OUTPUT_DELAY_MS=$(html_escape "$SS_OUTPUT_DELAY_MS")
ESC_MAX_SAMPLE_RATE=$(html_escape "$SS_MAX_SAMPLE_RATE")
ESC_MAX_BIT_DEPTH=$(html_escape "$SS_MAX_BIT_DEPTH")
[ "$SS_ENABLED" = yes ] && ENABLED_CHECKED=checked || ENABLED_CHECKED=""

printf 'Cache-Control: no-store\r\n'
pcp_html_head "Sendspin Settings" "SBP"
pcp_picoreplayers_toolbar
pcp_controls
pcp_banner
pcp_navigation

[ -n "$MESSAGE" ] && printf '<p class="%s">%s</p>\n' "$MESSAGE_CLASS" "$ESC_MESSAGE"

STATUS=$(run_privileged "$SERVICE" status 2>&1 || true)
ESC_STATUS=$(html_escape "$STATUS")
PLAYER_STATUS=$(run_privileged "$SERVICE" player-status 2>/dev/null || true)
[ -n "$PLAYER_STATUS" ] || PLAYER_STATUS="Local player status unavailable."
ESC_PLAYER_STATUS=$(html_escape "$PLAYER_STATUS")

PRECHECK_OUTPUT=$(run_privileged "$SERVICE" precheck 2>&1 || true)
PRECHECK_FIRST=$(printf '%s' "$PRECHECK_OUTPUT" | head -n 1)
if [ -n "$PRECHECK_FIRST" ]; then
    ESC_PRECHECK=$(html_escape "$PRECHECK_FIRST")
else
    ESC_PRECHECK="ready"
fi

SECURITY_STATUS=$(run_privileged "$SERVICE" security-status 2>/dev/null || true)
SECURITY_CLIENT_ID=$(printf '%s\n' "$SECURITY_STATUS" | sed -n 's/^client_id=//p' | head -n 1)
SECURITY_PAIRED=$(printf '%s\n' "$SECURITY_STATUS" | sed -n 's/^paired=\(yes\|no\)$/\1/p' | head -n 1)
SECURITY_UNPAIRED=$(printf '%s\n' "$SECURITY_STATUS" | sed -n 's/^allow_unpaired=\(yes\|no\)$/\1/p' | head -n 1)
[ -n "$SECURITY_CLIENT_ID" ] || SECURITY_CLIENT_ID="not initialized or unavailable"
[ -n "$SECURITY_PAIRED" ] || SECURITY_PAIRED="unknown"
[ -n "$SECURITY_UNPAIRED" ] || SECURITY_UNPAIRED="unknown"
ESC_SECURITY_CLIENT_ID=$(html_escape "$SECURITY_CLIENT_ID")
ESC_SECURITY_PAIRED=$(html_escape "$SECURITY_PAIRED")
ESC_SECURITY_UNPAIRED=$(html_escape "$SECURITY_UNPAIRED")
ESC_PAIRING_TOKEN=$(html_escape "$PAIRING_TOKEN")
ESC_PAIRING_CODE=$(html_escape "$PAIRING_CODE")

VERSION_FILE="${SENDSPIN_VERSION_FILE:-/usr/local/share/pcp-sendspin/version}"
PLAYER_VERSION=$(cat "$VERSION_FILE" 2>/dev/null || true)
[ -n "$PLAYER_VERSION" ] || PLAYER_VERSION="unknown"
ESC_PLAYER_VERSION=$(html_escape "$PLAYER_VERSION")

WATCHDOG_STATE_FILE="${SENDSPIN_WATCHDOG_STATE_FILE:-/var/run/sendspin-watchdog.state}"
W_EVENT=""
W_OUTCOME=""
W_ATTEMPTS=""
if [ -r "$WATCHDOG_STATE_FILE" ]; then
    W_EVENT=$(sed -n 's/^last_event=//p' "$WATCHDOG_STATE_FILE" | sed -n '1p')
    W_OUTCOME=$(sed -n 's/^last_outcome=//p' "$WATCHDOG_STATE_FILE" | sed -n '1p')
    W_ATTEMPTS=$(sed -n 's/^attempts=//p' "$WATCHDOG_STATE_FILE" | sed -n '1p')
fi
if [ -n "$W_OUTCOME" ]; then
    ESC_WATCHDOG_STATE=$(html_escape "last event $W_EVENT ($W_OUTCOME, $W_ATTEMPTS restart attempts)")
else
    ESC_WATCHDOG_STATE="no events since boot"
fi

REACHABILITY=""
if [ -z "$SS_SERVER" ]; then
    REACHABILITY="mDNS discovery (not checked)"
else
    NC="${SENDSPIN_NC_COMMAND:-nc}"
    host=""
    port=""
    case "$SS_SERVER" in
        "["*"]:"*)
            host=${SS_SERVER%]:*}
            host=${host#\[}
            port=${SS_SERVER##*:}
            ;;
        *:*)
            host=${SS_SERVER%:*}
            port=${SS_SERVER##*:}
            case "$host" in
                *:*) host="" ;;
            esac
            ;;
    esac
    if [ -n "$host" ] && [ -n "$port" ]; then
        case "$port" in *[!0-9]*) host="" ;; esac
        case "$host" in
            *[!A-Za-z0-9._-]*) host="" ;;
        esac
    fi
    if [ -z "$host" ] || [ -z "$port" ]; then
        REACHABILITY="not checked (unrecognized format)"
    elif command -v "$NC" >/dev/null 2>&1; then
        if "$NC" -z -w 2 "$host" "$port" >/dev/null 2>&1; then
            REACHABILITY="reachable"
        else
            REACHABILITY="unreachable"
        fi
    else
        REACHABILITY="not checked (nc unavailable)"
    fi
fi
ESC_REACHABILITY=$(html_escape "$REACHABILITY")

if [ "$SS_ENABLED" = yes ]; then
    ESC_ENABLED_STATE="yes"
else
    ESC_ENABLED_STATE="no"
fi

if [ -n "$SS_SERVER" ]; then
    ESC_SERVER_STATE="$ESC_SERVER"
else
    ESC_SERVER_STATE="mDNS discovery"
fi

SQUEEZELITE_PENDING=no
case "$PRECHECK_OUTPUT" in
    *"Squeezelite is enabled or still running"*) SQUEEZELITE_PENDING=yes ;;
esac
ENABLE_PENDING=no
[ "$SS_ENABLED" = yes ] || ENABLE_PENDING=yes
DEVICE_PENDING=no
if [ -n "$SS_AUDIO_DEVICE" ] && [ "$CURRENT_DEVICE_FOUND" != yes ]; then
    DEVICE_PENDING=yes
fi
RUNNING_PENDING=no
if [ "$SS_ENABLED" = yes ]; then
    case "$STATUS" in
        "Sendspin is running."*) ;;
        *) RUNNING_PENDING=yes ;;
    esac
fi

if [ "$SQUEEZELITE_PENDING" = yes ] || [ "$ENABLE_PENDING" = yes ] || [ "$DEVICE_PENDING" = yes ] || [ "$RUNNING_PENDING" = yes ]; then
    echo '<table class="bggrey">'
    echo '  <tr><td><div class="row"><fieldset>'
    echo '    <legend>Getting Started</legend>'
    echo '    <table class="bggrey percent100">'
    if [ "$SQUEEZELITE_PENDING" = yes ]; then
        echo '      <tr><td class="column240"><strong>Disable Squeezelite</strong></td><td>Squeezelite is enabled or still running and would claim the same ALSA device. Open the <a href="squeezelite.cgi">piCorePlayer Squeezelite settings</a>, stop it and disable it on boot, then return here.</td></tr>'
    fi
    if [ "$ENABLE_PENDING" = yes ]; then
        echo '      <tr><td><strong>Enable Sendspin</strong></td><td>'
        echo '        <form action="sendspin.cgi" method="post">'
        printf '          <input type="hidden" name="CSRF_TOKEN" value="%s">\n' "$ESC_CSRF_TOKEN"
        render_save_hidden_fields ENABLED
        printf '          <input id="sendspin-onboarding-enabled" type="checkbox" name="ENABLED" value="yes" checked><label for="sendspin-onboarding-enabled">&#8239;</label>\n'
        echo '          <input type="submit" name="ACTION" value="Save">'
        echo '        </form>'
        echo '      </td></tr>'
    fi
    if [ "$DEVICE_PENDING" = yes ]; then
        echo '      <tr><td><strong>Choose a playback device</strong></td><td>The saved playback device is currently not enumerated. Pick an available device or system default.</td></tr>'
        echo '      <tr><td></td><td>'
        echo '        <form action="sendspin.cgi" method="post">'
        printf '          <input type="hidden" name="CSRF_TOKEN" value="%s">\n' "$ESC_CSRF_TOKEN"
        render_save_hidden_fields AUDIO_DEVICE
        echo '          <select name="AUDIO_DEVICE">'
        printf '%s' "$DEVICE_OPTIONS"
        echo '          </select>'
        echo '          <input type="submit" name="ACTION" value="Save">'
        echo '        </form>'
        echo '      </td></tr>'
    fi
    if [ "$RUNNING_PENDING" = yes ]; then
        echo '      <tr><td><strong>Start Sendspin</strong></td><td>'
        echo '        <form action="sendspin.cgi" method="post">'
        printf '          <input type="hidden" name="CSRF_TOKEN" value="%s">\n' "$ESC_CSRF_TOKEN"
        echo '          <input type="submit" name="ACTION" value="Start">'
        echo '        </form>'
        echo '      </td></tr>'
    fi
    echo '    </table>'
    echo '  </fieldset></div></td></tr>'
    echo '</table>'
fi

echo '<table class="bggrey">'
echo '  <tr><td><div class="row"><fieldset>'
echo '    <legend>Sendspin Settings</legend>'
cat <<'ONLINE'
    <style>#online-updates button[hidden] { display: none !important; }</style>
    <section id="online-updates" aria-labelledby="online-title">
      <h3 id="online-title">Online updates</h3>
      <p>Running: <strong id="online-running">Loading…</strong><br>
      Next boot: <span id="online-pending">Loading…</span><br>
      Available: <span id="online-available">Not checked</span></p>
      <button type="button" id="online-check" disabled>Check for updates</button>
      <button type="button" id="online-download" hidden disabled>Download and verify</button>
      <button type="button" id="online-install" hidden disabled>Install update</button>
      <button type="button" id="online-cancel" hidden disabled>Cancel pending update</button>
      <button type="button" id="online-reboot" hidden disabled>Reboot now</button>
      <p id="online-message" role="status" aria-live="polite"></p>
    </section>
    <script src="/js/pcp-sendspin-online.js" defer></script>
ONLINE
echo '    <p><a href="/cgi-bin/sendspin-update.cgi">Updates and recovery</a></p>'
echo '    <form action="sendspin.cgi" method="post">'
printf '      <input type="hidden" name="CSRF_TOKEN" value="%s">\n' "$ESC_CSRF_TOKEN"
echo '      <table class="bggrey percent100">'
printf '        <tr><td class="column240 center"><input id="sendspin-enabled" type="checkbox" name="ENABLED" value="yes" %s><label for="sendspin-enabled">&#8239;</label></td><td>Enable Sendspin after boot. Disable Squeezelite first so both players do not claim the same ALSA device.</td></tr>\n' "$ENABLED_CHECKED"
printf '        <tr><td><input class="large20" type="text" name="NAME" value="%s"></td><td>Player name shown in Music Assistant.</td></tr>\n' "$ESC_NAME"
printf '        <tr><td><input class="large20" type="text" name="SERVER" value="%s"></td><td>Optional server address, for example <code>ma.local:8927</code>. Leave empty for mDNS discovery.</td></tr>\n' "$ESC_SERVER"
echo '        <tr><td><select name="AUDIO_DEVICE" class="large20">'
printf '%s' "$DEVICE_OPTIONS"
echo '        </select>'
[ -n "$DEVICE_CATALOG_WARNING" ] && printf '        <br><span class="warning">%s</span>\n' "$ESC_DEVICE_CATALOG_WARNING"
echo '        </td><td>Select an enumerated playback device. The saved value is its exact machine identifier; choose system default for no explicit device.</td></tr>'
echo '        <tr><td colspan="2"><strong>Equalizer setup or recovery:</strong> in pCP Tweaks, disable ALSA Equalizer and reboot; enable it to download its extension and reboot; select the correct underlying DAC and reboot again; then choose the enumerated equalizer here. Selecting the physical DAC bypasses EQ.</td></tr>'
echo '        <tr><td><select name="CODEC">'
for codec in pcm opus flac; do
    [ "$codec" = "$SS_CODEC" ] && selected=selected || selected=""
    printf '          <option value="%s" %s>%s</option>\n' "$codec" "$selected" "$codec"
done
echo '        </select></td><td>Preferred codec.</td></tr>'
printf '        <tr><td><input type="number" name="BUFFER_MS" min="10" max="2000" value="%s"></td><td>ALSA output buffer in milliseconds (10–2000).</td></tr>\n' "$ESC_BUFFER_MS"
printf '        <tr><td><input type="number" name="OUTPUT_DELAY_MS" min="0" max="5000" value="%s"></td><td>Configured hardware latency compensation in milliseconds (0–5000). A larger value delivers audio earlier to offset device latency. Save applies it on restart; the current effective delay appears below.</td></tr>\n' "$ESC_OUTPUT_DELAY_MS"
printf '        <tr><td><input type="number" name="MAX_SAMPLE_RATE" min="0" max="768000" value="%s"></td><td>Maximum advertised sample rate; 0 enables auto-probe.</td></tr>\n' "$ESC_MAX_SAMPLE_RATE"
printf '        <tr><td><input type="number" name="MAX_BIT_DEPTH" min="0" max="64" value="%s"></td><td>Maximum advertised bit depth; 0 enables auto-probe.</td></tr>\n' "$ESC_MAX_BIT_DEPTH"
echo '        <tr><td colspan="2"><input type="submit" name="ACTION" value="Save"></td></tr>'
echo '      </table>'
echo '    </form>'
echo '  </fieldset></div></td></tr>'
echo '</table>'

echo '<table class="bggrey">'
echo '  <tr><td><div class="row"><fieldset>'
echo '    <legend>Sendspin Status</legend>'
echo '    <table class="bggrey percent100">'
printf '      <tr><td class="column240"><strong>Service</strong></td><td>%s</td></tr>\n' "$ESC_STATUS"
printf '      <tr><td><strong>Enabled after boot</strong></td><td>%s</td></tr>\n' "$ESC_ENABLED_STATE"
printf '      <tr><td><strong>Startup readiness</strong></td><td>%s</td></tr>\n' "$ESC_PRECHECK"
printf '      <tr><td><strong>Player version</strong></td><td>%s</td></tr>\n' "$ESC_PLAYER_VERSION"
printf '      <tr><td><strong>Watchdog</strong></td><td>%s</td></tr>\n' "$ESC_WATCHDOG_STATE"
printf '      <tr><td><strong>Server reachability</strong></td><td>%s</td></tr>\n' "$ESC_REACHABILITY"
printf '      <tr><td><strong>Player connection and audio state</strong></td><td><pre>%s</pre></td></tr>\n' "$ESC_PLAYER_STATUS"
printf '      <tr><td><strong>Player name</strong></td><td>%s</td></tr>\n' "$ESC_NAME"
printf '      <tr><td><strong>Server</strong></td><td>%s</td></tr>\n' "$ESC_SERVER_STATE"
echo '    </table>'
echo '  </fieldset></div></td></tr>'
echo '</table>'

echo '<table class="bggrey">'
echo '  <tr><td><div class="row"><fieldset>'
echo '    <legend>Sendspin Service</legend>'
echo '    <form action="sendspin.cgi" method="post">'
printf '      <input type="hidden" name="CSRF_TOKEN" value="%s">\n' "$ESC_CSRF_TOKEN"
echo '      <input type="submit" name="ACTION" value="Start">'
echo '      <input type="submit" name="ACTION" value="Stop">'
echo '      <input type="submit" name="ACTION" value="Restart">'
echo '    </form>'
echo '    <p>Logs: <code>/var/log/sendspin-player.log</code>. Playback devices are enumerated above using the Sendspin service account.</p>'
echo '  </fieldset></div></td></tr>'
echo '</table>'

echo '<table class="bggrey">'
echo '  <tr><td><div class="row"><fieldset>'
echo '    <legend>Sendspin Pairing</legend>'
printf '    <p>Encrypted device identity: %s; paired: %s; allow unpaired: %s.</p>\n' "$ESC_SECURITY_CLIENT_ID" "$ESC_SECURITY_PAIRED" "$ESC_SECURITY_UNPAIRED"
[ -z "$PAIRING_CODE" ] || printf '    <p id="pairing-manual-code">Pairing code: <code>%s</code></p>\n' "$ESC_PAIRING_CODE"
[ -z "$PAIRING_TOKEN" ] || printf '    <p>Pairing token: <code>%s</code></p>\n' "$ESC_PAIRING_TOKEN"
echo '    <form id="pairing-actions" action="sendspin.cgi" method="post">'
printf '      <input type="hidden" name="CSRF_TOKEN" value="%s">\n' "$ESC_CSRF_TOKEN"
echo '      <input type="submit" name="ACTION" value="Show pairing code">'
echo '      <input type="submit" name="ACTION" value="Pairing token">'
echo '      <input type="submit" name="ACTION" value="Reset pairings">'
echo '      <input type="submit" name="ACTION" value="Require pairing">'
echo '      <input type="submit" name="ACTION" value="Allow unpaired">'
echo '    </form>'
echo '    <div id="pairing-guide" hidden aria-label="Pairing guide">'
echo '      <p id="pairing-message" role="status" aria-live="polite"></p>'
echo '      <p id="pairing-code-row" hidden>Pairing code: <code id="pairing-code"></code></p>'
echo '      <button type="button" id="pairing-retry" hidden>Try again</button>'
echo '      <button type="button" id="pairing-close">Close</button>'
echo '    </div>'
echo '    <script src="/js/pcp-sendspin-pairing.js" defer></script>'
echo '    <p>For the six-digit prompt in Music Assistant, click Show pairing code here, then start pairing there. This guide refreshes automatically for up to two minutes. Enter the displayed code in Music Assistant and wait for confirmation. Pairing token is a separate credential.</p>'
echo '    <noscript><p>Without JavaScript, start pairing in Music Assistant and click Show pairing code again to refresh manually.</p></noscript>'
echo '    <p>Policy changes and reset briefly stop a running player and restore it afterward. Token retrieval works while stopped and never enables playback. Reset clears paired-server trust while retaining the device identity and pairing token. Allow unpaired permits encrypted access without pairing. Use a trusted local network: this settings page itself is not encrypted.</p>'
echo '  </fieldset></div></td></tr>'
echo '</table>'

pcp_footer
pcp_copyright
echo '</body></html>'
