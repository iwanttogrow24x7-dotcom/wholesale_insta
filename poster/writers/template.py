"""Fixed texts. Needs no account and cannot invent anything."""


def write(p, cfg, secrets):
    return {
        "hook": "Buying for your shop?",
        "intro": "",
        "video_prompt": (
            f"Vertical 9:16 product video, 8 seconds, using the attached photo as the exact product: {p['name']}. "
            "Keep its shape, colours, print and text exactly as in the photo. The product stands on a clean studio table in soft "
            "daylight. The camera starts close on the details, moves slowly around the product and ends on the whole product, "
            "centred, with free space above it. No people, no other products, no added text, logo or price."),
        "backdrop_prompt": ("Empty studio backdrop for a product photo, soft pastel wall and clean table surface, gentle daylight and shadows, "
                            "nothing standing on the table, no people, no text, no logo, vertical"),
    }
