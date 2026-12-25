#!/bin/sh
# DzaWrt LED internet indicator: blinking green/yellow when
# online, blinking red when offline. Uses /sys/class/leds when
# the board exposes LEDs there; the HG680P p212 DTB exposes
# none, so it falls back to the front LEDs on the AO GPIO bank
# (hardware proven 2026-12-25: GPIOAO_9 = green/yellow,
# GPIOAO_5 = red; GPIOAO_4 is the USB power rail and is never
# touched -- switching it off dropped USB tethering). Harmless
# when neither path exists.
ROOT="${DZAWRT_LED_ROOT:-}"
LEDS="$ROOT/sys/class/leds"
GPIO="$ROOT/sys/class/gpio"
PING="${DZAWRT_LED_PING:-ping}"
INTERVAL="${DZAWRT_LED_INTERVAL:-10}"
BLINK="${DZAWRT_LED_BLINK:-0.5}"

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

have_sysfs_led() {
    [ -n "$(find_led 'red yellow amber orange green')" ]
}

# AO bank base moves between kernels (512 on 6.12), so look it up
# by chip label instead of hardcoding pin numbers.
gpio_setup() {
    [ -n "$GREEN_PIN" ] && [ -n "$RED_PIN" ] && return 0
    for d in "$GPIO"/gpiochip*; do
        [ -f "$d/label" ] && [ -f "$d/base" ] || continue
        [ "$(cat "$d/label" 2>/dev/null)" = "aobus-banks" ] || continue
        base="$(cat "$d/base" 2>/dev/null)"
        case "$base" in ''|*[!0-9]*) return 1 ;; esac
        GREEN_PIN=$((base + 9))
        RED_PIN=$((base + 5))
        for p in "$GREEN_PIN" "$RED_PIN"; do
            [ -d "$GPIO/gpio$p" ] || echo "$p" > "$GPIO/export" 2>/dev/null
            echo out > "$GPIO/gpio$p/direction" 2>/dev/null
        done
        [ -f "$GPIO/gpio$GREEN_PIN/value" ] && \
            [ -f "$GPIO/gpio$RED_PIN/value" ]
        return $?
    done
    return 1
}

gpio_set() {
    echo "$2" > "$GPIO/gpio$1/value" 2>/dev/null || true
}

# Steady state for one-shot use; the main loop blinks instead.
apply_gpio() {
    if [ "$1" = online ]; then
        gpio_set "$RED_PIN" 0; gpio_set "$GREEN_PIN" 1
    else
        gpio_set "$GREEN_PIN" 0; gpio_set "$RED_PIN" 1
    fi
}

online() {
    "$PING" -c 1 -W 2 1.1.1.1 >/dev/null 2>&1 && return 0
    "$PING" -c 1 -W 2 8.8.8.8 >/dev/null 2>&1
}

apply_once() {
    if online; then state=online; else state=offline; fi
    if have_sysfs_led; then
        red="$(find_led 'red')"
        yellow="$(find_led 'yellow amber orange')"
        green="$(find_led 'green')"
        if [ "$state" = online ]; then
            # Online: yellow blinking (green fallback), red off.
            led_off "$red"
            if [ -n "$yellow" ]; then led_blink "$yellow"
            else led_blink "$green"; fi
        else
            # Offline: red blinking, yellow/green off.
            led_off "$yellow"; led_off "$green"
            led_blink "$red"
        fi
    elif gpio_setup; then
        apply_gpio "$state"
    fi
    echo "$state"
}

# GPIO LEDs have no timer trigger, so blink by toggling: green
# online, red offline, rechecking the connection every INTERVAL
# seconds.
blink_loop() {
    while :; do
        if online; then state=online; else state=offline; fi
        phase=1; n=0
        while [ "$n" -lt $((INTERVAL * 2)) ]; do
            if [ "$state" = online ]; then
                gpio_set "$RED_PIN" 0
                gpio_set "$GREEN_PIN" "$phase"
            else
                gpio_set "$GREEN_PIN" 0
                gpio_set "$RED_PIN" "$phase"
            fi
            phase=$((1 - phase)); n=$((n + 1))
            sleep "$BLINK"
        done
    done
}

case "$1" in
    once) apply_once ;;
    *)
        if ! have_sysfs_led && gpio_setup; then
            blink_loop
        else
            while :; do
                apply_once >/dev/null
                sleep "$INTERVAL"
            done
        fi
        ;;
esac
