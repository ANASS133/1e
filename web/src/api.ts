import { useEffect, useState } from "react";
export async function api<T = any>(
  path: string,
  body?: object,
  method?: string,
): Promise<T> {
  const multi = body instanceof FormData;
  const result = await fetch("/api/" + path, {
    method: method ?? (body ? "POST" : "GET"),
    headers: {
      "X-Project": "1",
      ...(!multi && body ? { "Content-Type": "application/json" } : {}),
    },
    body: multi ? body : body ? JSON.stringify(body) : undefined,
  });
  const data = await result.json().catch(() => ({}));
  if (!result.ok) throw new Error(data.detail || "Service unavailable");
  return data;
}
export function useLive<T>(admin = false) {
  const [stats, set] = useState<T>();
  const [live, online] = useState(false);
  useEffect(() => {
    const stream = new EventSource(
      "/api/events" + (admin ? "?private=true" : ""),
    );
    stream.onmessage = (e) => {
      set(JSON.parse(e.data));
      online(true);
    };
    stream.onerror = () => online(false);
    stream.onopen = () => online(true);
    stream.addEventListener("expired", () => {
      stream.close();
      location.reload();
    });
    return () => stream.close();
  }, [admin]);
  return { stats, live };
}
export const languages = {
  en: "English",
  fr: "Français",
  de: "Deutsch",
  ar: "العربية",
};
export type Language = keyof typeof languages;
export function date(epoch: number, lang = "en") {
  return new Date(epoch * 1000).toLocaleDateString(lang, {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}
