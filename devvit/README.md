# List Parser Bot

Posts list articles to a subreddit as text posts, with every point of the list, so nobody has to click through to read
them. It was made for one community, r/buzzfeedbot, whose moderator runs it.

## What it does

A small server run by the app's developer looks for list articles ("21 Things Only Cat Owners Know") on a few websites.
When it finds one the subreddit doesn't have yet, it asks this app to post it. The app:

- posts the article's title and list, with a link to the article at the end, from the app's own account
- sets the post's flair to the name of the website
- tells the moderators, by modmail, when the server starts failing
- counts the subreddit's members, posts, comments and removals by day, for the moderator's own statistics
- never posts the same article twice while an earlier post of it is among the subreddit's latest 100

It never votes, comments, messages members, or removes or edits a post.

## Setting it up

1. A moderator installs the app on the subreddit. It has no settings and adds no menus.
2. The developer creates a token in the app's Developer Settings and gives it to the server, with the app's address
   for that subreddit.

To stop it posting, uninstall the app, or revoke the token.

## External endpoints

All need the token, which only the developer's server has, and act only on the subreddit whose address is called.

| Endpoint | What it does |
| -------- | ------------ |
| `/external/recent-posts` | Gives the subreddit's newest posts (up to 100): title, text, flair, score, number of comments, date and address. The server uses them to tell which articles were posted before, and which websites' lists people like. |
| `/external/post-list` | Posts one list and sets its flair. Asked again for the same article, it gives back the post already made. |
| `/external/notify` | Puts a message in the subreddit's modmail notifications. |
| `/external/members` | Gives the number of members. |
| `/external/posts-since` | Gives when each post since a date was made, and whether it was removed. |
| `/external/removals-since` | Gives when each post or comment was removed since a date, and its id, from the moderation log. |
| `/external/comments-since` | Gives when each comment since a date was made. |

## Data

The app keeps the address of each article it posted, with the post's id, for a day. It keeps the id and time of each comment
for 90 days, to count them, and forgets one within two days of its being deleted or removed; it never keeps what a comment says or
who wrote it. The names of the people who post or
comment are never sent out of Reddit. The app fetches nothing from other websites.
