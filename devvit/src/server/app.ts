/**
 * The endpoints the bot's server calls (devvit.json lists them). Reddit checks the token before a request gets here,
 * and every request acts as the app's account, on the subreddit whose address was called.
 */
import { Hono, type Context } from 'hono'

import { OutcomeUnknown, postList, PostRefused, recentPosts, RECENT_POSTS, type List } from './posts'

export const app = new Hono()

/** What was sent, whose fields can be anything; null when it isn't JSON. */
function sent<Fields>(c: Context): Promise<Partial<Record<keyof Fields, unknown>> | null> {
  return c.req.json<Partial<Record<keyof Fields, unknown>>>().catch(() => null)
}

/** What's wrong with a list to post, or null. Its text must hold the link: that's how an earlier post is found. */
function problemWith(list: Partial<Record<keyof List, unknown>> | null): string | null {
  for (const field of ['title', 'text', 'link', 'flair'] as const) {
    const value = list?.[field]
    if (typeof value !== 'string' || !value.trim()) return `${field} is missing`
  }
  const { text, link } = list as List
  if (!/^https?:\/\//.test(link)) return "link isn't a web address"
  return text.includes(link) ? null : "text doesn't have the link"
}

app.post('/external/recent-posts', async (c) => {
  const limit = (await sent<{ limit: number }>(c))?.limit ?? RECENT_POSTS
  if (typeof limit !== 'number' || !Number.isInteger(limit) || limit < 1 || limit > RECENT_POSTS) {
    return c.json({ error: `limit must be from 1 to ${RECENT_POSTS}` }, 400)
  }
  return c.json({ posts: await recentPosts(limit) })
})

app.post('/external/post-list', async (c) => {
  const list = await sent<List>(c)
  const problem = problemWith(list)
  if (problem) return c.json({ error: problem }, 400)
  return c.json(await postList(list as List))
})

/** Reddit having a moment, by what its errors say. Anything else is 500, which the bot's server tells the moderator
 * about: a missing permission or a bug taken for a moment would stop the posts without anyone hearing. */
const MOMENTARY = /\b50[234]\b|unavailable|time[d -]*out|deadline exceeded|is down/i

function statusOf(error: Error) {
  if (error instanceof PostRefused) return 422
  if (error instanceof OutcomeUnknown) return 409
  return MOMENTARY.test(error.message) ? 503 : 500
}

app.onError((error, c) => {
  console.error(error)
  return c.json({ error: error.message }, statusOf(error))
})
