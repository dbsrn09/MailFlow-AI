import dynamic from "next/dynamic";
import { useEffect, useMemo, useState } from "react";

const Plot = dynamic(() => import("react-plotly.js"), { ssr: false });

type Health = { status: string };

function getEnv(name: string, fallback: string) {
  const v = process.env[name];
  return v && v.length > 0 ? v : fallback;
}

export default function Home() {
  const fastapiBase = useMemo(() => getEnv("NEXT_PUBLIC_FASTAPI_BASE_URL", "http://localhost:8001"), []);
  const djangoBase = useMemo(() => getEnv("NEXT_PUBLIC_DJANGO_BASE_URL", "http://localhost:8000"), []);

  const [fastapi, setFastapi] = useState<Health | null>(null);
  const [django, setDjango] = useState<Health | null>(null);
  const [error, setError] = useState<string>("");

  useEffect(() => {
    let cancelled = false;

    async function run() {
      try {
        const [a, d] = await Promise.all([
          fetch(`${fastapiBase}/health`).then((r) => r.json()),
          fetch(`${djangoBase}/health/`).then((r) => r.json()),
        ]);
        if (cancelled) return;
        setFastapi(a);
        setDjango(d);
      } catch (e) {
        if (cancelled) return;
        setError(e instanceof Error ? e.message : String(e));
      }
    }

    run();
    return () => {
      cancelled = true;
    };
  }, [fastapiBase, djangoBase]);

  return (
    <main className="min-h-screen bg-slate-950 text-slate-100">
      <div className="mx-auto max-w-5xl px-6 py-10">
        <div className="flex flex-col gap-2">
          <h1 className="text-2xl font-semibold">Mailflow AI</h1>
          <p className="text-slate-300">
            이메일을 범용 라우팅(Industry/Intent)과 스키마리스 추출(JSONB)로 정형화해 비즈니스 액션으로 변환하는 미들웨어이다.
          </p>
        </div>

        <div className="mt-8 grid grid-cols-1 gap-4 md:grid-cols-2">
          <div className="rounded-xl border border-slate-800 bg-slate-900/40 p-5">
            <div className="text-sm text-slate-400">FastAPI 상태</div>
            <div className="mt-1 text-lg">{fastapi?.status ?? "-"}</div>
            <div className="mt-3 text-xs text-slate-500">{fastapiBase}</div>
          </div>
          <div className="rounded-xl border border-slate-800 bg-slate-900/40 p-5">
            <div className="text-sm text-slate-400">Django 상태</div>
            <div className="mt-1 text-lg">{django?.status ?? "-"}</div>
            <div className="mt-3 text-xs text-slate-500">{djangoBase}</div>
          </div>
        </div>

        {error ? (
          <div className="mt-6 rounded-xl border border-rose-900/60 bg-rose-950/40 p-4 text-rose-200">
            <div className="font-medium">연결 오류</div>
            <div className="mt-1 text-sm">{error}</div>
          </div>
        ) : null}

        <div className="mt-10 rounded-xl border border-slate-800 bg-slate-900/40 p-5">
          <div className="flex items-center justify-between">
            <div>
              <div className="text-sm text-slate-400">도메인별 처리량(샘플)</div>
              <div className="mt-1 text-lg font-medium">확장 가능한 위젯 영역이다</div>
            </div>
          </div>
          <div className="mt-4">
            <Plot
              data={[
                { type: "bar", x: ["반도체", "유지보수", "쇼핑몰", "개인사업자"], y: [12, 7, 15, 4] },
              ]}
              layout={{
                paper_bgcolor: "rgba(0,0,0,0)",
                plot_bgcolor: "rgba(0,0,0,0)",
                font: { color: "#e2e8f0" },
                margin: { l: 40, r: 20, t: 10, b: 40 },
                height: 320,
              }}
              config={{ displayModeBar: false, responsive: true }}
              style={{ width: "100%" }}
            />
          </div>
        </div>
      </div>
    </main>
  );
}

