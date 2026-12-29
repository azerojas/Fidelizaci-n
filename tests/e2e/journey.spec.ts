import AxeBuilder from "@axe-core/playwright";
import { type BrowserContext, expect, type Page, test } from "@playwright/test";
import { email, PANEL, Phone, phone, PWA, readQr, received, totp } from "./support.ts";

const PASSWORD = "mis sellos llegan solitos 42";

const REVIEW = "https://g.page/r/CabcdEFGH/review";
const TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"];

async function shot(page: Page, name: string) {
  const directory = process.env.SHOTS;
  await page.emulateMedia({ reducedMotion: "reduce" });
  for (const colorScheme of ["light", "dark"] as const) {
    await page.evaluate((theme) => {
      document.documentElement.dataset.theme = theme;
    }, colorScheme);
    const { violations } = await new AxeBuilder({ page }).withTags(TAGS).analyze();
    const found = violations.map((item) => [item.id, ...item.nodes.map((node) => node.html)]);
    expect.soft(found, `accesibilidad de ${name} en ${colorScheme}`).toEqual([]);
    if (directory)
      await page.screenshot({ path: `${directory}/${name}-${colorScheme}.png`, fullPage: true });
  }
  for (const text of ["large", "normal"]) {
    const spill = await page.evaluate((size) => {
      document.documentElement.dataset.text = size;
      return document.documentElement.scrollWidth - document.documentElement.clientWidth;
    }, text);
    expect.soft(spill, `desborde de ${name} con letra ${text}`).toBeLessThanOrEqual(0);
  }
}

async function wide(page: Page, name: string) {
  const before = page.viewportSize()!;
  await page.setViewportSize({ width: 1366, height: 800 });
  await shot(page, name);
  await page.setViewportSize(before);
}

async function openBusiness(context: BrowserContext, name: string): Promise<Page> {
  const page = await context.newPage();
  const address = email();
  await page.goto(`${PANEL}/registro`);
  await page.getByLabel("Nombre del negocio").fill(name);
  await page.getByLabel("Tu nombre").fill("Rosa");
  await page.getByLabel("Correo").fill(address);
  await page.getByRole("button", { name: "Continuar" }).click();
  await page.getByLabel("Código").fill(await received(address));
  await page.getByLabel("Crea una contraseña").fill(PASSWORD);
  await page.getByRole("button", { name: "Crear mi cuenta" }).click();
  const secret = await page.locator("code").innerText();
  await page.getByLabel("Número de 6 dígitos").fill(totp(secret));
  await page.getByRole("button", { name: "Entrar" }).click();
  await expect(page.getByRole("heading", { level: 1, name })).toBeVisible();
  return page;
}

