"use client";

import { useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/button";

interface DetectedBarcode {
  rawValue: string;
}
interface BarcodeDetectorLike {
  detect(source: CanvasImageSource): Promise<DetectedBarcode[]>;
}
type BarcodeDetectorCtor = new (options: { formats: string[] }) => BarcodeDetectorLike;

const SCAN_EVERY_MS = 200;
const SAME_CODE_PAUSE_MS = 2500; // don't re-read the ticket still in front of the camera

/**
 * Reads QR codes from the device camera. Uses the browser's built-in
 * BarcodeDetector where there is one (Chrome, Android) and jsQR elsewhere
 * (Safari, iPhone). Works offline: nothing leaves the device.
 */
export function CameraScanner({ onCode }: { onCode: (text: string) => void }) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const onCodeRef = useRef(onCode);
  const [on, setOn] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    onCodeRef.current = onCode;
  }, [onCode]);

  useEffect(() => {
    if (!on) return;
    let stream: MediaStream | null = null;
    let frame = 0;
    let stopped = false;
    let lastText = "";
    let lastAt = 0;
    let lastScan = 0;

    async function start() {
      try {
        stream = await navigator.mediaDevices.getUserMedia({
          video: { facingMode: "environment", width: { ideal: 1280 }, height: { ideal: 720 } },
          audio: false,
        });
      } catch {
        setError("Can't open the camera. Allow camera access, or type or search instead.");
        setOn(false);
        return;
      }
      const video = videoRef.current;
      if (!video || stopped) return;
      video.srcObject = stream;
      await video.play().catch(() => undefined);

      const Detector = (window as unknown as { BarcodeDetector?: BarcodeDetectorCtor }).BarcodeDetector;
      const detector = Detector ? new Detector({ formats: ["qr_code"] }) : null;
      const jsQR = detector ? null : (await import("jsqr")).default;
      const canvas = document.createElement("canvas");
      const context = canvas.getContext("2d", { willReadFrequently: true });

      const read = async (): Promise<string | null> => {
        if (!video.videoWidth) return null;
        if (detector) {
          const codes = await detector.detect(video);
          return codes[0]?.rawValue ?? null;
        }
        if (!jsQR || !context) return null;
        const scale = Math.min(1, 640 / video.videoWidth);
        canvas.width = Math.round(video.videoWidth * scale);
        canvas.height = Math.round(video.videoHeight * scale);
        context.drawImage(video, 0, 0, canvas.width, canvas.height);
        const image = context.getImageData(0, 0, canvas.width, canvas.height);
        return jsQR(image.data, image.width, image.height, { inversionAttempts: "dontInvert" })?.data ?? null;
      };

      const tick = async (time: number) => {
        if (stopped) return;
        if (time - lastScan >= SCAN_EVERY_MS) {
          lastScan = time;
          const text = await read().catch(() => null);
          const now = Date.now();
          if (text && (text !== lastText || now - lastAt > SAME_CODE_PAUSE_MS)) {
            lastText = text;
            lastAt = now;
            onCodeRef.current(text);
          } else if (text) {
            lastAt = now;
          }
        }
        frame = requestAnimationFrame((t) => void tick(t));
      };
      frame = requestAnimationFrame((t) => void tick(t));
    }

    void start();
    return () => {
      stopped = true;
      cancelAnimationFrame(frame);
      stream?.getTracks().forEach((track) => track.stop());
    };
  }, [on]);

  return (
    <div className="space-y-2">
      {on ? (
        <div className="relative overflow-hidden rounded-card bg-black">
          <video ref={videoRef} className="aspect-[4/3] w-full object-cover" muted playsInline />
          <div className="pointer-events-none absolute inset-[18%] rounded-xl border-4 border-white/80" aria-hidden />
          <Button size="sm" variant="secondary" className="absolute right-2 top-2" onClick={() => setOn(false)}>
            Stop camera
          </Button>
        </div>
      ) : (
        <Button
          className="h-14 w-full text-base"
          onClick={() => {
            setError(null);
            setOn(true);
          }}
        >
          Scan with camera
        </Button>
      )}
      {error && <p className="text-sm text-danger-700">{error}</p>}
    </div>
  );
}
