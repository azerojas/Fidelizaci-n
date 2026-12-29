"use client";
import { Alert, Loading, Title, useLoad } from "@fidelizacion/ui";
import Link from "next/link";
import { use } from "react";
import { api, joinBusiness } from "@/lib/api";
import { Login } from "@/lib/login";
import { Pay } from "@/lib/pay";
import { useSession } from "@/lib/session";
import { Private } from "@/lib/shell";

interface PublicBranch {
  business_name: string;
  category: string;
  branch_name: string;
  branch_token: string;
}

function Joined({ code, branch }: { code: string; branch: PublicBranch }) {
  const { data, error } = useLoad(() => joinBusiness(code));
  if (error) return <Alert>{error}</Alert>;
  if (!data) return <Loading />;
  const item = { id: code, name: branch.branch_name, branch_token: branch.branch_token };
  const business = {
    tenant_id: data.tenant_id,
    name: branch.business_name,
    category: branch.category,
  };
  return <Pay business={business} branches={[item]} />;
}

export default function Page({ params }: { params: Promise<{ code: string }> }) {
  const { code } = use(params);
  const { session } = useSession();
  const { data, error } = useLoad(
    () => api.get<PublicBranch>(`/public/branches/${encodeURIComponent(code)}`),
    [code],
  );
  if (error)
    return (
      <main className="page">
        <Title level={1} icon="qr">
          Este QR no funciona
        </Title>
        <p>Puede que el negocio lo haya cambiado. Pide el QR actual en caja.</p>
        <Alert>{error}</Alert>
        <Link href="/">Ir a mis tarjetas</Link>
      </main>
    );
  if (!data || session === undefined)
    return (
      <main className="page">
        <Loading />
      </main>
    );
  if (session === null)
    return <Login branchCode={code} business={data.business_name} category={data.category} />;
  return (
    <Private>
      <Joined code={code} branch={data} />
    </Private>
  );
}
