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
