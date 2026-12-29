"use client";
import {
  Alert,
  Button,
  Field,
  Form,
  Loading,
  Mark,
  messageOf,
  money,
  newKey,
  OfflineBar,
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
import { PaymentRequests, Payments } from "@/lib/payments";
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

type Step =
  | { view: "scan"; message?: string }
  | { view: "done"; title: string; detail: string };

function Till({ onLeave }: { onLeave: () => void }) {
  const [step, setStep] = useState<Step>({ view: "scan" });
  const [tab, setTab] = useState<"scan" | "payments">("payments");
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
      go({ view: "scan", message: "Ese QR no es de un premio." });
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
              ["payments", "Pagos"],
              ["scan", "Entregar premio"],
            ]}
          />
        )}
        <Alert>{error}</Alert>
        <div className="counter">
          {(wide || tab === "scan") && (
            <section className="stack" aria-label="Entregar premio">
              {step.view === "scan" ? (
                <>
                  <Alert>{step.message}</Alert>
                  <Scanner key={turn} onRead={(value) => void read(value)} />
                </>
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
          {(wide || tab === "payments") && (
            <div className="stack">
              <PaymentRequests />
              <Payments cashier />
            </div>
          )}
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
