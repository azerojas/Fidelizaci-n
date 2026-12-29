"use client";
import {
  Alert,
  Button,
  capital,
  Choice,
  DataTable,
  Empty,
  formatDateTime,
  Loading,
  money,
  shortId,
  Tag,
  Title,
  useAction,
  useFeedback,
  useLoad,
  usePolling,
  Who,
} from "@fidelizacion/ui";
import { useState } from "react";
import { api, type PaymentRequest, type Payment } from "./api";

const FILTERS = [
  ["REVIEW", "Por revisar"],
  ["UNMATCHED", "Sin cliente"],
  ["MATCHED", "Con cliente"],
  ["REFUNDED", "Devueltos"],
] as const;
const TONES: Record<string, string> = { REVIEW: "warn", MATCHED: "ok" };

const walletName = (wallet: string) =>
  ({ plin: "Plin", yape: "Yape", cash: "Efectivo", hand: "Yape o Plin" })[wallet] ?? wallet;

export function PaymentRequests() {
  const { tell } = useFeedback();
  const { data, error, reload } = useLoad(() => api.get<PaymentRequest[]>("/payment-requests"));
  const { busy, error: problem, run } = useAction();
  usePolling(reload, 5_000);
  const answer = (item: PaymentRequest, action: "approve" | "reject") =>
    run(async () => {
      try {
        await api.post(`/payment-requests/${item.id}/${action}`);
        const who = shortId(item.customer_id);
        tell(action === "approve" ? `Sello para el cliente ${who}` : `Rechazaste al cliente ${who}`);
      } finally {
        await reload();
      }
    });
  return (
    <section className="sheet-block" aria-label="Pagos por aprobar">
      <Title icon="coins">Pagos por aprobar</Title>
      <Alert>{error ?? problem}</Alert>
      {data?.length === 0 && (
        <p className="soft">
          Cuando un cliente avise que paga con Yape, Plin o efectivo, aparecerá aquí para que lo
          apruebes.
        </p>
      )}
      {data?.some((item) => !item.cash) && (
        <p>Antes de aprobar un Yape o Plin, comprueba en tu app que el dinero llegó.</p>
      )}
      <ul className="lines">
        {data?.map((item) => (
          <li key={item.id} className="doubt">
            <div>
              <h3 className="number-big">{money(item.amount_cents)}</h3>
              <p className="soft">
                Cliente {shortId(item.customer_id)}, {walletName(item.cash ? "cash" : "hand")}
              </p>
            </div>
            <div className="row">
              <Button disabled={busy} onClick={() => void answer(item, "approve")}>
                Sí pagó, sellar
              </Button>
              <Button tone="plain" disabled={busy} onClick={() => void answer(item, "reject")}>
                No pagó
              </Button>
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}

export function Payments({ cashier = false }: { cashier?: boolean }) {
  const { ask, tell } = useFeedback();
  const [status, setStatus] = useState("REVIEW");
  const { data, error, reload } = useLoad(
    () => api.get<Payment[]>(`/payments?status=${status}`),
    [status],
  );
  const { busy, error: problem, run } = useAction();
  usePolling(reload, 10_000);
  const confirm = (payment: Payment, customer_id: string) =>
    run(async () => {
      await api.post(`/payments/${payment.id}/confirm`, { customer_id });
      tell(`Sello para el cliente ${shortId(customer_id)}`);
      await reload();
    });
  const refund = (payment: Payment) =>
    run(async () => {
      const question = {
        title: `¿Ya devolviste ${money(payment.amount_cents)}?`,
        detail: "Esto solo registra la devolución y quita los sellos de ese pago.",
        action: "Registrar devolución",
        danger: true,
      };
      if (!(await ask(question))) return;
      await api.post(`/payments/${payment.id}/refund`);
      await reload();
    });
  return (
    <section className="sheet-block">
      <Choice
        label="Mostrar"
        layout="chips"
        value={status}
        onChange={setStatus}
        options={FILTERS.map(([value, text]) => ({ value, text }))}
      />
      {!cashier && ["REVIEW", "UNMATCHED"].includes(status) && (
        <p className="soft">La caja del local los asigna al cliente que avisó.</p>
      )}
      <Alert>{error ?? problem}</Alert>
      {!data && !error && <Loading />}
      {data?.length === 0 && (
        <Empty
          icon="coins"
          title={status === "REVIEW" ? "Nada por confirmar" : "No hay pagos aquí"}
        >
          <p>
            {status === "REVIEW"
              ? "Los pagos claros suman su sello solos. Aquí solo verás los dudosos."
              : "Los pagos nuevos aparecen solos."}
          </p>
        </Empty>
      )}
      {!cashier && data && data.length > 0 && (
        <DataTable
          label="Pagos recibidos"
          rows={data}
          rowKey={(item) => item.id}
          columns={[
            {
              title: "Fecha",
              kind: "lead",
              cell: (item) => capital(formatDateTime(item.occurred_at)),
            },
            { title: "Quién pagó", cell: (item) => <Who name={item.payer_name || "Sin nombre"} /> },
            { title: "Billetera", cell: (item) => walletName(item.wallet) },
            {
              title: "Monto",
              kind: "number",
              cell: (item) => <strong>{money(item.amount_cents)}</strong>,
            },
            {
              title: "Estado",
              cell: (item) => (
                <Tag tone={TONES[item.status]}>
                  {FILTERS.find(([value]) => value === item.status)?.[1] ?? item.status}
                </Tag>
              ),
            },
            ...(status === "MATCHED"
              ? [
                  {
                    title: "Acciones",
                    kind: "action" as const,
                    cell: (item: Payment) => (
                      <Button tone="text" disabled={busy} onClick={() => void refund(item)}>
                        Registrar devolución
                      </Button>
                    ),
                  },
                ]
              : []),
          ]}
        />
      )}
      <ul className="lines">
        {(cashier ? data : null)?.map((item) => (
          <li key={item.id} className={item.status === "REVIEW" ? "doubt" : ""}>
            <div>
              <h2 className="number-big">{money(item.amount_cents)}</h2>
              <p className="soft">
                {item.payer_name ? `${item.payer_name}, ` : ""}
                {walletName(item.wallet)}, {formatDateTime(item.occurred_at)}
              </p>
            </div>
            {["REVIEW", "UNMATCHED"].includes(item.status) && (
              <div className="row">
                {item.candidates.map((customer) => (
                  <Button
                    key={customer}
                    disabled={busy}
                    onClick={() => void confirm(item, customer)}
                  >
                    Es el cliente {shortId(customer)}
                  </Button>
                ))}
                {item.candidates.length === 0 && (
                  <p className="soft">
                    Pide al cliente que abra «Estoy pagando», escriba este monto y toque «Ya yapeé y no llegó mi sello».
                  </p>
                )}
              </div>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}
