import { expect, test } from "vitest";
import { errorText, parseEvents } from "./api";
import { evidence, linkCitations, matches, place, time } from "./text";

test("citations become links, except in code", () => {
  expect(linkCitations("Uses Kafka [1][2]. `a[1]`")).toBe("Uses Kafka [1](#cite-1)[2](#cite-2). `a[1]`");
});
test("matches mark whole words and ignore stop words", () => {
  const hits = (t: string, q: string) => matches(t, q).filter((p) => p.hit).map((p) => p.text);
  expect(hits("Soaking the rice; price list", "how do I soak the rice")).toEqual(["Soaking", "rice"]);
  expect(matches("a (b) c", "((").map((p) => p.text).join("")).toBe("a (b) c");
});
test("evidence marks exact sentences once, in order", () => {
  expect(evidence("A b. C d. E f.", ["E f.", "C d.", "missing"]).filter((p) => p.hit).map((p) => p.text)).toEqual(["C d.", "E f."]);
  expect(evidence("abc")).toEqual([{ text: "abc", hit: false }]);
});
test("times and places", () => {
  expect(time(65.4)).toBe("01:05");
  expect(time(3725)).toBe("1:02:05");
  expect(place({ page: 3, heading: "Design", start_seconds: null })).toBe("page 3, Design");
});
test("event stream survives arbitrary cuts", () => {
  const stream = 'data: {"type":"delta","text":"a"}\n\ndata: {"type":"delta","text":"b"}\n\n';
  const seen: unknown[] = [];
  let buffer = "";
  for (const c of stream) { const r = parseEvents(buffer + c); buffer = r.rest; seen.push(...r.events); }
  expect(seen).toHaveLength(2);
});
test("error messages", () => {
  expect(errorText({ detail: "Nope" }, 400)).toBe("Nope");
  expect(errorText({ detail: [{ loc: ["body", "password"], msg: "too short" }] }, 422)).toBe("password: too short");
  expect(errorText(null, 500)).toContain("server had a problem");
});
