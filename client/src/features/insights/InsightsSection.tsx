import { ChevronDown } from 'lucide-react';
import { useState } from 'react';
import { countOf, formatChange, formatCount, formatWhen } from '@/utils/format';
import { card } from '@/utils/styles';
import type { Insights } from '@/utils/types';

/** How much more (green) or less (red) than over as many days before; nothing until those days are known. */
const Change = ({ change, days }: { change: number | null; days: number }) => {
  if (change === null) return null;
  const color = change > 0 ? 'text-green-700 dark:text-green-400'
    : change < 0 ? 'text-red-700 dark:text-red-400'
      : 'text-gray-500 dark:text-gray-400';
  return (
    <span className={`text-sm font-semibold sm:text-base ${color}`} title={`Against the ${days} days before`}>
      {formatChange(change)}
    </span>
  );
};

interface TileProps {
  label: string;
  total: number | null;
  change: number | null;
  days: number;
  /** What's behind the number; null when Reddit didn't say */
  detail: string | null;
}

const Tile = ({ label, total, change, days, detail }: TileProps) => (
  <div className={`${card} px-3 py-3 sm:px-5`}>
    <dt className="text-sm text-gray-500 dark:text-gray-400">{label}</dt>
    <dd>
      <p className="flex flex-wrap items-baseline gap-x-1.5">
        <span className="text-xl font-bold sm:text-2xl">{total === null ? '—' : formatCount(total)}</span>
        <Change change={change} days={days} />
      </p>
      {detail && <p className="mt-2 text-sm text-gray-500 dark:text-gray-400">{detail}</p>}
    </dd>
  </div>
);

/** The subreddit's four numbers as Reddit's own Insights page shows them to a moderator, over the period chosen. */
export const InsightsSection = ({ insights }: { insights: Insights }) => {
  const { periods, checked_at: checkedAt } = insights;
  const [chosen, setChosen] = useState(periods[0].days);
  const { days, visits, members, posts, comments } = periods.find((period) => period.days === chosen) ?? periods[0];

  const joined = members.joined === null ? null : `${formatCount(members.joined)} joined`;
  const removed = (count: number | null) => (count === null ? null : `${formatCount(count)} removed`);

  return (
    <section className="mt-8" aria-labelledby="insights">
      <div className="flex items-center justify-between gap-4">
        <h2 id="insights" className="text-sm font-semibold uppercase tracking-wide text-gray-500 dark:text-gray-400">
          Insights
        </h2>
        <div className="relative">
          <select
            aria-label="Period"
            value={days}
            onChange={(event) => setChosen(Number(event.target.value))}
            className="field-sizing-content cursor-pointer appearance-none rounded-md bg-transparent py-1 pl-2 pr-7 text-sm font-medium text-gray-700 dark:text-gray-300 focus:outline-hidden focus-visible:ring-2 focus-visible:ring-blue-500"
          >
            {periods.map((period) => (
              // The list opens in the browser's own colors, which the closed one's transparency would show through
              <option key={period.days} value={period.days} className="bg-white dark:bg-gray-900">
                Past {countOf(period.days, 'day')}
              </option>
            ))}
          </select>
          <ChevronDown className="pointer-events-none absolute right-1.5 top-1/2 h-4 w-4 -translate-y-1/2 text-gray-500 dark:text-gray-400" aria-hidden />
        </div>
      </div>

      <dl className="mt-3 grid grid-cols-2 gap-3">
        <Tile label="Visits" total={visits.total} change={visits.change} days={days}
          detail={visits.average_unique_visitors === null ? null
            : `${formatCount(visits.average_unique_visitors)} avg daily unique visitors`} />
        <Tile label="Members" total={members.total} change={members.change} days={days}
          detail={joined && members.left !== null ? `${joined}, ${formatCount(members.left)} left` : joined} />
        <Tile label="Posts" total={posts.total} change={posts.change} days={days} detail={removed(posts.removed)} />
        <Tile label="Comments" total={comments.total} change={comments.change} days={days}
          detail={removed(comments.removed)} />
      </dl>

      <p className="mt-2 text-xs text-gray-500 dark:text-gray-400">
        {checkedAt ? `Full days only. Read from Reddit ${formatWhen(checkedAt)}.`
          : "No sweep has read the subreddit's numbers yet."}
      </p>
    </section>
  );
};
