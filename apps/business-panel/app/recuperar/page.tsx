"use client";
import {
  Alert,
  Button,
  CodeField,
  Field,
  Form,
  NewPassword,
  Title,
  useAction,
  useHuman,
} from "@fidelizacion/ui";
import Link from "next/link";
import { useState } from "react";
import { api, type Challenge } from "@/lib/api";
import { useConfig } from "@/lib/config";

export default function Page() {
  const { turnstileKey } = useConfig();
  const [email, setEmail] = useState("");
  const human = useHuman(turnstileKey);
  const [challenge, setChallenge] = useState<Challenge | null>(null);
  const [code, setCode] = useState("");
  const [password, setPassword] = useState("");
  const [done, setDone] = useState(false);
  const { busy, error, run } = useAction();
  const ask = async () => {
    await run(async () =>
      setChallenge(
        await api.post<Challenge>("/auth/password/forgot", { email, human_token: human.token }),
      ),
    );
    human.renew();
  };
  const change = () =>
    run(async () => {
      const body = { challenge_id: challenge?.challenge_id, code, password };
      await api.post("/auth/password/reset", body);
      setDone(true);
    });
  if (done)
    return (
      <main className="center gate">
        <Title level={1} icon="check">
          Contraseña cambiada
        </Title>
        <div className="box stack">
          <p>Cerramos las sesiones que tenías abiertas.</p>
          <Link className="button main" href="/entrar">
            Entrar
          </Link>
        </div>
      </main>
    );
  return (
    <main className="center gate">
      <Title level={1} icon="lock">
        Cambia tu contraseña
      </Title>
      {challenge ? (
        <Form onSubmit={change}>
          <p>Si {email} tiene una cuenta, recibirá un código de 6 dígitos.</p>
          <CodeField value={code} onChange={setCode} />
          <NewPassword label="Contraseña nueva" value={password} onChange={setPassword} />
          <Alert>{error}</Alert>
          <Button type="submit" busy={busy}>
            Cambiar contraseña
          </Button>
        </Form>
      ) : (
        <Form onSubmit={ask}>
          <Field
            label="Correo"
            type="email"
            autoComplete="username"
            required
            value={email}
            onChange={(event) => setEmail(event.target.value)}
          />
          {human.box}
          <Alert>{error}</Alert>
          <Button type="submit" busy={busy} disabled={!human.ready}>
            Enviarme un código
          </Button>
        </Form>
      )}
      <Link href="/entrar">Volver a entrar</Link>
    </main>
  );
}
