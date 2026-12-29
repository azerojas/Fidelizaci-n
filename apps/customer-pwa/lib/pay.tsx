"use client";
import {
  Alert,
  Button,
  type CardData,
  Countdown,
  Form,
  Mark,
  missingFor,
  money,
  MoneyField,
  newKey,
  nextGoal,
  Notice,
  optionsOf,
  parseCents,
  Select,
  shortId,
  StampCard,
  Status,
  StepTitle,
  Title,
  useAction,
  useInterval,
  useLoad,
  usePolling,
} from "@fidelizacion/ui";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { api, type Branch } from "./api";
import { setCurrentBusiness } from "./preferences";
import { Rate } from "./rate";
import { useSession } from "./session";

interface Intent {
  id: string;
  amount_cents: number;
  status: "OPEN" | "MATCHED" | "EXPIRED" | "CANCELLED";
  expires_at: string;
  cash: boolean;
}

interface Shop {
  tenant_id: string;
  name: string;
  category: string;
}

interface Waiting {
  id: string;
  before: number;
}

const slotName = (tenant: string) => `fid-pay-${tenant}`;

function saved(tenant: string): Waiting | null {
  try {
    return JSON.parse(sessionStorage.getItem(slotName(tenant)) ?? "null") as Waiting | null;
  } catch {
    return null;
  }
}

export const isPaying = (tenant: string) => saved(tenant) !== null;

function save(tenant: string, value: Waiting | null) {
  try {
    if (value) sessionStorage.setItem(slotName(tenant), JSON.stringify(value));
    else sessionStorage.removeItem(slotName(tenant));
  } catch {
    return;
  }
}

const cardOf = async (tenant: string) =>
  (await api.get<CardData[]>("/me/cards")).find((item) => item.tenant_id === tenant) ?? null;

function Received({ shop, amount, before }: { shop: Shop; amount: number; before: number }) {
  const { data: card, reload } = useLoad(() => cardOf(shop.tenant_id));
  const [tries, setTries] = useState(0);
  const stamped = card !== null && card.balance > before;
  usePolling(
    () => {
      setTries(tries + 1);
      return reload();
    },
    stamped || tries >= 12 ? null : 1500,
  );
  useEffect(() => {
    if (stamped) navigator.vibrate?.(30);
  }, [stamped]);
  const complete = stamped && nextGoal(card) !== undefined && missingFor(card) === 0;
  const added = stamped ? card.balance - before : 0;
  const gained =
    card?.kind !== "STAMPS"
      ? "Ya sumaste por tu compra"
      : added === 1
        ? "Sumaste un sello"
        : `Sumaste ${added} sellos`;
  return (
    <div className="stack">
      {stamped ? (
        <>
          <StepTitle key="sello">{complete ? "Completaste tu tarjeta" : gained}</StepTitle>
          <StampCard card={card} business={shop.name} category={shop.category} previous={before} />
        </>
      ) : (
        <>
          <StepTitle key="pago">Pago recibido</StepTitle>
          <Mark />
          <p role="status">
            {shop.name} recibió {money(amount)}.{" "}
            {tries < 12
              ? "Estamos poniendo tu sello…"
              : "Si tu compra suma, el sello aparecerá en tu tarjeta. Si no lo ves, avisa en caja."}
          </p>
        </>
      )}
      <Link className="button main" href="/">
        Ver mi tarjeta
      </Link>
      {stamped && <Rate tenant={shop.tenant_id} business={shop.name} />}
    </div>
  );
}

