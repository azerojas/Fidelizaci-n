"use client";
import { Alert, Cover, Empty, formatDateTime, Loading, useLoad } from "@fidelizacion/ui";
import { useEffect } from "react";
import { api, type Notice, type Profile } from "@/lib/api";
import { Push } from "@/lib/push";
import { Private } from "@/lib/shell";

function Notices() {
  const { data, error } = useLoad(async () => {
    const [notices, profile] = await Promise.all([
      api.get<Notice[]>("/me/notices"),
      api.get<Profile>("/me"),
    ]);
    return { notices, names: new Map(profile.businesses.map((b) => [b.tenant_id, b.name])) };
  });
  useEffect(() => {
    if (data?.notices.some((item) => !item.read_at))
      void api.post("/me/notices/read").catch(() => undefined);
  }, [data]);
  return (
    <>
      <Cover icon="bell" title="Avisos" note="Tus premios, citas y promociones." />
      <Alert>{error}</Alert>
      <div className="columns turned">
        <Push />
        <div className="stack">
          {!data && !error && <Loading />}
          {data?.notices.length === 0 && (
            <Empty icon="bell" title="Nada nuevo">
              <p>Aquí verás tus premios, tus citas y las promociones que aceptaste recibir.</p>
            </Empty>
          )}
          <ul className="lines feed">
            {data?.notices.map((item) => (
              <li key={item.id}>
                <div className="between">
                  <h2>{item.title}</h2>
                  {!item.read_at && <span className="tag warn">Nuevo</span>}
                </div>
                <p>{item.body}</p>
                <p className="soft">
                  {data.names.get(item.tenant_id)}, {formatDateTime(item.created_at)}
                </p>
              </li>
            ))}
          </ul>
        </div>
      </div>
    </>
  );
}

export default function Page() {
  return (
    <Private>
      <Notices />
    </Private>
  );
}
