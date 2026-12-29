"use client";
import { Alert, Button, useAction } from "@fidelizacion/ui";
import { useEffect, useState } from "react";
import { api } from "./api";
import { useSession } from "./session";

const decode = (value: string) =>
  Uint8Array.from(atob(value.replaceAll("-", "+").replaceAll("_", "/")), (item) =>
    item.charCodeAt(0),
  );
const encode = (value: ArrayBuffer | null) =>
  btoa(String.fromCharCode(...new Uint8Array(value ?? new ArrayBuffer(0))))
    .replaceAll("+", "-")
    .replaceAll("/", "_")
    .replaceAll("=", "");

type State = "unknown" | "unsupported" | "off" | "on" | "blocked";

export function Push() {
  const { config } = useSession();
  const [state, setState] = useState<State>("unknown");
  const { busy, error, run } = useAction();
  useEffect(() => {
    if (!config.vapidKey) return;
    if (!("serviceWorker" in navigator && "PushManager" in window)) return setState("unsupported");
    if (Notification.permission === "denied") return setState("blocked");
    void navigator.serviceWorker.ready
      .then((worker) => worker.pushManager.getSubscription())
      .then((found) => setState(found ? "on" : "off"));
  }, [config.vapidKey]);
  const turnOn = () =>
    run(async () => {
      if ((await Notification.requestPermission()) !== "granted") return setState("blocked");
      const worker = await navigator.serviceWorker.ready;
      const found = await worker.pushManager.subscribe({
        userVisibleOnly: true,
        applicationServerKey: decode(config.vapidKey),
      });
      await api.post("/me/push-subscriptions", {
        endpoint: found.endpoint,
        p256dh: encode(found.getKey("p256dh")),
        auth: encode(found.getKey("auth")),
      });
      setState("on");
    });
  const turnOff = () =>
    run(async () => {
      await api.remove("/me/push-subscriptions");
      const worker = await navigator.serviceWorker.ready;
      await (await worker.pushManager.getSubscription())?.unsubscribe();
      setState("off");
    });
  if (state === "unknown") return null;
  return (
    <section className="stack">
      {state === "off" && (
        <Button tone="plain" busy={busy} onClick={() => void turnOn()}>
          Recibir avisos en este celular
        </Button>
      )}
      {state === "on" && (
        <Button tone="plain" busy={busy} onClick={() => void turnOff()}>
          Dejar de recibir avisos en el celular
        </Button>
      )}
      {state === "blocked" && (
        <p className="soft">
          Tu navegador tiene bloqueados los avisos. Actívalos en los ajustes del sitio.
        </p>
      )}
      {state === "unsupported" && (
        <p className="soft">
          Para recibir avisos en iPhone, toca Compartir y luego «Agregar a pantalla de inicio».
        </p>
      )}
      <Alert>{error}</Alert>
    </section>
  );
}
