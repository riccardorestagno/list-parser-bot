import { CollapsibleSection } from '@/features/section/CollapsibleSection';
import { countOf, formatWhen } from '@/utils/format';
import { card } from '@/utils/styles';
import type { PostEngagement } from '@/utils/types';

const linkClass = 'text-blue-600 dark:text-blue-400 hover:underline focus:outline-hidden focus-visible:ring-2 focus-visible:ring-blue-500 rounded-sm';

/** The posts that earned the most upvotes and comments, best first. */
export const TopPostsSection = ({ posts }: { posts: PostEngagement[] }) => (
  <CollapsibleSection title="Top posts">
    {posts.length === 0 ? (
      <p className={`${card} px-4 py-4 text-sm text-gray-600 dark:text-gray-400 sm:px-5`}>
        No post has earned an upvote or a comment yet.
      </p>
    ) : (
      <ol className={`${card} divide-y divide-gray-200 dark:divide-gray-700 text-sm`}>
        {posts.map((post) => (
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
  </CollapsibleSection>
);
