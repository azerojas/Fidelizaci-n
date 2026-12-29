"use client";
import {
  Adder,
  Alert,
  Button,
  Choice,
  Cover,
  directReviewUrl,
  Field,
  Form,
  Loading,
  QrCode,
  Title,
  useAction,
  useFeedback,
  useLoad,
} from "@fidelizacion/ui";
import { useState } from "react";
import { api, type Branch, type ReviewLink } from "@/lib/api";
import { NfcBox } from "@/lib/nfc";
import { usePanel } from "@/lib/panel";

function LinkForm({ branch, onSaved }: { branch: Branch; onSaved: () => Promise<void> }) {
  const { tell } = useFeedback();
  const [text, setText] = useState("");
  const { busy, error, run, setError } = useAction();
  const save = () => {
    const url = directReviewUrl(text);
    if (!url)
      return setError(
        "Con ese enlace no podemos abrir el cuadro para opinar. Usa el de «Pedir reseñas», o abre tu negocio en Google Maps desde una computadora y copia la dirección completa de la barra.",
      );
    void run(async () => {
      await api.put(`/reviews/${branch.id}`, { url });
      tell("Listo. Tus clientes ya pueden opinar");
      await onSaved();
    });
  };
  return (
    <Form onSubmit={save}>
      <Field
        label="Enlace de tu negocio en Google"
        hint="En tu Perfil de Empresa de Google, toca «Pedir reseñas» y copia el enlace."
        type="url"
        placeholder="https://g.page/r/…/review"
        autoComplete="off"
        maxLength={1000}
        required
        value={text}
        onChange={(event) => setText(event.target.value)}
      />
      <Alert>{error}</Alert>
      <Button type="submit" busy={busy}>
        Guardar enlace
      </Button>
    </Form>
  );
}

function LinkBox({
  branch,
  url,
  onSaved,
}: {
  branch: Branch;
  url: string;
  onSaved: () => Promise<void>;
}) {
  const { busy, error, run } = useAction();
  const remove = () =>
    run(async () => {
      await api.remove(`/reviews/${branch.id}`);
      await onSaved();
    });
  return (
    <section className="box">
      <Title icon="star">Enlace para opinar</Title>
      <p>Quienes ya te compraron también ven el botón «Puntúanos» en su tarjeta.</p>
      <div className="row">
        <span className="tag ok">Activo</span>
        <a href={url} target="_blank" rel="noopener noreferrer">
          Probar como cliente
        </a>
      </div>
      <p className="soft">
        Google no permite dar premios a cambio de opiniones ni pedirlas solo a los clientes
        contentos.
      </p>
      <Alert>{error}</Alert>
      <div className="row">
        <Adder label="Cambiar enlace" title="Enlace para opinar" icon="star" add={false}>
          {(close) => (
            <LinkForm
              branch={branch}
              onSaved={async () => {
                close();
                await onSaved();
              }}
            />
          )}
        </Adder>
        <Button tone="text" disabled={busy} onClick={() => void remove()}>
          Quitar enlace
        </Button>
      </div>
    </section>
  );
}

export default function Page() {
  const { business } = usePanel();
  const { data, error, reload } = useLoad(async () => {
    const [branches, links] = await Promise.all([
      api.get<Branch[]>("/branches"),
      api.get<ReviewLink[]>("/reviews"),
    ]);
    return { branches, links };
  });
  const [chosen, setChosen] = useState<string | null>(null);
  if (!data) return error ? <Alert>{error}</Alert> : <Loading />;
  const branch = data.branches.find((item) => item.id === chosen) ?? data.branches[0];
  const stored = data.links.find((item) => item.branch_id === branch?.id)?.url;
  const url = stored && directReviewUrl(stored);
  return (
    <>
      <Cover
        icon="star"
        title="Opiniones"
        note="Tus clientes escanean o acercan su celular y escriben su opinión."
      />
      {data.branches.length > 1 && branch && (
        <Choice
          label="Local"
          layout="chips"
          value={branch.id}
          onChange={setChosen}
          options={data.branches.map((item) => ({ value: item.id, text: item.name }))}
        />
      )}
      {branch && !url && (
        <section key={branch.id} className="box narrow">
          <Title icon="star">Conecta tu negocio</Title>
          <p>
            {stored
              ? "El enlace que guardaste solo abre el mapa. Pon uno que abra directo el cuadro para opinar."
              : "Pega tu enlace una sola vez y tendrás tu QR y tu tarjeta NFC."}
          </p>
          <LinkForm branch={branch} onSaved={reload} />
        </section>
      )}
      {branch && url && (
        <div className="split">
          <section className="sheet-block poster">
            <div className="rays" aria-hidden="true" />
            <h2>{business.name}</h2>
            <p>Escanea y déjanos tu opinión.</p>
            <QrCode value={url} label={`QR para opinar sobre ${branch.name}`} />
            <p className="soft">{branch.name}</p>
            <Button onClick={() => window.print()}>Imprimir</Button>
          </section>
          <div className="stack">
            <NfcBox key={url} url={url} />
            <LinkBox key={branch.id} branch={branch} url={url} onSaved={reload} />
          </div>
        </div>
      )}
    </>
  );
}
