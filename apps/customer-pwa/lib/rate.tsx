"use client";
import { directReviewUrl, Icon, Notice, useLoad } from "@fidelizacion/ui";
import { api, branchesOf } from "./api";

interface Review {
  tenant_id: string;
  branch_id: string;
  url: string;
}

export function Rate({ tenant, business }: { tenant: string; business: string }) {
  const { data } = useLoad(async () => {
    const links = (await api.get<Review[]>("/me/reviews").catch(() => [])).filter(
      (item) => item.tenant_id === tenant,
    );
    const branches = links.length > 1 ? await branchesOf(tenant).catch(() => []) : [];
    return links.map((item) => ({
      ...item,
      place: branches.find((branch) => branch.id === item.branch_id)?.name,
    }));
  }, [tenant]);
  if (!data?.length) return null;
  return (
    <Notice icon="star" title={`¿Qué tal ${business}?`}>
      <p>Deja tus estrellas y tu opinión. Buena o mala, nos sirve.</p>
      <div className="row">
        {data.map((item) => (
          <a
            key={item.branch_id}
            className="button plain"
            href={directReviewUrl(item.url) ?? item.url}
            target="_blank"
            rel="noopener noreferrer"
          >
            <Icon name="star" />
            {item.place ? `Puntuar ${item.place}` : "Puntúanos en Google"}
          </a>
        ))}
      </div>
    </Notice>
  );
}
