# VOID STAR auto-poster

Raw photos and details in, finished posts out. GitHub makes the pictures, a vertical poster and a video, you approve them, and approved products are posted in turn to every app that is switched on.

1. **Add from a phone:** [fill in the form](https://github.com/iwanttogrow24x7-dotcom/wholesale_insta/issues/new?template=add-product.yml) with the photos, price and MOQ.
   **Or from a computer:** [open the products guide](products/README.md) and upload a folder with photos and `details.txt`, like [this example](products/A5%20Fancy%20spiral%20diary%20with%20pen%20%26%20sticky%20notes).
2. **Look:** a few minutes later the ads, the video and the caption appear in [designs](designs/README.md).
3. **Approve:** Claude shows you new designs in the project chat and asks. Or open
   [Product designs](https://github.com/iwanttogrow24x7-dotcom/wholesale_insta/actions/workflows/designs.yml), click **Run workflow**, type the folder name and run it.
4. **Posting:** one approved product goes out at each posting time, oldest approval first. Its video goes at the posting time (11:00) and its pictures the same evening, at `pictures_time` (19:00). Without `pictures_time` in `config.json`, or with reels off, the pictures go at the posting time.

Apps, video makers and AI services can be added or swapped: see [PLUGINS.md](PLUGINS.md).

A product is posted once per app. Changing its photos or details before it is posted makes new ads, which need a new approval.

**This repository is public**, so anyone can see photos, prices and upcoming posts. Never put cost prices, supplier names or
passwords here. Phone photos can also contain the place where they were taken.

## Settings

`config.json` holds the posting times, hashtags and Instagram handle. `"live": false` stops all posting.

The Instagram token is the secret `IG_TOKEN` under **Settings > Secrets and variables > Actions**. It comes from a Meta app
with **API setup with Unified login**, never expires, and needs `instagram_basic` and `instagram_content_publish`.
[Instagram poster](https://github.com/iwanttogrow24x7-dotcom/wholesale_insta/actions/workflows/instagram.yml) has two manual actions: `check` tests every app that is on
and posts nothing, and `post-now` publishes the next approved product if posting is on.

GitHub can start a run late. A posting time missed by more than 4 hours is skipped, and the product waits for the next one.

## For developers

`python -m unittest discover -t . -s tests` needs `requirements-designs.txt`, Node, Playwright and ffmpeg.
`python -m tests.real_product "Folder name" output` makes everything for one product without posting it.
`template/` draws the ads. A product folder may hold a `design.json` with extra settings for it, as BOTTLE-680ML does.
