"use client";
import {
  Adder,
  Alert,
  Button,
  Cover,
  DataTable,
  Empty,
  Field,
  Form,
  formatTime,
  Loading,
  newKey,
  optionsOf,
  Select,
  Sheet,
  Tag,
  Title,
  useAction,
  useFeedback,
  useLoad,
  Who,
} from "@fidelizacion/ui";
import { useRef, useState } from "react";
import { api, type Branch, type Device, type Staff } from "@/lib/api";
import { usePanel } from "@/lib/panel";

const ROLES = { owner: "Dueño", admin: "Administrador", cashier: "Caja" };
const STATUS = { PENDING: "Falta activar", ACTIVE: "Activo", DISABLED: "Sin acceso" };

function NewMember({ branches, onDone }: { branches: Branch[]; onDone: () => Promise<void> }) {
  const { session } = usePanel();
  const [role, setRole] = useState<"cashier" | "admin">("cashier");
  const [name, setName] = useState("");
  const [contact, setContact] = useState("");
  const [branch, setBranch] = useState(branches[0]?.id ?? "");
  const key = useRef(newKey());
  const { busy, error, run } = useAction();
  const add = () =>
    run(async () => {
      const extra = role === "admin" ? { email: contact } : { phone: contact, branch_id: branch };
      await api.post("/staff", { role, name, ...extra }, key.current);
      key.current = newKey();
      setName("");
      setContact("");
      await onDone();
    });
  return (
    <Form onSubmit={add}>
      {session.role === "owner" && (
        <Select
          label="Qué hará"
          value={role}
          onChange={(value) => {
            setRole(value as typeof role);
            setContact("");
          }}
          options={[
            ["cashier", "Atender en caja"],
            ["admin", "Administrar el negocio"],
          ]}
        />
      )}
      <Field
        label="Nombre"
        maxLength={80}
        required
        value={name}
        onChange={(event) => setName(event.target.value)}
      />
      {role === "cashier" ? (
        <>
          <Field
            label="Celular"
            type="tel"
            required
            hint="Impide que se sume sellos a su propia tarjeta."
            value={contact}
            onChange={(event) => setContact(event.target.value)}
          />
          <Select
            label="Local"
            value={branch}
            onChange={setBranch}
            options={optionsOf(branches)}
          />
        </>
      ) : (
        <Field
          label="Correo"
          type="email"
          required
          value={contact}
          onChange={(event) => setContact(event.target.value)}
        />
      )}
      <Alert>{error}</Alert>
      <Button type="submit" busy={busy}>
        Agregar
      </Button>
    </Form>
  );
}

const TONES: Record<string, string> = { ACTIVE: "ok", PENDING: "warn" };

function NewDevice({ branches }: { branches: Branch[] }) {
  const [name, setName] = useState("Caja 1");
  const [branch, setBranch] = useState(branches[0]?.id ?? "");
  const [code, setCode] = useState<{ code: string; expires_at: string } | null>(null);
  const { busy, error, run } = useAction();
  const create = () =>
    run(async () => setCode(await api.post("/devices/enrollments", { branch_id: branch, name })));
  return (
    <Form onSubmit={create}>
      <Field
        label="Nombre del equipo"
        maxLength={80}
        required
        value={name}
        onChange={(event) => setName(event.target.value)}
      />
      <Select
        label="Local"
        value={branch}
        onChange={setBranch}
        options={optionsOf(branches)}
      />
      <Alert>{error}</Alert>
      {code && (
        <p role="status" className="reveal">
          Antes de las {formatTime(code.expires_at)}, abre este panel en el equipo de caja, elige
          «Esta es una caja» y escribe <code>{code.code}</code>
        </p>
      )}
      <Button type="submit" busy={busy}>
        Crear código
      </Button>
    </Form>
  );
}

