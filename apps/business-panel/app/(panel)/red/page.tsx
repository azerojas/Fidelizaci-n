"use client";
import {
  Adder,
  Alert,
  Button,
  Cover,
  DataTable,
  Empty,
  Field,
  Form,
  Loading,
  money,
  newKey,
  parseCents,
  Tag,
  Title,
  useAction,
  useFeedback,
  useLoad,
} from "@fidelizacion/ui";
import { useRef, useState } from "react";
import { api } from "@/lib/api";
import { usePanel } from "@/lib/panel";

interface Agreement {
  id: string;
  issuer_id: string;
  receiver_id: string;
  issuer_name: string;
  receiver_name: string | null;
  cents_per_point: number;
  exposure_limit_cents: number;
  version: number;
  status: "PROPOSED" | "ACTIVE" | "SUSPENDED";
  outstanding_cents: number;
}

const STATUS = { PROPOSED: "Por aceptar", ACTIVE: "Activo", SUSPENDED: "Suspendido" };
const TONES: Record<string, string> = { PROPOSED: "warn", ACTIVE: "ok" };
const TERMS = "2026-12-borrador";

function NewAgreement({ onDone }: { onDone: () => Promise<void> }) {
  const { business } = usePanel();
  const [form, setForm] = useState({ receiver: "", value: "", limit: "" });
  const key = useRef(newKey());
  const { busy, error, run, setError } = useAction();
  const propose = () => {
    const cents = parseCents(form.value);
    const limit = parseCents(form.limit);
    if (!cents || !limit) return setError("Escribe los montos en soles, como 0.50.");
    const body = {
      receiver_id: form.receiver.trim(),
      issuer_name: business.name,
      cents_per_point: cents,
      exposure_limit_cents: limit,
      terms_version: TERMS,
    };
    void run(async () => {
      await api.post("/network/agreements", body, key.current);
      await onDone();
    });
  };
  return (
    <Form className="fields" onSubmit={propose}>
      <div>
        <Field
          label="Clave del otro negocio"
          icon="lock"
          autoComplete="off"
          required
          value={form.receiver}
          onChange={(event) => setForm({ ...form, receiver: event.target.value })}
        />
      </div>
      <Field
        label="Valor de cada punto en soles"
        unit="S/"
        inputMode="decimal"
        required
        value={form.value}
        onChange={(event) => setForm({ ...form, value: event.target.value })}
      />
      <Field
        label="Máximo por liquidar en soles"
        unit="S/"
        inputMode="decimal"
        required
        value={form.limit}
        onChange={(event) => setForm({ ...form, limit: event.target.value })}
      />
      <Alert>{error}</Alert>
      <Button type="submit" busy={busy}>
        Proponer
      </Button>
    </Form>
  );
}

export default function Page() {
  const { ask, tell } = useFeedback();
  const { session, business } = usePanel();
  const { data, error, reload } = useLoad(() => api.get<Agreement[]>("/network/agreements"));
  const { busy, error: problem, run } = useAction();
  const receives = (item: Agreement) => item.receiver_id === session.tenant_id;
  const copy = () =>
    run(async () => {
      await navigator.clipboard.writeText(session.tenant_id ?? "");
      tell("Clave copiada");
    });
  const act = (path: string, body?: unknown, title?: string, action = "Confirmar") =>
    run(async () => {
      if (title && !(await ask({ title, action }))) return;
      await api.post(`/network/agreements/${path}`, body, newKey());
      await reload();
    });
  return (
    <>
      <Cover
        icon="link"
        title="Red de negocios"
        note="Tus clientes usan aquí sus puntos de otro negocio, o los tuyos allá."
      />
      <Alert>{error ?? problem}</Alert>
      <section className="box">
        <Title icon="lock">Tu clave</Title>
        <p>Dásela a otro negocio para que te proponga un acuerdo.</p>
        <div className="row">
          <code className="reveal">{session.tenant_id}</code>
          <Button tone="plain" onClick={() => void copy()}>
            Copiar clave
          </Button>
        </div>
      </section>
      <section className="sheet-block manage">
        <Title icon="people">Acuerdos</Title>
        {data && (
          <Adder label="Proponer un acuerdo" title="Nuevo acuerdo" icon="link" wide>
            {(close) => (
              <NewAgreement
                onDone={async () => {
                  close();
                  await reload();
                }}
              />
            )}
          </Adder>
        )}
        {!data && !error && <Loading />}
        {data?.length === 0 && (
          <Empty icon="link" title="Todavía no tienes acuerdos">
            <p>Pide la clave a un negocio vecino y propónle el primero.</p>
          </Empty>
        )}
        {data && data.length > 0 && (
          <DataTable
            label="Acuerdos con otros negocios"
            rows={data}
            rowKey={(item) => item.id}
            columns={[
              {
                title: "Negocio",
                kind: "lead",
                cell: (item) =>
                  receives(item) ? item.issuer_name : (item.receiver_name ?? "Negocio invitado"),
              },
              {
                title: "Estado",
                cell: (item) => (
                  <Tag tone={TONES[item.status]}>{STATUS[item.status]}</Tag>
                ),
              },
              {
                title: "Valor del punto",
                kind: "number",
                cell: (item) => money(item.cents_per_point),
              },
              {
                title: "Máximo sin liquidar",
                kind: "number",
                cell: (item) => money(item.exposure_limit_cents),
              },
              {
                title: "Cuenta",
                cell: (item) =>
                  item.outstanding_cents === 0
                    ? "Al día"
                    : `${receives(item) ? "Te debe" : "Le debes"} ${money(Math.abs(item.outstanding_cents))}`,
              },
              {
                title: "Acciones",
                kind: "action",
                cell: (item) => (
                  <div className="row">
                    {receives(item) && item.status === "PROPOSED" && (
                      <Button
                        disabled={busy}
                        onClick={() =>
                          void act(`${item.id}/accept`, {
                            version: item.version,
                            name: business.name,
                          })
                        }
                      >
                        Aceptar
                      </Button>
                    )}
                    {receives(item) && item.outstanding_cents !== 0 && (
                      <Button
                        disabled={busy}
                        onClick={() =>
                          void act(
                            `${item.id}/settlements`,
                            { amount_cents: Math.abs(item.outstanding_cents) },
                            `¿Ya recibiste ${money(Math.abs(item.outstanding_cents))}?`,
                            "Sí, ya me pagó",
                          )
                        }
                      >
                        Ya me pagó
                      </Button>
                    )}
                    {item.status !== "SUSPENDED" && (
                      <Button
                        tone="text"
                        disabled={busy}
                        onClick={() =>
                          void act(
                            `${item.id}/suspend`,
                            undefined,
                            "¿Suspender este acuerdo?",
                            "Suspender acuerdo",
                          )
                        }
                      >
                        Suspender
                      </Button>
                    )}
                  </div>
                ),
              },
            ]}
          />
        )}
      </section>
    </>
  );
}
