"use client";
import { Alert, Button, Field, Form, Status } from "@fidelizacion/ui";
import jsQR from "jsqr";
import { useEffect, useRef, useState } from "react";

export function Scanner({ onRead }: { onRead: (value: string) => void }) {
  const video = useRef<HTMLVideoElement>(null);
  const latest = useRef(onRead);
  latest.current = onRead;
  const [problem, setProblem] = useState<string | null>(null);
  const [text, setText] = useState("");
  useEffect(() => {
    let stream: MediaStream | undefined;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let active = true;
    const canvas = document.createElement("canvas");
    const context = canvas.getContext("2d", { willReadFrequently: true });
    const look = () => {
      const source = video.current;
      if (!active || !source || !context) return;
      if (source.videoWidth) {
        const scale = Math.min(1, 640 / source.videoWidth);
        canvas.width = Math.round(source.videoWidth * scale);
        canvas.height = Math.round(source.videoHeight * scale);
        context.drawImage(source, 0, 0, canvas.width, canvas.height);
        const image = context.getImageData(0, 0, canvas.width, canvas.height);
        const found = jsQR(image.data, image.width, image.height);
        if (found?.data) {
          active = false;
          return latest.current(found.data);
        }
      }
      timer = setTimeout(look, 150);
    };
    const start = async () => {
      try {
        const found = await navigator.mediaDevices.getUserMedia({
          video: { facingMode: "environment" },
        });
        if (!active || !video.current) return found.getTracks().forEach((track) => track.stop());
        stream = found;
        video.current.srcObject = stream;
        await video.current.play();
        look();
      } catch {
        if (active)
          setProblem("No pudimos abrir la cámara. Permite su uso o conecta un lector de QR.");
      }
    };
    void start();
    return () => {
      active = false;
      clearTimeout(timer);
      stream?.getTracks().forEach((track) => track.stop());
    };
  }, []);
  return (
    <div className="stack">
      <video ref={video} className="viewer" muted playsInline aria-label="Cámara" />
      {problem ? <Alert>{problem}</Alert> : <Status>Apunta al QR del cliente</Status>}
      <Form onSubmit={() => onRead(text.trim())}>
        <Field
          label="O usa un lector de QR"
          autoComplete="off"
          required
          value={text}
          onChange={(event) => setText(event.target.value)}
        />
        <Button type="submit" tone="plain">
          Leer
        </Button>
      </Form>
    </div>
  );
}
