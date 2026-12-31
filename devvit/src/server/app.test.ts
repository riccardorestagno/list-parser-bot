/** The two endpoints, against a subreddit the tests make: nothing here reaches Reddit. */
import { reddit, redis } from '@devvit/web/server'
import { createDevvitTest } from '@devvit/test/server/vitest'
import { expect, vi } from 'vitest'

import config from '../../devvit.json'
import { app } from './app'

const test = createDevvitTest({ subredditName: 'testsub' })

const LINK = 'https://www.cracked.com/article_1_3-owls.html?a=1&b=2'
const LIST = { title: '3 Owl Facts', text: `1. A\n2. B\n3. C\n\n[Link to article](${LINK})`, link: LINK, flair: 'Screen Rant' }

type Post = Awaited<ReturnType<typeof reddit.submitPost>>

/** The subreddit: what's listed (newest first), and what was posted and flaired. A new post is listed at once. */
function subreddit(listed: Partial<Post>[] = []) {
  const submit = reddit.submitPost.bind(reddit)
  const spies = {
    listing: vi.spyOn(reddit, 'getNewPosts').mockImplementation((() => ({ all: async () => listed })) as never),
    submit: vi.spyOn(reddit, 'submitPost').mockImplementation(async (options) => {
      const post = await submit(options)
      listed.unshift(post)
      return post
    }),
    flair: vi.spyOn(reddit, 'setPostFlair').mockResolvedValue(undefined),
  }
  vi.spyOn(console, 'error').mockImplementation(() => {})
  return { ...spies, listed, submitForReal: submit }
}

function listedPost(over: Partial<Post> = {}): Partial<Post> {
  return {
    id: 't3_old', title: '10 Bats', body: '1. A\n\n[Link to article](https://www.buzzfeed.com/bats)',
    permalink: '/r/testsub/comments/old/10_bats/', createdAt: new Date('2027-01-05T12:00:00Z'), score: 7,
    numberOfComments: 2, flair: { text: 'BuzzFeed', richtext: [] }, ...over,
  }
}

/** Whatever an endpoint answers with: the posts, the post made, or an error. */
type Answer = Record<string, any>

async function call(path: string, body: unknown) {
  const response = await app.request(path, { method: 'POST', body: JSON.stringify(body) })
  return { status: response.status, body: (await response.json()) as Answer }
}

const post = (over = {}) => call('/external/post-list', { ...LIST, ...over })

test('every endpoint the app declares answers', async () => {
  subreddit()
  vi.spyOn(reddit, 'getSubredditInfoByName').mockResolvedValue({ subscribersCount: 1 })
  for (const path of Object.values(config.triggers)) {
    expect((await call(path, { commentId: 't1_a' })).body).toEqual({ status: 'ok' })
  }
  for (const { endpoint, scopes } of Object.values(config.server.externalEndpoints)) {
    expect((await call(endpoint, {})).status).not.toBe(404)
    expect(scopes).toEqual(['global']) // a token made in Developer Settings only opens these
  }
})

test('the recent posts come under the names the server reads', async () => {
  const { listing } = subreddit([listedPost(), listedPost({ id: 't3_link', body: undefined, flair: undefined })])
  const { status, body } = await call('/external/recent-posts', { limit: 50 })
  expect(status).toBe(200)
  expect(body.posts[0]).toEqual({
    id: 'old', title: '10 Bats', selftext: '1. A\n\n[Link to article](https://www.buzzfeed.com/bats)',
    link_flair_text: 'BuzzFeed', permalink: '/r/testsub/comments/old/10_bats/', created_utc: 1799150400, score: 7,
    num_comments: 2,
  })
  expect(body.posts[1]).toMatchObject({ id: 'link', selftext: '', link_flair_text: null })
  expect(listing).toHaveBeenCalledWith({ subredditName: 'testsub', limit: 50, pageSize: 50 })
})

test.each([0, 101, 1.5, 'all'])('a limit of %s is refused', async (limit) => {
  subreddit()
  expect((await call('/external/recent-posts', { limit })).status).toBe(400)
})

