# Plug in a new app, video maker, writer or backdrop

Every plug-in is one Python file. `config.json` decides which ones are used, so nothing else in the program changes.

| Folder | Does | Ready to use |
| --- | --- | --- |
| `poster/apps/` | Posts an approved product somewhere | `instagram_reel`, `facebook`, `facebook_reel`, `telegram`, `webhook` |
| `poster/videos/` | Makes the video | `motion` (animated from the real photos) |
| `poster/voices/` | Says the Hindi text in the video | `kokoro` (free, female voice) |
| `poster/writers/` | Writes the hook, the first caption line and the AI prompts | `template` (fixed texts), `gemini` |
| `poster/backdrops/` | Makes the scene behind the product on the poster and the first video screen | `cloudflare`, `gemini` (costs money) |

## Switch something on or off

In `config.json`, `"apps"` has `"on": true` or `false` for each app. `"makers"` names one writer, one backdrop (or `"none"`), one
video maker (or `"none"`) and one voice (or `"none"`). After changing a maker, run **Product designs** with **remake** and the folder name to make a product again.
It then needs a new approval.

Secrets go under **Settings > Secrets and variables > Actions**, never in a file:

| Plug-in | Secrets | Setting in `config.json` |
| --- | --- | --- |
| `instagram`, `instagram_reel` | `IG_TOKEN` | `handle` |
| `facebook`, `facebook_reel` | `FB_TOKEN`, or `IG_TOKEN` if that token may also post to the Page | `page`: name or number of the Page |
| `telegram` | `TELEGRAM_TOKEN` from @BotFather | `chat`: the channel, such as `@myshop` |
| `webhook` | `WEBHOOK_URL` | |
| `gemini` (writer or backdrop) | `GEMINI_KEY` | |
| `cloudflare` | `CLOUDFLARE_ACCOUNT`, `CLOUDFLARE_TOKEN` | |

Then run **Instagram poster** with **check**. It tests every app that is on and posts nothing.

## Rules the program keeps

- Only approved products go out. Instagram's picture post leads, and the other apps follow in the same run.
- Each app gets a product once. If an answer gets lost after posting, the program reports it and does not try again.
- One app that fails does not stop the others. A clear refusal is tried three times.
- An app that is switched on later does not get products that went out more than 48 hours earlier.
- Price, MOQ and delivery always come from `details.txt`. AI never draws the product or its price.

## Use your own AI video

Each product has a `video-prompt.txt` in its `designs` folder. Paste it into any video tool, such as Google Flow, with the product
photo. Put the finished MP4 in the product folder. It replaces the automatic video.

Your own video keeps its own sound and gets no voice.

## Voice and music

`"voice_script"` in `config.json` has the two parts that are said in the automatic video. `{NAME}` and `{FEATURE}` come from `Hindi name` and
`Hindi feature` in `details.txt`. The second part is said while the price and the contact are on the screen.

Music: put MP3 files that you may use in ads into `template/music`. It plays quietly under the voice.

## Add an app

Create `poster/apps/<name>.py`:

```python
from ..web import request

SECRETS = ("MYAPP_TOKEN",)   # names of the secrets it needs
NEEDS_VIDEO = False          # True: products without a video are skipped


def check(cfg, app, secrets):
    """Tests the connection without posting. Returns a short text, such as the account name."""


def publish(item, cfg, app, secrets):
    """Posts it and returns the link, or "". `app` is this app's block in config.json."""
    r = request("https://api.myapp.example/posts", {"text": item["caption"]}, files={"photo": item["pictures"][0]},
                headers={"Authorization": f"Bearer {secrets['MYAPP_TOKEN']}"}, hide=[secrets["MYAPP_TOKEN"]], final=True)
    return r["link"]
```

`item` has `id`, `name`, `caption`, `price`, `unit`, `moq`, the files `pictures` (a list), `poster` and `video` (either may be `None`), and
`urls(files)`, which gives public addresses for apps that fetch files themselves. Use `final=True` only on the call that makes the post public.

Then add `"<name>": { "on": true }` to `config.json` and `MYAPP_TOKEN: ${{ secrets.MYAPP_TOKEN }}` to `.github/workflows/instagram.yml`.
The tests fail if that last line is forgotten.

## Add a maker

- `poster/videos/<name>.py`: `make(work, tmp, p, cfg, secrets)` returns the path of an MP4. `work` holds `product.json` and the cut-out photos, and `p["words"]["video_prompt"]` is the prompt.
- `poster/writers/<name>.py`: `write(p, cfg, secrets)` returns `hook`, `intro`, `video_prompt` and `backdrop_prompt`. Texts with numbers are ignored.
- `poster/voices/<name>.py`: `make(texts, folder, cfg, secrets)` saves one sound file per text in `folder` and returns them in order.
- `poster/backdrops/<name>.py`: `make(prompt, out, cfg, secrets)` saves a picture to `out`.

Their secrets go into `.github/workflows/designs.yml`.
