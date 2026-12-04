import { useCallback, useState } from "react";
import type { Schemas } from "@barn/contracts";

const KEY = "barn.alarm";

export function alarmEnabled(): boolean {
  try {
    return localStorage.getItem(KEY) === "on";
  } catch {
    return false;
  }
}

function store(on: boolean): void {
  try {
    localStorage.setItem(KEY, on ? "on" : "off");
  } catch {
    // Storage can be disabled; the choice then lasts for this page only.
  }
}

/** A new urgent alert is the only thing that sounds. Updates and closings stay silent. */
export function shouldSound(event: Schemas["AlertEvent"]): boolean {
  return event.event === "created" && event.alert.severity === "urgent";
}

type Ctor = typeof AudioContext;
let context: AudioContext | null = null;

/** Three two-tone beeps. Returns false when the browser has no Web Audio. */
export function playAlarm(): boolean {
  const Audio: Ctor | undefined =
    window.AudioContext ?? (window as unknown as { webkitAudioContext?: Ctor }).webkitAudioContext;
  if (!Audio) return false;
  try {
    if (!context || !(context instanceof Audio)) context = new Audio();
    void context.resume();
    const start = context.currentTime;
    for (let i = 0; i < 3; i++) {
      for (const [n, hz] of [880, 660].entries()) {
        const osc = context.createOscillator();
        const gain = context.createGain();
        const at = start + i * 0.6 + n * 0.25;
        osc.frequency.value = hz;
        gain.gain.setValueAtTime(0.25, at);
        gain.gain.setValueAtTime(0, at + 0.2);
        osc.connect(gain).connect(context.destination);
        osc.start(at);
        osc.stop(at + 0.22);
      }
    }
    return true;
  } catch {
    return false;
  }
}

/**
 * The alarm preference. Turning it on is a click, which is also what lets the browser play
 * sound later (autoplay rules), so the click itself plays the alarm once as a test.
 */
export function useAlarmPreference(): { on: boolean; toggle: () => void } {
  const [on, setOn] = useState(alarmEnabled);
  const toggle = useCallback(() => {
    const next = !on;
    store(next);
    setOn(next);
    if (next) playAlarm();
  }, [on]);
  return { on, toggle };
}
