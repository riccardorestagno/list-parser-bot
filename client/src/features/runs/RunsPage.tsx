import { Clock, RefreshCw } from 'lucide-react';
import { EngagementSection } from '@/features/engagement/EngagementSection';
import { TopPostsSection } from '@/features/engagement/TopPostsSection';
import { InsightsSection } from '@/features/insights/InsightsSection';
import { CollapsibleSection } from '@/features/section/CollapsibleSection';
import { APP_VERSION } from '@/utils/constants';
import { formatEvery, formatSince, formatTime, formatUntil, formatWhen, listNames } from '@/utils/format';
import { card } from '@/utils/styles';
import type { BotStatus, SiteError } from '@/utils/types';
import { RunItem } from './RunItem';
import { siteErrorLook } from './siteErrors';
import { stoppedSweep } from './stoppedSweep';
import { useRuns } from './useRuns';

/** When the next sweep is, or that this server doesn't sweep on its own. */
const NextSweep = ({ status, sweeping }: { status: BotStatus; sweeping: boolean }) => {
  const { enabled, interval_minutes: interval, next_run_at: next } = status.schedule;

  return (
    <div className={`${card} mt-6 flex items-start gap-3 px-4 py-3 sm:px-5`}>
      <Clock className="mt-0.5 h-5 w-5 shrink-0 text-orange-600 dark:text-orange-400" aria-hidden />
      {enabled && sweeping ? (
        // The schedule only names the next sweep once this one is done
        <p>
          <span className="font-medium">Sweeping now</span>
          <span className="text-gray-500 dark:text-gray-400">, then {formatEvery(interval)}</span>
        </p>
      ) : enabled && next ? (
        <p>
          <span className="font-medium">Next sweep {formatUntil(next)}</span>
          <span className="text-gray-500 dark:text-gray-400">
            {' '}at {formatTime(new Date(next))}, then {formatEvery(interval)}
          </span>
        </p>
      ) : (
        <p>
          <span className="font-medium">This server doesn't sweep on a schedule</span>
          <span className="block text-sm text-gray-500 dark:text-gray-400">
            LISTBOT_SCHEDULE_ENABLED turns it on; the deployed API has it on.
          </span>
        </p>
      )}
    </div>
  );
};

/** One thing going wrong: what, in bold, then why. */
const Problem = ({ status, what, error }: { status: SiteError['status']; what: string; error: string }) => {
  const look = siteErrorLook(status);
  const Icon = look.icon;
  return (
    <li className={`flex items-start gap-1.5 ${look.color}`}>
      <Icon className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
      <span className="min-w-0 break-words">
        <span className="font-medium">{what}</span>: {error}
      </span>
    </li>
  );
};

/** The bot's page: what it does, whether the last sweep or a site is failing, when it next sweeps, how the subreddit
 *  and the bot's posts do, and how the latest sweeps went. */
export const RunsPage = () => {
  const { runs, status, engagement, insights, error, loading, reload } = useRuns();
  const stopped = stoppedSweep(runs ?? []);
  // An API from before sites were noted one by one sends none
  const siteProblems = status?.site_problems ?? [];

  return (
    <main className="mx-auto max-w-3xl px-4 py-6 sm:px-6 sm:py-10">
      <header className="flex items-start justify-between gap-4">
        <div className="min-w-0">
          <h1 className="text-2xl font-bold tracking-tight">
            List Parser Bot
            <span className="ml-2 align-middle text-xs font-normal text-gray-400">{APP_VERSION}</span>
          </h1>
          {status && (
            <p className="mt-1 text-sm text-gray-600 dark:text-gray-400">
              Posts list articles from {listNames(status.sites)} to{' '}
              <a href={`https://www.reddit.com/r/${status.subreddit}`} target="_blank" rel="noreferrer"
                className="text-blue-600 dark:text-blue-400 hover:underline">
                r/{status.subreddit}
              </a>
              .
            </p>
          )}
          {/* Up here, as the sections below start closed */}
          {(stopped || siteProblems.length > 0) && (
            <ul className="mt-2 space-y-1 text-sm">
              {stopped && (
                <Problem status={stopped.status} error={stopped.error}
                  what={`The last sweep ${stopped.status === 'failed' ? 'failed' : 'stopped'} (${formatWhen(stopped.started_at)})`} />
              )}
              {/* Each goes once a sweep searches the site and finds it working */}
              {siteProblems.map(({ site, status: siteStatus, error: siteError, since }) => (
                <Problem key={site} status={siteStatus} error={siteError}
                  what={`${site} ${siteErrorLook(siteStatus).inHeader} ${formatSince(since)}`} />
              ))}
            </ul>
          )}
        </div>
        <button
          type="button"
          onClick={() => void reload()}
          disabled={loading}
          aria-label="Refresh"
          className="inline-flex shrink-0 items-center gap-1.5 rounded-md border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-900 px-3 py-1.5 text-sm font-medium text-gray-700 dark:text-gray-300 hover:bg-gray-50 dark:hover:bg-gray-800 disabled:opacity-60 focus:outline-hidden focus-visible:ring-2 focus-visible:ring-blue-500"
        >
          <RefreshCw className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`} aria-hidden />
          <span className="hidden sm:inline">Refresh</span>
        </button>
      </header>

      {status && <NextSweep status={status} sweeping={runs?.[0]?.status === 'running'} />}

      {error && (
        <div role="alert" className="mt-6 rounded-xl border border-red-200 dark:border-red-900 bg-red-50 dark:bg-red-950/40 px-4 py-3 text-sm text-red-800 dark:text-red-300 sm:px-5">
          {runs ? "Couldn't refresh" : "Couldn't load the sweeps"}: {error}
        </div>
      )}

      {insights && <InsightsSection insights={insights} />}

      {engagement && <EngagementSection engagement={engagement} />}

      {/* Until a sweep has read the posts there's nothing to rank */}
      {engagement?.checked_at && <TopPostsSection posts={engagement.top_posts} />}

      <CollapsibleSection title="Recent sweeps">
        {runs === null && !error && (
          <div className={`${card} space-y-4 p-5`} aria-busy="true" aria-label="Loading">
            {[0, 1, 2].map((row) => (
              <div key={row} className="h-5 animate-pulse rounded bg-gray-100 dark:bg-gray-800" />
            ))}
          </div>
        )}

        {runs?.length === 0 && (
          <p className={`${card} px-4 py-6 text-center text-sm text-gray-600 dark:text-gray-400 sm:px-5`}>
            No sweeps yet. The first one starts with the API, then one {formatEvery(status?.schedule.interval_minutes ?? 90)}.
          </p>
        )}

        {runs && runs.length > 0 && (
          <ul className={`${card} divide-y divide-gray-200 dark:divide-gray-700`}>
            {runs.map((run) => <RunItem key={run.id} run={run} />)}
          </ul>
        )}
      </CollapsibleSection>
    </main>
  );
};
