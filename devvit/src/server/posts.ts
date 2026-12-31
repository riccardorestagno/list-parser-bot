/** Reading the subreddit's posts, and posting a list to it once, however many times it's asked to. */
import { randomUUID } from 'node:crypto'

import { context, reddit, redis } from '@devvit/web/server'

/** The most Reddit lists in one request, and as many as the bot's server looks back. */
export const RECENT_POSTS = 100

// How long a list whose post may or may not have been made is kept from being posted. By then the subreddit's listing
// has the post, if there is one: a request lives 30 seconds
const UNSURE_MS = 60 * 60 * 1000
// How long a post made is remembered here. After that, only the subreddit's listing says it was
const REMEMBERED_MS = 24 * 60 * 60 * 1000
const POSTED = 'posted:'

export type List = {
  title: string
  /** The post's whole text, the link to the article included. */
  text: string
  /** The article's address, exactly as the text has it. */
  link: string
  /** The website's name. */
  flair: string
}

type RedditPost = Awaited<ReturnType<typeof reddit.getPostById>>

/** Reddit answered that it won't take the post: nothing was posted. */
export class PostRefused extends Error {}

/** An earlier request may have made the post, and the subreddit doesn't show it (yet): posting now could be twice. */
export class OutcomeUnknown extends Error {}

/** The subreddit the app was called on. Without its name, Reddit would list every subreddit's posts, and no article
 * would look posted before. */
function here(): string {
  if (!context.subredditName) throw new Error("Reddit didn't say which subreddit this is for")
  return context.subredditName
}

/** A post under the names Reddit's own API gives its fields, which the bot's server already reads. */
function describe(post: RedditPost, flair = post.flair?.text) {
  return {
    id: post.id.replace(/^t3_/, ''),
    title: post.title,
    selftext: post.body ?? '',
    link_flair_text: flair || null,
    permalink: post.permalink,
    created_utc: post.createdAt.getTime() / 1000,
    score: post.score,
    num_comments: post.numberOfComments,
  }
}

async function newPosts(limit: number): Promise<RedditPost[]> {
  return reddit.getNewPosts({ subredditName: here(), limit, pageSize: limit }).all()
}

/** The subreddit's newest posts, newest first. */
export async function recentPosts(limit: number) {
  return (await newPosts(limit)).map((post) => describe(post))
}

/** The post's flair, set if it has none. Failing to is let off, since the post is up: asking again sets it. */
async function withFlair(post: RedditPost, text: string): Promise<string | undefined> {
  if (post.flair?.text) return post.flair.text
  try {
    await reddit.setPostFlair({ subredditName: here(), postId: post.id, text })
    return text
  } catch (error) {
    console.error(`Couldn't set the flair of ${post.id}`, error)
    return undefined
  }
}

async function submit({ title, text }: List): Promise<RedditPost> {
  try {
    return await reddit.submitPost({ subredditName: here(), title, text })
  } catch (error) {
    // Only Reddit's own reasons, without a post's id, say that nothing was posted. Anything else (no answer, or the
    // new post couldn't be read back) may have left a post behind
    const reasons = /^post submission failed: (.+)/s.exec(error instanceof Error ? error.message : '')?.[1]
    if (reasons) throw new PostRefused(`Reddit refused the post: ${reasons}`)
    throw error
  }
}

/**
 * Posts a list, then sets its flair. Asked again for the same article, it gives back the post already made (null when
 * that one was deleted).
 *
 * The article is claimed in Redis before anything is posted, so of two requests at once only one posts. A claim
 * outlives a request that ended without knowing whether its post was made: until the subreddit shows that post, or
 * the claim runs out, the article is refused.
 */
export async function postList(list: List) {
  const key = `list:${list.link}`
  const claim = `posting:${randomUUID()}`
  await redis.set(key, claim, { nx: true, expiration: new Date(Date.now() + UNSURE_MS) })
  const holder = await redis.get(key)
  const mine = holder === claim

  async function finish(post: RedditPost, created: boolean) {
    // Before the flair: from here on, whatever fails, the post is known to be made
    await redis
      .set(key, POSTED + post.id, { expiration: new Date(Date.now() + REMEMBERED_MS) })
      .catch((error: unknown) => console.error(`Couldn't remember ${post.id}`, error))
    return { created, post: describe(post, await withFlair(post, list.flair)) }
  }

  if (holder?.startsWith(POSTED)) {
    const id = holder.slice(POSTED.length) as RedditPost['id']
    const made = await reddit.getPostById(id).catch((error: unknown) => {
      if (error instanceof Error && error.message.startsWith('no post')) return null // deleted since
      throw error
    })
    return made ? finish(made, false) : { created: false, post: null }
  }

  try {
    // By the same rule as the bot's server: a post with the article's link in its text is that article's
    const earlier = (await newPosts(RECENT_POSTS)).find((post) => post.body?.includes(list.link))
    if (earlier) return await finish(earlier, false)
  } catch (error) {
    if (mine) await redis.del(key) // nothing was posted
    throw error
  }
  if (!mine) throw new OutcomeUnknown('An earlier request may have posted this list')

  let post: RedditPost
  try {
    post = await submit(list)
  } catch (error) {
    if (error instanceof PostRefused) await redis.del(key)
    throw error
  }
  return finish(post, true)
}