test('a list is posted as sent, then given its flair', async () => {
  const { submit, flair } = subreddit([listedPost()])
  const { status, body } = await post()
  expect(status).toBe(200)
  expect(submit).toHaveBeenCalledExactlyOnceWith({ subredditName: 'testsub', title: LIST.title, text: LIST.text })
  expect(flair).toHaveBeenCalledExactlyOnceWith({ subredditName: 'testsub', postId: `t3_${body.post.id}`, text: 'Screen Rant' })
  expect(body.created).toBe(true)
  expect(body.post).toMatchObject({ title: LIST.title, selftext: LIST.text, link_flair_text: 'Screen Rant' })
})

test.each([
  { title: ' ' }, { text: undefined }, { flair: 3 }, { link: 'owls' },
  { link: 'https://www.cracked.com/other' }, // the text doesn't have it, so the post couldn't be found again
])('a list with %o is refused', async (over) => {
  const { submit } = subreddit()
  expect((await post(over)).status).toBe(400)
  expect(submit).not.toHaveBeenCalled()
})

test('asked again, it gives back the post it made', async () => {
  const { submit, listed } = subreddit()
  const first = await post()
  listed.length = 0 // the listing can lag: the app remembers
  const second = await post()
  expect(second.body).toMatchObject({ created: false, post: { id: first.body.post.id } })
  expect(submit).toHaveBeenCalledTimes(1)
})

test('of two requests at once, only one posts', async () => {
  const { submit } = subreddit()
  const answers = await Promise.all([post(), post(), post()])
  expect(submit).toHaveBeenCalledTimes(1)
  expect(answers.filter(({ body }) => body.created)).toHaveLength(1)
})

test('an article the subreddit already has is not posted, whoever posted it', async () => {
  const { submit } = subreddit([listedPost({ body: LIST.text })])
  expect((await post()).body).toMatchObject({ created: false, post: { id: 'old' } })
  expect(submit).not.toHaveBeenCalled()
})

test('a post made without its answer coming back is found, not made again', async () => {
  const { submit, submitForReal, listed, flair } = subreddit()
  submit.mockImplementationOnce(async (options) => {
    listed.unshift(await submitForReal(options))
    throw new Error('upstream request timeout')
  })
  expect((await post()).status).toBe(503)
  expect((await post()).body).toMatchObject({ created: false, post: { link_flair_text: 'Screen Rant' } })
  expect(submit).toHaveBeenCalledTimes(1)
  expect(flair).toHaveBeenCalledTimes(1) // the first request never got to it
})

test('while the outcome is unknown the article is refused, until its claim runs out', async () => {
  const { submit } = subreddit()
  submit.mockRejectedValueOnce(new Error('upstream request timeout'))
  await post()
  expect((await post()).status).toBe(409)
  expect(submit).toHaveBeenCalledTimes(1)

  const left = await redis.expireTime(`list:${LINK}`)
  expect(left).toBeGreaterThan(0) // it does run out
  await redis.del(`list:${LINK}`)
  expect((await post()).body.created).toBe(true)
})

test('a post Reddit refuses can be tried again, and says why it was refused', async ({ mocks }) => {
  const { submit } = subreddit()
  // Through Devvit's own client, whose wording tells a refusal from an unknown outcome
  vi.spyOn(mocks.reddit.linksAndComments.plugin, 'Submit').mockResolvedValueOnce({
    json: { errors: [{ typeUrl: '', value: new TextEncoder().encode('SUBREDDIT_NOTALLOWED') }], data: undefined },
  } as never)
  const refused = await post()
  expect(refused.status).toBe(422)
  expect(refused.body.error).toMatch(/^Reddit refused the post: ./)
  expect((await post()).body.created).toBe(true)
  expect(submit).toHaveBeenCalledTimes(2)
})

test('when the subreddit cannot be read nothing is posted, and it can be tried again', async () => {
  const { submit, listing } = subreddit()
  listing.mockImplementationOnce((() => ({ all: async () => { throw new Error('Reddit is down') } })) as never)
  expect((await post()).status).toBe(503)
  expect(submit).not.toHaveBeenCalled()
  expect((await post()).body.created).toBe(true)
})

