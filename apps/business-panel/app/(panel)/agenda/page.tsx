"use client";
import {
  Adder,
  Alert,
  Button,
  Cover,
  DataTable,
  DateField,
  Empty,
  Field,
  Form,
  formatTime,
  Icon,
  limaDay,
  Loading,
  money,
  newKey,
  optionalCents,
  optionsOf,
  parseCents,
  Select,
  shortId,
  Tabs,
  Tag,
  TimeField,
  Title,
  useAction,
  useFeedback,
  useLoad,
  usePolling,
  Who,
} from "@fidelizacion/ui";
import { useRef, useState } from "react";
import { api, type Booking, type Branch, type Resource, type Service } from "@/lib/api";

const STATUS: Record<string, string> = {
  PENDING_PAYMENT: "Espera el adelanto",
  CONFIRMED: "Confirmada",
  COMPLETED: "Atendida",
  NO_SHOW: "No asistió",
  CANCELLED: "Cancelada",
  EXPIRED: "Venció",
};
const TONES: Record<string, string> = { CONFIRMED: "ok", PENDING_PAYMENT: "warn" };
const DAYS = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"];

interface Refund {
  id: string;
  amount_cents: number;
  created_at: string;
}

const SHORT_DAYS = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"];

function Hours({ resource, onDone }: { resource: Resource; onDone: () => void }) {
  const { tell } = useFeedback();
  const [opens, setOpens] = useState("09:00");
  const [closes, setCloses] = useState("18:00");
  const [days, setDays] = useState([0, 1, 2, 3, 4, 5]);
  const { busy, error, run, setError } = useAction();
  const toggle = (index: number) =>
    setDays(days.includes(index) ? days.filter((day) => day !== index) : [...days, index]);
  const save = () => {
    if (opens >= closes) return setError("La hora de cierre debe ser después de la de apertura.");
    void run(async () => {
      const items = days.map((weekday) => ({ weekday, opens, closes }));
      await api.put(`/resources/${resource.id}/openings`, { items });
      tell(`Horario guardado para ${resource.name}`);
      onDone();
    });
  };
  return (
    <Form className="fields" onSubmit={save}>
      <fieldset className="days">
        <legend className="legend">Días que atiende</legend>
        {DAYS.map((name, index) => (
          <label key={name}>
            <input
              type="checkbox"
              aria-label={name}
              checked={days.includes(index)}
              onChange={() => toggle(index)}
            />
            <span aria-hidden="true">{SHORT_DAYS[index]}</span>
          </label>
        ))}
      </fieldset>
      <TimeField label="Abre" value={opens} onChange={setOpens} />
      <TimeField label="Cierra" value={closes} onChange={setCloses} />
      <p className="soft">Reemplaza el horario que tenía.</p>
      <Alert>{error}</Alert>
      <Button type="submit" busy={busy}>
        Guardar horario
      </Button>
    </Form>
  );
}

function NewService({ onDone }: { onDone: () => Promise<void> }) {
  const [service, setService] = useState({ name: "", minutes: "30", price: "", deposit: "" });
  const key = useRef(newKey());
  const { busy, error, run, setError } = useAction();
  const add = () => {
    const price = parseCents(service.price);
    const deposit = optionalCents(service.deposit);
    if (!price || deposit === null) return setError("Escribe los montos en soles, como 35.00.");
    if (deposit > price) return setError("El adelanto no puede ser mayor que el precio.");
    const body = {
      name: service.name,
      duration_minutes: Number(service.minutes),
      price_cents: price,
      deposit_cents: deposit,
    };
    void run(async () => {
      await api.post("/services", body, key.current);
      await onDone();
    });
  };
  return (
    <Form className="fields" onSubmit={add}>
      <div>
        <Field
          label="Servicio"
          placeholder="Corte de cabello"
          maxLength={80}
          required
          value={service.name}
          onChange={(event) => setService({ ...service, name: event.target.value })}
        />
      </div>
      <Field
        label="Duración en minutos"
        type="number"
        min={15}
        max={480}
        step={5}
        required
        value={service.minutes}
        onChange={(event) => setService({ ...service, minutes: event.target.value })}
      />
      <Field
        label="Precio en soles"
        unit="S/"
        inputMode="decimal"
        placeholder="35.00"
        required
        value={service.price}
        onChange={(event) => setService({ ...service, price: event.target.value })}
      />
      <Field
        label="Adelanto en soles"
        unit="S/"
        hint="Vacío si no pides adelanto."
        inputMode="decimal"
        value={service.deposit}
        onChange={(event) => setService({ ...service, deposit: event.target.value })}
      />
      <Alert>{error}</Alert>
      <Button type="submit" busy={busy}>
        Agregar servicio
      </Button>
    </Form>
  );
}

