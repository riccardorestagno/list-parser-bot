import { renderToStaticMarkup } from 'react-dom/server';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { BotStatus, Run } from '@/utils/types';
import { RunsPage } from './RunsPage';
import { useRuns } from './useRuns';

vi.mock('./useRuns');

const run = (changes: Partial<Run>): Run => ({
  id: 1,
  started_at: '2026-12-01T12:00:00+00:00',
  finished_at: '2026-12-01T12:01:00+00:00',
  status: 'nothing-new',
  sites_searched: [],
  site_errors: [],
  post: null,
  error: null,
  error_details: null,
  ...changes,
});

const refused = run({ status: 'failed', error: 'Reddit refused the bot' });

const status: BotStatus = {
  subreddit: 'buzzfeedbot',
  sites: ['Cracked'],
  site_problems: [],
  schedule: { enabled: true, interval_minutes: 90, next_run_at: null },
};

/** The page's header, which shows whatever section is closed */
const headerOf = (runs: Run[] | null, botStatus: BotStatus | null = status) => {
  vi.mocked(useRuns).mockReturnValue({
    runs, status: botStatus, engagement: null, insights: null, error: null, loading: false, reload: vi.fn(),
  });
  return renderToStaticMarkup(<RunsPage />).split('</header>')[0];
};

describe("RunsPage's header", () => {
  beforeEach(() => vi.clearAllMocks());

  it('says the last sweep failed, and why', () => {
    const header = headerOf([refused, run({})]);
    expect(header).toContain('The last sweep failed');
    expect(header).toContain('Reddit refused the bot');
  });

  it('says Reddit was out of reach for the last sweep', () => {
    const header = headerOf([run({ status: 'unreachable', error: 'Reddit answered with HTTP 503' })]);
    expect(header).toContain('The last sweep stopped');
    expect(header).toContain('Reddit answered with HTTP 503');
  });

  it('looks past a sweep still going, and one a restart cut short', () => {
    const going = run({ status: 'running', finished_at: null });
    const cutShort = run({ status: 'failed', finished_at: null, error: 'Stopped part way' });
    expect(headerOf([going, cutShort, refused])).toContain('Reddit refused the bot');
    expect(headerOf([going, cutShort, run({})])).not.toContain('The last sweep');
  });

  it('says nothing once a later sweep went fine, or when only a site failed', () => {
    expect(headerOf([run({}), refused])).not.toContain('The last sweep');
    expect(headerOf([run({ status: 'failed', site_errors: [{ site: 'Cracked', status: 'failed', error: 'changed' }] })]))
      .not.toContain('The last sweep');
    expect(headerOf([])).not.toContain('The last sweep');
    expect(headerOf(null, null)).not.toContain('The last sweep');
  });

  it('still names a failing site, beside a failed sweep', () => {
    const header = headerOf([refused], {
      ...status,
      site_problems: [{ site: 'Cracked', status: 'failed', error: 'its page changed', since: '2026-12-01T12:00:00+00:00' }],
    });
    expect(header).toContain('Cracked is failing since');
    expect(header).toContain('its page changed');
    expect(header).toContain('Reddit refused the bot');
  });
});
