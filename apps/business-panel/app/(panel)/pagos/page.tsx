"use client";
import {
  Adder,
  Alert,
  Button,
  Cover,
  Field,
  Form,
  formatDateTime,
  optionsOf,
  Select,
  Switch,
  Tabs,
  Tag,
  Title,
  useAction,
  useFeedback,
  useLoad,
} from "@fidelizacion/ui";
import { useState } from "react";
import { api, type Branch } from "@/lib/api";
import { Payments } from "@/lib/payments";

interface Source {
  id: string;
  branch_id: string;
  kind: string;
  is_primary: boolean;
  last_seen_at: string | null;
}

const KINDS = [
  ["android", "Celular con la app de cobros"],
  ["notipagos", "NotiPagos"],
  ["culqi", "Culqi"],
] as const;

const GUIDES: Record<string, readonly string[]> = {
  android: [
    "Toca «Conectar» y te daremos una clave.",
    "Abre la app de cobros en el celular que recibe tus yapeos y escribe la clave.",
    "Dale permiso para leer los avisos de Yape y Plin.",
    "Haz un pago de prueba: aquí verás «Recibiendo pagos».",
  ],
  notipagos: [
    "Copia la clave secreta de tu cuenta de NotiPagos y pégala abajo.",
    "Toca «Conectar» y copia la dirección que aparece.",
    "En NotiPagos, pega esa dirección donde pide a dónde enviar los avisos de pago.",
    "Haz un pago de prueba: aquí verás «Recibiendo pagos».",
  ],
  culqi: [
    "Crea un webhook en tu panel de Culqi con usuario y contraseña.",
    "Escribe esos datos y tu llave privada abajo.",
    "Toca «Conectar» y copia la dirección que aparece.",
    "Pégala en el webhook de Culqi.",
  ],
};

const TABS = [
  ["received", "Recibidos"],
  ["sources", "Conexiones"],
] as const;

function Connect({
  sources,
  branches,
  onDone,
}: {
  sources: Source[];
  branches: Branch[];
  onDone: () => Promise<void>;
}) {
  const [kind, setKind] = useState("android");
  const [branch, setBranch] = useState(branches[0]?.id ?? "");
  const [secret, setSecret] = useState("");
  const [culqi, setCulqi] = useState({ user: "", password: "", api_key: "" });
  const [key, setKey] = useState<string | null>(null);
  const { busy, error, run } = useAction();
  const connect = () =>
    run(async () => {
      const value = kind === "android" ? null : kind === "culqi" ? JSON.stringify(culqi) : secret;
      const primary = !sources.some((item) => item.branch_id === branch);
      const body = { kind, branch_id: branch, secret: value, is_primary: primary };
      setKey((await api.post<{ key: string }>("/payment-sources", body)).key);
      setSecret("");
      setCulqi({ user: "", password: "", api_key: "" });
      await onDone();
    });
  if (key)
    return (
      <div role="status" className="stack">
        <p>
          {kind === "android"
            ? "Escribe esta clave en la app del celular que recibe los pagos:"
            : "Copia esta dirección en el panel del proveedor:"}
        </p>
        <p className="reveal">
          <code>
            {kind === "android" ? key : `${window.location.origin}/api/v1/webhooks/${kind}/${key}`}
          </code>
        </p>
        <p className="soft">Solo se muestra una vez. Cópiala antes de cerrar.</p>
      </div>
    );
  return (
    <Form onSubmit={connect}>
      <Select label="Vía" value={kind} onChange={setKind} options={KINDS} />
      <ol className="guide">
        {GUIDES[kind]?.map((step) => (
          <li key={step}>{step}</li>
        ))}
      </ol>
      {branches.length > 1 && (
        <Select
          label="Local"
          value={branch}
          onChange={setBranch}
          options={optionsOf(branches)}
        />
      )}
      {kind === "notipagos" && (
        <Field
          label="Clave secreta de NotiPagos"
          type="password"
          autoComplete="off"
          required
          value={secret}
          onChange={(event) => setSecret(event.target.value)}
        />
      )}
      {kind === "culqi" &&
        (
          [
            ["user", "Usuario del webhook"],
            ["password", "Contraseña del webhook"],
            ["api_key", "Llave privada"],
          ] as const
        ).map(([name, label]) => (
          <Field
            key={name}
            label={label}
            type="password"
            autoComplete="off"
            required
            value={culqi[name]}
            onChange={(event) => setCulqi({ ...culqi, [name]: event.target.value })}
          />
        ))}
      <Alert>{error}</Alert>
      <Button type="submit" busy={busy}>
        Conectar
      </Button>
    </Form>
  );
}

