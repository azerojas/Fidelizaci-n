"use client";
import {
  Alert,
  Button,
  capital,
  Choice,
  Cover,
  DataTable,
  DateField,
  dayText,
  Empty,
  Field,
  Form,
  formatDateTime,
  formatTime,
  Icon,
  limaDay,
  Loading,
  money,
  newKey,
  Notice,
  Switch,
  Tabs,
  Tag,
  TextArea,
  TimeField,
  timesBetween,
  Title,
  useAction,
  useFeedback,
  useLoad,
} from "@fidelizacion/ui";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useRef, useState } from "react";
import { api, type Promotion } from "@/lib/api";
import { nearCount, nearText, RADII, useZones } from "@/lib/nearby";
import { usePanel } from "@/lib/panel";
import { limitOf, mostOf, SEGMENTS, startingThreshold } from "@/lib/segments";

interface Results {
  sent: number;
  converted: number;
  amount_cents: number;
  control: number;
  control_converted: number;
  estimated_lift: number | null;
}

const STATUS: Record<string, string> = {
  SCHEDULED: "Programada",
  SENDING: "Enviándose",
  SENT: "Enviada",
  CANCELLED: "Cancelada",
};

function ResultsView({ id }: { id: string }) {
  const { data, error } = useLoad(() => api.get<Results>(`/promotions/${id}/results`), [id]);
  if (!data) return error ? <Alert>{error}</Alert> : <Loading />;
  return (
    <p role="status">
      Llegó a {data.sent} clientes. {data.converted} compraron en los 7 días siguientes, por{" "}
      {money(data.amount_cents)}.{" "}
      {data.estimated_lift === null
        ? "Todavía hay pocos clientes para saber cuánto se debe a la promoción."
        : `Efecto estimado: ${(data.estimated_lift * 100).toFixed(1)} puntos porcentuales frente a quienes no la recibieron.`}
    </p>
  );
}

const TONES: Record<string, string> = { SENT: "ok", SCHEDULED: "warn", SENDING: "warn" };
const groupName = (segment: string) =>
  segment === "NEARBY"
    ? "Cerca del local"
    : (SEGMENTS.find(([value]) => value === segment)?.[1] ?? segment);
const FIRST = "09:00";
const LAST = "19:45";

function useAudience(segment: string, limit: number) {
  const { data } = useLoad(
    () =>
      segment === "NEARBY"
        ? Promise.resolve(null)
        : api.get<{ marketing: boolean }[]>(`/customers?segment=${segment}&threshold=${limit}`),
    [segment, limit],
  );
  if (!data) return null;
  const reach = data.filter((item) => item.marketing).length;
  return { reach, refused: data.length - reach, more: data.length === 200 };
}

function Group({
  value,
  text,
  who,
  threshold,
  near,
  checked,
  onPick,
}: {
  value: string;
  text: string;
  who: string;
  threshold: string;
  near?: string;
  checked: boolean;
  onPick: () => void;
}) {
  const audience = useAudience(value, limitOf(value, threshold));
  return (
    <label>
      <input type="radio" name="segment" value={value} checked={checked} onChange={onPick} />
      <span className="dial" aria-hidden="true" />
      <span>{text}</span>
      <span className="soft who-are">{who}</span>
      <span className="total">
        {near ?? (audience ? `${audience.reach}${audience.more ? "+" : ""}` : "…")}
      </span>
    </label>
  );
}

function availableTimes(day: string): string[] {
  const times = timesBetween(FIRST, LAST);
  if (day !== limaDay()) return times;
  const now = formatTime(new Date().toISOString());
  return times.filter((time) => time > now);
}

const TABS = [
  ["new", "Crear"],
  ["sent", "Enviadas y programadas"],
] as const;

