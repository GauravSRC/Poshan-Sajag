import { useEffect, useState } from "react";

export function App() {
  const [health, setHealth] = useState<string>("…");
  useEffect(() => {
    fetch("/health")
      .then((r) => r.json())
      .then((j: { status: string; version: string }) => setHealth(`${j.status} · v${j.version}`))
      .catch(() => setHealth("offline"));
  }, []);
  return (
    <main className="min-h-screen">
      <header className="bg-navy px-4 py-3 text-white">
        <h1 className="text-xl font-semibold">पोषण सजग · Poshan Sajag</h1>
      </header>
      <section className="p-4">
        <p className="rounded bg-white p-4 shadow">API: {health}</p>
        <p className="mt-2 text-xs text-slate-500">Synthetic demo data</p>
      </section>
    </main>
  );
}
