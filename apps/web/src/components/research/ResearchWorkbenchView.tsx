"use client";

import { useState, type FormEvent } from "react";

import { usePollingQuery } from "@/api/queries";
import { AppShell } from "@/components/common/AppShell";
import { DataTable, type DataTableColumn } from "@/components/common/DataTable";
import { ResourcePage } from "@/components/common/ResourcePage";
import {
  buildResearchPath,
  emptyNextStepOf,
  emptyReasonOf,
  parseResearchParams,
  parseResearchPayload,
  type ResearchMatch,
  type ResearchPayload,
} from "@/components/research/researchPayload";

const COLUMNS: Array<DataTableColumn<ResearchMatch>> = [
  { key: "symbol", header: "标的", sticky: true },
  {
    key: "similarity",
    header: "相似度",
    align: "right",
    render: (row) => `${Math.round(row.similarity * 100)}%`,
  },
  { key: "regime", header: "市场状态" },
  {
    key: "occurred_at",
    header: "发生时间",
    render: (row) => new Date(row.occurred_at).toLocaleString("zh-CN"),
  },
  { key: "summary", header: "情景摘要" },
];

export function ResearchWorkbenchView() {
  const [symbol, setSymbol] = useState("BTCUSDT");
  const [lookbackDays, setLookbackDays] = useState("30");
  const [limit, setLimit] = useState("20");
  const [formError, setFormError] = useState<string | null>(null);
  const [request, setRequest] = useState({
    symbol: "BTCUSDT",
    lookbackDays: 30,
    limit: 20,
  });

  const query = usePollingQuery<ResearchPayload>({
    queryKey: ["research-similar", request],
    path: buildResearchPath(request),
    intervalMs: 60_000,
  });

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const parsed = parseResearchParams({ symbol, lookbackDays, limit });
    if (!parsed.ok) {
      setFormError(parsed.error);
      return;
    }
    setFormError(null);
    setRequest(parsed.params);
  }

  const isEmpty = (data: ResearchPayload) => parseResearchPayload(data).matches.length === 0;
  const current = query.data ? parseResearchPayload(query.data) : null;

  return (
    <AppShell>
      <div className="space-y-6">
        <section>
          <div className="flex flex-wrap items-end justify-between gap-3">
            <div>
              <h1 className="text-xl font-semibold tracking-tight">研究工作台</h1>
              <p className="mt-1 text-sm text-slate-500">
                检索历史相似行情，比较市场状态与后续表现。结果仅用于研究参考，不代表未来必然重复。
              </p>
            </div>
            <span className="text-xs text-slate-500">结果每分钟刷新</span>
          </div>
        </section>

        <form
          noValidate
          onSubmit={submit}
          className="grid gap-4 rounded border border-slate-200 bg-white p-4 md:grid-cols-[1fr_9rem_9rem_auto] md:items-end"
          aria-label="相似行情检索"
        >
          <label className="text-sm font-medium text-slate-700">
            标的
            <input
              className="mt-1 block w-full rounded border border-slate-300 px-3 py-2 font-mono text-sm outline-none focus:border-slate-500 focus:ring-1 focus:ring-slate-500"
              value={symbol}
              onChange={(event) => setSymbol(event.target.value)}
              placeholder="BTCUSDT"
              aria-label="标的"
            />
          </label>
          <label className="text-sm font-medium text-slate-700">
            回看天数
            <input
              type="number"
              min={1}
              max={365}
              className="mt-1 block w-full rounded border border-slate-300 px-3 py-2 text-sm outline-none focus:border-slate-500 focus:ring-1 focus:ring-slate-500"
              value={lookbackDays}
              onChange={(event) => setLookbackDays(event.target.value)}
              aria-label="回看天数"
            />
          </label>
          <label className="text-sm font-medium text-slate-700">
            结果数量
            <input
              type="number"
              min={1}
              max={100}
              className="mt-1 block w-full rounded border border-slate-300 px-3 py-2 text-sm outline-none focus:border-slate-500 focus:ring-1 focus:ring-slate-500"
              value={limit}
              onChange={(event) => setLimit(event.target.value)}
              aria-label="结果数量"
            />
          </label>
          <button
            type="submit"
            className="rounded bg-slate-800 px-4 py-2 text-sm font-medium text-white hover:bg-slate-700"
          >
            检索
          </button>
        </form>

        {formError ? (
          <p role="alert" className="text-sm text-red-600">
            {formError}
          </p>
        ) : null}

        <ResourcePage
          query={query}
          isEmpty={isEmpty}
          emptyReason={current ? emptyReasonOf(current) : "当前条件没有相似行情"}
          emptyNextStep={current ? emptyNextStepOf(current) : "扩大回看范围或更换标的后重新检索。"}
          className="rounded border border-slate-200 bg-white p-4"
        >
          {(raw) => {
            const data = parseResearchPayload(raw);
            return (
              <section>
                <div className="mb-3 flex items-center justify-between gap-3">
                  <h2 className="text-sm font-semibold">相似情景</h2>
                  <span className="text-xs text-slate-500">共 {data.matches.length} 条</span>
                </div>
                {data.matches.length === 0 ? (
                  <p className="text-sm text-slate-500">
                    {emptyReasonOf(data)} {emptyNextStepOf(data)}
                  </p>
                ) : (
                  <DataTable
                    columns={COLUMNS}
                    rows={data.matches}
                    getRowKey={(row) => row.id}
                    caption="历史相似行情结果"
                  />
                )}
              </section>
            );
          }}
        </ResourcePage>
      </div>
    </AppShell>
  );
}
