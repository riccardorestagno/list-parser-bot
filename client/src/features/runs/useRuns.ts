import { useCallback, useEffect, useState } from 'react';
import { API_UNREACHABLE, requestJson } from '@/utils/api';
import { API_BASE_URL, RUNS_SHOWN } from '@/utils/constants';
import type { BotStatus, Engagement, Insights, Run, RunList } from '@/utils/types';

// A page left open keeps up with the schedule: a sweep's result shows without a reload
const REFRESH_MS = 60_000;

/** The latest sweeps, the bot's schedule, its posts' engagement and the subreddit's insights, loaded together and
 *  refreshed every minute while the page is in view. */
export const useRuns = () => {
  const [runs, setRuns] = useState<Run[] | null>(null);
  const [status, setStatus] = useState<BotStatus | null>(null);
  const [engagement, setEngagement] = useState<Engagement | null>(null);
  const [insights, setInsights] = useState<Insights | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [runList, botStatus, posts, numbers] = await Promise.all([
        requestJson<RunList>(`${API_BASE_URL}/runs?limit=${RUNS_SHOWN}`),
        requestJson<BotStatus>(`${API_BASE_URL}/status`),
        requestJson<Engagement>(`${API_BASE_URL}/engagement`),
        requestJson<Insights>(`${API_BASE_URL}/insights`),
      ]);
      setRuns(runList.runs);
      setStatus(botStatus);
      setEngagement(posts);
      setInsights(numbers);
      setError(null);
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : API_UNREACHABLE);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
    const timer = window.setInterval(() => {
      if (document.visibilityState === 'visible') void load();
    }, REFRESH_MS);
    // Back on the tab after a while: catch up straight away rather than at the next tick
    const onVisible = () => {
      if (document.visibilityState === 'visible') void load();
    };
    document.addEventListener('visibilitychange', onVisible);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener('visibilitychange', onVisible);
    };
  }, [load]);

  return { runs, status, engagement, insights, error, loading, reload: load };
};
