import { useState } from "react";
import { createRoot } from "react-dom/client";
import "./style.css";

const examples = [
  { id: "00000000-0000-0000-0000-000000000001", title: "Готов: два контура" },
  { id: "00000000-0000-0000-0000-000000000003", title: "Готов: участки не обнаружены" },
  { id: "00000000-0000-0000-0000-000000000002", title: "Обработка не завершена" },
];

async function downloadResult(runId: string): Promise<void> {
  let response: Response;
  try {
    response = await fetch(`/api/results/${encodeURIComponent(runId)}/geojson`);
  } catch {
    throw new Error("Не удалось связаться с сервером. Проверьте соединение и повторите попытку.");
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    const fallback = response.status === 422
      ? "Проверьте идентификатор запуска: нужен UUID."
      : response.status >= 500
        ? "Сервис временно недоступен. Повторите попытку позже."
        : "Не удалось получить результат. Повторите попытку.";
    throw new Error(typeof body?.detail === "string" ? body.detail : fallback);
  }
  let file: Blob;
  try {
    file = await response.blob();
  } catch {
    throw new Error("Не удалось полностью получить файл. Повторите скачивание.");
  }
  const url = URL.createObjectURL(file);
  const link = document.createElement("a");
  link.href = url;
  link.download = `steppe-${runId}.geojson`;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function App() {
  const [runId, setRunId] = useState(examples[0].id);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setMessage("");
    try {
      await downloadResult(runId.trim());
      setMessage("Файл GeoJSON передан браузеру для сохранения.");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Не удалось скачать результат.");
    } finally {
      setBusy(false);
    }
  }

  return <main>
    <h1>Экспорт предполагаемых степных участков</h1>
    <p>GeoJSON содержит контуры, координаты WGS 84, площади в м² и сведения о запуске.</p>
    <p className="notice">Учебные данные: контуры заданы вручную и не подтверждают наличие степи. Снимки и обученная модель в этом примере не используются.</p>
    <form onSubmit={submit}>
      <label htmlFor="example">Пример результата</label>
      <select id="example" onChange={event => setRunId(event.target.value)}
        value={examples.some(example => example.id === runId) ? runId : ""}>
        <option value="" disabled>Другой запуск — идентификатор указан ниже</option>
        {examples.map(example => <option key={example.id} value={example.id}>{example.title}</option>)}
      </select>
      <label htmlFor="runId">Идентификатор запуска</label>
      <input id="runId" value={runId} onChange={event => setRunId(event.target.value)} required />
      <button disabled={busy}>{busy ? "Подготовка…" : "Скачать GeoJSON"}</button>
    </form>
    <p role="status" aria-live="polite">{message}</p>
  </main>;
}

createRoot(document.getElementById("root")!).render(<App />);
