#!/bin/sh

# Version: 0.1.0

set -f

. ./pcp-functions

CONFIG_TOOL="${SENDSPIN_CONFIG_TOOL:-/usr/local/bin/pcp-sendspin-config}"
SERVICE="${SENDSPIN_SERVICE:-/usr/local/etc/init.d/sendspin}"
PLAYER="${SENDSPIN_PLAYER:-/usr/local/bin/sendspin-player}"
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
CSRF_TOKEN=$(run_privileged "$CONFIG_TOOL" web-token 2>/dev/null || true)
ACTION=$(query_value ACTION 2>/dev/null || true)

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

case "$ACTION" in
    Save)
        SS_ENABLED=$(query_value ENABLED 2>/dev/null || echo no)
        SS_NAME=$(query_value NAME 2>/dev/null || true)
        SS_SERVER=$(query_value SERVER 2>/dev/null || true)
        SS_AUDIO_DEVICE=$(query_value AUDIO_DEVICE 2>/dev/null || true)
        SS_CODEC=$(query_value CODEC 2>/dev/null || true)
        SS_BUFFER_MS=$(query_value BUFFER_MS 2>/dev/null || true)
        SS_STATIC_DELAY_MS=$(query_value STATIC_DELAY_MS 2>/dev/null || true)
        SS_MAX_SAMPLE_RATE=$(query_value MAX_SAMPLE_RATE 2>/dev/null || true)
        SS_MAX_BIT_DEPTH=$(query_value MAX_BIT_DEPTH 2>/dev/null || true)
        if MESSAGE=$(run_privileged "$CONFIG_TOOL" set \
            "$SS_ENABLED" "$SS_NAME" "$SS_SERVER" "$SS_AUDIO_DEVICE" \
            "$SS_CODEC" "$SS_BUFFER_MS" "$SS_STATIC_DELAY_MS" \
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
SS_STATIC_DELAY_MS=$(config_get static_delay_ms)
SS_MAX_SAMPLE_RATE=$(config_get max_sample_rate)
SS_MAX_BIT_DEPTH=$(config_get max_bit_depth)

[ -n "$SS_ENABLED" ] || SS_ENABLED=no
[ -n "$SS_NAME" ] || SS_NAME="${HOST:-piCorePlayer}-sendspin-player"
[ -n "$SS_CODEC" ] || SS_CODEC=flac
[ -n "$SS_BUFFER_MS" ] || SS_BUFFER_MS=150
[ -n "$SS_STATIC_DELAY_MS" ] || SS_STATIC_DELAY_MS=0
[ -n "$SS_MAX_SAMPLE_RATE" ] || SS_MAX_SAMPLE_RATE=48000
[ -n "$SS_MAX_BIT_DEPTH" ] || SS_MAX_BIT_DEPTH=16

load_device_catalog

ESC_NAME=$(html_escape "$SS_NAME")
ESC_SERVER=$(html_escape "$SS_SERVER")
ESC_AUDIO_DEVICE=$(html_escape "$SS_AUDIO_DEVICE")
ESC_DEVICE_CATALOG_WARNING=$(html_escape "$DEVICE_CATALOG_WARNING")
ESC_MESSAGE=$(html_escape "$MESSAGE")
ESC_CSRF_TOKEN=$(html_escape "$CSRF_TOKEN")
ESC_BUFFER_MS=$(html_escape "$SS_BUFFER_MS")
ESC_STATIC_DELAY_MS=$(html_escape "$SS_STATIC_DELAY_MS")
ESC_MAX_SAMPLE_RATE=$(html_escape "$SS_MAX_SAMPLE_RATE")
ESC_MAX_BIT_DEPTH=$(html_escape "$SS_MAX_BIT_DEPTH")
[ "$SS_ENABLED" = yes ] && ENABLED_CHECKED=checked || ENABLED_CHECKED=""

pcp_html_head "Sendspin Settings" "SBP"
pcp_picoreplayers_toolbar
pcp_controls
pcp_banner
pcp_navigation

[ -n "$MESSAGE" ] && printf '<p class="%s">%s</p>\n' "$MESSAGE_CLASS" "$ESC_MESSAGE"

STATUS=$(run_privileged "$SERVICE" status 2>&1 || true)
ESC_STATUS=$(html_escape "$STATUS")

echo '<table class="bggrey">'
echo '  <tr><td><div class="row"><fieldset>'
echo '    <legend>Sendspin Settings</legend>'
echo '    <form action="sendspin.cgi" method="post">'
printf '      <input type="hidden" name="CSRF_TOKEN" value="%s">\n' "$ESC_CSRF_TOKEN"
echo '      <table class="bggrey percent100">'
printf '        <tr><td class="column240 center"><input id="sendspin-enabled" type="checkbox" name="ENABLED" value="yes" %s><label for="sendspin-enabled">&#8239;</label></td><td>Enable Sendspin after boot. Disable Squeezelite first so both players do not claim the same ALSA device.</td></tr>\n' "$ENABLED_CHECKED"
printf '        <tr><td><input class="large20" type="text" name="NAME" value="%s"></td><td>Player name shown in Music Assistant.</td></tr>\n' "$ESC_NAME"
printf '        <tr><td><input class="large20" type="text" name="SERVER" value="%s"></td><td>Optional server address, for example <code>ma.local:8927</code>. Leave empty for mDNS discovery.</td></tr>\n' "$ESC_SERVER"
echo '        <tr><td><select name="AUDIO_DEVICE" class="large20">'
render_device_options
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
printf '        <tr><td><input type="number" name="BUFFER_MS" min="20" max="5000" value="%s"></td><td>Jitter buffer in milliseconds.</td></tr>\n' "$ESC_BUFFER_MS"
printf '        <tr><td><input type="number" name="STATIC_DELAY_MS" min="-10000" max="10000" value="%s"></td><td>Fixed hardware-delay compensation in milliseconds.</td></tr>\n' "$ESC_STATIC_DELAY_MS"
printf '        <tr><td><input type="number" name="MAX_SAMPLE_RATE" min="0" max="768000" value="%s"></td><td>Maximum advertised sample rate; 0 enables auto-probe.</td></tr>\n' "$ESC_MAX_SAMPLE_RATE"
printf '        <tr><td><input type="number" name="MAX_BIT_DEPTH" min="0" max="64" value="%s"></td><td>Maximum advertised bit depth; 0 enables auto-probe.</td></tr>\n' "$ESC_MAX_BIT_DEPTH"
echo '        <tr><td colspan="2"><input type="submit" name="ACTION" value="Save"></td></tr>'
echo '      </table>'
echo '    </form>'
echo '  </fieldset></div></td></tr>'
echo '</table>'

echo '<table class="bggrey">'
echo '  <tr><td><div class="row"><fieldset>'
echo '    <legend>Sendspin Service</legend>'
printf '    <p>%s</p>\n' "$ESC_STATUS"
echo '    <form action="sendspin.cgi" method="post">'
printf '      <input type="hidden" name="CSRF_TOKEN" value="%s">\n' "$ESC_CSRF_TOKEN"
echo '      <input type="submit" name="ACTION" value="Start">'
echo '      <input type="submit" name="ACTION" value="Stop">'
echo '      <input type="submit" name="ACTION" value="Restart">'
echo '    </form>'
echo '    <p>Logs: <code>/var/log/sendspin-player.log</code>. Playback devices are enumerated above using the Sendspin service account.</p>'
echo '  </fieldset></div></td></tr>'
echo '</table>'

pcp_footer
pcp_copyright
echo '</body></html>'
