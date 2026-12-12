import { countOf, formatAverage, formatShare, formatWhen } from '@/utils/format';
import { card } from '@/utils/styles';
import type { Engagement } from '@/utils/types';

const linkClass = 'text-blue-600 dark:text-blue-400 hover:underline focus:outline-hidden focus-visible:ring-2 focus-visible:ring-blue-500 rounded-sm';
const headCell = 'px-4 py-2 font-medium sm:px-5';
const cell = 'px-4 py-2 tabular-nums sm:px-5';

/** How each site's posts do on Reddit, in the order the next sweep searches the sites, and the posts that did best.
 *  A site's share of the turns grows with the upvotes and comments its posts earn (the server's
 *  bot/helpers/engagement.py). */
export const EngagementSection = ({ engagement }: { engagement: Engagement }) => {
  const { sites, top_posts: top, checked_at: checkedAt, settled_hours: settledHours } = engagement;

  return (
    <section className="mt-8" aria-labelledby="engagement">
      <h2 id="engagement" className="text-sm font-semibold uppercase tracking-wide text-gray-500 dark:text-gray-400">
        How the posts do
      </h2>

      <div className={`${card} mt-3 overflow-x-auto`}>
        <table className="w-full text-left text-sm">
          <thead className="border-b border-gray-200 dark:border-gray-700 text-gray-500 dark:text-gray-400">
            <tr>
              <th scope="col" className={headCell}>Site</th>
              <th scope="col" className={`${headCell} text-right`}>Turns</th>
              <th scope="col" className={`${headCell} text-right`}>Posts</th>
              <th scope="col" className={`${headCell} text-right`}>Avg upvotes</th>
              <th scope="col" className={`${headCell} text-right`}>Avg comments</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-gray-200 dark:divide-gray-700">
            {sites.map((site) => (
              <tr key={site.site}>
                <th scope="row" className="px-4 py-2 font-medium sm:px-5">{site.site}</th>
                <td className={`${cell} text-right`}>{formatShare(site.share)}</td>
                <td className={`${cell} text-right`} title={`${site.settled_posts} older than ${settledHours} hours`}>
                  {site.posts}
                </td>
                <td className={`${cell} text-right`}>{formatAverage(site.average_upvotes)}</td>
                <td className={`${cell} text-right`}>{formatAverage(site.average_comments)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="border-t border-gray-200 dark:border-gray-700 px-4 py-2 text-xs text-gray-500 dark:text-gray-400 sm:px-5">
          In the order the next sweep searches them. Averages count posts older than {settledHours} hours.{' '}
          {checkedAt ? `Read from Reddit ${formatWhen(checkedAt)}.` : "No sweep has read the subreddit's posts yet."}
        </p>
      </div>

      {checkedAt && (
        <>
          <h3 className="mt-6 text-sm font-medium text-gray-700 dark:text-gray-300">Top posts</h3>
          {top.length === 0 ? (
            <p className={`${card} mt-2 px-4 py-4 text-sm text-gray-600 dark:text-gray-400 sm:px-5`}>
              No post has earned an upvote or a comment yet.
            </p>
          ) : (
            <ol className={`${card} mt-2 divide-y divide-gray-200 dark:divide-gray-700 text-sm`}>
              {top.map((post) => (
                <li key={post.reddit_url} className="px-4 py-3 sm:px-5">
                  <a href={post.reddit_url} target="_blank" rel="noreferrer" className={`break-words ${linkClass}`}>
                    {post.title}
                  </a>
                  <p className="mt-0.5 text-gray-500 dark:text-gray-400 tabular-nums">
                    {post.site} · {formatWhen(post.posted_at)} · {countOf(post.upvotes, 'upvote')} ·{' '}
                    {countOf(post.comments, 'comment')}
                  </p>
                </li>
              ))}
            </ol>
          )}
        </>
      )}
    </section>
  );
};
