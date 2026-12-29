"use client";
import { Alert, Button, Field, Form, Loading, QrCode, useAction } from "@fidelizacion/ui";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { api, type Mfa } from "./api";

export function Totp({ first }: { first: Mfa }) {
  const router = useRouter();
  const [mfa, setMfa] = useState(first);
  const [code, setCode] = useState("");
  const [recovering, setRecovering] = useState(false);
  const { busy, error, run } = useAction();
  const enter = () =>
    run(async () => {
      if (recovering) {
        const body = { challenge_id: mfa.challenge_id, code: code.trim() };
        setMfa(await api.post<Mfa>("/auth/totp/recover", body));
        setRecovering(false);
        setCode("");
        return;
      }
      await api.post("/auth/totp", { challenge_id: mfa.challenge_id, code });
      router.replace("/");
    });
  const started = useRef(false);
  useEffect(() => {
    if (first.code_required || started.current) return;
    started.current = true;
    void run(async () => {
      await api.post("/auth/totp", { challenge_id: first.challenge_id, code: "000000" });
      router.replace("/");
    });
  }, [first, router, run]);
  if (!first.code_required) return error ? <Alert>{error}</Alert> : <Loading />;
  return (
    <Form onSubmit={enter}>
      {mfa.totp_uri && !recovering && (
        <>
          <p>
            Escanea este código con una app de autenticación, como Google Authenticator. Te pedirá
            un número nuevo cada vez que entres.
          </p>
          <QrCode value={mfa.totp_uri} label="Código para tu app de autenticación" />
          <p className="soft">
            ¿No puedes escanear? Escribe esta clave en la app: <code>{mfa.totp_secret}</code>
          </p>
        </>
      )}
      <Field
        key={String(recovering)}
        label={recovering ? "Código de recuperación" : "Número de 6 dígitos de tu app"}
        inputMode={recovering ? "text" : "numeric"}
        autoComplete="one-time-code"
        pattern={recovering ? undefined : "[0-9]{6}"}
        required
        autoFocus
        value={code}
        onChange={(event) => setCode(event.target.value)}
      />
      <Alert>{error}</Alert>
      <Button type="submit" busy={busy}>
        Entrar
      </Button>
      {!mfa.totp_uri && (
        <Button
          tone="text"
          onClick={() => {
            setRecovering(!recovering);
            setCode("");
          }}
        >
          {recovering ? "Usar mi app de autenticación" : "Perdí mi celular"}
        </Button>
      )}
    </Form>
  );
}
