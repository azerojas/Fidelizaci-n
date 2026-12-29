"use client";
import {
  Alert,
  Button,
  Choice,
  CodeField,
  Cover,
  currentTheme,
  Field,
  Form,
  hasLargeText,
  Loading,
  setLargeText,
  setTheme,
  Sheet,
  Switch,
  type Theme,
  Title,
  useAction,
  useFeedback,
  useHuman,
  useLoad,
} from "@fidelizacion/ui";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { api, type Business, type Challenge, POLICY_VERSION, type Profile } from "@/lib/api";
import { type Shared, sharePosition } from "@/lib/near";
import { useSession } from "@/lib/session";
import { Private } from "@/lib/shell";

function Erase({ onDone }: { onDone: () => void }) {
  const [phone, setPhone] = useState("");
  const { config } = useSession();
  const human = useHuman(config.turnstileKey);
  const [challenge, setChallenge] = useState<Challenge | null>(null);
  const [code, setCode] = useState("");
  const { busy, error, run } = useAction();
  const ask = async () => {
    await run(async () =>
      setChallenge(await api.post<Challenge>("/auth/otp", { phone, human_token: human.token })),
    );
    human.renew();
  };
  const erase = () =>
    run(async () => {
      await api.post("/me/erase", { challenge_id: challenge?.challenge_id, code });
      onDone();
    });
  if (!challenge)
    return (
      <Form onSubmit={ask}>
        <p>
          Perderás todos tus sellos y premios en todos los negocios. No se puede deshacer. Te
          enviaremos un código para confirmar que eres tú.
        </p>
        <Field
          label="Tu celular"
          type="tel"
          autoComplete="tel-national"
          required
          value={phone}
          onChange={(event) => setPhone(event.target.value)}
        />
        {human.box}
        <Alert>{error}</Alert>
        <Button
          type="submit"
          tone="danger"
          busy={busy}
          disabled={!human.ready}
        >
          Enviarme el código
        </Button>
      </Form>
    );
  return (
    <Form onSubmit={erase}>
      <CodeField value={code} onChange={setCode} />
      <Alert>{error}</Alert>
      <Button type="submit" tone="danger" busy={busy}>
        Borrar mis datos
      </Button>
    </Form>
  );
}

function Look() {
  const [theme, pickTheme] = useState<Theme>("dark");
  const [large, pickLarge] = useState(false);
  useEffect(() => {
    pickTheme(currentTheme());
    pickLarge(hasLargeText());
  }, []);
  return (
    <section className="box">
      <Title icon="palette">Apariencia</Title>
      <Switch
        label="Letra grande"
        note="Agranda todos los textos"
        checked={large}
        onChange={(value) => {
          pickLarge(value);
          setLargeText(value);
        }}
      />
      <Choice
        label="Colores"
        layout="grid"
        value={theme}
        onChange={(value) => {
          pickTheme(value as Theme);
          setTheme(value as Theme);
        }}
        options={[
          { value: "dark", text: "Oscuro" },
          { value: "light", text: "Claro" },
          { value: "auto", text: "Auto" },
        ]}
      />
    </section>
  );
}

const SHARED: Record<Shared, string> = {
  sent: "Listo. Si lanza una oferta mientras estás cerca con la app abierta, te llegará.",
  vague:
    "Este equipo no da una ubicación exacta. Quedó activado: abre la app en tu celular para que funcione.",
  blocked:
    "Quedó activado, pero tu navegador tiene bloqueada la ubicación. Permítela en los ajustes del sitio.",
};

function Settings() {
  const { tell } = useFeedback();
  const { leave, refresh } = useSession();
  const { data, error, reload } = useLoad(() => api.get<Profile>("/me"));
  const [erasing, setErasing] = useState(false);
  const [shared, setShared] = useState<string | null>(null);
  const later = useRef<ReturnType<typeof setTimeout>>(undefined);
  const { busy, error: problem, run } = useAction();
  useEffect(() => () => clearTimeout(later.current), []);
  const near = (business: Business, granted: boolean) =>
    run(async () => {
      clearTimeout(later.current);
      const body = { tenant_id: business.tenant_id, granted, policy_version: POLICY_VERSION };
      await api.put("/me/consents/location", body);
      await reload();
      if (!granted) {
        setShared(null);
        await api.remove("/me/location");
        return tell(`${business.name} ya no sabrá si estás cerca`);
      }
      setShared(SHARED[await sharePosition()]);
      later.current = setTimeout(() => void sharePosition().catch(() => undefined), 6000);
    });
  const change = (business: Business, granted: boolean) =>
    run(async () => {
      const body = { tenant_id: business.tenant_id, granted, policy_version: POLICY_VERSION };
      await api.put("/me/consents/marketing", body);
      await reload();
      tell(
        granted
          ? `Recibirás promociones de ${business.name}`
          : `Ya no recibirás promociones de ${business.name}`,
      );
    });
  if (!data) return error ? <Alert>{error}</Alert> : <Loading />;
  return (
    <>
      <Cover icon="shield" title="Privacidad y ajustes" note={`Tu celular: ${data.phone}`} />
      <Alert>{problem}</Alert>
      <div className="columns">
        {data.businesses.length > 0 && (
          <section className="box">
            <Title icon="megaphone">Recibir promociones</Title>
            <p className="soft">
              Como máximo dos por semana de cada negocio. Apagarlas no quita sellos.
            </p>
            {data.businesses.map((item) => (
              <div key={item.tenant_id} className="permits">
                <Switch
                  label={item.name}
                  checked={item.marketing}
                  disabled={busy}
                  onChange={(value) => void change(item, value)}
                />
                {item.marketing && (
                  <Switch
                    label="También cuando esté cerca"
                    note={`${item.name} sabrá cuántos clientes hay a menos de 300 metros, no quiénes son`}
                    checked={item.location}
                    disabled={busy}
                    onChange={(value) => void near(item, value)}
                  />
                )}
              </div>
            ))}
            <p className="soft" role="status">
              {shared}
            </p>
          </section>
        )}
        <div className="stack groups">
          <Look />
          <section className="box">
            <Title icon="shield">Tu sesión y tus datos</Title>
            <Link href="/privacidad">Cómo usamos tus datos</Link>
            <Button tone="plain" busy={busy} onClick={() => void run(leave)}>
              Cerrar sesión
            </Button>
            <Button tone="danger" onClick={() => setErasing(true)}>
              Borrar mis datos
            </Button>
          </section>
        </div>
      </div>
      {erasing && (
        <Sheet icon="trash" title="Borrar mis datos" onClose={() => setErasing(false)}>
          <Erase onDone={() => void refresh()} />
        </Sheet>
      )}
    </>
  );
}

export default function Page() {
  return (
    <Private>
      <Settings />
    </Private>
  );
}
