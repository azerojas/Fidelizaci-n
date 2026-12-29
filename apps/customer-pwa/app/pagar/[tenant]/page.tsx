"use client";
import { Alert, Empty, Loading, useLoad } from "@fidelizacion/ui";
import { use } from "react";
import { api, branchesOf, type Profile } from "@/lib/api";
import { Pay } from "@/lib/pay";
import { Private } from "@/lib/shell";

function Content({ tenant }: { tenant: string }) {
  const { data, error } = useLoad(async () => {
    const [profile, branches] = await Promise.all([api.get<Profile>("/me"), branchesOf(tenant)]);
    const business = profile.businesses.find((item) => item.tenant_id === tenant);
    return { business, branches };
  }, [tenant]);
  if (error) return <Alert>{error}</Alert>;
  if (!data) return <Loading />;
  if (!data.business)
    return (
      <Empty icon="qr" title="Todavía no tienes tarjeta aquí">
        <p>Escanea el QR que está en la caja del negocio.</p>
      </Empty>
    );
  return <Pay business={data.business} branches={data.branches} />;
}

export default function Page({ params }: { params: Promise<{ tenant: string }> }) {
  const { tenant } = use(params);
  return (
    <Private>
      <Content tenant={tenant} />
    </Private>
  );
}
