"use client";
import { Alert, Loading, Title, usePolling, useLoad } from "@fidelizacion/ui";
import Link from "next/link";
import { api, type Branch, type Zone } from "./api";

export const RADII = [200, 300] as const;

function near(zones: readonly Zone[], radius: number) {
  const counts = zones.map((zone) => (radius <= 200 ? zone.within_200 : zone.within_300));
  const known = counts.reduce<number>((sum, item) => sum + (item ?? 0), 0);
  return { known, exact: !counts.includes(null) };
}

export function nearCount(zones: readonly Zone[], radius: number): string {
  const { known, exact } = near(zones, radius);
  return exact ? String(known) : known === 0 ? "1-2" : `${known}+`;
}

export function nearText(zones: readonly Zone[], radius: number): string {
  const { known, exact } = near(zones, radius);
  if (exact) return known === 1 ? "1 cliente" : `${known} clientes`;
  return known === 0 ? "1 o 2 clientes" : `Más de ${known} clientes`;
}

export function useZones() {
  const zones = useLoad(() => api.get<Zone[]>("/nearby"));
  usePolling(zones.reload, 20_000);
  return zones;
}

const short = (count: number | null) => (count === null ? "1-2" : String(count));

function Radar({ zone, name }: { zone: Zone; name: string }) {
  const empty = zone.within_300 === 0;
  return (
    <figure className="radar">
      <svg viewBox="0 0 240 240" aria-hidden="true">
        <circle className="far" cx="120" cy="120" r="114" />
        <circle className="close" cx="120" cy="120" r="76" />
        <circle className={empty ? "wave off" : "wave"} cx="120" cy="120" r="114" />
        <circle className="shop" cx="120" cy="120" r="6" />
        <text x="120" y="98" className="count">
          {short(zone.within_200)}
        </text>
        <text x="120" y="164">
          a 200 m
        </text>
        <text x="120" y="30" className="outer">
          {short(zone.within_300)} a 300 m
        </text>
      </svg>
      <figcaption>
        <strong>{name}</strong>
        <span className="vh">
          {`${nearText([zone], 200)} a 200 metros y ${nearText([zone], 300)} a 300 metros.`}
        </span>
      </figcaption>
    </figure>
  );
}

export function Nearby({ branches }: { branches: readonly Branch[] }) {
  const { data, error } = useZones();
  const total = data?.some((zone) => zone.within_300 !== 0) ?? false;
  return (
    <section className="nearby">
      <Title icon="pin">Cerca de tu local ahora</Title>
      <Alert>{error}</Alert>
      {!data && !error && <Loading />}
      {data?.length === 0 && (
        <>
          <p>
            Marca dónde está tu local. Cuando tus clientes estén a menos de 300 metros con la app
            abierta, lo verás aquí y podrás mandarles una oferta.
          </p>
          <Link className="button main" href="/locales">
            Marcar mi local
          </Link>
        </>
      )}
      {data && data.length > 0 && (
        <>
          <div className="radars">
            {data.map((zone) => (
              <Radar
                key={zone.branch_id}
                zone={zone}
                name={branches.find((item) => item.id === zone.branch_id)?.name ?? "Tu local"}
              />
            ))}
          </div>
          {total ? (
            <Link className="button main" href="/promociones?grupo=NEARBY">
              Mandarles una oferta
            </Link>
          ) : (
            <p>Nadie cerca por ahora. Se actualiza solo.</p>
          )}
          <p className="soft">
            Cuenta a quienes aceptaron compartir su ubicación y abrieron la app hace menos de 15
            minutos. No verás quiénes son.
          </p>
        </>
      )}
    </section>
  );
}
