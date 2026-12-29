"use client";
import {
  Adder,
  Alert,
  Button,
  Choice,
  Cover,
  Field,
  Form,
  Icon,
  Loading,
  newKey,
  QrCode,
  Title,
  useAction,
  useFeedback,
  useLoad,
} from "@fidelizacion/ui";
import { useRef, useState } from "react";
import { api, type Branch, type ReviewLink, type Zone } from "@/lib/api";
import { useConfig } from "@/lib/config";
import { usePanel } from "@/lib/panel";
import { currentPlace, mapLink, parsePlace, type Place } from "@/lib/place";

function PlacePicker({ branch, onSaved }: { branch: Branch; onSaved: () => Promise<void> }) {
  const { tell } = useFeedback();
  const [text, setText] = useState("");
  const { busy, error, run, setError } = useAction();
  const store = async ({ latitude, longitude }: Place, accuracy = 0) => {
    await api.put(`/nearby/${branch.id}`, { latitude, longitude });
    tell(
      accuracy > 50
        ? `Ubicación guardada con poca precisión: ${accuracy} metros. Repite desde un celular o pega las coordenadas.`
        : `Ubicación guardada para ${branch.name}`,
    );
    await onSaved();
  };
  const locate = async () => {
    const place = await currentPlace().catch(() => null);
    if (!place)
      return setError(
        "No pudimos leer tu ubicación. Permítela en el navegador o pega las coordenadas.",
      );
    await run(() => store(place, place.accuracy));
  };
  const paste = () => {
    const place = parsePlace(text);
    if (!place) return setError("No encontramos coordenadas ahí. Ejemplo: -12.12186, -77.03065");
    void run(() => store(place));
  };
  return (
    <div className="stack">
      <Button busy={busy} onClick={() => void locate()}>
        <Icon name="pin" />
        Usar mi ubicación, estoy en el local
      </Button>
      <Form onSubmit={paste}>
        <Field
          label="O pega las coordenadas"
          hint="En Google Maps, haz clic derecho sobre tu local y toca los números para copiarlos."
          placeholder="-12.12186, -77.03065"
          autoComplete="off"
          required
          value={text}
          onChange={(event) => setText(event.target.value)}
        />
        <Alert>{error}</Alert>
        <Button type="submit" tone="plain" busy={busy}>
          Guardar coordenadas
        </Button>
      </Form>
    </div>
  );
}

function PlaceBox({
  branch,
  zone,
  onSaved,
}: {
  branch: Branch;
  zone?: Zone;
  onSaved: () => Promise<void>;
}) {
  const { busy, error, run } = useAction();
  const remove = () =>
    run(async () => {
      await api.remove(`/nearby/${branch.id}`);
      await onSaved();
    });
  return (
    <section className="box">
      <Title icon="pin">Dónde está {branch.name}</Title>
      <p>Sirve para avisarte cuando tus clientes estén a menos de 300 metros.</p>
      {zone && (
        <div className="row">
          <span className="tag ok">Ubicado</span>
          <a href={mapLink(zone)} target="_blank" rel="noopener noreferrer">
            Comprobar en el mapa
          </a>
        </div>
      )}
      <Alert>{error}</Alert>
      <div className="row">
        <Adder
          label={zone ? "Cambiar ubicación" : "Marcar ubicación"}
          title={`Dónde está ${branch.name}`}
          icon="pin"
          add={!zone}
        >
          {(close) => (
            <PlacePicker
              branch={branch}
              onSaved={async () => {
                close();
                await onSaved();
              }}
            />
          )}
        </Adder>
        {zone && (
          <Button tone="text" disabled={busy} onClick={() => void remove()}>
            Quitar ubicación
          </Button>
        )}
      </div>
    </section>
  );
}

function ReviewForm({ branch, onSaved }: { branch: Branch; onSaved: () => Promise<void> }) {
  const { tell } = useFeedback();
  const [url, setUrl] = useState("");
  const { busy, error, run } = useAction();
  const save = () =>
    run(async () => {
      await api.put(`/reviews/${branch.id}`, { url });
      tell("Enlace guardado. Tus clientes ya ven «Puntúanos»");
      await onSaved();
    });
  return (
    <Form onSubmit={save}>
      <Field
        label="Enlace de Google"
        hint="En tu Perfil de Empresa de Google, toca «Pedir reseñas» y copia el enlace. También sirve el de «Compartir» en Google Maps."
        type="url"
        placeholder="https://g.page/r/…/review"
        autoComplete="off"
        maxLength={1000}
        required
        value={url}
        onChange={(event) => setUrl(event.target.value)}
      />
      <p className="soft">
        Google no permite dar premios a cambio de reseñas ni pedirlas solo a los clientes contentos.
      </p>
      <Alert>{error}</Alert>
      <Button type="submit" busy={busy}>
        Guardar enlace
      </Button>
    </Form>
  );
}

