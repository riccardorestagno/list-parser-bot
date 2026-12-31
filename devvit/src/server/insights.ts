/**
 * What the subreddit's insights are counted from. The bot's server does the counting: this gives it when each post,
 * comment and removal happened, never who by.
 */
import { reddit, redis } from '@devvit/web/server'

import { here } from './subreddit'

/** The most of anything Reddit lists. 10 requests, well within the 30 seconds the app has to answer. */
const LISTING_LIMIT = 1000

export const REMOVALS = ['removelink', 'spamlink', 'removecomment', 'spamcomment'] as const
export type Removal = (typeof REMOVALS)[number]

// Reddit lets an app list the comments of one post, not of a subreddit, so they're kept as they come: each one's id,
// by when it was made
const COMMENTS = 'comments'
const COUNTED_FROM = 'comments-counted-from'
// Longer than the server ever looks back (KEEP_DAYS, services/insights.py)
const KEPT_SECONDS = 90 * 24 * 60 * 60
// The comments gone lately, by when they went, for an event about one that comes after it's gone
const GONE = 'comments-gone'
const GONE_SECONDS = 2 * 24 * 60 * 60
const PAGE = 1000 // the most Redis is asked for at once

const seconds = (date: Date) => date.getTime() / 1000

export async function members(): Promise<number> {
  const { subscribersCount } = await reddit.getSubredditInfoByName(here())
  if (subscribersCount === undefined) throw new Error("Reddit didn't say how many members there are")
  return subscribersCount
}

/** A listing (newest first) up to the first item older than `since`, that one included: it tells the server that the
 * listing wasn't cut short before it. */
async function until<Item extends { createdAt: Date }>(listing: AsyncIterable<Item>, since: number): Promise<Item[]> {
  const items: Item[] = []
  for await (const item of listing) {
    items.push(item)
    if (seconds(item.createdAt) < since) break
  }
  return items
}

/** When each post was made, and whether it was removed. */
export async function postsSince(since: number) {
  const posts = await until(reddit.getNewPosts({ subredditName: here(), limit: LISTING_LIMIT, pageSize: 100 }), since)
  return posts.map((post) => ({
    created_utc: seconds(post.createdAt),
    // The category too: it's the one that names what a filter took down
    removed: post.removed || post.spam || Boolean(post.removedByCategory),
  }))
}

/** When each removal of a kind was made, and of what. */
export async function removalsSince(action: Removal, since: number) {
  const log = reddit.getModerationLog({ subredditName: here(), type: action, limit: LISTING_LIMIT, pageSize: 100 })
  const removals = await until(log, since)
  return removals.map(({ id, createdAt, target }) => ({
    created_utc: seconds(createdAt),
    target_fullname: target?.id ?? id,
  }))
}

/** From now on comments are counted. Installing, or enabling the app again, starts over: those made while it was away
 * were missed. */
export async function startCounting({ over }: { over: boolean }): Promise<void> {
  // The time first: with it alone, days are unknown; without it, days with nothing left would read as quiet ones
  await redis.set(COUNTED_FROM, String(Date.now() / 1000), { nx: !over })
  if (over) await redis.del(COMMENTS)
}

/** Lets go of the comments kept long enough. */
async function prune(): Promise<void> {
  await redis.zRemRangeByScore(COMMENTS, 0, Date.now() / 1000 - KEPT_SECONDS)
}

export async function commentMade(id: string, createdAt: number): Promise<void> {
  // Reddit's docs don't say whether an event's dates are in seconds or milliseconds
  await redis.zAdd(COMMENTS, { member: id, score: createdAt > 1e11 ? createdAt / 1000 : createdAt })
  // Reddit can tell of a comment again, or late, after it's gone. Checked once it's added, as commentGone notes the
  // id before taking it out: whichever comes last, it ends up out
  if ((await redis.zScore(GONE, id)) !== undefined) await redis.zRem(COMMENTS, [id])
  await prune()
}

/** A comment deleted, removed or filtered no longer counts. */
export async function commentGone(id: string): Promise<void> {
  const now = Date.now() / 1000
  await redis.zAdd(GONE, { member: id, score: now })
  await redis.zRem(COMMENTS, [id])
  await redis.zRemRangeByScore(GONE, 0, now - GONE_SECONDS)
}

/** A comment a moderator approved counts, whatever took it out before. */
export async function commentApproved(id: string, createdAt: number): Promise<void> {
  await redis.zRem(GONE, [id])
  await commentMade(id, createdAt)
}

/** When each comment still up was made, and since when they're counted: before that, nothing is known. */
export async function commentsSince(since: number) {
  await startCounting({ over: false })
  await prune()
  const made: number[] = []
  for (;;) {
    const limit = { offset: made.length, count: PAGE }
    const page = await redis.zRange(COMMENTS, since, '+inf', { by: 'score', limit })
    made.push(...page.map(({ score }) => score))
    if (page.length < PAGE) break
  }
  return { counted_from: Number(await redis.get(COUNTED_FROM)), created_utc: made }
}
