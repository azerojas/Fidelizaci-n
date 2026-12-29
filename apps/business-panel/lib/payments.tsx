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
  qrCustomer,
  qrKind,
  Sheet,
  shortId,
  Tag,
  useAction,
  useFeedback,
  useLoad,
  usePolling,
  Who,
} from "@fidelizacion/ui";
import { useState } from "react";
import { api, type Payment } from "./api";
import { Scanner } from "./scanner";

const FILTERS = [
  ["REVIEW", "Por revisar"],
  ["UNMATCHED", "Sin cliente"],
  ["MATCHED", "Con cliente"],
  ["REFUNDED", "Devueltos"],
] as const;
const TONES: Record<string, string> = { REVIEW: "warn", MATCHED: "ok" };

const walletName = (wallet: string) =>
  wallet === "plin" ? "Plin" : wallet === "yape" ? "Yape" : wallet;

export function Payments({ cashier = false }: { cashier?: boolean }) {
  const { ask, tell } = useFeedback();
  const [status, setStatus] = useState("REVIEW");
  const [scanning, setScanning] = useState<Payment | null>(null);
  const { data, error, reload } = useLoad(
    () => api.get<Payment[]>(`/payments?status=${status}`),
    [status],
  );
  const { busy, error: problem, run, setError } = useAction();
  usePolling(reload, 10_000);
  const confirm = (payment: Payment, customer_id: string) =>
    run(async () => {
      await api.post(`/payments/${payment.id}/confirm`, { customer_id });
      setScanning(null);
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
        <p className="soft">La caja del local los asigna escaneando la tarjeta del cliente.</p>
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
                {item.candidates.length > 0 ? (
                  <Button tone="plain" onClick={() => setScanning(item)}>
                    Escanear tarjeta
                  </Button>
                ) : (
                  <p className="soft">
                    Pide al cliente que abra «Estoy pagando», escriba este monto y toque «Ya pagué».
                  </p>
                )}
              </div>
            )}
          </li>
        ))}
      </ul>
      {scanning && (
        <Sheet
          icon="coins"
          title={`Pago de ${money(scanning.amount_cents)}`}
          onClose={() => setScanning(null)}
        >
          <Alert>{problem}</Alert>
          <Scanner
            key={problem}
            onRead={(value) => {
              const customer = qrCustomer(value);
              if (qrKind(value) !== "card")
                setError("Ese no es el QR de un cliente. Pídele que abra «Mi QR».");
              else if (!scanning.candidates.includes(customer))
                setError(
                  `El cliente ${shortId(customer)} no avisó un pago de este monto en este local.`,
                );
              else void confirm(scanning, customer);
            }}
          />
        </Sheet>
      )}
    </section>
  );
}
