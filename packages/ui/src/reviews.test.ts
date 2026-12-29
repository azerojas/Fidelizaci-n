import assert from "node:assert/strict";
import { test } from "node:test";
import { directReviewUrl } from "./reviews.ts";

const FORM = "https://search.google.com/local/writereview?placeid=";
const PLACE = "ChIJN1t_tDeuEmsRUsoyG83frY4";

test("abre siempre el cuadro para opinar", () => {
  for (const [given, expected] of [
    ["https://g.page/r/CabcdEFGH/review", "https://g.page/r/CabcdEFGH/review"],
    [" https://g.page/r/CabcdEFGH ", "https://g.page/r/CabcdEFGH/review"],
    [`${FORM}${PLACE}`, `${FORM}${PLACE}`],
    [
      "https://www.google.com/maps/place/Google/@-33.86,151.19,17z/data=!3m1!4b1!4m6!3m5!1s0x6b12ae37b47f5b37:0x8eaddfcd1b32ca52!8m2!3d-33.86",
      `${FORM}${PLACE}`,
    ],
  ] as const)
    assert.equal(directReviewUrl(given), expected);
});

test("rechaza lo que solo abre el mapa u otro sitio", () => {
  for (const given of [
    "https://maps.app.goo.gl/abc123",
    "https://www.google.com/maps/place/Cafe/@-12.1,-77.0,17z",
    "https://evil.example/r/abc/review",
    "https://www.google.com.evil.example/maps/!1s0x1:0x2",
    "http://g.page/r/abc/review",
    "https://g.page/r/abc/review/otro",
    "cafe",
  ])
    assert.equal(directReviewUrl(given), null);
});
