"use client";
import {
  Alert,
  Button,
  capital,
  Choice,
  Cover,
  DateField,
  Empty,
  formatDay,
  formatShortDay,
  formatTime,
  limaDay,
  Loading,
  money,
  newKey,
  Notice,
  optionsOf,
  Select,
  Status,
  useAction,
  useFeedback,
  useLoad,
} from "@fidelizacion/ui";
import { useRouter } from "next/navigation";
import { use, useRef, useState } from "react";
import { api, type Branch, branchesOf } from "@/lib/api";
import { Private } from "@/lib/shell";

interface Catalog {
  services: {
    id: string;
    name: string;
    duration_minutes: number;
    price_cents: number;
    deposit_cents: number;
  }[];
  resources: { id: string; name: string; service_ids: string[] }[];
}

const noon = (day: string) => `${day}T12:00:00-05:00`;

function Book({ branches }: { branches: Branch[] }) {
  const router = useRouter();
  const { tell } = useFeedback();
  const [far, setFar] = useState(false);
  const [branchId, setBranchId] = useState(branches[0]?.id ?? "");
  const [serviceId, setServiceId] = useState("");
  const [resourceId, setResourceId] = useState("");
  const [day, setDay] = useState(() => limaDay());
  const [slot, setSlot] = useState<string | null>(null);
  const [listed, setListed] = useState(false);
  const key = useRef(newKey());
  const { busy, error, run } = useAction();
  const branch_token = branches.find((item) => item.id === branchId)?.branch_token;
  const catalog = useLoad(() => api.post<Catalog>("/me/catalog", { branch_token }), [branchId]);
  const service =
    catalog.data?.services.find((item) => item.id === serviceId) ?? catalog.data?.services[0];
  const people = catalog.data?.resources.filter(
    (item) => service && item.service_ids.includes(service.id),
  );
  const person = people?.find((item) => item.id === resourceId) ?? people?.[0];
  const choice = { branch_token, resource_id: person?.id, service_id: service?.id };
  const slots = useLoad(
    async () =>
      service && person && day
        ? (await api.post<{ slots: string[] }>("/me/slots", { ...choice, day })).slots
        : null,
    [branchId, service?.id, person?.id, day],
  );
  const reset = () => {
    setSlot(null);
    setListed(false);
    key.current = newKey();
  };
  const pickDay = (value: string) => {
    setDay(value);
    reset();
  };
  const reserve = () =>
    run(async () => {
      try {
        await api.post("/me/bookings", { ...choice, starts_at: slot }, key.current);
        tell("Cita reservada");
        router.push("/citas");
      } catch (problem) {
        reset();
        await slots.reload();
        throw problem;
      }
    });
  const wait = () =>
    run(async () => {
      await api.post("/me/waitlist", { ...choice, day });
      setListed(true);
    });
  if (catalog.error) return <Alert>{catalog.error}</Alert>;
  if (!catalog.data) return <Loading />;
  if (!service)
    return (
      <Empty icon="calendar" title="Este local aún no ofrece citas">
        <p>Pregunta en caja cómo reservar.</p>
      </Empty>
    );
  return (
    <div className="columns">
      <div className="stack">
        {branches.length > 1 && (
          <Select
            label="Local"
            value={branchId}
            onChange={(value) => {
              setBranchId(value);
              reset();
            }}
            options={optionsOf(branches)}
          />
        )}
        <Choice
          label="¿Qué necesitas?"
          value={service.id}
          onChange={(value) => {
            setServiceId(value);
            reset();
          }}
          options={catalog.data.services.map((item) => ({
            value: item.id,
            text: item.name,
            note: `${item.duration_minutes} min, ${money(item.price_cents)}`,
          }))}
        />
        {people && people.length > 1 && person && (
          <Choice
            label="¿Con quién?"
            layout="chips"
            value={person.id}
            onChange={(value) => {
              setResourceId(value);
              reset();
            }}
            options={people.map((item) => ({ value: item.id, text: item.name }))}
          />
        )}
        {service.deposit_cents > 0 && (
          <Notice
            icon="coins"
            tone="warn"
            title={`Pide un adelanto de ${money(service.deposit_cents)}`}
          >
            <p>Lo pagas por Yape o Plin en los 10 minutos después de reservar.</p>
          </Notice>
        )}
      </div>
      <div className="stack">
        <Choice
          label="¿Qué día?"
          layout="chips"
          value={day}
          onChange={pickDay}
          options={Array.from({ length: 14 }, (_, offset) => {
            const value = limaDay(offset);
            const text = offset < 2 ? formatDay(noon(value)) : formatShortDay(noon(value));
            return { value, text: capital(text) };
          })}
        />
        {far ? (
          <DateField label="Otra fecha" min={limaDay()} value={day} onChange={pickDay} />
        ) : (
          <Button tone="text" onClick={() => setFar(true)}>
            Elegir una fecha más lejana
          </Button>
        )}
        <Alert>{slots.error}</Alert>
        {person && day && !slots.data && !slots.error && <Loading />}
        {slots.data && slots.data.length > 0 && (
          <Choice
            label="¿A qué hora?"
            layout="grid"
            value={slot}
            onChange={(value) => {
              setSlot(value);
              key.current = newKey();
            }}
            options={slots.data.map((item) => ({ value: item, text: formatTime(item) }))}
          />
        )}
        {person && slots.data?.length === 0 && (
          <Empty icon="clock" title="No quedan horas ese día">
            {listed ? (
              <Status>Listo. Te avisaremos si se libera una.</Status>
            ) : (
              <Button tone="plain" busy={busy} onClick={() => void wait()}>
                Avísame si se libera
              </Button>
            )}
          </Empty>
        )}
        {!person && <Status>Nadie atiende este servicio en este local por ahora.</Status>}
        <Alert>{error}</Alert>
        {slots.data && slots.data.length > 0 && (
          <Button
            className="within-reach"
            busy={busy}
            disabled={!slot}
            onClick={() => void reserve()}
          >
            {slot ? `Reservar ${formatDay(slot)} a las ${formatTime(slot)}` : "Elige una hora"}
          </Button>
        )}
      </div>
    </div>
  );
}

function Content({ tenant }: { tenant: string }) {
  const { data, error } = useLoad(() => branchesOf(tenant), [tenant]);
  return (
    <>
      <Cover icon="calendar" title="Reservar cita" />
      <Alert>{error}</Alert>
      {data ? <Book branches={data} /> : !error && <Loading />}
    </>
  );
}

export default function Page({ params }: { params: Promise<{ tenant: string }> }) {
  const { tenant } = use(params);
  return (
    <Private>
      <Content tenant={tenant} />
    </Private>
  );
}
