import { context } from '@devvit/web/server'

/** The subreddit the app was called on. Without its name, Reddit would list every subreddit's posts, and no article
 * would look posted before. */
export function here(): string {
  if (!context.subredditName) throw new Error("Reddit didn't say which subreddit this is for")
  return context.subredditName
}