export default function Page() {
  const { ask } = useFeedback();
  const { session } = usePanel();
  const { data, error, reload } = useLoad(async () => {
    const [staff, devices, branches] = await Promise.all([
      api.get<Staff[]>("/staff"),
      api.get<Device[]>("/devices"),
      api.get<Branch[]>("/branches"),
    ]);
    return { staff, devices, branches };
  });
  const [invited, setInvited] = useState<{ name: string; text: string } | null>(null);
  const { busy, error: problem, run } = useAction();
  if (!data) return error ? <Alert>{error}</Alert> : <Loading />;
  const branchName = (id: string | null) => data.branches.find((item) => item.id === id)?.name;
  const invite = (member: Staff) =>
    run(async () => {
      const result = await api.post<{ activation_code: string | null }>(
        `/staff/${member.id}/invitation`,
      );
      setInvited({
        name: member.name,
        text: result.activation_code
          ? `Usuario ${member.login_code}, código ${result.activation_code}. Vence en 24 horas.`
          : "Le enviamos la invitación por correo. Vence en 24 horas.",
      });
    });
  const act = (title: string, action: string, path: string) =>
    run(async () => {
      if (!(await ask({ title, action, danger: true }))) return;
      await api.post(path);
      await reload();
    });
  const manageable = (member: Staff) =>
    member.id !== session.id &&
    member.status !== "DISABLED" &&
    (member.role === "cashier" || (member.role === "admin" && session.role === "owner"));
  return (
    <>
      <Cover icon="person" title="Equipo y cajas" note="Quién entra y desde qué equipos." />
      <Alert>{problem}</Alert>
      <section className="sheet-block manage">
        <Title icon="people">Personas</Title>
        <Adder label="Agregar persona" title="Nueva persona" icon="person">
          {(close) => (
            <NewMember
              branches={data.branches}
              onDone={async () => {
                close();
                await reload();
              }}
            />
          )}
        </Adder>
        <DataTable
          label="Personas del equipo"
          rows={data.staff}
          rowKey={(member) => member.id}
          columns={[
            { title: "Nombre", kind: "lead", cell: (member) => <Who name={member.name} /> },
            { title: "Función", cell: (member) => ROLES[member.role] },
            {
              title: "Local",
              cell: (member) => (member.branch_id ? branchName(member.branch_id) : "Todos"),
            },
            { title: "Usuario", cell: (member) => member.login_code ?? "Entra con su correo" },
            {
              title: "Estado",
              cell: (member) => (
                <Tag tone={TONES[member.status]}>{STATUS[member.status]}</Tag>
              ),
            },
            {
              title: "Acciones",
              kind: "action",
              cell: (member) =>
                manageable(member) && (
                  <div className="row">
                    {(member.role === "cashier" || member.status === "PENDING") && (
                      <Button tone="plain" disabled={busy} onClick={() => void invite(member)}>
                        {member.status === "PENDING" ? "Activar" : "Cambiar PIN"}
                      </Button>
                    )}
                    <Button
                      tone="text"
                      disabled={busy}
                      onClick={() =>
                        void act(
                          `¿Quitar el acceso a ${member.name}?`,
                          "Quitar acceso",
                          `/staff/${member.id}/disable`,
                        )
                      }
                    >
                      Quitar acceso
                    </Button>
                  </div>
                ),
            },
          ]}
        />
      </section>
      <section className="sheet-block manage">
        <Title icon="till">Cajas autorizadas</Title>
        <Adder label="Autorizar una caja" title="Nueva caja" icon="till">
          {() => <NewDevice branches={data.branches} />}
        </Adder>
        {data.devices.length === 0 ? (
          <Empty icon="till" title="Todavía no hay cajas">
            <p>Autoriza el celular o la tablet del mostrador para empezar a sellar.</p>
          </Empty>
        ) : (
          <DataTable
            label="Cajas autorizadas"
            rows={data.devices}
            rowKey={(item) => item.id}
            columns={[
              { title: "Equipo", kind: "lead", cell: (item) => item.name },
              { title: "Local", cell: (item) => branchName(item.branch_id) },
              {
                title: "Estado",
                cell: (item) => (
                  <Tag tone={item.status === "ACTIVE" ? "ok" : ""}>
                    {item.status === "ACTIVE" ? "Autorizada" : "Desautorizada"}
                  </Tag>
                ),
              },
              {
                title: "Acciones",
                kind: "action",
                cell: (item) =>
                  item.status === "ACTIVE" && (
                    <Button
                      tone="text"
                      disabled={busy}
                      onClick={() =>
                        void act(
                          `¿Desautorizar ${item.name}?`,
                          "Desautorizar",
                          `/devices/${item.id}/revoke`,
                        )
                      }
                    >
                      Desautorizar
                    </Button>
                  ),
              },
            ]}
          />
        )}
      </section>
      {invited && (
        <Sheet
          icon="lock"
          title={`Acceso de ${invited.name}`}
          closeText="Listo"
          onClose={() => setInvited(null)}
        >
          <p role="status" className="reveal">
            {invited.text}
          </p>
        </Sheet>
      )}
    </>
  );
}