createDevvitTest({ subredditName: '' })('without the name of the subreddit, nothing is read or posted', async () => {
  const { submit, listing } = subreddit()
  expect((await post()).status).toBe(500)
  expect((await call('/external/recent-posts', {})).status).toBe(500)
  expect(listing).not.toHaveBeenCalled()
  expect(submit).not.toHaveBeenCalled()
})

test('an error that is not Reddit having a moment is told apart', async () => {
  const { listing } = subreddit()
  listing.mockImplementationOnce((() => ({ all: async () => { throw new Error('403 Forbidden') } })) as never)
  expect((await call('/external/recent-posts', {})).status).toBe(500)
})

test('a post deleted since is not made again while it is remembered', async () => {
  const { submit, listed } = subreddit()
  await post()
  listed.length = 0
  vi.spyOn(reddit, 'getPostById').mockRejectedValueOnce(new Error('no post t3_gone'))
  expect((await post()).body).toEqual({ created: false, post: null })
  expect(submit).toHaveBeenCalledTimes(1)
})

test('a flair that fails leaves the post up, and asking again sets it', async () => {
  const { submit, flair, listed } = subreddit()
  flair.mockRejectedValueOnce(new Error('not a moderator'))
  expect((await post()).body).toMatchObject({ created: true, post: { link_flair_text: null } })
  listed.length = 0
  expect((await post()).body).toMatchObject({ created: false, post: { link_flair_text: 'Screen Rant' } })
  expect(submit).toHaveBeenCalledTimes(1)
})

test('a message goes to the modmail of the subreddit', async () => {
  subreddit()
  const notify = vi.spyOn(reddit.modMail, 'createModNotification').mockResolvedValue('abc')
  expect((await call('/external/notify', { subject: 'ERROR', text: 'Traceback' })).status).toBe(200)
  expect(notify).toHaveBeenCalledExactlyOnceWith({ subject: 'ERROR', bodyMarkdown: 'Traceback', subredditId: 't5_testsub' })
  expect((await call('/external/notify', { subject: 'ERROR' })).status).toBe(400)
})

test('the members are counted, and an unknown number is an error', async () => {
  subreddit()
  const info = vi.spyOn(reddit, 'getSubredditInfoByName').mockResolvedValue({ subscribersCount: 8640 })
  expect((await call('/external/members', {})).body).toEqual({ members: 8640 })
  info.mockResolvedValue({})
  expect((await call('/external/members', {})).status).toBe(500)
})

const at = (time: string) => new Date(time).getTime() / 1000
const SINCE = at('2027-01-04T00:00:00Z')

/** A listing as Reddit's: read item by item, noting how far. */
function listingOf(items: object[], read: object[] = []) {
  return (async function* () {
    for (const item of items) {
      read.push(item)
      yield item
    }
  })()
}

test('the posts are read up to the first one too old, which says the listing got there', async () => {
  const { listing } = subreddit()
  const read: object[] = []
  const days = ['06', '05', '03', '02'].map((day) => ({ createdAt: new Date(`2027-01-${day}T12:00:00Z`), removed: false, spam: false, removedByCategory: day === '05' ? 'automod_filtered' : undefined }))
  listing.mockReturnValue(listingOf(days, read) as never)
  expect((await call('/external/posts-since', { since: SINCE })).body.posts).toEqual([
    { created_utc: at('2027-01-06T12:00:00Z'), removed: false },
    { created_utc: at('2027-01-05T12:00:00Z'), removed: true },
    { created_utc: at('2027-01-03T12:00:00Z'), removed: false },
  ])
  expect(read).toHaveLength(3)
})

test('the removals of one kind come with what was removed', async () => {
  subreddit()
  const log = vi.spyOn(reddit, 'getModerationLog').mockReturnValue(
    listingOf([{ id: 'ModAction_1', createdAt: new Date('2027-01-05T12:00:00Z'), target: { id: 't1_a' } }]) as never)
  expect((await call('/external/removals-since', { since: SINCE, action: 'spamcomment' })).body.removals).toEqual([
    { created_utc: at('2027-01-05T12:00:00Z'), target_fullname: 't1_a' },
  ])
  expect(log).toHaveBeenCalledWith(expect.objectContaining({ subredditName: 'testsub', type: 'spamcomment' }))
  expect((await call('/external/removals-since', { since: SINCE, action: 'banuser' })).status).toBe(400)
})

