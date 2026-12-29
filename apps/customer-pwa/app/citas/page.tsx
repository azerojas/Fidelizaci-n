"use client";
import {
  Alert,
  Button,
  capital,
  categoryIcon,
  Cover,
  Empty,
  formatDateTime,
  formatTime,
  Icon,
  Loading,
  money,
  Notice,
  Title,
  useAction,
  useFeedback,
  usePolling,
  useLoad,
} from "@fidelizacion/ui";
import Link from "next/link";
import { api, type Booking, branchesOf, type Profile } from "@/lib/api";
import { Private } from "@/lib/shell";

const STATUS: Record<Booking["status"], string> = {
  PENDING_PAYMENT: "Falta el adelanto",
  CONFIRMED: "Confirmada",
  COMPLETED: "Atendida",
  NO_SHOW: "No asististe",
  CANCELLED: "Cancelada",
  EXPIRED: "Venció sin adelanto",
};

function Bookings() {
  const names = useLoad(async () => {
    const profile = await api.get<Profile>("/me");
    const groups = await Promise.all(
      profile.businesses.map(async (item) =>
        (await branchesOf(item.tenant_id)).map(
          (branch) => [branch.id, `${item.name}, ${branch.name}`] as const,
        ),
      ),
    );
    return { businesses: profile.businesses, branches: new Map(groups.flat()) };
  });
  const bookings = useLoad(() => api.get<Booking[]>("/me/bookings"));
  const { busy, error, run } = useAction();
  const { ask, tell } = useFeedback();
  const unpaid = bookings.data?.some((item) => item.status === "PENDING_PAYMENT") ?? false;
  usePolling(bookings.reload, unpaid ? 10_000 : 60_000);
  const problem = names.error ?? bookings.error ?? error;
  const cancel = (id: string) =>
    run(async () => {
      const sure = await ask({
        title: "¿Cancelar esta cita?",
        detail: "La hora quedará libre para otra persona.",
        action: "Cancelar cita",
        danger: true,
      });
      if (!sure) return;
      await api.post(`/me/bookings/${id}/cancel`);
      await bookings.reload();
      tell("Cita cancelada. La hora quedó libre.");
    });
  const active = (item: Booking) => ["PENDING_PAYMENT", "CONFIRMED"].includes(item.status);
  const upcoming = bookings.data?.filter(active);
  const past = bookings.data?.filter((item) => !active(item));
  return (
    <>
      <Cover icon="calendar" title="Mis citas" note="Reserva y revisa tus horas." />
      <Alert>{problem}</Alert>
      <div className="columns">
        <div className="stack">
          {!bookings.data && !problem && <Loading />}
          {upcoming?.length === 0 && (
            <Empty icon="calendar" title="No tienes citas">
              <p>Elige un negocio para ver sus horarios libres.</p>
            </Empty>
          )}
          {upcoming?.map((item) => (
            <Notice
              key={item.id}
              icon="calendar"
              tone={item.status === "CONFIRMED" ? "ok" : "warn"}
              title={capital(formatDateTime(item.starts_at))}
            >
              <p>
                {names.data?.branches.get(item.branch_id)}. <strong>{STATUS[item.status]}</strong>
              </p>
              {item.status === "PENDING_PAYMENT" && item.hold_expires_at && (
                <p>
                  Yapea {money(item.deposit_cents)} exactos antes de las{" "}
                  {formatTime(item.hold_expires_at)} para confirmarla.
                </p>
              )}
              <Button tone="plain" busy={busy} onClick={() => void cancel(item.id)}>
                Cancelar cita
              </Button>
            </Notice>
          ))}
        </div>
        <div className="stack">
          {names.data && names.data.businesses.length > 0 && (
            <section className="box">
              <Title icon="home">Reservar en</Title>
              {names.data.businesses.map((item) => (
                <Link
                  key={item.tenant_id}
                  className="mini-card pick"
                  href={`/citas/${item.tenant_id}`}
                >
                  <span className="badge">
                    <Icon name={categoryIcon(item.category)} />
                  </span>
                  <strong>{item.name}</strong>
                  <small>Ver horas</small>
                </Link>
              ))}
            </section>
          )}
          {past && past.length > 0 && (
            <section className="box">
              <Title icon="clock">Anteriores</Title>
              <ul className="lines">
                {past.map((item) => (
                  <li key={item.id}>
                    <strong>{capital(formatDateTime(item.starts_at))}</strong>
                    <span className="soft">
                      {names.data?.branches.get(item.branch_id)}. {STATUS[item.status]}
                    </span>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </div>
      </div>
    </>
  );
}

export default function Page() {
  return (
    <Private>
      <Bookings />
    </Private>
  );
}