export function Pay({ business, branches }: { business: Shop; branches: Branch[] }) {
  const { session } = useSession();
  const tenant = business.tenant_id;
  const [branchId, setBranchId] = useState(branches[0]?.id ?? "");
  const [amount, setAmount] = useState("");
  const [intent, setIntent] = useState<Intent | null>(null);
  const [before, setBefore] = useState(0);
  const [claimed, setClaimed] = useState<boolean | null>(null);
  const [, redraw] = useState(0);
  const key = useRef(newKey());
  const lastCash = useRef(false);
  const { busy, error, run, setError } = useAction();
  const branch = branches.find((item) => item.id === branchId);
  const expired =
    intent !== null &&
    (intent.status === "EXPIRED" ||
      (intent.status === "OPEN" && Date.parse(intent.expires_at) < Date.now()));
  const waiting = intent?.status === "OPEN" && !expired;

  useEffect(() => {
    setCurrentBusiness(tenant);
    const open = saved(tenant);
    if (!open) return;
    void api
      .get<Intent>(`/me/payment-intents/${open.id}`)
      .then((found) => {
        setBefore(open.before);
        if (found.status !== "EXPIRED") setIntent(found);
        if (found.status !== "OPEN") save(tenant, null);
      })
      .catch(() => undefined);
  }, [tenant]);

  useInterval(() => redraw((value) => value + 1), waiting ? 2500 : null);
  usePolling(
    () =>
      intent &&
      api
        .get<Intent>(`/me/payment-intents/${intent.id}`)
        .then((found) => {
          setIntent((current) => (current?.id === found.id ? found : current));
          if (found.status !== "OPEN") save(tenant, null);
        })
        .catch(() => undefined),
    waiting ? 2500 : null,
  );

  const send = (cash: boolean) => {
    if (cash !== lastCash.current) key.current = newKey();
    lastCash.current = cash;
    start(cash);
  };
  const change = (value: string) => {
    setAmount(value);
    setClaimed(null);
    key.current = newKey();
  };
  const withAmount = (operation: (cents: number, token: string) => Promise<void>) => {
    const cents = parseCents(amount);
    if (!cents) setError("Escribe el monto en soles, por ejemplo 12.50.");
    else if (branch) void run(() => operation(cents, branch.branch_token));
  };
  const start = (cash: boolean) =>
    withAmount(async (amount_cents, branch_token) => {
      const balance = (await cardOf(tenant))?.balance ?? 0;
      const body = { branch_token, amount_cents, cash };
      const created = await api.post<Intent>("/me/payment-intents", body, key.current);
      key.current = newKey();
      setBefore(balance);
      save(tenant, { id: created.id, before: balance });
      setIntent(created);
    });
  const claim = () =>
    withAmount(async (amount_cents, branch_token) => {
      const body = { branch_token, amount_cents };
      setClaimed((await api.post<{ found: boolean }>("/me/payment-claims", body)).found);
    });
  const restart = () => {
    save(tenant, null);
    setIntent(null);
  };

  if (intent?.status === "MATCHED")
    return <Received shop={business} amount={intent.amount_cents} before={before} />;
  if (waiting && intent.cash)
    return (
      <div className="stack">
        <StepTitle key={intent.id}>Paga {money(intent.amount_cents)} en caja</StepTitle>
        <p>
          Dile a la caja de <strong>{business.name}</strong> que eres el cliente{" "}
          <strong>{session && shortId(session.id)}</strong>. Cuando apruebe tu pago, tu sello
          aparece solo.
        </p>
        <Notice icon="clock" title="Esperando a la caja">
          <p>
            Te esperamos <Countdown until={intent.expires_at} />
          </p>
        </Notice>
        <Button tone="text" onClick={restart}>
          Cambiar el monto
        </Button>
      </div>
    );
  if (waiting && intent)
    return (
      <div className="stack">
        <StepTitle key={intent.id}>Yapea {money(intent.amount_cents)} exactos</StepTitle>
        <p>
          Abre Yape o Plin y paga a <strong>{business.name}</strong>. Vuelve aquí para ver
          tu sello.
        </p>
        <Notice icon="clock" title="Esperando tu pago">
          <p>
            Te esperamos <Countdown until={intent.expires_at} />
          </p>
        </Notice>
        {session && (
          <Notice icon="star" tone="warn" title="Avisa en caja">
            <p>
              Si tu sello no aparece solo, dile a la caja que eres el cliente{" "}
              <strong>{shortId(session.id)}</strong> para que confirme tu pago.
            </p>
          </Notice>
        )}
        <Button tone="text" onClick={restart}>
          Cambiar el monto
        </Button>
      </div>
    );
  return (
    <Form onSubmit={() => send(false)}>
      <Title level={1} icon="coins">
        ¿Cuánto vas a pagar?
      </Title>
      <p>
        En <strong>{business.name}</strong>
      </p>
      {intent?.status === "CANCELLED" && (
        <Alert>La caja no aprobó ese pago. Revisa el monto con ella y vuelve a avisar.</Alert>
      )}
      {expired && (
        <Alert>
          {intent.cash
            ? "Se acabó el tiempo y la caja no aprobó el pago. Vuelve a avisar cuando estés en caja."
            : "Se acabó el tiempo y no vimos el pago. Si ya pagaste, vuelve a avisar con el mismo monto y pide a la caja que lo confirme."}
        </Alert>
      )}
      {branches.length > 1 && (
        <Select
          label="Local"
          value={branchId}
          onChange={(value) => {
            setBranchId(value);
            key.current = newKey();
          }}
          options={optionsOf(branches)}
        />
      )}
      <MoneyField
        label="Monto en soles"
        hint="Escribe el monto exacto de tu compra."
        value={amount}
        onChange={change}
      />
      <Alert>{error}</Alert>
      {claimed !== null && (
        <Status>
          {claimed
            ? "Encontramos tu pago. El negocio lo confirmará y te llegará el sello."
            : "Todavía no vemos ese pago. Toca «Pagar con Yape o Plin» sin volver a pagar y muestra tu constancia en caja para que lo confirme."}
        </Status>
      )}
      <Button type="submit" busy={busy}>
        Pagar con Yape o Plin
      </Button>
      <Button tone="plain" disabled={busy} onClick={() => send(true)}>
        Pagué en efectivo
      </Button>
      <Button tone="text" disabled={busy} onClick={claim}>
        Ya yapeé y no llegó mi sello
      </Button>
    </Form>
  );
}
