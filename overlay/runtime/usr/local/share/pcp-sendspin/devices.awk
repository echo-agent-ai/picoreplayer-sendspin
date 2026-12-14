# Pinned sendspin-cli -l ALSA section to the appliance URL-encoded catalog.
BEGIN { for (i = 1; i < 256; i++) ord[sprintf("%c", i)] = i }
function encode(s, result, i, c) {
    result = ""
    for (i = 1; i <= length(s); i++) {
        c = substr(s, i, 1)
        result = result (c ~ /^[A-Za-z0-9_.~-]$/ ? c : sprintf("%%%02X", ord[c]))
    }
    return result
}
$0 == "ALSA PCMs on this host (any of these names can follow -o):" { section = 1; headers++; next }
section && /^Hardware PCMs also accept / { section = 0; complete = 1; next }
section && /^  [^ ]/ {
    if ($0 ~ /^  [(]/ || $0 ~ /[[:cntrl:]]/) { bad = 1; next }
    count++
    ids[count] = substr($0, 3)
    next
}
section && /^      / {
    if (!count) { bad = 1; next }
    if ($0 ~ /^      (rates:|formats:|channels:|\(could not probe)/) next
    if (!labels[count]) labels[count] = substr($0, 7)
    next
}
section && NF { bad = 1 }
END {
    if (bad || headers != 1 || !complete) exit 1
    print "sendspin-audio-devices-v1"
    for (i = 1; i <= count; i++)
        printf "%d\t%s\t%s\n", ids[i] == "default", encode(ids[i]), encode(labels[i] ? labels[i] : ids[i])
}