export default function Page() {
  const { ask } = useFeedback();
  const { data, error, reload } = useLoad(async () => {
    const [settings, sources, branches] = await Promise.all([
      api.get<{ stamp_without_scan: boolean }>("/payment-settings"),
      api.get<Source[]>("/payment-sources"),
      api.get<Branch[]>("/branches"),
    ]);
    return { settings, sources, branches };
  });
  const [picked, setPicked] = useState<string | null>(null);
  const { busy, error: problem, run } = useAction();
  const tab = picked ?? (data?.sources.length === 0 ? "sources" : "received");
  const remove = (id: string) =>
    run(async () => {
      const question = {
        title: "¿Desconectar esta vía?",
        detail: "Dejarán de llegar pagos por aquí.",
        action: "Desconectar",
        danger: true,
      };
      if (!(await ask(question))) return;
      await api.remove(`/payment-sources/${id}`);
      await reload();
    });
  const decide = (value: boolean) =>
    run(async () => {
      await api.put("/payment-settings", { stamp_without_scan: value });
      await reload();
    });
  return (
    <>
      <Cover icon="coins" title="Pagos" note="Lo que llega por Yape y Plin, y de dónde.">
        <Tabs label="Partes de pagos" value={tab} onChange={setPicked} options={TABS} />
      </Cover>
      <Alert>{error ?? problem}</Alert>
      {tab === "received" && <Payments />}
      {tab === "sources" && (
        <div className="split">
          <section className="box">
            <Title icon="wallet">De dónde llegan</Title>
            {data?.sources.length === 0 && (
              <p className="soft">
                Sin conexión, puedes sellar a mano desde la caja mientras tanto.
              </p>
            )}
            <ul className="lines">
              {data?.sources.map((item) => (
                <li key={item.id}>
                  <div>
                    <h3>{KINDS.find(([value]) => value === item.kind)?.[1] ?? item.kind}</h3>
                    <p className="soft">
                      {data.branches.find((found) => found.id === item.branch_id)?.name}
                      {item.is_primary ? "" : ". Respaldo: sus pagos se revisan a mano"}
                    </p>
                    <p>
                      <Tag tone={item.last_seen_at ? "ok" : "warn"}>
                        {item.last_seen_at ? "Recibiendo pagos" : "Esperando el primer pago"}
                      </Tag>
                    </p>
                    {item.last_seen_at && (
                      <p className="soft">Última señal: {formatDateTime(item.last_seen_at)}</p>
                    )}
                  </div>
                  <Button tone="text" disabled={busy} onClick={() => void remove(item.id)}>
                    Desconectar
                  </Button>
                </li>
              ))}
            </ul>
            {data && (
              <div className="row">
                <Adder label="Conectar" title="Conectar tus pagos" icon="link">
                  {() => (
                    <Connect
                      sources={data.sources}
                      branches={data.branches}
                      onDone={async () => {
                        setPicked("sources");
                        await reload();
                      }}
                    />
                  )}
                </Adder>
              </div>
            )}
          </section>
          <section className="box">
            <Title icon="star">Sellos automáticos</Title>
            <Switch
              label="Sumar sellos sin escanear"
              note="Sella cuando reconocemos al cliente por un pago que ya confirmaste antes"
              checked={data?.settings.stamp_without_scan ?? false}
              disabled={busy || !data}
              onChange={(value) => void decide(value)}
            />
          </section>
        </div>
      )}
    </>
  );
}
