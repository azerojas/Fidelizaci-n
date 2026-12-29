"use client";
import {
  Alert,
  balanceText,
  Button,
  capital,
  type CardData,
  Cover,
  Empty,
  Field,
  Form,
  formatDateTime,
  Icon,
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
  Title,
  TokenQr,
  useAction,
  useFeedback,
  usePolling,
  useLoad,
} from "@fidelizacion/ui";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { api, type Booking, type Notice as Message, type Profile } from "@/lib/api";
import { currentBusiness, setCurrentBusiness } from "@/lib/preferences";
import { Rate } from "@/lib/rate";
import { Private } from "@/lib/shell";

interface Home {
  profile: Profile | null;
  cards: CardData[] | null;
  bookings: Booking[] | null;
  notices: Message[] | null;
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
  { view: "card" } | { view: "reward"; reward: Reward } | { view: "network"; card: CardData };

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

function Cards() {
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
  const top = useRef<HTMLHeadingElement>(null);
  usePolling(reload, open ? 4_000 : 10_000);
  useEffect(() => setChosen(currentBusiness()), []);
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
  const main = cards.find((card) => card.tenant_id === chosen) ?? cards[0];
  const others = cards.filter((card) => card !== main);
  const pending = profile.businesses.filter(
    (item) => !cards.some((card) => card.tenant_id === item.tenant_id),
  );
  const ready = main?.rewards.filter((reward) => reward.available) ?? [];
  const complete = main !== undefined && ready.length > 0 && missingFor(main) === 0;
  const best = complete ? nextGoal(main) : undefined;
  const options = (network.data ?? []).filter((item) => item.issuer_id === main?.tenant_id);
  const offer = data.notices?.find(
    (item) =>
      item.kind === "PROMOTION" &&
      !item.read_at &&
      Date.now() - Date.parse(item.created_at) < 86_400_000,
  );
  const prizes = [...(main?.rewards ?? [])].sort((a, b) => a.cost - b.cost);
  const next = data.bookings
    ?.filter((item) => ["PENDING_PAYMENT", "CONFIRMED"].includes(item.status))
    .filter((item) => Date.parse(item.starts_at) > Date.now())
    .sort((a, b) => a.starts_at.localeCompare(b.starts_at))[0];
  return (
    <>
      <Cover
        icon="card"
        title="Mis tarjetas"
        titleRef={top}
        action={
          <Button tone="plain" onClick={() => setOpen({ view: "card" })}>
            <Icon name="qr" />
            Mi QR
          </Button>
        }
      />
      <div className="columns">
        {main && (
          <section className="stack" aria-label="Tu tarjeta">
            <StampCard
              card={main}
              business={nameOf(main.tenant_id)}
              category={business(main.tenant_id)?.category}
              previous={grown?.id === main.account_id ? grown.previous : undefined}
            />
            {best && (
              <Button onClick={() => setOpen({ view: "reward", reward: best })}>
                Canjear {best.name}
              </Button>
            )}
            <Link className={`button ${best ? "plain" : "main"}`} href={`/pagar/${main.tenant_id}`}>
              Estoy pagando
            </Link>
            {ready
              .filter((reward) => reward !== best)
              .map((reward) => (
                <Notice
                  key={reward.id}
                  icon="gift"
                  tone="ok"
                  title={`Ya puedes pedir ${reward.name}`}
                >
                  <p>Usa {balanceText(main.kind, reward.cost)} de tu tarjeta, o sigue juntando.</p>
                  <Button tone="plain" onClick={() => setOpen({ view: "reward", reward })}>
                    Canjear {reward.name}
                  </Button>
                </Notice>
              ))}
            {options.length > 0 && main.balance > 0 && (
              <Button tone="text" onClick={() => setOpen({ view: "network", card: main })}>
                Usar en otro negocio
              </Button>
            )}
          </section>
        )}
        <div className="stack">
          {offer && (
            <Notice icon="megaphone" tone="warn" title={offer.title}>
              <p>{offer.body}</p>
              <p className="soft">{nameOf(offer.tenant_id)}</p>
              <Link className="button plain" href="/avisos">
                Ver mis avisos
              </Link>
            </Notice>
          )}
          {next && (
            <Notice icon="calendar" title="Tu próxima cita">
              <p>{capital(formatDateTime(next.starts_at))}</p>
              <Link className="button plain" href="/citas">
                Ver mi cita
              </Link>
            </Notice>
          )}
          {pending.map((item, index) => (
            <Notice key={item.tenant_id} icon="star" title={item.name}>
              <p>Aún no tienes sellos aquí. El primero llega con tu próximo pago.</p>
              <Link
                className={`button ${!main && index === 0 ? "main" : "plain"}`}
                href={`/pagar/${item.tenant_id}`}
              >
                Estoy pagando
              </Link>
            </Notice>
          ))}
          {main && prizes.length > 0 && (
            <section className="prizes box">
              <Title icon="gift">Premios de esta tarjeta</Title>
              <ul className="lines">
                {prizes.map((reward) => (
                  <li key={reward.id}>
                    <span>{reward.name}</span>
                    <strong>{balanceText(main.kind, reward.cost)}</strong>
                  </li>
                ))}
              </ul>
            </section>
          )}
          {main && <Rate tenant={main.tenant_id} business={nameOf(main.tenant_id)} />}
          {main && main.balance === 0 && (
            <section className="box">
              <Title icon="star">Así sumas sellos</Title>
              <ol className="guide">
                <li>Toca «Estoy pagando» y escribe cuánto vas a pagar.</li>
                <li>Yapea ese monto exacto al negocio.</li>
                <li>Vuelve aquí: tu sello aparece solo.</li>
              </ol>
            </section>
          )}
          {others.length > 0 && (
            <section className="box">
              <Title icon="card">Otras tarjetas</Title>
              {others.map((card) => (
                <MiniCard
                  key={card.account_id}
                  card={card}
                  business={nameOf(card.tenant_id)}
                  category={business(card.tenant_id)?.category}
                  onOpen={() => {
                    setChosen(card.tenant_id);
                    setCurrentBusiness(card.tenant_id);
                    top.current?.focus();
                    window.scrollTo({ top: 0 });
                  }}
                />
              ))}
            </section>
          )}
          {profile.businesses.length === 0 && (
            <Empty icon="qr" title="Crea tu primera tarjeta">
              <p>Escanea con tu cámara el QR que está en la caja del negocio.</p>
            </Empty>
          )}
        </div>
      </div>
      {open && (
        <Sheet
          key={version}
          icon={open.view === "card" ? "qr" : open.view === "reward" ? "gift" : "link"}
          title={
            open.view === "card"
              ? "Muestra este código en caja"
              : open.view === "reward"
                ? `Pide ${open.reward.name}`
                : "Usar en otro negocio"
          }
          onClose={close}
        >
          {open.view === "card" && (
            <div className="stack">
              <TokenQr label="Mi QR para sumar" issue={() => api.post<Qr>("/me/card-token")} />
              <p className="soft">Por seguridad, una captura de pantalla no sirve.</p>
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

export default function Page() {
  return (
    <Private>
      <Cards />
    </Private>
  );
}