function ReviewBox({
  branch,
  link,
  onSaved,
}: {
  branch: Branch;
  link?: ReviewLink;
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
      <Title icon="star">Estrellas en Google Maps</Title>
      <p>
        Quienes ya te compraron verán un botón «Puntúanos» que abre tu ficha de Google para dejar
        sus estrellas.
      </p>
      {link && (
        <div className="row">
          <span className="tag ok">Activo</span>
          <a href={link.url} target="_blank" rel="noopener noreferrer">
            Probar el enlace
          </a>
        </div>
      )}
      <Alert>{error}</Alert>
      <div className="row">
        <Adder
          label={link ? "Cambiar enlace" : "Poner mi enlace"}
          title="Estrellas en Google Maps"
          icon="star"
          add={!link}
        >
          {(close) => (
            <ReviewForm
              branch={branch}
              onSaved={async () => {
                close();
                await onSaved();
              }}
            />
          )}
        </Adder>
        {link && (
          <Button tone="text" disabled={busy} onClick={() => void remove()}>
            Quitar enlace
          </Button>
        )}
      </div>
    </section>
  );
}

function NewBranch({ onDone }: { onDone: (id: string) => Promise<void> }) {
  const [name, setName] = useState("");
  const key = useRef(newKey());
  const { busy, error, run } = useAction();
  const add = () =>
    run(async () => onDone((await api.post<Branch>("/branches", { name }, key.current)).id));
  return (
    <Form onSubmit={add}>
      <Field
        label="Nombre del local"
        maxLength={80}
        required
        value={name}
        onChange={(event) => setName(event.target.value)}
      />
      <Alert>{error}</Alert>
      <Button type="submit" busy={busy}>
        Agregar local
      </Button>
    </Form>
  );
}

export default function Page() {
  const { ask } = useFeedback();
  const { customerUrl } = useConfig();
  const { business } = usePanel();
  const { data, error, reload } = useLoad(async () => {
    const [branches, zones, reviews] = await Promise.all([
      api.get<Branch[]>("/branches"),
      api.get<Zone[]>("/nearby"),
      api.get<ReviewLink[]>("/reviews"),
    ]);
    return { branches, zones, reviews };
  });
  const [chosen, setChosen] = useState<string | null>(null);
  const { busy, error: problem, run } = useAction();
  if (!data) return error ? <Alert>{error}</Alert> : <Loading />;
  const branch = data.branches.find((item) => item.id === chosen) ?? data.branches[0];
  const rotate = (id: string) =>
    run(async () => {
      const question = {
        title: "¿Crear un QR nuevo?",
        detail: "El que ya imprimiste dejará de funcionar.",
        action: "Crear QR nuevo",
        danger: true,
      };
      if (!(await ask(question))) return;
      await api.post(`/branches/${id}/rotate-code`);
      await reload();
    });
  return (
    <>
      <Cover icon="qr" title="Locales y QR" note="El cartel que tus clientes escanean en caja." />
      <Alert>{problem}</Alert>
      {data.branches.length > 1 && branch && (
        <Choice
          label="Local"
          layout="chips"
          value={branch.id}
          onChange={setChosen}
          options={data.branches.map((item) => ({ value: item.id, text: item.name }))}
        />
      )}
      {branch && (
        <div className="split">
          <div className="stack">
            <section className="sheet-block poster">
              <div className="rays" aria-hidden="true" />
              <h2>{business.name}</h2>
              <p>Escanea antes de yapear y tu sello llega solo.</p>
              <QrCode
                value={`${customerUrl}/n/${branch.public_code}`}
                label={`QR de ${branch.name}`}
              />
              <p className="soft">{branch.name}</p>
              <Button onClick={() => window.print()}>Imprimir</Button>
            </section>
            <Button tone="text" disabled={busy} onClick={() => void rotate(branch.id)}>
              Cambiar este QR por uno nuevo
            </Button>
          </div>
          <div className="stack">
            <PlaceBox
              key={branch.id}
              branch={branch}
              zone={data.zones.find((item) => item.branch_id === branch.id)}
              onSaved={reload}
            />
            <ReviewBox
              key={`${branch.id}-review`}
              branch={branch}
              link={data.reviews.find((item) => item.branch_id === branch.id)}
              onSaved={reload}
            />
            <section className="box">
              <Title icon="home">¿Tienes más locales?</Title>
              <p>Cada uno lleva su propio QR y su caja.</p>
              <div className="row">
                <Adder label="Agregar otro local" title="Nuevo local" icon="home">
                  {(close) => (
                    <NewBranch
                      onDone={async (id) => {
                        close();
                        await reload();
                        setChosen(id);
                      }}
                    />
                  )}
                </Adder>
              </div>
            </section>
          </div>
        </div>
      )}
    </>
  );
}
