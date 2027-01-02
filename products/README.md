# Add a product

**From a phone, use [the form](https://github.com/iwanttogrow24x7-dotcom/wholesale_insta/issues/new?template=add-product.yml).** It makes the folder below for you.

**This `products` folder is the only place photos and details are read from.** One folder is one product and becomes one Instagram post.

Copy this finished example: [A5 Fancy spiral diary with pen & sticky notes](A5%20Fancy%20spiral%20diary%20with%20pen%20%26%20sticky%20notes)

```
products/
  A5 Fancy spiral diary with pen & sticky notes/   name the folder after the product
    main kuromi - bg purple.png      first picture
    cinnamoroll - bg blue.png        one photo per design, colour or print
    hello kitty - bg pink.png
    my melody - bg pink.png
    inside.png                       inside view
    details.txt                      price, MOQ and the rest
```

## Steps on a computer

1. On your computer, make a folder named after the product.
2. Put in the raw photos, as they come from the camera, and name them:

   | File name | What you get |
   | --- | --- |
   | `main` | First picture: product name, price, MOQ and delivery |
   | The design, colour or print, such as `Hello Kitty` | Its own slide with that title and the same price, MOQ and delivery |
   | A name with the word `inside`, `detail` or `close-up`, such as `What's inside` | A plain slide with that title. It never shows price or MOQ |

   For two photos of one design, use `Blue.jpg` and `Blue 2.jpg`. Use at most 10 photos: JPG, PNG, WEBP or HEIC.
   With more, those with a name of their own are used first. Photos can also be in one folder per design, if the product folder itself has none.
   Photos in a folder called `not used` are ignored.

   Photos named after the product can say what they show: `Pen box 1`, `Pen box side`, `Pen box open`. Those ending in `table`, `mix`, `zoom` or
   `size` are left out, because they make no clean ad.

   **To choose the background of one picture**, end its name with `bg` and a colour: `Hello Kitty - bg mint.png` or
   `main - bg yellow.png`. Any colour name works, such as `bg pink`, `bg green` or
   `bg sky blue`, and becomes a light shade of that colour. This part is not shown in the title.

   Show the whole product, with nothing cut off, on a plain background, without other things such as a desk or pens. The background is removed for you.
3. Download [details.txt](_COPY%20ME/details.txt), put it in the folder and fill it in:

   ```
   Name: Spiral Notebook Set
   Price: 151/piece
   MOQ: 4
   Delivery: Delivery anywhere
   Delivery note: Delivery charges extra
   Size: A5
   Highlight: With pen & sticky notes
   Background: yellow
   Hindi name: स्पाइरल नोटबुक सेट
   Hindi feature: पेन और स्टिकी नोट्स
   ```

4. [Open the upload page](https://github.com/iwanttogrow24x7-dotcom/wholesale_insta/upload/claude/project-thread-rv5qoj/products), drag the whole folder in and click **Commit changes**.
5. After a few minutes, look at the result in [designs](../designs/README.md). Nothing is posted before you approve it.

`Size`, `Highlight` and `Background` are optional. `Highlight` is one short selling point. `Background` is any colour name,
for every picture that has no `bg` colour in its name. Left out, one that suits those photos is chosen for you. `Post at` sets an exact
time, such as `2027-01-31 18:30`.

`Hindi name` and `Hindi feature` are said by the voice in the video: "पेश है **name**, **feature** के साथ". Write 2 to 4 words each, in Hindi
letters and without digits. Without them the video has no voice.

To use your own video instead of the automatic one, put one MP4 in the folder.

To hold a product back, start its folder name with `_`. Renaming the folder of a posted product posts it again.
