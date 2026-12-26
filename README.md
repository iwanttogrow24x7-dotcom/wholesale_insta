# Instagram auto-poster

Reads `products.csv`, makes an image, carousel or reel for each product, and posts it
to your Instagram at the times you set. It uses Instagram's official API and runs free on GitHub.

It has not posted to a real account yet. The first real post is your test in step 5.

**The repository must be public**, because Instagram downloads each picture from a public address.
Anyone can read your product list, prices and upcoming posts. Never put cost prices or supplier names here.

## One-time setup

1. **Instagram:** switch your account to Business or Creator in the Instagram app's settings.
2. **GitHub:** create a public repository and put these files in it.
3. **Meta token:** at [developers.facebook.com](https://developers.facebook.com/apps/) create an app with the use case
   **Manage messaging & content on Instagram** and connect a business portfolio that holds your Instagram account.
   Open **API setup with Unified login**. Create a configuration that includes `instagram_basic` and
   `instagram_content_publish`, with a token that never expires. Under **Generate access tokens** add your account,
   accept the tester invite on instagram.com, click **Generate token** and copy it. Meta shows it only once.
4. **Store the token:** in your repository open **Settings > Secrets and variables > Actions >
   New repository secret**. Name it `IG_TOKEN` and paste the token. Do not put it in any file or chat.
5. **Test:** open **Actions > Instagram poster > Run workflow** and run these in order:
   - `preview` makes every picture and video. Download them from the bottom of the run's page.
   - `check` confirms that the token works and may publish. It posts nothing.
   - Set `"live": true` in `config.json`, then run `post-now` to publish the first product.

After that it posts by itself. To stop, set `"live": false`.

## Your products

Put photos in `photos/` and one row per product in `products.csv`.

| Column | Meaning |
|---|---|
| `id` | Short unique code. Changing it makes the product post again. |
| `name`, `price`, `unit`, `moq`, `details` | Shown on the post. An empty price shows "Ask for price". |
| `photos` | File names, separated by `;` |
| `format` | `image`, `carousel`, `reel`, or `ready` for finished designs that go out unchanged |
| `post_at` | Optional exact time, such as `2027-01-31 18:30`. Empty means the next free time in `config.json`. |

Each product is posted once, from top to bottom. Brand name, colours, posting times, time zone and
hashtags are in `config.json`. The sample products can never be posted.

## Good to know

- GitHub can start a run late, so expect a post within about an hour of its time.
  A time missed by more than 4 hours is skipped, and the product waits for the next one.
- The token is never written to the repository. If you replace it, update `IG_TOKEN` and run `check`.
- If a post fails 3 times it is skipped. A failed run shows red under Actions, and GitHub normally emails you.
- Reels are silent. Instagram's music library is not used.

Tests: `python -m unittest discover -t . -s tests`
