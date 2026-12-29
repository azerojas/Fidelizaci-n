"use client";
import {
  Alert,
  Button,
  Choice,
  Field,
  Form,
  Loading,
  Mark,
  messageOf,
  money,
  newKey,
  OfflineBar,
  parseCents,
  qrKind,
  type Session,
  Tabs,
  ThemeButton,
  Title,
  useAction,
  useLoad,
  useWide,
} from "@fidelizacion/ui";
import Link from "next/link";
import { useRef, useState } from "react";
import { api } from "@/lib/api";
import { Payments } from "@/lib/payments";
import { Scanner } from "@/lib/scanner";

function Enroll({ onDone }: { onDone: () => void }) {
  const [code, setCode] = useState("");
  const { busy, error, run } = useAction();
  const pair = () =>
    run(async () => {
      await api.post("/auth/devices", { code: code.trim().toUpperCase() });
      onDone();
    });
  return (
    <Form onSubmit={pair}>
      <Field
        label="Código del equipo"
        hint="Lo crea el dueño en Equipo y cajas."
        autoComplete="off"
        autoCapitalize="characters"
        maxLength={16}
        required
        value={code}
        onChange={(event) => setCode(event.target.value)}
      />
      <Alert>{error}</Alert>
      <Button type="submit" busy={busy}>
        Autorizar este equipo
      </Button>
      <Button tone="text" onClick={onDone}>
        Ya está autorizado
      </Button>
    </Form>
  );
}

function CashierLogin({ onDone, onEnroll }: { onDone: () => void; onEnroll: () => void }) {
  const [first, setFirst] = useState(false);
  const [user, setUser] = useState("");
  const [pin, setPin] = useState("");
  const [code, setCode] = useState("");
  const { busy, error, run } = useAction();
  const enter = () =>
    run(async () => {
      const body = { login_code: user, pin };
      if (first) await api.post("/auth/cashier/activate", { ...body, code });
      else await api.post("/auth/cashier", body);
      onDone();
    });
  const digits = { inputMode: "numeric", autoComplete: "off", required: true } as const;
  return (
    <Form onSubmit={enter}>
      <Field
        label="Usuario"
        pattern="[0-9]{6}"
        maxLength={6}
        {...digits}
        value={user}
        onChange={(event) => setUser(event.target.value)}
      />
      {first && (
        <Field
          label="Código de activación"
          pattern="[0-9]{8}"
          maxLength={8}
          {...digits}
          value={code}
          onChange={(event) => setCode(event.target.value)}
        />
      )}
      <Field
        label={first ? "Crea un PIN de 6 dígitos" : "PIN"}
        type="password"
        pattern="[0-9]{6}"
        maxLength={6}
        {...digits}
        value={pin}
        onChange={(event) => setPin(event.target.value)}
      />
      <Alert>{error}</Alert>
      <Button type="submit" busy={busy}>
        Abrir caja
      </Button>
      <Button tone="text" onClick={() => setFirst(!first)}>
        {first ? "Ya tengo PIN" : "Es mi primera vez"}
      </Button>
      <Button tone="text" onClick={onEnroll}>
        Autorizar este equipo
      </Button>
      <Link href="/entrar">Soy el dueño</Link>
    </Form>
  );
}

const REASONS = [
  { value: "Pago en efectivo", text: "Pagó en efectivo" },
  { value: "El pago no se detectó", text: "El pago no se detectó" },
  { value: "Cortesía", text: "Cortesía" },
  { value: "otro", text: "Otro motivo" },
] as const;

type Step =
  | { view: "scan"; message?: string }
  | { view: "stamp"; token: string; key: string }
  | { view: "done"; title: string; detail: string };

function Stamp({
  token,
  idempotency,
  onDone,
}: {
  token: string;
  idempotency: string;
  onDone: (step: Step) => void;
}) {
  const [amount, setAmount] = useState("");
  const [reason, setReason] = useState("Pago en efectivo");
  const [other, setOther] = useState(false);
  const { busy, error, run, setError } = useAction();
  const save = () => {
    if (!reason.trim()) return setError("Escribe por qué das el sello a mano.");
    const amount_cents = amount ? parseCents(amount) : null;
    if (amount && !amount_cents) return setError("Escribe el monto en soles, por ejemplo 12.50.");
    void run(async () => {
      const result = await api.post<{ units: number; balance: number }>(
        "/stamps/manual",
        { card_token: token, amount_cents, reason },
        idempotency,
      );
      onDone({
        view: "done",
        title: "Sellado",
        detail: `Sumó ${result.units}. Ahora tiene ${result.balance}.`,
      });
    });
  };
  return (
    <Form onSubmit={save}>
      <Title icon="star">Sellar tarjeta</Title>
      <Choice
        label="¿Por qué lo das a mano?"
        value={other ? "otro" : reason}
        onChange={(value) => {
          setOther(value === "otro");
          setReason(value === "otro" ? "" : value);
        }}
        options={REASONS}
      />
      {other && (
        <Field
          label="Motivo"
          minLength={3}
          maxLength={200}
          required
          autoFocus
          value={reason}
          onChange={(event) => setReason(event.target.value)}
        />
      )}
      <Field
        label="Monto en soles"
        hint="Opcional, salvo que tu tarjeta premie según lo gastado."
        inputMode="decimal"
        autoComplete="off"
        value={amount}
        onChange={(event) => setAmount(event.target.value)}
      />
      <Alert>{error}</Alert>
      <Button type="submit" busy={busy}>
        Sellar
      </Button>
      <Button tone="text" onClick={() => onDone({ view: "scan" })}>
        Volver a escanear
      </Button>
    </Form>
  );
}

