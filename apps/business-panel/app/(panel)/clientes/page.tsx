"use client";
import { Alert, Cover, Empty, Field, Loading, Select, useLoad } from "@fidelizacion/ui";
import { useState } from "react";
import { api } from "@/lib/api";
import { type Customer, CustomerTable } from "@/lib/customers";
import { limitOf, mostOf, SEGMENTS, startingThreshold } from "@/lib/segments";

export default function Page() {
  const [query, setQuery] = useState("");
  const [segment, setSegment] = useState("ALL");
  const [threshold, setThreshold] = useState("30");
  const unit = SEGMENTS.find(([value]) => value === segment)?.[2];
  const amount = unit ? limitOf(segment, threshold) : 0;
  const { data, error } = useLoad(
    () => api.get<Customer[]>(`/customers?segment=${segment}&threshold=${amount}`),
    [segment, amount],
  );
  return (
    <>
      <Cover
        icon="people"
        title="Clientes"
        note="Quién te compra, cuánto y desde cuándo no viene."
      />
      <section className="sheet-block">
        <div className="toolbar">
          <Field
            label="Buscar cliente"
            type="search"
            placeholder="Nombre o código"
            autoComplete="off"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
          />
          <Select
            label="Mostrar"
            value={segment}
            onChange={(value) => {
              setSegment(value);
              setThreshold(startingThreshold(value));
            }}
            options={SEGMENTS.map(([value, text]) => [value, text] as const)}
          />
          {unit && (
            <Field
              label={unit}
              type="number"
              min={1}
              max={mostOf(segment)}
              value={threshold}
              onChange={(event) => setThreshold(event.target.value)}
            />
          )}
        </div>
        <Alert>{error}</Alert>
        {!data && !error && <Loading />}
        {data?.length === 0 && (
          <Empty icon="people" title="Nadie en este grupo">
            <p>Los clientes aparecen cuando escanean tu QR y pagan.</p>
          </Empty>
        )}
        {data && data.length > 0 && (
          <CustomerTable key={segment} label="Lista de clientes" rows={data} query={query} />
        )}
      </section>
    </>
  );
}
