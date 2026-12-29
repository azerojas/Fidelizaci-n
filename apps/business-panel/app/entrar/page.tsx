"use client";
import {
  Alert,
  Button,
  type CardData,
  DEFAULT_DESIGN,
  Field,
  Form,
  StampCard,
  useAction,
} from "@fidelizacion/ui";
import Link from "next/link";
import { useState } from "react";
import { api, type Mfa } from "@/lib/api";
import { Totp } from "@/lib/totp";

const SAMPLE: CardData = {
  account_id: "muestra",
  tenant_id: "muestra",
  program_name: "",
  kind: "STAMPS",
  balance: 5,
  rewards: [{ id: "1", name: "Café gratis", cost: 8, available: false }],
  design: DEFAULT_DESIGN,
  logo_id: null,
};

export default function Page() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [mfa, setMfa] = useState<Mfa | null>(null);
  const { busy, error, run } = useAction();
  const enter = () =>
    run(async () => setMfa(await api.post<Mfa>("/auth/login", { email, password })));
  return (
    <main className="center gate duo">
      <h1>{mfa ? "Confirma que eres tú" : "Entra a tu negocio"}</h1>
      {mfa ? (
        <Totp first={mfa} />
      ) : (
        <Form onSubmit={enter}>
          <Field
            label="Correo"
            type="email"
            autoComplete="username"
            required
            value={email}
            onChange={(event) => setEmail(event.target.value)}
          />
          <Field
            label="Contraseña"
            type="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(event) => setPassword(event.target.value)}
          />
          <Alert>{error}</Alert>
          <Button type="submit" busy={busy}>
            Entrar
          </Button>
          <Link href="/recuperar">Olvidé mi contraseña</Link>
          <Link href="/registro">Registrar mi negocio</Link>
          <Link href="/caja">Esta es una caja</Link>
        </Form>
      )}
      <div className="pitch" aria-hidden="true">
        <p>Tu cliente yapea y su sello llega solo</p>
        <StampCard card={SAMPLE} business="Tu negocio" category="cafe" />
      </div>
    </main>
  );
}
