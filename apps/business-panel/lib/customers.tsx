"use client";
import {
  Alert,
  Button,
  capital,
  DataTable,
  Empty,
  Form,
  formatDateTime,
  money,
  Sheet,
  shortId,
  TextArea,
  useAction,
  useLoad,
  Who,
} from "@fidelizacion/ui";
import { useState } from "react";
import { api } from "./api";
import { usePanel } from "./panel";

export interface Customer {
  customer_id: string;
  marketing: boolean;
  visits: number;
  spent_cents: number;
  balance: number;
  last_visit_at: string | null;
}

interface Payer {
  customer_id: string;
  name: string;
}

function Write({ customer }: { customer: Customer }) {
  const { business } = usePanel();
  const [message, setMessage] = useState(`Hola, te escribimos de ${business.name}.`);
  const [url, setUrl] = useState<string | null>(null);
  const { busy, error, run } = useAction();
  const prepare = () =>
    run(async () => {
      const path = `/customers/${customer.customer_id}/whatsapp-link`;
      setUrl((await api.post<{ url: string }>(path, { message })).url);
    });
  return (
    <Form onSubmit={prepare}>
      <TextArea
        label="Mensaje"
        maxLength={500}
        required
        value={message}
        onChange={(event) => {
          setMessage(event.target.value);
          setUrl(null);
        }}
      />
      <p className="soft">WhatsApp te mostrará el número del cliente. Queda registrado.</p>
      <Alert>{error}</Alert>
      {url ? (
        <a className="button main" href={url} target="_blank" rel="noopener noreferrer">
          Abrir WhatsApp
        </a>
      ) : (
        <Button type="submit" busy={busy}>
          Preparar mensaje
        </Button>
      )}
    </Form>
  );
}

const PAGE = 12;
const plain = (text: string) => text.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();

export function CustomerTable({
  label,
  rows,
  query,
}: {
  label: string;
  rows: readonly Customer[];
  query?: string;
}) {
  const browse = query !== undefined;
  const [limit, setLimit] = useState(PAGE);
  const [chosen, setChosen] = useState<Customer | null>(null);
  const { data: payers } = useLoad(() => api.get<Payer[]>("/payers").catch(() => []));
  const names = new Map(payers?.map((item) => [item.customer_id, item.name]));
  const nameOf = (id: string) => names.get(id) ?? shortId(id);
  const wanted = plain((query ?? "").trim());
  const found = rows.filter(({ customer_id: id }) =>
    plain(`${nameOf(id)} ${shortId(id)}`).includes(wanted),
  );
  const visible = browse ? found.slice(0, limit) : found;
  return (
    <>
      {browse && (
        <p className="soft" role="status">
          {found.length === 1 ? "1 cliente" : `${found.length} clientes`}
        </p>
      )}
      {found.length === 0 && (
        <Empty icon="search" title="No encontramos a nadie">
          <p>Revisa el nombre o busca por los 6 caracteres de su código.</p>
        </Empty>
      )}
      {found.length > 0 && (
        <DataTable
          label={label}
          rows={visible}
          rowKey={(item) => item.customer_id}
          columns={[
            {
              title: "Cliente",
              kind: "lead",
              cell: ({ customer_id: id }) => (
                <Who name={nameOf(id)} note={names.has(id) ? shortId(id) : undefined} />
              ),
            },
            { title: "Compras", kind: "number", cell: (item) => item.visits },
            { title: "Gastado", kind: "number", cell: (item) => money(item.spent_cents) },
            { title: "Saldo", kind: "number", cell: (item) => item.balance },
            {
              title: "Última compra",
              cell: (item) =>
                item.last_visit_at ? capital(formatDateTime(item.last_visit_at)) : "Ninguna",
            },
            {
              title: "Contacto",
              kind: "action",
              cell: (item) =>
                item.marketing ? (
                  <Button tone="plain" onClick={() => setChosen(item)}>
                    Escribir
                  </Button>
                ) : (
                  <span className="soft">No aceptó mensajes</span>
                ),
            },
          ]}
        />
      )}
      {visible.length < found.length && (
        <Button tone="plain" className="more" onClick={() => setLimit(limit + PAGE)}>
          Mostrar más
        </Button>
      )}
      <p className="soft">
        El nombre es el de su último pago con Yape o Plin y se borra a los 30 días. Sin nombre,
        verás su código.
      </p>
      {chosen && (
        <Sheet
          icon="mail"
          title={`Escribir a ${nameOf(chosen.customer_id)}`}
          onClose={() => setChosen(null)}
        >
          <Write customer={chosen} />
        </Sheet>
      )}
    </>
  );
}
