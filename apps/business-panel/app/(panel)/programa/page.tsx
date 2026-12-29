"use client";
import {
  Adder,
  Alert,
  balanceText,
  Button,
  type CardData,
  type CardDesign,
  Choice,
  Cover,
  DataTable,
  DEFAULT_DESIGN,
  DesignPicker,
  Empty,
  Field,
  Form,
  Loading,
  newKey,
  optionalCents,
  parseCents,
  Select,
  StampCard,
  Status,
  Tabs,
  Title,
  useAction,
  useFeedback,
  useLoad,
} from "@fidelizacion/ui";
import { type ReactNode, useRef, useState } from "react";
import { api, type Program, type Reward } from "@/lib/api";
import { LogoForm } from "@/lib/logo";
import { usePanel } from "@/lib/panel";

const KINDS = [
  { value: "STAMPS", text: "Sellos", note: "Uno por compra" },
  { value: "POINTS", text: "Puntos", note: "Según lo gastado" },
  { value: "CASHBACK", text: "Saldo a favor", note: "Devuelve un porcentaje" },
] as const;

type Kind = Program["kind"];

interface Draft {
  name: string;
  cost: string;
}

function Editor({
  program,
  design,
  onKind,
  onSaved,
}: {
  program?: Program;
  design: CardDesign;
  onKind: (kind: Kind) => void;
  onSaved: () => Promise<void>;
}) {
  const { tell } = useFeedback();
  const rule = program?.rule ?? {};
  const cents = (value: number | null | undefined) => (value ? (value / 100).toFixed(2) : "");
  const [kind, setKind] = useState<Kind>(program?.kind ?? "STAMPS");
  const [name, setName] = useState(program?.name ?? "Cliente frecuente");
  const [status, setStatus] = useState(program?.status ?? "ACTIVE");
  const [minimum, setMinimum] = useState(cents(rule.min_amount_cents));
  const [daily, setDaily] = useState(String(rule.max_earnings_per_day ?? 1));
  const [expires, setExpires] = useState(String(rule.expires_after_days ?? ""));
  const [stamps, setStamps] = useState(String(rule.stamps_per_payment ?? 1));
  const [perPoint, setPerPoint] = useState(cents(rule.cents_per_point) || "1.00");
  const [percent, setPercent] = useState(String((rule.basis_points ?? 300) / 100));
  const key = useRef(newKey());
  const { busy, error, run, setError } = useAction();
  const save = () => {
    const min = optionalCents(minimum);
    const point = parseCents(perPoint);
    if (min === null || (kind === "POINTS" && !point))
      return setError("Escribe los montos en soles, por ejemplo 12.50.");
    const base = {
      kind,
      min_amount_cents: min,
      max_earnings_per_day: Number(daily),
      expires_after_days: expires ? Number(expires) : null,
    };
    const extra =
      kind === "STAMPS"
        ? { stamps_per_payment: Number(stamps) }
        : kind === "POINTS"
          ? { cents_per_point: point }
          : { basis_points: Math.round(Number(percent) * 100) };
    const body = { name, status, rule: { ...base, ...extra } };
    void run(async () => {
      if (program) await api.put(`/programs/${program.id}`, { ...body, version: program.version });
      else await api.post("/programs", { ...body, design }, key.current);
      key.current = newKey();
      tell(program ? "Cambios publicados" : "Tarjeta publicada");
      await onSaved();
    });
  };
  return (
    <section className="sheet-block">
      {program ? (
        <h2 className="vh">Cómo se gana</h2>
      ) : (
        <Title icon="star">Cómo se gana y publicar</Title>
      )}
      <Form className="fields box" onSubmit={save}>
        <Field
          label="Nombre de la tarjeta"
          hint="Solo lo ves tú."
          maxLength={80}
          required
          value={name}
          onChange={(event) => setName(event.target.value)}
        />
        {!program && (
          <Choice
            label="Cómo premias"
            value={kind}
            onChange={(value) => {
              setKind(value as Kind);
              onKind(value as Kind);
            }}
            options={KINDS}
          />
        )}
        {kind === "STAMPS" && (
          <Field
            label="Sellos por cada pago"
            type="number"
            min={1}
            max={10}
            required
            value={stamps}
            onChange={(event) => setStamps(event.target.value)}
          />
        )}
        {kind === "POINTS" && (
          <Field
            label="Soles para ganar 1 punto"
            unit="S/"
            inputMode="decimal"
            required
            value={perPoint}
            onChange={(event) => setPerPoint(event.target.value)}
          />
        )}
        {kind === "CASHBACK" && (
          <Field
            label="Porcentaje que devuelves"
            unit="%"
            type="number"
            min={0.01}
            max={50}
            step={0.01}
            required
            value={percent}
            onChange={(event) => setPercent(event.target.value)}
          />
        )}
        <Field
          label="Compra mínima en soles"
          unit="S/"
          hint="Déjalo vacío para premiar cualquier compra."
          inputMode="decimal"
          value={minimum}
          onChange={(event) => setMinimum(event.target.value)}
        />
        <Field
          label="Veces que un cliente puede sumar al día"
          type="number"
          min={1}
          max={50}
          required
          value={daily}
          onChange={(event) => setDaily(event.target.value)}
        />
        <Field
          label="Días hasta que vence lo ganado"
          hint="Entre 30 y 1825. Vacío significa que no vence."
          type="number"
          min={30}
          max={1825}
          value={expires}
          onChange={(event) => setExpires(event.target.value)}
        />
        {program && (
          <Select
            label="Estado"
            value={status}
            onChange={(value) => setStatus(value as Program["status"])}
            options={[
              ["ACTIVE", "Activo"],
              ["PAUSED", "En pausa"],
            ]}
          />
        )}
        <Alert>{error}</Alert>
        <Button type="submit" busy={busy}>
          {program ? "Publicar cambios" : "Publicar tarjeta"}
        </Button>
      </Form>
    </section>
  );
}