test.each(['posts-since', 'removals-since', 'comments-since'])('%s needs a time', async (path) => {
  subreddit()
  expect((await call(`/external/${path}`, { since: '2027-01-04', action: 'removelink' })).status).toBe(400)
})

const comment = (id: string, createdAt: number, over = {}) =>
  call('/internal/on-comment-create', { type: 'CommentCreate', comment: { id, createdAt, spam: false, deleted: false, ...over } })

test('the comments still up are counted from the day the app is installed', async () => {
  const before = Date.now() / 1000
  await call('/internal/on-app-install', {})
  const now = Math.floor(before)
  await comment('t1_a', now)
  await comment('t1_a', now) // Reddit can send an event twice
  await comment('t1_b', now * 1000) // in milliseconds
  await comment('t1_gone', now)
  await comment('t1_spam', now, { spam: true })
  await call('/internal/on-comment-delete', { type: 'CommentDelete', commentId: 't1_gone' })
  const { body } = await call('/external/comments-since', { since: now - 60 })
  expect(body.created_utc).toEqual([now, now])
  expect(body.counted_from).toBeGreaterThanOrEqual(before)

  await call('/internal/on-app-upgrade', {})
  expect((await call('/external/comments-since', { since: now - 60 })).body).toEqual(body) // an update loses nothing
  expect((await call('/external/comments-since', { since: now + 60 })).body.created_utc).toEqual([])
  await call('/internal/on-app-install', {})
  expect((await call('/external/comments-since', { since: now - 60 })).body.created_utc).toEqual([]) // installed again
})

test('more comments than Redis gives at once are all counted, and the oldest let go', async () => {
  const now = Math.floor(Date.now() / 1000)
  await redis.zAdd('comments', { member: 't1_old', score: now - 91 * 86400 },
    ...Array.from({ length: 2300 }, (_, n) => ({ member: `t1_${n}`, score: now })))
  expect((await call('/external/comments-since', { since: 1 })).body.created_utc).toHaveLength(2300)
})

const HOUR_AGO = Math.floor(Date.now() / 1000) - 3600
const counted = async () => (await call('/external/comments-since', { since: 1 })).body.created_utc.length
const modAction = (action: string, id = 't1_a') =>
  call('/internal/on-mod-action', { type: 'ModAction', action, targetComment: { id, createdAt: HOUR_AGO } })

test.each([
  ['deleted', () => call('/internal/on-comment-delete', { commentId: 't1_a' })],
  ['filtered', () => call('/internal/on-comment-filter', { comment: { id: 't1_a' } })],
  ['removed', () => modAction('removecomment')],
  ['removed as spam', () => modAction('spamcomment')],
])('a comment %s stays out, even when told of again or only afterwards', async (_, gone) => {
  await comment('t1_a', HOUR_AGO)
  expect(await counted()).toBe(1)
  await gone()
  expect(await counted()).toBe(0)
  await comment('t1_a', HOUR_AGO)
  expect(await counted()).toBe(0)
  await modAction('approvecomment')
  expect(await counted()).toBe(1)
})

test('enabled again, the app starts counting over', async () => {
  await comment('t1_a', HOUR_AGO)
  await redis.set('comments-counted-from', '1')
  await modAction('dev_platform_app_enabled')
  const { body } = await call('/external/comments-since', { since: 1 })
  expect(body.created_utc).toEqual([])
  expect(body.counted_from).toBeGreaterThan(HOUR_AGO)
})

test('comments kept long enough go as new ones come, without the server asking', async () => {
  await redis.zAdd('comments', { member: 't1_old', score: HOUR_AGO - 91 * 86400 })
  await comment('t1_a', HOUR_AGO)
  expect(await redis.zCard('comments')).toBe(1)
})