export default function Page() {
  const { business } = usePanel();
  const { ask, tell } = useFeedback();
  const { data, error, reload } = useLoad(() => api.get<Promotion[]>("/promotions"));
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const search = useSearchParams();
  const asked = search.get("grupo") ?? "ALL";
  const known = asked === "NEARBY" || SEGMENTS.some(([value]) => value === asked);
  const [segment, setSegment] = useState(known ? asked : "ALL");
  const [radius, setRadius] = useState<number>(300);
  const zones = useZones();
  const near = segment === "NEARBY";
  const [threshold, setThreshold] = useState(search.get("dias") ?? startingThreshold(segment));
  const [later, setLater] = useState(false);
  const firstDay = availableTimes(limaDay()).length > 0 ? limaDay() : limaDay(1);
  const [day, setDay] = useState(firstDay);
  const [time, setTime] = useState("10:00");
  const times = availableTimes(day);
  const hour = times.includes(time) ? time : (times[0] ?? FIRST);
  const when = later && !near ? `${day}T${hour}` : "";
  const [measure, setMeasure] = useState(false);
  const [shown, setShown] = useState<string | null>(null);
  const [tab, setTab] = useState("new");
  const key = useRef(newKey());
  const { busy, error: problem, run } = useAction();
  const unit = SEGMENTS.find(([value]) => value === segment)?.[2];
  const limit = unit ? limitOf(segment, threshold) : 0;
  const audience = useAudience(segment, limit);
  const people = (total: number) =>
    `${total}${audience?.more ? " o más" : ""} ${total === 1 ? "persona" : "personas"}`;
  const choose = (value: string) => {
    setSegment(value);
    setThreshold(startingThreshold(value));
  };
  const create = () =>
    run(async () => {
      const question = {
        title: when ? "¿Programar esta promoción?" : "¿Enviar esta promoción?",
        detail: near
          ? `Sale ahora para quienes estén a ${radius} metros. Si alguien ya recibió dos esta semana, no le llega.`
          : when
            ? "Puedes cancelarla antes de la hora elegida. Después no se puede retirar."
            : "Sale en cuanto sea posible y después no se puede retirar.",
        action: when ? "Sí, programar" : "Sí, enviar",
      };
      if (!(await ask(question))) return;
      const promotion = {
        title,
        body,
        segment,
        use_control: measure,
        threshold: near ? radius : limit,
        scheduled_at: when ? new Date(`${when}:00-05:00`).toISOString() : null,
      };
      await api.post("/promotions", promotion, key.current);
      key.current = newKey();
      setTitle("");
      setBody("");
      setLater(false);
      tell(when ? "Promoción programada" : "Promoción en camino");
      setTab("sent");
      await reload();
    });
  const cancel = (id: string) =>
    run(async () => {
      await api.post(`/promotions/${id}/cancel`);
      await reload();
    });
  return (
    <>
      <Cover icon="megaphone" title="Promociones" note="Mensajes para que tus clientes vuelvan.">
        <Tabs label="Partes de promociones" value={tab} onChange={setTab} options={TABS} />
      </Cover>
      <Alert>{error ?? problem}</Alert>
      {tab === "new" && (
        <Form className="composer" onSubmit={create}>
          <h2 className="vh">Nueva promoción</h2>
          <div className="plan">
            <section>
              <div className="explain">
                <Title level={3} icon="mail">
                  Mensaje
                </Title>
                <p className="soft">Lo que leerá tu cliente en su celular.</p>
              </div>
              <div className="stack">
                <Field
                  label="Título"
                  placeholder="Doble sello este jueves"
                  minLength={3}
                  maxLength={60}
                  required
                  value={title}
                  onChange={(event) => setTitle(event.target.value)}
                />
                <TextArea
                  label="Mensaje"
                  hint={`Quedan ${300 - body.length} letras.`}
                  maxLength={300}
                  required
                  value={body}
                  onChange={(event) => setBody(event.target.value)}
                />
              </div>
            </section>
            <section>
              <div className="explain">
                <Title level={3} icon="people">
                  Destinatarios
                </Title>
                <p className="soft">Solo cuenta a quienes aceptaron recibir promociones.</p>
              </div>
              <div className="stack">
                <fieldset className="audience">
                  <legend className="vh">¿A quién?</legend>
                  <div className="heads" aria-hidden="true">
                    <span>Grupo</span>
                    <span className="who-are">Quiénes son</span>
                    <span className="total">La reciben</span>
                  </div>
                  <Group
                    value="NEARBY"
                    text="Están cerca ahora"
                    who="Tienen la app abierta cerca de tu local"
                    threshold="0"
                    near={zones.data?.length ? nearCount(zones.data, radius) : "Sin local"}
                    checked={near}
                    onPick={() => choose("NEARBY")}
                  />
                  {SEGMENTS.map(([value, text, , who, start]) => (
                    <Group
                      key={value}
                      value={value}
                      text={text}
                      who={who}
                      threshold={value === segment ? threshold : start}
                      checked={value === segment}
                      onPick={() => choose(value)}
                    />
                  ))}
                </fieldset>
                {unit && (
                  <Field
                    label={unit}
                    type="number"
                    min={1}
                    max={mostOf(segment)}
                    required
                    value={threshold}
                    onChange={(event) => setThreshold(event.target.value)}
                  />
                )}
                {near && zones.data && zones.data.length > 0 && (
                  <Choice
                    label="¿Hasta qué distancia?"
                    value={String(radius)}
                    onChange={(value) => setRadius(Number(value))}
                    options={RADII.map((item) => ({
                      value: String(item),
                      text: `${item} metros`,
                      note: `${nearText(zones.data ?? [], item)} ahora`,
                    }))}
                  />
                )}
                {near && zones.data?.length === 0 && (
                  <Notice icon="pin" tone="warn" title="Falta marcar tu local">
                    <p>Necesitamos saber dónde está para calcular la distancia.</p>
                    <Link className="button plain" href="/locales">
                      Marcar mi local
                    </Link>
                  </Notice>
                )}
              </div>
            </section>
            <section>
              <div className="explain">
                <Title level={3} icon="clock">
                  Envío
                </Title>
                <p className="soft">Las promociones salen entre las 9 a. m. y las 8 p. m.</p>
              </div>
              <div className="stack">
                {near ? (
                  <p>Sale enseguida, mientras siguen cerca.</p>
                ) : (
                  <Choice
                    label="Cuándo"
                    layout="chips"
                    value={later ? "later" : "now"}
                    onChange={(value) => setLater(value === "later")}
                    options={[
                      { value: "now", text: "Ahora" },
                      { value: "later", text: "Programar" },
                    ]}
                  />
                )}
                {later && !near && (
                  <div className="stack fields">
                    <DateField label="Fecha" min={firstDay} value={day} onChange={setDay} />
                    <TimeField
                      label="Hora"
                      from={times[0] ?? FIRST}
                      to={LAST}
                      value={hour}
                      onChange={setTime}
                    />
                  </div>
                )}
                <Switch
                  label="Medir si funcionó"
                  note="Uno de cada diez clientes no la recibe, para comparar"
                  checked={measure}
                  onChange={setMeasure}
                />
              </div>
            </section>
          </div>
          <section className="box outcome" aria-label="Así lo verán">
            <Title level={3} icon="eye">
              Así lo verán
            </Title>
            <div className="phone-notice">
              <span className="badge">
                <Icon name="megaphone" />
              </span>
              <div>
                <strong>{title || "Tu título"}</strong>
                <p>{body || "Tu mensaje"}</p>
                <p className="soft">{business.name}</p>
              </div>
            </div>
            <dl className="summary">
              <div>
                <dt>La reciben</dt>
                <dd>
                  {near
                    ? zones.data?.length
                      ? nearText(zones.data, radius)
                      : "Falta tu local"
                    : audience
                      ? people(audience.reach)
                      : "…"}
                </dd>
              </div>
              {audience && audience.refused > 0 && (
                <div>
                  <dt>No aceptaron</dt>
                  <dd>{people(audience.refused)}</dd>
                </div>
              )}
              <div>
                <dt>Sale</dt>
                <dd>{when ? `${dayText(day)}, ${hour}` : "Ahora"}</dd>
              </div>
              <div>
                <dt>Medición</dt>
                <dd>{measure ? "Sí" : "No"}</dd>
              </div>
            </dl>
            <Button type="submit" busy={busy} disabled={near && !zones.data?.length}>
              {when ? "Programar promoción" : "Enviar promoción"}
            </Button>
            <p className="soft">Nadie recibe más de dos por semana de tu negocio.</p>
          </section>
        </Form>
      )}
      {tab === "sent" && (
        <section className="sheet-block">
          <h2 className="vh">Enviadas y programadas</h2>
          {!data && !error && <Loading />}
          {data?.length === 0 && (
            <Empty icon="megaphone" title="Aquí verás tus promociones">
              <p>Y cuántas personas compraron después de recibirlas.</p>
            </Empty>
          )}
          {data && data.length > 0 && (
            <DataTable
              label="Promociones enviadas y programadas"
              rows={data}
              rowKey={(item) => item.id}
              detail={(item) => shown === item.id && <ResultsView id={item.id} />}
              columns={[
                { title: "Promoción", kind: "lead", cell: (item) => item.title },
                { title: "Grupo", cell: (item) => groupName(item.segment) },
                { title: "Fecha", cell: (item) => capital(formatDateTime(item.scheduled_at)) },
                {
                  title: "Estado",
                  cell: (item) => (
                    <Tag tone={TONES[item.status]}>{STATUS[item.status]}</Tag>
                  ),
                },
                {
                  title: "Acciones",
                  kind: "action",
                  cell: (item) =>
                    item.status === "SCHEDULED" ? (
                      <Button tone="text" disabled={busy} onClick={() => void cancel(item.id)}>
                        Cancelar
                      </Button>
                    ) : (
                      item.status !== "CANCELLED" && (
                        <Button
                          tone="plain"
                          aria-expanded={shown === item.id}
                          onClick={() => setShown(shown === item.id ? null : item.id)}
                        >
                          {shown === item.id ? "Ocultar resultados" : "Ver resultados"}
                        </Button>
                      )
                    ),
                },
              ]}
            />
          )}
        </section>
      )}
    </>
  );
}
