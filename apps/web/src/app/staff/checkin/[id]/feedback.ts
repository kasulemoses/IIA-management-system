import type { CheckInResult } from "@/lib/api/types";

let audio: AudioContext | null = null;

function tone(frequency: number, startsIn: number, length: number) {
  if (!audio) return;
  const osc = audio.createOscillator();
  const gain = audio.createGain();
  osc.frequency.value = frequency;
  osc.type = "sine";
  gain.gain.value = 0.15;
  osc.connect(gain).connect(audio.destination);
  const t = audio.currentTime + startsIn;
  osc.start(t);
  osc.stop(t + length);
}

/** A sound and a buzz so desk staff don't have to read the screen for every scan. */
export function feedback(result: CheckInResult): void {
  try {
    audio ??= new AudioContext();
    if (result === "accepted") tone(880, 0, 0.12);
    else if (result === "duplicate") {
      tone(660, 0, 0.1);
      tone(660, 0.16, 0.1);
    } else tone(220, 0, 0.45);
  } catch {
    // no audio available
  }
  navigator.vibrate?.(result === "accepted" ? 60 : result === "duplicate" ? [60, 80, 60] : 300);
}
