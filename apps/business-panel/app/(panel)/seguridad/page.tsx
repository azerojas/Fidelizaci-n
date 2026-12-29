"use client";
import { Alert, Button, Cover, Sheet, Title, useAction, useFeedback } from "@fidelizacion/ui";
import { useState } from "react";
import { api } from "@/lib/api";

export default function Page() {
  const { ask, tell } = useFeedback();
  const [codes, setCodes] = useState<string[]>([]);
  const { busy, error, run } = useAction();
  const create = () =>
    run(async () => {
      const question = {
        title: "¿Crear códigos nuevos?",
        detail: "Los anteriores dejarán de servir.",
        action: "Crear códigos nuevos",
      };
      if (!(await ask(question))) return;
      setCodes((await api.post<{ codes: string[] }>("/recovery-codes")).codes);
    });
  const copy = () =>
    run(async () => {
      await navigator.clipboard.writeText(codes.join("\n"));
      tell("Códigos copiados");
    });
  return (
    <>
      <Cover icon="shield" title="Seguridad" note="Cómo recuperas tu cuenta si algo pasa." />
      <section className="box narrow">
        <Title icon="lock">Códigos de recuperación</Title>
        <p>
          Te permiten entrar si pierdes el celular con tu app de autenticación. Cada uno sirve una
          vez.
        </p>
        <Alert>{error}</Alert>
        <div>
          <Button busy={busy} onClick={() => void create()}>
            Crear códigos nuevos
          </Button>
        </div>
      </section>
      {codes.length > 0 && (
        <Sheet icon="lock" title="Tus códigos nuevos" onClose={() => setCodes([])}>
          <div className="stack">
            <p>Guárdalos en un lugar seguro. No volveremos a mostrarlos.</p>
            <ul className="codes reveal">
              {codes.map((item) => (
                <li key={item}>
                  <code>{item}</code>
                </li>
              ))}
            </ul>
            <Button onClick={() => void copy()}>Copiar códigos</Button>
          </div>
        </Sheet>
      )}
    </>
  );
}