function DesignForm({
  program,
  design,
  logo,
  onDesign,
  logoForm,
  onSaved,
}: {
  program?: Program;
  design: CardDesign;
  logo: string | null;
  onDesign: (design: CardDesign) => void;
  logoForm: ReactNode;
  onSaved: () => Promise<void>;
}) {
  const { tell } = useFeedback();
  const { business } = usePanel();
  const { busy, error, run } = useAction();
  const save = () =>
    run(async () => {
      if (!program) return;
      const { id, name, status, version, kind, rule } = program;
      await api.put(`/programs/${id}`, {
        name,
        status,
        version,
        rule: { kind, ...rule },
        design,
      });
      tell("Diseño publicado. Tus clientes ya lo ven.");
      await onSaved();
    });
  return (
    <section className="sheet-block">
      <h2 className="vh">Diseño</h2>
      <Form className="box" onSubmit={save}>
        <DesignPicker value={design} category={business.category} logo={logo} onChange={onDesign}>
          {logoForm}
        </DesignPicker>
        <Alert>{error}</Alert>
        {program && (
          <Button type="submit" busy={busy}>
            Publicar diseño
          </Button>
        )}
      </Form>
    </section>
  );
}

function RewardForm({
  program,
  rewards,
  draft: { name, cost },
  preview,
  onDraft,
  onSaved,
}: {
  program: Program;
  rewards: readonly Reward[];
  draft: Draft;
  preview: ReactNode;
  onDraft: (draft: Draft) => void;
  onSaved: () => Promise<void>;
}) {
  const setName = (value: string) => onDraft({ name: value, cost });
  const setCost = (value: string) => onDraft({ name, cost: value });
  const [created, setCreated] = useState<string | null>(null);
  const key = useRef(newKey());
  const { busy, error, run, setError } = useAction();
  const create = (close: () => void) => {
    const amount = program.kind === "CASHBACK" ? parseCents(cost) : Number(cost);
    if (!amount || !Number.isInteger(amount)) return setError("Escribe un costo válido.");
    void run(async () => {
      const path = `/programs/${program.id}/rewards`;
      await api.post(path, { name, cost: amount }, key.current);
      key.current = newKey();
      setCreated(`${name}, por ${balanceText(program.kind, amount)}`);
      onDraft({ name: "", cost: "" });
      close();
      await onSaved();
    });
  };
  return (
    <section className="sheet-block manage">
      <Title icon="gift">Tus premios</Title>
      <Adder label="Agregar premio" title="Nuevo premio" icon="gift" wide>
        {(close) => (
          <Form className="fields" onSubmit={() => create(close)}>
            <div className="sample">{preview}</div>
            <Field
              label="Premio"
              placeholder="Café gratis"
              maxLength={80}
              required
              value={name}
              onChange={(event) => setName(event.target.value)}
            />
            <Field
              label={
                program.kind === "STAMPS"
                  ? "Sellos que cuesta"
                  : program.kind === "POINTS"
                    ? "Puntos que cuesta"
                    : "Saldo que cuesta, en soles"
              }
              inputMode="decimal"
              required
              value={cost}
              onChange={(event) => setCost(event.target.value)}
            />
            <Alert>{error}</Alert>
            <Button type="submit" busy={busy}>
              Agregar premio
            </Button>
          </Form>
        )}
      </Adder>
      {rewards.length === 0 ? (
        <Empty icon="gift" title="Aún no hay premios">
          <p>Agrega el primero para que la tarjeta tenga meta.</p>
        </Empty>
      ) : (
        <DataTable
          label="Premios"
          rows={rewards}
          rowKey={(item) => item.id}
          columns={[
            { title: "Premio", kind: "lead", cell: (item) => item.name },
            {
              title: "Cuesta",
              kind: "number",
              cell: (item) => balanceText(program.kind, item.cost),
            },
          ]}
        />
      )}
      {created && <Status>Premio agregado: {created}.</Status>}
    </section>
  );
}

