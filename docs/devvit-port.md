# Moving the bot from PRAW to Devvit

Reddit's changelogs of October 8 and December 10, 2026 end the public Data API in March 2027, with no exact day. The
bot reaches Reddit through PRAW, on that API. The aim is to be off it by mid-February 2027.

**The design**: the server stays as it is (it reads the websites, runs the schedule, keeps the record, serves the
page). A small app on Reddit, in `devvit/`, does what touches Reddit, and the server calls it through Devvit's External
Endpoints. The app can't call the server instead: Reddit doesn't allow apps to fetch from personal domains.

What Reddit's side says below was read in [its docs](https://github.com/reddit/devvit-docs) of December 22, 2026 and in
version 0.15.9 of its packages.

## Inventory

Every use of Reddit is in `server/bot/helpers/reddit.py`.

| What the bot does | PRAW today | In the app | Risk |
|---|---|---|---|
| Reads the latest 100 posts (`recent_posts`): which articles were posted, each post's score, comments and flair | `subreddit.new` | `reddit.getNewPosts` | Low. To check in the playtest: a link with `&` reads back unchanged, and removed posts are listed, as they are for a moderator today |
| Posts a list, then sets its flair (`post_to_reddit`) | `subreddit.submit`, `submission.mod.flair` | `reddit.submitPost`, `reddit.setPostFlair` | The app's account must be a moderator to set flairs. Posts come from the app's account |
| Messages the moderator when something starts failing (`send_error_message`) | `redditor.message` | `reddit.modMail.createModNotification`, as Reddit's docs ask of a message to a moderator | It reaches every moderator's modmail, not one inbox. If the app itself is what fails, no message can go: the page shows it |
| Counts the members | `subreddit.subscribers` | `reddit.getSubredditInfoByName` (`subscribersCount`) | Low |
| Counts each day's posts | `subreddit.new`, up to 1,000 | `reddit.getNewPosts`, up to 1,000 | 10 requests to Reddit inside the 30 seconds a call may take |
| Counts each day's removed posts and comments | `subreddit.mod.log` | `reddit.getModerationLog` by type | The same. Needs the app to be a moderator |
| Counts each day's comments | `subreddit.comments` | **No such call**: `reddit.getComments` takes one post. Count them as they come, with triggers | Counts start on the day the app is installed |
| Reads each day's visits, unique visitors and who joined | `subreddit.traffic` | **No such call.** Reddit's own protocol files have one (`SubredditAboutTraffic`), but its client doesn't offer it | Lost unless Reddit opens it. "Left" goes with "joined"; the change in members stays |

Nothing else moves: the parsers, the schedule, SQLite, the page and its sign-in don't touch Reddit.

## Plan

One behaviour at a time. Each step leaves PRAW working until the last.

1. **Reading and posting** (done, not tried on Reddit): the endpoints `recent-posts` and `post-list`, and the server's
   `LISTBOT_REDDIT_THROUGH`, which is `praw` until changed.
2. **Try it on a test subreddit** (the owner): create the app, playtest, sweep into it by hand. Reddit's docs leave
   these open, so look at each: a link with `&` reads back unchanged; a post and a comment that AutoModerator filters,
   or a moderator removes, count as removed; disabling then enabling the app starts the count of comments over; a
   missing permission is told as a failure, not as Reddit out of reach.
3. **The message to the moderator** (done, not tried on Reddit): the endpoint `notify`.
4. **The insights** (done, not tried on Reddit): the endpoints `members`, `posts-since`, `removals-since` and
   `comments-since`, whose comments the triggers note as they come. The page already shows a dash for a number Reddit
   doesn't give.
5. **Review and install** (the owner): `devvit publish`, install on r/buzzfeedbot, check the app's account is a
   moderator who may set flairs. At least a day before the next step: comments are counted from the day after.
6. **Switch** the deployed API to `devvit`, and watch it for a week with PRAW still there to go back to.
7. **Remove PRAW** and the Reddit account's settings.

## Never posting twice

- The app claims an article in its Redis before posting it, so of two requests at once only one posts.
- It looks for the article's link in the latest 100 posts before posting, whoever made them: PRAW's posts count too.
- It remembers the post it made for a day, and gives it back when asked again.
- When it can't know whether a post was made (no answer from Reddit), it refuses the article for an hour, unless the
  subreddit shows the post first. When Reddit says why it refused the post, nothing was posted, and the article is free.
- The server sends a request whose answer was lost again, twice, the last time after any earlier one has ended.
- An article the app remembers but whose post is gone is passed over, not recorded as posted again.
- The server uses PRAW or the app, never one when the other fails.

## What only the owner can do

1. **Ask Reddit whether the content is allowed**, first, in writing (r/Devvit's modmail, or the #data-api-app-migration
   channel of its Discord). The Devvit Rules forbid third-party intellectual property without permission, and the bot
   posts whole lists from other websites. The rules on linking out of Reddit may come up too.
2. **Ask for External Endpoints**, with the form in Reddit's docs (`capabilities/server/external-endpoints.mdx`), as a
   migrating app. In the same message, ask for the subreddit's traffic.
3. **Create the app** at https://developers.reddit.com/new, and put its name in `devvit/devvit.json`. Reddit's migration
   guide says a migrated app can take over its old account's name once submitted, so ask for that too.

## If Reddit says no

- **To External Endpoints**: the server can't reach the app. The app would have to read the websites itself, on
  Devvit's scheduler, which needs Reddit to allow fetching each of the four websites and the four parsers rewritten in
  TypeScript. The page would lose its data, as the app couldn't send it. `posts.ts` stays as it is.
- **To the content**: no design gets around it. What's posted has to change: a title, a short summary in the bot's own
  words and the link, or the websites' permission. That changes the parsers' output and the length rules, not the app.
- **To both**: the bot stops in March 2027.
- **An answer that doesn't come by the end of January**: too late for the aim, so ask again and prepare the first case.
