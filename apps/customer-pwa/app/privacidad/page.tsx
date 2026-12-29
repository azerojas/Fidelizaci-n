import { Title } from "@fidelizacion/ui";
import Link from "next/link";

export default function Page() {
  return (
    <main className="page">
      <Title level={1} icon="shield">
        Cómo usamos tus datos
      </Title>
      <p>
        <strong>Texto en borrador.</strong> Falta la revisión legal y los datos del responsable
        antes de publicarlo.
      </p>
      <Title icon="book">Qué guardamos</Title>
      <p>
        Tu celular cifrado, los negocios donde tienes tarjeta, tus sellos, tus pagos en esos
        negocios y tus citas. Cada negocio ve solo lo suyo.
      </p>
      <Title icon="heart">Para qué</Title>
      <p>
        Para sumar tus sellos, entregarte premios y manejar tus citas. Las promociones solo llegan
        si las aceptas, y puedes dejar de aceptarlas en Privacidad y ajustes.
      </p>
      <Title icon="pin">Tu ubicación</Title>
      <p>
        Solo se usa si la activas en Privacidad y ajustes para un negocio, y solo mientras tienes la app abierta.
        Calculamos a qué distancia estás de sus locales y descartamos el punto exacto. El negocio ve
        cuántos clientes hay cerca, nunca quiénes son.
      </p>
      <Title icon="clock">Cuánto tiempo</Title>
      <p>
        El nombre que aparece en un pago se borra a los 30 días. La distancia a un local deja de
        usarse a los 15 minutos.
      </p>
      <Title icon="check">Tus derechos</Title>
      <p>En Privacidad y ajustes puedes cambiar tus permisos o borrar tus datos.</p>
      <Link href="/">Volver</Link>
    </main>
  );
}
