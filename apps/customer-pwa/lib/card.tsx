"use client";
import {
  Alert,
  Button,
  type CardData,
  Cover,
  Empty,
  Field,
  Form,
  Loading,
  MiniCard,
  missingFor,
  newKey,
  nextGoal,
  Notice,
  type Reward,
  Select,
  Sheet,
  StampCard,
  TokenQr,
  useAction,
  useFeedback,
  usePolling,
  useLoad,
} from "@fidelizacion/ui";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { api, type Profile } from "./api";
import { currentBusiness, setCurrentBusiness } from "./preferences";

interface Home {
  profile: Profile | null;
  cards: CardData[] | null;
}

interface Option {
  agreement_id: string;
  issuer_id: string;
  receiver_name: string;
  cents_per_point: number;
}

interface Qr {
  token: string;
  expires_at: string;
}

type Open =
  { view: "cards" } | { view: "reward"; reward: Reward } | { view: "network"; card: CardData };

function Exchange({ card, options }: { card: CardData; options: Option[] }) {
  const [agreement, setAgreement] = useState(options[0]?.agreement_id ?? "");
  const [points, setPoints] = useState("");
  const [ready, setReady] = useState(false);
  const { error, setError } = useAction();
  const show = () => {
    const amount = Number(points);
    if (Number.isInteger(amount) && amount > 0 && amount <= card.balance) setReady(true);
    else setError(`Elige una cantidad entre 1 y ${card.balance}.`);
  };
  if (ready)
    return (
      <TokenQr
        label="QR para usar tus puntos en otro negocio"
        issue={() =>
          api.post<Qr>("/me/network-tokens", {
            agreement_id: agreement,
            account_id: card.account_id,
            points: Number(points),
          })
        }
      />
    );
  return (
    <Form onSubmit={show}>
      <Select
        label="Negocio"
        value={agreement}
        onChange={setAgreement}
        options={options.map((item) => [item.agreement_id, item.receiver_name] as const)}
      />
      <Field
        label="Cuántos usar"
        inputMode="numeric"
        required
        value={points}
        onChange={(event) => setPoints(event.target.value)}
      />
      <Alert>{error}</Alert>
      <Button type="submit">Mostrar QR</Button>
    </Form>
  );
}

