import type { Run, SiteError } from '@/utils/types';

interface StoppedSweep {
  status: SiteError['status'];
  error: string;
  started_at: string;
}

/** The last sweep to finish, when something stopped it as a whole (Reddit refusing the bot or out of reach, or a bug);
 *  null when it got through the sites, whatever went wrong with one of them. `runs` is newest first.
 *  One still going, or cut short by a restart of the API, never finished and says nothing either way, so it's passed
 *  over, as the server does (services/runs.py: sweep_failed_before). */
export const stoppedSweep = (runs: Run[]): StoppedSweep | null => {
  const last = runs.find((run) => run.finished_at !== null);
  if (!last?.error || (last.status !== 'failed' && last.status !== 'unreachable')) return null;
  return { status: last.status, error: last.error, started_at: last.started_at };
};
