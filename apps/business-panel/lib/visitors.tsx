"use client";
import { Alert, Button, Choice, Empty, Loading, Title, useLoad } from "@fidelizacion/ui";
import Link from "next/link";
import { type ReactNode, useEffect, useState } from "react";
import { api } from "./api";
import { type Customer, CustomerTable } from "./customers";
import { type Week, Weeks } from "./weeks";

const SHORT = 8;
const GROUPS = ["REGULAR", "NEW", "AWAY", "LOST", "NEVER"] as const;
type Group = (typeof GROUPS)[number];

interface Insights {
  groups: Record<Lowercase<Group>, number>;
  came_before: number;
  came_back: number;
  weeks: Week[];
}

const PERIODS = [
  { value: "7", text: "7 días" },
  { value: "30", text: "30 días" },
  { value: "90", text: "90 días" },
];

const explain = (days: number): Record<Group, readonly [string, string]> => ({
  REGULAR: ["Siguen viniendo", `Compraron en los últimos ${days} días y ya los conocías`],
  NEW: ["Nuevos", `Su primera compra fue en los últimos ${days} días`],
  AWAY: ["Se están alejando", `Llevan entre ${days} y ${days * 2} días sin comprar`],
  LOST: ["Dejaron de venir", `Más de ${days * 2} días sin comprar`],
  NEVER: ["Aún no compran", "Tienen tu tarjeta, pero ninguna compra"],
});

function People({ group, days }: { group: Group; days: number }) {
  const { data, error } = useLoad(
    () => api.get<Customer[]>(`/insights/customers?group=${group}&days=${days}`),
    [group, days],
  );
  const [all, setAll] = useState(false);
  const title = explain(days)[group][0];
  const gone = group === "AWAY" || group === "LOST";
  return (
    <section className="sheet-block">
      <div className="between">
        <Title level={3} icon="person">
          {title}
        </Title>
        {gone && data && data.length > 0 && (
          <Link
            className="button main"
            href={`/promociones?grupo=INACTIVE&dias=${group === "LOST" ? days * 2 : days}`}
          >
            Mandarles una promoción
          </Link>
        )}
      </div>
      <Alert>{error}</Alert>
      {!data && !error && <Loading />}
      {data?.length === 0 && (
        <Empty icon="people" title="Nadie en este grupo">
          <p>Prueba con otro grupo o cambia el periodo.</p>
        </Empty>
      )}
      {data && data.length > 0 && (
        <CustomerTable label={title} rows={all ? data : data.slice(0, SHORT)} />
      )}
      {!all && data && data.length > SHORT && (
        <Button tone="plain" onClick={() => setAll(true)}>
          Ver los {data.length}
        </Button>
      )}
    </section>
  );
}

export function Visitors({ side }: { side: ReactNode }) {
  const [group, setGroup] = useState<Group>("REGULAR");
  const [period, setPeriod] = useState("30");
  const days = Number(period);
  const { data: fresh, error } = useLoad(() => api.get<Insights>(`/insights?days=${days}`), [days]);
  const [last, setLast] = useState<Insights | null>(null);
  useEffect(() => {
    if (fresh) setLast(fresh);
  }, [fresh]);
  const data = fresh ?? last;
  const texts = explain(days);
  const started = data?.weeks.some((week) => week.new + week.returning > 0);
  const known = started || Object.values(data?.groups ?? {}).some((total) => total > 0);
  return (
    <>
      <div className="board">
        <div className="stack lead-box">
          <Alert>{error}</Alert>
          {!data && !error && <Loading />}
          {data && started && <Weeks weeks={data.weeks} />}
          {data && !started && (
            <Empty icon="people" title="Aquí verás quiénes vienen">
              <p>Con las primeras compras sabrás quién es nuevo, quién vuelve y quién se aleja.</p>
            </Empty>
          )}
        </div>
        {side}
      </div>
      {data && known && (
        <section className="sheet-block visitors">
          <Title icon="people">Quiénes vienen y quiénes no</Title>
          <div className="glance">
            <p className="returned">
              {data.came_before === 0 ? (
                `Todavía no hay compras en los ${days} días anteriores para comparar.`
              ) : (
                <>
                  <strong>{Math.round((data.came_back / data.came_before) * 100)}%</strong>
                  <span>
                    volvió: {data.came_back} de las {data.came_before} personas que compraron en los{" "}
                    {days} días anteriores.
                  </span>
                </>
              )}
            </p>
            <Choice
              label="Mirar los últimos"
              layout="chips"
              value={period}
              onChange={setPeriod}
              options={PERIODS}
            />
          </div>
          <fieldset className="people-groups">
            <legend className="legend">Elige un grupo para ver quiénes son</legend>
            {GROUPS.map((item) => (
              <label key={item}>
                <input
                  type="radio"
                  name="grupo"
                  value={item}
                  checked={item === group}
                  onChange={() => setGroup(item)}
                />
                <span>{texts[item][0]}</span>
                <strong>{data.groups[item.toLowerCase() as Lowercase<Group>]}</strong>
                <small>{texts[item][1]}</small>
              </label>
            ))}
          </fieldset>
          <People key={`${group}-${days}`} group={group} days={days} />
        </section>
      )}
    </>
  );
}