function Preview({
  kind,
  draft,
  rewards,
  design,
  logo,
  bare = false,
}: {
  bare?: boolean;
  kind: Kind;
  draft: Draft;
  rewards: readonly Reward[];
  design: CardDesign;
  logo: string | null;
}) {
  const { business } = usePanel();
  const typed = kind === "CASHBACK" ? parseCents(draft.cost) : Number(draft.cost);
  const first = rewards[0];
  const usual = first?.cost ?? (kind === "STAMPS" ? 8 : kind === "POINTS" ? 100 : 2000);
  const cost = typed && Number.isInteger(typed) && typed > 0 ? typed : usual;
  const sample: CardData = {
    account_id: "muestra",
    tenant_id: business.id,
    program_name: "",
    kind,
    balance: Math.min(kind === "STAMPS" ? 3 : Math.round(usual * 0.4), Math.max(cost - 1, 0)),
    rewards: [
      { id: "1", name: draft.name.trim() || first?.name || "tu premio", cost, available: false },
    ],
    design,
    logo_id: logo,
  };
  const card = <StampCard card={sample} business={business.name} category={business.category} />;
  if (bare) return card;
  return (
    <section className="preview">
      <Title icon="eye">Así la verá tu cliente</Title>
      {card}
    </section>
  );
}

const TABS = [
  ["design", "Diseño"],
  ["rewards", "Premios"],
  ["rules", "Cómo se gana"],
] as const;

interface Saved {
  program?: Program;
  rewards: Reward[];
  logo: string | null;
}

function Design({ saved, reload }: { saved: Saved; reload: () => Promise<void> }) {
  const { program, rewards } = saved;
  const [tab, setTab] = useState<string>(program && rewards.length === 0 ? "rewards" : "design");
  const [kind, setKind] = useState<Kind>(program?.kind ?? "STAMPS");
  const [draft, setDraft] = useState<Draft>({ name: "", cost: "" });
  const [design, setDesign] = useState(program?.design ?? DEFAULT_DESIGN);
  const [logo, setLogo] = useState(saved.logo);
  const changeLogo = (next: string | null) => {
    setLogo(next);
    if (!next && design.icon === "logo") setDesign({ ...design, icon: "rubro" });
  };
  const shows = (name: string) => !program || tab === name;
  return (
    <>
      <Cover icon="card" title="Mi tarjeta" note="Cómo se ve, qué regala y cómo se gana.">
        {program && (
          <Tabs label="Partes de la tarjeta" value={tab} onChange={setTab} options={TABS} />
        )}
      </Cover>
      <div className="designer">
        <Preview kind={kind} draft={draft} rewards={rewards} design={design} logo={logo} />
        <div className="stack">
          {shows("design") && (
            <DesignForm
              program={program}
              design={design}
              logo={logo}
              logoForm={<LogoForm logo={logo} onChange={changeLogo} />}
              onDesign={setDesign}
              onSaved={reload}
            />
          )}
          {program && shows("rewards") && (
            <RewardForm
              program={program}
              rewards={rewards}
              draft={draft}
              preview={
                <Preview
                  bare
                  kind={kind}
                  draft={draft}
                  rewards={rewards}
                  design={design}
                  logo={logo}
                />
              }
              onDraft={setDraft}
              onSaved={reload}
            />
          )}
          {shows("rules") && (
            <Editor program={program} design={design} onKind={setKind} onSaved={reload} />
          )}
        </div>
      </div>
    </>
  );
}

export default function Page() {
  const { data, error, reload } = useLoad(async (): Promise<Saved> => {
    const [programs, { logo_id }] = await Promise.all([
      api.get<Program[]>("/programs"),
      api.get<{ logo_id: string | null }>("/card-logo"),
    ]);
    const program = programs.find((item) => item.status === "ACTIVE") ?? programs[0];
    const rewards = program ? await api.get<Reward[]>(`/programs/${program.id}/rewards`) : [];
    return { program, rewards: rewards.sort((a, b) => a.cost - b.cost), logo: logo_id };
  });
  if (!data) return error ? <Alert>{error}</Alert> : <Loading />;
  return (
    <>
      <Design key={data.program?.id ?? "nuevo"} saved={data} reload={reload} />
    </>
  );
}
