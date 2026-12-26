# Standard ad design for every VOID STAR product

Approved design: **B, pop** (2026-12-26), 1080 x 1080, with a background colour matched to each product and the star logo on white (`logo.png`, never altered).

## Rules for every product (set by the person, 2026-12-26)

- **Design slides** (the main photo and one per design, colour or print) all use the same full layout: price sticker, MOQ, delivery, size and highlight, footer. No design slide leaves any of them out.
- **Inside, detail and close-up slides** show only the title, the photo and the brand footer. Never price or MOQ, not even in the footer. In a product folder, the word `inside`, `detail` or `close-up` in the photo's file name marks one. In product.json it is `"detail": true`.
- **One background for the whole post**, chosen on purpose: the product must stand out from it in every photo, and its colour should also occur in the product. The person can override it for one picture by ending the photo's file name with `bg` and a colour, such as `Hello Kitty - bg mint.png` (in product.json: `"theme"` on that slide, or `"main_theme"` for the main picture). Order: file name, then `Background` in details.txt, then the automatic choice.
- **Any background colour the person names is accepted.** Without a tuned set in the template, the light background, strip, text and price sticker are made from it automatically. Nobody has to add the colour first. Only a word that is not a colour is reported instead of guessed.

## Making an ad

1. `python3 cut_out.py photo.png products/<CODE>/main.png`, then zoom in and check the edges.
2. Copy `products/BOTTLE-680ML/product.json` to `products/<CODE>/`, fill it in, and remove `image_box`, `shadows`, `pop_image_box` and `pop_shadows` so the product is placed automatically.
3. Set `"theme"` to `blue`, `lilac`, `yellow`, `peach`, `mint` or `pink`, which are tuned by hand, or to any colour as `#rrggbb`, which is turned into a light shade with matching strip and text. It applies to every slide. Leave it out and the best one for all design photos is chosen by the rule above.
4. `node make_pop_ad.js products/<CODE> <output-folder>` writes `<CODE>` (the main ad), then `<CODE>-2`, `<CODE>-3` and so on for each entry in `slides`, each as PNG and JPEG.

One swipe post per product: the main ad, then one slide per design, colour or print, then inside views:
`"slides": [{ "label": "Red", "image": "red.png" }, { "label": "What's inside", "image": "open.png", "detail": true }]`. For a close-up cut off at the bottom, add `"rise": true`. Optional `"note"` adds a white label. Instagram allows at most 10 pictures in one post.

`highlight`, `size` and `delivery_note` are optional. A missing name, price, unit, MOQ or delivery shows as a `[PLACEHOLDER]`. Never post an ad that still has one.

`make_ad.js` makes the earlier design, "Clean catalogue" (C). It is no longer the standard.

Contact line: "DM @shop.voidstar" (no WhatsApp number given yet).

## The person's prompt, word for word

Act as a professional e-commerce marketing designer, product photographer, and advertising creative director.
I will provide product images along with product details. Your task is to transform the provided images into a visually attractive, professional product marketing advertisement.

1. Product Image

* Use the uploaded product image as the primary reference.
* Preserve the actual product's shape, design, color, branding, dimensions, and features.
* Do not change the product or invent additional features.
* Improve lighting, sharpness, background, shadows, and overall presentation.
* Create a premium commercial product photography look.
* Make the product the main visual focus.

2. Advertisement Information
Include the following information prominently:

* Product Name: [PRODUCT NAME]
* Price: ₹[PRICE]
* MOQ: [MINIMUM ORDER QUANTITY]
* Delivery: [DELIVERY DETAILS]

Optional information:

* Product highlights: [FEATURES]
* Bulk order discount: [DISCOUNT]
* Contact / WhatsApp: [CONTACT DETAILS]
* Brand / Store Name: [BRAND NAME]

3. Advertisement Design
Create a professional, high-converting marketing advertisement.
Design requirements:

* Modern and premium e-commerce advertising style.
* Attractive background that complements the product.
* Clear visual hierarchy.
* Product should occupy approximately 60% of the visual attention.
* Price should be highly visible.
* MOQ and delivery information should be displayed in attractive information badges.
* Use professional typography.
* Use relevant icons for price, quantity, and delivery.
* Maintain good spacing and avoid clutter.
* Use a visually appealing color palette.

4. Layout
Suggested hierarchy:

1. Product image – Main attraction.
2. Product name – Clear headline.
3. Price – Prominent pricing section.
4. MOQ – Wholesale quantity badge.
5. Delivery – Shipping/delivery information.
6. Brand name and contact – Footer.

5. Output Requirements

* Generate a high-quality advertisement.
* Aspect ratio: 1:1 (1080 × 1080).
* Suitable for WhatsApp, Instagram, Facebook, and B2B marketing.
* All text must be readable.
* Do not introduce spelling mistakes.
* Do not invent prices, MOQ, delivery promises, discounts, or product specifications.
* If information is missing, leave a clearly identifiable placeholder rather than guessing.

6. Creative Direction
The advertisement should look like it was designed by a professional e-commerce advertising agency.
Make it attractive enough to grab attention immediately and encourage wholesale buyers to enquire or place bulk orders.
Prioritize product authenticity, pricing visibility, and a strong wholesale buying proposition.
