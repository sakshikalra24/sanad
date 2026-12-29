import { useQuery } from "@tanstack/react-query";
import { api } from "../api";
import { EventList } from "../EventList";
import { Empty, Loading, Problem } from "../ui";

export function ActivityPage() {
  const events = useQuery({ queryKey: ["events"], queryFn: () => api.events() });
  const usage = useQuery({ queryKey: ["usage"], queryFn: api.usage });
  return (
    <>
      <h1>Agent activity</h1>
      <p className="lead">Every model call and tool request goes through the gateway, which records its decision here.</p>
      {usage.data?.map((u) => (
        <div className="budget" key={u.agent}>
          <label htmlFor={u.agent}>
            Today {u.agent} spent ${Number(u.spent_today_usd).toFixed(2)} of ${Number(u.daily_budget_usd).toFixed(2)}, made{" "}
            {u.model_calls_today} model calls and was blocked {u.blocked_today} times.
          </label>
          <meter id={u.agent} max={Number(u.daily_budget_usd)} value={Number(u.spent_today_usd)} />
        </div>
      ))}
      {events.isPending && <Loading what="activity" />}
      <Problem error={events.error ?? usage.error} retry={() => void Promise.all([events.refetch(), usage.refetch()])} />
      {events.data?.length === 0 && <Empty title="No activity yet">Add a contract to see the agents at work.</Empty>}
      {!!events.data?.length && <EventList events={events.data} />}
    </>
  );
}
