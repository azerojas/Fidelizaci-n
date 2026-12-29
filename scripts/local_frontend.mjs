import { spawn } from "node:child_process";

const apps = [
  { name: "customer-pwa", port: "3000" },
  { name: "business-panel", port: "3001" },
];

const children = apps.map(({ name, port }) =>
  spawn("node", [`apps/${name}/server.js`], {
    cwd: `/app/${name}`,
    env: { ...process.env, PORT: port },
    stdio: "inherit",
  }),
);

function stop(code) {
  process.exitCode ??= code;
  for (const child of children) child.kill("SIGTERM");
}

for (const child of children) child.on("exit", () => stop(1));
for (const signal of ["SIGTERM", "SIGINT"]) process.on(signal, () => stop(0));