async function go(page: Page, link: string) {
  await page.getByRole("navigation").getByRole("link", { name: link }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(link);
}

const logoImage = async (page: Page) =>
  Buffer.from(
    await page.evaluate(() => {
      const canvas = document.createElement("canvas");
      canvas.width = canvas.height = 600;
      const context = canvas.getContext("2d")!;
      context.fillStyle = "#7a1f3d";
      context.arc(300, 300, 280, 0, 7);
      context.fill();
      context.fillStyle = "#ffd27a";
      context.font = "bold 380px sans-serif";
      context.textAlign = "center";
      context.fillText("Q", 300, 430);
      return canvas.toDataURL("image/png").split(",")[1]!;
    }),
    "base64",
  );

async function form(page: Page, open: string | RegExp) {
  await page.getByRole("button", { name: open, exact: typeof open === "string" }).click();
  return page.getByRole("dialog");
}

async function design(page: Page, choices: Record<string, string>) {
  for (const [part, name] of Object.entries(choices)) {
    await page.getByRole("button", { name: part, exact: true }).click();
    await page.getByRole("radio", { name }).check();
  }
}

async function program(page: Page, reward: string, cost: string) {
  await go(page, "Mi tarjeta");
  await page.getByRole("button", { name: "Logo y frase" }).click();
  await page.getByLabel("Subir mi logo").setInputFiles({
    name: "logo.png",
    mimeType: "image/png",
    buffer: await logoImage(page),
  });
  await expect(page.locator(".preview .logo img")).toBeVisible();
  await page.getByLabel("Frase de tu tarjeta").fill("Tostamos cada mañana");
  await design(page, { Forma: "Hoja", Color: "Verde botella", Acabado: "Ondas", Iconos: "Pizza" });
  await page.getByLabel("Veces que un cliente puede sumar al día").fill("20");
  await page.getByRole("button", { name: "Publicar tarjeta" }).click();
  await page.getByRole("button", { name: "Premios", exact: true }).click();
  const sheet = await form(page, "Agregar premio");
  await expect(sheet.getByLabel("Premio", { exact: true })).toBeFocused();
  await sheet.getByLabel("Premio", { exact: true }).fill(reward);
  await sheet.getByLabel("Sellos que cuesta").fill(cost);
  await shot(page, "panel-premio-nuevo");
  await sheet.getByRole("button", { name: "Agregar premio" }).click();
  await expect(page.getByText(`Premio agregado: ${reward}`)).toBeVisible();
}

async function openTill(context: BrowserContext, owner: Page): Promise<Page> {
  await go(owner, "Equipo y cajas");
  await form(owner, "Agregar persona");
  await shot(owner, "panel-persona-nueva");
  await owner.getByLabel("Nombre", { exact: true }).fill("Luis");
  await owner.getByLabel("Celular").fill(phone());
  await owner.getByRole("button", { name: "Agregar", exact: true }).click();
  await owner.getByRole("button", { name: "Activar" }).click();
  const text = await owner.getByText(/Usuario \d{6}, código \d{8}/).innerText();
  const [, user, activation] = /Usuario (\d{6}), código (\d{8})/.exec(text)!;
  await owner.getByRole("button", { name: "Listo" }).click();
  await form(owner, "Autorizar una caja");
  await owner.getByRole("button", { name: "Crear código" }).click();
  const code = await owner.locator("code").innerText();
  await owner.getByRole("button", { name: "Cerrar", exact: true }).click();
  const till = await context.newPage();
  await till.goto(`${PANEL}/caja`);
  await till.getByRole("button", { name: "Autorizar este equipo" }).click();
  await till.getByLabel("Código del equipo").fill(code);
  await till.getByRole("button", { name: "Autorizar este equipo" }).click();
  await till.getByRole("button", { name: "Es mi primera vez" }).click();
  await till.getByLabel("Usuario").fill(user!);
  await till.getByLabel("Código de activación").fill(activation!);
  await till.getByLabel("Crea un PIN").fill("284913");
  await till.getByRole("button", { name: "Abrir caja" }).click();
  await expect(till.getByRole("heading", { name: "Pagos por aprobar" })).toBeVisible();
  return till;
}

async function scan(till: Page, value: string) {
  const prizes = till.getByRole("button", { name: "Entregar premio", exact: true });
  if (await prizes.isVisible()) await prizes.click();
  await till.getByLabel("O usa un lector de QR").fill(value);
  await till.getByRole("button", { name: "Leer" }).click();
}

async function branchUrl(owner: Page): Promise<string> {
  await go(owner, "Locales y QR");
  return readQr(owner, /^QR de/);
}

test("un negocio y su cliente, de la primera visita al premio y la red", async ({ browser }) => {
  const options = { permissions: [], viewport: { width: 1280, height: 860 } };
  const mobile = { viewport: { width: 360, height: 740 }, deviceScaleFactor: 2 };
  const [owners, tills, others, otherTills, customers] = await Promise.all([
    browser.newContext(options),
    browser.newContext(mobile),
    browser.newContext(options),
    browser.newContext(mobile),
    browser.newContext(mobile),
  ]);
  const problems: string[] = [];
  for (const context of [owners, tills, others, otherTills, customers])
    context.on("console", (message) => {
      if (message.type() === "error" && /Content Security|hydrat/i.test(message.text()))
        problems.push(message.text());
    });

  const owner = await test.step("alta del negocio con segundo factor", () =>
    openBusiness(owners, "Café Quilla"));
  await shot(owner, "panel-inicio");
  await program(owner, "Café gratis", "3");
  await shot(owner, "panel-programa");
  await owner.getByRole("button", { name: "Diseño", exact: true }).click();
  await shot(owner, "panel-diseno");
  const till = await test.step("caja autorizada", () => openTill(tills, owner));
  await shot(owner, "panel-equipo");
  const url = await branchUrl(owner);
  expect(url).toMatch(/^http:\/\/localhost:3000\/n\/[0-9a-f]{16}$/);
  await form(owner, "Marcar ubicación");
  await owner.getByLabel("O pega las coordenadas").fill("-12.12186, -77.03065");
  await owner.getByRole("button", { name: "Guardar coordenadas" }).click();
  await expect(owner.getByText("Ubicado", { exact: true })).toBeVisible();
  await shot(owner, "panel-qr");
  await test.step("QR y NFC para opinar en Google", async () => {
    await go(owner, "Opiniones");
    const link = owner.getByLabel("Enlace de tu negocio en Google");
    const store = owner.getByRole("button", { name: "Guardar enlace" });
    for (const wrong of ["https://evil.example/review", "https://maps.app.goo.gl/abc123"]) {
      await link.fill(wrong);
      await store.click();
      await expect(owner.getByText("no podemos abrir el cuadro para opinar")).toBeVisible();
    }
    await shot(owner, "panel-opiniones-nuevo");
    await link.fill(REVIEW.replace("/review", ""));
    await store.click();
    await expect(owner.getByText("Activo", { exact: true })).toBeVisible();
    expect(await readQr(owner, /^QR para opinar/)).toBe(REVIEW);
    await shot(owner, "panel-opiniones");
    await expect(owner.getByRole("button", { name: "Grabar tarjeta NFC" })).toHaveCount(0);
    const android = await owners.newPage();
    await android.addInitScript(() => {
      const seen: unknown[] = [];
      class NDEFReader {
        async write(message: unknown) {
          seen.push(message);
        }
        async makeReadOnly() {
          seen.push("locked");
        }
      }
      Object.assign(window, { NDEFReader, seen });
    });
    await android.goto(`${PANEL}/opiniones`);
    await android.getByRole("button", { name: "Grabar tarjeta NFC" }).click();
    await expect(android.getByText("Tarjeta grabada")).toBeVisible();
    await android.getByRole("button", { name: "Bloquear para que nadie la cambie" }).click();
    await android.getByRole("button", { name: "Bloquear tarjeta", exact: true }).click();
    await expect(android.getByText("Tarjeta bloqueada")).toBeVisible();
    expect(await android.evaluate(() => (window as unknown as { seen: unknown }).seen)).toEqual([
      { records: [{ recordType: "url", data: REVIEW }] },
      "locked",
    ]);
    await android.close();
  });

  const customer = await customers.newPage();
  const number = phone();
  await test.step("cliente entra con el QR del local", async () => {
    await customer.goto(url);
    await shot(customer, "pwa-login");
    await wide(customer, "pc-login");
    await customer.getByLabel("Celular", { exact: true }).fill(number);
    await customer.getByRole("checkbox").check();
    await customer.getByRole("button", { name: "Enviarme el código" }).click();
    await customer.getByLabel("Código").fill(await received(`+51${number}`));
    await customer.getByRole("button", { name: "Entrar" }).click();
    await expect(customer.getByRole("heading", { level: 1 })).toHaveText("Mi tarjeta");
    await expect(customer.locator(".stamp-card").getByText("Café Quilla")).toBeVisible();
    await expect(customer.getByText("Te faltan 3 sellos")).toBeVisible();
    await expect(customer.getByRole("button", { name: "Cambiar de tarjeta" })).toHaveCount(0);
    await shot(customer, "pwa-escaneo");
    await customer.getByRole("button", { name: "Estoy pagando" }).click();
    await expect(customer.getByRole("heading", { level: 1 })).toHaveText("¿Cuánto vas a pagar?");
  });

  await test.step("sin celular conectado, la caja ve el aviso de Yape", async () => {
    await customer.getByLabel("Monto en soles").fill("5");
    await customer.getByRole("button", { name: "Pagar con Yape o Plin" }).click();
    await expect(customer.getByText("Esperando tu pago")).toBeVisible();
    await expect(till.getByText(/Cliente \w+, Yape o Plin/)).toBeVisible();
    await shot(till, "caja-yape");
    await till.getByRole("button", { name: "No pagó" }).click();
    await expect(customer.getByText("La caja no aprobó ese pago")).toBeVisible();
  });

  const listener = new Phone();
  await test.step("el celular del negocio queda conectado", async () => {
    await go(owner, "Pagos");
    const connect = await form(owner, "Conectar");
    await shot(owner, "panel-conectar");
    await connect.getByRole("button", { name: "Conectar", exact: true }).click();
    await listener.pair(await owner.locator("code").innerText());
    await owner.getByRole("button", { name: "Cerrar", exact: true }).click();
    await shot(owner, "panel-conexiones");
  });

  await test.step("la caja confirma el primer pago y el segundo se sella solo", async () => {
    await customer.getByLabel("Monto en soles").fill("12.50");
    await customer.getByRole("button", { name: "Pagar con Yape o Plin" }).click();
    await expect(customer.getByRole("heading", { level: 1 })).toHaveText(
      /Yapea S\/\s12.50 exactos/,
    );
    await shot(customer, "pwa-esperando");
    const external = crypto.randomUUID();
    expect(await listener.report(1250, external)).toEqual(["REVIEW"]);
    expect(await listener.report(1250, external)).toEqual(["DUPLICATE"]);
    await shot(till, "caja-pagos");
    await till.getByRole("button", { name: /Es el cliente/ }).click();
    await expect(customer.getByRole("heading", { name: "Sumaste un sello" })).toBeVisible();
    await expect(customer.locator(".stamp-card.shape-leaf.color-lime .finish-waves")).toBeVisible();
    await expect(customer.locator(".stamp-card").getByText("Tostamos cada mañana")).toBeVisible();
    const loaded = await customer
      .locator(".stamp-card .logo img")
      .evaluate((image: HTMLImageElement) => image.decode().then(() => image.naturalWidth));
    expect(loaded).toBe(256);
    await shot(customer, "pwa-pagado");
    await customer.getByRole("link", { name: "Ver mi tarjeta" }).click();
    await expect(customer.getByText("Te faltan 2 sellos")).toBeVisible();
    await customer.getByRole("link", { name: "Estoy pagando" }).click();
    await customer.getByLabel("Monto en soles").fill("8");
    await customer.getByRole("button", { name: "Pagar con Yape o Plin" }).click();
    await expect(customer.getByText("Esperando tu pago")).toBeVisible();
    expect(await listener.report(800)).toEqual(["MATCHED"]);
    await customer.getByRole("link", { name: "Ver mi tarjeta" }).click();
    await expect(customer.getByText("Te falta 1 sello")).toBeVisible();
  });

  await test.step("sellos en efectivo y canje", async () => {
    await expect(customer.getByRole("button", { name: "Mi QR" })).toHaveCount(0);
    const payInCash = async (amount: string) => {
      await customer.getByRole("link", { name: "Estoy pagando" }).click();
      await customer.getByLabel("Monto en soles").fill(amount);
      await customer.getByRole("button", { name: "Pagué en efectivo" }).click();
      await expect(customer.getByText("Esperando a la caja")).toBeVisible();
    };
    await payInCash("9");
    await till.getByRole("button", { name: "No pagó" }).click();
    await expect(customer.getByText("La caja no aprobó ese pago")).toBeVisible();
    await customer.getByRole("link", { name: "Volver a mi tarjeta" }).click();
    await expect(customer.getByText("Te falta 1 sello")).toBeVisible();
    await payInCash("7.50");
    await shot(customer, "pwa-efectivo");
    await expect(till.getByRole("button", { name: "Sí pagó, sellar" })).toBeVisible();
    await shot(till, "caja-efectivo");
    await wide(till, "pc-caja");
    await till.getByRole("button", { name: "Sí pagó, sellar" }).click();
    await expect(customer.getByRole("heading", { name: "Completaste tu tarjeta" })).toBeVisible();
    await expect(customer.getByRole("link", { name: "Puntúanos en Google" })).toHaveAttribute(
      "href",
      REVIEW,
    );
    await customer.getByRole("link", { name: "Ver mi tarjeta" }).click();
    await expect(customer.getByRole("heading", { level: 1, name: "Mi tarjeta" })).toBeVisible();
    await expect(customer.getByText("Completaste tu tarjeta. Tienes Café gratis.")).toBeVisible();
    await shot(customer, "pwa-tarjeta");
    await customer.getByRole("button", { name: "Canjear Café gratis" }).click();
    const code = await readQr(customer, /QR para canjear/);
    await scan(till, code);
    await expect(till.getByRole("heading", { name: "Entrega: Café gratis" })).toBeVisible();
    await till.getByRole("button", { name: "Siguiente cliente" }).click();
    await scan(till, code);
    await expect(till.getByText("El QR ya fue usado")).toBeVisible();
    await customer.getByRole("button", { name: "Cerrar" }).click();
    await expect(customer.getByText("Te faltan 3 sellos")).toBeVisible();
  });

  await test.step("el negocio cambia el diseño y su cliente lo ve", async () => {
    await go(owner, "Mi tarjeta");
    await owner.getByRole("button", { name: "Forma", exact: true }).click();
    await expect(owner.getByRole("radio", { name: "Hoja" })).toBeChecked();
    await design(owner, {
      Forma: "Boleto",
      Color: "Petróleo",
      Acabado: "Filigrana",
      Iconos: "Mi logo",
    });
    await owner.getByRole("button", { name: "Publicar diseño" }).click();
    await expect(owner.getByText("Diseño publicado")).toBeVisible();
    await expect(customer.locator(".stamp-card.shape-ticket.color-cyan .finish-grid")).toBeVisible({
      timeout: 15_000,
    });
    await expect(customer.getByText("Te faltan 3 sellos")).toBeVisible();
    await wide(customer, "pc-tarjetas");
  });

  await test.step("cita con adelanto por Yape", async () => {
    await go(owner, "Citas");
    const service = await form(owner, "Agregar servicio");
    await owner.getByLabel("Servicio", { exact: true }).fill("Taller de latte");
    await owner.getByLabel("Precio en soles").fill("60");
    await owner.getByLabel("Adelanto en soles").fill("20");
    await shot(owner, "panel-servicio-nuevo");
    await service.getByRole("button", { name: "Agregar servicio" }).click();
    await form(owner, "Agregar a quien atiende");
    await owner.getByLabel("Persona, silla o mesa").fill("Ana");
    await owner.getByRole("button", { name: "Agregar", exact: true }).click();
    await form(owner, "Definir horario de Ana");
    await owner.getByLabel("Domingo").check();
    await shot(owner, "panel-horario");
    await owner.getByRole("button", { name: "Guardar horario" }).click();
    await expect(owner.getByText("Horario guardado")).toBeVisible();
    await customer.goto(`${PWA}/citas`);
    await customer.getByRole("link", { name: "Café Quilla" }).click();
    const tomorrow = new Intl.DateTimeFormat("es-PE", {
      dateStyle: "full",
      timeZone: "America/Lima",
    }).format(Date.now() + 86_400_000);
    await customer.getByRole("radio", { name: "Mañana" }).check();
    await customer.getByRole("group", { name: "¿A qué hora?" }).getByRole("radio").first().check();
    await shot(customer, "pwa-reserva");
    await wide(customer, "pc-reserva");
    await customer.getByRole("button", { name: /^Reservar mañana a las/ }).click();
    await expect(customer.getByText(/Yapea S\/\s20.00 exactos/)).toBeVisible();
    await expect
      .poll(async () => (await listener.report(2000)).join(), { intervals: [1500], timeout: 9000 })
      .toBe("MATCHED");
    await expect(customer.getByText("Confirmada")).toBeVisible();
    await shot(customer, "pwa-citas");
    await wide(customer, "pc-citas");
    await owner.getByRole("button", { name: "Agenda", exact: true }).click();
    await owner.getByRole("button", { name: /^Día (?!anterior|siguiente)/ }).click();
    await shot(owner, "panel-calendario");
    await expect(owner.locator('.calendar [aria-current="date"]')).toBeFocused();
    await owner.keyboard.press("ArrowRight");
    await expect(owner.getByRole("button", { name: tomorrow, exact: true })).toBeFocused();
    await owner.keyboard.press("Enter");
    await expect(owner.getByRole("button", { name: "Atendida" })).toBeVisible();
    await shot(owner, "panel-agenda");
  });

  await test.step("promoción solo con consentimiento", async () => {
    await customer.goto(PWA);
    await expect(customer.getByRole("heading", { level: 1, name: "Mi tarjeta" })).toBeVisible();
    await expect(customer.getByRole("navigation")).toHaveCount(0);
    await expect(customer.getByText("Tu próxima cita")).toHaveCount(0);
    await customer.getByRole("link", { name: "Privacidad y ajustes" }).click();
    await customer.getByRole("switch", { name: "Café Quilla" }).click();
    await expect(customer.getByRole("switch", { name: "Café Quilla" })).toBeChecked();
    await shot(customer, "pwa-ajustes");
    await expect(async () => {
      await go(owner, "Promociones");
      await go(owner, "Clientes");
      await expect(owner.getByRole("button", { name: "Escribir" })).toBeVisible({ timeout: 1500 });
    }).toPass({ timeout: 15_000 });
    await owner.getByLabel("Buscar cliente").fill("zzzz");
    await expect(owner.getByText("No encontramos a nadie")).toBeVisible();
    await shot(owner, "panel-sin-resultados");
    await owner.getByLabel("Buscar cliente").fill("");
    await expect(owner.getByRole("button", { name: "Escribir" })).toBeVisible();
    await shot(owner, "panel-clientes");
    await owner.getByRole("link", { name: "Inicio" }).click();
    await expect(owner.getByRole("radio", { name: /Nuevos/ })).toBeVisible();
    await owner.getByRole("radio", { name: /Nuevos/ }).check();
    await expect(owner.getByRole("region", { name: "Nuevos" })).toBeVisible();
    await shot(owner, "panel-tablero");
    await go(owner, "Clientes");
    const filter = owner.getByRole("combobox", { name: "Mostrar" });
    await filter.press("ArrowDown");
    await filter.press("ArrowDown");
    await shot(owner, "panel-lista");
    await filter.press("Enter");
    await expect(filter).toHaveText("No han vuelto");
    await expect(filter).toBeFocused();
    const days = owner.getByLabel("Días sin venir");
    await owner.locator(".stepper button").last().click();
    await expect(days).toHaveValue("31");
    await go(owner, "Promociones");
    await owner.getByLabel("Título").fill("Doble sello este jueves");
    await owner.getByLabel("Mensaje").fill("Ven con un amigo y sumen el doble.");
    await owner.getByRole("button", { name: "Enviar promoción" }).click();
    await owner.getByRole("button", { name: "Sí, enviar" }).click();
    await expect(owner.getByText("Promoción en camino")).toBeVisible();
    await shot(owner, "panel-promociones");
    await expect(async () => {
      await customer.goto(`${PWA}/avisos`);
      const notice = customer.getByRole("heading", { name: "Cita confirmada" });
      await expect(notice).toBeVisible({ timeout: 1500 });
    }).toPass({ timeout: 15_000 });
    await shot(customer, "pwa-avisos");
    await wide(customer, "pc-avisos");
  });

  await test.step("oferta para quienes están cerca", async () => {
    await customers.setGeolocation({ latitude: -12.12366, longitude: -77.03065, accuracy: 15 });
    await customers.grantPermissions(["geolocation"], { origin: PWA });
    await customer.goto(`${PWA}/ajustes`);
    await customer.getByRole("switch", { name: "También cuando esté cerca" }).click();
    await expect(customer.getByText("Si lanza una oferta mientras estás cerca")).toBeVisible();
    await shot(customer, "pwa-ajustes-cerca");
    await wide(customer, "pc-ajustes");
    await expect(async () => {
      await go(owner, "Pagos");
      await owner.getByRole("link", { name: "Inicio" }).click();
      await expect(owner.getByText("1-2 a 300 m")).toBeVisible({ timeout: 2000 });
    }).toPass({ timeout: 30_000 });
    await shot(owner, "panel-cerca");
    await owner.getByRole("link", { name: "Mandarles una oferta" }).click();
    await expect(owner.getByRole("radio", { name: "Están cerca ahora" })).toBeChecked();
    await expect(owner.getByRole("radio", { name: /300 metros/ })).toBeChecked();
    await owner.getByLabel("Título").fill("Café 2x1 la próxima media hora");
    await owner.getByLabel("Mensaje").fill("Pasa ahora y trae a alguien.");
    await shot(owner, "panel-oferta");
    const hour = Number(
      new Intl.DateTimeFormat("en-GB", { timeZone: "America/Lima", hour: "2-digit" }).format(),
    );
    await owner.getByRole("button", { name: "Enviar promoción" }).click();
    await owner.getByRole("button", { name: "Sí, enviar" }).click();
    if (hour < 9 || hour >= 20) {
      await expect(owner.getByRole("alert").filter({ hasText: /9/ })).toBeVisible();
      return;
    }
    await expect(owner.getByText("Promoción en camino")).toBeVisible();
    await expect(async () => {
      await customer.goto(`${PWA}/avisos`);
      const offer = customer.getByRole("heading", { name: "Café 2x1 la próxima media hora" });
      await expect(offer).toBeVisible({ timeout: 2000 });
    }).toPass({ timeout: 90_000 });
    await shot(customer, "pwa-oferta");
  });

  await test.step("puntos usados en otro negocio y liquidación", async () => {
    const other = await openBusiness(others, "Barbería Tumi");
    await go(other, "Red de negocios");
    const key = await other.locator("code").innerText();
    const otherTill = await openTill(otherTills, other);
    await go(owner, "Red de negocios");
    await form(owner, "Proponer un acuerdo");
    await owner.getByLabel("Clave del otro negocio").fill(key);
    await owner.getByLabel("Valor de cada punto en soles").fill("2");
    await owner.getByLabel("Máximo por liquidar en soles").fill("100");
    await owner.getByRole("button", { name: "Proponer", exact: true }).click();
    await expect(owner.getByText("Por aceptar")).toBeVisible();
    await go(other, "Red de negocios");
    await other.getByRole("button", { name: "Aceptar" }).click();
    await expect(other.getByText("Activo", { exact: true })).toBeVisible();
    await customer.goto(PWA);
    await customer.getByRole("button", { name: "Usar en otro negocio" }).click();
    await customer.getByLabel("Cuántos usar").fill("1");
    await customer.getByRole("button", { name: "Mostrar QR" }).click();
    await scan(otherTill, await readQr(customer, /usar tus puntos/));
    await expect(otherTill.getByRole("heading", { name: /Descuenta S\/\s2.00/ })).toBeVisible();
    await go(other, "Equipo y cajas");
    await go(other, "Red de negocios");
    await expect(other.getByText(/Te debe S\/\s2.00/)).toBeVisible();
    await shot(other, "panel-red");
    await other.getByRole("button", { name: "Ya me pagó" }).click();
    await other.getByRole("button", { name: "Sí, ya me pagó" }).click();
    await expect(other.getByText(/Te debe/)).toHaveCount(0);
  });

  await test.step("la sesión se renueva sola y se cierra de verdad", async () => {
    const cookies = await customers.cookies(PWA);
    expect(cookies.every((item) => item.httpOnly && item.secure)).toBe(true);
    await customers.clearCookies({ name: "__Host-fid-c-access" });
    await customer.reload();
    await expect(customer.getByRole("heading", { level: 1, name: "Mi tarjeta" })).toBeVisible();
    await customer.getByRole("link", { name: "Privacidad y ajustes" }).click();
    await customer.getByRole("button", { name: "Cerrar sesión" }).click();
    await expect(customer.getByLabel("Celular", { exact: true })).toBeVisible();
    await customer.reload();
    await expect(customer.getByLabel("Celular", { exact: true })).toBeVisible();
  });
  expect(problems).toEqual([]);
});
