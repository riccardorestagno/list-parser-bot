/**
 * The endpoints devvit.json lists: /external/ ones, which the bot's server calls, and /internal/ ones, which only Reddit
 * does. Reddit checks the server's token before a request gets here, and every request acts as the app's account, on
 * the subreddit whose address was called.
 */
import { context, reddit } from '@devvit/web/server'
import type {
  OnAutomoderatorFilterCommentRequest, OnCommentCreateRequest, OnCommentDeleteRequest, OnModActionRequest,
  TriggerResponse,
} from '@devvit/web/shared'
import { Hono, type Context } from 'hono'

import {
  commentApproved, commentGone, commentMade, commentsSince, members, postsSince, REMOVALS, removalsSince, startCounting, type Removal,
} from './insights'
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

app.post('/external/notify', async (c) => {
  const { subject, text } = (await sent<{ subject: string; text: string }>(c)) ?? {}
  if (typeof subject !== 'string' || !subject || typeof text !== 'string' || !text) {
    return c.json({ error: 'subject or text is missing' }, 400)
  }
  await reddit.modMail.createModNotification({ subject, bodyMarkdown: text, subredditId: context.subredditId })
  return c.json({ sent: true })
})

app.post('/external/members', async (c) => c.json({ members: await members() }))

/** When to look back to, in seconds since 1970; null when what was sent isn't that. */
const time = (since: unknown) => (typeof since === 'number' && since > 0 ? since : null)
const NO_SINCE = { error: 'since must be a time, in seconds' }

app.post('/external/posts-since', async (c) => {
  const since = time((await sent<{ since: number }>(c))?.since)
  return since === null ? c.json(NO_SINCE, 400) : c.json({ posts: await postsSince(since) })
})

app.post('/external/removals-since', async (c) => {
  const body = await sent<{ since: number; action: Removal }>(c)
  const since = time(body?.since)
  if (since === null) return c.json(NO_SINCE, 400)
  const action = REMOVALS.find((known) => known === body?.action)
  if (!action) return c.json({ error: `action must be one of ${REMOVALS.join(', ')}` }, 400)
  return c.json({ removals: await removalsSince(action, since) })
})

app.post('/external/comments-since', async (c) => {
  const since = time((await sent<{ since: number }>(c))?.since)
  return since === null ? c.json(NO_SINCE, 400) : c.json(await commentsSince(since))
})

const OK: TriggerResponse = { status: 'ok' }

app.post('/internal/on-app-install', async (c) => {
  await startCounting({ over: true })
  return c.json(OK)
})

app.post('/internal/on-app-upgrade', async (c) => {
  await startCounting({ over: false })
  return c.json(OK)
})

app.post('/internal/on-comment-create', async (c) => {
  const { comment } = await c.req.json<OnCommentCreateRequest>()
  if (comment && !comment.spam && !comment.deleted) await commentMade(comment.id, comment.createdAt)
  return c.json(OK)
})

app.post('/internal/on-comment-delete', async (c) => {
  await commentGone((await c.req.json<OnCommentDeleteRequest>()).commentId)
  return c.json(OK)
})

// A filter doesn't always come with a deletion, nor does a removal, so each is listened to
app.post('/internal/on-comment-filter', async (c) => {
  const { comment } = await c.req.json<OnAutomoderatorFilterCommentRequest>()
  if (comment) await commentGone(comment.id)
  return c.json(OK)
})

app.post('/internal/on-mod-action', async (c) => {
  const { action, targetComment } = await c.req.json<OnModActionRequest>()
  if (action === 'dev_platform_app_enabled') await startCounting({ over: true })
  if (targetComment?.id) {
    if (action === 'removecomment' || action === 'spamcomment') await commentGone(targetComment.id)
    if (action === 'approvecomment') await commentApproved(targetComment.id, targetComment.createdAt)
  }
  return c.json(OK)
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
