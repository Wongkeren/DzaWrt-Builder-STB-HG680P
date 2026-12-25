#!/bin/sh
# DzaWrt LED internet indicator: blinking yellow when online,
# blinking red when offline. Detects whatever LEDs the board
# exposes in /sys/class/leds (red/yellow/amber/green/blue in the
# name); harmless when no matching LED exists.
ROOT="${DZAWRT_LED_ROOT:-}"
LEDS="$ROOT/sys/class/leds"
PING="${DZAWRT_LED_PING:-ping}"
INTERVAL="${DZAWRT_LED_INTERVAL:-10}"

find_led() {
    # $1 = space-separated colour keywords, prints first match
    for kw in $1; do
        for d in "$LEDS"/*; do
            [ -d "$d" ] || continue
            case "$(basename "$d")" in
                *"$kw"*) echo "$d"; return 0 ;;
            esac
        done
    done
    return 1
}

led_off() {
    [ -n "$1" ] && [ -d "$1" ] || return 0
    echo none > "$1/trigger" 2>/dev/null || true
    echo 0 > "$1/brightness" 2>/dev/null || true
}

led_blink() {
    [ -n "$1" ] && [ -d "$1" ] || return 0
    max="$(cat "$1/max_brightness" 2>/dev/null)"
    [ -n "$max" ] || max=255
    echo timer > "$1/trigger" 2>/dev/null || true
    echo 500 > "$1/delay_on" 2>/dev/null || true
    echo 500 > "$1/delay_off" 2>/dev/null || true
    echo "$max" > "$1/brightness" 2>/dev/null || true
}

online() {
    "$PING" -c 1 -W 2 1.1.1.1 >/dev/null 2>&1 && return 0
    "$PING" -c 1 -W 2 8.8.8.8 >/dev/null 2>&1
}

apply_once() {
    red="$(find_led 'red')"
    yellow="$(find_led 'yellow amber orange')"
    green="$(find_led 'green')"
    if online; then
        # Online: yellow blinking (green fallback), red off.
        led_off "$red"
        if [ -n "$yellow" ]; then led_blink "$yellow"
        else led_blink "$green"; fi
        echo online
    else
        # Offline: red blinking, yellow/green off.
        led_off "$yellow"; led_off "$green"
        led_blink "$red"
        echo offline
    fi
}

case "$1" in
    once) apply_once ;;
    *)
        while :; do
            apply_once >/dev/null
            sleep "$INTERVAL"
        done
        ;;
esac
