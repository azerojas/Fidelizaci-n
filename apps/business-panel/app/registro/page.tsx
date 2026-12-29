"use client";
import {
  Alert,
  Button,
  categoryIcon,
  CodeField,
  Field,
  Form,
  Mark,
  NewPassword,
  Select,
  Title,
  useAction,
  useHuman,
} from "@fidelizacion/ui";
import Link from "next/link";
import { useState } from "react";
import { api, type Challenge, type Mfa } from "@/lib/api";
import { useConfig } from "@/lib/config";
import { Totp } from "@/lib/totp";

const CATEGORIES = [
  ["cafe", "Cafetería"],
  ["restaurante", "Restaurante"],
  ["barberia", "Barbería"],
  ["salon", "Salón de belleza"],
  ["salud", "Salud"],
  ["deporte", "Deporte"],
  ["tienda", "Tienda"],
  ["otro", "Otro"],
] as const;

export default function Page() {
  const { turnstileKey } = useConfig();
  const [form, setForm] = useState({ business_name: "", owner_name: "", email: "" });
  const [category, setCategory] = useState("cafe");
  const human = useHuman(turnstileKey);
  const [challenge, setChallenge] = useState<Challenge | null>(null);
  const [code, setCode] = useState("");
  const [password, setPassword] = useState("");
  const [mfa, setMfa] = useState<Mfa | null>(null);
  const { busy, error, run } = useAction();
  const set = (name: keyof typeof form) => (event: { target: { value: string } }) =>
    setForm({ ...form, [name]: event.target.value });
  const start = async () => {
    await run(async () =>
      setChallenge(
        await api.post<Challenge>("/auth/signup", { ...form, category, human_token: human.token }),
      ),
    );
    human.renew();
  };
  const finish = () =>
    run(async () =>
      setMfa(
        await api.post<Mfa>("/auth/signup/complete", {
          challenge_id: challenge?.challenge_id,
          code: challenge?.code_required ? code : "000000",
          password,
        }),
      ),
    );
  if (mfa)
    return (
      <main className="center gate">
        <Title level={1} icon="shield">
          Protege tu cuenta
        </Title>
        <Totp first={mfa} />
      </main>
    );
  if (challenge)
    return (
      <main className="center gate">
        <Title level={1} icon="lock">
          {challenge.code_required ? "Revisa tu correo" : "Crea tu contraseña"}
        </Title>
        <Form onSubmit={finish}>
          {challenge.code_required && (
            <>
              <p>Enviamos un código de 6 dígitos a {form.email}.</p>
              <CodeField value={code} onChange={setCode} />
            </>
          )}
          <NewPassword value={password} onChange={setPassword} />
          <Alert>{error}</Alert>
          <Button type="submit" busy={busy}>
            Crear mi cuenta
          </Button>
          <Button tone="text" onClick={() => setChallenge(null)}>
            Corregir mis datos
          </Button>
        </Form>
      </main>
    );
  return (
    <main className="center gate">
      <div className="rays">
        <Mark key={category} icon={categoryIcon(category)} />
      </div>
      <h1>Registra tu negocio</h1>
      <Form onSubmit={start}>
        <Field
          label="Nombre del negocio"
          maxLength={80}
          required
          value={form.business_name}
          onChange={set("business_name")}
        />
        <Select label="Rubro" value={category} onChange={setCategory} options={CATEGORIES} />
        <Field
          label="Tu nombre"
          autoComplete="name"
          maxLength={80}
          required
          value={form.owner_name}
          onChange={set("owner_name")}
        />
        <Field
          label="Correo"
          type="email"
          autoComplete="email"
          required
          value={form.email}
          onChange={set("email")}
        />
        {human.box}
        <Alert>{error}</Alert>
        <Button type="submit" busy={busy} disabled={!human.ready}>
          Continuar
        </Button>
        <Link href="/entrar">Ya tengo cuenta</Link>
      </Form>
    </main>
  );
}