function NewResource({
  branches,
  services,
  onDone,
}: {
  branches: Branch[];
  services: Service[];
  onDone: () => Promise<void>;
}) {
  const [name, setName] = useState("");
  const [branch, setBranch] = useState(branches[0]?.id ?? "");
  const key = useRef(newKey());
  const { busy, error, run } = useAction();
  const add = () =>
    run(async () => {
      const service_ids = services.map((item) => item.id);
      await api.post("/resources", { branch_id: branch, name, service_ids }, key.current);
      await onDone();
    });
  return (
    <Form onSubmit={add}>
      <Field
        label="Persona, silla o mesa"
        hint="Podrá atender todos los servicios actuales."
        maxLength={80}
        required
        value={name}
        onChange={(event) => setName(event.target.value)}
      />
      {branches.length > 1 && (
        <Select
          label="Local"
          value={branch}
          onChange={setBranch}
          options={optionsOf(branches)}
        />
      )}
      <Alert>{error}</Alert>
      <Button type="submit" busy={busy}>
        Agregar
      </Button>
    </Form>
  );
}

function Setup({
  branches,
  services,
  resources,
  reload,
}: {
  branches: Branch[];
  services: Service[];
  resources: Resource[];
  reload: () => Promise<void>;
}) {
  const { ask } = useFeedback();
  const { busy, error, run } = useAction();
  const remove = (path: string, name: string) =>
    run(async () => {
      const question = {
        title: `¿Quitar ${name}?`,
        detail: "Las citas ya reservadas se mantienen.",
        action: "Quitar",
        danger: true,
      };
      if (!(await ask(question))) return;
      await api.remove(path);
      await reload();
    });
  return (
    <>
      <Alert>{error}</Alert>
      <div className="stack wide-gap">
        <section className="sheet-block manage">
          <Title icon="scissors">Servicios</Title>
          <Adder label="Agregar servicio" title="Nuevo servicio" icon="scissors" wide>
            {(close) => (
              <NewService
                onDone={async () => {
                  close();
                  await reload();
                }}
              />
            )}
          </Adder>
          {services.length === 0 && (
            <Empty icon="scissors" title="Aún no ofreces servicios">
              <p>Agrega el primero para que tus clientes puedan reservar.</p>
            </Empty>
          )}
          {services.length > 0 && (
            <DataTable
              label="Servicios"
              rows={services}
              rowKey={(item) => item.id}
              columns={[
                { title: "Servicio", kind: "lead", cell: (item) => item.name },
                {
                  title: "Duración",
                  kind: "number",
                  cell: (item) => `${item.duration_minutes} min`,
                },
                { title: "Precio", kind: "number", cell: (item) => money(item.price_cents) },
                {
                  title: "Adelanto",
                  kind: "number",
                  cell: (item) => (item.deposit_cents ? money(item.deposit_cents) : "No pide"),
                },
                {
                  title: "Acciones",
                  kind: "action",
                  cell: (item) => (
                    <Button
                      tone="text"
                      disabled={busy}
                      onClick={() => void remove(`/services/${item.id}`, item.name)}
                    >
                      Quitar
                    </Button>
                  ),
                },
              ]}
            />
          )}
        </section>
        <section className="sheet-block manage">
          <Title icon="people">Quién atiende</Title>
          {services.length > 0 && (
            <Adder label="Agregar a quien atiende" title="Quién atiende" icon="people">
              {(close) => (
                <NewResource
                  branches={branches}
                  services={services}
                  onDone={async () => {
                    close();
                    await reload();
                  }}
                />
              )}
            </Adder>
          )}
          {resources.length === 0 && (
            <Empty icon="people" title="Falta quién atienda">
              <p>
                {services.length === 0
                  ? "Agrega primero un servicio."
                  : "Puede ser una persona, una silla o una mesa."}
              </p>
            </Empty>
          )}
          {resources.length > 0 && (
            <DataTable
              label="Quién atiende"
              rows={resources}
              rowKey={(item) => item.id}
              columns={[
                { title: "Nombre", kind: "lead", cell: (item) => <Who name={item.name} /> },
                {
                  title: "Local",
                  cell: (item) =>
                    branches.find((found) => found.id === item.branch_id)?.name ?? "Retirado",
                },
                {
                  title: "Acciones",
                  kind: "action",
                  cell: (item) => (
                    <div className="row">
                      <Adder
                        label="Definir horario"
                        name={`Definir horario de ${item.name}`}
                        title={`Horario de ${item.name}`}
                        icon="clock"
                        add={false}
                      >
                        {(close) => <Hours resource={item} onDone={close} />}
                      </Adder>
                      <Button
                        tone="text"
                        disabled={busy}
                        onClick={() => void remove(`/resources/${item.id}`, item.name)}
                      >
                        Quitar
                      </Button>
                    </div>
                  ),
                },
              ]}
            />
          )}
        </section>
      </div>
    </>
  );
}

