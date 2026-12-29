"use client";
import { Alert, Button, Icon, Status, Title, useAction, useFeedback } from "@fidelizacion/ui";
import { useEffect, useRef, useState } from "react";

interface NfcWriter {
  write(message: object, options: { signal: AbortSignal }): Promise<void>;
  makeReadOnly?(options: { signal: AbortSignal }): Promise<void>;
}

type Step = "write" | "lock";

const writerOf = () =>
  (window as unknown as { NDEFReader?: new () => NfcWriter }).NDEFReader ?? null;

const reasonOf = (problem: unknown) =>
  problem instanceof DOMException && problem.name === "NotAllowedError"
    ? "Permite el uso de NFC en el navegador y vuelve a intentar."
    : problem instanceof DOMException && problem.name === "NotSupportedError"
      ? "Este celular no tiene NFC. Copia el enlace y grábalo desde otro."
      : "No se pudo. Activa el NFC, acerca la tarjeta a la parte de atrás del celular y no la muevas.";

export function NfcBox({ url }: { url: string }) {
  const { ask, tell } = useFeedback();
  const { error, run, setError } = useAction();
  const [ready, setReady] = useState(false);
  const [step, setStep] = useState<Step | null>(null);
  const [written, setWritten] = useState(false);
  const stop = useRef<AbortController | null>(null);
  useEffect(() => {
    setReady(writerOf() !== null);
    return () => stop.current?.abort();
  }, []);
  const copy = () =>
    run(async () => {
      await navigator.clipboard.writeText(url);
      tell("Enlace copiado");
    });
  const touch = async (next: Step) => {
    const Writer = writerOf();
    if (!Writer) return;
    const control = new AbortController();
    stop.current = control;
    setError(null);
    setStep(next);
    try {
      const writer = new Writer();
      if (next === "write") {
        const message = { records: [{ recordType: "url", data: url }] };
        await writer.write(message, { signal: control.signal });
        setWritten(true);
        tell("Tarjeta grabada. Acércala a un celular para probarla");
      } else {
        await writer.makeReadOnly?.({ signal: control.signal });
        setWritten(false);
        tell("Tarjeta bloqueada. Ya nadie puede cambiarla");
      }
    } catch (problem) {
      if (!control.signal.aborted) setError(reasonOf(problem));
    } finally {
      if (stop.current === control) setStep(null);
    }
  };
  const lock = async () => {
    const question = {
      title: "¿Bloquear la tarjeta NFC?",
      detail: "Nadie podrá cambiar su enlace, tampoco tú. No se puede deshacer.",
      action: "Bloquear tarjeta",
      danger: true,
    };
    if (await ask(question)) await touch("lock");
  };
  return (
    <section className="box">
      <Title icon="phone">Tarjeta NFC para opinar</Title>
      <p>El cliente acerca su celular a la tarjeta y se abre el cuadro para escribir su opinión.</p>
      {ready ? (
        <p className="soft">
          Usa una tarjeta o adhesivo NFC regrabable. Al grabar se borra lo que tenía.
        </p>
      ) : (
        <p className="soft">
          Para grabarla desde aquí, abre esta página en Chrome desde un Android con NFC. En otro
          equipo, copia el enlace y grábalo como dirección web con una app para escribir NFC.
        </p>
      )}
      {step && <Status>Acerca la tarjeta a la parte de atrás del celular y no la muevas.</Status>}
      <Alert>{error}</Alert>
      <div className="row">
        {ready && !step && (
          <Button onClick={() => void touch("write")}>
            <Icon name="phone" />
            Grabar tarjeta NFC
          </Button>
        )}
        {step && (
          <Button tone="plain" onClick={() => stop.current?.abort()}>
            Cancelar
          </Button>
        )}
        {written && !step && (
          <Button tone="plain" onClick={() => void lock()}>
            Bloquear para que nadie la cambie
          </Button>
        )}
        <Button tone={ready ? "text" : "plain"} onClick={() => void copy()}>
          Copiar enlace
        </Button>
      </div>
    </section>
  );
}
