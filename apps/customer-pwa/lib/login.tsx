"use client";
import {
  Alert,
  Button,
  type CardData,
  categoryIcon,
  CodeField,
  DEFAULT_DESIGN,
  EmptyMark,
  Field,
  Form,
  Mark,
  StampCard,
  useAction,
  useHuman,
} from "@fidelizacion/ui";
import Link from "next/link";
import { useState } from "react";
import { api, type Challenge, POLICY_VERSION } from "./api";
import { useSession } from "./session";

const SAMPLE: CardData = {
  account_id: "muestra",
  tenant_id: "muestra",
  program_name: "",
  kind: "STAMPS",
  balance: 5,
  rewards: [{ id: "1", name: "tu premio", cost: 8, available: false }],
  design: DEFAULT_DESIGN,
};

export function Login({
  branchCode,
  business,
  category,
}: {
  branchCode?: string;
  business?: string;
  category?: string;
}) {
  const { config, refresh } = useSession();
  const [phone, setPhone] = useState("");
  const [code, setCode] = useState("");
  const human = useHuman(config.turnstileKey);
  const [accepted, setAccepted] = useState(false);
  const [challenge, setChallenge] = useState<Challenge | null>(null);
  const { busy, error, run } = useAction();

  const enter = async (challengeId: string, value: string) => {
    await api.post("/auth/otp/verify", {
      challenge_id: challengeId,
      code: value,
      accepted_policy_version: POLICY_VERSION,
      branch_code: branchCode ?? null,
    });
    await refresh();
  };
  const ask = async () => {
    await run(async () => {
      const next = await api.post<Challenge>("/auth/otp", { phone, human_token: human.token });
      if (!next.code_required) return enter(next.challenge_id, "000000");
      setChallenge(next);
      setCode("");
    });
    human.renew();
  };
  const verify = () => run(() => enter(challenge!.challenge_id, code));

  return (
    <main className="welcome">
      <div className="page">
        <div className="stamps rays" aria-hidden="true">
          <Mark icon={categoryIcon(category ?? "cafe")} />
          <Mark icon={categoryIcon(category ?? "barberia")} />
          <EmptyMark icon="gift" />
        </div>
        <div className="hero">
          <h1>{business ? `Tu tarjeta de ${business}` : "Yapea y tu sello llega solo"}</h1>
          <div className="sample" aria-hidden="true">
            <StampCard
              card={SAMPLE}
              business={business ?? "Tu cafetería"}
              category={category ?? "cafe"}
            />
          </div>
        </div>
        <div className="panel">
          {challenge ? (
            <Form onSubmit={verify}>
              <p>
                Enviamos un código de 6 dígitos al celular que termina en {phone.trim().slice(-3)}.
              </p>
              <CodeField autoFocus value={code} onChange={setCode} />
              <Alert>{error}</Alert>
              <Button type="submit" busy={busy}>
                Entrar
              </Button>
              <Button tone="text" onClick={() => setChallenge(null)}>
                Cambiar el número o pedir otro código
              </Button>
            </Form>
          ) : (
            <Form onSubmit={ask}>
              <p>
                {business
                  ? "Escribe tu celular y empieza a juntar sellos. No instalas nada."
                  : "Escribe tu celular y mira tus tarjetas. No creas una cuenta ni una contraseña."}
              </p>
              <Field
                label="Celular"
                type="tel"
                autoComplete="tel-national"
                placeholder="987 654 321"
                maxLength={20}
                required
                value={phone}
                onChange={(event) => setPhone(event.target.value)}
              />
              <label className="check">
                <input
                  type="checkbox"
                  required
                  checked={accepted}
                  onChange={(event) => setAccepted(event.target.checked)}
                />
                <span>
                  Acepto el <Link href="/privacidad">uso de mi celular y mis compras</Link> para
                  llevar mis tarjetas.
                </span>
              </label>
              {human.box}
              <Alert>{error}</Alert>
              <Button
                type="submit"
                busy={busy}
                disabled={!accepted || !human.ready}
              >
                Enviarme el código
              </Button>
            </Form>
          )}
        </div>
      </div>
    </main>
  );
}
