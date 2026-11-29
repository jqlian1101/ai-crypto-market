"use client";

import { usePollingQuery } from "@/api/queries";
import { AppShell } from "@/components/common/AppShell";
import { ResourcePage } from "@/components/common/ResourcePage";

interface OpportunityItem {
  opportunity_id: string;
  analysis_id: string;
  symbol: string;
  market_type: string;
  market_bias: string | null;
  name: string;
  description: string;
  probability: number | null;
  time_horizon: string;
  trigger_conditions: string[];
  invalidation_conditions: string[];
  status: string;
  degraded: boolean;
  published_at: string | null;
}

interface OpportunityList {
  items: OpportunityItem[];
  total: number;
  limit: number;
  offset: number;
}

/** 机会列表：由最近 LIVE 分析报告的情景派生，仅表示值得追踪的候选。 */
export default function OpportunitiesPage() {
  const query = usePollingQuery<OpportunityList>({
    queryKey: ["opportunities"],
    path: "/api/v1/opportunities",
    intervalMs: 60 * 1000,
  });

  return (
    <AppShell>
      <div className="space-y-6">
        <section>
          <h1 className="text-xl font-semibold tracking-tight">机会</h1>
          <p className="mt-1 text-sm text-slate-500">
            按多周期一致性筛选出的交易机会候选。候选不代表已满足入场条件。
          </p>
        </section>

        <ResourcePage
          query={query}
          isEmpty={(data) => data.items.length === 0}
          emptyReason="当前没有机会候选"
          emptyNextStep="机会由分析报告的情景产出，可在「任务」页查看生成进度。"
        >
          {(data) => (
            <ul className="space-y-3">
              {data.items.map((item) => (
                <li
                  key={item.opportunity_id}
                  className="rounded border border-slate-200 bg-white p-4"
                >
                  <div className="flex flex-wrap items-center gap-2 text-sm">
                    <span className="font-semibold">{item.symbol}</span>
                    <span className="text-slate-500">{item.market_type}</span>
                    <span className="rounded bg-slate-100 px-2 py-0.5 text-xs">
                      {item.name}
                    </span>
                    {item.probability !== null && (
                      <span className="text-xs text-slate-500">
                        概率 {Math.round(item.probability * 100)}%
                      </span>
                    )}
                    {item.degraded && (
                      <span className="text-xs text-amber-600">数据降级</span>
                    )}
                  </div>
                  <p className="mt-2 text-sm text-slate-700">{item.description}</p>
                  {item.trigger_conditions.length > 0 && (
                    <div className="mt-2 text-xs text-slate-600">
                      <span className="font-medium">触发条件：</span>
                      {item.trigger_conditions.join("；")}
                    </div>
                  )}
                  {item.invalidation_conditions.length > 0 && (
                    <div className="mt-1 text-xs text-slate-600">
                      <span className="font-medium">失效条件：</span>
                      {item.invalidation_conditions.join("；")}
                    </div>
                  )}
                </li>
              ))}
            </ul>
          )}
        </ResourcePage>
      </div>
    </AppShell>
  );
}