function Till({ onLeave }: { onLeave: () => void }) {
  const [step, setStep] = useState<Step>({ view: "scan" });
  const [tab, setTab] = useState<"scan" | "payments">("scan");
  const wide = useWide();
  const [turn, setTurn] = useState(0);
  const reading = useRef(false);
  const { busy, error, run } = useAction();
  const go = (next: Step) => {
    setStep(next);
    setTurn((value) => value + 1);
  };
  const read = async (token: string) => {
    if (reading.current) return;
    reading.current = true;
    try {
      const kind = qrKind(token);
      if (kind === "card") return go({ view: "stamp", token, key: newKey() });
      if (kind === "redemption") {
        const body = { redemption_token: token };
        const done = await api.post<{ reward_name: string; balance: number }>(
          "/redemptions",
          body,
          newKey(),
        );
        return go({
          view: "done",
          title: `Entrega: ${done.reward_name}`,
          detail: `Canje registrado. Le quedan ${done.balance}.`,
        });
      }
      if (kind === "network") {
        const done = await api.post<{ value_cents: number; issuer_name: string }>(
          "/network/redemptions",
          { network_token: token },
          newKey(),
        );
        return go({
          view: "done",
          title: `Descuenta ${money(done.value_cents)}`,
          detail: `Lo pagará ${done.issuer_name} al liquidar.`,
        });
      }
      go({ view: "scan", message: "Ese QR no es de una tarjeta de cliente." });
    } catch (problem) {
      go({ view: "scan", message: messageOf(problem) });
    } finally {
      reading.current = false;
    }
  };
  return (
    <>
      <OfflineBar />
      <main className="center till">
        <div className="between">
          <Title level={1} icon="till">
            Caja
          </Title>
          <Button
            tone="text"
            disabled={busy}
            onClick={() =>
              void run(async () => {
                await api.logout();
                onLeave();
              })
            }
          >
            Cerrar caja
          </Button>
        </div>
        {!wide && (
          <Tabs
            label="Partes de la caja"
            value={tab}
            onChange={(value) => setTab(value as typeof tab)}
            options={[
              ["scan", "Escanear"],
              ["payments", "Pagos por revisar"],
            ]}
          />
        )}
        <Alert>{error}</Alert>
        <div className="counter">
          {(wide || tab === "scan") && (
            <section className="stack" aria-label="Escanear">
              {step.view === "scan" ? (
                <>
                  <Alert>{step.message}</Alert>
                  <Scanner key={turn} onRead={(value) => void read(value)} />
                </>
              ) : step.view === "stamp" ? (
                <Stamp token={step.token} idempotency={step.key} onDone={go} />
              ) : (
                <div className="result" role="status">
                  <Mark />
                  <h2>{step.title}</h2>
                  <p>{step.detail}</p>
                  <Button onClick={() => go({ view: "scan" })}>Siguiente cliente</Button>
                </div>
              )}
            </section>
          )}
          {(wide || tab === "payments") && <Payments cashier />}
        </div>
        <ThemeButton className="button text" />
      </main>
    </>
  );
}

export default function Page() {
  const { data, error, reload } = useLoad(async (): Promise<{ session: Session | null }> => ({
    session: await api.session(),
  }));
  const [enrolling, setEnrolling] = useState(false);
  if (error || !data)
    return <main className="center">{error ? <Alert>{error}</Alert> : <Loading />}</main>;
  if (data.session?.role === "cashier") return <Till onLeave={() => void reload()} />;
  if (data.session)
    return (
      <main className="center">
        <Title level={1} icon="lock">
          Hay otra sesión abierta
        </Title>
        <p>Cierra la sesión del panel para usar este equipo como caja.</p>
        <Button onClick={() => void api.logout().then(reload)}>Cerrar sesión del panel</Button>
        <Link href="/">Volver al panel</Link>
      </main>
    );
  return (
    <main className="center gate">
      <Title level={1} icon="till">
        Caja
      </Title>
      {enrolling ? (
        <Enroll onDone={() => setEnrolling(false)} />
      ) : (
        <CashierLogin onDone={() => void reload()} onEnroll={() => setEnrolling(true)} />
      )}
    </main>
  );
}
