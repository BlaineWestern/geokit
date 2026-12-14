"""Known AI crawlers and fetchers, grouped by what they do.

purpose:
  training  - collects data to train models
  search    - builds an index used to cite pages in AI answers
  user      - fetches a page live because a user asked the assistant
"""

AI_BOTS = [
    # OpenAI
    {"token": "GPTBot", "vendor": "OpenAI", "purpose": "training",
     "ua": "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; GPTBot/1.2; +https://openai.com/gptbot)"},
    {"token": "OAI-SearchBot", "vendor": "OpenAI", "purpose": "search",
     "ua": "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko); compatible; OAI-SearchBot/1.0; +https://openai.com/searchbot"},
    {"token": "ChatGPT-User", "vendor": "OpenAI", "purpose": "user",
     "ua": "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko); compatible; ChatGPT-User/1.0; +https://openai.com/bot"},
    # Anthropic
    {"token": "ClaudeBot", "vendor": "Anthropic", "purpose": "training",
     "ua": "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; ClaudeBot/1.0; +claudebot@anthropic.com)"},
    {"token": "Claude-SearchBot", "vendor": "Anthropic", "purpose": "search",
     "ua": "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; Claude-SearchBot/1.0; +https://www.anthropic.com)"},
    {"token": "Claude-User", "vendor": "Anthropic", "purpose": "user",
     "ua": "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; Claude-User/1.0; +https://www.anthropic.com)"},
    # Perplexity
    {"token": "PerplexityBot", "vendor": "Perplexity", "purpose": "search",
     "ua": "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; PerplexityBot/1.0; +https://perplexity.ai/perplexitybot)"},
    {"token": "Perplexity-User", "vendor": "Perplexity", "purpose": "user",
     "ua": "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; Perplexity-User/1.0; +https://perplexity.ai/perplexity-user)"},
    # Google
    {"token": "Googlebot", "vendor": "Google", "purpose": "search",
     "ua": "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)"},
    {"token": "Google-Extended", "vendor": "Google", "purpose": "training",
     "ua": None},  # robots.txt token only; no separate user agent
    # Microsoft
    {"token": "Bingbot", "vendor": "Microsoft", "purpose": "search",
     "ua": "Mozilla/5.0 (compatible; bingbot/2.0; +http://www.bing.com/bingbot.htm)"},
    # Apple
    {"token": "Applebot", "vendor": "Apple", "purpose": "search",
     "ua": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15 (Applebot/0.1; +http://www.apple.com/go/applebot)"},
    {"token": "Applebot-Extended", "vendor": "Apple", "purpose": "training", "ua": None},
    # Others
    {"token": "CCBot", "vendor": "Common Crawl", "purpose": "training",
     "ua": "CCBot/2.0 (https://commoncrawl.org/faq/)"},
    {"token": "Meta-ExternalAgent", "vendor": "Meta", "purpose": "training",
     "ua": "meta-externalagent/1.1 (+https://developers.facebook.com/docs/sharing/webmasters/crawler)"},
    {"token": "Bytespider", "vendor": "ByteDance", "purpose": "training",
     "ua": "Mozilla/5.0 (Linux; Android 5.0) AppleWebKit/537.36 (KHTML, like Gecko) Mobile Safari/537.36 (compatible; Bytespider; spider-feedback@bytedance.com)"},
    {"token": "Amazonbot", "vendor": "Amazon", "purpose": "search",
     "ua": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_10_1) AppleWebKit/600.2.5 (KHTML, like Gecko) Version/8.0.2 Safari/600.2.5 (Amazonbot/0.1; +https://developer.amazon.com/support/amazonbot)"},
    {"token": "DuckAssistBot", "vendor": "DuckDuckGo", "purpose": "user",
     "ua": "DuckAssistBot/1.2; (+http://duckduckgo.com/duckassistbot.html)"},
    {"token": "MistralAI-User", "vendor": "Mistral", "purpose": "user",
     "ua": "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; MistralAI-User/1.0; +https://docs.mistral.ai/robots)"},
]

BROWSER_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")


def match_bot(user_agent: str):
    """Return the bot dict whose token appears in a user-agent string, or None."""
    ua = (user_agent or "").lower()
    # Longest tokens first so "Claude-SearchBot" wins over "ClaudeBot"-like overlaps.
    for bot in sorted(AI_BOTS, key=lambda b: -len(b["token"])):
        if bot["token"].lower() in ua:
            return bot
    return None
