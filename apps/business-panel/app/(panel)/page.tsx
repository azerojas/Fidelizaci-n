"use client";
import {
  Alert,
  capital,
  categoryIcon,
  Cover,
  dayTitle,
  formatDateTime,
  formatTime,
  Icon,
  limaDay,
  Loading,
  money,
  Tag,
  Title,
  useLoad,
} from "@fidelizacion/ui";
import Link from "next/link";
import { api, type Booking, type Branch, type Device, type Payment, type Program } from "@/lib/api";
import { Nearby } from "@/lib/nearby";
import { usePanel } from "@/lib/panel";
import { Visitors } from "@/lib/visitors";

const STATUS: Record<string, readonly [string, string]> = {
  CONFIRMED: ["Confirmada", "ok"],
  COMPLETED: ["Atendida", ""],
  NO_SHOW: ["No asistió", "warn"],
};

export default function Page() {
  const { business } = usePanel();
  const { data, error } = useLoad(async () => {
    const [programs, devices, sources, review, bookings, branches, matched] = await Promise.all([
      api.get<Program[]>("/programs"),
      api.get<Device[]>("/devices"),
      api.get<unknown[]>("/payment-sources"),
      api.get<Payment[]>("/payments?status=REVIEW"),
      api.get<Booking[]>(`/bookings?day=${limaDay()}`),
      api.get<Branch[]>("/branches"),
      api.get<Payment[]>("/payments?status=MATCHED"),
    ]);
    return { programs, devices, sources, review, bookings, branches, matched };
  });
  if (!data) return error ? <Alert>{error}</Alert> : <Loading />;
  const steps = [
    ["Diseña tu tarjeta y agrega un premio", "/programa", data.programs.length > 0],
    ["Imprime el QR de tu local y ponlo en caja", "/locales", false],
    ["Autoriza una caja y a tu cajero", "/equipo", data.devices.length > 0],
    ["Conecta tus pagos con Yape y Plin", "/pagos", data.sources.length > 0],
  ] as const;
  const today = data.bookings
    .filter((item) => item.status in STATUS)
    .sort((a, b) => a.starts_at.localeCompare(b.starts_at));
  const next = today.findIndex((item) => item.status === "CONFIRMED");
  const first = Math.max(Math.min(next < 0 ? today.length : next, today.length - 5), 0);
  return (
    <>
      <Cover
        icon={categoryIcon(business.category)}
        title={business.name}
        note={capital(dayTitle(limaDay()))}
      />
      {!steps.every(([, , done], index) => done || index === 1) && (
        <section className="box">
          <Title icon="star">Da tu primer sello en 4 pasos</Title>
          <ol className="steps">
            {steps.map(([text, href, done]) => (
              <li key={href} className={done ? "done" : ""}>
                <span className="number-cell">{done && <Icon name="check" />}</span>
                <span className="text">
                  {text}
                  {done && <span className="vh"> (hecho)</span>}
                </span>
                <Link href={href}>{done ? "Revisar" : "Abrir"}</Link>
              </li>
            ))}
          </ol>
        </section>
      )}
      {data.review.length > 0 && (
        <section className="notice warn pending">
          <div>
            <Title icon="bell">
              {data.review.length === 1
                ? "1 pago por confirmar"
                : `${data.review.length} pagos por confirmar`}
            </Title>
            <p>
              El último es de {money(data.review[0]!.amount_cents)}, a las{" "}
              {formatTime(data.review[0]!.occurred_at)}.
            </p>
          </div>
          <Link className="button plain" href="/pagos">
            Ver pagos
          </Link>
        </section>
      )}
      <Visitors side={<Nearby branches={data.branches} />} />
      <div className="split even">
        <section className="box">
          <Title icon="coins">Últimos pagos con sello</Title>
          {data.matched.length === 0 ? (
            <p className="soft">Cuando un pago sume su sello, aparecerá aquí.</p>
          ) : (
            <ul className="lines">
              {data.matched.slice(0, 5).map((item) => (
                <li key={item.id}>
                  <span className="number-big">{money(item.amount_cents)}</span>
                  <span className="soft">{formatDateTime(item.occurred_at)}</span>
                </li>
              ))}
            </ul>
          )}
          <Link href="/pagos">Ver todos los pagos</Link>
        </section>
        <section className="box">
          <Title icon="calendar">Citas de hoy</Title>
          {today.length === 0 ? (
            <p className="soft">No tienes citas para hoy.</p>
          ) : (
            <ul className="lines">
              {today.slice(first, first + 5).map((item) => (
                <li key={item.id}>
                  <span className="number-big">{formatTime(item.starts_at)}</span>
                  <Tag tone={STATUS[item.status]![1]}>
                    {STATUS[item.status]![0]}
                  </Tag>
                </li>
              ))}
            </ul>
          )}
          <Link href="/agenda">Ver todas las citas</Link>
        </section>
      </div>
    </>
  );
}
