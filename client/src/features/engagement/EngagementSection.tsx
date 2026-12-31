import { CollapsibleSection } from '@/features/section/CollapsibleSection';
import { formatAverage, formatShare, formatWhen } from '@/utils/format';
import { card } from '@/utils/styles';
import type { Engagement } from '@/utils/types';

const headCell = 'px-4 py-2 font-medium sm:px-5';
const cell = 'px-4 py-2 tabular-nums sm:px-5';

/** How each site's posts do on Reddit, in the order the next sweep searches the sites.
 *  A site's share of the turns grows with the upvotes and comments its posts earn (the server's
 *  bot/helpers/engagement.py). */
export const EngagementSection = ({ engagement }: { engagement: Engagement }) => {
  const { sites, checked_at: checkedAt, settled_hours: settledHours } = engagement;

  return (
    <CollapsibleSection title="How the posts do">
      <div className={`${card} overflow-x-auto`}>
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
    </CollapsibleSection>
  );
};
