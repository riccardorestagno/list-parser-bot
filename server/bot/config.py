from bot.helpers.enums import *

subreddit = "buzzfeedbot"

reddit_max_post_text_length = 40000

# Supported parsers
active_parsers = {
    ArticleType.Business_Insider: True,
    ArticleType.BuzzFeed: True,
    ArticleType.Cracked: True,
    ArticleType.Screen_Rant: True,
}


def active_sites() -> list[str]:
    """The sites switched on, by their names as the posts' flairs."""
    return [convert_enum_to_string(site) for site, active in active_parsers.items() if active]


# Archive links
business_insider_article_archive_link = "http://www.businessinsider.com/latest"
# BuzzFeed's is its RSS feed (the Canadian edition's, the one known to answer), read by bot/parsers/buzzfeed.py
buzzfeed_article_archive_link = "https://www.buzzfeed.com/ca/index.xml"
cracked_article_archive_link = "https://www.cracked.com/funny-articles.html"
screen_rant_article_archive_link = "https://screenrant.com/lists/"

# Maximum articles to search per parser method call
business_insider_max_articles_to_search = 30
buzzfeed_max_articles_to_search = 15
cracked_max_articles_to_search = 10
screen_rant_max_articles_to_search = 10

# If the list article title from a specific website contains any of the words below, the list will not be posted to Reddit.
# This avoids posting content which contains lists of ads and images.
title_exclusion_words = {
    ArticleType.All: ['pics', 'pictures', 'photos', 'gifs', 'images', 'deals', 'memes', 'tweets', 'must see'],
    ArticleType.BuzzFeed: ['amazon', 'twitter', 'instagram', 'tumblr', 'gifts', 'products']
}

# Seconds to wait before opening each article, so a sweep never hurries a site
pause_before_each_article = 1

# The subreddit's newest posts, read once per sweep: an article linked from one was posted before, and their flairs
# set the order the sites are searched in. Reddit gives up to 100 in one request
post_previously_made_search_limit = 100

# How the sites take turns (bot/helpers/engagement.py). A post counts towards its site's engagement once it's this many
# hours old: by then it has had most of the upvotes and comments it will get
engagement_settled_hours = 24
# A site's average engagement is pulled towards the subreddit's by this many posts' worth, so two or three lucky posts
# don't take the turns over
engagement_prior_posts = 3
# The share of turns each site keeps however its posts do: a quiet site is still tried, and its numbers stay current
min_site_share = 0.1
# The latest posts counted against each site's share of the turns
site_turns_window = 20
