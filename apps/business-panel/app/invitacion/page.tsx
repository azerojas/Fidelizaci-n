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
} from "@fidelizacion/ui";
import { useState } from "react";
import { api, type Mfa } from "@/lib/api";
import { Totp } from "@/lib/totp";

export default function Page() {
  const [invitation, setInvitation] = useState("");
  const [code, setCode] = useState("");
  const [password, setPassword] = useState("");
  const [mfa, setMfa] = useState<Mfa | null>(null);
  const { busy, error, run } = useAction();
  const accept = () =>
    run(async () => {
      const body = { challenge_id: invitation.trim(), code, password };
      setMfa(await api.post<Mfa>("/auth/invitations/accept", body));
    });
  return (
    <main className="center gate">
      <Title level={1} icon="mail">
        {mfa ? "Protege tu cuenta" : "Acepta tu invitación"}
      </Title>
      {mfa ? (
        <Totp first={mfa} />
      ) : (
        <Form onSubmit={accept}>
          <Field
            label="Invitación"
            hint="Cópiala del correo que recibiste."
            autoComplete="off"
            required
            value={invitation}
            onChange={(event) => setInvitation(event.target.value)}
          />
          <CodeField label="Código de 8 dígitos" digits={8} value={code} onChange={setCode} />
          <NewPassword value={password} onChange={setPassword} />
          <Alert>{error}</Alert>
          <Button type="submit" busy={busy}>
            Aceptar
          </Button>
        </Form>
      )}
    </main>
  );
}
