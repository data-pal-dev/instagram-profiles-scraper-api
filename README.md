# Instagram Profiles Scraper API

Get public Instagram profile data with your AI agent. Fetch profile details, posts, or reels in bulk, or search profiles by keyword.

[Get a free API key](https://datapal.dev/register) · 100 free requests, no card required.

## Install with your agent

```text
Install the skill from data-pal-dev/instagram-profiles-scraper-api and set up DATAPAL_API_KEY.
```

## Install manually

```bash
npx skills add data-pal-dev/instagram-profiles-scraper-api
export DATAPAL_API_KEY=...
```

Or copy this folder into your agent's skills directory. Python 3.9+, standard library only.

## Prompt

```text
Compare @nasa, @natgeo and @bbcearth on Instagram by followers and posts, then rank @nasa's latest reels by views.
```

## Example result

Live run on December 25, 2026. The script returns the MCP JSON unchanged; the agent replied:

| Profile | Followers | Posts |
|---|---:|---:|
| [@nasa](https://www.instagram.com/nasa/) | 104,366,962 | 5,068 |
| [@natgeo](https://www.instagram.com/natgeo/) | 266,982,489 | 32,316 |
| [@bbcearth](https://www.instagram.com/bbcearth/) | 10,878,103 | 7,596 |

@nasa's latest 12 reels, top 3 by views:

| Reel | Posted | Views | Likes | Comments |
|---|---|---:|---:|---:|
| [DfpowZdlfMz](https://www.instagram.com/reel/DfpowZdlfMz/) | Nov 12, 2026 | 9,524,986 | 135,515 | 1,872 |
| [DgnVN8gvDk7](https://www.instagram.com/reel/DgnVN8gvDk7/) | Dec 6, 2026 | 6,446,789 | 226,315 | 1,779 |
| [DggJ6HXJodo](https://www.instagram.com/reel/DggJ6HXJodo/) | Dec 3, 2026 | 6,356,587 | 281,660 | 2,301 |

More modes: `posts`, `reels`, `search`. See [SKILL.md](SKILL.md).

## Links

- [Datapal](https://datapal.dev) · [Create a free API key](https://datapal.dev/register)
- [Blog: Instagram Profile Scraper API 2027](https://datapal.dev/blog/instagram-profiles-scraper-2027)
- [LinkedIn: Best Instagram Profile Scrapers in 2027](https://www.linkedin.com/pulse/best-instagram-profile-scrapers-2027-datapaldev-nhdre)
- [YouTube walkthrough](https://www.youtube.com/watch?v=oS9HpmzWGYk)
- [SKILL.md: modes, options and errors](SKILL.md)
