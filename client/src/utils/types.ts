/** How a sweep ended, or that it hasn't yet (the server's schemas/enums.py: RunStatus) */
export type RunStatus = 'running' | 'posted' | 'nothing-new' | 'unreachable' | 'failed';

/** The list article a sweep posted */
export interface PostedArticle {
  site: string;
  title: string;
  article_url: string;
  reddit_url: string | null;
  /** As the latest sweep read the post (less the bot's own upvote); null until one has */
  upvotes: number | null;
  comments: number | null;
}

/** A site a sweep couldn't search to the end (the server's schemas/run.py: SiteError) */
export interface SiteError {
  site: string;
  /** Out of reach for a moment, or failing (its page changed, or it blocks the bot) */
  status: 'unreachable' | 'failed';
  error: string;
}

export interface Run {
  id: number;
  /** UTC, ISO 8601 */
  started_at: string;
  finished_at: string | null;
  status: RunStatus;
  sites_searched: string[];
  /** The sites it couldn't search to the end; the others went fine */
  site_errors: SiteError[];
  post: PostedArticle | null;
  /** One line on what stopped the sweep as a whole (Reddit, or the bot itself) */
  error: string | null;
  /** The tracebacks, for a failure: each failing site's under its name */
  error_details: string | null;
}

export interface RunList {
  runs: Run[];
}

export interface Schedule {
  /** False on a server that doesn't sweep on its own, such as your computer */
  enabled: boolean;
  interval_minutes: number;
  next_run_at: string | null;
}

/** A site whose latest search went wrong, since the first of the searches in a row that did */
export interface SiteProblem extends SiteError {
  /** UTC, ISO 8601 */
  since: string;
}

export interface BotStatus {
  subreddit: string;
  sites: string[];
  /** Cleared by the next sweep that finds the site working */
  site_problems: SiteProblem[];
  schedule: Schedule;
}

/** How one site's posts do (the server's schemas/engagement.py) */
export interface SiteEngagement {
  site: string;
  /** Its share of the turns, 0 to 1 */
  share: number;
  /** Among the subreddit's latest posts, as many as a sweep reads */
  posts: number;
  /** Those old enough to count towards its averages and its share */
  settled_posts: number;
  /** Over the settled posts; null without any */
  average_upvotes: number | null;
  average_comments: number | null;
}

export interface PostEngagement {
  site: string;
  title: string;
  reddit_url: string;
  /** UTC, ISO 8601 */
  posted_at: string;
  upvotes: number;
  comments: number;
}

export interface Engagement {
  /** In the order the next sweep searches them */
  sites: SiteEngagement[];
  /** The posts that earned the most, best first */
  top_posts: PostEngagement[];
  /** When a sweep last read the posts; null before any did */
  checked_at: string | null;
  /** How old a post must be to count */
  settled_hours: number;
}

/** The posts, or the comments, of a period: those still up a few days after, and those taken down */
export interface Contributions {
  total: number | null;
  /** Against as many days before */
  change: number | null;
  removed: number | null;
}

/** The subreddit over its past days (the server's schemas/insights.py). A number is null until the days the sweeps
 *  kept cover the period, or when Reddit doesn't give it */
export interface InsightsPeriod {
  /** Its length, in full days */
  days: number;
  visits: {
    total: number | null;
    change: number | null;
    average_unique_visitors: number | null;
  };
  members: {
    /** As of the latest sweep */
    total: number | null;
    /** Over the period: those who joined less those who left */
    change: number | null;
    joined: number | null;
    left: number | null;
  };
  posts: Contributions;
  comments: Contributions;
}

export interface Insights {
  /** Shortest first */
  periods: InsightsPeriod[];
  /** When a sweep last read the subreddit; null before any did */
  checked_at: string | null;
}
