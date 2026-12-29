"use client";
import { Alert, Button, Logo, Title, useAction, useFeedback } from "@fidelizacion/ui";
import type { ChangeEvent } from "react";
import { api } from "./api";

const SIDE = 256;
const LIMIT = 45_000;

const toBlob = (canvas: HTMLCanvasElement, type: string, quality: number) =>
  new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, type, quality));

async function shrink(file: File): Promise<string | null> {
  const image = await createImageBitmap(file).catch(() => null);
  if (!image) return null;
  const canvas = document.createElement("canvas");
  canvas.width = SIDE;
  canvas.height = SIDE;
  const context = canvas.getContext("2d");
  if (!context) return null;
  const scale = SIDE / Math.max(image.width, image.height);
  const [width, height] = [image.width * scale, image.height * scale];
  context.imageSmoothingQuality = "high";
  context.drawImage(image, (SIDE - width) / 2, (SIDE - height) / 2, width, height);
  image.close();
  for (const type of ["image/webp", "image/jpeg"]) {
    if (type === "image/jpeg") {
      context.globalCompositeOperation = "destination-over";
      context.fillStyle = "#fff";
      context.fillRect(0, 0, SIDE, SIDE);
    }
    for (const quality of [0.92, 0.75, 0.5, 0.3]) {
      const blob = await toBlob(canvas, type, quality);
      if (blob?.type === type && blob.size <= LIMIT) {
        const bytes = new Uint8Array(await blob.arrayBuffer());
        return btoa(Array.from(bytes, (item) => String.fromCharCode(item)).join(""));
      }
    }
  }
  return null;
}

export function LogoForm({
  logo,
  onChange,
}: {
  logo: string | null;
  onChange: (logo: string | null) => void;
}) {
  const { tell } = useFeedback();
  const { busy, error, run, setError } = useAction();
  const upload = async (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    const image = await shrink(file);
    if (!image) return setError("No pudimos leer esa imagen. Usa una foto PNG, JPG o WebP.");
    await run(async () => {
      const saved = await api.put<{ logo_id: string }>("/card-logo", { image });
      onChange(saved.logo_id);
      tell("Logo publicado. Tus clientes ya lo ven.");
    });
  };
  const remove = () =>
    run(async () => {
      await api.remove("/card-logo");
      onChange(null);
      tell("Logo quitado");
    });
  return (
    <section className="sheet-block">
      <Title level={3} icon="camera">
        Tu logo
      </Title>
      <div className="row">
        {logo && <Logo id={logo} />}
        <label className="button plain">
          {busy ? "Subiendo…" : logo ? "Cambiar logo" : "Subir mi logo"}
          <input
            type="file"
            className="vh"
            accept="image/png,image/jpeg,image/webp"
            disabled={busy}
            onChange={(event) => void upload(event)}
          />
        </label>
        {logo && (
          <Button tone="text" disabled={busy} onClick={() => void remove()}>
            Quitar
          </Button>
        )}
      </div>
      <p className="soft">
        PNG, JPG o WebP. Se ve sobre fondo blanco, así que evita la versión en letras blancas.
      </p>
      <Alert>{error}</Alert>
    </section>
  );
}