const TABS = [
  ["day", "Agenda"],
  ["setup", "Servicios y horarios"],
] as const;

export default function Page() {
  const { ask } = useFeedback();
  const [day, setDay] = useState(() => limaDay());
  const [picked, setPicked] = useState<string | null>(null);
  const base = useLoad(async () => {
    const [branches, services, resources, refunds] = await Promise.all([
      api.get<Branch[]>("/branches"),
      api.get<Service[]>("/services"),
      api.get<Resource[]>("/resources"),
      api.get<Refund[]>("/refund-cases"),
    ]);
    return { branches, services, resources, refunds };
  });
  const bookings = useLoad(
    async () => (day ? await api.get<Booking[]>(`/bookings?day=${day}`) : []),
    [day],
  );
  const { busy, error, run } = useAction();
  usePolling(bookings.reload, 15_000);
  const act = (id: string, action: string) =>
    run(async () => {
      const question = {
        title: "¿Cancelar esta cita?",
        detail: "La hora quedará libre. Avísale tú al cliente.",
        action: "Cancelar cita",
        danger: true,
      };
      if (action === "cancel" && !(await ask(question))) return;
      await api.post(`/bookings/${id}/${action}`);
      await Promise.all([bookings.reload(), base.reload()]);
    });
  const name = (items: { id: string; name: string }[] | undefined, id: string) =>
    items?.find((item) => item.id === id)?.name ?? "Retirado";
  const tab = picked ?? (base.data?.services.length === 0 ? "setup" : "day");
  const move = (days: number) =>
    setDay((current) => {
      const next = new Date(`${current || limaDay()}T12:00:00Z`);
      next.setUTCDate(next.getUTCDate() + days);
      return next.toISOString().slice(0, 10);
    });
  return (
    <>
      <Cover icon="calendar" title="Citas" note="Tus reservas del día y lo que ofreces.">
        <Tabs label="Partes de citas" value={tab} onChange={setPicked} options={TABS} />
      </Cover>
      <Alert>{base.error ?? bookings.error ?? error}</Alert>
      {tab === "day" && base.data && base.data.refunds.length > 0 && (
        <section className="notice warn pending">
          <div>
            <Title icon="coins">Adelantos por devolver</Title>
            <p>Devuélvelos por Yape o Plin y registra la devolución en Pagos.</p>
          </div>
          <ul className="amounts">
            {base.data.refunds.map((item) => (
              <li key={item.id} className="number-big">
                {money(item.amount_cents)}
              </li>
            ))}
          </ul>
        </section>
      )}
      {tab === "day" && (
        <section className="sheet-block">
          <div className="daybar">
            <Button tone="plain" aria-label="Día anterior" onClick={() => move(-1)}>
              <Icon name="back" />
            </Button>
            <DateField label="Día" value={day} onChange={setDay} />
            <Button tone="plain" aria-label="Día siguiente" onClick={() => move(1)}>
              <Icon name="next" />
            </Button>
            {day !== limaDay() && (
              <Button tone="text" onClick={() => setDay(limaDay())}>
                Ir a hoy
              </Button>
            )}
          </div>
          {!bookings.data && !bookings.error && <Loading />}
          {bookings.data?.length === 0 && <Empty icon="calendar" title="No hay citas este día" />}
          {bookings.data && bookings.data.length > 0 && (
            <DataTable
              label="Citas del día"
              rows={bookings.data}
              rowKey={(item) => item.id}
              columns={[
                { title: "Hora", kind: "lead", cell: (item) => formatTime(item.starts_at) },
                { title: "Servicio", cell: (item) => name(base.data?.services, item.service_id) },
                { title: "Atiende", cell: (item) => name(base.data?.resources, item.resource_id) },
                { title: "Cliente", cell: (item) => shortId(item.customer_id) },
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
                    item.status === "CONFIRMED" && (
                      <div className="row">
                        <Button disabled={busy} onClick={() => void act(item.id, "complete")}>
                          Atendida
                        </Button>
                        <Button
                          tone="plain"
                          disabled={busy}
                          onClick={() => void act(item.id, "no-show")}
                        >
                          No asistió
                        </Button>
                        <Button
                          tone="text"
                          disabled={busy}
                          onClick={() => void act(item.id, "cancel")}
                        >
                          Cancelar
                        </Button>
                      </div>
                    ),
                },
              ]}
            />
          )}
        </section>
      )}
      {tab === "setup" && base.data && (
        <Setup
          {...base.data}
          reload={() => {
            setPicked("setup");
            return base.reload();
          }}
        />
      )}
    </>
  );
}