export function Cards({ only, onPay }: { only?: string; onPay?: () => void }) {
  const full = useRef<{ home: Home; until: number } | null>(null);
  const { data, error, reload } = useLoad(async () => {
    const known = full.current;
    if (known?.home.profile && Date.now() < known.until)
      return { ...known.home, cards: await api.get<CardData[]>("/me/cards") };
    const home = await api.get<Home>("/home");
    const near = home.profile?.businesses.some((item) => item.marketing && item.location);
    full.current = { home, until: Date.now() + (near ? 20_000 : 60_000) };
    return home;
  });
  const network = useLoad(() => api.get<Option[]>("/me/network").catch(() => []));
  const { tell } = useFeedback();
  const [open, setOpen] = useState<Open | null>(null);
  const [version, setVersion] = useState(newKey);
  const [chosen, setChosen] = useState<string | null>(null);
  const [grown, setGrown] = useState<{ id: string; previous: number } | null>(null);
  const seen = useRef(new Map<string, number>());
  usePolling(reload, open ? 4_000 : 10_000);
  useEffect(() => setChosen(only ?? currentBusiness()), [only]);
  const cards = data?.cards;
  useEffect(() => {
    for (const card of cards ?? []) {
      const last = seen.current.get(card.account_id);
      if (last !== undefined && card.balance > last) {
        setGrown({ id: card.account_id, previous: last });
        navigator.vibrate?.(30);
        if (card.kind === "STAMPS") {
          const added = card.balance - last;
          tell(added === 1 ? "Sumaste un sello" : `Sumaste ${added} sellos`);
        }
      }
      seen.current.set(card.account_id, card.balance);
    }
  }, [cards, tell]);
  const close = () => {
    setOpen(null);
    setVersion(newKey());
    void reload();
  };
  if (!data) return error ? <Alert>{error}</Alert> : <Loading />;
  const { profile } = data;
  if (!profile || !cards)
    return (
      <>
        <Alert>No pudimos traer tus tarjetas. Tus sellos siguen guardados.</Alert>
        <Button onClick={() => void reload()}>Volver a intentar</Button>
      </>
    );
  const business = (tenant: string) => profile.businesses.find((item) => item.tenant_id === tenant);
  const nameOf = (tenant: string) => business(tenant)?.name ?? "Negocio";
  const pending = profile.businesses.filter(
    (item) => !cards.some((card) => card.tenant_id === item.tenant_id),
  );
  const shops = [...cards.map((card) => card.tenant_id), ...pending.map((item) => item.tenant_id)];
  const tenant = only ?? shops.find((item) => item === chosen) ?? shops[0];
  const main = cards.find((card) => card.tenant_id === tenant);
  const pick = (next: string) => {
    setChosen(next);
    setCurrentBusiness(next);
    setOpen(null);
  };
  const ready = main?.rewards.filter((reward) => reward.available) ?? [];
  const complete = main !== undefined && ready.length > 0 && missingFor(main) === 0;
  const best = complete ? nextGoal(main) : undefined;
  const options = (network.data ?? []).filter((item) => item.issuer_id === main?.tenant_id);
  return (
    <>
      <Cover icon="card" title="Mi tarjeta" />
      <div className="single stack">
        {main && (
          <StampCard
            card={main}
            business={nameOf(main.tenant_id)}
            category={business(main.tenant_id)?.category}
            previous={grown?.id === main.account_id ? grown.previous : undefined}
          />
        )}
        {!main && tenant && (
          <Notice icon="star" title={nameOf(tenant)}>
            <p>Aún no tienes sellos aquí. El primero llega con tu próxima compra.</p>
          </Notice>
        )}
        {!tenant && (
          <Empty icon="qr" title="Crea tu primera tarjeta">
            <p>Escanea con tu cámara el QR que está en la caja del negocio.</p>
          </Empty>
        )}
        {best && (
          <Button onClick={() => setOpen({ view: "reward", reward: best })}>
            Canjear {best.name}
          </Button>
        )}
        {tenant && onPay && (
          <Button tone={best ? "plain" : "main"} onClick={onPay}>
            Estoy pagando
          </Button>
        )}
        {tenant && !onPay && (
          <Link className={`button ${best ? "plain" : "main"}`} href={`/pagar/${tenant}`}>
            Estoy pagando
          </Link>
        )}
        {ready
          .filter((reward) => reward !== best)
          .map((reward) => (
            <Button
              key={reward.id}
              tone="plain"
              onClick={() => setOpen({ view: "reward", reward })}
            >
              Canjear {reward.name}
            </Button>
          ))}
        {main && options.length > 0 && main.balance > 0 && (
          <Button tone="text" onClick={() => setOpen({ view: "network", card: main })}>
            Usar en otro negocio
          </Button>
        )}
        {!only && shops.length > 1 && (
          <Button tone="text" onClick={() => setOpen({ view: "cards" })}>
            Cambiar de tarjeta
          </Button>
        )}
      </div>
      {open && (
        <Sheet
          key={version}
          icon={open.view === "cards" ? "card" : open.view === "reward" ? "gift" : "link"}
          title={
            open.view === "cards"
              ? "Elige una tarjeta"
              : open.view === "reward"
                ? `Pide ${open.reward.name}`
                : "Usar en otro negocio"
          }
          onClose={close}
        >
          {open.view === "cards" && (
            <div className="stack">
              {cards.map((card) => (
                <MiniCard
                  key={card.account_id}
                  card={card}
                  business={nameOf(card.tenant_id)}
                  category={business(card.tenant_id)?.category}
                  onOpen={() => pick(card.tenant_id)}
                />
              ))}
              {pending.map((item) => (
                <Button key={item.tenant_id} tone="plain" onClick={() => pick(item.tenant_id)}>
                  {item.name}, sin sellos
                </Button>
              ))}
            </div>
          )}
          {open.view === "reward" && (
            <div className="stack">
              <p>
                Muestra este código al cajero. No se descuenta nada hasta que te entreguen el
                premio.
              </p>
              <TokenQr
                label={`QR para canjear ${open.reward.name}`}
                issue={() => api.post<Qr>("/me/redemption-tokens", { reward_id: open.reward.id })}
              />
            </div>
          )}
          {open.view === "network" && (
            <Exchange
              card={open.card}
              options={(network.data ?? []).filter(
                (item) => item.issuer_id === open.card.tenant_id,
              )}
            />
          )}
        </Sheet>
      )}
    </>
  );
}
