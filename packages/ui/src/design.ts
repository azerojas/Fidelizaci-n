export const SHAPES = [
  { value: "chip", text: "Clásica" },
  { value: "ticket", text: "Boleto" },
  { value: "capsule", text: "Cápsula" },
  { value: "leaf", text: "Hoja" },
  { value: "postal", text: "Estampilla" },
] as const;

export const COLORS = [
  { value: "magenta", text: "Granate" },
  { value: "cyan", text: "Petróleo" },
  { value: "lime", text: "Verde botella" },
  { value: "orange", text: "Cobre" },
  { value: "violet", text: "Ciruela" },
  { value: "graphite", text: "Azul noche" },
] as const;

export const FINISHES = [
  { value: "holo", text: "Satinado" },
  { value: "grid", text: "Filigrana" },
  { value: "waves", text: "Ondas" },
  { value: "plain", text: "Liso" },
] as const;

export const ICONS = [
  { value: "rubro", text: "Mi rubro" },
  { value: "logo", text: "Mi logo" },
  { value: "cup", text: "Taza" },
  { value: "fork", text: "Cubiertos" },
  { value: "pizza", text: "Pizza" },
  { value: "burger", text: "Hamburguesa" },
  { value: "bread", text: "Pan" },
  { value: "icecream", text: "Helado" },
  { value: "beer", text: "Cerveza" },
  { value: "scissors", text: "Tijeras" },
  { value: "comb", text: "Peine" },
  { value: "flower", text: "Flor" },
  { value: "heart", text: "Corazón" },
  { value: "tooth", text: "Diente" },
  { value: "paw", text: "Huella" },
  { value: "ball", text: "Pelota" },
  { value: "dumbbell", text: "Pesa" },
  { value: "bag", text: "Bolsa" },
  { value: "car", text: "Auto" },
  { value: "wrench", text: "Llave" },
  { value: "book", text: "Libro" },
  { value: "music", text: "Música" },
  { value: "camera", text: "Cámara" },
  { value: "crown", text: "Corona" },
  { value: "bolt", text: "Rayo" },
  { value: "gem", text: "Gema" },
  { value: "star", text: "Estrella" },
] as const;

export const MAX_PHRASE = 40;

export interface CardDesign {
  shape: (typeof SHAPES)[number]["value"];
  color: (typeof COLORS)[number]["value"];
  finish: (typeof FINISHES)[number]["value"];
  icon: (typeof ICONS)[number]["value"];
  phrase: string;
}

export const DEFAULT_DESIGN: CardDesign = {
  shape: "chip",
  color: "magenta",
  finish: "holo",
  icon: "rubro",
  phrase: "",
};

export const CELLS: Record<CardDesign["shape"], string> = {
  chip: "M24 3 42.2 13.5v21L24 45 5.8 34.5v-21z",
  ticket: "M11 5h26a6 6 0 0 1 6 6v26a6 6 0 0 1-6 6H11a6 6 0 0 1-6-6V11a6 6 0 0 1 6-6z",
  capsule: "M24 4a20 20 0 1 0 0 40 20 20 0 0 0 0-40z",
  leaf: "M5 5h22a16 16 0 0 1 16 16v22H21A16 16 0 0 1 5 27z",
  postal:
    "M24 6a7.5 7.5 0 0 1 12.73 5.27A7.5 7.5 0 0 1 42 24a7.5 7.5 0 0 1-5.27 12.73A7.5 7.5 0 0 1 24 42a7.5 7.5 0 0 1-12.73-5.27A7.5 7.5 0 0 1 6 24a7.5 7.5 0 0 1 5.27-12.73A7.5 7.5 0 0 1 24 6z",
};
